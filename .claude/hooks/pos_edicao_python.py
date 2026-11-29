"""Hook PostToolUse (Edit|Write|MultiEdit): lint rapido do `.py` editado em `api/`.

Executa apenas `ruff check <arquivo>` com o `api/ruff.toml` do mesmo checkout.
A guarda global das fontes da verdade e os testes direcionados pertencem ao gate
final de `verify.py`: executa-los a cada edicao tornava o loop lento e repetitivo.

Sem Ruff no PATH, o hook pula em silencio. Falha de lint devolve exit 2 com a
cauda da saida. Erro interno ou timeout gera aviso e nunca trava o trabalho.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

TIMEOUT_S = 60
LINHAS_SAIDA = 30


def _local(caminho: str) -> Path:
    p = caminho.replace("\\", "/")
    m = re.match(r"^/([a-zA-Z])(/|$)", p)
    if m and sys.platform == "win32":
        p = f"{m.group(1)}:/{p[3:]}"
    return Path(p)


def raiz_api(arquivo: Path) -> Path | None:
    """O diretorio `api/` (com ruff.toml ou pytest.ini) que contem o arquivo."""
    for d in arquivo.parents:
        if d.name == "api" and ((d / "ruff.toml").is_file() or (d / "pytest.ini").is_file()):
            return d
    return None


def _cauda(texto: str) -> str:
    linhas = [ln for ln in texto.splitlines() if ln.strip()]
    return "\n".join(linhas[-LINHAS_SAIDA:])


def _roda(cmd: list[str], cwd: Path) -> tuple[int | None, str]:
    try:
        r = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return None, f"timeout de {TIMEOUT_S}s"
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def verificar(arquivo: Path) -> tuple[list[str], list[str]]:
    """Devolve (falhas, avisos)."""
    falhas: list[str] = []
    avisos: list[str] = []
    if arquivo.suffix != ".py" or not arquivo.is_file():
        return falhas, avisos
    api = raiz_api(arquivo.resolve())
    if api is None:
        return falhas, avisos
    rel_api = arquivo.resolve().relative_to(api).as_posix()
    if rel_api.startswith("vendor/"):
        return falhas, avisos
    ruff = shutil.which("ruff")
    if ruff:
        cmd = [ruff, "check", "--output-format", "concise", "--no-cache"]
        if (api / "ruff.toml").is_file():
            cmd += ["--config", "ruff.toml"]
        rc, saida = _roda(cmd + [rel_api], api)
        if rc == 1:
            falhas.append(f"ruff check falhou em api/{rel_api} (api/ruff.toml):\n{_cauda(saida)}")
        elif rc not in (0, 1):
            avisos.append(f"ruff nao rodou ({saida.strip()[:200]})")

    return falhas, avisos


def main() -> int:
    try:
        dados = json.loads(sys.stdin.read() or "{}")
        entrada = dados.get("tool_input") or {}
        caminho = entrada.get("file_path") if isinstance(entrada, dict) else None
        if not isinstance(caminho, str) or not caminho.endswith(".py"):
            return 0
        arquivo = _local(caminho)
        if not arquivo.is_absolute() and isinstance(dados.get("cwd"), str):
            arquivo = _local(dados["cwd"]) / arquivo
        falhas, avisos = verificar(arquivo)
    except Exception:
        return 0
    for a in avisos:
        sys.stderr.write(f"[pos_edicao_python] aviso: {a}\n")
    if falhas:
        sys.stderr.write("\n\n".join(falhas) + "\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
