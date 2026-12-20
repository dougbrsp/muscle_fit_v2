"""Fontes externas do catálogo de alimentos (plano de nutrição §8.1, §10 e §13,
Lote L3b): código de barras pelo Open Food Facts e busca/importação do USDA
FoodData Central. Vive na api-core (`{proxy+}`): só ela recebe a chave do USDA
(`USDA_API_KEY_SECRET_ARN` -> `secrets_bootstrap` -> `USDA_API_KEY`).

Rotas (prefixo `/nutrition/foods`):
- `GET  /barcode/{ean}`         GTIN validado pelo motor -> cache (`food_items`,
                                `source='off'`, `source_id` = GTIN canônico) ->
                                senão, limite diário do motor
                                (`OFF_LOOKUPS_PER_USER_DAY`, 429) -> OFF ->
                                PRÉVIA NÃO GRAVADA (`persisted: false`, sem id; ADR
                                0058). Cache/alimento existente: `persisted: true`.
                                404 se o OFF não conhece o código; 422 se o produto
                                não passa nas regras do catálogo
- `POST /barcode/{ean}`         confirmação: corpo do cadastro (`FoodItemIn`) com os
                                valores revisados -> grava PÚBLICO e EDITÁVEL (cadastro
                                comum `source='user'`, sem dono; não é `source='off'`),
                                sem chamar o OFF; aplica a cota diária (429
                                `off_daily_limit`); 409 `barcode_already_registered`
                                se o código já existe
- `GET  /usda/search?q=`        proxy da busca do FDC (só Foundation e SR Legacy):
                                nome em inglês, fdcId, tipo de dado e os campos
                                por 100 g mapeados pelo motor
- `POST /usda/{fdc_id}/import`  detalhe do FDC -> motor -> grava PÚBLICO
                                (`source='usda'`, `source_id` = fdcId, citação);
                                idempotente pelo `UNIQUE (source, source_id)`:
                                201 ao criar, 200 se já existia

- `GET  /fatsecret/search?q=`   busca por nome na FatSecret (edição Basic, #618): `{query, total_hits, items,
                                unavailable, attribution}`; sem credencial, teto diário, limite de uso ou
                                qualquer falha: lista vazia com `unavailable: true`, nunca 5xx
- `POST /fatsecret/{food_id}/import`  `food.get` -> motor (porção métrica -> base 100 g/ml) -> grava PÚBLICO
                                (`source='fatsecret'`, `source_id` = food_id, porção na citação); 201/200

Regra dos motores (`docs/motores/FONTES_DA_VERDADE.md` §3.7 e §49): GTIN, limite
diário, tipos de dado do USDA, ids/chaves de nutriente, conversões, energia,
citação e licença são de `domain/nutrition/external_sources` e `catalog`; textos
de `labels`; "hoje" do usuário é de `time_windows`. Esta camada só monta o SQL,
chama o cliente HTTP (`external_food_sources`, timeout curto, erros -> 502/503/
504/404) e devolve o que o motor decidiu. Sem chave do USDA: 503
`usda_not_configured`. Tabelas ausentes: 503 citando a 080/081.

A conexão com o banco NUNCA fica aberta durante a chamada externa (até
`EXTERNAL_HTTP_TIMEOUT_SECONDS`): lê cache e contagem, fecha, chama a fonte,
abre de novo para gravar. Duas consultas simultâneas do mesmo código gravam uma
linha só (`ON DUPLICATE KEY UPDATE` sem efeito + releitura pela chave única).
"""

from __future__ import annotations

from typing import Any, Callable, Optional, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response

from . import external_food_sources as ext
from .access import EffectivePermissions, require_permission
from .access.deps import permissions_for_request
from .domain.nutrition import catalog
from .domain.nutrition import external_sources as fontes
from .domain.nutrition import labels as nutrition_labels
from .domain.nutrition.catalog import FoodSource
from .intelligence.dashboard.time_windows import user_day_start_db_for
from .nutrition_access import can_view_food
from .nutrition_foods import (
    FOOD_COLUMNS, FOODS, INSERT_FOOD_SQL, _barcode_conflict, _connect, _error, _fetch_food, _validated_write_values,
    food_by_barcode, food_public,
)
from .nutrition_schema import require_food_tables
from .request_models import FoodItemIn
from .security import Identity

router = APIRouter(prefix="/nutrition/foods", tags=["nutrition"])

T = TypeVar("T")

FOOD_BY_SOURCE_SQL = f"SELECT {', '.join(FOOD_COLUMNS)} FROM {FOODS} WHERE source = %s AND source_id = %s"
# Início do SEU dia: relógio do banco, `time_windows.user_day_start_db`.
# Confirmações do usuário hoje: linhas públicas com código de barras (critério do motor).
OFF_LOOKUPS_TODAY_SQL = (
    f"SELECT COUNT(*) AS n FROM {FOODS} WHERE source = %s AND owner_user_id IS NULL AND barcode IS NOT NULL "
    "AND created_by = %s AND created_at >= %s"
)

# Importações FatSecret do usuário hoje (público, `created_by`): só a importação nova grava linha.
FATSECRET_IMPORTS_TODAY_SQL = (
    f"SELECT COUNT(*) AS n FROM {FOODS} WHERE source = %s AND owner_user_id IS NULL AND created_by = %s "
    "AND created_at >= %s"
)

# Colunas gravadas pela importação, na ordem. Público (`owner_user_id` NULL):
# dado da fonte, igual para todos.
_IMPORT_COLUMNS: tuple[str, ...] = (
    "source", "source_id", "source_version", "barcode", "name", "name_normalized", "brand", "category", "basis",
    *catalog.PER_100_FIELDS, *catalog.SERVING_FIELDS, "license", "citation", "created_by",
)
INSERT_EXTERNAL_FOOD_SQL = (
    f"INSERT INTO {FOODS} ({', '.join(_IMPORT_COLUMNS)}, owner_user_id, is_active) "
    f"VALUES ({', '.join(['%s'] * len(_IMPORT_COLUMNS))}, NULL, 1) "
    "ON DUPLICATE KEY UPDATE id = id"
)

# Tamanho das colunas de texto (espelho do DDL da 080): o texto da fonte é cortado.
_TEXT_COLUMN_MAX: dict[str, int] = {
    "name": 255, "name_normalized": 255, "brand": 120, "category": 120, "household_measure": 120,
    "source_version": 32, "license": 255, "citation": 500,
}


def _clip(column: str, value: Optional[str]) -> Optional[str]:
    limite = _TEXT_COLUMN_MAX.get(column)
    if value is None or limite is None:
        return value
    return value[:limite]


def _external(call: Callable[[], T]) -> T:
    """Chama a fonte; a falha vira a resposta HTTP que o cliente já decidiu."""
    try:
        return call()
    except ext.ExternalSourceError as exc:
        raise _error(exc.status_code, exc.code, exc.message, source=exc.source) from None


def _food_by_source(cur: Any, source: FoodSource, source_id: str) -> Optional[dict[str, Any]]:
    cur.execute(FOOD_BY_SOURCE_SQL, (source.value, source_id))
    return cur.fetchone()


def _off_day_start(conn: Any, user_id: int) -> Any:
    """Início do dia do usuário (no fuso dele) no relógio do banco."""
    return user_day_start_db_for(conn, user_id)


def _off_lookups_today(conn: Any, cur: Any, user_id: int) -> int:
    """Confirmações do usuário hoje: fonte contada pelo motor (`OFF_LOOKUP_COUNTED_SOURCE`); público + barcode é SQL desta rota."""
    cur.execute(OFF_LOOKUPS_TODAY_SQL,
                (fontes.OFF_LOOKUP_COUNTED_SOURCE.value, int(user_id), _off_day_start(conn, user_id)))
    linha = cur.fetchone() or {}
    return int(linha.get("n") or 0)


def _daily_limit_error() -> HTTPException:
    return _error(
        429,
        fontes.ERR_OFF_DAILY_LIMIT,
        nutrition_labels.limitation_label(fontes.ERR_OFF_DAILY_LIMIT),
        limit=fontes.OFF_LOOKUPS_PER_USER_DAY,
    )


def _row_validation(row: dict[str, Any]) -> catalog.FoodValidation:
    """Avisos do catálogo (Atwater, subtotal) sobre o que ficou gravado."""
    return catalog.validate_food_values(row, row.get("basis"), required=catalog.EXTERNAL_REQUIRED_PER_100_FIELDS)


def _external_food_response(
    row: dict[str, Any], identity: Identity, permissoes: EffectivePermissions, **extra: Any
) -> dict[str, Any]:
    if not row.get("is_active") or not can_view_food(identity, permissoes, row):
        raise _error(404, "food_not_found", "Alimento não encontrado.")
    validacao = _row_validation(row)
    return {
        **food_public(row, identity, permissoes),
        "warnings": nutrition_labels.limitation_items(validacao.warnings),
        "atwater": validacao.atwater.to_dict() if validacao.atwater else None,
        **extra,
    }


def _invalid_external_food(alimento: fontes.ExternalFood) -> HTTPException:
    return _error(
        422,
        "invalid_external_food",
        "Os dados da fonte externa não passam nas regras do catálogo; cadastre o alimento manualmente.",
        source=alimento.source.value,
        errors=nutrition_labels.limitation_items(alimento.errors),
    )


def _insert_values(alimento: fontes.ExternalFood, user_id: int) -> tuple[Any, ...]:
    valores: dict[str, Any] = {
        "source": alimento.source.value,
        "source_id": alimento.source_id,
        "source_version": alimento.source_version,
        "barcode": alimento.barcode,
        "name": alimento.name,
        "name_normalized": alimento.name_normalized,
        "brand": alimento.brand,
        "category": alimento.category,
        "basis": alimento.basis.value,
        **{campo: alimento.values.get(campo) for campo in catalog.PER_100_FIELDS},
        "serving_size": alimento.values.get("serving_size"),
        "household_measure": alimento.household_measure,
        "servings_per_package": alimento.values.get("servings_per_package"),
        "license": alimento.license,
        "citation": alimento.citation,
        "created_by": int(user_id),
    }
    return tuple(_clip(coluna, valores[coluna]) if isinstance(valores[coluna], str) else valores[coluna]
                 for coluna in _IMPORT_COLUMNS)


def _save(alimento: fontes.ExternalFood, identity: Identity) -> dict[str, Any]:
    """Grava (sem efeito se a chave já existe) e relê pela chave única."""
    with _connect() as conn:
        with conn.cursor() as cur:
            require_food_tables(cur)
            cur.execute(INSERT_EXTERNAL_FOOD_SQL, _insert_values(alimento, int(identity.user_id)))
            linha = _food_by_source(cur, alimento.source, alimento.source_id)
    if linha is None:  # pragma: no cover - defesa: a linha acabou de ser gravada
        raise _error(500, "food_insert_failed", "Alimento não encontrado após gravar.")
    return linha


# ---------------------------------------------------------------------------
# Open Food Facts: código de barras
# ---------------------------------------------------------------------------


@router.get("/barcode/{ean}")
def lookup_barcode(
    request: Request,
    ean: str = Path(..., min_length=1, max_length=32),
    identity: Identity = Depends(require_permission("nutricao.alimentos", "ver")),
):
    permissoes = permissions_for_request(request, identity)
    codigo = fontes.normalize_gtin(ean)
    if codigo is None:
        raise _error(400, fontes.ERR_INVALID_BARCODE, nutrition_labels.limitation_label(fontes.ERR_INVALID_BARCODE))
    usadas = 0
    with _connect() as conn:
        with conn.cursor() as cur:
            require_food_tables(cur)
            linha = _food_by_source(cur, FoodSource.OFF, codigo)
            # Linha do OFF desativada (ou invisível ao usuário): não serve de cache, mas também não pode
            # esconder um cadastro local do mesmo EAN nem impedir a oferta de cadastro na tela.
            off_indisponivel = linha is not None and not (linha.get("is_active") and can_view_food(identity, permissoes, linha))
            if linha is None or off_indisponivel:
                # N3: o EAN cadastrado à mão (ou por outra fonte) também é cache; não gasta consulta ao OFF.
                linha = food_by_barcode(cur, codigo, int(identity.user_id))
            if linha is None and not off_indisponivel:
                usadas = _off_lookups_today(conn, cur, int(identity.user_id))
    if linha is None and off_indisponivel:
        raise _error(404, "food_not_found", "Produto indisponível no catálogo para este código.")
    if linha is not None:
        return _external_food_response(linha, identity, permissoes, from_cache=True, persisted=True)
    if not fontes.off_lookup_allowed(usadas):
        raise _daily_limit_error()
    produto = _external(lambda: ext.off_product(codigo, fields=fontes.OFF_PRODUCT_FIELDS))
    alimento = fontes.map_off_product(produto, codigo)
    if not alimento.ok:
        raise _invalid_external_food(alimento)
    return _off_preview(alimento)


def _off_preview(alimento: fontes.ExternalFood) -> dict[str, Any]:
    """Prévia do OFF, NÃO gravada: a tela revisa e só o POST de confirmação grava (ADR 0058)."""
    v = alimento.values
    return {
        "persisted": False,
        "from_cache": False,
        "id": None,
        "source": alimento.source.value,
        "source_id": alimento.source_id,
        "source_version": alimento.source_version,
        "barcode": alimento.barcode,
        "name": alimento.name,
        "brand": alimento.brand,
        "category": alimento.category,
        "basis": alimento.basis.value,
        "per_100": {campo: v.get(campo) for campo in catalog.PER_100_FIELDS},
        "serving": {
            "serving_size": v.get("serving_size"),
            "household_measure": alimento.household_measure,
            "servings_per_package": v.get("servings_per_package"),
        },
        "license": alimento.license,
        "citation": alimento.citation,
        "warnings": nutrition_labels.limitation_items(alimento.validation.warnings),
        "atwater": alimento.validation.atwater.to_dict() if alimento.validation.atwater else None,
    }


@router.post("/barcode/{ean}", status_code=201)
def confirm_barcode_food(
    request: Request,
    payload: FoodItemIn,
    ean: str = Path(..., min_length=1, max_length=32),
    identity: Identity = Depends(require_permission("nutricao.alimentos", "editar")),
):
    """Grava o produto com os valores CONFIRMADOS pelo usuário como cadastro comum PÚBLICO e editável
    (`source='user'`, sem dono; admin com `admin.catalogos`/editar corrige depois). Não chama o OFF.
    A cota diária vale aqui (429), pois é a gravação que conta."""
    permissoes = permissions_for_request(request, identity)
    codigo = fontes.normalize_gtin(ean)
    if codigo is None:
        raise _error(400, fontes.ERR_INVALID_BARCODE, nutrition_labels.limitation_label(fontes.ERR_INVALID_BARCODE))
    valores, _validacao = _validated_write_values(payload)
    with _connect() as conn:
        with conn.cursor() as cur:
            require_food_tables(cur)
            existente = food_by_barcode(cur, codigo, int(identity.user_id))
            if existente is not None:
                raise _barcode_conflict(existente)
            if not fontes.off_lookup_allowed(_off_lookups_today(conn, cur, int(identity.user_id))):
                raise _daily_limit_error()
            # shortcut: `barcode` não é UNIQUE; duas confirmações simultâneas do mesmo código podem gravar duas
            # linhas (a leitura seguinte devolve a de menor id). Subir para índice único se a corrida aparecer.
            cur.execute(
                INSERT_FOOD_SQL,
                (catalog.USER_ENTRY_SOURCE.value, codigo, *valores, fontes.barcode_confirmation_owner(int(identity.user_id)),
                 int(identity.user_id)),
            )
            novo_id = cur.lastrowid
            if not novo_id:  # pragma: no cover - defesa: Data API sempre devolve o id gerado
                raise _error(500, "food_insert_failed", "Alimento não encontrado após gravar.")
            linha = _fetch_food(cur, int(novo_id), identity, permissoes)
    return _external_food_response(linha, identity, permissoes, from_cache=False, persisted=True)


# ---------------------------------------------------------------------------
# USDA FoodData Central: busca e importação
# ---------------------------------------------------------------------------


@router.get("/usda/search")
def search_usda(
    q: str = Query(..., min_length=1, max_length=120),
    identity: Identity = Depends(require_permission("nutricao.alimentos", "ver")),
):
    _external(ext.ensure_usda_configured)
    termo = " ".join(q.split())
    if not termo:
        return {"query": termo, "total_hits": 0, "items": []}
    payload = _external(lambda: ext.usda_search(fontes.usda_search_request(termo)))
    return {"query": termo, **fontes.usda_search_result(payload)}


@router.post("/usda/{fdc_id}/import", status_code=201)
def import_usda_food(
    request: Request,
    response: Response,
    fdc_id: int = Path(..., gt=0, le=2_147_483_647),
    identity: Identity = Depends(require_permission("nutricao.alimentos", "editar")),
):
    permissoes = permissions_for_request(request, identity)
    _external(ext.ensure_usda_configured)
    with _connect() as conn:
        with conn.cursor() as cur:
            require_food_tables(cur)
            existente = _food_by_source(cur, FoodSource.USDA, str(fdc_id))
    if existente is not None:
        response.status_code = 200
        return _external_food_response(existente, identity, permissoes, created=False)
    detalhe = _external(lambda: ext.usda_food(fdc_id))
    alimento = fontes.map_usda_food(detalhe, fdc_id)
    if not alimento.ok:
        raise _invalid_external_food(alimento)
    return _external_food_response(_save(alimento, identity), identity, permissoes, created=True)


# ---------------------------------------------------------------------------
# FatSecret (edição Basic): busca por nome e importação
# ---------------------------------------------------------------------------


def _fatsecret_attribution() -> dict[str, str]:
    return {"text": fontes.FATSECRET_ATTRIBUTION_TEXT, "url": fontes.FATSECRET_ATTRIBUTION_URL}


@router.get("/fatsecret/search")
def search_fatsecret(
    q: str = Query(..., min_length=1, max_length=120),
    identity: Identity = Depends(require_permission("nutricao.alimentos", "editar")),
):
    """Complemento das fontes locais: qualquer falha vira lista vazia sinalizada, nunca erro."""
    termo = " ".join(q.split())
    vazio = {"query": termo, "total_hits": 0, "items": [], "unavailable": False, "attribution": _fatsecret_attribution()}
    if not termo:
        return vazio
    try:
        ext.ensure_fatsecret_configured()
        payload = ext.fatsecret_search(termo, int(identity.user_id))
    except ext.ExternalSourceError:
        return {**vazio, "unavailable": True}
    return {**vazio, **fontes.fatsecret_search_result(payload)}


@router.post("/fatsecret/{food_id}/import", status_code=201)
def import_fatsecret_food(
    request: Request,
    response: Response,
    food_id: str = Path(..., pattern=r"^[0-9]{1,18}$"),
    identity: Identity = Depends(require_permission("nutricao.alimentos", "editar")),
):
    permissoes = permissions_for_request(request, identity)
    _external(ext.ensure_fatsecret_configured)
    with _connect() as conn:
        with conn.cursor() as cur:
            require_food_tables(cur)
            existente = _food_by_source(cur, FoodSource.FATSECRET, food_id)
            if existente is None:
                cur.execute(FATSECRET_IMPORTS_TODAY_SQL, (
                    FoodSource.FATSECRET.value, int(identity.user_id), _off_day_start(conn, identity.user_id)))
                feitas = int((cur.fetchone() or {}).get("n") or 0)
    if existente is not None:
        response.status_code = 200
        return _external_food_response(existente, identity, permissoes, created=False)
    if not fontes.fatsecret_import_allowed(feitas):
        raise _error(
            429, fontes.ERR_FATSECRET_DAILY_LIMIT, nutrition_labels.limitation_label(fontes.ERR_FATSECRET_DAILY_LIMIT),
            limit=fontes.FATSECRET_IMPORTS_PER_USER_DAY,
        )
    if not ext.count_fatsecret_detail(int(identity.user_id)):
        raise _error(
            429, fontes.ERR_FATSECRET_DAILY_LIMIT, nutrition_labels.limitation_label(fontes.ERR_FATSECRET_DAILY_LIMIT),
            limit=fontes.FATSECRET_DETAIL_CALLS_PER_USER_DAY,
        )
    detalhe = _external(lambda: ext.fatsecret_food(food_id))
    alimento = fontes.map_fatsecret_food(detalhe, food_id)
    if not alimento.ok:
        raise _invalid_external_food(alimento)
    return _external_food_response(_save(alimento, identity), identity, permissoes, created=True)


__all__ = ["router"]
