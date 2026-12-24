"""#643 E2b: a rotina diária contra um MySQL real. O que só o banco prova: a lista de candidatos, a coluna 149, o
fechamento automático, o recálculo e o check-in no schema migrado, e a repetição sem efeito."""

from __future__ import annotations

from datetime import timedelta

from app import nutrition_daily_routine as rotina
from app import nutrition_targets_service as svc
from app.db import transaction
from app.domain.nutrition.daily_target import TargetWindow
from tests.integration.test_nutrition_expenditure_check_643 import HOJE, aluno  # noqa: F401  (aluno é fixture)

ONTEM = HOJE - timedelta(days=1)


def _rodar(user_id: int):
    return rotina.run_routine("nightly", user_ids=[user_id], today_for=lambda conn, uid: HOJE)


def _estado(user_id: int) -> tuple:
    with transaction() as conn, conn.cursor() as cur:
        cur.execute("SELECT day, source, closed_at FROM nutrition_day_closures WHERE user_id = %s", (user_id,))
        fechamentos = [dict(row) for row in cur.fetchall()]
        cur.execute("SELECT COUNT(*) AS n FROM nutrition_checkins WHERE user_id = %s", (user_id,))
        checkins = cur.fetchone()["n"]
    return fechamentos, checkins


def test_noite_fecha_recalcula_gera_o_checkin_e_repete_sem_efeito(aluno):  # noqa: F811 - fixture importada
    with transaction() as conn:
        svc.ensure_daily_targets(conn, aluno, TargetWindow(HOJE, HOJE + timedelta(days=1), HOJE + timedelta(days=1)),
                                 today=HOJE)
    primeira = _rodar(aluno)
    assert primeira.failures == [] and primeira.users_eligible == 1 and primeira.checkins_created == 1
    assert primeira.steps_done == {"close_day": 1, "recompute_targets": 1, "weekly_checkin": 1}
    fechamentos, checkins = _estado(aluno)
    assert [(str(f["day"]), f["source"]) for f in fechamentos] == [(ONTEM.isoformat(), "auto")] and checkins == 1

    segunda = _rodar(aluno)
    assert segunda.failures == [] and segunda.checkins_created == 0
    assert _estado(aluno) == (fechamentos, checkins)
