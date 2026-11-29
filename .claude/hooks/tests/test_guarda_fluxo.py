"""guarda_fluxo.py com escopo por worktree: cada worktree registrado segue o próprio estado do /ship."""
import json
import os
import shutil
import subprocess
import sys

import pytest

import escopo
from test_fumaca_hooks import comando, escopo_sintetico, sintetico  # noqa: F401
from test_ship import CLAUDE, checkout, implemented, invoke, payload, start, verdict  # noqa: F401

LEDGER = ".claude/local-state/ship"
INPUT = ".claude/local-state/ship-input"


def git(cwd, *args):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


@pytest.fixture
def par(checkout):  # noqa: F811 - fixture importada de test_ship
    """Checkout principal (ship/example) + worktree real em .claude/worktrees/wt (ship/wt)."""
    root = checkout
    with (root / ".git/info/exclude").open("a", encoding="utf-8") as exclude:
        for name in ("guarda_fluxo.py", "guarda_comandos.py"):
            shutil.copy(CLAUDE / "hooks" / name, root / ".claude/hooks" / name)
            exclude.write(f"\n/.claude/hooks/{name}")
        exclude.write("\n/.claude/worktrees/\n/alheio/\n")
    wt = root / ".claude/worktrees/wt"
    git(root, "worktree", "add", "-b", "ship/wt", str(wt), "origin/develop")
    return root, wt


def guarda(root, event):
    result = subprocess.run([sys.executable, str(root / ".claude/hooks/guarda_fluxo.py")],
                            input=json.dumps(event), capture_output=True, encoding="utf-8", timeout=60,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})  # __pycache__ sujaria o checkout
    return result.returncode, result.stderr


def edit(root, path, agent="docs-curator", agent_id="sub1", cwd=None):
    event = {"tool_name": "Write", "cwd": str(cwd or root), "agent_type": agent,
             "tool_input": {"file_path": str(path)}}
    if agent_id:
        event["agent_id"] = agent_id
    return guarda(root, event)


def bash(root, command, cwd=None, agent="tech-lead", agent_id=None):
    event = {"tool_name": "Bash", "cwd": str(cwd or root), "agent_type": agent, "tool_input": {"command": command}}
    if agent_id:
        event["agent_id"] = agent_id
    return guarda(root, event)


def verified(root):
    review = implemented(root)
    verdict(root, review, "pass")
    targets = payload(root, "targets.json", {"backend_tests": [], "frontend_tests": []})
    assert invoke(root, "verify", targets)["phase"] == "verified"


def test_escopo_reconhece_so_worktree_registrado(par, tmp_path_factory):
    root, wt = par
    assert escopo.escopo(root, wt / "x/y.md") == escopo.norm(wt)
    assert escopo.escopo(root, root / "base.md") == escopo.norm(root)
    assert escopo.escopos(root) == [escopo.norm(root), escopo.norm(wt)]
    fora = tmp_path_factory.mktemp("fora")
    assert escopo.escopo(root, fora / "a.md") is None
    git(root, "init", "-q", str(root / "alheio"))  # repositório alheio aninhado: continua no principal
    assert escopo.escopo(root, root / "alheio/a.md") == escopo.norm(root)
    forjado = tmp_path_factory.mktemp("forjado")  # .git aponta para o registro do wt, mas o registro não volta
    (forjado / ".git").write_text(f"gitdir: {root / '.git/worktrees/wt'}\n", encoding="utf-8")
    assert escopo.escopo(root, forjado / "a.md") is None
    vizinho = tmp_path_factory.mktemp("vizinho")
    git(vizinho, "init", "-q")
    assert escopo.escopo(root, vizinho / "a.md") is None


def test_worktree_sem_execucao_aceita_edicao_com_principal_ativo(par):
    root, wt = par
    start(root)
    invoke(root, "claim", "base")
    assert edit(root, wt / "qualquer.md")[0] == 0
    assert edit(root, "qualquer.md", agent="frontend-engineer", cwd=wt)[0] == 0


def test_principal_ativo_sem_regressao(par, tmp_path_factory):
    root, wt = par
    start(root)
    invoke(root, "claim", "base")
    assert edit(root, root / "base.md")[0] == 0
    code, err = edit(root, root / "novo.md")
    assert code == 2 and "caminho previsto no plano" in err
    assert edit(root, root / "base.md", agent="frontend-engineer")[0] == 2
    assert edit(root, tmp_path_factory.mktemp("fora") / "memoria.md")[0] == 2
    git(root, "init", "-q", str(root / "alheio"))
    assert edit(root, root / "alheio/base.md")[0] == 2
    forjado = tmp_path_factory.mktemp("forjado")
    (forjado / ".git").write_text(f"gitdir: {root / '.git/worktrees/wt'}\n", encoding="utf-8")
    assert edit(root, forjado / "base.md")[0] == 2


def test_fora_do_repositorio_sem_execucao_continua_livre(par, tmp_path_factory):
    root, _ = par
    assert edit(root, tmp_path_factory.mktemp("fora") / "memoria.md")[0] == 0


def test_worktree_com_execucao_segue_o_plano_de_la(par):
    root, wt = par
    start(root)  # principal ativo, sem tarefa reivindicada
    start(wt)
    invoke(wt, "claim", "base")
    assert edit(root, wt / "base.md", cwd=wt)[0] == 0
    assert edit(root, wt / "base.md", agent="frontend-engineer", cwd=wt)[0] == 2
    assert edit(root, wt / "novo.md", cwd=wt)[0] == 2
    assert edit(root, root / "base.md", cwd=wt)[0] == 2  # o arquivo do principal segue o plano do principal


def test_ledger_e_revisor_em_qualquer_escopo(par):
    root, wt = par
    for base in (root, wt):
        for agent, agent_id in (("tech-lead", None), ("docs-curator", "sub1")):
            code, err = edit(root, base / LEDGER / "state.json", agent=agent, agent_id=agent_id)
            assert code == 2 and "ship.py" in err
        code, err = edit(root, base / "base.md", agent="code-reviewer")
        assert code == 2 and "Revisor não escreve" in err
    assert edit(root, root / LEDGER / "x.json", cwd=wt)[0] == 2


def test_tech_lead_so_escreve_ship_input_dos_escopos(par, tmp_path_factory):
    root, wt = par
    start(root)
    for base in (root, wt):
        assert edit(root, base / INPUT / "plano.json", agent="tech-lead", agent_id=None)[0] == 0
        assert edit(root, base / "base.md", agent="tech-lead", agent_id=None)[0] == 2
    outro = tmp_path_factory.mktemp("outro") / INPUT / "plano.json"
    assert edit(root, outro, agent="tech-lead", agent_id=None)[0] == 2


def test_publicacao_julgada_pelo_escopo_do_diretorio(par):
    root, wt = par
    start(root)  # principal em execute (não verificado)
    assert bash(root, "git commit -m x")[0] == 2
    assert bash(root, "git commit -m x", cwd=wt)[0] == 0
    assert bash(root, "gh pr create --fill", cwd=wt)[0] == 0
    assert bash(root, f'git -C "{wt}" commit -m x')[0] == 0
    assert bash(root, f'cd "{wt}" && git commit -m x')[0] == 0
    assert bash(root, f'cd "{root}" && git commit -m x', cwd=wt)[0] == 2
    assert bash(root, f'git -C "{root}" commit -m x', cwd=wt)[0] == 2
    # destino incerto ou cd que pode falhar: vale a execução ativa
    assert bash(root, 'cd "$WT" && git commit -m x', cwd=wt)[0] == 2
    assert bash(root, f'cd "{wt}"; git commit -m x')[0] == 2
    assert bash(root, f'(cd "{wt}" && git commit -m a); git commit -m b')[0] == 2
    assert bash(root, f"git --git-dir={root / '.git'} commit -m x", cwd=wt)[0] == 2
    # a ref é compartilhada: empurrar a branch da execução do principal a partir do wt é julgado por ela
    assert bash(root, "git push origin ship/example", cwd=wt)[0] == 2
    assert bash(root, "git push origin HEAD:refs/heads/ship/example", cwd=wt)[0] == 2
    assert bash(root, "git commit -C HEAD", cwd=wt)[0] == 0  # -C depois do subcomando não é diretório
    # subagente nunca publica enquanto houver execução ativa em algum escopo
    code, err = bash(root, "git commit -m x", cwd=wt, agent="docs-curator", agent_id="sub1")
    assert code == 2 and "Somente o Tech Lead" in err
    assert bash(root, "gh pr merge 5", cwd=root)[0] == 2
    assert bash(root, "gh pr merge 5", cwd=wt, agent="docs-curator", agent_id="sub1")[0] == 2


def test_publicacao_do_worktree_exige_execucao_dele_verificada(par):
    root, wt = par
    start(wt)
    code, err = bash(root, "git commit -m x", cwd=wt)
    assert code == 2 and "verificado" in err
    assert bash(root, "git commit -m x")[0] == 0  # o principal sem execução publica como antes
    assert bash(root, "gh pr merge 5", cwd=wt)[0] == 2
    assert bash(root, "gh pr merge 5")[0] == 0


def test_publicacao_do_worktree_verificado_roda_ready_dele(par):
    root, wt = par
    start(root)
    verified(wt)
    assert bash(root, "git commit -m x", cwd=wt)[0] == 0
    assert bash(root, f'git -C "{wt}" push origin ship/wt')[0] == 0
    assert bash(root, "git push --force origin ship/wt", cwd=wt)[0] == 2
    (wt / "novo.md").write_text("mudou depois\n", encoding="utf-8")
    code, err = bash(root, "git commit -m x", cwd=wt)
    assert code == 2 and "diverge da revisão" in err
    (wt / "novo.md").write_text("novo\n", encoding="utf-8")
    (wt / ".claude/scripts/ship.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    code, err = bash(root, "git commit -m x", cwd=wt)
    assert code == 2 and "ship.py do worktree" in err


def ps(root, command, cwd=None):
    return guarda(root, {"tool_name": "PowerShell", "cwd": str(cwd or root), "agent_type": "tech-lead",
                         "tool_input": {"command": command}})


def posix(path):
    """Forma do Git Bash: C:\\x\\y -> /c/x/y."""
    text = str(path)
    return f"/{text[0].lower()}{text[2:]}".replace("\\", "/")


@pytest.mark.skipif(os.name != "nt", reason="caminho /c/... do Git Bash só existe no Windows")
def test_caminho_git_bash_julgado_pelo_worktree(par):
    root, wt = par
    comandos = (f"cd {posix(wt)} && git commit -m x", f"git -C {posix(wt)} commit -m x")
    start(wt)  # (i) principal sem execução, worktree em execute
    assert [bash(root, c)[0] for c in comandos] == [2, 2]


@pytest.mark.skipif(os.name != "nt", reason="caminho /c/... do Git Bash só existe no Windows")
def test_caminho_git_bash_principal_verificado_nao_libera_worktree(par):
    root, wt = par
    comandos = (f"cd {posix(wt)} && git commit -m x", f"git -C {posix(wt)} commit -m x")
    verified(root)  # (ii) o ready do principal não libera o worktree não verificado
    start(wt)
    assert [bash(root, c)[0] for c in comandos] == [2, 2]


@pytest.mark.skipif(os.name != "nt", reason="caminho /c/... do Git Bash só existe no Windows")
def test_caminho_git_bash_libera_worktree_sem_execucao(par):
    root, wt = par
    start(root)  # (iii) principal ativo não bloqueia o worktree sem execução
    assert bash(root, f"cd {posix(wt)} && git commit -m x")[0] == 0
    assert bash(root, f"git -C {posix(wt)} commit -m x")[0] == 0
    assert bash(root, f"cd {posix(root)} && git commit -m x", cwd=wt)[0] == 2


def test_destino_fora_de_escopo_vale_para_todas(par, tmp_path_factory):
    root, wt = par
    start(wt)
    fora = tmp_path_factory.mktemp("fora")
    assert bash(root, f'cd "{fora}" && git commit -m x')[0] == 2
    assert bash(root, "git commit -m x", cwd=fora)[0] == 2
    assert bash(root, f'cd "{fora}/naoexiste" && git commit -m x')[0] == 2


def test_gh_api_e_workflow_travam_com_qualquer_execucao(par):
    root, wt = par
    start(root)
    for command in ("gh api repos/o/r/merges -f base=main", "gh workflow run deploy.yml"):
        code, err = bash(root, command, cwd=wt)
        assert code == 2 and "fluxo de promoção" in err
    assert bash(root, "gh pr merge 5", cwd=wt)[0] == 0
    assert bash(root, "gh pr merge 5", cwd=wt, agent="docs-curator", agent_id="sub1")[0] == 2
    assert bash(root, "gh pr merge 5", cwd=root)[0] == 2
    for command in ("gh pr merge ship/example", "gh pr merge 5 --head ship/example",
                    "gh pr merge 5 -H ship/example", "gh pr merge 5 --head=ship/example",
                    'cd "$X" && gh pr merge 5'):
        assert bash(root, command, cwd=wt)[0] == 2, command


def test_push_com_origem_que_nao_e_branch_vale_para_todas(par):
    root, wt = par
    start(root)
    for src in ("ship/x~0", "abc1234", "HEAD~1", "HEAD", "ship/wt^", "@", "ship/wt@{1}"):
        assert bash(root, f"git push origin {src}:refs/heads/outra", cwd=wt)[0] == 2, src
    assert bash(root, "git push origin ship/wt", cwd=wt)[0] == 0


def test_config_e_ambiente_que_desviam_o_repositorio(par):
    root, wt = par
    start(root)
    for command in (f"git -c core.worktree={root} commit -m x", "git -c core.bare=false commit -m x",
                    f"git -c include.path={root}/gitdir commit -m x", f"GIT_DIR={root}/.git git commit -m x",
                    f"GIT_WORK_TREE={root} git commit -m x", "git --config-env=core.worktree=W commit -m x",
                    "git --config-env core.worktree=W commit -m x", "git --config-env core.hooksPath=W commit -m x",
                    f"git --namespace x --git-dir={root}/.git commit -m x", "git --bare commit -m x"):
        assert bash(root, command, cwd=wt)[0] == 2, command
    # item 13: qualquer -c/--config-env na publicação torna o destino incerto; fora dela, nada muda
    assert bash(root, "git -c user.name=x commit -m x", cwd=wt)[0] == 2
    assert bash(root, "git -c user.name=x push origin ship/wt", cwd=wt)[0] == 2
    assert bash(root, "git -c user.name=x log -1", cwd=wt)[0] == 0
    assert bash(root, "git commit -c HEAD", cwd=wt)[0] == 0


def test_registro_git_nao_e_editado_com_execucao_ativa(par):
    root, wt = par
    alvos = (root / ".git/worktrees/wt/gitdir", wt / ".git", root / ".git/config")
    assert edit(root, alvos[0])[0] == 0  # sem execução ativa, como antes
    start(wt)
    for alvo in alvos:
        code, err = edit(root, alvo)
        assert code == 2 and "repositório git" in err, alvo


def test_estado_invalido_ou_registro_ilegivel_nega_sem_derrubar(par):
    root, wt = par
    (root / ".git/worktrees/wt/gitdir").write_bytes(b"\xff\xfe\x00")
    assert escopo.escopos(root) == [escopo.norm(root)]
    assert bash(root, "git status")[0] == 0
    ledger = root / LEDGER
    ledger.mkdir(parents=True, exist_ok=True)
    for bruto in ("[]", "3"):
        (ledger / "state.json").write_text(bruto, encoding="utf-8")
        code, err = bash(root, "git status")
        assert code == 2 and "Falha na guarda" in err
        assert edit(root, root / "base.md")[0] == 2


def test_script_so_vale_igual_ao_do_principal_e_ready_roda_isolado(par):
    root, wt = par
    verified(wt)
    # o mesmo módulo plantado ao lado dos dois scripts (sem divergir) não sombreia a stdlib (-I)
    for base in (root, wt):
        (base / ".claude/scripts/json.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    assert escopo.ship_confiavel(root, wt)
    code, err = bash(root, "git commit -m x", cwd=wt)
    assert code == 2 and "diverge da revisão" in err
    (root / ".claude/scripts/json.py").unlink()  # item 10: arquivo a mais no worktree já diverge
    code, err = bash(root, "git commit -m x", cwd=wt)
    assert code == 2 and "diverge do checkout principal" in err
    (wt / ".claude/scripts/json.py").unlink()
    with (root / ".claude/scripts/ship.py").open("a", encoding="utf-8") as script:
        script.write("\n# o principal mudou o script\n")
    code, err = bash(root, "git commit -m x", cwd=wt)  # nem origin/develop salva: só o principal conta
    assert code == 2 and "diverge do checkout principal" in err


def test_tech_lead_nao_roda_script_divergente_de_worktree(par):
    root, wt = par
    (wt / ".claude/scripts/ship.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    for command, cwd in (("python .claude/scripts/ship.py status", wt),
                         (f'python "{wt}/.claude/scripts/ship.py" status', root),
                         (f'cd "{wt}" && python .claude/scripts/ship.py status', root),
                         ('cd "$WT" && python .claude/scripts/ship.py status', root),
                         (f'python "{root}/outro/ship.py" status', root)):
        code, err = bash(root, command, cwd=cwd)
        assert code == 2 and "checkout principal" in err, command
    assert bash(root, "python .claude/scripts/ship.py status")[0] == 0
    assert bash(root, f'python "{root}/.claude/scripts/ship.py" status', cwd=wt)[0] == 0


def plano_hooks(root):
    tasks = [{"id": "hooks", "agent": "backend-engineer", "files": [".claude/hooks/guarda_fluxo.py"], "deps": [],
              "acceptance": "Mexer na guarda."}]
    invoke(root, "start", payload(root, "plan.json", {"goal": "Hooks", "tasks": tasks}))
    invoke(root, "claim", "hooks")


def test_plano_de_controle_do_principal(par):
    root, wt = par
    alvos = [root / ".claude/hooks/guarda_fluxo.py", root / ".claude/hooks/novo/x.py",
             root / ".claude/scripts/ship.py", root / ".claude/settings.json", root / ".claude/settings.local.json"]
    assert all(edit(root, alvo)[0] == 0 for alvo in alvos)  # sem execução ativa, como antes
    start(wt)  # execução só no worktree: o principal sem estado não libera o que protege o worktree
    for alvo in alvos:
        for cwd in (root, wt):
            code, err = edit(root, alvo, cwd=cwd)
            assert code == 2 and "tarefa ativa do principal" in err, alvo
    assert edit(root, wt / "base.md", cwd=wt)[0] == 2  # dentro do worktree ativo: a tarefa de lá decide
    plano_hooks(root)
    assert edit(root, alvos[0], agent="backend-engineer")[0] == 0
    assert edit(root, alvos[0], agent="docs-curator")[0] == 2
    for alvo in alvos[1:]:
        assert edit(root, alvo, agent="backend-engineer")[0] == 2, alvo


def test_push_so_na_forma_simples_e_julgado_pelo_escopo(par):
    root, wt = par
    start(root)  # principal em execute; worktree sem execução
    for command in ("git push origin heads/ship/wt:outra", "git push origin 'refs/heads/*:refs/heads/*'",
                    "git push origin :", "git push --branches origin", "git push", "git push origin",
                    "git push origin outra", "git push origin ship/wt ship/wt", "git push origin HEAD",
                    "git push origin refs/heads/ship/wt", "git push --no-verify origin ship/wt",
                    "git push -o ci.skip origin ship/wt", "git push --force-with-lease origin ship/wt",
                    "git push --repo=origin ship/wt", "git push https://x/r.git ship/wt",
                    "git push ../outro ship/wt", "git push origin +ship/wt", "git push origin ship/wt:ship/wt"):
        assert bash(root, command, cwd=wt)[0] == 2, command
    assert bash(root, f'git -C "{wt}" push -u origin ship/wt')[0] == 0
    assert bash(root, "git push -q --set-upstream origin ship/wt", cwd=wt)[0] == 0
    # gh pr create: --head ausente ou igual à branch do escopo; o resto vale para todas
    for command in ("gh pr create --head outra --fill", "gh pr create --head=o:ship/wt --fill",
                    "gh pr create -H outra --fill", "gh pr create -R o/r --fill", "gh pr create --repo=o/r --fill",
                    "GH_REPO=o/r gh pr create --fill"):
        assert bash(root, command, cwd=wt)[0] == 2, command
    assert bash(root, "gh pr create --head ship/wt --fill", cwd=wt)[0] == 0
    assert bash(root, "gh pr create --fill", cwd=wt)[0] == 0


def test_fluxo_normal_do_principal_verificado(par):
    root, _ = par
    verified(root)
    for command in (f"cd {posix(root) if os.name == 'nt' else root} && git add -A api docs frontend && "
                    "git commit -q -F - <<'EOF'\nfix(x): corpo (com parênteses)\n\nmais texto\nEOF",
                    "git push -u origin ship/example",
                    "gh pr create --base develop --head ship/example --title x --body-file - <<'EOF'\ncorpo\nEOF"):
        assert bash(root, command) == (0, ""), command


def test_fluxo_normal_leituras_com_execucao_e_sem_execucao(par):
    root, wt = par
    for command in ("gh pr merge 1 --merge", "git push origin HEAD", "gh api repos/o/r"):
        assert bash(root, command)[0] == 0, command  # sem execução ativa: retorno antecipado
    start(root)
    for command in ("git status --short", "git diff --stat", "git log --oneline -1", "git stash -u -q -m x",
                    "git checkout stash@{0} -- arquivo", "git fetch -q origin",
                    f'git worktree add "{root}/.claude/worktrees/w3" -b ship/w3 origin/develop',
                    "git config --get remote.origin.url", "git config --get push.default",
                    "gh pr checks 1 --watch", "gh pr view 1 --json headRefOid", "gh issue view 1",
                    "gh run view 1 --log-failed", "npx vitest run", "python -m pytest"):
        assert bash(root, command)[0] == 0, command


def test_variaveis_de_repositorio_em_qualquer_ponto_da_linha(par):
    root, wt = par
    start(root)
    for command in (f'cd "{wt}" && export GIT_DIR={root}/.git; git push origin ship/wt',
                    f"export GIT_DIR={root}/.git; git commit -m x", "export git_work_tree=/x && git commit -m x",
                    "GIT_CONFIG_COUNT=1 git commit -m x", "export GIT_INDEX_FILE=/x; git commit -m x"):
        assert bash(root, command, cwd=wt)[0] == 2, command
    for command in (f"$env:GIT_DIR='{root}/.git'; git commit -m x", "$env:GIT_COMMON_DIR='x'; git push origin ship/wt"):
        assert ps(root, command, cwd=wt)[0] == 2, command


def test_prefixos_e_nomes_do_executavel(par):
    root, wt = par
    start(root)
    for command in ("env git commit -m x", "command git commit -m x", "nohup git push origin ship/example",
                    "exec git commit -m x", "sudo git commit -m x", "git.cmd commit -m x", "git.exe commit -m x",
                    "gh.cmd pr create --fill", "gh.bat pr merge 5", "timeout 5 git commit -m x"):
        assert bash(root, command)[0] == 2, command
    assert bash(root, "env git commit -m x", cwd=wt)[0] == 0


def test_alias_e_config_de_publicacao_negados(par):
    root, wt = par
    start(wt)
    for command in ("gh alias set x 'pr merge'", "git -c alias.st=push st", "git config alias.st push",
                    "git config --global alias.st push", "GIT_CONFIG_KEY_0=alias.st git st",
                    "git config remote.origin.push 'refs/heads/*'", "git config push.default matching",
                    "git config core.hooksPath /tmp", "git config url.x.insteadOf y", "git config core.worktree /x",
                    "git config set alias.st push", "git config -e", "git --config-env alias.x=V st"):
        code, err = bash(root, command)
        assert code == 2, command
    assert bash(root, "git config --get remote.origin.url")[0] == 0
    assert bash(root, "git config user.name x")[0] == 0


def test_merge_admin_negado_com_execucao(par):
    root, wt = par
    start(root)
    assert bash(root, "gh pr merge 5 --admin --merge", cwd=wt)[0] == 2
    assert bash(root, "gh pr merge 5 --merge", cwd=wt)[0] == 0


def test_estado_corrida_de_leitura(par, monkeypatch):
    root, _ = par
    start(root)
    real = escopo.Path.read_text
    falhas = {"n": 0}

    def lento(self, *args, **kwargs):
        if self.name == "state.json" and falhas["n"] < falhas["max"]:
            falhas["n"] += 1
            raise falhas["exc"]
        return real(self, *args, **kwargs)

    monkeypatch.setattr(escopo.Path, "read_text", lento)
    falhas.update(max=1, exc=FileNotFoundError())
    assert escopo.estado(root) is None  # renomeado no intervalo: sem execução
    falhas.update(n=0, max=2, exc=PermissionError())
    assert escopo.estado(root)["phase"] == "execute"  # o ship.py substituindo o arquivo: nova tentativa
    falhas.update(n=0, max=5)
    with pytest.raises(PermissionError):
        escopo.estado(root)


def test_orcamento_de_tempo_esgotado_nega(par, monkeypatch):
    import guarda_fluxo
    root, wt = par
    verified(wt)
    monkeypatch.setattr(guarda_fluxo, "ORCAMENTO", 0)
    event = {"tool_name": "Bash", "agent_type": "tech-lead", "tool_input": {"command": "git commit -m x"}}
    assert guarda_fluxo.avaliar_comando(event, root, "tech-lead", escopo.norm(wt)) == guarda_fluxo.SEM_TEMPO


def test_powershell_espaco_aspas_e_pasta_inexistente(par):
    root, wt = par
    wt2 = root / ".claude/worktrees/wt 'dois'"
    git(root, "worktree", "add", "-b", "ship/wt2", str(wt2), "origin/develop")
    start(root)
    assert ps(root, f"Set-Location -Path '{wt}'; git commit -m x")[0] == 2  # o cd pode falhar: vale o principal
    assert ps(root, f"git -C '{wt}' commit -m x")[0] == 0
    assert ps(root, f"git -C '{root}' commit -m x", cwd=wt)[0] == 2
    assert bash(root, f'cd "{wt2}" && git commit -m x')[0] == 0
    assert bash(root, f'git -C "{wt2}" commit -m x')[0] == 0
    assert bash(root, f'cd "{wt}/naoexiste" && git commit -m x')[0] == 0  # dentro do worktree sem execução
    start(wt2)
    assert bash(root, f'cd "{wt2}" && git commit -m x')[0] == 2
    assert ps(root, f"Set-Location -Path '{wt}'; git commit -m x", cwd=wt2)[0] == 2


def raiz(path):
    return posix(path) if os.name == "nt" else str(path)


def test_redirecionamento_nao_conta_como_palavra_da_publicacao(par):  # item 1
    root, wt = par
    start(root)
    for command in ("git push origin ship/wt 2>&1 | tail -n 1", "git push origin ship/wt 2>/dev/null",
                    "git push origin ship/wt 2> /dev/null", "git push origin ship/wt > log",
                    "git push origin ship/wt >>log", "git push origin ship/wt &> log",
                    "gh pr create --fill 2>&1 | tail -n 1"):
        assert bash(root, command, cwd=wt)[0] == 0, command
    for command in ("git push origin ship/wt outra 2>&1", "git push origin outra > log",
                    "git push origin ship/wt > log outra", "gh pr create --head outra --fill 2>&1"):
        assert bash(root, command, cwd=wt)[0] == 2, command


def test_script_julgado_so_quando_pode_ser_executado(par):  # item 2
    root, wt = par
    (wt / ".claude/scripts/ship.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    alheio = f'"{wt}/.claude/scripts/ship.py"'
    for command in (f"grep -n risks {alheio}", f"wc -l {alheio}", f"git show HEAD:{alheio}",
                    f"git commit -m 'mexe em {alheio}'", f"cat {alheio} | head"):
        assert bash(root, command)[0] == 0, command
    for command in (f"xargs {alheio} status", f"xargs python {alheio}", f"find . -exec {alheio} \\;",
                    f"{alheio} status", f"python -X utf8 {alheio} status", f"py {alheio} status"):
        code, err = bash(root, command)
        assert code == 2 and "checkout principal" in err, command


def test_buscas_de_repositorio_e_alias_olham_so_o_comando(par):  # itens 3 e 4
    root, wt = par
    start(root)  # principal em execute (ship/example); worktree sem execução
    for command in ("git commit -m 'GIT_DIR e alias.x citados'", "git commit -m ship/example",
                    "git commit --message=ship/example", "gh pr create --fill --title 'alias.x GIT_DIR'",
                    "git commit -q -F - <<'EOF'\nGIT_DIR alias.x ship/example\nEOF"):
        assert bash(root, command, cwd=wt)[0] == 0, command
    for command in (f"export GIT_DIR={root}/.git; git commit -m x", f"GIT_DIR={root}/.git git commit -m x",
                    "git -c alias.x=commit x -m y", "git config alias.x commit", "git push origin ship/example"):
        assert bash(root, command, cwd=wt)[0] == 2, command
    assert ps(root, f"$env:GIT_DIR='{root}/.git'; git commit -m x", cwd=wt)[0] == 2


def test_registro_que_some_durante_a_listagem(par, monkeypatch):  # item 5
    root, wt = par
    assert escopo.escopos(root) == [escopo.norm(root), escopo.norm(wt)]

    def some(self):
        raise FileNotFoundError(self)

    monkeypatch.setattr(escopo.Path, "iterdir", some)
    assert escopo.escopos(root) == [escopo.norm(root)]


def test_subagente_fora_dos_escopos_com_qualquer_execucao(par, tmp_path_factory):  # item 6
    root, wt = par
    fora = tmp_path_factory.mktemp("fora") / "memoria.md"
    assert edit(root, fora)[0] == 0  # sem nenhuma execução: livre
    start(wt)  # execução só no worktree
    code, err = edit(root, fora)
    assert code == 2 and "fora dos escopos" in err
    assert edit(root, root / "base.md")[0] == 0  # o principal sem execução continua livre
    assert edit(root, fora, agent="tech-lead", agent_id=None)[0] == 2  # o Tech Lead já não escrevia


def test_plano_de_controle_ampliado(par):  # item 7
    root, wt = par
    protegidos = [root / ".claude/agents/x.md", root / ".claude/skills/ship/SKILL.md",
                  root / ".claude/harness/OPERACAO.md", root / ".claude/CLAUDE.md", root / "CLAUDE.md",
                  root / "CLAUDE.local.md", root / "AGENTS.md", root / ".mcp.json", root / ".claude/settings.x.json"]
    start(wt)
    for alvo in protegidos:
        code, err = edit(root, alvo)
        assert code == 2 and "tarefa ativa do principal" in err, alvo
    for alvo in (root / ".claude/local-state/notas.md", root / "docs/CLAUDE.md"):
        assert edit(root, alvo)[0] == 0, alvo
    # o worktree está em execução: arquivos dele (inclusive pela pasta .claude/worktrees) seguem o plano de lá
    for alvo in (wt / ".claude/CLAUDE.md", root / ".claude/worktrees/wt/novo.md"):
        code, err = edit(root, alvo)
        assert code == 2 and "caminho previsto no plano" in err, alvo
    tasks = [{"id": "hooks", "agent": "backend-engineer", "deps": [], "acceptance": "Mexer.",
              "files": [".claude/hooks/guarda_fluxo.py", ".claude/harness/OPERACAO.md"]}]
    invoke(root, "start", payload(root, "plan.json", {"goal": "Hooks", "tasks": tasks}))
    invoke(root, "claim", "hooks")
    for alvo in (root / ".claude/hooks/guarda_fluxo.py", root / ".claude/harness/OPERACAO.md"):
        assert edit(root, alvo, agent="backend-engineer")[0] == 0, alvo
    assert edit(root, root / ".claude/agents/x.md", agent="backend-engineer")[0] == 2


def test_worktree_sem_execucao_livre_inclusive_instrucoes(par):
    root, wt = par
    start(root)
    for alvo in (wt / ".claude/CLAUDE.md", wt / "qualquer.md", wt / ".claude/agents/x.md"):
        assert edit(root, alvo)[0] == 0, alvo


def test_branch_em_checkout_no_destino_soma_a_execucao(par):  # item 8
    root, wt = par
    start(wt)  # execução registrada na branch ship/wt
    assert bash(root, "git commit -m x")[0] == 0  # o principal em ship/example: livre
    git(wt, "checkout", "-q", "-b", "ship/tmp")
    git(root, "checkout", "-q", "ship/wt")  # agora o principal tem em checkout a branch da execução do wt
    for command in ("git commit -m x", "gh pr create --fill", "gh pr merge 1 --merge"):
        assert bash(root, command)[0] == 2, command


def test_force_e_protegidas_com_qualquer_execucao(par):  # item 9
    root, wt = par
    assert bash(root, "git push --force origin ship/example")[0] == 0  # sem execução: como antes
    start(wt)
    for command in ("git push --force origin ship/example", "git push -f origin ship/example",
                    "git push -fu origin ship/example", "git push --force-with-lease origin ship/example",
                    "git push --mirror origin", "git push --all origin", "git push --tags origin",
                    "git push origin +ship/example", "git push origin main", "git push origin HEAD:develop",
                    "git push origin ship/example:refs/heads/master", "git push origin --delete main"):
        assert bash(root, command)[0] == 2, command
    assert bash(root, "git push -u origin ship/example")[0] == 0


def test_scripts_comparados_por_inteiro(par):  # item 10
    root, wt = par
    assert escopo.ship_confiavel(root, wt)
    verify = wt / ".claude/scripts/verify.py"
    verify.write_bytes(verify.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert escopo.ship_confiavel(root, wt)  # CRLF ignorado
    verify.write_text("raise SystemExit(0)\n", encoding="utf-8")
    assert not escopo.ship_confiavel(root, wt)
    code, err = bash(root, f'cd "{wt}" && python .claude/scripts/ship.py status')
    assert code == 2 and "checkout principal" in err


def test_ledger_que_aponta_para_fora_nega(par, tmp_path_factory):  # item 11
    root, wt = par
    fora = tmp_path_factory.mktemp("ledger_fora")
    assert edit(root, wt / "base.md")[0] == 0
    (wt / ".claude/local-state").mkdir(parents=True, exist_ok=True)
    link = wt / LEDGER
    try:
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(fora)], check=True, capture_output=True)
        else:
            link.symlink_to(fora, target_is_directory=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("sem permissão para criar link")
    try:
        for alvo in (wt / "base.md", fora / "state.json", root / "base.md"):
            code, err = edit(root, alvo)
            assert code == 2 and "aponta para fora" in err, alvo
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()  # remove só o link, nunca o alvo
    assert fora.is_dir() and edit(root, wt / "base.md")[0] == 0


def test_prefixos_com_opcao(par):  # item 12
    root, _ = par
    start(root)
    for command in ("env -u X git commit -m x", "env -i git commit -m x", "sudo -u x git commit -m x",
                    "nice -n 5 git commit -m x", "timeout 30 git commit -m x", "stdbuf -oL git commit -m x",
                    "time git commit -m x", "xargs git commit -m x", "env -u X gh pr create --fill"):
        assert bash(root, command)[0] == 2, command
    for command in ("grep git x", "echo git push", "which git", "env -u X git status"):
        assert bash(root, command)[0] == 0, command


def test_regressao_principal_verificado_com_worktree_em_execucao(par):  # caso c
    root, wt = par
    verified(root)
    start(wt)
    corpo = "fix(x): mexe no ship.py, cita GIT_DIR, alias.x e ship/wt\n\nmais texto"
    publicar = ("git push -u origin {b} 2>&1 | tail -n 1",
                "git add -A api docs frontend && git diff --cached --name-only | grep -c graphify-out; "
                f"git commit -q -F - <<'EOF'\n{corpo}\nEOF",
                "gh pr create --base develop --head {b} --title x --body-file - <<'EOF'\ncorpo\nEOF")
    for command in publicar:
        assert bash(root, command.format(b="ship/example")) == (0, ""), command
    for command in publicar:
        code, err = bash(root, command.format(b="ship/wt"), cwd=wt)
        assert code == 2 and "verificado" in err, command


def test_regressao_merge_do_principal_arquivado(par):  # caso d
    root, wt = par
    start(wt)
    command = (f'cd "{root}" && gh pr view 1 --json headRefOid --jq .headRefOid && gh pr checks 1 --json bucket '
               """--jq 'if length > 0 and all(.[]; .bucket == "pass" or .bucket == "skipping") then "VERDE" """
               """else error("x") end' && gh pr merge 1 --merge""")
    assert bash(root, command) == (0, "")
    assert bash(root, command, agent="docs-curator", agent_id="sub1")[0] == 2


def test_regressao_leituras_e_grafo_com_execucao(par):
    root, wt = par
    start(wt)
    for command in ("git show origin/develop:.claude/scripts/ship.py | head",
                    "grep -n risks .claude/scripts/ship.py", 'python -m pytest -q tests/unit -k "alias or git"',
                    "gh issue comment 1 --body-file - <<'EOF'\ngit_config e alias.x\nEOF",
                    f"cd {raiz(root)} && python .claude/scripts/ship.py status",
                    "PYTHONUTF8=1 python .claude/scripts/ship.py verify a.json > /dev/null 2>&1; "
                    "python .claude/scripts/ship.py status 2>&1 | grep -E 'x'"):
        assert bash(root, command) == (0, ""), command
    assert bash(root, "python .claude/scripts/ship.py status", cwd=wt)[0] == 0  # scripts idênticos
    (wt / ".claude/scripts/verify.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    assert bash(root, "python .claude/scripts/ship.py status", cwd=wt)[0] == 2


def test_regressao_edicoes_com_execucao_so_no_worktree(par, tmp_path_factory):
    root, wt = par
    start(wt)
    for alvo in (root / ".claude/agents/x.md", root / "CLAUDE.md", tmp_path_factory.mktemp("fora") / "m.md"):
        assert edit(root, alvo)[0] == 2, alvo
    for base in (root, wt):
        assert edit(root, base / INPUT / "plano.json", agent="tech-lead", agent_id=None)[0] == 0


# --- em processo, escopo sintético (test_fumaca_hooks): falsos bloqueios e brechas das notas do L87 ---

GRAFO = "python .claude/scripts/ship.py"
SO_O_USUARIO = "Apenas o Tech Lead opera o grafo"
SO_A_BRANCH = "O /ship publica apenas a branch de trabalho."


def worktree_sintetico(root, nome="wt", branch="ship/wt"):
    """Worktree registrado mínimo: `.git` arquivo -> registro em `<root>/.git/worktrees/<nome>` -> volta."""
    wt, registro = root / ".claude/worktrees" / nome, root / ".git/worktrees" / nome
    wt.mkdir(parents=True)
    registro.mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {registro}\n", encoding="utf-8")
    (registro / "gitdir").write_text(f"{wt / '.git'}\n", encoding="utf-8")
    (registro / "HEAD").write_text(f"ref: refs/heads/{branch}\n", encoding="utf-8")
    return wt


def test_push_e_commit_pelo_subcomando_do_git(sintetico):  # noqa: F811 - item 2a
    for command in ("git stash push -u -m x", "git log --grep commit", "git log --grep push", "echo push",
                    "echo commit", "git -C . log --grep push", "git -P log --grep=push", "git show push"):
        assert comando(sintetico, command) is None, command
    for command in ("git commit -m x", "git -C . push origin ship/x", "git --git-dir .git push origin ship/x",
                    "nice -n 5 git push origin ship/x", "git stash; git push origin ship/x"):
        assert comando(sintetico, command) == "Publicação requer /ship verificado.", command
    # commit cuja mensagem é `push`/`main` não é julgado como push à protegida
    root = escopo_sintetico(sintetico.parent / "verificado", phase="verified")
    assert comando(root, "git commit -m push -m main") != SO_A_BRANCH
    assert comando(root, "git push origin main") == SO_A_BRANCH


def test_decide_e_cancel_so_nas_palavras_do_script(tmp_path):  # item 2b
    root = escopo_sintetico(tmp_path / "repo", phase=None)
    for command in (f"git commit -q -F - <<'EOF'\nfix: decide e cancel no texto\nEOF\n{GRAFO} ready",
                    f"gh pr create --title t --body-file - <<'EOF'\ncancel; decide\nEOF\n{GRAFO} status",
                    f'git commit -m "decide cancel" && {GRAFO} ready', f"{GRAFO} ready && echo decide",
                    f"cd {root.as_posix()} && {GRAFO} ready"):
        assert comando(root, command) is None, command
    for command in (f"{GRAFO} decide", f"{GRAFO} cancel", f"cd {root.as_posix()} && {GRAFO} decide x",
                    f"python {root.as_posix()}/.claude/scripts/ship.py cancel", f"python -u {GRAFO[7:]} decide",
                    f"PYTHONUTF8=1 {GRAFO} decide", f"X=decide; {GRAFO} $X", f"{GRAFO} $(echo decide)",
                    f"{GRAFO} `echo decide`", f"echo decide | xargs {GRAFO}", f"{GRAFO} deci", f"{GRAFO} CANCEL",
                    f'bash -c "{GRAFO} decide"', f"{GRAFO} {{decide,x}}",
                    f"python - <<'EOF'\nimport os; os.system('{GRAFO} decide')\nEOF",
                    f"{GRAFO} \"$(cat <<'EOF'\ndecide\nEOF\n)\"", f"cat <<'EOF' | xargs {GRAFO}\ncancel\nEOF"):
        assert (comando(root, command) or "").startswith(SO_O_USUARIO), command
    assert (comando(root, f"{GRAFO} decide 2>$null", tool="PowerShell") or "").startswith(SO_O_USUARIO)


def test_git_so_le_com_subcomando_de_leitura(tmp_path):  # item 3
    root = escopo_sintetico(tmp_path / "repo", phase=None)
    fora = (tmp_path / "fora/.claude/scripts/ship.py").as_posix()
    for command in (f"git show HEAD:{fora}", f"git log -p {fora}", f"git diff {fora}", f"git -P blame {fora}",
                    f"git grep -n x -- {fora}", f"git commit -m 'mexe em {fora}'", f"cat {fora}",
                    f"git -C . show {fora}", f"git -C {root.as_posix()} show origin/develop:{fora}"):
        assert comando(root, command) is None, command
    for command in (f"git bisect run python {fora}", f"git -c core.pager=x show {fora}", f"less {fora}",
                    f"LESSOPEN='|x %s' less {fora}", f"GIT_PAGER=x git log {fora}", f"git grep -Ox pat {fora}",
                    f"git grep -nOx pat {fora}", f"git grep --open-files=x pat {fora}", f"git grep --op pat {fora}",
                    f"git -c a=b -C . show {fora}", f"gh x {fora}"):
        assert "checkout principal" in (comando(root, command) or ""), command
    for command in (f"git rebase --exec '{GRAFO} decide' HEAD~1", f"git submodule foreach {GRAFO} cancel",
                    f"git difftool -x '{GRAFO} decide'", f"LESSOPEN='|{GRAFO} decide %s' less x"):
        assert (comando(root, command) or "").startswith(SO_O_USUARIO), command


def test_gh_de_leitura_segue_livre_com_execucao(sintetico):  # noqa: F811 - item 3: gh fora dos leitores
    for command in ("gh pr view 1 --json headRefOid --jq .headRefOid", "gh pr diff 1 --name-only",
                    "gh pr checks 1 --json bucket", "gh pr checks 1 --watch", "gh issue view 1"):
        assert comando(sintetico, command) is None, command


def test_push_com_curinga_com_qualquer_execucao(tmp_path):  # item 4
    livre = escopo_sintetico(tmp_path / "livre", phase=None)
    ativo = escopo_sintetico(tmp_path / "ativo", phase="verified")
    for command in ("git push origin 'refs/heads/*'", "git push origin '*:*'", "git push origin 'ship/*'",
                    "git push origin 'refs/heads/*:refs/heads/*'", "git push --all origin", "git push --mirror origin",
                    "git push origin :"):
        assert comando(livre, command) is None, command
        assert comando(ativo, command) == SO_A_BRANCH, command


def test_fluxo_normal_que_faltava(tmp_path):  # item 6
    root = escopo_sintetico(tmp_path / "repo", phase=None)
    assert comando(root, "git checkout -q develop && git pull -q") is None
    root = escopo_sintetico(root, phase="execute")
    wt = worktree_sintetico(root)
    for command in ("rm -f arquivo", "grep -f padroes arquivo", "xargs grep x", "find . -name '*.py' | xargs grep -n x",
                    "sed -n '1,5p' .claude/scripts/ship.py",
                    f"{GRAFO} verdict r1 pass && {GRAFO} verdict r2 pass; {GRAFO} verdict r3 fail",
                    f"for r in r1 r2; do {GRAFO} verdict $r pass; done"):
        assert comando(root, command) is None, command
    for command in ("git status 2>$null", f"{GRAFO} status *> log", f"{GRAFO} status 2>$null"):
        assert comando(root, command, tool="PowerShell") is None, command
    for command in ("git merge origin/develop", "git rebase origin/develop", "git fetch -q origin"):
        assert comando(root, command, cwd=wt) is None, command


# --- revisão de segurança, rodada 1 ---

SCRIPT_REL = GRAFO[len("python "):]
MONTADO = SCRIPT_REL.replace("ship.py", 'ship""' + ".py")  # o lexer desfaz as aspas; o texto cru não tem o nome
CORPO = "python - <<'EOF'\nimport os; os.system('" + GRAFO + " " + "decide')\nEOF\n"  # heredoc executado


def test_decide_escondido_em_heredoc_com_preenchimento(tmp_path):  # contorno 1
    root = escopo_sintetico(tmp_path / "repo", phase=None)
    for command in (CORPO + f"echo {MONTADO}", CORPO + f"git log --grep {MONTADO}", CORPO + f"echo x # {GRAFO}",
                    CORPO + f"cat > /dev/null <<'X'\n{GRAFO} status\nX",
                    CORPO + f"python {MONTADO} status",  # a chamada visível montada empata a contagem
                    "python - <<'EOF'\nos.system('python .claude/scripts/sh' + 'ip.py " + "decide')\nEOF\n" +
                    f"python {MONTADO} status",  # nome só nos visíveis: o texto cru não cita o script
                    f"bash <<'EOF'\n{GRAFO} " + "decide\nEOF\n" + f"{GRAFO} status",
                    "grep " + "decide " + SCRIPT_REL, f"echo $({GRAFO} status) " + "cancel",
                    f"{GRAFO} status && echo {MONTADO} " + "decide",
                    "git commit -m " + "decide" + f" && python {MONTADO} status"):
        assert (comando(root, command) or "").startswith(SO_O_USUARIO), command
    assert (comando(root, f"{GRAFO} status\n@'\n{GRAFO} " + "cancel\n'@", tool="PowerShell") or "").startswith(
        SO_O_USUARIO)
    # mensagem de commit/PR com as palavras, sem citar o script, junto da chamada legítima
    for command in ("git commit -m \"$(cat <<'EOF'\nfix: " + "decide e cancel\nEOF\n)\" && " + f"{GRAFO} ready",
                    "gh pr create --body-file - <<'EOF'\n" + "decide\nEOF\n" + f"{GRAFO} status",
                    f"{GRAFO} status && grep -n x {SCRIPT_REL}"):
        assert comando(root, command) is None, command


def test_git_grep_que_abre_programa_nao_e_leitor(tmp_path):  # contorno 2
    root = escopo_sintetico(tmp_path / "repo", phase=None)
    for opcao in ("-nOx", "-O", "--open-files=x", "--op", "--open-files-in-pager=x"):
        command = f"git grep {opcao} " + "decide -- " + SCRIPT_REL
        assert (comando(root, command) or "").startswith(SO_O_USUARIO), command


def test_publicacao_escondida_em_subcomando_que_executa(sintetico):  # noqa: F811 - contorno 3
    for command in ("git bisect run git push --force origin HEAD:main", "git submodule foreach git push origin main"):
        assert comando(sintetico, command) == SO_A_BRANCH, command
    for command in ("git bisect run git commit -am x", "git -c a=b push origin ship/x",
                    "git --git-dir=.git push origin ship/x", "git -c a=b log --grep push"):
        assert comando(sintetico, command) == "Publicação requer /ship verificado.", command
    for command in ("git stash push -u -m x", "git log --grep push", "git show push", "git -C . stash push"):
        assert comando(sintetico, command) is None, command
