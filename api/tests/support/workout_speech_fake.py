"""Fakes da fala do Modo Treino (#626): banco da preferencia, jobs e ElevenLabs, sem rede."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Optional


class PreferenceDB:
    """`users.workout_speech_enabled` em memoria; `missing_column` simula o codigo antes da migracao 148."""

    def __init__(self, enabled: dict[int, int] | None = None, *, missing_column: bool = False):
        self.enabled = dict(enabled or {})
        self.missing_column = missing_column
        self.sql: list[str] = []
        self._row: Optional[dict[str, Any]] = None

    def execute(self, sql: str, params: Any = None) -> None:
        self.sql.append(sql)
        if self.missing_column:
            raise RuntimeError("(1054, \"Unknown column 'workout_speech_enabled' in 'field list'\")")
        if sql.startswith("SELECT"):
            user_id = params[0]
            self._row = {"workout_speech_enabled": self.enabled[user_id]} if user_id in self.enabled else None
        elif sql.startswith("UPDATE"):
            self.enabled[params[1]] = params[0]

    def fetchone(self) -> Optional[dict[str, Any]]:
        return self._row

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self

    @contextmanager
    def transaction(self):
        yield self


class FakeSocket:
    def __init__(self):
        self.timeouts: list[float] = []

    def settimeout(self, seconds: float) -> None:
        self.timeouts.append(seconds)


class _Raw:
    def __init__(self, sock: FakeSocket):
        self._sock = sock


class _Fp:
    def __init__(self, sock: FakeSocket):
        self.raw = _Raw(sock)


class FakeAudioResponse:
    """Resposta do urllib; `read_error` e levantado na leitura do corpo; `sock` registra os timeouts."""

    def __init__(self, body: bytes = b"ID3-fake-mp3", content_type: str = "audio/mpeg",
                 read_error: Optional[BaseException] = None):
        self._body = body
        self.headers = {"Content-Type": content_type}
        self.read_error = read_error
        self.sock = FakeSocket()
        self.fp = _Fp(self.sock)

    def read(self, n: int = -1) -> bytes:
        if self.read_error is not None:
            raise self.read_error
        n = len(self._body) if n < 0 else n
        parte, self._body = self._body[:n], self._body[n:]
        return parte

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False
