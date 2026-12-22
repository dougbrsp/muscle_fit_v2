"""Chave da ElevenLabs (#626): o bootstrap hidrata ELEVENLABS_API_KEY a partir do ARN."""

from __future__ import annotations

import os
import sys
import types

from app import secrets_bootstrap


def _sem_arns(monkeypatch):
    for _env, arn_env in secrets_bootstrap._SECRETS:
        monkeypatch.delenv(arn_env, raising=False)


def test_hidrata_a_chave(monkeypatch):
    assert dict(secrets_bootstrap._SECRETS)["ELEVENLABS_API_KEY"] == "ELEVENLABS_API_KEY_SECRET_ARN"

    class Cliente:
        def get_secret_value(self, SecretId):  # noqa: N803
            assert SecretId == "arn:elevenlabs"
            return {"SecretString": "chave-falsa-de-teste"}

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda *a, **k: Cliente()))
    _sem_arns(monkeypatch)
    monkeypatch.setenv("ELEVENLABS_API_KEY_SECRET_ARN", "arn:elevenlabs")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    secrets_bootstrap.load_secrets()
    assert os.environ["ELEVENLABS_API_KEY"] == "chave-falsa-de-teste"
    monkeypatch.delenv("ELEVENLABS_API_KEY")


def test_sem_arn_e_no_op(monkeypatch):
    _sem_arns(monkeypatch)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    secrets_bootstrap.load_secrets()
    assert "ELEVENLABS_API_KEY" not in os.environ
