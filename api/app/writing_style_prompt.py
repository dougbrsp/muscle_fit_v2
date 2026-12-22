"""Bloco de estilo de redação dos textos livres da IA do Modo Treino (#633).

Regras de redação (humanizer, adaptadas ao português e a textos curtos lidos em
voz alta) compartilhadas por `exercise_set_evaluation_ai` e
`exercise_summary_ai`. A prosa mora no repositório privado
(`api/privado/prompts/writing_style/<versão>.md`, `prompt_store`); aqui ficam a
renderização e a versão, que entra na `prompt_version` efetiva (padrão do
`goal_prompt_context`). Só texto: nenhuma regra nem cálculo.
"""

from __future__ import annotations

from . import prompt_store

STYLE_VERSION = "estilo-v1"
PROMPT_FEATURE_DIR = "writing_style"


def style_block() -> str:
    return prompt_store.render(PROMPT_FEATURE_DIR, STYLE_VERSION, {})


def with_style(prompt: str) -> str:
    """Anexa o bloco ao FIM do prompt (o prefixo cacheável não muda)."""
    return f"{prompt}\n\n{style_block()}"


def style_version_suffix() -> str:
    return f"+{STYLE_VERSION}"


def prompt_version_with_style(version: str) -> str:
    return f"{version}{style_version_suffix()}"


__all__ = ["STYLE_VERSION", "prompt_version_with_style", "style_block", "style_version_suffix", "with_style"]
