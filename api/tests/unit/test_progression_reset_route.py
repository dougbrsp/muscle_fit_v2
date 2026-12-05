"""POST /exercises/{exercise_id}/progression-reset (#421, ADR 0056): permissao, 404, 409,
ordem INSERT -> DELETE das trilhas (etapa 1, sem reavaliacao), recongelamento numa transacao
nova depois do commit (etapa 2) e resposta."""

from __future__ import annotations

import contextlib
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app import progression_reset_service as svc
from app import services
from app.domain import prescription_service
from app.main import app
from app.security import Identity, get_current_identity

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

ROTA = "/exercises/{}/progression-reset"
AGORA = datetime(2026, 12, 4, 10, 30, 15, 123456)


class _Cursor:
    def __init__(self, banco, conexao):
        self.banco = banco
        self.conexao = conexao
        self.rowcount = 0
        self._linhas = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.banco.log.append((" ".join(sql.split()), tuple(params)))
        s = sql.lstrip().upper()
        self._linhas = []
        if s.startswith("INSERT"):
            self.conexao.reset_pendente = True
        elif "E.ID AS EXERCISE_ID" in s:
            # list_exercise_logs: execucao de 80 kg; o reinicio so e visivel confirmado ou na propria conexao
            visivel = self.banco.reset_confirmado or self.conexao.reset_pendente
            self._linhas = [
                {"exercise_id": 1, "activity_id": 11, "mapping_id": 42, "local_date": date(2026, 11, 1),
                 "equipment_catalog_id": None, "form_practice": 0, "progression_reset": 1 if visivel else 0}
            ]
        elif "FROM EXERCISE_SETS" in s:
            self._linhas = [{"exercise_id": 1, "set_number": 1, "set_type": "working", "reps": 10, "weight_kg": 80,
                             "rpe": 8, "measure": None, "duration_seconds": None, "reps_pending": 0}]
        elif s.startswith("SELECT ID FROM EXERCISE_CATALOG"):
            self._linhas = [{"id": params[0]}] if self.banco.catalogo else []
        elif "EXERCISE_LEGACY_ID_MAP" in s:
            self._linhas = [{"old_exercise_id": 7}]
        elif "FROM WORKOUT_PLANS WP" in s:
            # o fake aplica o filtro do SQL: dono, status, data e exercicio
            user_id, status, hoje, *ids = params
            self._linhas = [
                {"plan_id": f["id"], "plan_type": None, "row_id": linha}
                for f in self.banco.fichas
                if f["user_id"] == user_id and f["status"] == status and f["plan_date"] >= hoje
                for linha, mapping in f["linhas"]
                if mapping in ids
            ]
        elif "WPE.PLAN_ID = A.WORKOUT_PLAN_ID" in s:
            self._linhas = self.banco.planejado
        elif "FROM ACTIVITIES" in s:
            self._linhas = self.banco.sessoes.get(params[1], [])
        elif s.startswith("DELETE"):
            self.rowcount = self.banco.trilhas

    def fetchall(self):
        return self._linhas

    def fetchone(self):
        return self._linhas[0] if self._linhas else None


class _Banco:
    def __init__(self):
        self.log: list[tuple[str, tuple]] = []
        self.catalogo = True
        self.trilhas = 3
        self.sessoes: dict[str, list[dict]] = {
            "done": [{"id": 11, "local_date": date(2026, 11, 1), "started_at": datetime(2026, 11, 1, 9), "ended_at": None}]
        }
        self.planejado: list[dict] = []
        self.fichas: list[dict] = []
        self.congelamentos: list[tuple] = []
        self.transacoes = 0
        self.reavaliacoes: list[tuple] = []
        self.reset_confirmado = False
        self.conexoes: list[_Conexao] = []


class _Conexao:
    def __init__(self, banco, n):
        self.banco, self.n, self.reset_pendente = banco, n, False

    def cursor(self):
        return _Cursor(self.banco, self)


@pytest.fixture
def banco(monkeypatch):
    b = _Banco()

    @contextlib.contextmanager
    def _transaction():
        b.transacoes += 1
        conn = _Conexao(b, b.transacoes)
        b.conexoes.append(conn)
        b.log.append(("BEGIN", (conn.n,)))
        try:
            yield conn
        except BaseException:
            b.log.append(("ROLLBACK", (conn.n,)))
            raise
        b.reset_confirmado = b.reset_confirmado or conn.reset_pendente
        b.log.append(("COMMIT", (conn.n,)))

    def _reavaliar(conn, user_id, activity_id, *, anchor_at=None):
        b.log.append(("REEVALUATE", (user_id, activity_id, anchor_at)))
        b.reavaliacoes.append((user_id, activity_id, anchor_at))
        return {"ok": True}

    monkeypatch.setattr(svc, "transaction", _transaction)
    monkeypatch.setattr(services, "transaction", _transaction)  # leitores com conexao propria
    monkeypatch.setattr(svc, "canonical_exercise_ids", lambda cur, ids: {int(i): (None if int(i) == 404 else 42) for i in ids})
    monkeypatch.setattr(svc, "user_timezone", lambda conn, uid: "America/Sao_Paulo")
    monkeypatch.setattr(svc, "user_now", lambda tz: AGORA)
    monkeypatch.setattr(svc.progression_state, "reevaluate_after_correction", _reavaliar)

    def _congelar(conn, plan_id, **kw):
        assert conn.n == 2  # etapa 2: transacao nova
        b.log.append(("FREEZE", (plan_id, tuple(kw["exercise_ids"]))))
        b.congelamentos.append((plan_id, kw))
        return len(kw["exercise_ids"])

    def _sync(conn, row_id):
        assert conn.n == 2
        b.log.append(("SYNC", (row_id,)))

    monkeypatch.setattr(svc.services, "_freeze_plan_prescriptions", _congelar)
    monkeypatch.setattr(svc.services, "sync_load_target_from_frozen_suggestion", _sync)
    return b


def _cliente(role="regular", user_id=5):
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role=role, source="session")
    return TestClient(app)


@pytest.fixture(autouse=True)
def _limpa_overrides():
    yield
    app.dependency_overrides.pop(get_current_identity, None)


def test_sem_progressao_editar_e_403_e_nao_toca_o_banco(banco):
    resposta = _cliente(role="sem_grupo").post(ROTA.format(9))
    assert resposta.status_code == 403
    assert banco.log == [] and banco.transacoes == 0


def test_exercicio_fora_do_catalogo_e_404(banco):
    assert _cliente().post(ROTA.format(404)).status_code == 404
    banco.catalogo = False
    assert _cliente().post(ROTA.format(9)).status_code == 404
    assert not any(sql.startswith(("INSERT", "DELETE")) for sql, _ in banco.log)


def test_treino_em_andamento_com_o_canonico_e_409_sem_escrita(banco):
    banco.sessoes["in_progress"] = [{"id": 99}]
    resposta = _cliente().post(ROTA.format(9))
    assert resposta.status_code == 409
    assert resposta.json()["detail"] == svc.ACTIVE_WORKOUT_MESSAGE
    assert not any(sql.startswith(("INSERT", "DELETE")) for sql, _ in banco.log)
    assert banco.reavaliacoes == []
    consulta = next(p for sql, p in banco.log if "FROM activities" in sql)
    assert consulta == (5, "in_progress", 7, 42)  # dono + canonico e id legado


def test_exercicio_planejado_na_ficha_do_treino_em_andamento_e_409_sem_escrita(banco):
    banco.planejado = [{"id": 99}]
    resposta = _cliente().post(ROTA.format(9))
    assert resposta.status_code == 409
    assert resposta.json()["detail"] == svc.ACTIVE_WORKOUT_MESSAGE
    assert not any(sql.startswith(("INSERT", "DELETE")) for sql, _ in banco.log)
    sql, params = next((sql, p) for sql, p in banco.log if "wpe.plan_id = a.workout_plan_id" in sql)
    assert "wpe.mapping_id IN (%s, %s)" in sql
    assert params == (5, "in_progress", 7, 42)


def test_ordem_insert_delete_sem_reavaliacao_na_etapa_1_e_resposta(banco):
    resposta = _cliente(user_id=5).post(ROTA.format(9))
    assert resposta.status_code == 200
    assert resposta.json() == {
        "exercise_id": 42,
        "reset_at": "2026-12-04T10:30:15",
        "removed_tracks": 3,
        "refrozen_plans": 0,
        "refreeze_failed": False,
    }
    assert banco.transacoes == 2
    passos = [sql.split()[0] for sql, _ in banco.log if sql.split()[0] in ("INSERT", "DELETE", "REEVALUATE")]
    assert passos == ["INSERT", "DELETE"]
    insert = next((sql, p) for sql, p in banco.log if sql.startswith("INSERT"))
    assert "exercise_progression_resets (user_id, canonical_exercise_id, reset_at)" in insert[0]
    assert insert[1] == (5, 42, datetime(2026, 12, 4, 10, 30, 15))
    delete = next((sql, p) for sql, p in banco.log if sql.startswith("DELETE"))
    assert "FROM progression_tracks WHERE user_id = %s AND exercise_id IN (%s, %s)" in delete[0]
    assert delete[1] == (5, 7, 42)
    assert banco.reavaliacoes == []  # reavaliacao sincrona estouraria o limite de 29 s


def test_progresso_devolve_o_ultimo_reinicio_e_sem_referencia_e_insufficient_data():
    from tests.unit.test_dashboard_exposure_service import EXERCICIO, JANELA, USUARIO, FakeDb

    from app.intelligence.dashboard import exposure_service
    from app.intelligence.dashboard.contracts import ExerciseProgressResponse
    from app.intelligence.dashboard.metrics_registry import ExerciseProgressionStatus

    reinicio = datetime(2026, 12, 4, 10, 30, 15)

    class ComReinicio(FakeDb):
        def respond(self, sql, params):
            if "MAX(reset_at)" in sql:
                assert params == (USUARIO, EXERCICIO)
                return [{"reset_at": reinicio}]
            return super().respond(sql, params)

    payload = exposure_service.build_exercise_progress(ComReinicio([]), EXERCICIO, user_id=USUARIO, window=JANELA)
    assert payload["progression_reset_at"] == reinicio
    assert payload["status"] == ExerciseProgressionStatus.INSUFFICIENT_DATA.value
    assert ExerciseProgressResponse.model_validate(payload).progression_reset_at == reinicio
    # sem reinicio: o campo vem nulo
    assert exposure_service.build_exercise_progress(FakeDb([]), EXERCICIO, user_id=USUARIO, window=JANELA)[
        "progression_reset_at"
    ] is None


def test_so_o_bloqueio_consulta_sessoes_e_so_in_progress(banco):
    assert _cliente().post(ROTA.format(9)).status_code == 200
    consultas = [(sql, p) for sql, p in banco.log if "JOIN exercises e" in sql]
    assert len(consultas) == 1 and "IS NULL" not in consultas[0][0]
    assert consultas[0][1][1] == "in_progress"


def test_removed_tracks_vem_do_rowcount_do_delete(banco):
    banco.trilhas = 0
    assert _cliente().post(ROTA.format(9)).json()["removed_tracks"] == 0
    banco.trilhas = 5
    assert _cliente().post(ROTA.format(9)).json()["removed_tracks"] == 5


def _ficha(id_, linhas, status="planned", plan_date=date(2026, 12, 4), user_id=5):
    return {"id": id_, "user_id": user_id, "status": status, "plan_date": plan_date, "linhas": linhas}


def test_recongela_so_as_linhas_do_exercicio_nas_fichas_planejadas_de_hoje_em_diante(banco):
    banco.fichas = [
        _ficha(1, [(101, 42), (102, 99)]),  # canonico + outro exercicio na mesma ficha
        _ficha(2, [(201, 7)], plan_date=date(2026, 12, 10)),  # id legado
        _ficha(3, [(301, 42)], status="done"),
        _ficha(4, [(401, 42)], plan_date=date(2026, 12, 3)),  # ontem
        _ficha(5, [(501, 99)]),  # so outro exercicio
        _ficha(6, [(601, 42)], user_id=8),  # outro usuario
    ]
    resposta = _cliente(user_id=5).post(ROTA.format(9))
    assert resposta.status_code == 200
    assert resposta.json()["refrozen_plans"] == 2
    assert [(p, kw["exercise_ids"], kw["source"], kw["user_id"]) for p, kw in banco.congelamentos] == [
        (1, [101], "REFRESH", 5),
        (2, [201], "REFRESH", 5),
    ]
    sql, params = next((sql, p) for sql, p in banco.log if "FROM workout_plans wp" in sql)
    assert params == (5, "planned", date(2026, 12, 4), 7, 42)  # hoje no fuso do usuario (user_now)
    passos = [(sql.split()[0], p) for sql, p in banco.log if sql.split()[0] in ("DELETE", "UPDATE", "FREEZE", "SYNC")]
    assert passos == [
        ("DELETE", (5, 7, 42)),
        ("UPDATE", (101,)),
        ("FREEZE", (1, (101,))),
        ("SYNC", (101,)),
        ("UPDATE", (201,)),
        ("FREEZE", (2, (201,))),
        ("SYNC", (201,)),
    ]
    assert banco.transacoes == 2


def test_recongelamento_abre_transacao_nova_so_depois_do_commit_do_reinicio(banco):
    banco.fichas = [_ficha(1, [(101, 42)])]
    assert _cliente(user_id=5).post(ROTA.format(9)).status_code == 200
    passos = [
        sql.split()[0] if sql.split()[0] != "SELECT" or "workout_plans wp" not in sql else "PLANOS"
        for sql, _ in banco.log
        if sql.split()[0] in ("BEGIN", "COMMIT", "ROLLBACK", "INSERT", "DELETE", "UPDATE", "FREEZE", "SYNC")
        or "FROM workout_plans wp" in sql
    ]
    assert passos == ["BEGIN", "INSERT", "DELETE", "COMMIT", "BEGIN", "PLANOS", "UPDATE", "FREEZE", "SYNC", "COMMIT"]
    assert [p for sql, p in banco.log if sql in ("BEGIN", "COMMIT")] == [(1,), (1,), (2,), (2,)]


@pytest.mark.parametrize("exercicio", [404, 9])
def test_404_e_409_nao_abrem_a_etapa_2(banco, exercicio):
    banco.sessoes["in_progress"] = [{"id": 99}]
    assert _cliente().post(ROTA.format(exercicio)).status_code in (404, 409)
    assert banco.transacoes == 1 and banco.reset_confirmado is False


def test_falha_no_recongelamento_mantem_o_reinicio_e_devolve_refreeze_failed(banco, monkeypatch, caplog):
    banco.fichas = [_ficha(1, [(101, 42)])]

    def _quebra(conn, plan_id, **kw):
        raise RuntimeError("falha no motor")

    monkeypatch.setattr(svc.services, "_freeze_plan_prescriptions", _quebra)
    with caplog.at_level("ERROR", logger=svc.logger.name):
        resposta = _cliente(user_id=5).post(ROTA.format(9))
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["refreeze_failed"] is True and corpo["refrozen_plans"] == 0 and corpo["removed_tracks"] == 3
    assert banco.reset_confirmado is True
    assert [(sql, p) for sql, p in banco.log if sql in ("COMMIT", "ROLLBACK")] == [("COMMIT", (1,)), ("ROLLBACK", (2,))]
    assert any(r.exc_info for r in caplog.records)


def test_recongelamento_com_list_exercise_logs_real_nao_volta_a_carga_antiga(banco, monkeypatch):
    """Achado P1: o congelamento le os logs por conexao propria. Com o reinicio ja confirmado
    a execucao de 80 kg fica de fora e o load_target nao volta a 80."""
    banco.fichas = [_ficha(1, [(101, 42)])]
    cargas: dict[int, object] = {}

    def _congelar_lendo_logs(conn, plan_id, **kw):
        logs = services.list_exercise_logs(limit=50, user_id=kw["user_id"])  # real: abre transaction() propria
        ultima = prescription_service.last_execution_from_logs(logs, 42)
        for row_id in kw["exercise_ids"]:
            cargas[row_id] = None if ultima is None else ultima.last_load_kg
        return len(kw["exercise_ids"])

    monkeypatch.setattr(svc.services, "_freeze_plan_prescriptions", _congelar_lendo_logs)
    assert _cliente(user_id=5).post(ROTA.format(9)).json()["refreeze_failed"] is False
    assert cargas == {101: None}  # sem referencia: nao e a carga antiga de 80 kg

    # Controle: lida com o reinicio ainda NAO confirmado (como no codigo antigo), a carga antiga voltaria.
    banco.reset_confirmado = False
    banco.conexoes[0].reset_pendente = True  # a conexao da etapa 1 ve o proprio INSERT, as novas nao
    logs = services.list_exercise_logs(limit=50, user_id=5)
    assert float(prescription_service.last_execution_from_logs(logs, 42).last_load_kg) == 80.0
