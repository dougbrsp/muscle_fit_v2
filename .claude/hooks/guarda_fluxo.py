"""Proteções operacionais do grafo para chamadas visíveis ao Claude Code.

Cada worktree registrado do checkout principal é um escopo com o próprio estado do /ship
(`<escopo>/.claude/local-state/ship`). Comando cujo destino não cai em nenhum escopo vale para todas
as execuções ativas; edição fora de qualquer escopo é julgada pelo principal.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from escopo import SCRIPT, SHIP, SHIP_INPUT, branch_atual, escopo, escopos, estado, norm, ship_confiavel
from guarda_comandos import _ATRIBUICAO, _exe, _limpa, _para_caminho_local, segmentos

REVIEWERS = {"code-reviewer", "guardiao-motores", "revisor-impacto-producao", "security-reviewer"}
CHDIR = {"cd", "pushd", "chdir", "set-location", "sl", "push-location"}
NAO_LITERAL = re.compile(r"[$~%`*?{}()]")
DESVIA_REPO = re.compile(r"worktree|gitdir|core\.bare|alias|hookspath|include", re.IGNORECASE)
# variável que muda o repositório, o índice, a config ou o repo do gh em QUALQUER ponto da linha
REPO_AMBIENTE = re.compile(r"git_(dir|work_tree|common_dir|index_file|namespace|config|object_directory)|gh_repo",
                           re.IGNORECASE)
CONFIG_SENSIVEL = re.compile(r"alias\.|remote\.\S*(push|mirror)|push\.|core\.(worktree|hookspath|bare)|"
                             r"url\.\S*insteadof|include|gitdir", re.IGNORECASE)
CONFIG_LEITURA = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list"}
GIT_GLOBAIS_SEGURAS = {"--no-pager", "-P", "-p", "--paginate", "--no-optional-locks", "--no-replace-objects",
                       "--literal-pathspecs", "--no-advice"}
# única forma de push julgada pelo próprio escopo: `git push [opções daqui] <remoto> <branch do escopo>`;
# sem --no-verify: o projeto tem pre-push (.git/hooks/pre-push)
PUSH_OPCOES = {"-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose"}
REMOTO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
PROMOCAO = "Use o fluxo de promoção separado e com autorização."
CONFIG_MSG = "Alias e configuração de publicação do git não mudam com /ship ativo."
SCRIPT_ALHEIO = "Execute apenas o ship.py do checkout principal (ou de worktree com o script idêntico ao dele)."
ORCAMENTO = 24  # segundos para todas as chamadas externas; o hook tem 30 (.claude/settings.json)
SEM_TEMPO = "A conferência da publicação excedeu o tempo; tente de novo."
REDIRECAO = re.compile(r"(\d+|&|\*)?(>>?|<)&?(.*)")
MENSAGEM = {"-m", "--message", "--title", "-t", "--body", "-b", "--notes"}
PREFIXOS = {"env", "sudo", "doas", "nice", "ionice", "timeout", "nohup", "command", "exec", "stdbuf", "time",
            "xargs", "watch", "unbuffer"}
# comandos que só leem ou citam arquivos: um `ship.py` nos argumentos deles não é executado
# (o git só com subcomando de leitura, em _leitor; gh e less saíram: extensões, LESSOPEN e pager executam)
LEITORES = {"grep", "egrep", "fgrep", "rg", "findstr", "select-string", "cat", "type", "get-content",
            "gc", "head", "tail", "wc", "more", "diff", "ls", "dir", "echo", "printf", "write-output",
            "stat", "file", "md5sum", "sha256sum", "get-filehash"}
GIT_LEITURA = {"show", "diff", "log", "blame", "grep", "cat-file", "ls-files", "status", "rev-parse"}
# subcomandos do grafo que só o usuário aciona (confirmados na conversa)
DO_USUARIO = re.compile(r"\b(decide|cancel)\b")
INTERPRETES = {"python", "python3", "py", "ship.py"}
# valor que só existe ao rodar: variável, substituição, splat do PowerShell, glob, til
ARG_DINAMICO = re.compile(r"[$`@*?\[~]")
SEP_DINAMICO = {"|", "$(", "(", "{"}  # depois do segmento: o argumento continua num subcomando ou expansão
FORCA = {"--force", "-f", "--mirror", "--all", "--tags"}
PROTEGIDAS = {"main", "master", "develop"}
CONTROLE_PASTAS = ("hooks", "scripts", "agents", "skills", "harness")
CONTROLE_ARQUIVOS = (".claude/CLAUDE.md", "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".mcp.json")
LEDGER_FORA = "O estado do /ship de um escopo aponta para fora dele; desfaça o link antes de editar."


def _destinos(bases, target):
    """Diretórios resultantes de `target` a partir de cada base; None se não for literal."""
    if not target or target.startswith("-") or NAO_LITERAL.search(target):
        return None
    target = _para_caminho_local(target)  # /c/... do Git Bash vira C:/...
    return {norm(base / target) for base in bases}


def _git(words, bases):
    """Opções globais do git: (diretórios após os `-C`, ou None se a linha desvia o repositório; índice do
    subcomando). Opção global fora da lista segura torna o destino incerto."""
    dirs, i = set(bases), 1
    while i < len(words) and words[i].startswith("-"):
        word = words[i]
        if word in {"-C", "-c", "--config-env"}:  # opções de duas palavras
            if i + 1 >= len(words):
                return None, len(words)
            value = words[i + 1]
            if word == "-C":
                dirs = None if dirs is None else _destinos(dirs, value)
            elif DESVIA_REPO.search(value):
                dirs = None
            i += 2
            continue
        if word not in GIT_GLOBAIS_SEGURAS and not (word.startswith("--config-env=") and
                                                    not DESVIA_REPO.search(word)):
            dirs = None
        i += 1
    return dirs, i


def _config_perigosa(args):
    """`git config` que escreve chave de publicação, alias ou repositório (o .git/config é compartilhado)."""
    if any(word in {"-e", "--edit", "edit"} for word in args):
        return True
    if not any(CONFIG_SENSIVEL.search(word) for word in args):
        return False
    leitura = (args[:1] in (["get"], ["list"])) or (
        args[:1] not in (["set"], ["unset"], ["rename-section"], ["remove-section"]) and
        any(word in CONFIG_LEITURA for word in args))
    return not leitura


def _push_do_escopo(words, sub, scope):
    """O push é exatamente `push [opções inofensivas] <remoto> <branch em checkout no escopo>`."""
    if words[sub:sub + 1] != ["push"]:
        return False
    args = words[sub + 1:]
    opts = [word for word in args if word.startswith("-")]
    pos = [word for word in args if not word.startswith("-")]
    return (all(opt in PUSH_OPCOES for opt in opts) and len(pos) == 2 and bool(REMOTO.fullmatch(pos[0])) and
            bool(BRANCH.fullmatch(pos[1])) and pos[1].casefold() != "head" and
            not pos[1].startswith(("refs/", "heads/")) and pos[1] == branch_atual(scope))


def _pr_do_escopo(words, scope):
    """`gh pr create` sem `--repo` e com `--head` ausente (branch do diretório) ou igual à do escopo."""
    head = None
    for i, word in enumerate(words):
        if word.startswith(("-R", "--repo")):
            return False
        if word in {"-H", "--head"}:
            head = words[i + 1] if i + 1 < len(words) else ""
        elif word.startswith("--head="):
            head = word.split("=", 1)[1]
        elif word.startswith("-H"):
            head = word[2:]
    return head is None or head == branch_atual(scope)


def _sem_redirecao(words):
    """Tira os redirecionamentos do FIM do segmento (`2>&1`, `2>/dev/null`, `> log`, `>> log`, `*>&1`).

    Só do fim: `git push origin x > y z` continua com `z` posicional. shortcut: o lexer não diz se `>` veio
    entre aspas; um `">" x` final citado some daqui, mas o git recusa o refspec `>` e as branches continuam
    julgadas pelas palavras completas.
    """
    words = list(words)
    while words:
        if (match := REDIRECAO.fullmatch(words[-1])) and match.group(3):
            words.pop()
        elif len(words) >= 2 and (match := REDIRECAO.fullmatch(words[-2])) and not match.group(3):
            del words[-2:]  # operador sozinho: o operando é a palavra seguinte
        else:
            return words
    return words


def _sem_mensagem(words):
    """Palavras de um segmento do git/gh sem o valor de -m/--title/--body/... (texto, não comando)."""
    cleaned = _limpa(words)
    if not cleaned or _exe(cleaned[0]) not in {"git", "gh"}:  # em dúvida, é comando
        return list(words)
    out, skip = [], False
    for word in words:
        if skip:
            skip = False
        elif word in MENSAGEM:
            skip = True
            out.append(word)
        elif not (word.startswith("--") and word.split("=", 1)[0] in MENSAGEM and "=" in word):
            out.append(word)
    return out


def _leitor(raw):
    """O segmento só lê ou cita arquivos. Variável na frente (GIT_PAGER, LESSOPEN...), opção global do git fora
    da lista segura e de `-C <dir>` (-c, --exec-path) ou subcomando do git que não é de leitura (bisect run, rebase --exec,
    submodule foreach, difftool -x) podem executar; `git grep -O` abre um programa."""
    if not raw or _ATRIBUICAO.match(raw[0]):
        return False
    if _exe(raw[0]) != "git":
        return _exe(raw[0]) in LEITORES
    i = 1
    while i < len(raw):
        if raw[i] in GIT_GLOBAIS_SEGURAS:
            i += 1
        elif raw[i] == "-C" and i + 1 < len(raw):  # só muda o diretório; `-c` (pager, alias, driver) não
            i += 2
        else:
            break
    # `git grep -O`/`--open-files-in-pager` abre um programa: opção curta agrupada (`-nO`) e prefixo (`--op`)
    return (i < len(raw) and raw[i] in GIT_LEITURA and not any(
        (word.startswith("-") and not word.startswith("--") and "O" in word) or word.startswith("--op")
        for word in raw[i + 1:]))


def _scripts_executados(raw):
    """Palavras `ship.py` que o segmento pode executar: todas, salvo quando o comando só lê ou cita arquivos
    (_leitor) ou estão no texto de -m/--title/--body. Assim `git show ref:...ship.py`, `grep x ship.py` e
    `git commit -m '... ship.py'` não são julgados, mas `python`, `xargs`, `find -exec`, `git bisect run` e o
    próprio script continuam."""
    if _leitor(raw):
        return []
    return [word for word in _sem_mensagem(_limpa(raw)) if _exe(word) == "ship.py"]


def _decide_ou_cancel(command, powershell):
    """A linha pode acionar `decide`/`cancel` do grafo.

    Só olha as palavras dos segmentos que executam o script quando TODA menção a `ship.py` no texto cru é
    uma chamada simples e literal (interpretador ou o próprio script como comando, argumentos literais, fora
    de pipe e de substituição): aí corpo de heredoc e mensagem de commit/PR em outros segmentos não contam.
    Qualquer outra menção (leitor, heredoc, here-string, comentário, substituição, nome montado por aspas)
    julga o texto cru da linha, como antes."""
    lower = command.casefold()
    cru = bool(DO_USUARIO.search(lower))
    if "\x00" in command:  # a marca abaixo usa NUL: texto com NUL poderia forjá-la
        return cru
    total = lower.count("ship.py")
    # cada ocorrência no texto cru ganha uma marca; a que o lexer não mostrar estava escondida
    marcas = iter(range(total))
    segs = segmentos(re.sub(r"ship\.py", lambda _: f"ship.py\x00{next(marcas)}\x00", lower), powershell)
    vistas = []
    for index, (raw, sep) in enumerate(segs):
        texto = " ".join(raw)
        if "ship.py" not in texto:
            continue
        marcadas = re.findall(r"ship\.py\x00(\d+)\x00", texto)
        vistas += marcadas
        raw = [re.sub(r"\x00\d+\x00", "", word) for word in raw]
        if " ".join(raw).count("ship.py") != len(marcadas):  # nome montado pelo lexer (`ship"".py`)
            return cru
        words = _limpa(raw)
        simples = (bool(words) and _exe(words[0]) in INTERPRETES and sep not in SEP_DINAMICO and sep != ")" and
                   (index == 0 or segs[index - 1][1] != "|") and not any(ARG_DINAMICO.search(w) for w in raw))
        if not simples:
            return cru
        folded = [word.casefold() for word in words]
        # abreviação (`deci`, `canc`): o argparse de alguma versão poderia aceitar prefixo de subcomando
        if DO_USUARIO.search(" ".join(folded)) or any(
                len(word) >= 3 and ("decide".startswith(word) or "cancel".startswith(word)) for word in folded):
            return True
    if sorted(vistas, key=int) != [str(n) for n in range(total)]:  # menção escondida (heredoc, comentário...)
        return cru
    return False


def _subcomandos_git(words, sub):
    """Palavras que podem ser o subcomando do git. Só isenta o resto da linha quando o subcomando é de leitura
    ou `stash` e as opções globais antes dele são as seguras ou `-C` (`git stash push`, `git log --grep push`).
    Fora disso (`bisect run git push`, `submodule foreach git push`, `-c`, `--git-dir`) qualquer palavra fora
    do texto de -m/--title/--body conta, como antes."""
    if (words[sub:sub + 1] and (words[sub] in GIT_LEITURA or words[sub] == "stash") and
            all(word in GIT_GLOBAIS_SEGURAS or word == "-C" for word in words[1:sub] if word.startswith("-"))):
        return {words[sub]}
    return set(_sem_mensagem(words)[1:])


def _script_confiavel(root, bases, words):
    """Todo `ship.py` executado no segmento é o SCRIPT de um escopo com os scripts idênticos aos do principal."""
    for word in words:
        files = _destinos(bases, word)
        if files is None:
            return False
        for file in files:
            scope = escopo(root, file)
            if scope is None or file != norm(scope / SCRIPT) or not ship_confiavel(root, scope):
                return False
    return True


def _branches(words):
    names = set()
    for word in _sem_mensagem(words)[1:]:
        for part in re.split(r"[:=]", word.lstrip("+")):  # refspec e `--head=<branch>`
            names.add(part.removeprefix("refs/heads/"))
    return names


def avaliar_comando(event, root, agent, cwd):
    data = event["tool_input"]
    tool = event["tool_name"]
    command = data.get("command", "")
    lower = command.casefold()
    if agent in REVIEWERS:
        return "Revisores usam Read/Grep/Glob e o diff congelado."
    if re.search(r"(?<![\w-])ship_confirmation\.py\b", lower):
        return "A confirmação é registrada pelo Claude Code. Apresente o formulário nativo."
    segs = segmentos(command, tool == "PowerShell")
    # o nome também conta quando só o lexer o monta (`ship"".py`)
    cita = "ship.py" in lower or any("ship.py" in " ".join(raw).casefold() for raw, _ in segs)
    if cita and (agent != "tech-lead" or event.get("agent_id") or _decide_ou_cancel(command, tool == "PowerShell")):
        return "Apenas o Tech Lead opera o grafo. Confirme escolhas e encerramento na conversa."
    active = {scope: state for scope in escopos(root) if (state := estado(scope)) is not None}
    if not active and not cita:
        return None
    subagent = agent != "tech-lead" or bool(event.get("agent_id"))
    bases, unknown = {cwd}, False
    deadline = time.monotonic() + ORCAMENTO
    # o que o lexer entrega como comando: sem corpo de heredoc nem o texto de -m/--title/--body
    texto = "\n".join(" ".join(_sem_mensagem(words)) for words, _ in segs)
    incerto = bool(REPO_AMBIENTE.search(texto))
    # `$(...)` também fecha com ")": erra para o lado seguro (o resto da linha vale também para o cwd)
    subshell = any(sep == ")" for _, sep in segs)
    if active and "alias." in texto.casefold() and re.search(r"\bgit", texto, re.IGNORECASE):
        return CONFIG_MSG  # `-c alias.x=`, `config alias.x`, GIT_CONFIG_KEY_n=alias.x: o alias esconde o subcomando
    for index, (raw, sep) in enumerate(segs):
        words = _limpa(raw)  # `env`, `command`, `nohup`, `exec`, `sudo`, `VAR=x` antes do comando
        if not words:
            continue
        name = _exe(words[0])  # gh.cmd, git.exe...
        if name in CHDIR:
            targets = [word for word in words[1:] if not word.startswith("-")]
            new = _destinos(bases, targets[0]) if len(targets) == 1 else None
            if new is None:
                unknown = True
            elif index == 0 and sep == "&&" and not subshell:
                bases = new  # `cd <dir> && ...` no início: o resto só roda dentro de <dir>
            else:
                bases |= new  # cd que pode falhar ou ser desfeito: a base anterior continua possível
            continue
        # a regra de confiança só julga o ship.py em posição de execução; citação em git/grep/mensagem não
        scripts = _scripts_executados(raw) if cita else []
        if scripts and (unknown or not _script_confiavel(root, bases, scripts)):
            return SCRIPT_ALHEIO
        if not active:
            continue
        lead = next((word for word in raw if not _ATRIBUICAO.match(word)), "")
        if name not in {"git", "gh"} and lead.casefold() in PREFIXOS:
            # `env -u X git`, `nice -n 5 git`: o git/gh depois do prefixo e das opções dele
            start = next((i for i, word in enumerate(words) if _exe(word) in {"git", "gh"}), None)
            if start is not None:
                words, name = words[start:], _exe(words[start])
        if name == "gh" and ("workflow" in words or "api" in words or "alias" in words):
            return PROMOCAO  # o gh não depende do diretório: qualquer execução ativa trava
        dirs, sub = _git(words, bases) if name == "git" else (set(bases), 1)
        if name == "git" and "config" in words and _config_perigosa(words[words.index("config") + 1:]):
            return CONFIG_MSG
        merge = name == "gh" and "merge" in words
        # pelo subcomando: `git stash push`, `git log --grep commit` e `echo push` não publicam
        subcomandos = _subcomandos_git(words, sub) if name == "git" else set()
        push = "push" in subcomandos
        create = name == "gh" and "pr" in words and "create" in words
        publish = "commit" in subcomandos or push or create
        if not (merge or publish):
            continue
        if merge and (subagent or any(word.startswith("--admin") for word in words)):
            return PROMOCAO
        # com qualquer execução ativa, em qualquer escopo (refspec com curinga ou `:` publica várias branches)
        if push and any(word in FORCA or word.startswith(("--force", "+")) or re.fullmatch(r"-[a-z]*f[a-z]*", word) or
                        "*" in word or word == ":" or
                        word.rsplit(":", 1)[-1].removeprefix("refs/heads/") in PROTEGIDAS for word in words[1:]):
            return "O /ship publica apenas a branch de trabalho."
        if incerto or (name == "git" and any(word.startswith(("-c", "--config-env")) for word in words[1:sub])):
            dirs = None  # configuração na linha de publicação: destino incerto
        found = set() if dirs is None else {escopo(root, folder) for folder in dirs}
        scopes = found - {None}
        # só a forma simples e explícita é julgada pelo próprio escopo; o resto vale para todas as execuções
        proprio = dirs is not None and None not in found and len(scopes) == 1 and not unknown and not subagent
        simples = _sem_redirecao(words)
        if proprio and push:
            proprio = _push_do_escopo(simples, sub, next(iter(scopes)))
        if proprio and create:
            proprio = _pr_do_escopo(simples, next(iter(scopes)))
        if not proprio:
            scopes |= set(active)
        # a ref é compartilhada: branches citadas e a branch em checkout em cada destino
        branches = _branches(words) | ({branch_atual(scope) for scope in found - {None}} - {None})
        scopes |= {scope for scope, state in active.items() if state.get("branch") in branches}
        relevant = [scope for scope in active if scope in scopes]
        if not relevant:
            continue
        if merge:
            return PROMOCAO
        if subagent:
            return "Somente o Tech Lead publica uma entrega /ship."
        if any(active[scope]["phase"] != "verified" for scope in relevant):
            return "Publicação requer /ship verificado."
        for scope in relevant:
            try:
                if (left := deadline - time.monotonic()) <= 0:
                    return SEM_TEMPO
                if not ship_confiavel(root, scope):
                    return "O ship.py do worktree diverge do checkout principal. Publique pelo checkout principal."
                # -I: nada ao lado do script nem do cwd entra no sys.path; PYTHON* ignoradas
                ready = subprocess.run([sys.executable, "-I", str(scope / SCRIPT), "ready"],
                                       cwd=scope, capture_output=True, timeout=left)
            except subprocess.TimeoutExpired:
                return SEM_TEMPO
            if ready.returncode:
                return "O diff atual diverge da revisão verificada. Consulte ship.py status."
    return None


def _tarefa_permite(state, agent, path, judge):
    """A tarefa ativa de `state` é de `agent` e prevê exatamente `path` dentro de `judge`."""
    if state is None:
        return False
    task = next((task for task in state["plan"]["tasks"] if task["id"] == state["active"]), None)
    return bool(task and task["agent"] == agent and path.is_relative_to(judge) and
                any(path == norm(judge / owned) for owned in task["files"]))


def avaliar_edicao(event, root, agent, path):
    scopes = escopos(root)
    ledgers = {scope: norm(scope / SHIP) for scope in scopes}  # resolvido: atravessa junção e symlink
    if any(not ledger.is_relative_to(scope) for scope, ledger in ledgers.items()):
        return LEDGER_FORA
    if any(path.is_relative_to(scope / SHIP) or path.is_relative_to(ledger) for scope, ledger in ledgers.items()):
        return "O estado e o diff congelado são escritos apenas pelo script ship.py."
    if agent in REVIEWERS:
        return "Revisor não escreve."
    ativo = any(estado(scope) is not None for scope in scopes)
    # o registro dos worktrees decide quais escopos existem: ninguém o reescreve com execução ativa
    gitdirs = {norm(root / ".git")} | {norm(scope / ".git") for scope in scopes}
    if ativo and any(path.is_relative_to(gitdir) for gitdir in gitdirs):
        return "O repositório git não é editado enquanto houver execução /ship ativa."
    # hooks, scripts e settings do principal protegem TODAS as execuções: só a tarefa ativa do principal os muda
    # (instruções, agentes, skills e o contrato de operação também: local-state e worktrees ficam de fora)
    claude = norm(root) / ".claude"
    controle = (any(path.is_relative_to(claude / folder) for folder in CONTROLE_PASTAS) or
                path in {norm(root / name) for name in CONTROLE_ARQUIVOS} or
                (path.parent == claude and path.name.startswith("settings") and path.suffix == ".json"))
    if ativo and controle and not (event.get("agent_id") and
                                   _tarefa_permite(estado(norm(root)), agent, path, norm(root))):
        return "Hooks, scripts e settings do principal só mudam pela tarefa ativa do principal."
    if agent == "tech-lead" and not event.get("agent_id") and not any(
            path.is_relative_to(scope / SHIP_INPUT) for scope in scopes):
        return "O Tech Lead só escreve arquivos de entrada do grafo. Delegue a implementação."
    if event.get("agent_id"):
        scope = escopo(root, path)
        # fora de todos os escopos: negado com qualquer execução ativa (em qualquer escopo); livre sem nenhuma
        if scope is None:
            if ativo:
                return "Com execução /ship ativa, subagente não edita fora dos escopos do repositório."
        elif (state := estado(scope)) is not None and not _tarefa_permite(state, agent, path, scope):
            return "A edição exige tarefa ativa do agente e caminho previsto no plano."
    return None


def evaluate(event):
    data = event["tool_input"]
    agent = event.get("agent_type")
    cwd = norm(event["cwd"])
    root = Path(__file__).resolve().parents[2]
    if event["tool_name"] in {"Bash", "PowerShell"}:
        return avaliar_comando(event, root, agent, cwd)
    file = data.get("file_path") or data.get("notebook_path")
    if file:
        return avaliar_edicao(event, root, agent, norm(cwd / file))
    return None


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        msg = evaluate(json.load(sys.stdin))
    except Exception as exc:  # noqa: BLE001 - qualquer falha nega (código 1 não bloquearia)
        print(f"Falha na guarda do fluxo: {exc}", file=sys.stderr)
        sys.exit(2)
    if msg:
        print(msg, file=sys.stderr)
        sys.exit(2)
