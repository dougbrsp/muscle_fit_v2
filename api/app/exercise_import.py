"""Cadastro de exercicio canonico por contrato unico (#453):
`POST /exercises/import`, com previa (`dry_run=true`).

Plano: `docs/mcp/PLANO_EXERCICIOS_453.md` (secoes 4 e 5). Nenhuma regra nova:
cada campo passa pelo nucleo puro do dono (`exercise_catalog_admin`,
`exercise_mapping_catalog`, `equipment_exercises`), e a estimativa de
reclassificacao vem do matcher (`exercise_mapping_canonical`). Aqui so se
juntam as pendencias numa lista e se grava tudo numa transacao.
"""

from __future__ import annotations

import unicodedata
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator

from . import exercise_description_service, security
from .access import require_permission
from .domain import laboral as laboral_domain
from .equipment_exercises import normalize_load_convention_field, normalize_notes, upsert_equipment_exercise
from .exercise_catalog_admin import (
    _clean_optional,
    _clean_text,
    _connect,
    NameTakenError,
    _exercise_by_name,
    _insert_exercise,
    _require_exercise_exists,
    _row_jsonable,
    default_measure_value,
    insert_alias,
    insert_external_mapping,
    laboral_values,
    movement_value,
)
from .exercise_mapping_canonical import (
    candidatos_de_reclassificacao,
    lancamentos_sem_vinculo,
    linha_do_pool,
    load_mapping_rows,
    reclassify_after_catalog_change,
)
from .exercise_mapping_catalog import (
    _require_muscle_group_exists,
    contribution_primary_error,
    contribution_role,
    contribution_weight,
    upsert_muscle_contribution_row,
)
from .observability import log_event

router = APIRouter(prefix="/exercises", tags=["exercise-catalog-admin"])

# Tamanho das colunas (002_reestruturacao.sql; 001_schema.sql para aliases).
# `movement` fica de fora: so grava o rotulo canonico do dono, sempre curto.
EXERCISE_TEXT_LIMITS = {
    "name": 255,
    "body_position": 120,
    "trajectory": 120,
    "resistance_vector": 120,
    "biomechanical_pattern": 160,
    "primary_joint": 160,
}
MAPPING_TEXT_LIMITS = {"provider": 30, "external_id": 255, "external_name": 255}
ALIAS_MAX_LENGTH = 255
# Campos livres cujo valor inedito aparece em `valores_novos` (nomes fixos do codigo).
FREE_TEXT_FIELDS = ("body_position", "trajectory", "biomechanical_pattern", "primary_joint", "resistance_vector")
SIMILAR_NAMES_LIMIT = 10
DRAFT_POOL_ID = "rascunho"
PENDENCIAS_DETAIL = "Não foi possível cadastrar: corrija as pendências."
NAME_EXISTS_DETAIL = "Já existe um exercício com esse nome."


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ExerciseFieldsBase(_Strict):
    name: str
    body_position: Optional[str] = None
    movement: Optional[str] = None
    trajectory: Optional[str] = None
    biomechanical_pattern: Optional[str] = None
    primary_joint: Optional[str] = None
    resistance_vector: Optional[str] = None
    keywords: Optional[str] = None
    is_unilateral: bool = False
    is_compound: Optional[bool] = None
    default_measure: Optional[str] = None


# Campos do laboral com os nomes do dono; validados por `laboral_values`.
ExerciseImportFieldsIn = create_model(
    "ExerciseImportFieldsIn",
    __base__=_ExerciseFieldsBase,
    **{field: (Any, None) for field in laboral_domain.CATALOG_FIELDS},
)


def _exactly_one(model: BaseModel, id_field: str, name_field: str) -> BaseModel:
    if (getattr(model, id_field) is None) == (getattr(model, name_field) is None):
        raise ValueError(f"informe exatamente um de {id_field} ou {name_field}.")
    return model


class ContributionImportIn(_Strict):
    muscle_group_id: Optional[int] = None
    muscle_group_name: Optional[str] = None
    role: str
    stimulus_weight: float
    fatigue_weight: float

    @model_validator(mode="after")
    def _one_group(self):
        return _exactly_one(self, "muscle_group_id", "muscle_group_name")


class EquipmentImportIn(_Strict):
    equipment_id: Optional[int] = None
    equipment_name: Optional[str] = None
    load_convention: Optional[str] = None  # ausente = NULL = carga total

    @model_validator(mode="after")
    def _one_equipment(self):
        return _exactly_one(self, "equipment_id", "equipment_name")


class ExternalMappingImportIn(_Strict):
    provider: str
    external_name: str
    external_id: Optional[str] = None
    notes: Optional[str] = None


# Teto das listas do corpo (422 acima): protege a rota de corpos enormes.
MAX_CONTRIBUTIONS = 50
MAX_ALIASES = 200
MAX_EXTERNAL_MAPPINGS = 50
MAX_EQUIPMENT = 50


class ExerciseImportIn(_Strict):
    exercise: ExerciseImportFieldsIn
    execution_description: Optional[str] = None
    contributions: List[ContributionImportIn] = Field(default_factory=list, max_length=MAX_CONTRIBUTIONS)
    external_mappings: List[ExternalMappingImportIn] = Field(default_factory=list, max_length=MAX_EXTERNAL_MAPPINGS)
    equipment: List[EquipmentImportIn] = Field(default_factory=list, max_length=MAX_EQUIPMENT)
    aliases: List[str] = Field(default_factory=list, max_length=MAX_ALIASES)


class _Resposta(Exception):
    """Sai do `with _connect()` com rollback (nada gravado) levando a resposta."""

    def __init__(self, status: int, body: Dict[str, Any]):
        super().__init__(status)
        self.status = status
        self.body = body


def _ci(value: str) -> str:
    """Chave de comparacao no espirito de `utf8mb4_0900_ai_ci` (sem acento e caixa)."""
    decomposed = unicodedata.normalize("NFKD", value.strip())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


# Escape `!`, nunca barra invertida: o parser de parametros da RDS Data API le barra+aspa como aspa
# escapada e deixa o `:pN` seguinte (LIMIT) sem substituir (erro 1064).
LIKE_ESCAPE_SQL = "ESCAPE '!'"


def _like_escape(value: str) -> str:
    """Curingas do LIKE viram literais, com o `!` de `LIKE_ESCAPE_SQL`."""
    return value.replace("!", "!!").replace("%", "!%").replace("_", "!_")


def _fetch_by_id_or_name(cursor, table_sql: str, columns: str, ident: Optional[int], name: Optional[str]):
    # `table_sql`/`columns` sao literais deste modulo; o valor do usuario so entra por parametro.
    if ident is not None:
        cursor.execute(f"SELECT {columns} FROM {table_sql} WHERE id = %s", (ident,))
    else:
        cursor.execute(f"SELECT {columns} FROM {table_sql} WHERE name = %s", (name,))
    return cursor.fetchone()


def _tamanhos(campo: str, value: Optional[str], limit: int) -> List[Dict[str, Any]]:
    if value is not None and len(value) > limit:
        return [{"campo": campo, "limite": limit, "tamanho": len(value)}]
    return []


def _exercise_tamanhos(prefix: str, name: str, exercise: Dict[str, Any]) -> List[Dict[str, Any]]:
    tamanhos: List[Dict[str, Any]] = []
    for field, limit in EXERCISE_TEXT_LIMITS.items():
        value = name if field == "name" else _clean_optional(exercise.get(field))
        tamanhos += _tamanhos(f"{prefix}{field}", value, limit)
    return tamanhos


def _analyze(cursor, payload: ExerciseImportIn) -> Dict[str, Any]:
    """Valida tudo pelos nucleos dos donos e resolve nomes (so leituras).
    `bloqueantes` impedem a gravacao; `tamanhos` sao aviso na previa e 422
    na gravacao (plano, secao 2.1, ponto 7)."""
    bloqueantes: List[Dict[str, Any]] = []
    tamanhos: List[Dict[str, Any]] = []

    def block(campo: str, motivo: str) -> None:
        bloqueantes.append({"campo": campo, "motivo": motivo})

    def check_size(campo: str, value: Optional[str], limit: int) -> None:
        tamanhos.extend(_tamanhos(campo, value, limit))

    exercise = payload.exercise.model_dump(exclude_unset=True)
    name = _clean_text(exercise.get("name"))
    if not name:
        block("exercise.name", "name é obrigatório.")
    for field, core in (("movement", movement_value), ("default_measure", default_measure_value)):
        try:
            core(exercise.get(field))
        except ValueError as exc:
            block(f"exercise.{field}", str(exc))
    try:
        laboral_values(exercise)
    except ValueError as exc:
        block("exercise", str(exc))
    tamanhos.extend(_exercise_tamanhos("exercise.", name, exercise))

    contributions: List[Dict[str, Any]] = []
    seen_groups: set = set()
    for index, item in enumerate(payload.contributions):
        campo = f"contributions[{index}]"
        role = None
        try:
            role = contribution_role(item.role)
        except ValueError as exc:
            block(f"{campo}.role", str(exc))
        for weight_field in ("stimulus_weight", "fatigue_weight"):
            try:
                contribution_weight(getattr(item, weight_field), weight_field)
            except ValueError as exc:
                block(f"{campo}.{weight_field}", str(exc))
        group = _fetch_by_id_or_name(
            cursor, "muscle_groups", "id, name, primary_muscles, secondary_muscles",
            item.muscle_group_id, item.muscle_group_name,
        )
        if group is None:
            block(campo, f"grupo muscular não encontrado: {item.muscle_group_name or item.muscle_group_id}")
        elif group["id"] in seen_groups:
            block(campo, f"grupo muscular repetido: {group['name']}")
        else:
            seen_groups.add(group["id"])
        contributions.append({"item": item, "role": role, "group": group})
    primary_error = contribution_primary_error(c["role"] for c in contributions)
    if primary_error:
        block("contributions", primary_error)

    mappings: List[Dict[str, Any]] = []
    seen_mappings: set = set()
    for index, item in enumerate(payload.external_mappings):
        campo = f"external_mappings[{index}]"
        provider, external_name = _clean_text(item.provider), _clean_text(item.external_name)
        if not provider:
            block(f"{campo}.provider", "provider é obrigatório.")
        if not external_name:
            block(f"{campo}.external_name", "external_name é obrigatório.")
        notes = None
        try:
            notes = normalize_notes(item.notes)
        except ValueError as exc:
            block(f"{campo}.notes", str(exc))
        key = (_ci(provider), _ci(external_name))
        if provider and external_name and key in seen_mappings:
            block(campo, "mapeamento repetido no payload.")
        seen_mappings.add(key)
        external_id = _clean_optional(item.external_id)
        for field, value in (("provider", provider), ("external_id", external_id), ("external_name", external_name)):
            check_size(f"{campo}.{field}", value, MAPPING_TEXT_LIMITS[field])
        mappings.append({"provider": provider, "external_name": external_name, "external_id": external_id, "notes": notes})

    aliases: List[str] = []
    seen_aliases: set = set()
    for index, raw in enumerate(payload.aliases):
        alias = _clean_text(raw)
        if not alias:
            block(f"aliases[{index}]", "alias é obrigatório.")
            continue
        if _ci(alias) in seen_aliases:
            block(f"aliases[{index}]", "alias repetido no payload.")
            continue
        seen_aliases.add(_ci(alias))
        check_size(f"aliases[{index}]", alias, ALIAS_MAX_LENGTH)
        aliases.append(alias)

    equipment: List[Dict[str, Any]] = []
    seen_equipment: set = set()
    for index, item in enumerate(payload.equipment):
        campo = f"equipment[{index}]"
        convention, provided = None, False
        try:
            convention, provided = normalize_load_convention_field(item.model_dump(exclude_unset=True))
        except ValueError as exc:
            block(f"{campo}.load_convention", str(exc))
        row = _fetch_by_id_or_name(cursor, "equipment", "id, name", item.equipment_id, item.equipment_name)
        if row is None:
            block(campo, f"não encontrado: {item.equipment_name or item.equipment_id}")
        elif row["id"] in seen_equipment:
            block(campo, f"equipamento repetido: {row['name']}")
        else:
            seen_equipment.add(row["id"])
        equipment.append({"item": item, "row": row, "convention": convention, "provided": provided})

    existing = None
    if name:
        cursor.execute("SELECT id, name, is_active FROM exercise_catalog WHERE name = %s", (name,))
        existing = cursor.fetchone()

    return {
        "exercise": exercise,
        "name": name,
        "bloqueantes": bloqueantes,
        "tamanhos": tamanhos,
        "contributions": contributions,
        "mappings": mappings,
        "aliases": aliases,
        "equipment": equipment,
        "existing": _row_jsonable(existing) if existing else None,
    }


def _draft_pool_line(analysis: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Linha do rascunho no pool do matcher, pela regra do dono (`linha_do_pool`):
    PRIMARY e SECONDARY = a primeira de cada papel, como `load_mapping_rows`."""

    def first_group(role: str) -> Dict[str, Any]:
        for contribution in analysis["contributions"]:
            if contribution["role"] == role and contribution["group"]:
                return contribution["group"]
        return {}

    primary, secondary = first_group("PRIMARY"), first_group("SECONDARY")
    row = {
        "id": DRAFT_POOL_ID,
        "exercise_name": analysis["name"],
        "keywords": analysis["exercise"].get("keywords"),
        "primary_group": primary.get("name"),
        "secondary_group": secondary.get("name"),
        "primary_muscles": primary.get("primary_muscles"),
        "secondary_muscles": primary.get("secondary_muscles"),
    }
    amazfit = [m["external_name"] for m in analysis["mappings"] if m["provider"].upper() == "AMAZFIT"]
    return linha_do_pool(row, analysis["aliases"], amazfit)


def _call_plan(analysis: Dict[str, Any], has_description: bool) -> List[str]:
    plan = ["INSERT exercise_catalog (ativo)"]
    for label, key in (("contribuições", "contributions"), ("mapeamento externo", "mappings"), ("alias", "aliases")):
        if analysis[key]:
            plan.append(f"{label} x{len(analysis[key])}")
    if has_description:
        plan.append("descrição de execução (revisada)")
    if analysis["equipment"]:
        plan.append(f"vínculo de equipamento x{len(analysis['equipment'])}")
    return [*plan, "COMMIT", "reclassificação x1"]


def _preview(cursor, analysis: Dict[str, Any], has_description: bool, prefix: str = "exercise.") -> Dict[str, Any]:
    """Previa (opcao (a) do plano): so leituras, nada gravado."""
    bloqueantes = list(analysis["bloqueantes"])
    if analysis["existing"]:
        bloqueantes.append({"campo": f"{prefix}name", "motivo": NAME_EXISTS_DETAIL, "atual": analysis["existing"]})
    avisos: List[Dict[str, Any]] = [{**item, "tipo": "texto_acima_do_tamanho"} for item in analysis["tamanhos"]]
    exercise = analysis["exercise"]
    if analysis["name"]:
        cursor.execute(
            "SELECT id, name, is_active FROM exercise_catalog WHERE name LIKE %s " + LIKE_ESCAPE_SQL + " ORDER BY name LIMIT %s",
            (f"%{_like_escape(analysis['name'])}%", SIMILAR_NAMES_LIMIT),
        )
        similar = [_row_jsonable(row) for row in cursor.fetchall()]
        if similar:
            avisos.append({"campo": f"{prefix}name", "tipo": "busca_existente", "termo": analysis["name"], "encontrados": similar})
    novos: List[Dict[str, Any]] = []
    for field in FREE_TEXT_FIELDS:
        value = _clean_optional(exercise.get(field))
        if value is None:
            avisos.append({"campo": f"{prefix}{field}", "tipo": "campo_ausente"})
            continue
        # `field` vem da tupla fixa FREE_TEXT_FIELDS; o valor so entra por parametro.
        cursor.execute(f"SELECT 1 AS found FROM exercise_catalog WHERE {field} = %s LIMIT 1", (value,))
        if not cursor.fetchone():
            novos.append({"campo": field, "valor": value})
    return {
        "status": "previa",
        "bloqueantes": bloqueantes,
        "avisos": avisos,
        "valores_novos": novos,
        "resolvido": {
            "contributions": [
                {
                    "muscle_group_name": getattr(c["item"], "muscle_group_name", None),
                    "muscle_group_id": c["group"]["id"] if c["group"] else None,
                    "role": c["role"],
                }
                for c in analysis["contributions"]
            ],
            "equipment": [
                {"equipment_name": getattr(e["item"], "equipment_name", None), "equipment_id": e["row"]["id"] if e["row"] else None}
                for e in analysis["equipment"]
            ],
        },
        "plano_de_chamadas": _call_plan(analysis, has_description),
    }


def _estimativa(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Fora da transacao: leituras do dono, com o mesmo teto da reclassificacao."""
    draft = _draft_pool_line(analysis)
    return candidatos_de_reclassificacao(
        draft,
        lancamentos_sem_vinculo() if draft is not None else [],
        load_mapping_rows() if draft is not None else [],
    )


def _pendencias(analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    sizes = [
        {"campo": item["campo"], "motivo": f"texto acima do tamanho da coluna ({item['tamanho']} > {item['limite']}).",
         "tipo": "bloqueante"}
        for item in analysis["tamanhos"]
    ]
    return [{**item, "tipo": "bloqueante"} for item in analysis["bloqueantes"]] + sizes


def _write(conn, cursor, analysis: Dict[str, Any], payload: ExerciseImportIn, user_id: Optional[int]) -> int:
    """Passos 3 a 8 da secao 4.4, na conexao recebida (commit = fim do `with`)."""
    new_id = _insert_exercise(cursor, analysis["exercise"])
    for contribution in analysis["contributions"]:
        item = contribution["item"]
        upsert_muscle_contribution_row(
            cursor, new_id, contribution["group"]["id"],
            {"role": item.role, "stimulus_weight": item.stimulus_weight, "fatigue_weight": item.fatigue_weight},
        )
    for mapping in analysis["mappings"]:
        insert_external_mapping(cursor, new_id, mapping)
    for alias in analysis["aliases"]:
        insert_alias(cursor, new_id, alias, None)
    if _clean_optional(payload.execution_description):
        exercise_description_service.store_manual_text(
            cursor, new_id, payload.execution_description, reviewer_user_id=user_id
        )
    return new_id


@router.post("/import")
def import_exercise(
    payload: ExerciseImportIn,
    dry_run: bool = Query(default=False),
    identity: security.Identity = Depends(require_permission("admin.catalogos", "editar")),
):
    """Cadastra um exercicio canonico com contribuicoes, mapeamentos externos,
    aliases, descricao de execucao e vinculos de equipamento numa transacao.
    `dry_run=true`: previa (200, `status: "previa"`), nada gravado. Gravacao:
    422 com `pendencias` (todas), 409 com `atual` se o nome existe."""
    analysis: Optional[Dict[str, Any]] = None
    try:
        with _connect() as conn:
            with conn.cursor() as cursor:
                analysis = _analyze(cursor, payload)
                if dry_run:
                    raise _Resposta(200, _preview(cursor, analysis, bool(_clean_optional(payload.execution_description))))
                pendencias = _pendencias(analysis)
                if pendencias:
                    raise _Resposta(422, {"detail": PENDENCIAS_DETAIL, "pendencias": pendencias})
                if analysis["existing"]:
                    raise _Resposta(409, {"detail": NAME_EXISTS_DETAIL, "atual": analysis["existing"]})
                new_id = _write(conn, cursor, analysis, payload, identity.user_id)
            # Por ultimo: o vinculo exige o exercicio ativo e sincroniza academias na transacao.
            for link in analysis["equipment"]:
                upsert_equipment_exercise(
                    conn, link["row"]["id"], new_id, None, False, link["convention"], link["provided"]
                )
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM exercise_catalog WHERE id = %s", (new_id,))
                row = cursor.fetchone()
    except NameTakenError as exc:
        # Corrida: outro gravou o nome entre o SELECT e o INSERT. Depois do rollback, como a duplicacao.
        log_event("catalog.import", user_id=identity.user_id, status=409, dry_run=False)
        return JSONResponse(
            status_code=409, content={"detail": exc.detail, "atual": _exercise_by_name(analysis["name"])}
        )
    except _Resposta as resposta:
        body = resposta.body
        if dry_run and resposta.status == 200:
            body["estimativa_reclassificacao"] = _estimativa(analysis)
        log_event("catalog.import", user_id=identity.user_id, status=resposta.status, dry_run=dry_run)
        return JSONResponse(status_code=resposta.status, content=body)

    counts = {
        "contributions": len(analysis["contributions"]),
        "external_mappings": len(analysis["mappings"]),
        "equipment": len(analysis["equipment"]),
        "aliases": len(analysis["aliases"]),
    }
    # Depois do commit, uma vez: nome, aliases, keywords e PRIMARY novos mudam o matching.
    reclassificacao = reclassify_after_catalog_change("catalog.import")
    log_event(
        "catalog.import", user_id=identity.user_id, item_id=new_id, status=200, dry_run=False,
        reclassificacao=reclassificacao, **counts,
    )
    return {"status": "ok", "item": _row_jsonable(row), "gravado": counts, "reclassificacao": reclassificacao}


def previa_da_duplicacao(
    exercise_id: int, payload: Any, item: Dict[str, Any], links: List[tuple], pendencias: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """Previa de `POST /exercises/{id}/duplicate?dry_run=true` (#453): mesmas
    leituras e formato da previa do import, sem escrita nem commit. `pendencias`
    vem da validacao da duplicacao (`_duplicate_pendencias`, ja completa); aqui
    entram as leituras que a gravacao faria (origem, grupos, equipamentos, nome).
    O original so e lido."""
    name = _clean_text(item.get("name"))
    bloqueantes = [{"campo": p["campo"], "motivo": p["motivo"]} for p in pendencias]
    analysis: Dict[str, Any] = {}
    try:
        with _connect() as conn:
            with conn.cursor() as cursor:
                try:
                    _require_exercise_exists(cursor, exercise_id)
                except HTTPException as exc:
                    bloqueantes.append({"campo": "exercise_id", "motivo": exc.detail})
                contributions = []
                for index, contribution in enumerate(payload.muscle_contributions):
                    group = None
                    try:
                        _require_muscle_group_exists(cursor, contribution.muscle_group_id)
                        group = _fetch_by_id_or_name(
                            cursor, "muscle_groups", "id, name, primary_muscles, secondary_muscles",
                            contribution.muscle_group_id, None,
                        )
                    except HTTPException as exc:
                        bloqueantes.append({"campo": f"muscle_contributions[{index}]", "motivo": exc.detail})
                    try:
                        role = contribution_role(contribution.role)
                    except ValueError:
                        role = None  # ja esta em `pendencias`
                    contributions.append({"item": contribution, "role": role, "group": group})
                equipment = []
                for equipment_id, *_ in links:
                    row = _fetch_by_id_or_name(cursor, "equipment", "id, name", equipment_id, None)
                    if row is None:
                        # Mesma mensagem do 404 de `upsert_equipment_exercise`.
                        bloqueantes.append(
                            {"campo": "equipment_links", "motivo": "equipment_id não encontrado no catálogo.", "equipment_id": equipment_id}
                        )
                    equipment.append({"item": None, "row": row})
                existing = None
                if name:
                    cursor.execute("SELECT id, name, is_active FROM exercise_catalog WHERE name = %s", (name,))
                    existing = cursor.fetchone()
                analysis = {
                    "exercise": item,
                    "name": name,
                    "bloqueantes": bloqueantes,
                    "tamanhos": _exercise_tamanhos("", name, item),
                    "contributions": contributions,
                    "mappings": [],
                    "aliases": [],
                    "equipment": equipment,
                    "existing": _row_jsonable(existing) if existing else None,
                }
                raise _Resposta(200, _preview(cursor, analysis, False, prefix=""))
    except _Resposta as resposta:
        body = resposta.body
    body["estimativa_reclassificacao"] = _estimativa(analysis)
    return body
