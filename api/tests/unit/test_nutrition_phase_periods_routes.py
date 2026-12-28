"""Rotas dos períodos com data de refeed/diet break (`app/nutrition_phase_periods.py`, #385 L93c2) sem banco real:
criar/listar/cancelar, 409 de sobreposição, 422 pelo dono, cancelamento idempotente, alvo (aluno/coach) e a
migração 128 ausente. Banco em memória: `tests/support/nutrition_fake.py`."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import nutrition_phase_periods as mod
from app import nutrition_schema as schema
from app import nutrition_targets_service as svc
from app.access import service as access_service
from app.domain.nutrition import phases
from app.domain.nutrition.daily_target import TargetWindow
from app.domain.nutrition.labels import limitation_label
from app.security import Identity, get_current_identity
from tests.support.nutrition_fake import FakeConn, FakeCursor, FakeNutritionDB
from tests.unit.test_nutricao_alvo_permissoes_rbac import PT, SO_VER, FakePermissoes, _negado

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

ALUNO = 2
INICIO = date(2026, 12, 5)
HOJE = date(2026, 12, 1)


@pytest.fixture
def db(monkeypatch):
    banco = FakeNutritionDB()
    monkeypatch.setattr(mod, "get_conn", banco.conn)
    monkeypatch.setattr(mod, "_today_for", lambda conn, user_id: HOJE)
    monkeypatch.setattr(svc, "has_body_measurements_table", lambda cur: True)
    mod.reset_table_cache()
    yield banco
    mod.reset_table_cache()


def _client(role: str = "admin", user_id: int = 1) -> TestClient:
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role=role, source="session")
    return TestClient(app, raise_server_exceptions=False)


def _criar(cliente, kind="refeed", inicio=INICIO, dias=1, **extra):
    corpo = {"user_id": ALUNO, "kind": kind, "starts_on": inicio.isoformat(),
             "ends_on": (inicio + timedelta(days=dias - 1)).isoformat(), **extra}
    return cliente.post("/nutrition/phase-periods", json=corpo)


def test_o_router_esta_no_app_real_da_api_core():
    from app.main import app

    caminhos = app.openapi()["paths"]
    assert "/nutrition/phase-periods" in caminhos
    assert "/nutrition/phase-periods/{period_id}/cancel" in caminhos


def test_cria_lista_e_cancela_de_forma_idempotente(db):
    cliente = _client()
    resp = _criar(cliente, "diet_break", dias=phases.MAX_DIET_BREAK_PERIOD_DAYS)  # borda exata do teto
    assert resp.status_code == 201, resp.text
    item = resp.json()["item"]
    assert (item["kind"], item["user_id"], item["cancelled"]) == ("diet_break", ALUNO, False)
    assert ("user", ALUNO) in db.locks
    assert db.locks.index(("current", ALUNO)) < db.locks.index(("user", ALUNO))  # ordem: plano vigente antes de users

    lista = cliente.get("/nutrition/phase-periods", params={"user_id": ALUNO}).json()
    assert [i["id"] for i in lista["items"]] == [item["id"]]
    assert item["ended"] is False and [i["ended"] for i in lista["items"]] == [False]
    assert lista["constants"]["max_days"] == {"refeed": phases.MAX_REFEED_PERIOD_DAYS,
                                              "diet_break": phases.MAX_DIET_BREAK_PERIOD_DAYS}

    antes = len(db.locks)
    primeiro = cliente.post(f"/nutrition/phase-periods/{item['id']}/cancel")
    assert primeiro.status_code == 200 and primeiro.json()["item"]["cancelled"] is True and primeiro.json()["item"]["ended"] is True
    novas = list(db.locks)[antes:]
    assert novas.index(("current", ALUNO)) < novas.index(("user", ALUNO))  # mesma ordem no encerramento
    cancelado_em = primeiro.json()["item"]["cancelled_at"]
    escritas = list(db.writes)
    segundo = cliente.post(f"/nutrition/phase-periods/{item['id']}/cancel")
    assert segundo.status_code == 200 and segundo.json()["item"]["cancelled_at"] == cancelado_em
    assert db.writes == escritas  # idempotente: nada gravado de novo

    lista = cliente.get("/nutrition/phase-periods", params={"user_id": ALUNO}).json()
    assert [(i["cancelled"], i["ended"]) for i in lista["items"]] == [(True, True)]  # cancelado continua na lista, com flag
    with db.conn() as conn, conn.cursor() as cur:
        assert mod.load_phase_periods(cur, ALUNO) == ()


def test_sobreposicao_com_periodo_ativo_409_e_cancelado_libera(db):
    cliente = _client()
    criado = _criar(cliente, "refeed", dias=2).json()["item"]
    resp = _criar(cliente, "diet_break", inicio=INICIO + timedelta(days=1), dias=7)
    assert resp.status_code == 409
    detalhe = resp.json()["detail"]
    assert detalhe["error"] == phases.ERR_PHASE_PERIOD_OVERLAP and detalhe["period"]["id"] == criado["id"]
    assert detalhe["message"] == limitation_label(phases.ERR_PHASE_PERIOD_OVERLAP)
    # Encostado (dia seguinte ao fim) não sobrepõe.
    assert _criar(cliente, "refeed", inicio=INICIO + timedelta(days=2)).status_code == 201
    cliente.post(f"/nutrition/phase-periods/{criado['id']}/cancel")
    assert _criar(cliente, "diet_break", inicio=INICIO - timedelta(days=3), dias=4).status_code == 201
    with db.conn() as conn, conn.cursor() as cur:
        periodos = mod.load_phase_periods(cur, ALUNO)
    assert [(p.kind, p.start) for p in periodos] == [
        (phases.PhaseKind.DIET_BREAK, INICIO - timedelta(days=3)), (phases.PhaseKind.REFEED, INICIO + timedelta(days=2))
    ]


@pytest.mark.parametrize(
    "kind,inicio,fim,codigo",
    [
        ("refeed", INICIO, INICIO - timedelta(days=1), phases.ERR_PHASE_PERIOD_END_BEFORE_START),
        ("refeed", INICIO, INICIO + timedelta(days=phases.MAX_REFEED_PERIOD_DAYS), phases.ERR_REFEED_PERIOD_TOO_LONG),
        ("diet_break", INICIO, INICIO + timedelta(days=phases.MAX_DIET_BREAK_PERIOD_DAYS),
         phases.ERR_DIET_BREAK_PERIOD_TOO_LONG),
        ("cutting", INICIO, INICIO, phases.ERR_PHASE_PERIOD_KIND_INVALID),
        ("xyz", INICIO, INICIO, phases.ERR_PHASE_PERIOD_KIND_INVALID),
    ],
)
def test_periodo_fora_das_regras_do_dono_422_sem_gravar(db, kind, inicio, fim, codigo):
    resp = _client().post("/nutrition/phase-periods", json={"user_id": ALUNO, "kind": kind, "starts_on": inicio.isoformat(),
                                                            "ends_on": fim.isoformat()})
    assert resp.status_code == 422
    assert resp.json()["detail"] == {"error": codigo, "message": limitation_label(codigo)}
    assert db.phase_periods == []


def test_campo_extra_e_recusado(db):
    assert _criar(_client(), extra_field=1).status_code == 422


def test_tabela_ausente_lista_vazia_e_escrita_503(db):
    db.phase_periods_table = False
    cliente = _client()
    lista = cliente.get("/nutrition/phase-periods", params={"user_id": ALUNO})
    assert lista.status_code == 200 and lista.json()["items"] == []
    for resp in (_criar(cliente), cliente.post("/nutrition/phase-periods/1/cancel")):
        assert resp.status_code == 503
        assert resp.json()["detail"]["error"] == mod.ERR_TABLE_MISSING
    with db.conn() as conn, conn.cursor() as cur:
        assert mod.load_phase_periods(cur, ALUNO) == ()


def test_usuario_comum_cria_os_proprios_e_e_negado_em_terceiro(db):
    proprio = _client("regular", ALUNO)
    assert _criar(proprio, user_id=None).status_code == 201
    assert proprio.get("/nutrition/phase-periods").json()["user_id"] == ALUNO
    outro = _client("regular", 3)
    assert outro.get("/nutrition/phase-periods", params={"user_id": ALUNO}).status_code == 403
    assert _criar(outro).status_code == 403
    # Por id: período alheio = 404, igual ao inexistente.
    resp = outro.post(f"/nutrition/phase-periods/{db.phase_periods[0]['id']}/cancel")
    assert resp.status_code == 404 and resp.json()["detail"]["error"] == mod.ERR_NOT_FOUND
    assert db.phase_periods[0]["cancelled_at"] is None


def test_coach_com_vinculo_alcanca_o_aluno_e_sem_vinculo_e_negado(db, permissoes_por_papel, monkeypatch):
    """PT (escopo `alunos`): só com vínculo ativo; a consulta de vínculo é a de 2 parâmetros (trainer, aluno)."""
    vinculos: set[tuple[int, int]] = set()
    concessoes = permissoes_por_papel.fetch_rows

    def _fetch(sql, params=()):
        if len(params) == 2:
            return [{"x": 1}] if tuple(params) in vinculos else []
        return concessoes(sql, params)

    monkeypatch.setattr(permissoes_por_papel, "fetch_rows", _fetch)
    coach = _client("personal_trainer", 8)
    assert _criar(coach).status_code == 403
    assert coach.get("/nutrition/phase-periods", params={"user_id": ALUNO}).status_code == 403
    vinculos.add((8, ALUNO))
    criado = _criar(coach)
    assert criado.status_code == 201 and criado.json()["item"]["user_id"] == ALUNO
    assert coach.post(f"/nutrition/phase-periods/{criado.json()['item']['id']}/cancel").status_code == 200


def test_cache_da_tabela_guarda_so_o_positivo(db):
    db.phase_periods_table = False
    with db.conn() as conn, conn.cursor() as cur:
        assert mod.has_table(cur) is False
        db.phase_periods_table = True
        assert mod.has_table(cur) is True  # o negativo não fica guardado
        db.phase_periods_table = False
        assert mod.has_table(cur) is True  # o positivo fica (a tabela não some depois da 128)
    mod.reset_table_cache()
    with db.conn() as conn, conn.cursor() as cur:
        assert mod.has_table(cur) is False


def test_aluno_inexistente_404_sem_gravar(db):
    resp = _client().post("/nutrition/phase-periods", json={"user_id": 999, "kind": "refeed",
                                                            "starts_on": INICIO.isoformat(), "ends_on": INICIO.isoformat()})
    assert resp.status_code == 404
    assert resp.json()["detail"] == {"error": "user_not_found", "message": limitation_label("user_not_found")}
    assert db.phase_periods == []


def test_criar_e_cancelar_regrava_a_meta_guardada_do_dia(db, monkeypatch):
    """Cutting publicado SEM padrão e meta de amanhã já guardada: o refeed de amanhã a leva à manutenção (fase do
    dono); cancelar volta à meta de cutting. Só ATUALIZA: o dia sem meta guardada continua sem meta, e a meta guardada
    DEPOIS do período não é regravada (janela só dos dias do período, sem assentamento)."""
    amanha = HOJE + timedelta(days=1)
    depois_do_periodo = amanha + timedelta(days=3)
    db.add_weight(ALUNO, HOJE - timedelta(days=1), 80, body_fat_percent=Decimal("18.0"), fat_free_mass_kg=Decimal("65.6"))
    db.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE - timedelta(days=7),
                published_at=db.now - timedelta(days=7))
    with db.conn() as conn:
        for dia in (amanha, depois_do_periodo):
            svc.ensure_daily_targets(conn, ALUNO, TargetWindow(dia, dia, dia), today=HOJE)
    antes = dict(db.targets[(ALUNO, amanha)])
    assert antes["phase_kind"] is None
    fora = dict(db.targets[(ALUNO, depois_do_periodo)])

    janelas = []
    original = svc.ensure_daily_targets

    def _espiao(conn, user_id, janela, **kw):
        janelas.append(janela)
        return original(conn, user_id, janela, **kw)

    monkeypatch.setattr(svc, "ensure_daily_targets", _espiao)
    cliente = _client()
    criado = _criar(cliente, "refeed", inicio=amanha, dias=2)
    assert criado.status_code == 201, criado.text
    depois = db.targets[(ALUNO, amanha)]
    assert depois["phase_kind"] == phases.PhaseKind.REFEED.value
    assert float(depois["kcal_target"]) > float(antes["kcal_target"])
    assert (ALUNO, amanha + timedelta(days=1)) not in db.targets  # sem meta guardada: nada é criado
    assert db.targets[(ALUNO, depois_do_periodo)] == fora  # fora do período: intocada

    assert cliente.post(f"/nutrition/phase-periods/{criado.json()['item']['id']}/cancel").status_code == 200
    volta = db.targets[(ALUNO, amanha)]
    assert volta["phase_kind"] is None and float(volta["kcal_target"]) == float(antes["kcal_target"])
    # criar e cancelar: janela = só os 2 dias do período, sem criar dia novo
    assert [(j.date_from, j.date_to) for j in janelas] == [(amanha, amanha + timedelta(days=1))] * 2
    assert all(j.create_until < j.date_from for j in janelas)


def test_ended_sem_cancelamento_so_depois_do_ultimo_dia(db, monkeypatch):
    cliente = _client()
    criado = _criar(cliente, "refeed", dias=2).json()["item"]  # 05/12 a 06/12
    assert criado["ended"] is False
    # 409 traz o periodo com a flag.
    assert _criar(cliente, "diet_break", dias=3).json()["detail"]["period"]["ended"] is False
    ultimo_dia = INICIO + timedelta(days=1)
    for hoje, esperado in ((ultimo_dia, False), (ultimo_dia + timedelta(days=1), True)):
        monkeypatch.setattr(mod, "_today_for", lambda conn, user_id, h=hoje: h)
        itens = cliente.get("/nutrition/phase-periods", params={"user_id": ALUNO}).json()["items"]
        assert [(i["cancelled"], i["ended"]) for i in itens] == [(False, esperado)]


# --- #695: "vai treinar nesses dias?" (coluna da 151) ----------------------------------------------------------------


class _Cursor695(FakeCursor):
    def execute(self, sql, params=None):
        db, p = self.db, tuple(params or ())
        if sql == schema.column_sql() and p == (schema.PHASE_PERIODS_TABLE, schema.PHASE_TRAINING_COLUMN):
            return self._result([{"n": int(db.training_column)}])
        if sql in (mod.INSERT_ANSWER_SQL, mod.ANSWER_SQL):
            assert db.training_column, "SQL cita training_expected sem a coluna da 151"
        if sql == mod.INSERT_ANSWER_SQL:
            super().execute(mod.INSERT_SQL, p[:4])
            db.phase_periods[-1]["training_expected"] = p[4]
            return None
        if sql == mod.ANSWER_SQL:
            next(r for r in db.phase_periods if r["id"] == p[1])["training_expected"] = p[0]
            db.writes.append(f"answer phase period {p[1]}")
            return self._result([])
        return super().execute(sql, params)


@pytest.fixture
def db151(db, monkeypatch):
    db.training_column = True
    db.__class__ = type("Fake695", (FakeNutritionDB,), {
        "conn": lambda self: type("Conn695", (FakeConn,), {"cursor": lambda c: _Cursor695(c.db)})(self),
    })
    monkeypatch.setattr(mod, "get_conn", db.conn)
    schema.reset_nutrition_tables_cache()
    yield db
    schema.reset_nutrition_tables_cache()


def _trocar(cliente, period_id, valor):
    return cliente.patch(f"/nutrition/phase-periods/{period_id}", json={"training_expected": valor})


@pytest.mark.parametrize("resposta", [True, False, None])
def test_cria_com_a_resposta_e_devolve_na_lista(db151, resposta):
    cliente = _client()
    extra = {} if resposta is None else {"training_expected": resposta}
    criado = _criar(cliente, **extra)
    assert criado.status_code == 201, criado.text
    assert criado.json()["item"]["training_expected"] is resposta
    nota = 'Sem resposta, vale como "Não vou treinar".' if resposta is None else None
    assert criado.json()["item"]["training_unanswered_note"] == nota
    assert cliente.get("/nutrition/phase-periods", params={"user_id": ALUNO}).json()["items"][0]["training_expected"] is resposta
    with db151.conn() as conn, conn.cursor() as cur:
        assert mod.load_phase_periods(cur, ALUNO)[0].training_expected is resposta


@pytest.mark.parametrize("valor", ["sim", 1, "true"])
def test_resposta_que_nao_e_booleano_e_recusada(db151, valor):
    assert _criar(_client(), training_expected=valor).status_code == 422
    assert db151.phase_periods == []


@pytest.mark.parametrize("valor", ["true", 1])
def test_troca_por_valor_que_nao_e_booleano_422_sem_gravar(db151, valor):
    cliente = _client()
    pid = _criar(cliente).json()["item"]["id"]
    escritas = list(db151.writes)
    assert _trocar(cliente, pid, valor).status_code == 422
    assert db151.writes == escritas


def test_troca_a_resposta_com_os_mesmos_locks_e_sem_regravar_o_igual(db151):
    cliente = _client()
    pid = _criar(cliente).json()["item"]["id"]
    antes = len(db151.locks)
    resp = _trocar(cliente, pid, True)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "updated" and resp.json()["item"]["training_expected"] is True
    novas = list(db151.locks)[antes:]
    assert novas.index(("current", ALUNO)) < novas.index(("user", ALUNO))
    escritas = list(db151.writes)
    assert _trocar(cliente, pid, True).status_code == 200 and db151.writes == escritas
    assert _trocar(cliente, pid, None).json()["item"]["training_expected"] is None
    for corpo in ({}, {"training_expected": True, "kind": "refeed"}):
        assert cliente.patch(f"/nutrition/phase-periods/{pid}", json=corpo).status_code == 422


def test_troca_em_periodo_cancelado_409_e_alheio_404(db151):
    cliente = _client()
    pid = _criar(cliente).json()["item"]["id"]
    outro = _client("regular", 3)
    for alvo in (pid, pid + 99):
        resp = _trocar(outro, alvo, True)
        assert resp.status_code == 404 and resp.json()["detail"]["error"] == mod.ERR_NOT_FOUND
    cliente.post(f"/nutrition/phase-periods/{pid}/cancel")
    resp = _trocar(cliente, pid, True)
    assert resp.status_code == 409
    assert resp.json()["detail"] == {"error": mod.ERR_CANCELLED, "message": limitation_label(mod.ERR_CANCELLED)}
    assert limitation_label(mod.ERR_CANCELLED) != mod.ERR_CANCELLED
    assert db151.phase_periods[0].get("training_expected") is None


def test_troca_rbac_dono_vinculo_so_ver_e_sem_credencial(db151, monkeypatch):
    """Aluno no alheio (404) e admin no de terceiro (200) já estão nos dois testes acima."""
    pid = _criar(_client()).json()["item"]["id"]
    perms = FakePermissoes()
    perms.por_usuario[ALUNO] = FakePermissoes._grupo("usuario")
    monkeypatch.setattr(access_service, "_db", perms)

    assert _trocar(_client("regular", ALUNO), pid, True).status_code == 200
    coach = _client("personal_trainer", PT)
    escritas = list(db151.writes)
    for alvo in (pid, pid + 99):  # sem vínculo: igual ao inexistente
        resp = _trocar(coach, alvo, False)
        assert resp.status_code == 404 and resp.json()["detail"]["error"] == mod.ERR_NOT_FOUND
    _negado(_trocar(_client("regular", SO_VER), pid, False))
    app = FastAPI()
    app.include_router(mod.router)
    assert _trocar(TestClient(app), pid, False).status_code == 401
    assert db151.writes == escritas and db151.phase_periods[0]["training_expected"] == 1

    perms.vinculos.add((PT, ALUNO))
    assert _trocar(coach, pid, False).status_code == 200
    assert db151.phase_periods[0]["training_expected"] == 0


def test_sem_a_151_le_como_nao_informado_e_gravar_sim_ou_nao_503(db151):
    db151.training_column = False
    cliente = _client()
    criado = _criar(cliente)
    assert criado.status_code == 201 and criado.json()["item"]["training_expected"] is None
    pid = criado.json()["item"]["id"]
    assert _trocar(cliente, pid, None).status_code == 200
    for resp in (_trocar(cliente, pid, False), _criar(cliente, inicio=INICIO + timedelta(days=9), training_expected=True)):
        assert resp.status_code == 503
        assert resp.json()["detail"]["error"] == mod.ERR_TRAINING_COLUMN_MISSING
        assert mod.TRAINING_MIGRATION in resp.json()["detail"]["message"]
    assert len(db151.phase_periods) == 1


def test_trocar_a_resposta_regrava_a_meta_guardada_do_dia(db151, monkeypatch):
    """Plano com equilíbrio semanal e Modelo que treina todo dia: "sim" soma a previsão ao dia; "não" volta à conta de
    antes e marca o motivo."""
    amanha = HOJE + timedelta(days=1)
    db151.add_weight(ALUNO, HOJE - timedelta(days=1), 80, body_fat_percent=Decimal("18.0"), fat_free_mass_kg=Decimal("65.6"))
    db151.add_plan(ALUNO, status="published", strategy="cutting", effective_from=HOJE - timedelta(days=7),
                   published_at=db151.now - timedelta(days=7), weekly_balance=1)
    monkeypatch.setattr(svc, "load_template_slots", lambda uid: [(d, True, 60.0) for d in range(1, 8)])
    with db151.conn() as conn:
        svc.ensure_daily_targets(conn, ALUNO, TargetWindow(amanha, amanha, amanha), today=HOJE)
    cliente = _client()
    pid = _criar(cliente, inicio=amanha).json()["item"]["id"]
    nulo = dict(db151.targets[(ALUNO, amanha)])
    assert _trocar(cliente, pid, True).status_code == 200
    sim = dict(db151.targets[(ALUNO, amanha)])
    assert float(sim["kcal_target"]) > float(nulo["kcal_target"]) and sim["phase_kind"] == "refeed"
    assert _trocar(cliente, pid, False).status_code == 200
    nao = db151.targets[(ALUNO, amanha)]
    assert float(nao["kcal_target"]) == float(nulo["kcal_target"])
    assert nao["inputs_json"]["forecast"]["phase_off"] == "refeed:declined"


def test_cancelamento_concorrente_e_visto_pela_releitura_com_trava(db151, monkeypatch):
    """REPEATABLE READ simulado: o SELECT comum repete o retrato da primeira leitura; outro pedido cancela o período
    enquanto este espera o lock de `users`. Só a releitura FOR UPDATE enxerga o cancelamento."""
    pid = _criar(_client()).json()["item"]["id"]

    class _Retrato(_Cursor695):
        retrato = None

        def execute(self, sql, params=None):
            if sql == mod.LOCK_USER_SQL:
                self.db.phase_periods[0]["cancelled_at"] = self.db.now
            if sql != mod.BY_ID_SQL:
                return super().execute(sql, params)
            if self.retrato is None:
                super().execute(sql, params)
                self.retrato = dict(self.fetchone())
            return self._result([self.retrato])

    monkeypatch.setattr(mod, "get_conn", lambda: type("ConnRetrato", (FakeConn,), {"cursor": lambda c: _Retrato(c.db)})(db151))
    regravadas = []
    monkeypatch.setattr(svc, "ensure_daily_targets", lambda *a, **k: regravadas.append(a))
    escritas, antes = list(db151.writes), len(db151.locks)

    resp = _trocar(_client(), pid, True)

    assert resp.status_code == 409 and resp.json()["detail"]["error"] == mod.ERR_CANCELLED, resp.text
    assert db151.writes == escritas and regravadas == []
    assert db151.phase_periods[0].get("training_expected") is None
    novas = list(db151.locks)[antes:]
    assert novas.index(("current", ALUNO)) < novas.index(("user", ALUNO)) < novas.index(("period", pid))


def test_texto_do_sem_resposta_na_pausa(db151):
    cliente = _client()
    criado = _criar(cliente, "diet_break")
    nota = 'Sem resposta, vale como "Vou treinar".'
    pid = criado.json()["item"]["id"]
    assert criado.json()["item"]["training_unanswered_note"] == nota
    assert criado.json()["item"]["training_expected"] is None
    lista = cliente.get("/nutrition/phase-periods", params={"user_id": ALUNO}).json()["items"]
    assert lista[0]["training_unanswered_note"] == nota
    conflito = _criar(cliente, "diet_break")
    assert conflito.status_code == 409 and conflito.json()["detail"]["period"]["training_unanswered_note"] == nota
    assert _trocar(cliente, pid, False).json()["item"]["training_unanswered_note"] is None
    assert _trocar(cliente, pid, None).json()["item"]["training_unanswered_note"] == nota
