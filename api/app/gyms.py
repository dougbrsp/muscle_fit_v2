from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from . import equipment_recommender, security
from .access import owns_row_or_all, require_additional_permission, require_permission
from .access.deps import permissions_for_request
from .advanced_techniques import ensure_valid_codes as ensure_valid_technique_codes
from .db import DataApiError, get_conn, is_duplicate_key_error
from .domain.equipment_context import (
    manufacturer_columns_sql,
    manufacturer_fields,
    manufacturer_join_sql,
    with_manufacturer_fields,
)
from .request_models import (
    GymCreateIn,
    GymEquipmentCatalogAddIn,
    GymEquipmentCreateIn,
    GymEquipmentManufacturerIn,
    GymEquipmentUpdateIn,
)
from .gym_equipment_sync import sync_gym_equipment_for_gym
from .load_conventions import equipment_exercises_join_sql, load_convention_select_expr, normalize_load_convention

router = APIRouter(tags=["gyms"])

logger = logging.getLogger(__name__)


# Fotos de academia (logo)/equipamento guardadas no S3 (musclefit-uploads),
# nao mais em disco local - a Lambda nao tem disco persistente entre
# invocacoes/containers (ao contrario do volume Docker on-premise). Ver
# docs/aws-migration-plan.md, Fase 3, item 2.
#
# Servidas publicamente como arquivo estatico via CloudFront (mesma
# distribuicao do frontend, ver infra/cloudfront_uploads.tf) para evitar
# rajada de invocacoes Lambda (GET /equipment/{id}/photo e GET
# /gyms/{id}/logo, ainda existentes abaixo, ficam preservadas mas sem uso
# pelo frontend novo) - a concorrencia da conta e limitada a 10 execucoes
# simultaneas, compartilhada entre as 6 Lambdas do projeto, e uma tela com
# varias fotos estourava esse limite (Throttles no CloudWatch -> 500 no
# navegador). Foto de perfil de usuario (users.py) NAO entra nessa mudanca -
# e dado pessoal, continua via Lambda autenticada.
PUBLIC_ASSETS_DOMAIN = "app.musclefit.com.br"
PHOTO_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_EXT_TO_CONTENT_TYPE = {ext: content_type for content_type, ext in PHOTO_CONTENT_TYPES.items()}
MAX_PHOTO_BYTES = 8 * 1024 * 1024
_PHOTO_READ_CHUNK = 64 * 1024


def sniff_image_content_type(head: bytes) -> Optional[str]:
    """Tipo da imagem pela ASSINATURA (magic bytes), nunca pelo `content_type`
    declarado pelo cliente (SEG-11). None = nao e PNG/JPEG/WEBP/GIF."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_limited_photo(file: UploadFile) -> bytes:
    """Le o upload em partes e aborta (413) ao passar de MAX_PHOTO_BYTES, sem
    carregar o corpo inteiro na memoria antes de conferir o tamanho."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = file.file.read(_PHOTO_READ_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_PHOTO_BYTES:
            raise HTTPException(status_code=413, detail="Imagem muito grande (máx. 8MB).")
        chunks.append(chunk)
    return b"".join(chunks)


def _s3_bucket() -> str:
    bucket = os.environ.get("EQUIPMENT_PHOTOS_BUCKET")
    if not bucket:
        raise HTTPException(
            status_code=503,
            detail={"error": "photo_storage_unavailable", "message": "EQUIPMENT_PHOTOS_BUCKET não configurado."},
        )
    return bucket


def _s3_client():
    import boto3

    region_name = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "sa-east-1"
    return boto3.client("s3", region_name=region_name)


def _invalidate_cloudfront_paths(keys: List[str]) -> None:
    """Invalida no CloudFront o(s) path(s) de foto/logo afetado(s) por um
    upload ou delete, para nao servir versao cacheada obsoleta (a
    distribuicao usa CachingOptimized, TTL longo - ver
    infra/cloudfront_uploads.tf). Nao-bloqueante: falha aqui vira warning no
    log, nunca derruba a request de upload/delete (o objeto no S3 ja foi
    escrito/removido com sucesso antes desta chamada)."""
    keys = [key for key in dict.fromkeys(keys) if key]
    if not keys:
        return

    distribution_id = os.environ.get("CLOUDFRONT_DISTRIBUTION_ID")
    if not distribution_id:
        logger.warning("CLOUDFRONT_DISTRIBUTION_ID não configurado; pulando invalidação para %s", keys)
        return

    try:
        import boto3

        cloudfront = boto3.client("cloudfront")
        cloudfront.create_invalidation(
            DistributionId=distribution_id,
            InvalidationBatch={
                "CallerReference": f"gyms-photo-{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}",
                "Paths": {
                    "Quantity": len(keys),
                    "Items": [f"/{key}" for key in keys],
                },
            },
        )
    except Exception:
        logger.warning("Falha ao invalidar CloudFront para %s", keys, exc_info=True)


def _connect():
    # Portado para RDS Data API via app/db.py - ver docs/aws-migration-plan.md, Fase 3, item 1.
    try:
        return get_conn()
    except DataApiError:
        logger.exception("Banco indisponivel ao conectar (RDS Data API).")
        raise HTTPException(
            status_code=503,
            detail={
                "error": "database_unavailable",
                "message": "Não foi possível conectar ao banco (RDS Data API) da Fitness API.",
            },
        )


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, timedelta):
        # PyMySQL retorna colunas TIME como datetime.timedelta; converte
        # para "HH:MM:SS" (formato aceito por TIME_RE, ver abaixo) em vez
        # de deixar o encoder JSON padrao serializar como float de segundos.
        total_seconds = int(value.total_seconds())
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _to_json(value: Any) -> Optional[str]:
    if value is None:
        return None
    return json.dumps(value)


def _row_jsonable(row: Dict[str, Any]) -> Dict[str, Any]:
    result = {key: _jsonable(value) for key, value in row.items()}
    if isinstance(result.get("usual_weekdays"), str):
        try:
            result["usual_weekdays"] = json.loads(result["usual_weekdays"])
        except ValueError:
            pass
    if "photo_path" in result:
        photo_path = result.pop("photo_path")
        result["has_photo"] = bool(photo_path)
        result["photo_url"] = f"https://{PUBLIC_ASSETS_DOMAIN}/{photo_path}" if photo_path else None
    if "logo_path" in result:
        logo_path = result.pop("logo_path")
        result["has_logo"] = bool(logo_path)
        result["logo_url"] = f"https://{PUBLIC_ASSETS_DOMAIN}/{logo_path}" if logo_path else None
    return result


TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)(:([0-5]\d))?$")


def _validate_time_field(value: Any, field_name: str) -> Any:
    """Valida opens_at/closes_at como HH:MM ou HH:MM:SS. None limpa o campo."""
    if value is None:
        return None
    if not isinstance(value, str) or not TIME_RE.match(value):
        raise HTTPException(status_code=400, detail=f"{field_name} inválido. Use o formato HH:MM ou HH:MM:SS.")
    return value


def _rows_jsonable(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [_row_jsonable(row) for row in rows]


def _save_photo(table: str, row_id: int, subdir: str, file: UploadFile) -> str:
    """Sobe a foto para o S3 (musclefit-uploads) e devolve a key
    (`{subdir}/{row_id}{ext}`, guardada em `gyms.logo_path`/`equipment.photo_path`
    - mesmo formato de "caminho relativo" de antes, so que agora e uma S3
    key em vez de um caminho de disco)."""
    contents = read_limited_photo(file)
    # SEG-11: o tipo e a extensao saem da assinatura dos primeiros bytes; o
    # `content_type` declarado pelo cliente e ignorado.
    detected_type = sniff_image_content_type(contents[:16])
    ext = PHOTO_CONTENT_TYPES.get(detected_type or "")
    if not ext:
        raise HTTPException(status_code=400, detail="Formato de imagem não suportado. Use JPEG, PNG, WEBP ou GIF.")

    s3 = _s3_client()
    bucket = _s3_bucket()

    # Remove qualquer foto anterior do mesmo registro, mesmo com extensao
    # diferente (equivalente ao glob(f"{row_id}.*") + unlink de antes).
    prefix = f"{subdir}/{row_id}."
    listing = s3.list_objects_v2(Bucket=bucket, Prefix=prefix)
    old_keys = [obj["Key"] for obj in listing.get("Contents", [])]
    for old_key in old_keys:
        s3.delete_object(Bucket=bucket, Key=old_key)

    key = f"{subdir}/{row_id}{ext}"
    s3.put_object(Bucket=bucket, Key=key, Body=contents, ContentType=detected_type)

    # Invalida a key nova (para nao servir 403/404 cacheado de antes do
    # upload) e qualquer key antiga com extensao diferente (para nao seguir
    # servindo a foto antiga cacheada num path que nao aponta mais para
    # nenhum registro).
    _invalidate_cloudfront_paths(old_keys + [key])

    return key


def _read_photo(key: str) -> Response:
    s3 = _s3_client()
    bucket = _s3_bucket()
    ext = "." + key.rsplit(".", 1)[-1] if "." in key else ""
    content_type = _EXT_TO_CONTENT_TYPE.get(ext, "application/octet-stream")
    try:
        obj = s3.get_object(Bucket=bucket, Key=key)
    except s3.exceptions.NoSuchKey:
        raise HTTPException(status_code=404, detail="Arquivo de foto não encontrado.")
    return Response(content=obj["Body"].read(), media_type=content_type)


def _delete_photo(key: str) -> None:
    s3 = _s3_client()
    s3.delete_object(Bucket=_s3_bucket(), Key=key)
    _invalidate_cloudfront_paths([key])


# ---------------------------------------------------------------------------
# gyms
# ---------------------------------------------------------------------------


@router.get("/gyms")
def list_gyms(
    active_only: bool = Query(default=True),
    identity: security.Identity = Depends(require_permission("treino.academias", "ver")),
):
    # Regra especial (Multiusuario Parte 4): leitura de /gyms permanece
    # COMPARTILHADA entre todos os usuarios, sem filtro por owner_user_id -
    # so a escrita muda. Ver CLAUDE.md.
    with _connect() as conn:
        items = list_gym_items(conn, active_only=active_only)

    return {"items": items}


def list_gym_items(conn, *, active_only: bool = True) -> List[Dict[str, Any]]:
    """Academias no formato de `GET /gyms` (leitura compartilhada, sem filtro
    por usuario). Fonte unica da rota e da geracao de ficha
    (`workout_plan_ai.gather_ficha_context`), que antes fazia self-call HTTP
    com o token mestre (SEG-04)."""
    where = "WHERE is_active = 1" if active_only else ""
    with conn.cursor() as cursor:
        cursor.execute(f"SELECT * FROM gyms {where} ORDER BY name")
        rows = cursor.fetchall()
    return _rows_jsonable(rows)


@router.get("/gyms/{gym_id}")
def get_gym(
    gym_id: int,
    identity: security.Identity = Depends(require_permission("treino.academias", "ver")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM gyms WHERE id = %s", (gym_id,))
            row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Academia não encontrada.")

    return {"item": _row_jsonable(row)}


_GYM_DUPLICATE_DETAIL = "Já existe uma academia com esse nome."


@router.post("/gyms")
def create_gym(
    payload: GymCreateIn,
    identity: security.Identity = Depends(require_permission("treino.academias", "editar")),
    # default so para chamada direta (sem HTTP) de cadastro novo; o FastAPI injeta.
    request: Request = None,
):
    item = payload.model_dump()
    name = str(item.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name é obrigatório.")

    is_recurring = item.get("is_recurring")
    is_recurring = True if is_recurring is None else bool(is_recurring)
    # Academia avulsa não tem frequência habitual: ignora usual_weekdays
    # enviado junto, mesmo que o cliente não tenha limpo o campo.
    usual_weekdays = item.get("usual_weekdays") if is_recurring else []

    with _connect() as conn:
        with conn.cursor() as cursor:
            values = (_to_json(usual_weekdays), is_recurring, item.get("notes"))
            # INSERT puro: o UNIQUE do nome e a autoridade (sem corrida).
            try:
                cursor.execute(
                    """
                    INSERT INTO gyms (owner_user_id, name, usual_weekdays, is_recurring, notes)
                    VALUES (%s, %s, CAST(%s AS JSON), %s, %s)
                    """,
                    (identity.user_id, name, *values),
                )
            except Exception as exc:
                if not is_duplicate_key_error(exc):
                    raise
                # a colacao da coluna e a mesma do indice uq_gyms_name: acha a linha recusada
                cursor.execute("SELECT id, owner_user_id, is_active FROM gyms WHERE name = %s", (name,))
                existing = cursor.fetchone()
                if (
                    not existing
                    or existing["is_active"]
                    or not owns_row_or_all(
                        identity,
                        permissions_for_request(request, identity),
                        "treino.academias",
                        "editar",
                        existing["owner_user_id"],
                    )
                ):
                    raise HTTPException(status_code=409, detail=_GYM_DUPLICATE_DETAIL) from exc
                # inativa e do usuario (ou escopo `todos`): reativa sem mudar dono nem nome
                cursor.execute(
                    """
                    UPDATE gyms
                    SET usual_weekdays = CAST(%s AS JSON), is_recurring = %s, notes = %s, is_active = 1
                    WHERE id = %s
                    """,
                    (*values, existing["id"]),
                )
                gym_id = existing["id"]
            else:
                gym_id = cursor.lastrowid
            cursor.execute("SELECT * FROM gyms WHERE id = %s", (gym_id,))
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


def _assert_gym_writable(
    cursor,
    gym_id: int,
    request: Request,
    identity: security.Identity,
    action: str,
) -> None:
    """Posse da linha (RBAC, ADR 0011): escreve se a academia e do usuario
    (`owner_user_id == identity.user_id`) ou se `treino.academias` na `action`
    da rota tem escopo `todos`. Academia legada com owner_user_id NULL (dado
    orfao, sem backfill) so passa com `todos`. 404 (nao 403) para nao vazar
    existencia."""
    cursor.execute("SELECT owner_user_id FROM gyms WHERE id = %s", (gym_id,))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Academia não encontrada.")

    if not owns_row_or_all(
        identity,
        permissions_for_request(request, identity),
        "treino.academias",
        action,
        row.get("owner_user_id"),
    ):
        raise HTTPException(status_code=404, detail="Academia não encontrada.")


ADMIN_ONLY_GYM_FIELDS = ("name", "opens_at", "closes_at")


@router.put("/gyms/{gym_id}")
def update_gym(
    gym_id: int,
    request: Request,
    item: Dict[str, Any] = Body(...),
    identity: security.Identity = Depends(require_permission("treino.academias", "editar")),
):
    # name/opens_at/closes_at sao admin-only, independente de quem e dono da
    # academia; os demais campos ja aceitos continuam usando
    # _assert_gym_writable (dono OU escopo `todos`) sem regressao.
    has_admin_only_field = any(field in item for field in ADMIN_ONLY_GYM_FIELDS)
    if has_admin_only_field:
        require_additional_permission(request, identity, "admin.catalogos", "editar")

    opens_at = _validate_time_field(item["opens_at"], "opens_at") if "opens_at" in item else None
    closes_at = _validate_time_field(item["closes_at"], "closes_at") if "closes_at" in item else None

    is_recurring = item.get("is_recurring")
    # Se o payload marca a academia como avulsa (is_recurring=false),
    # limpa usual_weekdays mesmo que o cliente não o tenha enviado — uma
    # academia avulsa não deve carregar dias de frequência habitual.
    usual_weekdays = [] if is_recurring is False else item.get("usual_weekdays")

    with _connect() as conn:
        with conn.cursor() as cursor:
            _assert_gym_writable(cursor, gym_id, request, identity, "editar")

            if "opens_at" in item or "closes_at" in item:
                # opens_at/closes_at aceitam null explicito para limpar o
                # campo, entao nao dá pra usar COALESCE(%s, col) - so
                # atualiza a coluna quando a chave veio no payload.
                cursor.execute(
                    """
                    UPDATE gyms
                    SET opens_at = CASE WHEN %s THEN %s ELSE opens_at END,
                        closes_at = CASE WHEN %s THEN %s ELSE closes_at END
                    WHERE id = %s
                    """,
                    (
                        "opens_at" in item,
                        opens_at,
                        "closes_at" in item,
                        closes_at,
                        gym_id,
                    ),
                )

            try:
                cursor.execute(
                    """
                    UPDATE gyms
                    SET name = COALESCE(%s, name),
                        usual_weekdays = COALESCE(CAST(%s AS JSON), usual_weekdays),
                        is_recurring = COALESCE(%s, is_recurring),
                        notes = %s,
                        is_active = COALESCE(%s, is_active)
                    WHERE id = %s
                    """,
                    (
                        item.get("name"),
                        _to_json(usual_weekdays),
                        is_recurring,
                        item.get("notes"),
                        item.get("is_active"),
                        gym_id,
                    ),
                )
            except Exception as exc:
                if not is_duplicate_key_error(exc):
                    raise
                # levantar dentro do `with` desfaz a transacao (inclusive opens_at/closes_at)
                raise HTTPException(status_code=409, detail=_GYM_DUPLICATE_DETAIL) from exc
            cursor.execute("SELECT * FROM gyms WHERE id = %s", (gym_id,))
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


@router.delete("/gyms/{gym_id}")
def deactivate_gym(
    gym_id: int,
    request: Request,
    identity: security.Identity = Depends(require_permission("treino.academias", "excluir")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            _assert_gym_writable(cursor, gym_id, request, identity, "excluir")

            cursor.execute("UPDATE gyms SET is_active = 0 WHERE id = %s", (gym_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Academia não encontrada.")

    return {"status": "ok", "id": gym_id, "is_active": False}


@router.post("/gyms/{gym_id}/logo")
def upload_gym_logo(
    gym_id: int,
    file: UploadFile = File(...),
    identity: security.Identity = Depends(require_permission("admin.catalogos", "editar")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id FROM gyms WHERE id = %s", (gym_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Academia não encontrada.")

            relative_path = _save_photo("gyms", gym_id, "gyms", file)

            cursor.execute("UPDATE gyms SET logo_path = %s WHERE id = %s", (relative_path, gym_id))
            cursor.execute("SELECT * FROM gyms WHERE id = %s", (gym_id,))
            updated = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(updated)}


@router.get("/gyms/{gym_id}/logo")
def get_gym_logo(
    gym_id: int,
    identity: security.Identity = Depends(require_permission("treino.academias", "ver")),
):
    # Logo nao e informacao sensivel: liberado a qualquer usuario autenticado.
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT logo_path FROM gyms WHERE id = %s", (gym_id,))
            row = cursor.fetchone()

    if not row or not row.get("logo_path"):
        raise HTTPException(status_code=404, detail="Esta academia não possui logo.")

    return _read_photo(row["logo_path"])


@router.delete("/gyms/{gym_id}/logo")
def delete_gym_logo(
    gym_id: int,
    identity: security.Identity = Depends(require_permission("admin.catalogos", "excluir")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT logo_path FROM gyms WHERE id = %s", (gym_id,))
            row = cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Academia não encontrada.")

            if row.get("logo_path"):
                _delete_photo(row["logo_path"])

            cursor.execute("UPDATE gyms SET logo_path = NULL WHERE id = %s", (gym_id,))

    return {"status": "ok", "id": gym_id, "has_logo": False}


# ---------------------------------------------------------------------------
# equipment (catalogo global, independente de academia/grupo muscular)
# ---------------------------------------------------------------------------


@router.get("/equipment")
def list_equipment(
    query: str = Query(default=""),
    active_only: bool = Query(default=True),
    identity: security.Identity = Depends(require_permission("exercicios.catalogo", "ver")),
):
    # Catalogo global (Multiusuario Parte 4): leitura livre a qualquer
    # usuario autenticado.
    where = []
    params: List[Any] = []

    if active_only:
        where.append("is_active = 1")
    if query:
        where.append("name LIKE %s")
        params.append(f"%{query}%")

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT * FROM equipment {where_sql} ORDER BY name", tuple(params))
            rows = cursor.fetchall()

    return {"items": _rows_jsonable(rows)}


_EQUIPMENT_DUPLICATE_DETAIL = "Já existe um equipamento com esse nome e fabricante."


@router.post("/equipment")
def create_equipment(
    item: Dict[str, Any] = Body(...),
    identity: security.Identity = Depends(require_permission("admin.catalogos", "editar")),
):
    # Catalogo global: escrita restrita a admin.
    name = str(item.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name é obrigatório.")

    with _connect() as conn:
        with conn.cursor() as cursor:
            values = (
                item.get("notes"),
                item.get("equipment_type_id"),
                item.get("manufacturer"),
                item.get("model"),
                item.get("location"),
            )
            # INSERT puro: o UNIQUE (nome + fabricante) e a autoridade (sem corrida); duplicado ativo vira 409.
            try:
                cursor.execute(
                    """
                    INSERT INTO equipment (name, notes, equipment_type_id, manufacturer, model, location)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (name, *values),
                )
            except Exception as exc:
                if not is_duplicate_key_error(exc):
                    raise
                # mesma normalizacao do indice uq_equipment_nome_fabricante (migracao 135)
                cursor.execute(
                    "SELECT id, is_active FROM equipment WHERE name = %s AND IFNULL(TRIM(manufacturer), '') = %s",
                    (name, str(item.get("manufacturer") or "").strip(" ")),
                )
                existing = cursor.fetchone()
                if not existing or existing["is_active"]:
                    raise HTTPException(status_code=409, detail=_EQUIPMENT_DUPLICATE_DETAIL) from exc
                # inativo: reativa com os valores enviados
                cursor.execute(
                    """
                    UPDATE equipment
                    SET notes = %s, equipment_type_id = %s, manufacturer = %s, model = %s,
                        location = %s, is_active = 1
                    WHERE id = %s
                    """,
                    (*values, existing["id"]),
                )
                equipment_id = existing["id"]
            else:
                equipment_id = cursor.lastrowid
            cursor.execute("SELECT * FROM equipment WHERE id = %s", (equipment_id,))
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


@router.put("/equipment/{equipment_id}")
def update_equipment(
    equipment_id: int,
    item: Dict[str, Any] = Body(...),
    identity: security.Identity = Depends(require_permission("admin.catalogos", "editar")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM equipment WHERE id = %s", (equipment_id,))
            current = cursor.fetchone()
            if not current:
                raise HTTPException(status_code=404, detail="Equipamento não encontrado.")

            try:
                cursor.execute(
                    """
                    UPDATE equipment
                    SET name = COALESCE(%s, name),
                        notes = %s,
                        is_active = COALESCE(%s, is_active),
                        equipment_type_id = %s,
                        manufacturer = %s,
                        model = %s,
                        location = %s
                    WHERE id = %s
                    """,
                    (
                        item.get("name"),
                        item.get("notes"),
                        item.get("is_active"),
                        item.get("equipment_type_id") if "equipment_type_id" in item else current["equipment_type_id"],
                        item.get("manufacturer") if "manufacturer" in item else current["manufacturer"],
                        item.get("model") if "model" in item else current["model"],
                        item.get("location") if "location" in item else current["location"],
                        equipment_id,
                    ),
                )
            except Exception as exc:
                if not is_duplicate_key_error(exc):
                    raise
                raise HTTPException(status_code=409, detail=_EQUIPMENT_DUPLICATE_DETAIL) from exc
            cursor.execute("SELECT * FROM equipment WHERE id = %s", (equipment_id,))
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


@router.delete("/equipment/{equipment_id}")
def deactivate_equipment(
    equipment_id: int,
    identity: security.Identity = Depends(require_permission("admin.catalogos", "excluir")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("UPDATE equipment SET is_active = 0 WHERE id = %s", (equipment_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Equipamento não encontrado.")

    return {"status": "ok", "id": equipment_id, "is_active": False}


@router.post("/equipment/{equipment_id}/photo")
def upload_equipment_photo(
    equipment_id: int,
    file: UploadFile = File(...),
    identity: security.Identity = Depends(require_permission("admin.catalogos", "editar")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id FROM equipment WHERE id = %s", (equipment_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Equipamento não encontrado.")

            relative_path = _save_photo("equipment", equipment_id, "equipment", file)

            cursor.execute("UPDATE equipment SET photo_path = %s WHERE id = %s", (relative_path, equipment_id))
            cursor.execute("SELECT * FROM equipment WHERE id = %s", (equipment_id,))
            updated = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(updated)}


@router.get("/equipment/{equipment_id}/photo")
def get_equipment_photo(
    equipment_id: int,
    identity: security.Identity = Depends(require_permission("exercicios.catalogo", "ver")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT photo_path FROM equipment WHERE id = %s", (equipment_id,))
            row = cursor.fetchone()

    if not row or not row.get("photo_path"):
        raise HTTPException(status_code=404, detail="Este equipamento não possui foto.")

    return _read_photo(row["photo_path"])


@router.delete("/equipment/{equipment_id}/photo")
def delete_equipment_photo(
    equipment_id: int,
    identity: security.Identity = Depends(require_permission("admin.catalogos", "excluir")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT photo_path FROM equipment WHERE id = %s", (equipment_id,))
            row = cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Equipamento não encontrado.")

            if row.get("photo_path"):
                _delete_photo(row["photo_path"])

            cursor.execute("UPDATE equipment SET photo_path = NULL WHERE id = %s", (equipment_id,))

    return {"status": "ok", "id": equipment_id, "has_photo": False}


# ---------------------------------------------------------------------------
# gym_equipment (associacao: academia + grupo muscular/mapeamento + equipamento)
# ---------------------------------------------------------------------------


@router.get("/gym-equipment")
def list_gym_equipment(
    request: Request,
    gym_id: Optional[int] = Query(default=None),
    mapping_id: Optional[int] = Query(default=None),
    primary_group: Optional[str] = Query(default=None),
    active_only: bool = Query(default=True),
    identity: security.Identity = Depends(require_permission("treino.academias", "ver")),
):
    where = []
    params: List[Any] = []

    if active_only:
        where.append("ge.is_active = 1")
    if gym_id is not None:
        where.append("ge.gym_id = %s")
        params.append(gym_id)
    if mapping_id is not None:
        where.append("ge.mapping_id = %s")
        params.append(mapping_id)
    if primary_group:
        where.append("pg.name = %s")
        params.append(primary_group)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    with _connect() as conn:
        with conn.cursor() as cursor:
            convention_expr = load_convention_select_expr(cursor)
            canonical_exercise_expr = "COALESCE(elm.canonical_exercise_id, ge.mapping_id)"
            cursor.execute(
                f"""
        SELECT
            ge.id, ge.gym_id, g.name AS gym_name, ge.mapping_id,
            {canonical_exercise_expr} AS exercise_id,
            zm.name AS mapping_exercise_name,
            zm.description AS mapping_exercise_description,
            (
                SELECT zam.external_name
                FROM exercise_external_mappings zam
                WHERE zam.exercise_id = ge.mapping_id AND zam.provider = 'AMAZFIT' AND zam.is_active = 1
                ORDER BY zam.id ASC LIMIT 1
            ) AS mapping_amazfit_name,
            pg.name AS primary_group, sg.name AS secondary_group,
            ge.equipment_id, eq.name AS equipment_name, (eq.photo_path IS NOT NULL) AS has_photo,
            (CASE WHEN eq.photo_path IS NOT NULL THEN CONCAT('https://{PUBLIC_ASSETS_DOMAIN}/', eq.photo_path) ELSE NULL END) AS photo_url,
            ge.is_active, ge.created_at, ge.updated_at,
            {convention_expr} AS load_convention,
            {manufacturer_columns_sql()}
        FROM gym_equipment ge
        JOIN gyms g ON g.id = ge.gym_id
        JOIN exercise_catalog zm ON zm.id = ge.mapping_id
        LEFT JOIN exercise_legacy_id_map elm ON elm.old_exercise_id = ge.mapping_id
        {equipment_exercises_join_sql(canonical_expr=canonical_exercise_expr)}
        LEFT JOIN muscle_groups pg ON pg.id = (
            SELECT emc_pri.muscle_group_id
            FROM exercise_muscle_contributions emc_pri
            WHERE emc_pri.exercise_id = ge.mapping_id
              AND emc_pri.role = 'PRIMARY' AND emc_pri.is_active = 1
            ORDER BY emc_pri.id ASC LIMIT 1
        )
        LEFT JOIN muscle_groups sg ON sg.id = (
            SELECT emc_sec.muscle_group_id
            FROM exercise_muscle_contributions emc_sec
            WHERE emc_sec.exercise_id = ge.mapping_id
              AND emc_sec.role = 'SECONDARY' AND emc_sec.is_active = 1
            ORDER BY emc_sec.id ASC LIMIT 1
        )
        JOIN equipment eq ON eq.id = ge.equipment_id
        {manufacturer_join_sql("ge.gym_id", "ge.equipment_id")}
        {where_sql}
        ORDER BY g.name, pg.name, eq.name
""",
                tuple(params),
            )
            rows = cursor.fetchall()
            # #246: so com gym_id (sem ele o campo e omitido); uma consulta a mais.
            can_add = (
                can_write_gym_catalog(cursor, gym_id, request, identity, _RESOURCE_GYM_ADD_EQUIPMENT, "editar")
                if gym_id is not None
                else None
            )

    # #188: fabricante do aparelho NESTA academia (uq (gym_id, equipment_id): o JOIN nao multiplica linhas)
    can_edit = manufacturer_editor(identity, permissions_for_request(request, identity))
    items = []
    for row in rows or []:
        row = dict(row)
        # NULL (sem cadastro do par) vale a convencao padrao do dono.
        row["load_convention"] = normalize_load_convention(row.get("load_convention")).value
        items.append(with_manufacturer_fields(row, can_edit))
    payload: Dict[str, Any] = {"items": _rows_jsonable(items)}
    if can_add is not None:
        payload["can_add_to_gym"] = can_add
    return payload


def _link_not_found(request: Request, identity: security.Identity, action: str) -> HTTPException:
    """Vinculo inexistente: sem escopo `todos` na `action` da rota, 403 igual ao de
    posse (nao enumera ids); com `todos`, 404. Chamar antes de qualquer escrita."""
    if not owns_row_or_all(identity, permissions_for_request(request, identity), "treino.academias", action, None):
        return HTTPException(status_code=403, detail=_LINK_FORBIDDEN_DETAIL)
    return HTTPException(status_code=404, detail="Associação não encontrada.")


@router.post("/gym-equipment")
def create_gym_equipment(
    request: Request,
    item: GymEquipmentCreateIn,
    identity: security.Identity = Depends(require_permission("treino.academias", "editar")),
):
    gym_id = item.gym_id
    mapping_id = item.mapping_id
    equipment_id = item.equipment_id

    with _connect() as conn:
        with conn.cursor() as cursor:
            # SEG-03: so dono da academia ou admin escreve no vinculo.
            _assert_gym_equipment_catalog_writable(cursor, gym_id, request, identity, "editar")
            cursor.execute("SELECT id FROM equipment WHERE id = %s", (equipment_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="equipment_id não encontrado no catálogo.")
            cursor.execute("SELECT id FROM exercise_catalog WHERE id = %s", (mapping_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="mapping_id não encontrado no catálogo.")

            cursor.execute(
                """
                INSERT INTO gym_equipment (gym_id, mapping_id, equipment_id)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE
                  is_active = 1
                """,
                (gym_id, mapping_id, equipment_id),
            )
            cursor.execute(
                "SELECT * FROM gym_equipment WHERE gym_id = %s AND mapping_id = %s AND equipment_id = %s",
                (gym_id, mapping_id, equipment_id),
            )
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


@router.put("/gym-equipment/{link_id}")
def update_gym_equipment(
    link_id: int,
    request: Request,
    item: GymEquipmentUpdateIn,
    identity: security.Identity = Depends(require_permission("treino.academias", "editar")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, gym_id FROM gym_equipment WHERE id = %s", (link_id,))
            link = cursor.fetchone()
            if not link:
                raise _link_not_found(request, identity, "editar")
            # SEG-03: so dono da academia ou admin escreve no vinculo.
            _assert_gym_equipment_catalog_writable(cursor, link["gym_id"], request, identity, "editar")

            cursor.execute(
                """
                UPDATE gym_equipment
                SET equipment_id = COALESCE(%s, equipment_id),
                    is_active = COALESCE(%s, is_active)
                WHERE id = %s
                """,
                (item.equipment_id, item.is_active, link_id),
            )
            cursor.execute("SELECT * FROM gym_equipment WHERE id = %s", (link_id,))
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


@router.delete("/gym-equipment/{link_id}")
def deactivate_gym_equipment(
    link_id: int,
    request: Request,
    identity: security.Identity = Depends(require_permission("treino.academias", "excluir")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT gym_id FROM gym_equipment WHERE id = %s", (link_id,))
            link = cursor.fetchone()
            if not link:
                raise _link_not_found(request, identity, "excluir")
            # SEG-03: so dono da academia ou admin desativa o vinculo.
            _assert_gym_equipment_catalog_writable(cursor, link["gym_id"], request, identity, "excluir")
            cursor.execute("UPDATE gym_equipment SET is_active = 0 WHERE id = %s", (link_id,))

    return {"status": "ok", "id": link_id, "is_active": False}


_REQUIRED_TECHNIQUE_DOC = (
    "Código de técnica avançada prescrita (catálogo GET /advanced-techniques). Quando informado, os itens "
    "incompatíveis saem da lista e vão para `excluded[]` com `reason`. Sem ele, nenhum item é filtrado."
)


def _normalize_required_technique(required_technique: Optional[str]) -> Optional[str]:
    """Vazio = ausente; codigo fora do catalogo ATIVO -> 422 (mesma validacao
    do builder de modelos)."""
    code = (required_technique or "").strip() or None
    ensure_valid_technique_codes([code])
    return code


@router.get("/gym-equipment/recommend")
def recommend_gym_equipment(
    request: Request,
    gym_id: int = Query(...),
    mapping_id: Optional[int] = Query(default=None),
    primary_group: Optional[str] = Query(default=None),
    exclude_equipment_id: Optional[int] = Query(default=None),
    required_technique: Optional[str] = Query(default=None, description=_REQUIRED_TECHNIQUE_DOC),
    identity: security.Identity = Depends(require_permission("treino.academias", "ver")),
):
    """Sugere equipamento para o grupo muscular na academia informada, no
    ranking DO USUARIO corrente (PR-08): estrelas do PAR exercicio+equipamento DESC (ausente = 3), depois o
    menos usado recentemente POR ELE (nunca usado primeiro), nome e id. Usado
    tanto para montar ficha (variar equipamento entre sessões) quanto para
    trocar um equipamento ocupado.

    `exclude_equipment_id` refere-se ao id da ASSOCIAÇÃO (`gym_equipment.id`),
    não ao id do equipamento no catálogo — é o mesmo valor gravado em
    `exercises.equipment_id`.

    `has_equipment_for_group` indica se a academia tem QUALQUER equipamento
    ativo cadastrado para esse grupo muscular (ignorando exclude_equipment_id
    e required_technique). Quando `false`, esse grupo muscular não deve ser
    sugerido nessa academia de forma alguma — nem ao montar ficha, nem como
    alternativa de troca. Quando `true` mas `recommended` vier `null`, a
    academia tem equipamento para o grupo, porém nenhuma alternativa além da
    excluída (equipamento ocupado sem substituto cadastrado nessa academia).

    Cada item traz `user_preference_stars` (null = sem avaliação),
    `last_used_by_user_at` e a segurança do par (`max_safe_rpe`,
    `failure_allowed`, `allowed_advanced_techniques`, `safety_source`). A
    segurança só INFORMA: itens só saem da lista (para `excluded[]`) quando
    `required_technique` é passado.
    """
    if not mapping_id and not primary_group:
        raise HTTPException(status_code=400, detail="Informe mapping_id ou primary_group.")
    technique = _normalize_required_technique(required_technique)

    with _connect() as conn:
        group = primary_group
        if not group and mapping_id:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT pg.name AS primary_group
                    FROM exercise_catalog zm
                    LEFT JOIN muscle_groups pg ON pg.id = (
                        SELECT emc_pri.muscle_group_id
                        FROM exercise_muscle_contributions emc_pri
                        WHERE emc_pri.exercise_id = zm.id
                          AND emc_pri.role = 'PRIMARY' AND emc_pri.is_active = 1
                        ORDER BY emc_pri.id ASC LIMIT 1
                    )
                    WHERE zm.id = %s
                    """,
                    (mapping_id,),
                )
                mapping_row = cursor.fetchone()
            if not mapping_row:
                raise HTTPException(status_code=404, detail="mapping_id não encontrado.")
            group = mapping_row["primary_group"]

        if not group:
            raise HTTPException(status_code=422, detail="O mapeamento informado não possui grupo muscular definido.")

        payload = equipment_recommender.recommend_for_group(
            conn,
            gym_id=gym_id,
            user_id=identity.user_id,
            group=group,
            exclude_gym_equipment_id=exclude_equipment_id,
            required_technique=technique,
            can_edit_manufacturer=manufacturer_editor(identity, permissions_for_request(request, identity)),
        )

    return {"ok": True, **payload}


@router.get("/gym-equipment/recommend-all")
def recommend_gym_equipment_all(
    gym_id: int = Query(...),
    required_technique: Optional[str] = Query(default=None, description=_REQUIRED_TECHNIQUE_DOC),
    identity: security.Identity = Depends(require_permission("treino.academias", "ver")),
):
    """Mesma lógica de /gym-equipment/recommend (ranking do usuário corrente +
    segurança do par), mas para TODOS os grupos musculares de uma vez em uma
    única chamada. Use isto ao montar uma ficha de treino (em vez de chamar
    /recommend uma vez por grupo muscular) para evitar dezenas de chamadas MCP
    sequenciais. Para trocar um equipamento ocupado durante o treino (um grupo
    específico, com exclude_equipment_id), continue usando
    /gym-equipment/recommend.

    Retorna, para cada grupo muscular com exercício ativo no catálogo,
    `has_equipment_for_group`, a recomendação e `excluded[]` (só preenchido
    com `required_technique`). Grupos com `has_equipment_for_group = false`
    não devem ser sugeridos nessa academia.
    """
    technique = _normalize_required_technique(required_technique)

    with _connect() as conn:
        payload = equipment_recommender.recommend_all(
            conn, gym_id=gym_id, user_id=identity.user_id, required_technique=technique
        )

    return {"ok": True, **payload}


# ---------------------------------------------------------------------------
# gym_equipment_catalog (associacao: quais equipamentos do catalogo uma
# academia possui, SEM grupo muscular/exercicio). Escrever aqui recalcula
# gym_equipment (cache materializado) para a academia afetada.
# ---------------------------------------------------------------------------


def manufacturer_editor(identity: security.Identity, permissoes):
    """Quem pode editar o fabricante do aparelho de uma academia: a MESMA posse
    das escritas de /gym-equipment-catalog (dono ou `treino.academias`/`editar`
    com escopo `todos`). Devolve `can_edit(owner_user_id) -> bool`, sem banco."""
    return lambda owner_user_id: owns_row_or_all(identity, permissoes, "treino.academias", "editar", owner_user_id)


@router.get("/gym-equipment-catalog")
def list_gym_equipment_catalog(
    request: Request,
    gym_id: Optional[int] = Query(default=None),
    equipment_id: Optional[int] = Query(default=None),
    active_only: bool = Query(default=True),
    identity: security.Identity = Depends(require_permission("treino.academias", "ver")),
):
    where = []
    params: List[Any] = []

    if active_only:
        where.append("gec.is_active = 1")
    if gym_id is not None:
        where.append("gec.gym_id = %s")
        params.append(gym_id)
    if equipment_id is not None:
        where.append("gec.equipment_id = %s")
        params.append(equipment_id)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    sql = f"""
        SELECT
            gec.id, gec.gym_id, gec_g.name AS gym_name,
            gec.equipment_id, eq.name AS equipment_name, (eq.photo_path IS NOT NULL) AS has_photo,
            (CASE WHEN eq.photo_path IS NOT NULL THEN CONCAT('https://{PUBLIC_ASSETS_DOMAIN}/', eq.photo_path) ELSE NULL END) AS photo_url,
            gec.is_active, gec.created_at, gec.updated_at,
            eq.equipment_type_id, et.name AS equipment_type_name, eq.model,
            eq.load_increment_kg, eq.max_safe_rpe,
            COALESCE(uso.total, 0) AS exercises_count,
            {manufacturer_columns_sql()}
        FROM gym_equipment_catalog gec
        JOIN gyms gec_g ON gec_g.id = gec.gym_id
        JOIN equipment eq ON eq.id = gec.equipment_id
        LEFT JOIN equipment_types et ON et.id = eq.equipment_type_id
        LEFT JOIN (
            SELECT gym_id, equipment_id, COUNT(*) AS total FROM gym_equipment
            WHERE is_active = 1 GROUP BY gym_id, equipment_id
        ) uso ON uso.gym_id = gec.gym_id AND uso.equipment_id = gec.equipment_id
        {where_sql}
        ORDER BY gec_g.name, eq.name
    """

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, tuple(params))
            rows = cursor.fetchall()

    can_edit = manufacturer_editor(identity, permissions_for_request(request, identity))
    return {"items": [_catalog_item(row, can_edit) for row in rows or []]}


def _catalog_item(row: Dict[str, Any], can_edit) -> Dict[str, Any]:
    """Item do catalogo da academia: `manufacturer` e o CRU da academia (o que
    se edita), `catalog_manufacturer` o padrao e `effective_manufacturer` o
    que a tela mostra. O dono da academia nao sai no payload."""
    fields = manufacturer_fields(row, can_edit)
    item = {k: v for k, v in row.items() if k not in ("gym_manufacturer", "gym_owner_user_id", "gym_equipment_catalog_id")}
    item.update(
        manufacturer=row.get("gym_manufacturer"),
        effective_manufacturer=fields["manufacturer"],
        manufacturer_source=fields["manufacturer_source"],
        can_edit_manufacturer=fields["can_edit_manufacturer"],
    )
    return _row_jsonable(item)


_LINK_FORBIDDEN_DETAIL = "Você não tem permissão para gerenciar equipamentos desta academia."


_RESOURCE_GYMS = "treino.academias"
# Acrescentar equipamento a academia (#246): recurso proprio, so `editar` tem efeito.
_RESOURCE_GYM_ADD_EQUIPMENT = "treino.academias.equipamentos"


def _gym_row_if_allowed(
    cursor, gym_id: int, request: Request, identity: security.Identity, resource: str, action: str
) -> tuple[bool, Dict[str, Any]]:
    """(permitido, linha da academia); linha vazia se a academia nao existe."""
    cursor.execute("SELECT owner_user_id FROM gyms WHERE id = %s", (gym_id,))
    row = cursor.fetchone() or {}
    allowed = owns_row_or_all(
        identity, permissions_for_request(request, identity), resource, action, row.get("owner_user_id")
    )
    return allowed, row


def can_write_gym_catalog(
    cursor, gym_id: int, request: Request, identity: security.Identity, resource: str, action: str
) -> bool:
    """Booleano da posse da academia: existe e (dono ou `resource` na `action` com
    escopo `todos`). Inexistente = False, sem erro (nao vaza existencia)."""
    allowed, row = _gym_row_if_allowed(cursor, gym_id, request, identity, resource, action)
    return bool(allowed and row)


def _assert_gym_equipment_catalog_writable(
    cursor,
    gym_id: int,
    request: Request,
    identity: security.Identity,
    action: str,
    resource: str = _RESOURCE_GYMS,
) -> None:
    """Posse da linha para POST/DELETE /gym-equipment-catalog (e vinculos de
    /gym-equipment): dono da academia ou `resource` (padrao `treino.academias`)
    na `action` da rota com escopo `todos`; 403 caso contrario (diferente de
    _assert_gym_writable, que usa 404 - aqui o gym_id ja veio explicito no payload).
    Academia inexistente conta como sem dono: quem nao tem escopo `todos` recebe
    403 igual ao de academia alheia (nao enumera ids); so quem tem `todos` recebe 404."""
    allowed, row = _gym_row_if_allowed(cursor, gym_id, request, identity, resource, action)
    if not allowed:
        raise HTTPException(status_code=403, detail=_LINK_FORBIDDEN_DETAIL)
    if not row:
        raise HTTPException(status_code=404, detail="gym_id não encontrado.")


@router.post("/gym-equipment-catalog")
def create_gym_equipment_catalog(
    request: Request,
    payload: GymEquipmentCatalogAddIn,
    identity: security.Identity = Depends(require_permission(_RESOURCE_GYM_ADD_EQUIPMENT, "editar")),
):
    gym_id = payload.gym_id
    equipment_id = payload.equipment_id

    with _connect() as conn:
        with conn.cursor() as cursor:
            # Autorizacao ANTES de olhar o equipamento: quem nao pode escrever
            # nao descobre se ele existe ou esta inativo.
            _assert_gym_equipment_catalog_writable(
                cursor, gym_id, request, identity, "editar", _RESOURCE_GYM_ADD_EQUIPMENT
            )

            cursor.execute("SELECT id, is_active FROM equipment WHERE id = %s", (equipment_id,))
            equipment = cursor.fetchone()
            if not equipment:
                raise HTTPException(status_code=404, detail="equipment_id não encontrado no catálogo.")
            if not equipment.get("is_active"):
                raise HTTPException(status_code=409, detail="Equipamento inativo no catálogo global.")

            cursor.execute(
                """
                INSERT INTO gym_equipment_catalog (gym_id, equipment_id)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE
                  is_active = 1
                """,
                (gym_id, equipment_id),
            )
            cursor.execute(
                "SELECT * FROM gym_equipment_catalog WHERE gym_id = %s AND equipment_id = %s",
                (gym_id, equipment_id),
            )
            row = cursor.fetchone()

            sync_gym_equipment_for_gym(conn, gym_id)

            # Aditivo: associacoes ativas do equipamento, lidas depois do sync.
            cursor.execute(
                "SELECT id, mapping_id, equipment_id FROM gym_equipment"
                " WHERE gym_id = %s AND equipment_id = %s AND is_active = 1 ORDER BY id",
                (gym_id, equipment_id),
            )
            links = [_row_jsonable(r) for r in cursor.fetchall()]

    return {"status": "ok", "item": _row_jsonable(row), "links": links}


@router.patch("/gym-equipment-catalog/{link_id}")
def update_gym_equipment_catalog_manufacturer(
    link_id: int,
    payload: GymEquipmentManufacturerIn,
    request: Request,
    identity: security.Identity = Depends(require_permission("treino.academias", "editar")),
):
    """Fabricante do aparelho NESTA academia (#188). So edita a linha existente:
    nao cria vinculo nem mexe em `is_active` (por isso nao e o upsert do POST,
    que reativa). Campo ausente nao altera; vazio/null volta ao padrao do catalogo."""
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT gym_id FROM gym_equipment_catalog WHERE id = %s", (link_id,))
            row = cursor.fetchone()
            if not row:
                raise _link_not_found(request, identity, "editar")

            _assert_gym_equipment_catalog_writable(cursor, row["gym_id"], request, identity, "editar")

            if "manufacturer" in payload.model_fields_set:
                cursor.execute(
                    "UPDATE gym_equipment_catalog SET manufacturer = %s WHERE id = %s",
                    (payload.manufacturer, link_id),
                )
            cursor.execute(
                f"""
                SELECT gec.id, gec.gym_id, gec.equipment_id, gec.is_active, {manufacturer_columns_sql()}
                FROM gym_equipment_catalog gec
                JOIN gyms gec_g ON gec_g.id = gec.gym_id
                JOIN equipment eq ON eq.id = gec.equipment_id
                WHERE gec.id = %s
                """,
                (link_id,),
            )
            updated = cursor.fetchone()

    return {"status": "ok", "item": _catalog_item(updated, lambda _owner: True)}


@router.delete("/gym-equipment-catalog/{link_id}")
def deactivate_gym_equipment_catalog(
    link_id: int,
    request: Request,
    identity: security.Identity = Depends(require_permission("treino.academias", "excluir")),
):
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT gym_id FROM gym_equipment_catalog WHERE id = %s", (link_id,))
            row = cursor.fetchone()
            if not row:
                raise _link_not_found(request, identity, "excluir")
            gym_id = row["gym_id"]

            _assert_gym_equipment_catalog_writable(cursor, gym_id, request, identity, "excluir")

            cursor.execute("UPDATE gym_equipment_catalog SET is_active = 0 WHERE id = %s", (link_id,))

            sync_gym_equipment_for_gym(conn, gym_id)

    return {"status": "ok", "id": link_id, "is_active": False}
