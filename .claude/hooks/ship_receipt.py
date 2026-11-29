"""Registra a conclusão observada de um revisor nativo durante a rodada atual.

A execução é a de qualquer escopo (principal ou worktree registrado) em `review` que exija o papel e
cuja `revision` apareça nas primeiras mensagens de usuário do revisor (transcrição do subagente). Sem essa prova única,
vale o escopo exato do `cwd` do evento, como antes.
"""
import json
from pathlib import Path
import re
import sys
import tempfile

sys.dont_write_bytecode = True  # o hook não deixa __pycache__ no checkout revisado
from escopo import SHIP, escopos, estado, norm  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MAX_LINES = 50
MAX_USER = 3


def prompt_inicial(event):
    """Texto das primeiras MAX_USER mensagens de usuário (só texto, sem resultado de ferramenta)
    entre as MAX_LINES primeiras linhas da transcrição do subagente; None se indisponível."""
    path = event.get("agent_transcript_path")
    if not isinstance(path, str) or not path:
        return None
    texts, users = [], 0
    try:
        with open(path, encoding="utf-8") as transcript:
            for number, line in enumerate(transcript):
                if number >= MAX_LINES or users >= MAX_USER:
                    break
                entry = json.loads(line) if line.strip() else {}
                if isinstance(entry, dict) and entry.get("type") == "user":
                    users += 1
                    content = (entry.get("message") or {}).get("content")
                    if isinstance(content, str):
                        texts.append(content)
                    elif isinstance(content, list):
                        texts.extend(block["text"] for block in content if isinstance(block, dict)
                                     and block.get("type", "text") == "text" and isinstance(block.get("text"), str))
    except (OSError, ValueError, AttributeError):
        return None
    return "\n".join(texts) or None


def destino(event, role):
    runs = [(scope, state) for scope in escopos(ROOT) if (state := estado(scope)) is not None
            and state["phase"] == "review" and role in state["required"]]
    prompt = prompt_inicial(event) or ""
    named = [(scope, state) for scope, state in runs if state["revision"] in prompt]
    if len(named) == 1:
        return named[0]
    cwd = norm(event["cwd"])
    # Nenhuma (ou mais de uma) execução nomeada: só a do escopo exato do cwd, entre as candidatas.
    return next(((scope, state) for scope, state in (named or runs) if scope == cwd), None)


def main():
    event = json.load(sys.stdin)
    role = event.get("agent_type")
    agent_id = event.get("agent_id", "")
    if not (isinstance(agent_id, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", agent_id)):
        return
    found = destino(event, role)
    if found is None:
        return
    scope, state = found
    receipts = scope / SHIP / "receipts"
    receipts.mkdir(exist_ok=True)
    destination = receipts / f'{state["id"]}-{state["round"]}-{role}-{agent_id}.json'
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=receipts,
                                     suffix=".tmp", delete=False) as receipt:
        json.dump({"role": role, "agent_id": agent_id, "revision": state["revision"]}, receipt)
    Path(receipt.name).replace(destination)


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    main()
