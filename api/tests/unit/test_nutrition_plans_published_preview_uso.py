"""`published_preview` (retrato gravado na publicação) registra o uso do plano PUBLICADO, não o do rascunho."""
from __future__ import annotations

from app.domain.nutrition import labels
from app import nutrition_plans as plans_mod


def _previa(monkeypatch, usage):
    corpo = {"plan": {}, "user": {}, "adjustment_usage": usage, "adjustment_usage_label": None if usage is None else "x"}
    monkeypatch.setattr(plans_mod, "_week_past_and_checks", lambda *a, **k: ([], [], None))
    monkeypatch.setattr(plans_mod, "_preview_with_checks", lambda *a, **k: corpo)
    return plans_mod.published_preview(None, 1, {"id": 1}, None, None)


def test_plano_adaptativo_grava_em_uso(monkeypatch):
    previa = _previa(monkeypatch, labels.ADJUSTMENT_USAGE_PREVIEW)
    assert previa["adjustment_usage"] == labels.ADJUSTMENT_USAGE_LIVE
    assert previa["adjustment_usage_label"] == labels.ADJUSTMENT_USAGE_LABELS[labels.ADJUSTMENT_USAGE_LIVE]


def test_plano_legado_continua_sem_uso(monkeypatch):
    previa = _previa(monkeypatch, None)
    assert previa["adjustment_usage"] is None and previa["adjustment_usage_label"] is None
