"""#547 adaptive-v5.2: faixa do balanço real da meta (gasto ± incerteza − meta) no dono `daily_target`, rótulos em
`labels` e o bloco `target_balance_range` de `GET /nutrition/today` e `GET /nutrition/dashboard`."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from app import nutrition_dashboard as dash_mod
from app import nutrition_days as days_mod
from app.domain.nutrition import daily_target as dt
from app.domain.nutrition import labels
from app.domain.nutrition import strategy as st
from app.nutrition_targets_service import DiaryTargets
from app.domain.nutrition.daily_target import TargetAction
from tests.unit.test_nutrition_dashboard_routes import ALUNO, HOJE, _client, _publicar, db  # noqa: F401

# Valores sintéticos: gasto do dia 2.800 ± 250, meta 2.500 (tolerância de manutenção 5% = 140).
META, GASTO, INCERTEZA = 2500.0, 2800.0, 250.0


def test_cutting_sintetico_perto_da_manutencao() -> None:
    faixa = dt.target_balance_range(META, GASTO, INCERTEZA, "cutting")
    assert (faixa.low_kcal, faixa.high_kcal) == pytest.approx((50.0, 550.0))
    assert faixa.tolerance_kcal == pytest.approx(st.MAINT_TOLERANCE_SHARE * GASTO)  # 140 > 50
    assert faixa.status == dt.BALANCE_RANGE_NEAR_MAINTENANCE


@pytest.mark.parametrize("incerteza,status", [
    (100.0, dt.BALANCE_RANGE_OK),                 # pior ponta 200 > 140
    (250.0, dt.BALANCE_RANGE_NEAR_MAINTENANCE),   # pior ponta 50
    (400.0, dt.BALANCE_RANGE_CROSSES),            # pior ponta −100: superávit
])
def test_cutting(incerteza, status) -> None:
    assert dt.target_balance_range(META, GASTO, incerteza, st.Strategy.CUTTING).status == status


@pytest.mark.parametrize("meta,status", [
    (3200.0, dt.BALANCE_RANGE_OK),                # pior ponta: superávit de 3200 − (2800 + 100) = 300
    (3000.0, dt.BALANCE_RANGE_NEAR_MAINTENANCE),  # pior ponta 100 < 140
    (2850.0, dt.BALANCE_RANGE_CROSSES),           # gasto alto vira déficit
])
def test_bulking(meta, status) -> None:
    faixa = dt.target_balance_range(meta, GASTO, 100.0, "bulking")
    assert faixa.status == status and faixa.direction == st.Strategy.BULKING


def test_manutencao_dentro_e_fora_da_banda() -> None:
    assert dt.target_balance_range(GASTO, GASTO, 100.0, "maintenance").status == dt.BALANCE_RANGE_OK
    assert dt.target_balance_range(GASTO, GASTO, 250.0, "maintenance").status == dt.BALANCE_RANGE_OK
    assert dt.target_balance_range(GASTO, GASTO, 5000.0, "maintenance").status == dt.BALANCE_RANGE_OK


def test_refeed_no_cutting_vira_manutencao() -> None:
    faixa = dt.target_balance_range(GASTO, GASTO, 100.0, "cutting", "refeed")
    assert faixa.direction == st.Strategy.MAINTENANCE and faixa.status == dt.BALANCE_RANGE_OK


@pytest.mark.parametrize("args", [
    (META, GASTO, None, "cutting"), (None, GASTO, 250.0, "cutting"), (META, None, 250.0, "cutting"),
    (META, GASTO, -1.0, "cutting"), (META, GASTO, 250.0, None), (META, GASTO, 250.0, "cutting", "bogus"),
])
def test_sem_dado_nao_ha_faixa(args) -> None:
    assert dt.target_balance_range(*args) is None
    assert labels.target_balance_range_public(None) is None


@pytest.mark.parametrize("estrategia,meta,incerteza", [
    ("cutting", META, 100.0), ("cutting", META, 250.0), ("cutting", META, 400.0),
    ("bulking", 3200.0, 100.0), ("bulking", 3000.0, 100.0), ("bulking", 2850.0, 100.0),
    ("maintenance", GASTO, 100.0), ("maintenance", GASTO, 250.0),
])
def test_rotulos_prontos_com_numeros_da_faixa(estrategia, meta, incerteza) -> None:
    publico = labels.target_balance_range_public(dt.target_balance_range(meta, GASTO, incerteza, estrategia))
    assert set(publico) == {"low_kcal", "high_kcal", "status", "direction", "tolerance_kcal", "label", "detail"}
    assert f"±{incerteza:.0f} kcal" in publico["detail"]
    assert publico["label"] and publico["detail"].endswith(".")


def test_bloco_usa_a_linha_da_meta_e_o_plano_dela() -> None:
    planos = SimpleNamespace(settings={7: SimpleNamespace(strategy=st.Strategy.CUTTING)})
    meta = {"plan_id": 7, "kcal": META, "tdee_kcal": GASTO, "phase_kind": None,
            "energy": {"observed_uncertainty_kcal": INCERTEZA}}
    bloco = dash_mod.target_balance_range_block(meta, planos)
    assert bloco["status"] == "near_maintenance"
    assert (bloco["low_kcal"], bloco["high_kcal"]) == (50.0, 550.0)
    assert dash_mod.target_balance_range_block({**meta, "energy": None}, planos) is None  # plano não adaptativo
    assert dash_mod.target_balance_range_block(None, planos) is None


@pytest.mark.usefixtures("permissoes_por_papel")
def test_rotas_today_e_dashboard_expoem_o_bloco(db, monkeypatch) -> None:  # noqa: F811
    plano = _publicar(db, strategy="maintenance")
    db.add_body(ALUNO, HOJE - timedelta(days=3), weight=80)
    cliente = _client()
    # Plano não adaptativo: chave presente e nula nas duas rotas.
    r = cliente.get("/nutrition/today")
    assert r.status_code == 200, r.text
    assert r.json()["target_balance_range"] is None
    assert cliente.get("/nutrition/dashboard").json()["target_balance_range"] is None
    # Meta adaptativa (retrato `energy` gravado na linha): a faixa sai do dono, com o plano da linha.
    meta = {"local_date": HOJE.isoformat(), "plan_id": plano, "kcal": GASTO, "tdee_kcal": GASTO, "phase_kind": None,
            "protein_g": 150, "carbs_g": 300, "fat_g": 80, "fiber_g": 30, "limitations": [],
            "energy": {"observed_uncertainty_kcal": 250.0}}
    monkeypatch.setattr(dash_mod, "ensure_diary_targets", lambda conn, aluno, dias, today: DiaryTargets(
        rows={HOJE: meta}, actions={HOJE: TargetAction.MATERIALIZE}))
    corpo = cliente.get("/nutrition/today").json()["target_balance_range"]
    assert corpo["status"] == "ok" and corpo["direction"] == "maintenance"
    assert corpo["label"] and corpo["detail"]
    # O dashboard lê a meta gravada na janela (não `ensure_diary_targets`): mesma linha, via `read_window_rows`.
    monkeypatch.setattr(dash_mod, "read_window_rows", lambda cur, aluno, ini, fim, hoje: ([meta], []))
    painel = cliente.get("/nutrition/dashboard").json()["target_balance_range"]
    assert painel["status"] == "ok" and painel["direction"] == "maintenance"
    assert painel["label"] and painel["detail"]


@pytest.mark.usefixtures("permissoes_por_papel")
def test_rota_dia_expoe_o_bloco_ao_lado_da_meta(db, monkeypatch) -> None:  # noqa: F811
    plano = _publicar(db, strategy="maintenance")
    cliente = _client()
    url = f"/nutrition/days/{HOJE.isoformat()}"
    r = cliente.get(url)  # plano não adaptativo: chave presente e nula
    assert r.status_code == 200, r.text
    assert "target_balance_range" in r.json() and r.json()["target_balance_range"] is None
    meta = {"local_date": HOJE.isoformat(), "plan_id": plano, "kcal": GASTO, "tdee_kcal": GASTO, "phase_kind": None,
            "protein_g": 150, "carbs_g": 300, "fat_g": 80, "fiber_g": 30, "limitations": [],
            "energy": {"observed_uncertainty_kcal": 250.0}}
    monkeypatch.setattr(days_mod, "ensure_diary_targets", lambda conn, aluno, dias, today: DiaryTargets(
        rows={HOJE: meta}, actions={HOJE: TargetAction.MATERIALIZE}))
    r = cliente.get(url)
    assert r.status_code == 200, r.text
    corpo = r.json()["target_balance_range"]
    assert corpo["status"] == "ok" and corpo["direction"] == "maintenance" and corpo["label"] and corpo["detail"]
    # Fechamento do dia devolve o mesmo `build_day`: a chave vem junto, com o mesmo bloco.
    fechado = cliente.put(f"{url}/close")
    assert fechado.status_code == 200, fechado.text
    assert fechado.json()["target_balance_range"] == corpo
