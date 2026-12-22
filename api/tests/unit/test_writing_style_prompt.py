"""Estilo de redação compartilhado (#633): os dois prompts de texto livre do
Modo Treino levam o bloco e a versão efetiva ganha o sufixo do estilo."""

from app import exercise_set_evaluation_ai as set_eval
from app import exercise_summary_ai as summary
from app import writing_style_prompt as style

_SERIE = {"set_number": 1, "sets_count": 3, "reps": 10, "weight_kg": 60, "rpe": 8, "exercise_name": "Supino"}
_RESUMO = {"exercise_name": "Supino", "sets": []}


def test_bloco_de_estilo_sem_numero_escrito_a_mao():
    assert not any(ch.isdigit() for ch in style.style_block())


def test_prompt_da_serie_contem_o_bloco():
    assert style.style_block() in set_eval.build_prompt(_SERIE, "")


def test_prompt_do_resumo_contem_o_bloco():
    assert style.style_block() in summary.build_prompt(_RESUMO)


def test_versao_efetiva_tem_o_sufixo_do_estilo():
    assert style.STYLE_VERSION == "estilo-v1"
    assert set_eval.effective_prompt_version().endswith(style.style_version_suffix())
    assert summary.effective_prompt_version(_RESUMO).startswith(summary.PROMPT_VERSION)
    assert style.style_version_suffix() in summary.effective_prompt_version(_RESUMO)


def test_ordem_dos_sufixos_da_versao_da_serie(monkeypatch):
    """objetivo/deload + estilo + lados, nessa ordem exata."""
    from app.domain.set_sides import PROMPT_VERSION_SUFFIX, has_sides, prompt_version_with_sides
    from app.goal_prompt_context import DELOAD_PROMPT_VERSION

    monkeypatch.setattr(set_eval, "engine_is_deload", lambda _e: True)
    payload = {"reps": 8, "reps_left": 10, "reps_right": 8}
    assert has_sides(payload)
    versao = prompt_version_with_sides(set_eval.effective_prompt_version(None), has_sides(payload))
    assert versao == (
        f"{set_eval.PROMPT_VERSION}+{DELOAD_PROMPT_VERSION}{style.style_version_suffix()}{PROMPT_VERSION_SUFFIX}"
    )
