"""Transporte da API HTTP de text-to-speech da ElevenLabs (#626, ADR 0086).

So transporte: `urllib` puro (como `external_food_sources.py`), timeout curto, sem redirect,
erro classificado e bloqueio temporario quando o credito acaba. Nunca registra a chave nem o texto.
O prazo total vem de quem chama (`deadline`, relogio monotonico; dono do orcamento em `workout_speech_core`).
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from .observability import log_event

API_KEY_ENV = "ELEVENLABS_API_KEY"
BASE_URL = "https://api.elevenlabs.io/v1/text-to-speech"
HTTP_TIMEOUT_SECONDS = 8.0
READ_CHUNK_BYTES = 64 * 1024
MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_ERROR_BODY_BYTES = 4096
CREDIT_EXHAUSTED_BLOCK_SECONDS = 60 * 60
USER_AGENT = "musclefit-api/1.0"

KIND_NOT_CONFIGURED = "not_configured"
KIND_INVALID_KEY = "invalid_key"
KIND_QUOTA = "quota_exceeded"
KIND_RATE_LIMIT = "rate_limited"
KIND_TIMEOUT = "timeout"  # antes da resposta (conexao ou cabecalho)
KIND_TIMEOUT_BODY = "timeout_body"  # durante a leitura do corpo: a sintese ja pode ter sido cobrada
KIND_CONNECTION = "connection_failed"  # DNS/conexao recusada, antes de enviar o request
KIND_FAILURE = "failure"  # 5xx, corpo truncado ou erro de protocolo
KIND_BAD_RESPONSE = "bad_response"

# Erros em que a ElevenLabs certamente nao cobrou: so estes devolvem a reserva de caracteres.
UNCHARGED_KINDS = frozenset({KIND_NOT_CONFIGURED, KIND_INVALID_KEY, KIND_QUOTA, KIND_RATE_LIMIT, KIND_TIMEOUT, KIND_CONNECTION})

# `detail.status` do corpo de erro que significa credito/quota esgotado (pode vir em 401 ou 402).
_QUOTA_STATUSES = {"quota_exceeded", "insufficient_credits", "payment_required"}

_lock = threading.Lock()
_blocked_until = 0.0
_clock = time.time
_now = time.monotonic


class ElevenLabsError(Exception):
    def __init__(self, kind: str, upstream_status: Optional[int] = None):
        super().__init__(kind)
        self.kind = kind
        self.upstream_status = upstream_status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001 - assinatura do urllib
        return None


_OPENER = urllib.request.build_opener(_NoRedirect())


def _open(request: urllib.request.Request, timeout: float) -> Any:
    return _OPENER.open(request, timeout=timeout)


def _set_read_timeout(response: Any, seconds: float) -> None:
    """Limita a proxima leitura do socket ao prazo restante (HTTPResponse do urllib: fp.raw._sock)."""
    sock = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
    if sock is not None:
        sock.settimeout(seconds)


def _remaining(deadline: float) -> float:
    return min(HTTP_TIMEOUT_SECONDS, deadline - _now())


def api_key() -> Optional[str]:
    return (os.environ.get(API_KEY_ENV) or "").strip() or None


def _error_status(body: bytes) -> str:
    try:
        detail = json.loads(body.decode("utf-8", "replace")).get("detail")
    except (ValueError, AttributeError):
        return ""
    return str(detail.get("status") or "").lower() if isinstance(detail, dict) else ""


def classify_http_error(status: int, body: bytes) -> str:
    detail = _error_status(body)
    if status == 402 or detail in _QUOTA_STATUSES:
        return KIND_QUOTA
    if status == 401:
        return KIND_INVALID_KEY
    if status == 429:
        return KIND_RATE_LIMIT
    return KIND_FAILURE


def _fail(kind: str, upstream_status: Optional[int] = None) -> ElevenLabsError:
    global _blocked_until
    if kind == KIND_QUOTA:
        with _lock:
            _blocked_until = _clock() + CREDIT_EXHAUSTED_BLOCK_SECONDS
    log_event("elevenlabs.tts_failed", kind=kind, upstream_status=upstream_status)
    return ElevenLabsError(kind, upstream_status)


def synthesize(text: str, *, voice_id: str, model_id: str, output_format: str, deadline: float) -> bytes:
    """mp3 do texto ate `deadline` (`time.monotonic`). Levanta `ElevenLabsError` classificado;
    nunca devolve corpo vazio ou nao-audio."""
    key = api_key()
    if key is None:
        raise ElevenLabsError(KIND_NOT_CONFIGURED)
    with _lock:
        blocked = _clock() < _blocked_until
    if blocked:
        raise ElevenLabsError(KIND_QUOTA)
    url = f"{BASE_URL}/{urllib.parse.quote(voice_id, safe='')}?{urllib.parse.urlencode({'output_format': output_format})}"
    request = urllib.request.Request(
        url,
        data=json.dumps({"text": text, "model_id": model_id}).encode("utf-8"),
        method="POST",
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg", "User-Agent": USER_AGENT},
    )
    timeout = _remaining(deadline)
    if timeout <= 0:
        raise _fail(KIND_TIMEOUT)
    try:  # fase 1: o timeout vale por operacao (conexao e cabecalho): metade do restante para cada
        response = _open(request, timeout / 2)
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        try:
            error_body = exc.read(MAX_ERROR_BODY_BYTES) or b""
        except Exception:  # noqa: BLE001 - corpo de erro ilegivel = sem detalhe
            error_body = b""
        raise _fail(classify_http_error(status, error_body), status) from None
    except (socket.timeout, TimeoutError):
        raise _fail(KIND_TIMEOUT) from None
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise _fail(KIND_TIMEOUT) from None
        # So DNS e conexao recusada sao seguramente anteriores ao envio; o resto pode ja ter sido cobrado.
        raise _fail(KIND_CONNECTION if isinstance(reason, (socket.gaierror, ConnectionRefusedError)) else KIND_FAILURE) from None
    except (OSError, http.client.HTTPException):  # caiu depois do envio, antes do cabecalho: pode ter cobrado
        raise _fail(KIND_FAILURE) from None
    with response:  # fase 2: corpo (a sintese ja pode ter sido cobrada)
        try:
            content_type = str(response.headers.get("Content-Type") or "").lower()
            chunks: list[bytes] = []
            size = 0
            while size <= MAX_AUDIO_BYTES:  # le em blocos, cada leitura limitada ao prazo restante
                timeout = _remaining(deadline)
                if timeout <= 0:
                    raise _fail(KIND_TIMEOUT_BODY)
                _set_read_timeout(response, timeout)
                chunk = response.read(min(READ_CHUNK_BYTES, MAX_AUDIO_BYTES + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            body = b"".join(chunks)
        except (socket.timeout, TimeoutError):
            raise _fail(KIND_TIMEOUT_BODY) from None
        except (OSError, http.client.HTTPException):  # IncompleteRead e afins: corpo truncado
            raise _fail(KIND_FAILURE) from None
    if not body or len(body) > MAX_AUDIO_BYTES or not content_type.startswith("audio/"):
        raise _fail(KIND_BAD_RESPONSE)
    return body
