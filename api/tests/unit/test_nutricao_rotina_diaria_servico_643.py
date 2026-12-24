"""Rotina diária (#643 E2b): serviço, handler e a origem do fechamento (149), no banco em memória (números fictícios)."""

from __future__ import annotations

import copy
import logging
import sys
from datetime import datetime, timedelta, timezone

import pytest

import app
from app import intervals_sync, lambda_intervals_sync
from app import nutrition_adjustments as adj
from app import nutrition_daily_routine as rotina
from app import nutrition_schema as schema
from app import nutrition_targets_service as svc
from app.domain.nutrition import labels as nutrition_labels
from app.domain.nutrition.daily_target import TargetWindow
from app.intelligence.dashboard.time_windows import user_today
from tests.unit.test_nutrition_checkins_routes import (  # noqa: F401  (db é fixture)
    ALUNO,
    HOJE,
    OUTRO,
    _client,
    _publicar,
    _semana_completa,
    db,
)

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

ONTEM = HOJE - timedelta(days=1)
NOITE_COMUM = ("close_day", "recompute_targets")
_ESTADO = ("plans", "targets", "closures", "closure_sources", "checkins")


class _Conn:
    """Semântica da Data API sobre o fake: a transação abre no construtor, o primeiro `commit`/`rollback` a encerra e
    nada a reabre (o que vier depois é autocommit). `close` descarta a que ficou aberta. Responde os candidatos."""

    def __init__(self, banco) -> None:
        self.banco = banco
        self.foto = {nome: copy.deepcopy(getattr(banco, nome)) for nome in _ESTADO}

    def commit(self) -> None:
        self.foto = None

    def rollback(self) -> None:
        for nome, valor in (self.foto or {}).items():
            setattr(self.banco, nome, valor)
        self.foto = None

    close = rollback

    def cursor(self):
        base = type(self.banco.conn().cursor())

        class _Cursor(base):
            def execute(self, sql, params=None):
                if sql != rotina.CANDIDATES_SQL:
                    return super().execute(sql, params)
                ids = {
                    p["user_id"] for p in self.db.plans.values()
                    if p["status"] == params[0] and self.db.users.get(p["user_id"], {}).get("is_active", 1)
                }
                self._rows = [{"id": i} for i in sorted(ids)]

        return _Cursor(self.banco)


@pytest.fixture
def banco(db, monkeypatch):  # noqa: F811 - fixture do pytest importada
    monkeypatch.setattr(rotina, "has_nutrition_tables", lambda cur: True)
    _publicar(db)
    _semana_completa(db)
    svc.ensure_daily_targets(_Conn(db), ALUNO, TargetWindow(HOJE, HOJE + timedelta(days=1), HOJE + timedelta(days=1)), today=HOJE)
    return db


def _rodar(banco, run="nightly", **kwargs):
    kwargs.setdefault("today_for", lambda conn, user_id: HOJE)
    return rotina.run_routine(run, conn_factory=lambda: _Conn(banco), **kwargs)


def test_noite_fecha_ontem_recalcula_e_gera_o_checkin_nesta_ordem(banco, monkeypatch):
    ordem = []
    for step, passo in list(rotina._STEPS.items()):
        monkeypatch.setitem(rotina._STEPS, step, lambda *a, s=step, p=passo: ordem.append(s.value) or p(*a))
    assert not banco.intervals_rows and not banco.sync_runs  # usuário sem Intervals também entra
    relatorio = _rodar(banco)

    assert ordem == [*NOITE_COMUM, "weekly_checkin"]
    assert relatorio.users_eligible == 1 and relatorio.checkins_created == 1 and relatorio.failures == []
    assert relatorio.steps_done == {"close_day": 1, "recompute_targets": 1, "weekly_checkin": 1}
    assert list(banco.closures) == [(ALUNO, ONTEM)] and banco.closure_sources[(ALUNO, ONTEM)] == "auto"
    assert relatorio.to_dict()["run"] == "nightly"

    carimbo = banco.closures[(ALUNO, ONTEM)]
    banco.now += timedelta(hours=1)
    repeticao = _rodar(banco)
    assert repeticao.checkins_created == 0 and repeticao.failures == [] and len(banco.checkins) == 1
    assert banco.closures == {(ALUNO, ONTEM): carimbo}


def test_fechamento_manual_preserva_origem_e_horario(banco):
    assert _client().put(f"/nutrition/days/{ONTEM.isoformat()}/close").status_code == 200
    carimbo = banco.closures[(ALUNO, ONTEM)]
    banco.now += timedelta(hours=1)
    _rodar(banco)
    assert banco.closures[(ALUNO, ONTEM)] == carimbo and banco.closure_sources[(ALUNO, ONTEM)] == "manual"


def test_catch_up_so_completa_o_checkin(banco):
    antes = copy.deepcopy(banco.targets)
    relatorio = _rodar(banco, "catch_up")
    assert relatorio.steps_done == {"weekly_checkin": 1} and banco.closures == {} and banco.targets == antes


def test_dry_run_nao_grava(banco):
    antes = {nome: copy.deepcopy(getattr(banco, nome)) for nome in _ESTADO}
    relatorio = _rodar(banco, dry_run=True)
    assert relatorio.steps_done and relatorio.failures == []
    assert {nome: getattr(banco, nome) for nome in _ESTADO} == antes


def test_sem_plano_vigente_ou_inativo_fica_de_fora(banco):
    banco.add_plan(OUTRO, status="published", effective_from=HOJE + timedelta(days=5), published_at=datetime(2026, 11, 1))
    banco.users[OUTRO] = {"id": OUTRO, "username": "outro"}
    assert _rodar(banco, user_ids=[OUTRO]).users_eligible == 0  # plano só no futuro
    banco.users[ALUNO]["is_active"] = 0
    assert _rodar(banco).users_eligible == 0 and banco.closures == {}


def _com_outro(banco):
    banco.users[OUTRO] = {"id": OUTRO, "username": "outro"}
    banco.add_plan(OUTRO, status="published", effective_from=HOJE - timedelta(days=40), published_at=datetime(2026, 9, 1))


def test_falha_no_fechamento_encerra_so_aquele_usuario_e_a_repeticao_completa(banco, monkeypatch, caplog):
    _com_outro(banco)
    antes = copy.deepcopy(banco.targets)
    original = adj.close_day

    def quebra_o_aluno(cur, user_id, day, source):
        original(cur, user_id, day, source)
        if user_id == ALUNO:
            raise RuntimeError("segredo-do-banco")

    monkeypatch.setattr(adj, "close_day", quebra_o_aluno)
    rodados = []
    for step, passo in list(rotina._STEPS.items()):
        monkeypatch.setitem(rotina._STEPS, step, lambda *a, s=step, p=passo: rodados.append((a[1], s.value)) or p(*a))
    with caplog.at_level(logging.INFO, logger="musclefit.events"):
        relatorio = _rodar(banco)

    assert ALUNO < OUTRO  # o que falha é atendido antes
    assert [(f.user_id, f.step, f.reason_code) for f in relatorio.failures] == [(ALUNO, "close_day", "RuntimeError")]
    assert rodados == [(ALUNO, "close_day"), *[(OUTRO, passo) for passo in (*NOITE_COMUM, "weekly_checkin")]]
    assert list(banco.closures) == [(OUTRO, ONTEM)]
    assert {k: v for k, v in banco.targets.items() if k in antes} == antes
    assert [linha["user_id"] for linha in banco.checkins.values()] == [OUTRO]
    assert relatorio.steps_done["close_day"] == 1 and relatorio.checkins_created == 1
    assert "nutrition_routine.step_failed" in caplog.text and "segredo-do-banco" not in caplog.text

    monkeypatch.setattr(adj, "close_day", original)
    repeticao = _rodar(banco)
    assert repeticao.failures == [] and repeticao.checkins_created == 1
    assert sorted(banco.closures) == [(ALUNO, ONTEM), (OUTRO, ONTEM)]
    assert sorted(linha["user_id"] for linha in banco.checkins.values()) == [ALUNO, OUTRO]


def test_falha_no_recalculo_mantem_o_fechamento_e_nao_gera_o_checkin(banco, monkeypatch):
    def quebra(*args, **kwargs):
        raise RuntimeError("falha")

    monkeypatch.setattr(svc, "ensure_daily_targets", quebra)
    relatorio = _rodar(banco)
    assert [f.step for f in relatorio.failures] == ["recompute_targets"]
    assert list(banco.closures) == [(ALUNO, ONTEM)] and banco.checkins == {} and relatorio.checkins_created == 0


def test_commit_que_falha_restaura_o_estado_e_nao_conta_o_checkin(banco):
    antes = {nome: copy.deepcopy(getattr(banco, nome)) for nome in _ESTADO}
    abertas = []

    class _SemCommit(_Conn):
        def commit(self):
            raise ConnectionError("commit")

    def factory():
        abertas.append(None)
        return (_SemCommit if len(abertas) == 3 else _Conn)(banco)  # candidatos, elegibilidade, `weekly_checkin`

    relatorio = rotina.run_routine("catch_up", conn_factory=factory, today_for=lambda conn, uid: HOJE)
    assert [(f.step, f.reason_code) for f in relatorio.failures] == [("weekly_checkin", "ConnectionError")]
    assert relatorio.checkins_created == 0 and relatorio.steps_done == {}
    assert {nome: getattr(banco, nome) for nome in _ESTADO} == antes


def test_catch_up_depois_de_noturnas_que_falharam_gera_o_checkin(banco, monkeypatch):
    def quebra(*args, **kwargs):
        raise RuntimeError("falha")

    monkeypatch.setattr(adj, "close_day", quebra)
    for _ in range(3):  # a original e as 2 repetições da AWS
        assert _rodar(banco).failures
    assert banco.checkins == {}
    relatorio = _rodar(banco, "catch_up")
    assert relatorio.failures == [] and relatorio.checkins_created == 1 and banco.closures == {}


def test_erro_ao_fechar_a_conexao_dos_candidatos_nao_derruba_a_rotina(banco):
    abertas = []

    class _CloseQuebra(_Conn):
        def close(self):
            raise ConnectionError("close")

    def factory():
        abertas.append(None)
        return (_CloseQuebra if len(abertas) == 1 else _Conn)(banco)

    relatorio = rotina.run_routine("nightly", conn_factory=factory, today_for=lambda conn, uid: HOJE)
    assert relatorio.failures == [] and relatorio.checkins_created == 1


def test_erro_de_leitura_dos_candidatos_nao_e_trocado_pelo_do_close(banco):
    class _LeituraEClose(_Conn):
        def cursor(self):
            raise RuntimeError("leitura")

        def close(self):
            raise ConnectionError("close")

    with pytest.raises(RuntimeError, match="leitura"):
        rotina.run_routine("nightly", conn_factory=lambda: _LeituraEClose(banco))


def test_falha_ao_abrir_a_conexao_de_um_passo_encerra_os_seguintes(banco):
    abertas = []

    def factory():
        abertas.append(None)
        if len(abertas) == 3:  # candidatos, elegibilidade, `close_day`
            raise ConnectionError("sem conexão")
        return _Conn(banco)

    relatorio = rotina.run_routine("nightly", conn_factory=factory, today_for=lambda conn, uid: HOJE)
    assert [(f.step, f.reason_code) for f in relatorio.failures] == [("close_day", "ConnectionError")]
    assert banco.closures == {} and banco.checkins == {} and relatorio.checkins_created == 0


def test_cada_usuario_usa_o_proprio_hoje(banco):
    banco.users[OUTRO] = {"id": OUTRO, "username": "outro"}
    banco.add_plan(OUTRO, status="published", effective_from=HOJE - timedelta(days=40), published_at=datetime(2026, 9, 1))
    instante = datetime(2026, 11, 2, 3, 1, tzinfo=timezone.utc)  # 00:01 em São Paulo
    fusos = {ALUNO: "America/Sao_Paulo", OUTRO: "America/Manaus"}
    _rodar(banco, today_for=lambda conn, uid: user_today(fusos[uid], instante))
    assert sorted(banco.closures) == [(ALUNO, ONTEM), (OUTRO, ONTEM - timedelta(days=1))]


def test_leitura_sem_a_coluna_149_mantem_os_fechamentos_como_manuais(banco, caplog):
    banco.closures[(ALUNO, ONTEM)] = datetime(2026, 11, 2, 3, 0)
    banco.closure_source_column = False
    schema.reset_nutrition_tables_cache()
    cur = banco.conn().cursor()
    assert adj.load_closures(cur, ALUNO, ONTEM, ONTEM) == {ONTEM: ("2026-11-02T03:00:00", None)}
    assert adj.read_closure(cur, ALUNO, ONTEM)["source"] == "manual" and "read_failed" not in caplog.text
    with pytest.raises(adj.ClosureSourceColumnMissing):
        adj.close_day(cur, ALUNO, HOJE, source="auto")
    adj.close_day(cur, ALUNO, HOJE)
    assert (ALUNO, HOJE) in banco.closures
    relatorio = _rodar(banco)
    assert [f.reason_code for f in relatorio.failures] == ["ClosureSourceColumnMissing"]
    assert relatorio.checkins_created == 0 and banco.checkins == {}


def test_closure_da_rota_do_dia_traz_origem_e_rotulo(banco):
    _rodar(banco)
    corpo = _client().get(f"/nutrition/days/{ONTEM.isoformat()}").json()["closure"]
    assert corpo["closed"] is True and corpo["source"] == "auto"
    assert corpo["source_label"] == nutrition_labels.closure_source_label("auto")


def _handler(monkeypatch, *, sync_erro=None, falhas=()):
    chamadas = []

    def fake_sync(user_ids=None, *, days=None, dry_run=False):
        chamadas.append("sync")
        if sync_erro:
            raise sync_erro
        return intervals_sync.SyncReport(days=30, dry_run=dry_run, oldest="2026-10-01", newest="2026-11-01")

    def fake_rotina(run, *, user_ids=None, dry_run=False):
        chamadas.append((run.value, user_ids, dry_run))
        return rotina.RoutineReport(run=run.value, dry_run=dry_run, failures=list(falhas))

    monkeypatch.setattr(intervals_sync, "sync_users", fake_sync)
    monkeypatch.setattr(rotina, "run_routine", fake_rotina)
    return chamadas


@pytest.mark.parametrize(
    ("evento", "execucao"),
    [({}, ("catch_up", None, False)), (None, ("catch_up", None, False)), ({"run": "nightly", "user_ids": [2], "dry_run": True}, ("nightly", [2], True))],
)
def test_handler_escolhe_a_execucao_e_sincroniza_antes(monkeypatch, evento, execucao):
    chamadas = _handler(monkeypatch)
    saida = lambda_intervals_sync.handler(evento, None)
    assert chamadas == ["sync", execucao] and saida["status"] == "ok" and saida["routine"]["run"] == execucao[0]


def test_handler_recusa_run_desconhecido_antes_do_sync(monkeypatch):
    chamadas = _handler(monkeypatch)
    with pytest.raises(lambda_intervals_sync.IntervalsSyncEventError):
        lambda_intervals_sync.handler({"run": "midnight"}, None)
    assert chamadas == []


def test_handler_termina_com_erro_quando_um_passo_falha_ou_o_sync_nao_lista(monkeypatch):
    _handler(monkeypatch, falhas=[rotina.RoutineFailure(2, "close_day", "RuntimeError")])
    with pytest.raises(lambda_intervals_sync.DailyRoutineFailed):
        lambda_intervals_sync.handler({"run": "nightly"}, None)

    chamadas = _handler(monkeypatch, sync_erro=intervals_sync.IntervalsSyncError("sem lista"))
    with pytest.raises(intervals_sync.IntervalsSyncError):
        lambda_intervals_sync.handler({}, None)
    assert chamadas == ["sync", ("catch_up", None, False)]


@pytest.mark.parametrize(
    "evento",
    [
        {"run": "nightly", "dryrun": True},
        {"run": "nightly", "user_ids": [True]},
        {"run": "nightly", "user_ids": [2.5]},
        {"run": "nightly", "user_ids": ["12"]},
        {"run": "nightly", "days": True},
        {"run": "nightly", "days": 7.5},
        {"run": "nightly", "days": "7"},
        [],
        ["nightly"],
        "nightly",
    ],
)
def test_handler_recusa_evento_ambiguo_antes_de_qualquer_escrita(monkeypatch, evento):
    chamadas = _handler(monkeypatch)
    with pytest.raises(lambda_intervals_sync.IntervalsSyncEventError):
        lambda_intervals_sync.handler(evento, None)
    assert chamadas == []


def test_falha_ao_importar_a_rotina_nao_impede_o_sync(monkeypatch):
    chamadas = _handler(monkeypatch)
    monkeypatch.delattr(app, "nutrition_daily_routine")
    monkeypatch.setitem(sys.modules, "app.nutrition_daily_routine", None)
    with pytest.raises(ImportError):
        lambda_intervals_sync.handler({"run": "nightly"}, None)
    assert chamadas == ["sync"]


def test_consultas_por_usuario(banco):
    """Teto de `execute` por usuário (cada um é uma chamada à Data API), com os caches de schema quentes; medido em
    16 numa noite comum e 44 numa de check-in. Begin e commit/rollback de cada unidade de trabalho não entram."""
    _rodar(banco, dry_run=True)
    banco.statements = 0
    _rodar(banco, dry_run=True)
    com_checkin = banco.statements
    _rodar(banco)
    banco.statements = 0
    _rodar(banco)
    comum = banco.statements
    print(f"STATEMENTS rotina noite_de_checkin={com_checkin} noite_comum={comum}")
    assert comum <= 18 and com_checkin <= 47
