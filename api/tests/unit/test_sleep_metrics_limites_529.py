"""Faixas do sono no POST e no PUT (issue 529): a rota e a unica guarda; o MCP so repassa."""
import pytest
from pydantic import ValidationError

from app.request_models import SleepMetricsIn, SleepMetricsUpdateIn

INVALIDOS = [
    ("duration_hours", -5), ("duration_hours", 24.1), ("duration_hours", float("nan")), ("duration_hours", float("inf")),
    ("deep_sleep_hours", -0.1), ("rem_sleep_hours", 25), ("awake_hours", float("-inf")),
    ("regularity_percent", 900), ("regularity_percent", -1), ("regularity_percent", float("nan")),
    ("awake_count", -1),
]
BORDAS = {"duration_hours": 24, "deep_sleep_hours": 0, "rem_sleep_hours": 24, "awake_hours": 0.5,
          "regularity_percent": 100, "awake_count": 0}


@pytest.mark.parametrize("campo, valor", INVALIDOS)
def test_modelos_rejeitam_fora_da_faixa(campo, valor):
    with pytest.raises(ValidationError):
        SleepMetricsIn(local_date="2026-12-01", **{campo: valor})
    with pytest.raises(ValidationError):
        SleepMetricsUpdateIn(**{campo: valor})


def test_bordas_aceitas_e_data_obrigatoria_no_post():
    assert SleepMetricsIn(local_date="2026-12-01", **BORDAS).model_dump(exclude_unset=True)["duration_hours"] == 24
    assert SleepMetricsUpdateIn(**{**BORDAS, "regularity_percent": 0}).regularity_percent == 0
    with pytest.raises(ValidationError):
        SleepMetricsIn(duration_hours=7)
    with pytest.raises(ValidationError):
        SleepMetricsIn(local_date="")


@pytest.mark.parametrize("metodo, url", [("post", "/sleep-metrics"), ("put", "/sleep-metrics/3")])
@pytest.mark.parametrize("campo, valor", [("duration_hours", -5), ("regularity_percent", 900), ("awake_count", -2)])
def test_rotas_devolvem_422_sem_tocar_no_banco(metodo, url, campo, valor, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import sleep_metrics
    from app.security import Identity

    monkeypatch.setattr(sleep_metrics, "_connect", lambda: pytest.fail("nao deveria conectar"))
    app = FastAPI()
    app.include_router(sleep_metrics.router)
    for route in sleep_metrics.router.routes:  # troca a dependencia de RBAC da rota por uma identidade fixa
        for dep in route.dependant.dependencies:
            if dep.call.__name__.startswith("require_permission"):
                app.dependency_overrides[dep.call] = lambda: Identity(user_id=1, role="regular", source="session")
    r = TestClient(app).request(metodo, url, json={"local_date": "2026-12-01", campo: valor})
    assert r.status_code == 422
