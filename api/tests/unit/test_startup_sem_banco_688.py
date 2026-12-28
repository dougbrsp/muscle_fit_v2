"""#688: em producao, a partida da api-core ate o `/health` nao toca banco nem rede.

Com o Aurora em pausa, qualquer gancho de startup com transacao segura a partida ate o banco
acordar e estoura os 10 s de init da Lambda. `app.main` decide tudo no import (e o
`tests/conftest.py` forca `DB_BACKEND=pymysql`), entao cada backend roda num processo proprio.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

API_DIR = Path(__file__).resolve().parents[2]

# Os ganchos engolem excecoes: por isso o duble ANOTA o acesso, alem de levantar.
_PRODUCAO = """
import json, socket
import boto3

acessos = []

def proibido(nome):
    def _f(*args, **kwargs):
        acessos.append(nome)
        raise RuntimeError("proibido na partida: " + nome)
    return _f

# Antes de `app.db`/`app.main`, que copiam os nomes com `from ... import`.
import app.db_dataapi as dataapi
for nome in ("get_conn", "transaction", "fetch_rows"):
    setattr(dataapi, nome, proibido(nome))
for nome in ("client", "resource", "Session"):
    setattr(boto3, nome, proibido("boto3." + nome))

_connect = socket.socket.connect
def connect(self, address):
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
        acessos.append("rede")
        raise OSError("sem rede")
    return _connect(self, address)
socket.socket.connect = connect

from fastapi.testclient import TestClient
from app.main import app

def partida():
    with TestClient(app) as client:
        status = client.get("/health").status_code
    vistos = list(acessos)
    acessos.clear()
    return {"health": status, "acessos": vistos}

saida = {"partida": partida(), "rotas": list(app.openapi()["paths"])}

# Autoteste do detector: um gancho novo, que engole o erro como os reais.
from app.db import transaction

@app.on_event("startup")
def _gancho_novo():
    try:
        with transaction():
            pass
    except Exception:
        pass

saida["com_gancho_novo"] = partida()
print("RESULTADO " + json.dumps(saida))
"""

# Sem entrar no lifespan: os ganchos tentariam falar TCP com um MySQL.
_LOCAL = """
import json
from app.main import app
print("RESULTADO " + json.dumps([f.__name__ for f in app.router.on_startup]))
"""


def _rodar(script: str, backend: str):
    env = {k: v for k, v in os.environ.items() if not k.endswith("_SECRET_ARN")}
    env.pop("AWS_LAMBDA_FUNCTION_NAME", None)
    env.update(
        DB_BACKEND=backend,
        DB_CLUSTER_ARN="arn:falso:cluster",
        DB_SECRET_ARN="arn:falso:secret",
        DB_NAME="falso",
        AWS_REGION="sa-east-1",
        AWS_ACCESS_KEY_ID="falso",
        AWS_SECRET_ACCESS_KEY="falso",
        AWS_EC2_METADATA_DISABLED="true",
        API_TOKEN="token-de-teste-688",
        SECRET_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        PYTHONUTF8="1",
    )
    proc = subprocess.run(
        [sys.executable, "-c", script], cwd=API_DIR, env=env, capture_output=True, text=True,
        encoding="utf-8", timeout=180,
    )
    linhas = [l for l in proc.stdout.splitlines() if l.startswith("RESULTADO ")]
    assert proc.returncode == 0 and linhas, proc.stderr[-4000:]
    return json.loads(linhas[-1].removeprefix("RESULTADO "))


@pytest.fixture(scope="module")
def producao():
    return _rodar(_PRODUCAO, "data-api")


def test_partida_de_producao_nao_toca_banco_nem_rede(producao):
    # Os routers engolem erro de import: sem as rotas, "nenhum gancho" nao provaria nada.
    assert {"/auth/login", "/users/me"} <= set(producao["rotas"])
    assert producao["partida"] == {"health": 200, "acessos": []}


def test_gancho_novo_que_acessa_o_banco_e_detectado(producao):
    assert "transaction" in producao["com_gancho_novo"]["acessos"]


def test_ambiente_local_registra_os_ganchos_de_instalacao():
    assert {"_seed_admin_user", "_migrate_plaintext_intervals_keys"} <= set(_rodar(_LOCAL, "pymysql"))
