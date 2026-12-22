"""Dono das regras da fala do Modo Treino (#626, ADR 0086): voz, modelo, formato,
tetos de caracteres, normalizacao do texto, chave do cache e extracao do texto do job.

Python puro, sem I/O. Rotas (`workout_speech.py`) e transporte (`elevenlabs_client.py`)
so consomem estas constantes e funcoes.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from .workout_ai_generation_core import JOB_TYPE_EVALUATE_SET, JOB_TYPE_EXERCISE_SUMMARY

# Decisao do mantenedor (21/12): voz e modelo da conta do sistema (configuracao publica, nao segredo).
VOICE_ID = "RGymW84CSmfVugnA5tvA"
MODEL_ID = "eleven_flash_v2_5"
OUTPUT_FORMAT = "mp3_44100_64"
AUDIO_CONTENT_TYPE = "audio/mpeg"

# Tetos de custo (caracteres = credito da ElevenLabs). Cache hit nao conta.
MAX_CHARS_PER_CALL = 1500
USER_DAILY_CHARS = 15_000
GLOBAL_DAILY_CHARS = 150_000

# URL pre-assinada curta: o front toca logo; "Ouvir de novo" depois disso pede de novo (cache hit, sem credito).
SPEECH_URL_EXPIRES_SECONDS = 10 * 60
DEFAULT_CACHE_PREFIX = "workout-speech/"

# Orcamento de tempo da rota de fala, medido do inicio do handler. Lambda e API Gateway cortam em 29 s;
# a sobra (29 - 22 = 7 s) cobre a ultima chamada S3 (2 + 4 = 6 s) e o presign. Estourou: `unavailable/timeout`, nunca 504.
REQUEST_BUDGET_SECONDS = 22.0

# Timeouts do cliente S3 da fala (head/put): o padrao do boto3 (60 s + retries) estouraria os 29 s do gateway.
S3_CONNECT_TIMEOUT_SECONDS = 2
S3_READ_TIMEOUT_SECONDS = 4
S3_MAX_ATTEMPTS = 1

STATUS_READY = "ready"
STATUS_DISABLED = "disabled"
STATUS_UNAVAILABLE = "unavailable"

REASON_EMPTY_TEXT = "empty_text"
REASON_TEXT_TOO_LONG = "text_too_long"
REASON_USER_DAILY_LIMIT = "user_daily_limit"
REASON_GLOBAL_DAILY_LIMIT = "global_daily_limit"
REASON_NOT_CONFIGURED = "not_configured"
REASON_PROVIDER_ERROR = "provider_error"
REASON_STORAGE_ERROR = "storage_error"
REASON_TIMEOUT = "timeout"

# Tipo do job -> campo do resultado que vira fala.
SPEAKABLE_FIELDS: Mapping[str, str] = {
    JOB_TYPE_EVALUATE_SET: "note",
    JOB_TYPE_EXERCISE_SUMMARY: "summary",
}

_MARKDOWN = re.compile(r"[*_`#>]+")
_SPACES = re.compile(r"\s+")


def normalize_text(text: Any) -> str:
    """Tira marcacao de markdown e colapsa espacos: a chave do cache nao muda por formatacao."""
    if not isinstance(text, str):
        return ""
    return _SPACES.sub(" ", _MARKDOWN.sub(" ", text)).strip()


def cache_key(text: str, prefix: str = DEFAULT_CACHE_PREFIX) -> str:
    """`<prefixo><sha256(texto|voz|modelo|formato)>.mp3`; o texto ja vem normalizado."""
    digest = hashlib.sha256("\n".join((text, VOICE_ID, MODEL_ID, OUTPUT_FORMAT)).encode("utf-8")).hexdigest()
    return f"{prefix}{digest}.mp3"


def text_from_job(job_type: Any, result: Any) -> Optional[str]:
    """Texto normalizado a falar, ou None se o tipo nao e falavel."""
    field = SPEAKABLE_FIELDS.get(job_type) if isinstance(job_type, str) else None
    if field is None:
        return None
    return normalize_text(result.get(field) if isinstance(result, Mapping) else None)


class DailyCharBudget:
    """Contagem diaria (UTC) por usuario e global.

    shortcut: contagem em memoria por instancia da Lambda (zera no cold start e o "global" e por
    instancia), como a quota da FatSecret; troca por tabela se o gasto real passar do previsto."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._day: Optional[str] = None
        self._per_user: dict[int, int] = {}
        self._total = 0

    def _roll(self) -> None:
        today = datetime.fromtimestamp(self._clock(), tz=timezone.utc).date().isoformat()
        if today != self._day:
            self._day, self._per_user, self._total = today, {}, 0

    def reserve(self, user_id: int, chars: int) -> Optional[str]:
        """Reserva `chars`; devolve o motivo do bloqueio ou None se reservou."""
        with self._lock:
            self._roll()
            if self._per_user.get(user_id, 0) + chars > USER_DAILY_CHARS:
                return REASON_USER_DAILY_LIMIT
            if self._total + chars > GLOBAL_DAILY_CHARS:
                return REASON_GLOBAL_DAILY_LIMIT
            self._per_user[user_id] = self._per_user.get(user_id, 0) + chars
            self._total += chars
            return None

    def release(self, user_id: int, chars: int) -> None:
        """Devolve a reserva quando a sintese falhou (nada foi cobrado de credito util)."""
        with self._lock:
            self._roll()
            self._per_user[user_id] = max(0, self._per_user.get(user_id, 0) - chars)
            self._total = max(0, self._total - chars)


def check_text(text: str) -> Optional[str]:
    """Motivo de recusa do texto antes de qualquer chamada, ou None."""
    if not text:
        return REASON_EMPTY_TEXT
    if len(text) > MAX_CHARS_PER_CALL:
        return REASON_TEXT_TOO_LONG
    return None
