"""ship_receipt.py: o recibo vai só para a execução que o revisor revisou."""
import json
import subprocess
import sys

from test_guarda_fluxo import par  # noqa: F401
from test_ship import checkout, implemented, invoke, report, start  # noqa: F401

LEDGER = ".claude/local-state/ship"


def receipt(root, role="code-reviewer", agent_id="rev1", cwd=None, prompt=None, tmp=None, before=()):
    event = {"cwd": str(cwd or root), "agent_type": role, "agent_id": agent_id}
    if prompt is not None:
        transcript = tmp / f"{agent_id}.jsonl"
        lines = [{"type": "system", "content": "init"},
                 *({"type": "user", "message": {"role": "user", "content": text}} for text in before),
                 {"type": "user", "message": {"role": "user", "content": prompt}},
                 {"type": "user", "message": {"role": "user", "content": "efeito colateral"}}]
        transcript.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")
        event["agent_transcript_path"] = str(transcript)
    result = subprocess.run([sys.executable, str(root / ".claude/hooks/ship_receipt.py")],
                            input=json.dumps(event), capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result


def receipts(base):
    folder = base / LEDGER / "receipts"
    return sorted(path.name for path in folder.glob("*.json")) if folder.is_dir() else []


def two_reviews(root, wt):
    """Diffs diferentes; diffs idênticos dariam a mesma revision (aí vale o cwd)."""
    main_review = implemented(root)
    start(wt)
    for task, name in (("base", "base.md"), ("extra", "novo.md")):
        invoke(wt, "claim", task)
        (wt / name).write_text("só no worktree\n", encoding="utf-8")
        report(wt, task)
    return main_review, invoke(wt, "review")


def test_recibo_vai_para_a_execucao_nomeada_no_prompt(par, tmp_path_factory):
    root, wt = par
    tmp_path = tmp_path_factory.mktemp("transcricoes")
    main_review, wt_review = two_reviews(root, wt)
    assert main_review["revision"] != wt_review["revision"]
    receipt(root, agent_id="revwt", prompt=f"Revise o diff congelado {wt_review['revision']}.", tmp=tmp_path)
    assert receipts(wt) == [f'{wt_review["id"]}-0-code-reviewer-revwt.json']
    assert receipts(root) == []
    data = json.loads((wt / LEDGER / "receipts" / receipts(wt)[0]).read_text(encoding="utf-8"))
    assert data == {"role": "code-reviewer", "agent_id": "revwt", "revision": wt_review["revision"]}
    receipt(root, agent_id="revmain", prompt=f"Revise {main_review['revision']}.", tmp=tmp_path)
    assert receipts(root) == [f'{main_review["id"]}-0-code-reviewer-revmain.json']
    assert len(receipts(wt)) == 1


def test_revision_nas_primeiras_mensagens_de_usuario(par, tmp_path_factory):
    root, wt = par
    tmp_path = tmp_path_factory.mktemp("transcricoes")
    main_review, wt_review = two_reviews(root, wt)
    receipt(root, agent_id="segunda", prompt=f"Revise {wt_review['revision']}.", before=["Contexto."], tmp=tmp_path)
    assert receipts(wt) == [f'{wt_review["id"]}-0-code-reviewer-segunda.json'] and receipts(root) == []
    # além das 3 primeiras mensagens de usuário não vale como prova: cai no escopo exato do cwd (o principal)
    receipt(root, agent_id="quarta", prompt=wt_review["revision"], before=["a", "b", "c"], tmp=tmp_path)
    assert len(receipts(wt)) == 1 and receipts(root) == [f'{main_review["id"]}-0-code-reviewer-quarta.json']


def test_sem_prova_vale_o_escopo_exato_do_cwd(par, tmp_path_factory):
    root, wt = par
    tmp_path = tmp_path_factory.mktemp("transcricoes")
    main_review, wt_review = two_reviews(root, wt)
    receipt(root, agent_id="semprompt")  # sem transcrição: como antes, a execução do cwd
    assert receipts(root) == [f'{main_review["id"]}-0-code-reviewer-semprompt.json'] and receipts(wt) == []
    both = f"{main_review['revision']} {wt_review['revision']}"
    receipt(root, agent_id="ambos", cwd=wt, prompt=both, tmp=tmp_path)
    assert receipts(wt) == [f'{wt_review["id"]}-0-code-reviewer-ambos.json'] and len(receipts(root)) == 1
    receipt(root, agent_id="subdir", cwd=wt / ".claude")  # subdiretório não é o escopo exato
    assert len(receipts(wt)) == 1 and len(receipts(root)) == 1


def test_papel_nao_exigido_ou_fase_errada_nao_gera_recibo(par, tmp_path_factory):
    root, wt = par
    tmp_path = tmp_path_factory.mktemp("transcricoes")
    wt_review = implemented(wt)
    receipt(root, role="guardiao-motores", cwd=wt, prompt=wt_review["revision"], tmp=tmp_path)
    receipt(root, agent_id="bad id", cwd=wt, prompt=wt_review["revision"], tmp=tmp_path)
    assert receipts(wt) == []
    invoke(root, "start", str(_plan(root)))  # principal em execute, não em review
    receipt(root, agent_id="exec")
    assert receipts(root) == [] and receipts(wt) == []


def _plan(root):
    plan = root / ".claude/local-state/plano.json"
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(json.dumps({"goal": "x", "tasks": [
        {"id": "base", "agent": "docs-curator", "files": ["base.md"], "deps": [], "acceptance": "a"}]}),
        encoding="utf-8")
    return plan
