"""Unit (sem MySQL, sem AWS) do retry de `DatabaseResumingException` no shim
`app/db_dataapi.py`.

Contexto: com o auto-pause do Aurora Serverless v2 (`MinCapacity = 0`), a
PRIMEIRA chamada da Data API depois de uma pausa falha com
`DatabaseResumingException` (HTTP 400, `senderFault: true`) - que o boto3 NAO
retenta. Estes testes fixam o contrato do retry: so essa excecao, so nas
operacoes que a declaram, com teto por tempo decorrido.

`_sleep` e `_monotonic` sao um relogio falso, entao a suite e instantanea.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from app import db_dataapi

RESUMING_MESSAGE = (
    "A request was cancelled because the Aurora Serverless v2 DB instance was paused."
)


def _client_error(code: str, operation: str, message: str = "msg") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": message}}, operation)


def _resuming(operation: str) -> ClientError:
    return _client_error("DatabaseResumingException", operation, RESUMING_MESSAGE)


class _StubClient:
    """Dublê do client boto3 `rds-data`.

    `begin_errors`/`execute_errors` sao filas de excecoes: cada chamada consome
    a proxima; quando a fila acaba (ou a entrada e `None`), a chamada tem
    sucesso. Assim da para montar "falha N vezes e depois funciona".
    """

    def __init__(
        self,
        begin_errors: list[Exception] | None = None,
        execute_errors: list[Exception] | None = None,
        commit_errors: list[Exception] | None = None,
        on_call=lambda: None,
    ):
        self._on_call = on_call  # simula a duracao de cada chamada
        self._begin_errors = list(begin_errors or [])
        self._execute_errors = list(execute_errors or [])
        self._commit_errors = list(commit_errors or [])
        self.begin_calls = 0
        self.execute_calls = 0
        self.commit_calls = 0
        self.rollback_calls = 0

    @staticmethod
    def _next(queue: list[Exception]) -> None:
        if queue:
            error = queue.pop(0)
            if error is not None:
                raise error

    def begin_transaction(self, **_kw):
        self.begin_calls += 1
        self._on_call()
        self._next(self._begin_errors)
        return {"transactionId": f"tx-{self.begin_calls}"}

    def execute_statement(self, **_kw):
        self.execute_calls += 1
        self._on_call()
        self._next(self._execute_errors)
        return {
            "columnMetadata": [{"label": "n", "typeName": "INT"}],
            "records": [[{"longValue": 7}]],
        }

    def commit_transaction(self, **_kw):
        self.commit_calls += 1
        self._next(self._commit_errors)
        return {"transactionStatus": "Transaction Committed"}

    def rollback_transaction(self, **_kw):
        self.rollback_calls += 1
        return {"transactionStatus": "Rollback Complete"}


@pytest.fixture
def env(monkeypatch):
    """Ambiente do shim + relogio falso: `_sleep` registra a espera e o avanca."""
    holder = SimpleNamespace(client=_StubClient(), sleeps=[], now=100.0, starts=[])

    def sleep(seconds):
        holder.sleeps.append(seconds)
        holder.now += seconds

    def attempt(seconds):
        def run():
            holder.starts.append(holder.now - 100.0)
            holder.now += seconds

        return run

    holder.attempt = attempt

    monkeypatch.setattr(
        db_dataapi, "boto3", SimpleNamespace(client=lambda *_a, **_kw: holder.client)
    )
    monkeypatch.setattr(db_dataapi, "_sleep", sleep)
    monkeypatch.setattr(db_dataapi, "_monotonic", lambda: holder.now)
    monkeypatch.setenv("AURORA_CLUSTER_ARN", "arn:aws:rds:sa-east-1:000000000000:cluster:unit")
    monkeypatch.setenv("AURORA_SECRET_ARN", "arn:aws:secretsmanager:sa-east-1:000000000000:secret:unit")
    monkeypatch.setenv("AURORA_DATABASE", "unit")
    return holder


WAIT = db_dataapi._RESUME_RETRY_WAIT_SECONDS
MAX_ELAPSED = db_dataapi._RESUME_RETRY_MAX_ELAPSED_SECONDS
#: Tentativas quando a chamada falha na hora (o maximo possivel).
MAX_ATTEMPTS = int(MAX_ELAPSED // WAIT) + 1


# ---------------------------------------------------------------------------
# Parametros: o pior caso precisa caber no `timeout` das Lambdas atras do
# API Gateway.
# ---------------------------------------------------------------------------

_INFRA = Path(__file__).resolve().parents[3] / "infra"


@pytest.mark.parametrize(
    "arquivo,recurso",
    [("lambda_api_core.tf", "musclefit_api_core"), ("lambda_engines.tf", "musclefit_engines")],
)
def test_pior_caso_cabe_no_timeout_da_lambda(arquivo, recurso):
    bloco = (_INFRA / arquivo).read_text(encoding="utf-8").split(f'resource "aws_lambda_function" "{recurso}"', 1)[1]
    timeout = int(re.search(r"^\s*timeout\s*=\s*(\d+)", bloco, re.MULTILINE).group(1))

    ligar_api, tentativa_em_curso, consulta = 3.4, 3.0, 4.0
    assert WAIT == 1.0
    assert ligar_api + MAX_ELAPSED + tentativa_em_curso + consulta <= timeout


# ---------------------------------------------------------------------------
# Falha N vezes e depois sucesso
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("falhas", [1, 4, MAX_ATTEMPTS - 1])
def test_begin_transaction_retenta_e_conclui(env, falhas):
    env.client = _StubClient(begin_errors=[_resuming("BeginTransaction")] * falhas)

    conn = db_dataapi.get_conn()

    assert conn.transaction_id == f"tx-{falhas + 1}"
    assert env.client.begin_calls == falhas + 1
    assert env.sleeps == [WAIT] * falhas


@pytest.mark.parametrize("falhas", [1, 4, MAX_ATTEMPTS - 1])
def test_execute_statement_retenta_e_devolve_resultado(env, falhas):
    env.client = _StubClient(execute_errors=[_resuming("ExecuteStatement")] * falhas)

    conn = db_dataapi.get_conn()
    cur = conn.cursor().execute("SELECT 1 AS n")

    assert cur.fetchone() == {"n": 7}
    assert env.client.execute_calls == falhas + 1
    assert env.sleeps == [WAIT] * falhas


# ---------------------------------------------------------------------------
# Esgotado o tempo: propaga a excecao original
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("duracao", [0.0, 2.0, 3.0, 7.0, 30.0])
def test_begin_transaction_esgota_pelo_tempo_e_propaga_original(env, duracao):
    erros = [_resuming("BeginTransaction") for _ in range(100)]
    env.client = _StubClient(begin_errors=list(erros), on_call=env.attempt(duracao))

    with pytest.raises(ClientError) as exc_info:
        db_dataapi.get_conn()

    assert exc_info.value is erros[env.client.begin_calls - 1]
    # Nenhuma tentativa comeca depois do teto, por lenta que seja...
    assert env.starts[-1] <= MAX_ELAPSED + 1e-9
    # ... e nao desiste antes de o teto passar.
    assert env.starts[-1] + duracao >= MAX_ELAPSED
    assert len(env.sleeps) == env.client.begin_calls - 1


def test_ultima_tentativa_comeca_no_teto_e_soma_as_esperas_reais(env, caplog):
    env.client = _StubClient(
        begin_errors=[_resuming("BeginTransaction") for _ in range(100)], on_call=env.attempt(2.1)
    )

    with caplog.at_level(logging.DEBUG, logger="musclefit.db_dataapi"), pytest.raises(ClientError):
        db_dataapi.get_conn()

    assert env.starts == pytest.approx([0.0, 3.1, 6.2, 9.3, 12.4, 15.5, MAX_ELAPSED])
    assert env.sleeps == pytest.approx([WAIT] * 5 + [0.4])
    assert caplog.records[-1].total_wait_seconds == pytest.approx(5.4)


def test_log_de_sucesso_so_depois_de_falha(env, caplog):
    with caplog.at_level(logging.INFO, logger="musclefit.db_dataapi"):
        db_dataapi.get_conn()
    assert caplog.records == []

    # O shim guarda o client em cache: muda o mesmo duble.
    env.client._begin_errors = [_resuming("BeginTransaction")] * 2
    env.client._on_call = env.attempt(2.0)
    with caplog.at_level(logging.INFO, logger="musclefit.db_dataapi"):
        db_dataapi.get_conn()

    ok = caplog.records[-1]
    assert (ok.event, ok.levelno, ok.operation, ok.attempts, ok.elapsed_seconds) == (
        "dataapi_database_resumed", logging.INFO, "begin_transaction", 3, 8.0
    )
    assert ok.getMessage() == "dataapi begin_transaction: banco despertou; sucesso na tentativa 3 apos 8.0s"


def test_execute_statement_esgota_e_preserva_causa(env):
    erros = [_resuming("ExecuteStatement") for _ in range(100)]
    env.client = _StubClient(execute_errors=list(erros))

    conn = db_dataapi.get_conn()
    with pytest.raises(db_dataapi.DataApiError) as exc_info:
        conn.cursor().execute("SELECT 1 AS n")

    # `Cursor.execute` embrulha em DataApiError (comportamento existente); a
    # excecao original continua acessivel como causa, nao e engolida.
    assert env.client.execute_calls == MAX_ATTEMPTS
    assert exc_info.value.__cause__ is erros[MAX_ATTEMPTS - 1]


def test_teto_zero_desliga_o_retry(env, monkeypatch):
    monkeypatch.setattr(db_dataapi, "_RESUME_RETRY_MAX_ELAPSED_SECONDS", 0.0)
    env.client = _StubClient(begin_errors=[_resuming("BeginTransaction")])

    with pytest.raises(ClientError):
        db_dataapi.get_conn()

    assert env.client.begin_calls == 1
    assert env.sleeps == []


def test_log_warning_so_na_primeira_e_no_esgotamento(env, caplog):
    env.client = _StubClient(
        begin_errors=[_resuming("BeginTransaction") for _ in range(100)], on_call=env.attempt(2.0)
    )

    with caplog.at_level(logging.DEBUG, logger="musclefit.db_dataapi"), pytest.raises(ClientError):
        db_dataapi.get_conn()

    logs = [r for r in caplog.records if r.name == "musclefit.db_dataapi"]
    retry, fim = "dataapi_database_resuming_retry", "dataapi_database_resuming_exhausted"
    n = env.client.begin_calls
    assert [(r.event, r.levelno) for r in logs] == (
        [(retry, logging.WARNING)] + [(retry, logging.DEBUG)] * (n - 2) + [(fim, logging.WARNING)]
    )
    assert (logs[0].attempt, logs[0].max_attempts, logs[0].wait_seconds, logs[0].elapsed_seconds) == (
        1, MAX_ATTEMPTS, WAIT, 2.0
    )
    assert (logs[-1].attempts, logs[-1].total_wait_seconds, logs[-1].elapsed_seconds) == (
        n, (n - 1) * WAIT, env.starts[-1] + 2.0
    )


# ---------------------------------------------------------------------------
# Qualquer outra excecao: NAO e retentada
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "erro",
    [
        _client_error("BadRequestException", "ExecuteStatement", "Invalid parameter"),
        _client_error("StatementTimeoutException", "ExecuteStatement"),
        _client_error("ThrottlingException", "ExecuteStatement"),
        RuntimeError("erro qualquer"),
    ],
    ids=["bad-request", "statement-timeout", "throttling", "nao-aws"],
)
def test_outra_excecao_nao_e_retentada_no_execute(env, erro):
    env.client = _StubClient(execute_errors=[erro, erro, erro])

    conn = db_dataapi.get_conn()
    with pytest.raises(db_dataapi.DataApiError) as exc_info:
        conn.cursor().execute("SELECT 1 AS n")

    assert exc_info.value.__cause__ is erro
    assert env.client.execute_calls == 1
    assert env.sleeps == []


def test_outra_excecao_nao_e_retentada_no_begin(env):
    erro = _client_error("DatabaseNotFoundException", "BeginTransaction")
    env.client = _StubClient(begin_errors=[erro, erro, erro])

    with pytest.raises(ClientError) as exc_info:
        db_dataapi.get_conn()

    assert exc_info.value is erro
    assert env.client.begin_calls == 1
    assert env.sleeps == []


def test_is_database_resuming_error_so_casa_o_codigo_exato():
    assert db_dataapi._is_database_resuming_error(_resuming("ExecuteStatement")) is True
    # Mensagem parecida, codigo diferente: nao conta.
    assert (
        db_dataapi._is_database_resuming_error(
            _client_error("BadRequestException", "ExecuteStatement", RESUMING_MESSAGE)
        )
        is False
    )
    assert db_dataapi._is_database_resuming_error(RuntimeError(RESUMING_MESSAGE)) is False


# ---------------------------------------------------------------------------
# Caminho deixado DE FORA de proposito: commit/rollback nao declaram
# `DatabaseResumingException` no modelo do servico, entao nao sao retentados.
# ---------------------------------------------------------------------------


def test_commit_transaction_nao_e_retentado(env):
    erro = _resuming("CommitTransaction")
    env.client = _StubClient(commit_errors=[erro, erro, erro])

    conn = db_dataapi.get_conn()
    with pytest.raises(ClientError) as exc_info:
        conn.commit()

    assert exc_info.value is erro
    assert env.client.commit_calls == 1
    assert env.sleeps == []
