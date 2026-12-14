"""Motor de forca (#508): fronteira do Modelo.

Dono do campo `training_engine` do Modelo (`standard` | `strength_v1`) e, em
`set_plan.py`, do plano por serie. O motor padrao nao muda: so o Modelo
com `training_engine = 'strength_v1'` usa o motor de forca v1. Independe do objetivo
`training_goal=strength` do M97 (`domain/training_goal.py`).
"""

from __future__ import annotations

from typing import Optional

ENGINE_STANDARD = "standard"
ENGINE_STRENGTH_V1 = "strength_v1"
TRAINING_ENGINES = (ENGINE_STANDARD, ENGINE_STRENGTH_V1)
DEFAULT_TRAINING_ENGINE = ENGINE_STANDARD
# Rotulo pt-BR e ordem do seletor (decisao do usuario, 2026-12-14).
ENGINE_LABELS = {ENGINE_STANDARD: "Padrão", ENGINE_STRENGTH_V1: "Força"}
TRAINING_ENGINE_COLUMN = "training_engine"


def optional_engine_value(value: Optional[str]) -> Optional[str]:
    """Valida o vocabulario (`None` passa = "o cliente nao disse nada")."""
    if value is None:
        return None
    if value not in TRAINING_ENGINES:
        raise ValueError(f"training_engine invalido: {value!r}. Valores aceitos: {', '.join(TRAINING_ENGINES)}.")
    return value


def engine_value(value) -> str:
    """Leitura tolerante (linha, payload ou NULL): desconhecido/ausente = default."""
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="replace")
    return value if value in TRAINING_ENGINES else DEFAULT_TRAINING_ENGINE


STALE_CLIENT_MESSAGE = "Este Modelo usa o motor de força. Atualize o app para editá-lo."


def set_plan_allowed(engine: str) -> bool:
    """`set_plan` so existe em Modelo com motor de forca."""
    return engine == ENGINE_STRENGTH_V1


def stale_client_blocked(stored_engine, echoed: bool) -> bool:
    """Cliente antigo (nao ecoa `training_engine`) num PUT replace-all de Modelo
    de forca apagaria o `set_plan` em silencio: bloquear."""
    return set_plan_allowed(engine_value(stored_engine)) and not echoed


def is_default(engine: str) -> bool:
    return engine == DEFAULT_TRAINING_ENGINE
