"""Credenciais da FatSecret (#618): o bootstrap hidrata as duas variaveis a partir dos ARNs."""

from __future__ import annotations

import sys
import types


from app import secrets_bootstrap

VALORES = {"arn:id": "id-falso-de-teste", "arn:segredo": "segredo-falso-de-teste"}


def test_hidrata_id_e_segredo(monkeypatch):
    pares = dict(secrets_bootstrap._SECRETS)
    assert pares["FATSECRET_CLIENT_ID"] == "FATSECRET_CLIENT_ID_SECRET_ARN"
    assert pares["FATSECRET_CLIENT_SECRET"] == "FATSECRET_CLIENT_SECRET_SECRET_ARN"

    class Cliente:
        def get_secret_value(self, SecretId):  # noqa: N803
            return {"SecretString": VALORES[SecretId]}

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda *a, **k: Cliente()))
    for chave in ("OPENAI_API_KEY_SECRET_ARN", "ANTHROPIC_API_KEY_SECRET_ARN", "API_TOKEN_SECRET_ARN",
                  "SECRET_ENCRYPTION_KEY_SECRET_ARN", "TURNSTILE_SECRET_KEY_SECRET_ARN", "USDA_API_KEY_SECRET_ARN"):
        monkeypatch.delenv(chave, raising=False)
    monkeypatch.setenv("FATSECRET_CLIENT_ID_SECRET_ARN", "arn:id")
    monkeypatch.setenv("FATSECRET_CLIENT_SECRET_SECRET_ARN", "arn:segredo")
    monkeypatch.delenv("FATSECRET_CLIENT_ID", raising=False)
    monkeypatch.delenv("FATSECRET_CLIENT_SECRET", raising=False)
    secrets_bootstrap.load_secrets()
    import os

    assert os.environ["FATSECRET_CLIENT_ID"] == VALORES["arn:id"]
    assert os.environ["FATSECRET_CLIENT_SECRET"] == VALORES["arn:segredo"]
    monkeypatch.delenv("FATSECRET_CLIENT_ID")
    monkeypatch.delenv("FATSECRET_CLIENT_SECRET")


def test_sem_arn_e_no_op(monkeypatch):
    for chave in ("FATSECRET_CLIENT_ID_SECRET_ARN", "FATSECRET_CLIENT_SECRET_SECRET_ARN"):
        monkeypatch.delenv(chave, raising=False)
    monkeypatch.setenv("FATSECRET_CLIENT_ID", "x")
    secrets_bootstrap.load_secrets()
