"""Períodos com data de refeed e diet break do aluno (#385 L93c2, migração 128).

    GET  /nutrition/phase-periods              -> períodos do aluno-alvo (recentes primeiro, cancelados com flag)
    POST /nutrition/phase-periods              -> cria (409 `phase_period_overlap`; 422 fora das regras do dono)
    POST /nutrition/phase-periods/{id}/cancel  -> cancela sem apagar (idempotente)
    PATCH /nutrition/phase-periods/{id}        -> troca só `training_expected` (#695; 409 em período cancelado)

A REGRA (tipos, duração máxima, sobreposição) mora no dono `app/domain/nutrition/phases.py`; este módulo só lê/grava
as linhas. Permissão igual à do plano (`nutricao.plano`, ver/editar) e alvo por `resolve_target_user` (aluno/coach),
como em `nutrition_plans.py`. Criar, cancelar e trocar a resposta travam, NESTA ordem: (1) o plano vigente do aluno FOR UPDATE
(`nutrition_plans._CURRENT_FOR_UPDATE_SQL`, igual à publicação e ao aceite do check-in) e (2) a linha de `users`
FOR UPDATE; só então leem, com `FOR UPDATE` (a sobreposição na criação; o próprio período no
cancelamento e no PATCH: leitura comum repetiria, em REPEATABLE READ, o retrato anterior aos locks). Dois POST simultâneos não passam juntos pela checagem, e a
ordem única evita deadlock com `ensure_daily_targets` e com quem grava em tabelas com FK para `users`.

Sem a 128 (ordem de deploy): a lista e `load_phase_periods` devolvem vazio; as escritas devolvem 503 citando a migração.
Sem a 151: as leituras (`SELECT *`) valem como não informado; gravar sim ou não devolve 503 citando a 151.

Criar, cancelar ou trocar a resposta regrava as metas JÁ guardadas dos dias do período (não congelados; janela do dono
`daily_target.phase_period_target_window`) pela materialização do motor (`ensure_daily_targets`); nenhuma meta nova é
criada. O assentamento após o período só muda as pesagens do estimador, não a meta.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, StrictBool

from .access import require_permission
from .access.deps import permissions_for_request
from .db import get_conn
from .db_helpers import connect_or_503
from .domain.nutrition import labels as nutrition_labels
from .domain.nutrition import phases
from .domain.nutrition.daily_target import phase_period_target_window
from .intelligence.dashboard.time_windows import user_today_for
from .nutrition_access import can_access_target, resolve_target_user
from .nutrition_schema import has_phase_training_column, tables_sql
from .security import Identity

router = APIRouter(prefix="/nutrition/phase-periods", tags=["nutrition"])

RESOURCE = "nutricao.plano"
TABLE = "nutrition_phase_periods"
MIGRATION = "128_nutrition_phase_periods.py"
TRAINING_MIGRATION = "151_phase_periods_training_expected.py"
LIST_LIMIT = 100
ERR_TABLE_MISSING = "nutrition_phase_periods_table_missing"
ERR_NOT_FOUND = "phase_period_not_found"
ERR_CANCELLED = "phase_period_cancelled"
ERR_TRAINING_COLUMN_MISSING = "nutrition_phase_training_column_missing"
ERR_USER_NOT_FOUND = "user_not_found"

# `*`: a mesma leitura vale antes e depois da 151 (sem a coluna, `training_expected` sai ausente = não informado).
_COLUMNS = "*"
LIST_SQL = f"SELECT {_COLUMNS} FROM {TABLE} WHERE user_id = %s ORDER BY starts_on DESC, id DESC LIMIT %s"
ACTIVE_SQL = f"SELECT {_COLUMNS} FROM {TABLE} WHERE user_id = %s AND cancelled_at IS NULL ORDER BY starts_on, id"
ACTIVE_FOR_UPDATE_SQL = ACTIVE_SQL + " FOR UPDATE"  # checagem de sobreposição: leitura corrente após o lock
BY_ID_SQL = f"SELECT {_COLUMNS} FROM {TABLE} WHERE id = %s"
BY_ID_FOR_UPDATE_SQL = BY_ID_SQL + " FOR UPDATE"  # releitura corrente depois dos locks
LOCK_USER_SQL = "SELECT id FROM users WHERE id = %s FOR UPDATE"
INSERT_SQL = f"INSERT INTO {TABLE} (user_id, kind, starts_on, ends_on) VALUES (%s, %s, %s, %s)"
INSERT_ANSWER_SQL = f"INSERT INTO {TABLE} (user_id, kind, starts_on, ends_on, training_expected) VALUES (%s, %s, %s, %s, %s)"
ANSWER_SQL = f"UPDATE {TABLE} SET training_expected = %s WHERE id = %s AND cancelled_at IS NULL"
CANCEL_SQL = f"UPDATE {TABLE} SET cancelled_at = CURRENT_TIMESTAMP WHERE id = %s AND cancelled_at IS NULL"


class PhasePeriodIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: Optional[int] = None
    kind: str  # o dono decide o tipo (422 com código), não o Pydantic
    starts_on: date
    ends_on: date
    training_expected: Optional[StrictBool] = None


class PhasePeriodAnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    training_expected: Optional[StrictBool]  # obrigatório; null volta a "não informado"


def _connect():
    return connect_or_503(get_conn)


def _error(status: int, code: str, **extra: Any) -> HTTPException:
    return HTTPException(
        status_code=status, detail={"error": code, "message": nutrition_labels.limitation_label(code), **extra}
    )


_table_present = False  # cache só do positivo: a tabela não some depois da 128; antes dela, cada chamada relê


def has_table(cur: Any) -> bool:
    global _table_present
    if not _table_present:
        cur.execute(tables_sql(1), (TABLE,))
        _table_present = int((cur.fetchone() or {}).get("n") or 0) >= 1
    return _table_present


def reset_table_cache() -> None:
    """Esquece a detecção (só para testes que simulam a 128 ausente)."""
    global _table_present
    _table_present = False


def _require_tables(cur: Any) -> None:
    if not has_table(cur):
        raise HTTPException(
            status_code=503,
            detail={"error": ERR_TABLE_MISSING, "migration": MIGRATION,
                    "message": f"Os períodos de refeed e diet break exigem a migração {MIGRATION}."},
        )


def _require_training_column(cur: Any) -> None:
    if not has_phase_training_column(cur):
        raise HTTPException(
            status_code=503,
            detail={"error": ERR_TRAINING_COLUMN_MISSING, "migration": TRAINING_MIGRATION,
                    "message": f"Informar se haverá treino exige a migração {TRAINING_MIGRATION}."},
        )


def _answer(row: Mapping[str, Any]) -> Optional[bool]:
    valor = row.get("training_expected")
    return None if valor is None else bool(valor)


def _as_date(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _period(row: Mapping[str, Any]) -> phases.PhasePeriod:
    return phases.PhasePeriod(
        phases.PhaseKind(row["kind"]), _as_date(row["starts_on"]), _as_date(row["ends_on"]), _answer(row)
    )


def _public(row: Mapping[str, Any], today: date) -> dict[str, Any]:
    out = {key: row.get(key) for key in ("id", "user_id", "kind", "starts_on", "ends_on", "created_at", "cancelled_at")}
    out["training_expected"] = _answer(row)
    out["training_unanswered_note"] = (
        nutrition_labels.unanswered_training_note(row["kind"]) if out["training_expected"] is None else None
    )
    out["cancelled"] = row.get("cancelled_at") is not None
    out["ended"] = phases.period_is_over(_period(row), today, out["cancelled"])  # a regra é do dono; o front só filtra
    return out


def _constants() -> dict[str, Any]:
    """Tetos do dono, prontos para a tela (o frontend não escreve número)."""
    return {"max_days": {kind.value: dias for kind, dias in phases.MAX_PERIOD_DAYS.items()}}


def _today_for(conn: Any, user_id: int) -> date:
    return user_today_for(conn, user_id)


def _rewrite_targets(conn: Any, user_id: int, period: phases.PhasePeriod) -> None:
    """Regrava as metas já guardadas e não congeladas dos dias do período (só atualiza, não cria). A janela é do dono
    (`daily_target.phase_period_target_window`)."""
    from .nutrition_targets_service import ensure_daily_targets  # local: o serviço importa este módulo no topo

    hoje = _today_for(conn, user_id)
    janela = phase_period_target_window(period.start, period.end, hoje)
    if janela is not None:
        ensure_daily_targets(conn, user_id, janela, today=hoje)


def _lock_student(cur: Any, user_id: int) -> bool:
    """Ordem de locks (a mesma da publicação e do aceite do check-in): plano vigente FOR UPDATE, depois `users`.
    Sem plano vigente, segue. Devolve se a linha do aluno existe."""
    from .nutrition_plans import _CURRENT_FOR_UPDATE_SQL, PUBLISHED  # local: evita ciclo de import

    cur.execute(_CURRENT_FOR_UPDATE_SQL, (int(user_id), PUBLISHED))
    cur.fetchall()
    cur.execute(LOCK_USER_SQL, (int(user_id),))
    return bool(cur.fetchone())


def load_phase_periods(cur: Any, user_id: int) -> tuple[phases.PhasePeriod, ...]:
    """Períodos NÃO cancelados do aluno, em ordem de início (entrada de `phases.phase_kind_for_day`). Sem a 128: ()."""
    if not has_table(cur):
        return ()
    cur.execute(ACTIVE_SQL, (int(user_id),))
    return tuple(_period(row) for row in cur.fetchall() or [])


@router.get("")
def list_phase_periods(
    request: Request,
    user_id: Optional[int] = Query(default=None),
    identity: Identity = Depends(require_permission(RESOURCE, "ver")),
):
    alvo = resolve_target_user(identity, permissions_for_request(request, identity), RESOURCE, "ver", user_id)
    with _connect() as conn:
        with conn.cursor() as cur:
            if not has_table(cur):
                rows: list[dict[str, Any]] = []
            else:
                cur.execute(LIST_SQL, (alvo, LIST_LIMIT))
                rows = cur.fetchall() or []
        hoje = _today_for(conn, alvo)
    return {"user_id": alvo, "items": [_public(row, hoje) for row in rows], "constants": _constants()}


@router.post("", status_code=201)
def create_phase_period(
    request: Request, payload: PhasePeriodIn, identity: Identity = Depends(require_permission(RESOURCE, "editar"))
):
    alvo = resolve_target_user(identity, permissions_for_request(request, identity), RESOURCE, "editar", payload.user_id)
    novo, erro = phases.validate_phase_period(payload.kind, payload.starts_on, payload.ends_on)
    if erro is not None:
        raise _error(422, erro)
    with _connect() as conn:
        with conn.cursor() as cur:
            _require_tables(cur)
            if not _lock_student(cur, alvo):  # sem a linha, a FK do INSERT estouraria em 500
                raise _error(404, ERR_USER_NOT_FOUND)
            cur.execute(ACTIVE_FOR_UPDATE_SQL, (alvo,))
            for row in cur.fetchall() or []:
                if phases.periods_overlap(novo, _period(row)):
                    raise _error(409, phases.ERR_PHASE_PERIOD_OVERLAP, period=jsonable_encoder(_public(row, _today_for(conn, alvo))))
            valores = (alvo, novo.kind.value, novo.start, novo.end)
            if payload.training_expected is None:
                cur.execute(INSERT_SQL, valores)
            else:
                _require_training_column(cur)
                cur.execute(INSERT_ANSWER_SQL, (*valores, int(payload.training_expected)))
            cur.execute(BY_ID_SQL, (cur.lastrowid,))
            row = cur.fetchone()
        if not row:  # pragma: no cover - defesa: o INSERT acabou de escrever
            raise HTTPException(status_code=500, detail="Período não encontrado após gravar.")
        _rewrite_targets(conn, alvo, novo)
        hoje = _today_for(conn, alvo)
    return {"status": "created", "item": _public(row, hoje)}


def _lock_period(cur: Any, identity: Identity, permissoes: Any, period_id: int) -> Mapping[str, Any]:
    """Período que o chamador pode editar, relido depois dos locks (mesma ordem da criação). Alheio sem acesso: 404,
    igual ao inexistente (o id não revela que existe)."""
    cur.execute(BY_ID_SQL, (period_id,))
    row = cur.fetchone()
    if not row or not can_access_target(identity, permissoes, RESOURCE, "editar", int(row["user_id"])):
        raise HTTPException(status_code=404, detail={"error": ERR_NOT_FOUND, "message": "Período não encontrado."})
    _lock_student(cur, int(row["user_id"]))
    cur.execute(BY_ID_FOR_UPDATE_SQL, (period_id,))
    return cur.fetchone() or row


@router.patch("/{period_id}")
def update_phase_period(
    request: Request, period_id: int, payload: PhasePeriodAnswerIn,
    identity: Identity = Depends(require_permission(RESOURCE, "editar")),
):
    """Troca só a resposta "vai treinar nesses dias?" (#695). Mesmo valor: 200 sem gravar."""
    permissoes = permissions_for_request(request, identity)
    with _connect() as conn:
        with conn.cursor() as cur:
            _require_tables(cur)
            row = _lock_period(cur, identity, permissoes, period_id)
            if row.get("cancelled_at") is not None:
                raise _error(409, ERR_CANCELLED)
            mudou = _answer(row) != payload.training_expected
            if mudou:
                _require_training_column(cur)  # sem a 151 só chega aqui quem grava sim ou não (a leitura é None)
                valor = None if payload.training_expected is None else int(payload.training_expected)
                cur.execute(ANSWER_SQL, (valor, period_id))
                cur.execute(BY_ID_SQL, (period_id,))
                row = cur.fetchone() or row
        if mudou:
            _rewrite_targets(conn, int(row["user_id"]), _period(row))
        hoje = _today_for(conn, int(row["user_id"]))
    return {"status": "updated", "item": _public(row, hoje)}


@router.post("/{period_id}/cancel")
def cancel_phase_period(
    request: Request, period_id: int, identity: Identity = Depends(require_permission(RESOURCE, "editar"))
):
    """Cancela sem apagar (grava `cancelled_at`); já cancelado: 200 sem mudar nada. Período alheio sem acesso: 404,
    igual ao inexistente (o id não revela que existe)."""
    permissoes = permissions_for_request(request, identity)
    with _connect() as conn:
        with conn.cursor() as cur:
            _require_tables(cur)
            row = _lock_period(cur, identity, permissoes, period_id)
            mudou = row.get("cancelled_at") is None
            if mudou:
                cur.execute(CANCEL_SQL, (period_id,))
                cur.execute(BY_ID_SQL, (period_id,))
                row = cur.fetchone() or row
        if mudou:
            _rewrite_targets(conn, int(row["user_id"]), _period(row))
        hoje = _today_for(conn, int(row["user_id"]))
    return {"status": "cancelled", "item": _public(row, hoje)}


__all__ = ["has_table", "load_phase_periods", "reset_table_cache", "router"]
