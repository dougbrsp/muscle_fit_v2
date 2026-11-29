"""Fumaça dos hooks de guarda: os caminhos comuns rodam sem NameError/AttributeError.

`compileall` não pega nome indefinido dentro de função; um hook quebrado nega TODAS as ferramentas.
Em processo e sem git real: escopo sintético (`.git` com HEAD e estado do /ship), alguns milissegundos.
"""
import json

import pytest

import guarda_comandos
import guarda_fluxo


def escopo_sintetico(root, phase="execute", branch="ship/x"):
    """Checkout principal mínimo: `.git/HEAD` na branch e, se `phase`, estado ativo do /ship."""
    (root / ".git").mkdir(parents=True, exist_ok=True)
    (root / ".git/HEAD").write_text(f"ref: refs/heads/{branch}\n", encoding="utf-8")
    if phase:
        ship = root / ".claude/local-state/ship"
        ship.mkdir(parents=True, exist_ok=True)
        state = {"phase": phase, "branch": branch, "active": "t1",
                 "plan": {"tasks": [{"id": "t1", "agent": "docs-curator", "files": ["base.md"]}]}}
        (ship / "state.json").write_text(json.dumps(state), encoding="utf-8")
    return root


@pytest.fixture
def sintetico(tmp_path):
    return escopo_sintetico(tmp_path / "repo")


def comando(root, command, agent="tech-lead", agent_id=None, cwd=None, tool="Bash"):
    event = {"tool_name": tool, "cwd": str(cwd or root), "agent_type": agent, "tool_input": {"command": command}}
    if agent_id:
        event["agent_id"] = agent_id
    return guarda_fluxo.avaliar_comando(event, guarda_fluxo.norm(root), agent, guarda_fluxo.norm(cwd or root))


def edicao(root, path, agent="docs-curator", agent_id="sub1", tool="Write"):
    event = {"tool_name": tool, "cwd": str(root), "agent_type": agent, "tool_input": {"file_path": str(path)}}
    if agent_id:
        event["agent_id"] = agent_id
    return guarda_fluxo.avaliar_edicao(event, guarda_fluxo.norm(root), agent, guarda_fluxo.norm(path))


LEITURAS = ("git status --short", "ls -la", "grep -n x arquivo", "python .claude/scripts/ship.py status")
ESCRITAS = ("git commit -m x", "git push origin ship/x", "gh pr create --fill", "echo x > arquivo",
            "gh pr merge 1 --merge", "git push --force origin ship/x")


@pytest.mark.parametrize("phase", [None, "execute", "verified"])
def test_guarda_fluxo_caminhos_comuns(tmp_path, phase):
    root = escopo_sintetico(tmp_path / "repo", phase=phase)
    for command in LEITURAS + ESCRITAS:
        for agent, agent_id in (("tech-lead", None), ("docs-curator", "sub1"), ("code-reviewer", "r1")):
            result = comando(root, command, agent=agent, agent_id=agent_id)
            assert result is None or isinstance(result, str), command
        comando(root, command, tool="PowerShell")  # só não pode levantar
    for path in (root / "base.md", root / "novo.md", root / ".claude/hooks/x.py", tmp_path / "fora.md"):
        for tool in ("Edit", "Write"):
            for agent, agent_id in (("docs-curator", "sub1"), ("tech-lead", None), ("code-reviewer", "r1")):
                result = edicao(root, path, agent=agent, agent_id=agent_id, tool=tool)
                assert result is None or isinstance(result, str), (path, tool, agent)


def test_guarda_fluxo_evaluate_despacha(sintetico):
    # evaluate julga pelo checkout real do hook: só prova que o despacho roda sem exceção
    for event in ({"tool_name": "Bash", "cwd": str(sintetico), "agent_type": "tech-lead",
                   "tool_input": {"command": "git status"}},
                  {"tool_name": "Read", "cwd": str(sintetico), "agent_type": "tech-lead", "tool_input": {}}):
        result = guarda_fluxo.evaluate(event)
        assert result is None or isinstance(result, str)


def test_guarda_comandos_caminhos_comuns():
    for command in LEITURAS + ESCRITAS + ("terraform plan", "aws s3 ls", "echo `date`", 'bash -c "git status"',
                                          "cat <<'EOF'\ncorpo\nEOF"):
        assert guarda_comandos.avaliar(command) is None, command
        guarda_comandos.avaliar(command, powershell=True)  # só não pode levantar
    assert guarda_comandos.avaliar("terraform apply")
