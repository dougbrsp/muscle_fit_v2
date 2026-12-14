"""Faixa do descanso por exercicio no editor do Modelo (item, alternativa e
serie do `set_plan`). Dono unico; Python puro. `models.py` e
`domain/strength/set_plan.py` so importam daqui."""

from __future__ import annotations

from typing import Final

REST_SECONDS_FIELD_MIN: Final[int] = 1
REST_SECONDS_FIELD_MAX: Final[int] = 600
