"""Fala do Modo Treino (#626, ADR 0086): preferencia do usuario e audio da analise da serie
e do resumo do exercicio via ElevenLabs, com cache por conteudo no S3.

    GET  /me/workout-speech            -> {"enabled": bool}
    PUT  /me/workout-speech {enabled}  -> {"enabled": bool}
    POST /workout-mode/speech {job_id} -> {"status": "ready", "url", "expires_in"}
                                        | {"status": "disabled"} | {"status": "unavailable", "reason"}

O texto vem SEMPRE do job do proprio usuario (nunca do cliente). Regras e tetos em
`workout_speech_core`; transporte em `elevenlabs_client`. Qualquer falha depois da validacao
do job vira `unavailable` (nunca 5xx).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import async_jobs, elevenlabs_client
from . import exercise_card_storage as storage
from . import workout_speech_core as core
from .access import require_permission
from .db import transaction
from .observability import log_event
from .security import Identity

logger = logging.getLogger(__name__)

PREFERENCE_COLUMN = "workout_speech_enabled"
PREFERENCE_MIGRATION = "148_users_workout_speech"
_PERMISSION = ("ia.modo_treino", "editar")

router = APIRouter(tags=["workout-speech"])

budget = core.DailyCharBudget()
_now = time.monotonic


class WorkoutSpeechPreferenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(strict=True)


class WorkoutSpeechIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # nunca aceitar texto do cliente

    job_id: str = Field(min_length=1, max_length=100)


def _user_id(identity: Identity) -> int:
    if identity.user_id is None:
        raise HTTPException(status_code=404, detail="Usuario nao encontrado.")
    return int(identity.user_id)


def _missing_column(exc: Exception) -> bool:
    return PREFERENCE_COLUMN in str(exc) and "Unknown column" in str(exc)


def read_enabled(user_id: int) -> bool:
    """Preferencia do usuario; coluna ausente (antes da migracao 148) = desligada."""
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {PREFERENCE_COLUMN} FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone() or {}
    except Exception as exc:  # noqa: BLE001 - so a coluna ausente e tolerada
        if not _missing_column(exc):
            raise
        logger.warning("users.%s ausente (migracao 148 pendente): fala desligada", PREFERENCE_COLUMN)
        return False
    return bool(row.get(PREFERENCE_COLUMN))


@router.get("/me/workout-speech")
def get_preference(identity: Identity = Depends(require_permission(*_PERMISSION))):
    return {"enabled": read_enabled(_user_id(identity))}


@router.put("/me/workout-speech")
def put_preference(
    payload: WorkoutSpeechPreferenceIn, identity: Identity = Depends(require_permission(*_PERMISSION))
):
    user_id = _user_id(identity)
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE users SET {PREFERENCE_COLUMN} = %s WHERE id = %s", (1 if payload.enabled else 0, user_id)
                )
    except Exception as exc:  # noqa: BLE001
        if not _missing_column(exc):
            raise
        raise HTTPException(status_code=503, detail={"migration": PREFERENCE_MIGRATION}) from None
    return {"enabled": payload.enabled}

INFLIGHT_WAIT_SECONDS = 20.0
_inflight: dict[str, threading.Event] = {}
_inflight_lock = threading.Lock()


_s3_cache: Any = None


def _s3_client() -> Any:
    """Cliente S3 so da fala, com timeout curto (o de `exercise_card_storage` nao tem e outros fluxos dependem dele)."""
    global _s3_cache
    if _s3_cache is None:
        import boto3
        from botocore.config import Config

        _s3_cache = boto3.client(
            "s3",
            region_name=storage._region(),
            config=Config(
                signature_version="s3v4",
                connect_timeout=core.S3_CONNECT_TIMEOUT_SECONDS,
                read_timeout=core.S3_READ_TIMEOUT_SECONDS,
                retries={"total_max_attempts": core.S3_MAX_ATTEMPTS},
            ),
        )
    return _s3_cache


def _start_clock() -> float:
    """Dependencia declarada ANTES de `require_permission`: o relogio comeca antes da autenticacao."""
    return _now()


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": core.STATUS_UNAVAILABLE, "reason": reason}


def _is_missing_object(exc: Exception) -> bool:
    code = str(((getattr(exc, "response", None) or {}).get("Error") or {}).get("Code") or "")
    return code in {"404", "NoSuchKey", "NotFound"}


def _exists(s3: Any, bucket: str, key: str) -> bool:
    """True se o audio ja esta no cache; erro que nao seja "nao existe" sobe."""
    try:
        s3.head_object(Bucket=bucket, Key=key)
    except Exception as exc:  # noqa: BLE001
        if _is_missing_object(exc):
            return False
        raise
    return True


def _has_s3_slack(deadline: float) -> bool:
    """Folga para uma chamada S3 inteira (conexao + leitura, 1 tentativa) antes do prazo."""
    return deadline - _now() >= core.S3_CONNECT_TIMEOUT_SECONDS + core.S3_READ_TIMEOUT_SECONDS


_TIMEOUT_KINDS = {elevenlabs_client.KIND_TIMEOUT, elevenlabs_client.KIND_TIMEOUT_BODY}


def _synthesize_and_store(user_id: int, text: str, s3: Any, bucket: str, key: str, deadline: float) -> str | None:
    """Motivo de indisponibilidade ou None. Reserva so volta quando a ElevenLabs certamente nao cobrou."""
    if elevenlabs_client.api_key() is None:
        return core.REASON_NOT_CONFIGURED
    if _now() >= deadline:
        return core.REASON_TIMEOUT
    reason = budget.reserve(user_id, len(text))
    if reason:
        return reason
    try:
        audio = elevenlabs_client.synthesize(
            text, voice_id=core.VOICE_ID, model_id=core.MODEL_ID, output_format=core.OUTPUT_FORMAT, deadline=deadline
        )
    except elevenlabs_client.ElevenLabsError as exc:
        if exc.kind in elevenlabs_client.UNCHARGED_KINDS:
            budget.release(user_id, len(text))
        if exc.kind == elevenlabs_client.KIND_NOT_CONFIGURED:
            return core.REASON_NOT_CONFIGURED
        return core.REASON_TIMEOUT if exc.kind in _TIMEOUT_KINDS else core.REASON_PROVIDER_ERROR
    if not _has_s3_slack(deadline):  # sintese ja cobrada: sem release
        return core.REASON_TIMEOUT
    try:
        s3.put_object(Bucket=bucket, Key=key, Body=audio, ContentType=core.AUDIO_CONTENT_TYPE)
    except Exception as exc:  # noqa: BLE001 - sintese ja cobrada: sem release, senao o S3 em falha libera ressintese ilimitada
        log_event("workout_speech.failed", stage="put", error_class=type(exc).__name__)
        return core.REASON_STORAGE_ERROR
    return None


def _speak(user_id: int, text: str, deadline: float) -> dict[str, Any]:
    reason = core.check_text(text)
    if reason:
        return _unavailable(reason)
    bucket = storage.bucket_name()
    key = core.cache_key(text, (os.environ.get("WORKOUT_SPEECH_PREFIX") or "").strip() or core.DEFAULT_CACHE_PREFIX)
    s3 = _s3_client()
    if not _has_s3_slack(deadline):  # toda chamada S3 so comeca com folga
        return _unavailable(core.REASON_TIMEOUT)
    try:
        hit = _exists(s3, bucket, key)
    except Exception as exc:  # noqa: BLE001
        log_event("workout_speech.failed", stage="head", error_class=type(exc).__name__)
        return _unavailable(core.REASON_STORAGE_ERROR)
    if not hit:
        with _inflight_lock:
            event = _inflight.get(key)
            owner = event is None
            if owner:
                _inflight[key] = event = threading.Event()
        if not owner:
            # shortcut: dedup so por instancia Lambda; entre instancias o cache S3 e o teto diario seguram.
            finished = event.wait(max(0.0, min(INFLIGHT_WAIT_SECONDS, deadline - _now())))
            if not _has_s3_slack(deadline):
                return _unavailable(core.REASON_TIMEOUT)
            try:
                stored = _exists(s3, bucket, key)
            except Exception:  # noqa: BLE001
                stored = False
            if not stored:  # a primeira falhou, nao gravou ou o orcamento acabou antes dela
                return _unavailable(core.REASON_PROVIDER_ERROR if finished else core.REASON_TIMEOUT)
        else:
            try:
                # a dona anterior pode ter gravado entre o primeiro head e a reserva da vez
                if not _has_s3_slack(deadline):
                    reason = core.REASON_TIMEOUT
                elif _exists(s3, bucket, key):
                    reason = None
                else:
                    reason = _synthesize_and_store(user_id, text, s3, bucket, key, deadline)
            finally:
                with _inflight_lock:
                    _inflight.pop(key, None)
                event.set()
            if reason:
                return _unavailable(reason)
    if _now() >= deadline:
        return _unavailable(core.REASON_TIMEOUT)
    url = storage.presign_client().generate_presigned_url(
        "get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=core.SPEECH_URL_EXPIRES_SECONDS
    )
    log_event("workout_speech.ready", user_id=user_id, cache_hit=hit, chars=len(text))
    return {"status": core.STATUS_READY, "url": url, "expires_in": core.SPEECH_URL_EXPIRES_SECONDS}


@router.post("/workout-mode/speech")
def workout_speech(
    payload: WorkoutSpeechIn,
    started: float = Depends(_start_clock),
    identity: Identity = Depends(require_permission(*_PERMISSION)),
):
    deadline = started + core.REQUEST_BUDGET_SECONDS  # orcamento unico desde antes da autenticacao
    user_id = _user_id(identity)
    try:
        if not read_enabled(user_id):
            return {"status": core.STATUS_DISABLED}
        job = async_jobs.get_job(payload.job_id, owner_user_id=user_id)
        if _now() >= deadline:  # Aurora lento nas leituras: sem tempo para sintetizar
            return _unavailable(core.REASON_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - leitura falhou: sem fala, sem 5xx
        log_event("workout_speech.failed", stage="read", error_class=type(exc).__name__)
        return _unavailable(core.REASON_STORAGE_ERROR)
    if job is None:
        raise HTTPException(status_code=404, detail="Job nao encontrado.")
    if job.get("job_type") not in core.SPEAKABLE_FIELDS:
        raise HTTPException(status_code=422, detail="Job sem texto falavel.")
    if job.get("status") != "done":
        raise HTTPException(status_code=409, detail="Job ainda nao concluido.")
    text = core.text_from_job(job.get("job_type"), job.get("result")) or ""
    try:
        return _speak(user_id, text, deadline)
    except Exception as exc:  # noqa: BLE001 - S3/presign/qualquer falha: so o texto segue na tela
        log_event("workout_speech.failed", stage="speak", error_class=type(exc).__name__)
        return _unavailable(core.REASON_STORAGE_ERROR)
