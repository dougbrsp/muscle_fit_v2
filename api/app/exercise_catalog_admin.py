"""CRUD admin-only do dominio exercicios/equipamentos reestruturado
(exercise_catalog, exercise_aliases, exercise_external_mappings,
exercise_muscle_contributions via reuso de muscle_contributions_router,
equipment_types), usado pela nova secao `/admin/dominio-exercicios` do
frontend.

Mesmo padrao de conexao/identidade/JSON de exercise_mapping_catalog.py e
gyms.py (pymysql direto, sem app.db). Autorizacao por permissao declarada
(`require_permission`): leitura `exercicios.catalogo`/ver, escrita
`admin.catalogos` (editar/excluir).

Este router NAO substitui exercise_mapping_catalog.py (que continua servindo
a tela legada /mapeamentos sobre a mesma exercise_catalog/exercise_aliases,
ja que os ids coincidem) — e aditivo, focado no catalogo canonico novo com
todos os campos (is_unilateral/is_compound, external mappings, ids legados
fundidos).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, create_model

from . import security
from .access import require_additional_permission, require_permission
from . import exercise_description_service
from .db import get_conn, is_duplicate_key_error
from .db_helpers import connect_or_503, DB_UNAVAILABLE_MYSQL, jsonable as _jsonable
from .domain import laboral as laboral_domain
from .domain import movement_patterns
from .domain.set_measures import MEASURE_UNKNOWN, item_validation_message, parse_measure
from .equipment_exercises import normalize_link_payload, normalize_load_convention_field, upsert_equipment_exercise
from .exercise_mapping_canonical import reclassify_after_catalog_change
from .exercise_mapping_catalog import contribution_role, contribution_weight, upsert_muscle_contribution_row
from .load_conventions import load_convention_select_expr
from .observability import log_event
from .training_safety_admin import (
    EquipmentExerciseSafetyIn,
    _ensure_codes as ensure_safety_codes,
    write_equipment_exercise_safety,
)

router = APIRouter(prefix="/exercises", tags=["exercise-catalog-admin"])
equipment_types_router = APIRouter(prefix="/equipment-types", tags=["equipment-types"])
external_mappings_router = APIRouter(prefix="/exercise-external-mappings", tags=["exercise-external-mappings"])


def _connect():
    return connect_or_503(get_conn, DB_UNAVAILABLE_MYSQL)


def _row_jsonable(row: Dict[str, Any]) -> Dict[str, Any]:
    return {key: _jsonable(value) for key, value in row.items()}


def _rows_jsonable(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [_row_jsonable(row) for row in rows]


def _clean_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def _clean_optional(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text in {"—", "-", "null", "None"}:
        return None
    return text


DEFAULT_MEASURE_FIELD = "default_measure"


def default_measure_value(value: Any) -> Optional[str]:
    """Núcleo puro de `clean_default_measure` (ValueError, mesma mensagem)."""
    if _clean_optional(value) is None:
        return None
    measure = parse_measure(value)
    if measure is None:
        raise ValueError(f"default_measure: {item_validation_message(MEASURE_UNKNOWN)}.")
    return measure.value


def clean_default_measure(value: Any) -> Optional[str]:
    """`exercise_catalog.default_measure` (089; Lote T2): sugestão de medida
    do exercício para o editor do Modelo. Vazio/None = sem sugestão (NULL);
    valor fora do vocabulário do dono (`set_measures.parse_measure`) = 400,
    nunca gravado."""
    try:
        return default_measure_value(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _store_default_measure(cursor, exercise_id: int, item: Dict[str, Any], value: Optional[str]) -> None:
    """Grava `default_measure` só quando o campo veio no payload (PUT parcial,
    como o resto; payload sem o campo não toca a coluna)."""
    if DEFAULT_MEASURE_FIELD not in item:
        return
    cursor.execute(
        "UPDATE exercise_catalog SET default_measure = %s WHERE id = %s",
        (value, exercise_id),
    )


def movement_value(value: Any) -> Optional[str]:
    """Núcleo puro de `clean_movement` (ValueError, mesma mensagem)."""
    text = _clean_optional(value)
    if text is None:
        return None
    label = movement_patterns.normalize_movement(text)
    if label is None:
        raise ValueError("movement: movimento desconhecido.")
    return label


def clean_movement(value: Any) -> Optional[str]:
    """`exercise_catalog.movement` (#460, ADR 0062): rótulo canônico do dono
    (`domain/movement_patterns.py`; aceita rótulo ou código). Vazio/None =
    NULL; fora da taxonomia = 422, nunca gravado."""
    try:
        return movement_value(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def laboral_values(item: Dict[str, Any]) -> Dict[str, Any]:
    """Núcleo puro de `clean_laboral_fields` (`LaboralDefaultError`, um
    `ValueError`, com a mensagem do dono)."""
    cleaned: Dict[str, Any] = {}
    if laboral_domain.FLAG_FIELD in item:
        cleaned[laboral_domain.FLAG_FIELD] = int(_clean_bool(item.get(laboral_domain.FLAG_FIELD), False))
    if laboral_domain.DEFAULT_SETS_FIELD in item:
        cleaned[laboral_domain.DEFAULT_SETS_FIELD] = laboral_domain.clean_default_sets(
            item.get(laboral_domain.DEFAULT_SETS_FIELD)
        )
    if laboral_domain.DEFAULT_REPS_FIELD in item:
        cleaned[laboral_domain.DEFAULT_REPS_FIELD] = laboral_domain.clean_default_reps(
            item.get(laboral_domain.DEFAULT_REPS_FIELD)
        )
    if laboral_domain.DEFAULT_LOAD_FIELD in item:
        cleaned[laboral_domain.DEFAULT_LOAD_FIELD] = laboral_domain.clean_default_load(
            item.get(laboral_domain.DEFAULT_LOAD_FIELD)
        )
    return cleaned


def clean_laboral_fields(item: Dict[str, Any]) -> Dict[str, Any]:
    """Flag `is_laboral` e padrões do laboral (099; M100) que vieram no
    payload, já validados pelo dono (`domain/laboral.py`); fora dos limites =
    400, nunca gravado. Campo ausente não entra (PUT parcial)."""
    try:
        return laboral_values(item)
    except laboral_domain.LaboralDefaultError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _store_laboral(cursor, exercise_id: int, cleaned: Dict[str, Any]) -> None:
    """Grava só os campos do laboral que vieram no payload (os nomes vêm da
    tupla fixa do dono, nunca do cliente)."""
    fields = [field for field in laboral_domain.CATALOG_FIELDS if field in cleaned]
    if not fields:
        return
    assignments = ", ".join(f"{field} = %s" for field in fields)
    cursor.execute(
        f"UPDATE exercise_catalog SET {assignments} WHERE id = %s",
        (*(cleaned[field] for field in fields), exercise_id),
    )


def _clean_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "sim", "ativo", "active"}:
        return True
    if text in {"0", "false", "no", "não", "nao", "inativo", "inactive"}:
        return False
    return default


def _require_exercise_exists(cursor, exercise_id: int) -> None:
    cursor.execute("SELECT id FROM exercise_catalog WHERE id = %s", (exercise_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")


# ---------------------------------------------------------------------------
# exercise_catalog: CRUD principal
# ---------------------------------------------------------------------------


@router.get("", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def list_exercises(
    query: str = Query(default=""),
    active_only: bool = Query(default=True),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
):

    where: List[str] = []
    params: List[Any] = []

    if active_only:
        where.append("ec.is_active = 1")

    if query:
        like = f"%{query}%"
        where.append(
            """
            (
                ec.name LIKE %s OR
                ec.keywords LIKE %s OR
                ec.movement LIKE %s OR
                ec.biomechanical_pattern LIKE %s OR
                ec.description LIKE %s
            )
            """
        )
        params.extend([like] * 5)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    count_sql = f"SELECT COUNT(*) AS total FROM exercise_catalog ec {where_sql}"

    sql = f"""
        SELECT ec.*
        FROM exercise_catalog ec
        {where_sql}
        ORDER BY ec.name
        LIMIT %s OFFSET %s
    """

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(count_sql, tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(sql, tuple(params) + (limit, offset))
            rows = cursor.fetchall()

    return {
        "query": query,
        "active_only": active_only,
        "limit": limit,
        "offset": offset,
        "total": total,
        "items": _rows_jsonable(rows),
    }


def _clean_name(item: Dict[str, Any]) -> str:
    name = _clean_text(item.get("name"))
    if not name:
        raise HTTPException(status_code=400, detail="name é obrigatório.")
    return name


class NameTakenError(HTTPException):
    """409 de nome repetido; a duplicacao acrescenta `atual` ao corpo."""


def _clean_new_exercise(item: Dict[str, Any]) -> tuple[str, Optional[str], Dict[str, Any], Optional[str]]:
    """`(name, default_measure, laboral, movement)` validados (400/422), sem I/O."""
    return (
        _clean_name(item),
        clean_default_measure(item.get(DEFAULT_MEASURE_FIELD)),
        clean_laboral_fields(item),
        clean_movement(item.get("movement")),
    )


def _insert_exercise(cursor, item: Dict[str, Any]) -> int:
    """Valida e insere um exercicio (com `default_measure` e laboral) e
    devolve o id novo. 409 para nome repetido. Usado pelo POST e pela
    duplicacao; quem chama faz o commit e o `reclassify`."""
    name, default_measure, laboral_fields, movement = _clean_new_exercise(item)

    try:
        cursor.execute(
            """
            INSERT INTO exercise_catalog (
                name, body_position, movement, trajectory, biomechanical_pattern,
                primary_joint, resistance_vector, keywords, description,
                is_active, is_unilateral, is_compound
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                name,
                _clean_optional(item.get("body_position")),
                movement,
                _clean_optional(item.get("trajectory")),
                _clean_optional(item.get("biomechanical_pattern")),
                _clean_optional(item.get("primary_joint")),
                _clean_optional(item.get("resistance_vector")),
                _clean_optional(item.get("keywords")),
                _clean_optional(item.get("description")),
                _clean_bool(item.get("is_active"), True),
                _clean_bool(item.get("is_unilateral"), False),
                item.get("is_compound") if item.get("is_compound") is None else _clean_bool(item.get("is_compound"), False),
            ),
        )
    except Exception as exc:
        if not is_duplicate_key_error(exc):
            raise
        raise NameTakenError(status_code=409, detail="Já existe um exercício com esse nome.") from exc

    exercise_id = cursor.lastrowid
    _store_default_measure(cursor, exercise_id, item, default_measure)
    _store_laboral(cursor, exercise_id, laboral_fields)
    return exercise_id


@router.post("", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def create_exercise(
    item: Dict[str, Any] = Body(...),
):

    _clean_new_exercise(item)  # 400 antes de abrir a conexao, como antes
    with _connect() as conn:
        with conn.cursor() as cursor:
            exercise_id = _insert_exercise(cursor, item)
            cursor.execute("SELECT * FROM exercise_catalog WHERE id = %s", (exercise_id,))
            row = cursor.fetchone()

    # Depois do commit: nome/keywords novos podem casar exercicios sem vinculo.
    reclassify_after_catalog_change("exercises.create")
    return {"status": "ok", "item": _row_jsonable(row)}


# Duplicacao (#467): corpo editado pelo cliente a partir do original. Campos
# desconhecidos sao ignorados, como no POST (`Dict`): `is_active` (a copia
# nasce ativa), `exercise_id` dos vinculos (sempre o novo), descricao de
# execucao, aliases e mapeamentos externos nao sao copiados.
class _DuplicateContributionIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    muscle_group_id: int
    # Validados pelo dono (`upsert_muscle_contribution_row`), com as mesmas
    # mensagens da rota PUT de contribuicao.
    role: Any = None
    stimulus_weight: Any = None
    fatigue_weight: Any = None


class _DuplicateEquipmentLinkIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Validados por `equipment_exercises.normalize_link_payload` e
    # `normalize_load_convention_field` (400).
    equipment_id: Any = None
    notes: Optional[str] = None
    load_convention: Optional[str] = None
    safety: Optional[EquipmentExerciseSafetyIn] = None


class _ExerciseDuplicateBase(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    body_position: Optional[str] = None
    movement: Optional[str] = None
    trajectory: Optional[str] = None
    biomechanical_pattern: Optional[str] = None
    primary_joint: Optional[str] = None
    resistance_vector: Optional[str] = None
    keywords: Optional[str] = None
    description: Optional[str] = None
    is_unilateral: Optional[bool] = None
    is_compound: Optional[bool] = None
    default_measure: Optional[str] = None
    muscle_contributions: List[_DuplicateContributionIn] = Field(default_factory=list)
    equipment_links: List[_DuplicateEquipmentLinkIn] = Field(default_factory=list)


# Campos do laboral (099) com os nomes do dono; validados por `clean_laboral_fields`.
ExerciseDuplicateIn = create_model(
    "ExerciseDuplicateIn",
    __base__=_ExerciseDuplicateBase,
    **{field: (Any, None) for field in laboral_domain.CATALOG_FIELDS},
)


def _duplicate_pendencias(exercise_id: int, payload: ExerciseDuplicateIn) -> tuple[list, Dict[str, Any], list]:
    """Valida o corpo inteiro pelos nucleos dos donos, sem I/O, e devolve
    `(links, item, pendencias)`. Cada pendencia leva o status que a rota ja
    devolvia; a primeira (na ordem de antes) decide o status e o `detail`."""
    pendencias: List[Dict[str, Any]] = []

    def check(campo: str, status: int, fn, *args):
        try:
            return fn(*args)
        except HTTPException as exc:
            pendencias.append({"campo": campo, "motivo": exc.detail, "status": exc.status_code})
        except ValueError as exc:
            pendencias.append({"campo": campo, "motivo": str(exc), "status": status})
        return None

    links = []
    for index, link in enumerate(payload.equipment_links):
        campo = f"equipment_links[{index}]"
        fields = link.model_dump(exclude_unset=True, exclude={"safety"})
        # `exercise_id` so satisfaz a validacao; o vinculo usa o id novo.
        normalized = check(campo, 400, normalize_link_payload, {**fields, "exercise_id": exercise_id})
        convention = check(f"{campo}.load_convention", 400, normalize_load_convention_field, fields)
        if link.safety is not None:
            check(f"{campo}.safety", 400, ensure_safety_codes, link.safety)
        if normalized is not None and convention is not None:
            equipment_id, _, notes, notes_provided = normalized
            links.append((equipment_id, notes, notes_provided, *convention, link.safety))

    item = payload.model_dump(exclude_unset=True, exclude={"muscle_contributions", "equipment_links"})
    # Mesma ordem de `_clean_new_exercise`.
    check("name", 400, _clean_name, item)
    check(DEFAULT_MEASURE_FIELD, 400, clean_default_measure, item.get(DEFAULT_MEASURE_FIELD))
    check("laboral", 400, clean_laboral_fields, item)
    check("movement", 422, clean_movement, item.get("movement"))
    # Mesmos nucleos e status de `clean_muscle_contribution`, campo a campo.
    for index, contribution in enumerate(payload.muscle_contributions):
        campo = f"muscle_contributions[{index}]"
        check(f"{campo}.role", 422, contribution_role, contribution.role)
        for field in ("stimulus_weight", "fatigue_weight"):
            check(f"{campo}.{field}", 422, contribution_weight, getattr(contribution, field), field)
    return links, item, pendencias


def _exercise_by_name(name: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, name, is_active FROM exercise_catalog WHERE name = %s", (name,))
            row = cursor.fetchone()
    return _row_jsonable(row) if row else None


@router.post("/{exercise_id}/duplicate")
def duplicate_exercise(
    exercise_id: int,
    payload: ExerciseDuplicateIn,
    request: Request,
    dry_run: bool = Query(default=False),
    identity: security.Identity = Depends(require_permission("admin.catalogos", "editar")),
):
    """Cria um exercicio novo a partir do corpo (copia editada do original),
    com contribuicoes musculares e vinculos com equipamento (e o override de
    seguranca do par), numa transacao so: qualquer erro desfaz tudo.
    `dry_run=true` (#453): previa sem escrita (`status: "previa"`). Erro de
    validacao: status e `detail` de antes + `pendencias` (todas); 409 + `atual`."""
    if any(link.safety is not None for link in payload.equipment_links):
        require_additional_permission(request, identity, "admin.seguranca_treino", "editar")

    links, item, pendencias = _duplicate_pendencias(exercise_id, payload)
    # So contagens e status no log: nada de nome nem texto livre.
    counts = {"contributions": len(payload.muscle_contributions), "equipment": len(links)}
    if dry_run:
        from .exercise_import import previa_da_duplicacao  # exercise_import importa este modulo

        log_event("catalog.duplicate", user_id=identity.user_id, status=200, dry_run=True, **counts)
        return previa_da_duplicacao(exercise_id, payload, item, links, pendencias)
    if pendencias:
        log_event("catalog.duplicate", user_id=identity.user_id, status=pendencias[0]["status"], dry_run=False, **counts)
        return JSONResponse(
            status_code=pendencias[0]["status"],
            content={
                "detail": pendencias[0]["motivo"],
                "pendencias": [{"campo": p["campo"], "motivo": p["motivo"], "tipo": "bloqueante"} for p in pendencias],
            },
        )

    try:
        with _connect() as conn:
            with conn.cursor() as cursor:
                _require_exercise_exists(cursor, exercise_id)
                new_id = _insert_exercise(cursor, item)
                for contribution in payload.muscle_contributions:
                    upsert_muscle_contribution_row(
                        cursor, new_id, contribution.muscle_group_id, contribution.model_dump()
                    )
            for equipment_id, notes, notes_provided, convention, convention_provided, safety in links:
                link_row = upsert_equipment_exercise(
                    conn, equipment_id, new_id, notes, notes_provided, convention, convention_provided
                )
                if safety is not None:
                    with conn.cursor() as cursor:
                        write_equipment_exercise_safety(cursor, int(link_row["id"]), safety, identity.user_id)
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM exercise_catalog WHERE id = %s", (new_id,))
                row = cursor.fetchone()
    except NameTakenError as exc:
        log_event("catalog.duplicate", user_id=identity.user_id, status=409, dry_run=False, **counts)
        # Depois do rollback: leitura curta de quem ja tem o nome (null numa corrida).
        return JSONResponse(
            status_code=409, content={"detail": exc.detail, "atual": _exercise_by_name(_clean_text(item.get("name")))}
        )

    # Depois do commit, uma vez: nome/contribuicoes novos mudam o matching.
    reclassificacao = reclassify_after_catalog_change("exercises.duplicate")
    log_event(
        "catalog.duplicate", user_id=identity.user_id, item_id=new_id, status=200, dry_run=False,
        reclassificacao=reclassificacao, **counts,
    )
    return {"status": "ok", "item": _row_jsonable(row)}


@router.put("/{exercise_id}")
def update_exercise(
    exercise_id: int,
    item: Dict[str, Any] = Body(...),
    identity: security.Identity = Depends(require_permission("admin.catalogos", "editar")),
):
    default_measure = clean_default_measure(item.get(DEFAULT_MEASURE_FIELD))
    laboral_fields = clean_laboral_fields(item)
    movement = clean_movement(item.get("movement"))  # ausente = None, mas só grava se veio

    with _connect() as conn:
        with conn.cursor() as cursor:
            _require_exercise_exists(cursor, exercise_id)

            cursor.execute("SELECT * FROM exercise_catalog WHERE id = %s", (exercise_id,))
            current = cursor.fetchone()

            def _pick(field: str, cleaner=_clean_optional):
                if field in item:
                    return cleaner(item.get(field))
                return current.get(field)

            name = _clean_text(item.get("name")) if "name" in item else current["name"]
            if not name:
                raise HTTPException(status_code=400, detail="name não pode ficar vazio.")

            is_active = _clean_bool(item.get("is_active"), bool(current["is_active"])) if "is_active" in item else bool(current["is_active"])
            is_unilateral = _clean_bool(item.get("is_unilateral"), bool(current.get("is_unilateral") or False)) if "is_unilateral" in item else bool(current.get("is_unilateral") or False)
            if "is_compound" in item:
                is_compound = None if item.get("is_compound") is None else _clean_bool(item.get("is_compound"), False)
            else:
                is_compound = current.get("is_compound")

            try:
                cursor.execute(
                    """
                    UPDATE exercise_catalog
                    SET name = %s,
                        body_position = %s,
                        movement = %s,
                        trajectory = %s,
                        biomechanical_pattern = %s,
                        primary_joint = %s,
                        resistance_vector = %s,
                        keywords = %s,
                        description = %s,
                        is_active = %s,
                        is_unilateral = %s,
                        is_compound = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (
                        name,
                        _pick("body_position"),
                        movement if "movement" in item else current.get("movement"),
                        _pick("trajectory"),
                        _pick("biomechanical_pattern"),
                        _pick("primary_joint"),
                        _pick("resistance_vector"),
                        _pick("keywords"),
                        _pick("description"),
                        is_active,
                        is_unilateral,
                        is_compound,
                        exercise_id,
                    ),
                )
            except Exception as exc:
                if not is_duplicate_key_error(exc):
                    raise
                raise HTTPException(status_code=409, detail="Já existe um exercício com esse nome.") from exc

            # `execution_description` (migracao 039) fica FORA do UPDATE acima
            # de proposito: gravar o texto e uma REVISAO HUMANA, que tambem
            # carimba `reviewed_by`/`reviewed_at` e limpa a etiqueta do modelo
            # (`exercise_description_service.store_manual_text`). Campo ausente
            # no payload = nada muda, como todo o resto deste PUT parcial.
            _store_default_measure(cursor, exercise_id, item, default_measure)
            _store_laboral(cursor, exercise_id, laboral_fields)

            if "execution_description" in item:
                exercise_description_service.store_manual_text(
                    cursor,
                    exercise_id,
                    item.get("execution_description"),
                    reviewer_user_id=identity.user_id,
                )

            cursor.execute("SELECT * FROM exercise_catalog WHERE id = %s", (exercise_id,))
            row = cursor.fetchone()

    reclassify_after_catalog_change("exercises.update")
    return {"status": "ok", "item": _row_jsonable(row)}


# ---------------------------------------------------------------------------
# exercise_catalog.execution_description: geracao pela OpenAI (migracao 039)
# ---------------------------------------------------------------------------


@router.get("/execution-descriptions/pending", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def count_pending_execution_descriptions(
    prompt_version: Optional[str] = Query(default=None),
):
    """Quantos exercicios ATIVOS ainda estao sem descricao de execucao.

    Existe para a tela de `/dominio-exercicios` poder dizer "86 exercícios sem
    descrição" ANTES de o admin disparar o backfill - cada item do lote e uma
    chamada de LLM paga, e ninguem deve apertar esse botao sem saber o
    tamanho da conta. Somente leitura: nao gera nada.

    Declarado ANTES de `GET /{exercise_id}` de proposito - o FastAPI casa
    rotas na ordem de declaracao, e `/{exercise_id}` engoliria
    `/execution-descriptions/pending` (e responderia 422, id nao inteiro).
    """

    with _connect() as conn:
        with conn.cursor() as cursor:
            pending = exercise_description_service.pending_count(
                cursor, prompt_version=_clean_optional(prompt_version)
            )
            cursor.execute("SELECT COUNT(*) AS total FROM exercise_catalog WHERE is_active = 1")
            total = int((cursor.fetchone() or {}).get("total") or 0)

    return {
        "pending": pending,
        "total_active": total,
        "max_batch": exercise_description_service.MAX_BATCH,
        "time_budget_seconds": exercise_description_service.BATCH_TIME_BUDGET_SECONDS,
        "prompt_version": exercise_description_service.EXEC_DESC_PROMPT_VERSION,
    }


@router.post("/execution-descriptions/generate-batch", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def generate_execution_descriptions_batch(
    payload: Dict[str, Any] = Body(default_factory=dict),
):
    """Gera a descricao de execucao de um LOTE de exercicios do catalogo.

    Este e o caminho de backfill do catalogo inteiro: chamar repetidamente ate
    `remaining` chegar a zero. O lote e limitado em itens (`MAX_BATCH`) e em
    TEMPO (`BATCH_TIME_BUDGET_SECONDS`), porque cada item e uma chamada de LLM
    e a rota roda sob o timeout de 29 s do API Gateway: quando o orcamento de
    tempo acaba, a resposta volta com `time_budget_exhausted: true` e o que
    nao foi tentado em `deferred` - e o chamador chama de novo.

    Cada item gerado e COMMITADO na hora (`commit=conn.commit`): se o gateway
    cortar o request no item seguinte, o que ja foi gerado - e pago - fica no
    catalogo, em vez de a transacao inteira ser descartada com a Lambda.

    Corpo (tudo opcional): `limit`, `exercise_ids` (ids explicitos),
    `force` (regera por cima do que ja existe, inclusive texto revisado por
    humano - use com cuidado), `prompt_version` (tambem regera o que saiu de
    uma versao de prompt DIFERENTE desta, desde que nao revisado a mao) e
    `model`.

    Rota ANTES de `/{exercise_id}` neste arquivo? Nao precisa: este endpoint e
    POST e nao existe `POST /exercises/{exercise_id}` para colidir.
    """

    prompt_version = _clean_optional(payload.get("prompt_version"))
    exercise_ids = payload.get("exercise_ids") or None
    if exercise_ids is not None and not isinstance(exercise_ids, list):
        raise HTTPException(status_code=400, detail="exercise_ids deve ser uma lista de ids.")
    try:
        limit = int(payload.get("limit") or exercise_description_service.MAX_BATCH)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="limit inválido.") from None

    with _connect() as conn:
        with conn.cursor() as cursor:
            result = exercise_description_service.generate_batch(
                cursor,
                limit=limit,
                exercise_ids=[int(value) for value in exercise_ids] if exercise_ids else None,
                force=_clean_bool(payload.get("force"), False),
                prompt_version=prompt_version,
                model=_clean_optional(payload.get("model")),
                # Persistencia item a item: nos dois backends (`db_dataapi`,
                # `db_pymysql`) `commit()` fecha a transacao aberta; o que
                # vier depois roda autocommitado e o commit implicito do
                # `with conn:` no fim vira no-op. Nada fica preso numa
                # transacao que a morte da Lambda descartaria.
                commit=conn.commit,
            )
    return {"status": "ok", **result}


@router.post("/{exercise_id}/execution-description/generate", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def generate_execution_description_for_exercise(
    exercise_id: int,
    payload: Dict[str, Any] = Body(default_factory=dict),
):
    """Gera (ou regera, com `force`) a descricao de execucao de UM exercicio.

    `409` quando ja existe descricao e `force` nao foi pedido - o texto pode
    ter sido revisado a mao, e sobrescrever calado seria apagar trabalho
    humano. `502` quando a OpenAI falha: o catalogo continua exatamente como
    estava.
    """

    with _connect() as conn:
        with conn.cursor() as cursor:
            _require_exercise_exists(cursor, exercise_id)
            result = exercise_description_service.generate_and_store(
                cursor,
                exercise_id,
                force=_clean_bool(payload.get("force"), False),
                model=_clean_optional(payload.get("model")),
            )
            if result["status"] == exercise_description_service.STATUS_FAILED:
                raise HTTPException(
                    status_code=502,
                    detail={"error": "execution_description_generation_failed", "message": result.get("error")},
                )
            if result["status"] == exercise_description_service.STATUS_SKIPPED:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "execution_description_already_generated",
                        "message": "Este exercício já tem descrição. Use force=true para regerar.",
                    },
                )
            cursor.execute("SELECT * FROM exercise_catalog WHERE id = %s", (exercise_id,))
            row = cursor.fetchone()

    return {"status": "ok", "generation": result, "item": _row_jsonable(row)}


@router.get("/{exercise_id}", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def get_exercise_detail(
    exercise_id: int,
):
    """Endpoint agregado: dados do exercício + aliases + mapeamentos externos +
    contribuições musculares + equipamentos vinculados + ids legados fundidos
    (exercise_legacy_id_map), para montar a tela de detalhe/edição em uma
    única chamada."""

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM exercise_catalog WHERE id = %s", (exercise_id,))
            exercise = cursor.fetchone()
            if not exercise:
                raise HTTPException(status_code=404, detail="Exercício não encontrado.")

            cursor.execute(
                "SELECT id, exercise_id, alias, source, created_at FROM exercise_aliases WHERE exercise_id = %s ORDER BY alias",
                (exercise_id,),
            )
            aliases = cursor.fetchall()

            cursor.execute(
                """
                SELECT id, exercise_id, provider, external_id, external_name, mapping_status, source, notes, is_active, created_at, updated_at
                FROM exercise_external_mappings
                WHERE exercise_id = %s
                ORDER BY provider, external_name
                """,
                (exercise_id,),
            )
            external_mappings = cursor.fetchall()

            cursor.execute(
                """
                SELECT emc.id, emc.exercise_id, emc.muscle_group_id, mg.name AS muscle_group_name,
                       emc.role, emc.stimulus_weight, emc.fatigue_weight, emc.is_active
                FROM exercise_muscle_contributions emc
                JOIN muscle_groups mg ON mg.id = emc.muscle_group_id
                WHERE emc.exercise_id = %s AND emc.is_active = 1
                ORDER BY FIELD(emc.role, 'PRIMARY', 'SECONDARY', 'STABILIZER'), mg.name
                """,
                (exercise_id,),
            )
            muscle_contributions = cursor.fetchall()

            # Mesma expressao do dono (`load_conventions`): NULL sem a migracao 045.
            cursor.execute(
                f"""
                SELECT eqex.id, eqex.equipment_id, eq.name AS equipment_name, eqex.is_preferred, eqex.is_active, eqex.notes,
                       {load_convention_select_expr(cursor)} AS load_convention,
                       (CASE WHEN eq.photo_path IS NOT NULL THEN CONCAT('https://app.musclefit.com.br/', eq.photo_path) ELSE NULL END) AS photo_url
                FROM equipment_exercises eqex
                JOIN equipment eq ON eq.id = eqex.equipment_id
                WHERE eqex.exercise_id = %s AND eqex.is_active = 1
                ORDER BY eq.name
                """,
                (exercise_id,),
            )
            equipment_links = cursor.fetchall()

            cursor.execute(
                "SELECT old_exercise_id FROM exercise_legacy_id_map WHERE canonical_exercise_id = %s AND old_exercise_id != %s ORDER BY old_exercise_id",
                (exercise_id, exercise_id),
            )
            legacy_ids = [row["old_exercise_id"] for row in cursor.fetchall()]

    return {
        "exercise": _row_jsonable(exercise),
        "aliases": _rows_jsonable(aliases),
        "external_mappings": _rows_jsonable(external_mappings),
        "muscle_contributions": _rows_jsonable(muscle_contributions),
        "equipment_links": _rows_jsonable(equipment_links),
        "legacy_ids_merged": legacy_ids,
    }


# ---------------------------------------------------------------------------
# exercise_aliases (exercise_catalog)
# ---------------------------------------------------------------------------


def insert_alias(cursor, exercise_id: int, alias: str, source: Optional[str]) -> int:
    """Insere um apelido e devolve o id (409 se repetido). Usado pelo POST e
    pelo import (#453); quem chama faz o commit e o `reclassify`."""
    try:
        cursor.execute(
            "INSERT INTO exercise_aliases (exercise_id, alias, source) VALUES (%s, %s, %s)",
            (exercise_id, alias, source),
        )
    except Exception as exc:
        # So UNIQUE (exercise_id, alias), como na Aurora (029): o mesmo
        # apelido em OUTRO exercicio e aceito (decisao 2026-09-14).
        if not is_duplicate_key_error(exc):
            raise
        raise HTTPException(status_code=409, detail="Este apelido já está cadastrado para este exercício.") from exc
    return cursor.lastrowid


@router.get("/{exercise_id}/aliases", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def list_exercise_aliases(
    exercise_id: int,
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            _require_exercise_exists(cursor, exercise_id)
            cursor.execute(
                "SELECT id, exercise_id, alias, source, created_at FROM exercise_aliases WHERE exercise_id = %s ORDER BY alias",
                (exercise_id,),
            )
            rows = cursor.fetchall()

    return {"items": _rows_jsonable(rows)}


@router.post("/{exercise_id}/aliases", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def create_exercise_alias(
    exercise_id: int,
    item: Dict[str, Any] = Body(...),
):

    alias = _clean_text(item.get("alias"))
    if not alias:
        raise HTTPException(status_code=400, detail="alias é obrigatório.")
    source = _clean_optional(item.get("source"))

    with _connect() as conn:
        with conn.cursor() as cursor:
            _require_exercise_exists(cursor, exercise_id)
            alias_id = insert_alias(cursor, exercise_id, alias, source)
            cursor.execute(
                "SELECT id, exercise_id, alias, source, created_at FROM exercise_aliases WHERE id = %s",
                (alias_id,),
            )
            row = cursor.fetchone()

    reclassify_after_catalog_change("exercises.aliases.create")
    return {"status": "ok", "item": _row_jsonable(row)}


@router.delete("/aliases/{alias_id}", dependencies=[Depends(require_permission("admin.catalogos", "excluir"))])
def delete_exercise_alias(
    alias_id: int,
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM exercise_aliases WHERE id = %s", (alias_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Apelido não encontrado.")

    return {"status": "ok", "id": alias_id}


# ---------------------------------------------------------------------------
# exercise_external_mappings
# ---------------------------------------------------------------------------


@router.get("/{exercise_id}/external-mappings", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def list_exercise_external_mappings(
    exercise_id: int,
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            _require_exercise_exists(cursor, exercise_id)
            cursor.execute(
                """
                SELECT id, exercise_id, provider, external_id, external_name, mapping_status, source, notes, is_active, created_at, updated_at
                FROM exercise_external_mappings
                WHERE exercise_id = %s
                ORDER BY provider, external_name
                """,
                (exercise_id,),
            )
            rows = cursor.fetchall()

    return {"items": _rows_jsonable(rows)}


def insert_external_mapping(cursor, exercise_id: int, item: Dict[str, Any]) -> int:
    """Insere um mapeamento externo (provider e external_name ja validados
    por quem chama) e devolve o id. Usado pelo POST e pelo import (#453)."""
    cursor.execute(
        """
        INSERT INTO exercise_external_mappings (
            exercise_id, provider, external_id, external_name, mapping_status, source, notes, is_active
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            exercise_id,
            _clean_text(item.get("provider")),
            _clean_optional(item.get("external_id")),
            _clean_text(item.get("external_name")),
            _clean_text(item.get("mapping_status"), "CONFIRMED"),
            _clean_optional(item.get("source")),
            _clean_optional(item.get("notes")),
            _clean_bool(item.get("is_active"), True),
        ),
    )
    return cursor.lastrowid


@router.post("/{exercise_id}/external-mappings", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def create_exercise_external_mapping(
    exercise_id: int,
    item: Dict[str, Any] = Body(...),
):

    provider = _clean_text(item.get("provider"))
    external_name = _clean_text(item.get("external_name"))
    if not provider:
        raise HTTPException(status_code=400, detail="provider é obrigatório.")
    if not external_name:
        raise HTTPException(status_code=400, detail="external_name é obrigatório.")

    with _connect() as conn:
        with conn.cursor() as cursor:
            _require_exercise_exists(cursor, exercise_id)
            mapping_row_id = insert_external_mapping(cursor, exercise_id, item)
            cursor.execute(
                "SELECT * FROM exercise_external_mappings WHERE id = %s",
                (mapping_row_id,),
            )
            row = cursor.fetchone()

    reclassify_after_catalog_change("exercises.external_mappings.create")
    return {"status": "ok", "item": _row_jsonable(row)}


@router.put("/external-mappings/{mapping_row_id}", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def update_exercise_external_mapping(
    mapping_row_id: int,
    item: Dict[str, Any] = Body(...),
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM exercise_external_mappings WHERE id = %s", (mapping_row_id,))
            current = cursor.fetchone()
            if not current:
                raise HTTPException(status_code=404, detail="Mapeamento externo não encontrado.")

            cursor.execute(
                """
                UPDATE exercise_external_mappings
                SET provider = %s,
                    external_id = %s,
                    external_name = %s,
                    mapping_status = %s,
                    source = %s,
                    notes = %s,
                    is_active = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (
                    _clean_text(item.get("provider"), current["provider"]),
                    item.get("external_id") if "external_id" in item else current["external_id"],
                    _clean_text(item.get("external_name"), current["external_name"]),
                    _clean_text(item.get("mapping_status"), current["mapping_status"]),
                    item.get("source") if "source" in item else current["source"],
                    item.get("notes") if "notes" in item else current["notes"],
                    _clean_bool(item.get("is_active"), bool(current["is_active"])) if "is_active" in item else bool(current["is_active"]),
                    mapping_row_id,
                ),
            )
            cursor.execute("SELECT * FROM exercise_external_mappings WHERE id = %s", (mapping_row_id,))
            row = cursor.fetchone()

    reclassify_after_catalog_change("exercises.external_mappings.update")
    return {"status": "ok", "item": _row_jsonable(row)}


@router.delete("/external-mappings/{mapping_row_id}", dependencies=[Depends(require_permission("admin.catalogos", "excluir"))])
def delete_exercise_external_mapping(
    mapping_row_id: int,
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM exercise_external_mappings WHERE id = %s", (mapping_row_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Mapeamento externo não encontrado.")

    return {"status": "ok", "id": mapping_row_id}


# ---------------------------------------------------------------------------
# exercise_external_mappings: listagem FLAT (uma linha por mapeamento, nao
# agrupada por exercicio), usada pela tela /mapeamentos ("Mapeamentos
# Externos"). Complementa o GET por-exercicio acima, que continua servindo a
# tela de detalhe de /admin/dominio-exercicios.
#
# Escrita (POST/PUT/DELETE) continua nas rotas por-exercicio ja existentes:
#   POST   /exercises/{exercise_id}/external-mappings
#   PUT    /exercises/external-mappings/{id}
#   DELETE /exercises/external-mappings/{id}
# ---------------------------------------------------------------------------


@external_mappings_router.get("", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def list_external_mappings_flat(
    query: str = Query(default=""),
    provider: str = Query(default=""),
    active_only: bool = Query(default=True),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
):

    where: List[str] = []
    params: List[Any] = []

    if active_only:
        where.append("exm.is_active = 1")

    if provider:
        where.append("exm.provider = %s")
        params.append(provider)

    if query:
        like = f"%{query}%"
        where.append("(ec.name LIKE %s OR exm.external_name LIKE %s OR exm.external_id LIKE %s)")
        params.extend([like] * 3)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    count_sql = f"""
        SELECT COUNT(*) AS total
        FROM exercise_external_mappings exm
        JOIN exercise_catalog ec ON ec.id = exm.exercise_id
        {where_sql}
    """

    sql = f"""
        SELECT
            exm.id,
            exm.exercise_id,
            ec.name AS exercise_name,
            ec.is_active AS exercise_is_active,
            exm.provider,
            exm.external_id,
            exm.external_name,
            exm.mapping_status,
            exm.source,
            exm.notes,
            exm.is_active,
            exm.created_at,
            exm.updated_at
        FROM exercise_external_mappings exm
        JOIN exercise_catalog ec ON ec.id = exm.exercise_id
        {where_sql}
        ORDER BY ec.name, exm.provider, exm.external_name
        LIMIT %s OFFSET %s
    """

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(count_sql, tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(sql, tuple(params) + (limit, offset))
            rows = cursor.fetchall()

    return {
        "query": query,
        "provider": provider,
        "active_only": active_only,
        "limit": limit,
        "offset": offset,
        "total": total,
        "items": _rows_jsonable(rows),
    }


@external_mappings_router.get("/providers", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def list_external_mapping_providers(
):
    """Providers distintos existentes, para popular o filtro da tela."""

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT provider, COUNT(*) AS count
                FROM exercise_external_mappings
                GROUP BY provider
                ORDER BY provider
                """
            )
            rows = cursor.fetchall()

    return {"items": _rows_jsonable(rows)}


# ---------------------------------------------------------------------------
# equipment_types: CRUD simples (8 linhas hoje)
# ---------------------------------------------------------------------------


@equipment_types_router.get("", dependencies=[Depends(require_permission("exercicios.catalogo", "ver"))])
def list_equipment_types(
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM equipment_types ORDER BY name")
            rows = cursor.fetchall()

    return {"items": _rows_jsonable(rows)}


@equipment_types_router.post("", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def create_equipment_type(
    item: Dict[str, Any] = Body(...),
):

    code = _clean_text(item.get("code")).upper()
    name = _clean_text(item.get("name"))
    if not code:
        raise HTTPException(status_code=400, detail="code é obrigatório.")
    if not name:
        raise HTTPException(status_code=400, detail="name é obrigatório.")

    with _connect() as conn:
        with conn.cursor() as cursor:
            try:
                cursor.execute(
                    "INSERT INTO equipment_types (code, name, description) VALUES (%s, %s, %s)",
                    (code, name, _clean_optional(item.get("description"))),
                )
            except Exception as exc:
                if not is_duplicate_key_error(exc):
                    raise
                raise HTTPException(status_code=409, detail="Já existe um tipo de equipamento com esse código/nome.") from exc

            type_id = cursor.lastrowid
            cursor.execute("SELECT * FROM equipment_types WHERE id = %s", (type_id,))
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


@equipment_types_router.put("/{type_id}", dependencies=[Depends(require_permission("admin.catalogos", "editar"))])
def update_equipment_type(
    type_id: int,
    item: Dict[str, Any] = Body(...),
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM equipment_types WHERE id = %s", (type_id,))
            current = cursor.fetchone()
            if not current:
                raise HTTPException(status_code=404, detail="Tipo de equipamento não encontrado.")

            try:
                cursor.execute(
                    """
                    UPDATE equipment_types
                    SET code = %s, name = %s, description = %s
                    WHERE id = %s
                    """,
                    (
                        _clean_text(item.get("code"), current["code"]).upper(),
                        _clean_text(item.get("name"), current["name"]),
                        item.get("description") if "description" in item else current["description"],
                        type_id,
                    ),
                )
            except Exception as exc:
                if not is_duplicate_key_error(exc):
                    raise
                raise HTTPException(status_code=409, detail="Já existe um tipo de equipamento com esse código/nome.") from exc

            cursor.execute("SELECT * FROM equipment_types WHERE id = %s", (type_id,))
            row = cursor.fetchone()

    return {"status": "ok", "item": _row_jsonable(row)}


@equipment_types_router.delete("/{type_id}", dependencies=[Depends(require_permission("admin.catalogos", "excluir"))])
def delete_equipment_type(
    type_id: int,
):

    with _connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS total FROM equipment WHERE equipment_type_id = %s", (type_id,))
            in_use = cursor.fetchone()["total"]
            if in_use:
                raise HTTPException(
                    status_code=409,
                    detail=f"Tipo em uso por {in_use} equipamento(s); remova a associação antes de excluir.",
                )

            cursor.execute("DELETE FROM equipment_types WHERE id = %s", (type_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Tipo de equipamento não encontrado.")

    return {"status": "ok", "id": type_id}
