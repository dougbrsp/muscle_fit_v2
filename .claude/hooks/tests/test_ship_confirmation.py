from copy import deepcopy
import json
import shutil
import subprocess
import sys

import pytest

from test_ship import CLAUDE, checkout, invoke, start


SESSION = "1a0bcd12-23ab-4ee2-ab33-4bfb83c10834"
OTHER_SESSION = "fdbeea5d-0091-4665-8a7b-7fcf2d003d6b"
GATE = {
    "question": "Qual regra?",
    "impact": "Altera produto.",
    "recommendation": "a",
    "options": {"a": "Uma regra", "b": "Outra regra"},
}


@pytest.fixture
def confirmation_checkout(checkout):
    hook = ".claude/hooks/ship_confirmation.py"
    shutil.copy(CLAUDE / "hooks/ship_confirmation.py", checkout / hook)
    with (checkout / ".git/info/exclude").open("a", encoding="utf-8") as exclude:
        exclude.write(f"\n/{hook}\n")
    return checkout


def event(root, form, tool_id, *, answer=None, **overrides):
    data = {
        "hook_event_name": "PreToolUse" if answer is None else "PostToolUse",
        "tool_name": "AskUserQuestion",
        "cwd": str(root),
        "agent_type": "tech-lead",
        "session_id": SESSION,
        "tool_use_id": tool_id,
        "tool_input": deepcopy(form),
    }
    if answer is not None:
        question = form["questions"][0]["question"]
        data["tool_response"] = {**deepcopy(form), "answers": {question: answer}}
    data.update(overrides)
    return data


def hook(root, data, expected=0):
    result = subprocess.run(
        [sys.executable, "-B", ".claude/hooks/ship_confirmation.py"],
        cwd=root, input=json.dumps(data), capture_output=True, encoding="utf-8", timeout=30,
    )
    assert result.returncode == expected, result


def test_native_gate_requires_matching_confirmation_and_releases_work(confirmation_checkout):
    root = confirmation_checkout
    pending = start(root, GATE)
    form = pending["confirmations"]["gate"]
    assert pending["phase"] == "waiting" and pending["ready_tasks"] == []
    assert set(option["label"] for option in form["questions"][0]["options"]) == {"a", "b"}

    tool = "toolu_01Gate"
    hook(root, event(root, form, tool, answer="a"), expected=2)
    hook(root, event(root, form, tool))
    hook(root, event(root, form, tool, answer="a", session_id=OTHER_SESSION), expected=2)
    hook(root, event(root, form, "toolu_01Wrong", answer="a"), expected=2)

    still_pending = invoke(root, "status")
    assert still_pending["phase"] == "waiting" and still_pending["decisions"] == []
    hook(root, event(root, form, tool))
    hook(root, event(root, form, tool, answer="b"))
    hook(root, event(root, form, tool, answer="b"), expected=2)
    complete = invoke(root, "status")
    assert complete["phase"] == "execute" and complete["ready_tasks"] == ["base"]
    assert len(complete["decisions"]) == 1
    recorded = complete["decisions"][0]
    assert recorded["id"] == pending["gate"]["id"]
    assert (recorded["selected"], recorded["source"], recorded["session_id"]) == (
        "b", "claude-code", SESSION,
    )


def test_native_gate_refuses_prefilled_changed_or_ambiguous_answers(confirmation_checkout):
    root = confirmation_checkout
    form = start(root, GATE)["confirmations"]["gate"]
    question = form["questions"][0]["question"]
    tool = "toolu_02Gate"

    prefilled = event(root, form, tool)
    prefilled["tool_input"]["answers"] = {question: "a"}
    hook(root, prefilled, expected=2)
    tampered = event(root, form, tool)
    tampered["tool_input"]["questions"][0]["options"][0]["description"] = "Descrição trocada."
    hook(root, tampered, expected=2)
    hook(root, event(root, form, tool, agent_id="agent_abc"), expected=2)

    for index, modification in enumerate((
        {"answers": {}},
        {"answers": {question: "opção livre"}},
        {"response": "Aguarde antes de continuar."},
        {"annotations": {question: {"notes": "Ainda não confirme."}}},
        {"afkTimeoutMs": 60000},
    )):
        attempt = f"toolu_02Attempt{index}"
        hook(root, event(root, form, attempt))
        result = event(root, form, attempt, answer="a")
        result["tool_response"].update(modification)
        hook(root, result, expected=2)

    unrelated = deepcopy(form)
    unrelated["questions"][0]["question"] = "Em qual formato quer receber o relatório?"
    hook(root, event(root, unrelated, "toolu_02Ordinary"))
    hook(root, event(root, unrelated, "toolu_02Ordinary", answer="a"))
    pending = invoke(root, "status")
    assert pending["phase"] == "waiting" and pending["decisions"] == []


def test_native_cancellation_requires_explicit_choice(confirmation_checkout):
    root = confirmation_checkout
    pending = start(root, GATE)
    cancel = pending["confirmations"]["cancel"]
    hook(root, event(root, cancel, "toolu_03Keep"))
    hook(root, event(root, cancel, "toolu_03Keep", answer="continuar"))
    unchanged = invoke(root, "status")
    assert unchanged["phase"] == "waiting"
    assert unchanged["gate"]["id"] == pending["gate"]["id"]
    assert unchanged["decisions"] == []

    cancel = unchanged["confirmations"]["cancel"]
    hook(root, event(root, cancel, "toolu_03Stop"))
    hook(root, event(root, cancel, "toolu_03Stop", answer="encerrar"))
    finished = invoke(root, "status")
    assert finished["phase"] == "cancelled"
    assert finished["gate"] is None and finished["ready_tasks"] == []


def test_gate_of_worktree_run_is_recorded_in_that_run(confirmation_checkout):
    root = confirmation_checkout
    with (root / ".git/info/exclude").open("a", encoding="utf-8") as exclude:
        exclude.write("\n/.claude/worktrees/\n")
    wt = root / ".claude/worktrees/wt"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "ship/wt", str(wt), "origin/develop"],
                   cwd=root, check=True)
    main_pending = start(root, GATE)
    wt_pending = start(wt, GATE)
    form = wt_pending["confirmations"]["gate"]
    tool = "toolu_04Worktree"
    hook(root, event(root, form, tool))
    hook(root, event(root, form, tool, answer="b"))
    recorded = invoke(wt, "status")
    assert recorded["phase"] == "execute" and recorded["decisions"][0]["selected"] == "b"
    untouched = invoke(root, "status")
    assert untouched["phase"] == "waiting" and untouched["gate"]["id"] == main_pending["gate"]["id"]
    hook(root, event(wt, untouched["confirmations"]["gate"], "toolu_04Cwd"), expected=2)  # só da sessão principal


def add_worktree(root):
    with (root / ".git/info/exclude").open("a", encoding="utf-8") as exclude:
        exclude.write("\n/.claude/worktrees/\n")
    wt = root / ".claude/worktrees/wt"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "ship/wt", str(wt), "origin/develop"],
                   cwd=root, check=True)
    return wt


def test_cancel_of_worktree_run_is_recorded_in_that_run(confirmation_checkout):
    root = confirmation_checkout
    wt = add_worktree(root)
    main_run = start(root)
    form = start(wt)["confirmations"]["cancel"]
    hook(root, event(root, form, "toolu_05Other", agent_id="agent_abc"), expected=2)
    hook(root, event(wt, form, "toolu_05Keep"))  # conversa principal com cwd no worktree dono
    hook(root, event(wt, form, "toolu_05Keep", answer="continuar"))
    assert invoke(wt, "status")["phase"] == "execute"
    hook(root, event(root, form, "toolu_05Stop"))
    hook(root, event(root, form, "toolu_05Stop", answer="encerrar"))
    finished = invoke(wt, "status")
    assert finished["phase"] == "cancelled" and finished["cancellation"]["session_id"] == SESSION
    untouched = invoke(root, "status")
    assert untouched["phase"] == "execute" and untouched["id"] == main_run["id"]


def test_cancel_form_refused_from_other_worktree_subfolder_or_without_cwd(confirmation_checkout):
    root = confirmation_checkout
    wt_a = add_worktree(root)
    wt_b = root / ".claude/worktrees/wt_b"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "ship/wt_b", str(wt_b), "origin/develop"],
                   cwd=root, check=True)
    form = start(wt_a)["confirmations"]["cancel"]
    start(wt_b)
    sub = wt_a / "subpasta"
    sub.mkdir()
    no_cwd = event(wt_a, form, "toolu_07NoCwd")
    del no_cwd["cwd"]
    no_cwd_answer = event(wt_a, form, "toolu_07NoCwd", answer="encerrar")
    del no_cwd_answer["cwd"]
    for index, case in enumerate((event(wt_b, form, "toolu_07B"), event(sub, form, "toolu_07Sub"), no_cwd)):
        hook(root, case, expected=2)
    hook(root, event(wt_b, form, "toolu_07B", answer="encerrar"), expected=2)
    hook(root, event(sub, form, "toolu_07Sub", answer="encerrar"), expected=2)
    hook(root, no_cwd_answer, expected=2)
    assert invoke(wt_a, "status")["phase"] == "execute"
    assert invoke(wt_b, "status")["phase"] == "execute"


def test_cancel_of_worktree_run_refuses_unknown_tampered_or_unregistered(confirmation_checkout):
    root = confirmation_checkout
    wt = add_worktree(root)
    wt_run = start(wt)
    form = wt_run["confirmations"]["cancel"]
    question = form["questions"][0]["question"]

    unknown = deepcopy(form)
    unknown["questions"][0]["question"] = question.replace(wt_run["id"], "0" * 12)
    hook(root, event(root, unknown, "toolu_06Unknown"), expected=2)
    changed_option = deepcopy(form)
    changed_option["questions"][0]["options"][0]["label"] = "encerrar-ja"
    hook(root, event(root, changed_option, "toolu_06Option"), expected=2)
    changed_question = deepcopy(form)
    changed_question["questions"][0]["question"] = question + " Agora."
    hook(root, event(root, changed_question, "toolu_06Question"), expected=2)

    loose = root / "solto"  # pasta com estado, mas que não é worktree registrado
    (loose / ".claude/local-state/ship").mkdir(parents=True)
    shutil.copytree(root / ".claude/scripts", loose / ".claude/scripts")
    loose_state = json.loads((wt / ".claude/local-state/ship/state.json").read_text(encoding="utf-8"))
    loose_state["id"] = "abcabcabcabc"
    (loose / ".claude/local-state/ship/state.json").write_text(json.dumps(loose_state), encoding="utf-8")
    loose_form = deepcopy(form)
    loose_form["questions"][0]["question"] = question.replace(wt_run["id"], loose_state["id"])
    hook(root, event(root, loose_form, "toolu_06Loose"), expected=2)
    hook(root, event(loose, loose_form, "toolu_06LooseCwd"), expected=2)
    assert json.loads((loose / ".claude/local-state/ship/state.json").read_text(encoding="utf-8"))["phase"] == "execute"
    assert invoke(wt, "status")["phase"] == "execute"
