"""Transporte da ElevenLabs (#626): requisicao, classificacao de erro e bloqueio por credito, sem rede."""

from __future__ import annotations

import http.client
import io
import json
import socket
import threading
import time
import urllib.error

import pytest

from app import elevenlabs_client as el
from tests.support.workout_speech_fake import FakeAudioResponse

KW = {"voice_id": "voz-teste", "model_id": "modelo-teste", "output_format": "mp3_44100_64", "deadline": 1e12}


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    monkeypatch.setenv(el.API_KEY_ENV, "chave-falsa")
    monkeypatch.setattr(el, "_blocked_until", 0.0)
    eventos = []
    monkeypatch.setattr(el, "log_event", lambda evento, **campos: eventos.append((evento, campos)))
    return eventos


def _http_error(status, body=b""):
    return urllib.error.HTTPError("https://x", status, "erro", {}, io.BytesIO(body))


def test_requisicao_e_audio(monkeypatch):
    pedidos = []
    monkeypatch.setattr(el, "_open", lambda req, timeout: pedidos.append((req, timeout)) or FakeAudioResponse())
    assert el.synthesize("Olá", **KW) == b"ID3-fake-mp3"
    req, timeout = pedidos[0]
    assert req.full_url == "https://api.elevenlabs.io/v1/text-to-speech/voz-teste?output_format=mp3_44100_64"
    assert req.get_header("Xi-api-key") == "chave-falsa" and req.get_method() == "POST"
    assert json.loads(req.data) == {"text": "Olá", "model_id": "modelo-teste"}
    assert timeout == el.HTTP_TIMEOUT_SECONDS / 2


def test_sem_chave_nao_chama(monkeypatch):
    monkeypatch.delenv(el.API_KEY_ENV)
    monkeypatch.setattr(el, "_open", lambda *a: pytest.fail("chamou a rede"))
    with pytest.raises(el.ElevenLabsError) as exc:
        el.synthesize("x", **KW)
    assert exc.value.kind == el.KIND_NOT_CONFIGURED


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (401, b'{"detail": {"status": "invalid_api_key"}}', el.KIND_INVALID_KEY),
        (401, b'{"detail": {"status": "quota_exceeded", "message": "x"}}', el.KIND_QUOTA),
        (402, b"", el.KIND_QUOTA),
        (429, b"", el.KIND_RATE_LIMIT),
        (500, b"nao-json", el.KIND_FAILURE),
        (503, b"", el.KIND_FAILURE),
    ],
)
def test_erros_classificados(monkeypatch, status, body, kind):
    def abre(req, timeout):
        raise _http_error(status, body)

    monkeypatch.setattr(el, "_open", abre)
    with pytest.raises(el.ElevenLabsError) as exc:
        el.synthesize("x", **KW)
    assert exc.value.kind == kind and exc.value.upstream_status == status


def test_timeout_e_falha_de_rede(monkeypatch):
    for erro, kind in ((socket.timeout(), el.KIND_TIMEOUT), (urllib.error.URLError(socket.timeout()), el.KIND_TIMEOUT),
                       (urllib.error.URLError(socket.gaierror("dns")), el.KIND_CONNECTION),
                       (urllib.error.URLError(ConnectionRefusedError()), el.KIND_CONNECTION),
                       (urllib.error.URLError(ConnectionResetError()), el.KIND_FAILURE),
                       (ConnectionResetError(), el.KIND_FAILURE),
                       (http.client.RemoteDisconnected("fechou"), el.KIND_FAILURE)):
        monkeypatch.setattr(el, "_open", lambda req, timeout, e=erro: (_ for _ in ()).throw(e))
        with pytest.raises(el.ElevenLabsError) as exc:
            el.synthesize("x", **KW)
        assert exc.value.kind == kind


def test_resposta_nao_audio_ou_vazia_nao_vira_cache(monkeypatch):
    for resposta in (FakeAudioResponse(b"", "audio/mpeg"), FakeAudioResponse(b"<html>", "text/html")):
        monkeypatch.setattr(el, "_open", lambda req, timeout, r=resposta: r)
        with pytest.raises(el.ElevenLabsError) as exc:
            el.synthesize("x", **KW)
        assert exc.value.kind == el.KIND_BAD_RESPONSE


def test_credito_esgotado_bloqueia_sem_nova_chamada(monkeypatch):
    chamadas = []

    def abre(req, timeout):
        chamadas.append(1)
        raise _http_error(402)

    monkeypatch.setattr(el, "_open", abre)
    for _ in range(2):
        with pytest.raises(el.ElevenLabsError) as exc:
            el.synthesize("x", **KW)
        assert exc.value.kind == el.KIND_QUOTA
    assert len(chamadas) == 1
    monkeypatch.setattr(el, "_clock", lambda: el._blocked_until + 1)
    monkeypatch.setattr(el, "_open", lambda req, timeout: FakeAudioResponse())
    assert el.synthesize("x", **KW)


def test_log_nunca_tem_chave_nem_texto(monkeypatch, _limpo):
    monkeypatch.setattr(el, "_open", lambda req, timeout: (_ for _ in ()).throw(_http_error(500)))
    with pytest.raises(el.ElevenLabsError):
        el.synthesize("texto secreto do aluno", **KW)
    dump = json.dumps(_limpo)
    assert "chave-falsa" not in dump and "texto secreto" not in dump


def test_corpo_gotejando_estoura_prazo_total(monkeypatch):
    agora = iter([0.0, 1.0, 11.0])
    monkeypatch.setattr(el, "_now", lambda: next(agora))
    lento = FakeAudioResponse(body=b"x" * 10)
    monkeypatch.setattr(el, "_open", lambda req, timeout: lento)
    with pytest.raises(el.ElevenLabsError) as e:
        el.synthesize("Olá", **{**KW, "deadline": 10.0})
    assert e.value.kind == el.KIND_TIMEOUT_BODY and e.value.kind not in el.UNCHARGED_KINDS


def test_cada_leitura_limitada_ao_prazo_restante(monkeypatch):
    agora = iter([0.0, 7.0, 9.5, 9.5])  # abertura, 1a leitura, 2a leitura (fim do corpo)
    monkeypatch.setattr(el, "_now", lambda: next(agora))
    resposta = FakeAudioResponse()
    pedidos = []
    monkeypatch.setattr(el, "_open", lambda req, timeout: pedidos.append(timeout) or resposta)
    assert el.synthesize("Olá", **{**KW, "deadline": 10.0}) == b"ID3-fake-mp3"
    assert pedidos == [el.HTTP_TIMEOUT_SECONDS / 2]  # conexao + cabecalho cabem no restante
    assert resposta.sock.timeouts == [3.0, 0.5]


def test_prazo_esgotado_antes_de_abrir_nao_chama(monkeypatch):
    monkeypatch.setattr(el, "_now", lambda: 30.0)
    monkeypatch.setattr(el, "_open", lambda *a: pytest.fail("chamou a rede"))
    with pytest.raises(el.ElevenLabsError) as e:
        el.synthesize("x", **{**KW, "deadline": 24.0})
    assert e.value.kind == el.KIND_TIMEOUT and e.value.kind in el.UNCHARGED_KINDS


@pytest.mark.parametrize(
    ("erro", "kind"),
    [
        (socket.timeout(), el.KIND_TIMEOUT_BODY),
        (http.client.IncompleteRead(b"ID3", 100), el.KIND_FAILURE),
        (http.client.HTTPException("protocolo"), el.KIND_FAILURE),
        (ConnectionResetError(), el.KIND_FAILURE),
    ],
)
def test_erro_na_leitura_do_corpo_e_cobravel(monkeypatch, erro, kind):
    monkeypatch.setattr(el, "_open", lambda req, timeout: FakeAudioResponse(read_error=erro))
    with pytest.raises(el.ElevenLabsError) as e:
        el.synthesize("x", **KW)
    assert e.value.kind == kind and kind not in el.UNCHARGED_KINDS


def test_so_erros_sem_cobranca_devolvem_reserva():
    assert el.UNCHARGED_KINDS == {el.KIND_NOT_CONFIGURED, el.KIND_INVALID_KEY, el.KIND_QUOTA, el.KIND_RATE_LIMIT,
                                  el.KIND_TIMEOUT, el.KIND_CONNECTION}


def test_socket_real_corpo_parado_respeita_prazo(monkeypatch):
    """Loopback HTTP: confirma que `fp.raw._sock` existe na resposta real do urllib e que o prazo corta a leitura."""
    servidor = socket.socket()
    servidor.bind(("127.0.0.1", 0))
    servidor.listen(1)
    solto = threading.Event()

    def atende():
        conn, _ = servidor.accept()
        conn.recv(65536)
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: audio/mpeg\r\nContent-Length: 1000\r\n\r\nID3")
        solto.wait(5)
        conn.close()

    threading.Thread(target=atende, daemon=True).start()
    monkeypatch.setattr(el, "BASE_URL", f"http://127.0.0.1:{servidor.getsockname()[1]}")
    inicio = time.monotonic()
    try:
        with pytest.raises(el.ElevenLabsError) as e:
            el.synthesize("x", **{**KW, "deadline": inicio + 0.5})
    finally:
        solto.set()
        servidor.close()
    assert e.value.kind == el.KIND_TIMEOUT_BODY and time.monotonic() - inicio < 2.0
