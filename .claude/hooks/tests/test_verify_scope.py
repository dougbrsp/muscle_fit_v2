from __future__ import annotations

import sys
from pathlib import Path

CLAUDE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CLAUDE / "scripts"))

import ship  # noqa: E402
import verify  # noqa: E402


def test_timeout_da_suite_cabe_no_limite_externo_do_ship() -> None:
    assert 756 < verify.HOOKS_TIMEOUT
    assert verify.GUARD_TIMEOUT > 300
    assert verify.LONG_STEPS_TIMEOUT < ship.VERIFY_TIMEOUT


def test_split_motor_guard() -> None:
    other = "api/tests/unit/test_x.py"
    assert verify.split_motor_guard([other, verify.MOTOR_GUARD]) == ([other], True)
    assert verify.split_motor_guard([other]) == ([other], False)
    assert verify.split_motor_guard([verify.MOTOR_GUARD]) == ([], True)


def test_main_roda_guarda_listada_so_no_passo_dedicado(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(sys, "argv", ["verify.py"])
    monkeypatch.setattr(verify, "changed_files", lambda: {verify.MOTOR_GUARD})
    monkeypatch.setattr(verify, "load_targets",
                        lambda _p: {"backend_tests": [], "frontend_tests": []})
    monkeypatch.setattr(verify, "run",
                        lambda argv, cwd=verify.ROOT, timeout=verify.TIMEOUT:
                        calls.append((argv, timeout)) or True)
    assert verify.main() == 0
    guard = [c for c in calls if "tests/unit/test_guarda_fontes_da_verdade.py" in c[0]]
    assert len(guard) == 1 and guard[0][1] == verify.GUARD_TIMEOUT
    assert len(calls) == 1  # nenhum passo geral de pytest com a guarda


def test_main_falha_quando_guarda_ausente(monkeypatch, capsys) -> None:
    ausente = "api/tests/unit/inexistente_guarda.py"
    monkeypatch.setattr(sys, "argv", ["verify.py"])
    monkeypatch.setattr(verify, "MOTOR_GUARD", ausente)
    monkeypatch.setattr(verify, "changed_files", lambda: {ausente})
    monkeypatch.setattr(verify, "load_targets",
                        lambda _p: {"backend_tests": [], "frontend_tests": []})
    monkeypatch.setattr(verify, "run", lambda *a, **k: True)
    assert verify.main() == 2
    assert "guarda dos motores ausente" in capsys.readouterr().err


def test_gitlink_do_submodulo_privado_aciona_a_guarda() -> None:
    assert verify.needs_motor_guard({"api/privado"})


def test_harness_suite_so_para_executavel_ou_configuracao() -> None:
    assert verify.needs_harness_tests({".claude/hooks/guarda_fluxo.py"})
    assert verify.needs_harness_tests({".claude/scripts/verify.py"})
    assert verify.needs_harness_tests({".claude/settings.json"})
    assert not verify.needs_harness_tests({".claude/harness/OPERACAO.md"})
    assert not verify.needs_harness_tests({".claude/agents/tech-lead.md"})


def test_guarda_global_so_para_fontes_que_ela_varre() -> None:
    assert verify.needs_motor_guard({"api/app/domain/e1rm.py"})
    assert verify.needs_motor_guard({"frontend/src/lib/progression.ts"})
    assert verify.needs_motor_guard({"api/privado/rag/markdown/x.md"})
    assert verify.needs_motor_guard({verify.MOTOR_GUARD})
    assert verify.needs_motor_guard({verify.MOTOR_MAP})
    assert not verify.needs_motor_guard({"api/tests/unit/test_e1rm.py"})
    assert not verify.needs_motor_guard({"frontend/src/lib/x.test.ts"})
    assert not verify.needs_motor_guard({"docs/README.md"})


def test_testes_alterados_entram_como_alvos_implicitos(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(verify, "ROOT", tmp_path)
    backend = tmp_path / "api/tests/unit/test_x.py"
    frontend = tmp_path / "frontend/src/x.test.ts"
    backend.parent.mkdir(parents=True)
    frontend.parent.mkdir(parents=True)
    backend.write_text("def test_x(): pass\n", encoding="utf-8")
    frontend.write_text("test('x', () => {})\n", encoding="utf-8")

    got_backend, got_frontend = verify.changed_target_tests({
        "api/tests/unit/test_x.py", "frontend/src/x.test.ts", "api/tests/integration/test_y.py"
    })
    assert got_backend == ["api/tests/unit/test_x.py"]
    assert got_frontend == ["frontend/src/x.test.ts"]
