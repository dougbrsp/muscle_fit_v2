"""Escopo de uma ação do /ship: o checkout principal ou um worktree git registrado dele.

Sem subprocesso: um diretório é worktree válido só se o `.git` dele for ARQUIVO com `gitdir:` para
`<.git do principal>/worktrees/<nome>` e esse registro apontar de volta para o mesmo `.git`.
Repositório alheio, submódulo ou pasta com `.git` forjado não vira escopo.
"""
import json
import os
from pathlib import Path
import time

SHIP = ".claude/local-state/ship"
SHIP_INPUT = ".claude/local-state/ship-input"
SCRIPT = ".claude/scripts/ship.py"


def norm(path):
    """Caminho real (atravessa links e junções) e com caixa normalizada no Windows."""
    return Path(os.path.normcase(os.path.realpath(path)))


def _main_gitdir(root):
    gitdir = Path(root) / ".git"
    return gitdir if gitdir.is_dir() and not gitdir.is_symlink() else None


def worktree_valido(root, folder):
    main = _main_gitdir(root)
    dotgit = Path(folder) / ".git"
    if main is None or not dotgit.is_file() or dotgit.is_symlink():
        return False
    try:
        text = dotgit.read_text(encoding="utf-8").strip()
        if not text.startswith("gitdir:"):
            return False
        target = norm(os.path.join(folder, text[len("gitdir:"):].strip()))
        if target.parent != norm(main / "worktrees"):
            return False
        back = (target / "gitdir").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return False
    return norm(os.path.join(target, back)) == norm(dotgit)


def escopo(root, path):
    """Raiz do escopo que contém `path`, ou None (fora do repositório ou repositório alheio)."""
    root, path = norm(root), norm(path)
    for folder in (path, *path.parents):
        if folder == root:
            return root
        if worktree_valido(root, folder):
            return folder
    return None


def escopos(root):
    """O principal e todos os worktrees registrados e válidos."""
    root = norm(root)
    found = [root]
    main = _main_gitdir(root)
    registry = main / "worktrees" if main else None
    try:
        entries = sorted(registry.iterdir()) if registry and registry.is_dir() else []
    except OSError:  # inclusive FileNotFoundError: o registro sumiu depois do is_dir; sem worktrees
        entries = []
    if entries:
        for entry in entries:
            try:
                back = (entry / "gitdir").read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError):  # registro ilegível: aquele worktree não é escopo
                continue
            folder = norm(os.path.join(entry, back)).parent
            if folder not in found and worktree_valido(root, folder):
                found.append(folder)
    return found


def estado(scope):
    state = Path(scope) / SHIP / "state.json"
    for tentativa in range(3):
        try:
            text = state.read_text(encoding="utf-8")
            break
        except FileNotFoundError:  # inclusive renomeado entre a listagem e a leitura: sem execução
            return None
        except PermissionError:  # Windows: o ship.py pode estar substituindo o arquivo agora
            if tentativa == 2:
                raise
            time.sleep(0.05)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"estado do /ship inválido em {scope}")
    return data


def branch_atual(scope):
    """Branch em checkout no escopo, lida do HEAD do gitdir dele (sem subprocesso); None se destacada."""
    dotgit = Path(scope) / ".git"
    try:
        gitdir = dotgit if dotgit.is_dir() else Path(
            os.path.join(scope, dotgit.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()))
        head = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return head.removeprefix("ref: refs/heads/") if head.startswith("ref: refs/heads/") else None


def ship_confiavel(root, scope):
    """Todos os `*.py` de `.claude/scripts/` do escopo (o ship.py e o que ele executa, como o verify.py) são
    byte a byte (salvo CRLF) os do checkout principal: mesmos nomes, mesmo conteúdo.

    Nem a base gravada no estado nem refs (movíveis pelo shell) entram: só os arquivos do principal.
    """
    def scripts(folder):
        base = Path(folder) / Path(SCRIPT).parent
        # o checkout pode ter CRLF (autocrlf)
        return {file.relative_to(base).as_posix(): file.read_bytes().replace(b"\r\n", b"\n")
                for file in base.rglob("*.py")}

    if norm(scope) == norm(root):
        return True
    try:
        mine = scripts(scope)
        return Path(SCRIPT).name in mine and mine == scripts(root)
    except OSError:
        return False
