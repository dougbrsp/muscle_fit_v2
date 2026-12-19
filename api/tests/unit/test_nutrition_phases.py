"""Calendário de fases (dono `app/domain/nutrition/phases.py`): MATADOR 2/2
(Byrne 2018), ICECAP 3/1 (Peos 2021), refeeds (Campbell 2020), teto de semanas
de cutting sem pausa e %G de parada (decisão D-C)."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from app.domain.nutrition import phases as ph
from app.domain.nutrition.anthropometrics import Sex
from app.domain.nutrition.strategy import Strategy

K = ph.PhaseKind
P = ph.BreakProtocol
SEGUNDA = date(2026, 10, 12)  # segunda-feira


def test_constantes_das_fontes():
    assert (ph.MATADOR_ON_WEEKS, ph.MATADOR_OFF_WEEKS) == (2, 2)
    assert (ph.ICECAP_ON_WEEKS, ph.ICECAP_OFF_WEEKS) == (3, 1)
    assert ph.REFEED_DAYS_PER_WEEK_DEFAULT == 2
    assert ph.MAX_CUT_WEEKS_WITHOUT_BREAK == 8
    assert ph.BULK_STOP_BODY_FAT_PERCENT == {Sex.MALE: 15.0, Sex.FEMALE: 25.0}
    assert ph.CUT_STOP_BODY_FAT_PERCENT == {Sex.MALE: 10.0, Sex.FEMALE: 18.0}
    assert ph.MAINTENANCE_KCAL_PHASES == {K.MAINTENANCE, K.DIET_BREAK, K.REFEED}
    assert ph.DAY_PHASE_KINDS <= ph.MAINTENANCE_KCAL_PHASES


@pytest.mark.parametrize(
    ("estrategia", "semanas", "protocolo", "blocos", "avisos"),
    [
        (Strategy.CUTTING, 12, P.MATADOR, [(K.CUTTING, 2), (K.DIET_BREAK, 2)] * 3, ()),
        (Strategy.CUTTING, 5, P.MATADOR, [(K.CUTTING, 2), (K.DIET_BREAK, 2), (K.CUTTING, 1)], ()),
        (Strategy.CUTTING, 8, P.ICECAP, [(K.CUTTING, 3), (K.DIET_BREAK, 1)] * 2, ()),
        (Strategy.CUTTING, 10, P.ICECAP, [(K.CUTTING, 3), (K.DIET_BREAK, 1)] * 2 + [(K.CUTTING, 2)], ()),
        (Strategy.CUTTING, 8, P.NONE, [(K.CUTTING, 8)], ()),
        (Strategy.CUTTING, 9, P.NONE, [(K.CUTTING, 9)], (ph.WARN_EXCEEDS_MAX_CUT_WEEKS,)),
        (Strategy.BULKING, 12, P.MATADOR, [(K.BULKING, 12)], ()),  # pausa só no cutting
        (Strategy.MAINTENANCE, 4, P.NONE, [(K.MAINTENANCE, 4)], ()),
        (Strategy.CUTTING, 1, P.ICECAP, [(K.CUTTING, 1)], ()),
    ],
)
def test_propose_calendar(estrategia, semanas, protocolo, blocos, avisos):
    calendario = ph.propose_calendar(estrategia, SEGUNDA, semanas, protocolo)
    assert [(b.kind, b.days // 7) for b in calendario.blocks] == blocos
    assert calendario.warnings == avisos
    if estrategia != Strategy.CUTTING:
        assert calendario.protocol == P.NONE
    # Invariantes: blocos contíguos, semanas inteiras, índices em ordem, cobre a janela toda.
    assert calendario.blocks[0].start == SEGUNDA
    assert calendario.blocks[-1].end == SEGUNDA + timedelta(days=7 * semanas - 1)
    assert sum(b.days for b in calendario.blocks) == 7 * semanas
    assert [b.index for b in calendario.blocks] == list(range(len(calendario.blocks)))
    for anterior, seguinte in zip(calendario.blocks, calendario.blocks[1:]):
        assert seguinte.start == anterior.end + timedelta(days=1)
        assert anterior.kind != seguinte.kind
    json.dumps(calendario.to_dict())


@pytest.mark.parametrize("semanas", [0, -1])
def test_semanas_precisam_ser_positivas(semanas):
    with pytest.raises(ValueError, match=ph.LIMIT_WEEKS_NOT_POSITIVE):
        ph.propose_calendar(Strategy.CUTTING, SEGUNDA, semanas)


def test_protocolo_nunca_passa_do_teto_de_semanas_sem_pausa():
    for protocolo in (P.MATADOR, P.ICECAP):
        calendario = ph.propose_calendar(Strategy.CUTTING, SEGUNDA, 52, protocolo)
        assert max(b.days // 7 for b in calendario.blocks if b.kind == K.CUTTING) <= ph.MAX_CUT_WEEKS_WITHOUT_BREAK
        assert calendario.warnings == ()


def test_phase_for_date():
    blocos = ph.propose_calendar(Strategy.CUTTING, SEGUNDA, 4, P.MATADOR).blocks
    assert ph.phase_for_date(blocos, SEGUNDA).kind == K.CUTTING
    assert ph.phase_for_date(blocos, SEGUNDA + timedelta(days=13)).kind == K.CUTTING
    assert ph.phase_for_date(blocos, SEGUNDA + timedelta(days=14)).kind == K.DIET_BREAK
    assert ph.phase_for_date(blocos, SEGUNDA + timedelta(days=27)).kind == K.DIET_BREAK
    assert ph.phase_for_date(blocos, SEGUNDA + timedelta(days=28)) is None
    assert ph.phase_for_date(blocos, SEGUNDA - timedelta(days=1)) is None


def test_refeeds_so_nos_blocos_de_cutting():
    blocos = ph.propose_calendar(Strategy.CUTTING, SEGUNDA, 8, P.MATADOR).blocks
    datas = ph.refeed_dates(blocos, (5, 6))  # sábado e domingo
    semanas_de_cutting = sum(b.days // 7 for b in blocos if b.kind == K.CUTTING)
    assert len(datas) == ph.REFEED_DAYS_PER_WEEK_DEFAULT * semanas_de_cutting
    assert all(d.weekday() in (5, 6) for d in datas)
    assert all(ph.phase_for_date(blocos, d).kind == K.CUTTING for d in datas)
    assert datas == tuple(sorted(datas))


def test_refeed_fora_de_cutting_e_lista_vazia():
    bulking = ph.propose_calendar(Strategy.BULKING, SEGUNDA, 4).blocks
    assert ph.refeed_dates(bulking, (5, 6)) == ()
    assert ph.refeed_dates(ph.propose_calendar(Strategy.CUTTING, SEGUNDA, 4).blocks, ()) == ()


@pytest.mark.parametrize(
    ("estrategia", "sexo", "esperado"),
    [
        (Strategy.BULKING, Sex.MALE, 15.0),
        (Strategy.BULKING, Sex.FEMALE, 25.0),
        (Strategy.CUTTING, Sex.MALE, 10.0),
        (Strategy.CUTTING, Sex.FEMALE, 18.0),
        (Strategy.BULKING, Sex.OTHER, None),
        (Strategy.CUTTING, None, None),
        (Strategy.MAINTENANCE, Sex.MALE, None),
    ],
)
def test_stop_body_fat_default(estrategia, sexo, esperado):
    assert ph.stop_body_fat_default(estrategia, sexo) == esperado


@pytest.mark.parametrize(
    ("estrategia", "gordura", "limite", "esperado"),
    [
        (Strategy.BULKING, 15.0, 15.0, True),
        (Strategy.BULKING, 14.9, 15.0, False),
        (Strategy.CUTTING, 10.0, 10.0, True),
        (Strategy.CUTTING, 10.1, 10.0, False),
        (Strategy.MAINTENANCE, 20.0, 15.0, None),
        (Strategy.BULKING, None, 15.0, None),
        (Strategy.CUTTING, 12.0, None, None),
    ],
)
def test_should_stop(estrategia, gordura, limite, esperado):
    assert ph.should_stop(estrategia, gordura, limite) is esperado


# ---------------------------------------------------------------------------
# #385 L93c1: fase do dia (refeed / diet break) por padrão do plano e períodos com data
# ---------------------------------------------------------------------------

ANCORA = date(2026, 10, 12)  # segunda


def test_fase_do_dia_sem_padrao_nem_periodos_e_none():
    assert ph.phase_kind_for_day(ANCORA) is None
    assert ph.phase_kind_for_day(ANCORA, ph.PhasePattern(Strategy.CUTTING), None) is None  # sem âncora
    assert ph.phase_kind_for_day(ANCORA, ph.PhasePattern(Strategy.CUTTING), ANCORA) is None  # padrão vazio


@pytest.mark.parametrize(
    "protocolo,on,off",
    [(ph.BreakProtocol.MATADOR, ph.MATADOR_ON_WEEKS, ph.MATADOR_OFF_WEEKS),
     (ph.BreakProtocol.ICECAP, ph.ICECAP_ON_WEEKS, ph.ICECAP_OFF_WEEKS)],
)
def test_fase_do_dia_segue_o_protocolo_do_padrao(protocolo, on, off):
    padrao = ph.PhasePattern(Strategy.CUTTING, protocolo)
    ciclo = (on + off) * 7
    for d in range(3 * ciclo):
        esperado = ph.PhaseKind.DIET_BREAK if d % ciclo >= on * 7 else None
        assert ph.phase_kind_for_day(ANCORA + timedelta(days=d), padrao, ANCORA) == esperado, d
    assert ph.phase_kind_for_day(ANCORA - timedelta(days=1), padrao, ANCORA) is None  # antes da âncora


def test_protocolo_so_alterna_no_cutting():
    padrao = ph.PhasePattern(Strategy.BULKING, ph.BreakProtocol.MATADOR, refeed_weekdays=(5,))
    assert all(ph.phase_kind_for_day(ANCORA + timedelta(days=d), padrao, ANCORA) is None for d in range(60))


def test_refeed_pelo_dia_da_semana_so_nos_blocos_de_cutting():
    padrao = ph.PhasePattern(Strategy.CUTTING, ph.BreakProtocol.MATADOR, refeed_weekdays=(5, 6))
    fases = {d: ph.phase_kind_for_day(ANCORA + timedelta(days=d), padrao, ANCORA) for d in range(28)}
    assert [d for d, f in fases.items() if f == ph.PhaseKind.REFEED] == [5, 6, 12, 13]  # sáb/dom das 2 semanas on
    assert all(fases[d] == ph.PhaseKind.DIET_BREAK for d in range(14, 28))  # no break o refeed não se aplica


def test_periodo_com_data_vence_o_padrao():
    padrao = ph.PhasePattern(Strategy.CUTTING, ph.BreakProtocol.MATADOR, refeed_weekdays=(5,))
    periodos = (
        ph.PhasePeriod(ph.PhaseKind.REFEED, ANCORA + timedelta(days=15), ANCORA + timedelta(days=15)),
        ph.PhasePeriod(ph.PhaseKind.DIET_BREAK, ANCORA + timedelta(days=5), ANCORA + timedelta(days=8)),
        ph.PhasePeriod(ph.PhaseKind.CUTTING, ANCORA, ANCORA + timedelta(days=40)),  # tipo que não é fase do dia: ignorado
    )
    fase = lambda d: ph.phase_kind_for_day(ANCORA + timedelta(days=d), padrao, ANCORA, periodos)  # noqa: E731
    assert fase(15) == ph.PhaseKind.REFEED  # padrão diria DIET_BREAK
    assert [fase(d) for d in (5, 6, 7, 8)] == [ph.PhaseKind.DIET_BREAK] * 4  # inclusivo; padrão diria REFEED/None
    assert fase(9) is None
    # Só períodos (sem padrão) também valem.
    assert ph.phase_kind_for_day(ANCORA + timedelta(days=15), None, None, periodos) == ph.PhaseKind.REFEED


def test_ancora_da_sequencia_nao_reinicia_com_republicacao():
    """A âncora é o início da sequência com a mesma estratégia: o protocolo do dia depende só dela."""
    padrao = ph.PhasePattern(Strategy.CUTTING, ph.BreakProtocol.ICECAP)
    dia = ANCORA + timedelta(days=23)  # 4ª semana: pausa no ICECAP a partir da âncora
    assert ph.phase_kind_for_day(dia, padrao, ANCORA) == ph.PhaseKind.DIET_BREAK
    # Se a republicação (effective_from) virasse âncora, o dia cairia na 1ª semana de déficit: o serviço passa a âncora
    # da sequência, e o resultado não muda com o dia em que se consulta.
    assert ph.phase_kind_for_day(dia, padrao, ANCORA + timedelta(days=20)) is None


# --- #385 L93c2: padrão de fases no plano --------------------------------------------------------------------------

from app.domain.nutrition import plan as pl  # noqa: E402


@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [(None, ((), None)), ("", ((), None)), ("6,5", ((5, 6), None)), ([0], ((0,), None)),
     ([7], ((), ph.ERR_REFEED_WEEKDAY_INVALID)), ("a", ((), ph.ERR_REFEED_WEEKDAY_INVALID)),
     ([False], ((), ph.ERR_REFEED_WEEKDAY_INVALID)), ({"x": 1}, ((), ph.ERR_REFEED_WEEKDAY_INVALID)),
     ([2, 2], ((), ph.ERR_REFEED_WEEKDAY_REPEATED)),
     (list(range(ph.MAX_REFEED_WEEKDAYS + 1)), ((), ph.ERR_REFEED_WEEKDAYS_TOO_MANY))],
)
def test_parse_refeed_weekdays(bruto, esperado):
    assert ph.parse_refeed_weekdays(bruto) == esperado


def test_sem_padrao_to_dict_e_impressao_digital_identicos_ao_atual():
    s = pl.build_plan_settings(strategy="cutting").settings
    assert pl.FIELD_BREAK_PROTOCOL not in s.to_dict() and pl.FIELD_REFEED_WEEKDAYS not in s.to_dict()
    assert pl.FIELD_BREAK_PROTOCOL not in s.fingerprint_dict() and pl.FIELD_REFEED_WEEKDAYS not in s.fingerprint_dict()
    assert s.refeed_weekdays_stored is None and s.break_protocol_stored is None


def test_padrao_entra_no_to_dict_e_no_hash_so_no_cutting():
    v = pl.build_plan_settings(strategy="cutting", break_protocol="icecap", refeed_weekdays="6,5")
    assert v.ok and v.settings.refeed_weekdays_stored == "5,6"
    assert v.settings.fingerprint_dict()[pl.FIELD_BREAK_PROTOCOL] == "icecap"
    assert v.settings.to_dict()[pl.FIELD_REFEED_WEEKDAYS] == [5, 6]
    assert v.settings.phase_pattern() == ph.PhasePattern(Strategy.CUTTING, ph.BreakProtocol.ICECAP, (5, 6))
    fora = pl.build_plan_settings(strategy="bulking", break_protocol="icecap", refeed_weekdays=[5])
    assert fora.ok and fora.settings.break_protocol == ph.BreakProtocol.NONE and fora.settings.refeed_weekdays == ()
    assert fora.settings.fingerprint_dict() == pl.build_plan_settings(strategy="bulking").settings.fingerprint_dict()


def test_valor_gravado_invalido_cai_no_padrao_com_codigo():
    v = pl.build_plan_settings(strategy="cutting", break_protocol="xyz", refeed_weekdays="9")
    assert v.settings is not None and v.settings.break_protocol == ph.BreakProtocol.NONE and v.settings.refeed_weekdays == ()
    assert set(v.errors) == {"invalid_code:break_protocol", "refeed_weekday_invalid:refeed_weekdays"}


# --- #385 L93c2: entradas por usuário e âncora da sequência de planos ---------------------------------------------------

def _ref(pid: int, inicio: date, publicado_h: int = 0):
    from datetime import datetime

    from app.domain.nutrition.plan import PublishedPlanRef

    return PublishedPlanRef(plan_id=pid, effective_from=inicio, published_at=datetime(2026, 1, 1, publicado_h))


def test_ancora_republicacao_nao_reinicia_e_troca_de_estrategia_reinicia():
    d0 = date(2026, 3, 2)
    refs = (_ref(1, d0), _ref(2, d0 + timedelta(days=20)), _ref(3, d0 + timedelta(days=40)))
    estr = {1: ph.PhasePattern(Strategy.CUTTING), 2: ph.PhasePattern(Strategy.CUTTING), 3: ph.PhasePattern(Strategy.MAINTENANCE)}
    assert ph.strategy_anchor(refs, estr, d0 + timedelta(days=30)) == d0  # republicação (2) mantém a âncora do 1
    assert ph.strategy_anchor(refs, estr, d0 + timedelta(days=45)) == d0 + timedelta(days=40)  # troca reinicia
    assert ph.strategy_anchor(refs, estr, d0 - timedelta(days=1)) is None  # antes de qualquer plano
    assert ph.strategy_anchor((), estr, d0) is None


def test_ancora_ignora_plano_substituido_no_mesmo_dia_de_inicio():
    d0 = date(2026, 3, 2)
    # 2 (manutenção) foi substituído pelo 3 (cutting) no MESMO dia de início: nunca vigorou, não quebra a sequência.
    refs = (_ref(1, d0), _ref(2, d0 + timedelta(days=14), 1), _ref(3, d0 + timedelta(days=14), 2))
    estr = {1: ph.PhasePattern(Strategy.CUTTING), 2: ph.PhasePattern(Strategy.MAINTENANCE), 3: ph.PhasePattern(Strategy.CUTTING)}
    assert ph.strategy_anchor(refs, estr, d0 + timedelta(days=20)) == d0


def test_ancora_troca_de_protocolo_reinicia():
    d0 = date(2026, 3, 2)
    refs = (_ref(1, d0), _ref(2, d0 + timedelta(days=21)))
    padroes = {1: ph.PhasePattern(Strategy.CUTTING, P.MATADOR), 2: ph.PhasePattern(Strategy.CUTTING, P.ICECAP)}
    assert ph.strategy_anchor(refs, padroes, d0 + timedelta(days=10)) == d0
    assert ph.strategy_anchor(refs, padroes, d0 + timedelta(days=25)) == d0 + timedelta(days=21)
    # ICECAP ancorado em d0 daria diet break na semana 4; reiniciado na troca, o dia 22 é cutting comum (None)
    entradas = ph.PhaseInputs(refs, padroes, ())
    assert ph.phase_kind_for(d0 + timedelta(days=22), entradas) is None
    assert ph.phase_kind_for_day(d0 + timedelta(days=22), padroes[2], d0) == K.DIET_BREAK  # contraprova sem reinício


def test_ancora_mesmo_padrao_republicado_ou_checkin_nao_reinicia():
    d0 = date(2026, 3, 2)
    # 2 = republicação e 3 = aceite de check-in, ambos com o MESMO padrão (estratégia + protocolo + refeeds)
    refs = (_ref(1, d0), _ref(2, d0 + timedelta(days=10)), _ref(3, d0 + timedelta(days=24)))
    padrao = ph.PhasePattern(Strategy.CUTTING, P.MATADOR, refeed_weekdays=(5,))
    padroes = {1: padrao, 2: padrao, 3: ph.PhasePattern(Strategy.CUTTING, P.MATADOR, refeed_weekdays=(5,))}
    assert ph.strategy_anchor(refs, padroes, d0 + timedelta(days=25)) == d0
    # MATADOR 2/2 ancorado em d0: dia 25 (semana 3) é diet break; se o check-in reiniciasse, seria cutting
    assert ph.phase_kind_for(d0 + timedelta(days=25), ph.PhaseInputs(refs, padroes, ())) == K.DIET_BREAK
    assert ph.phase_kind_for_day(d0 + timedelta(days=25), padrao, d0 + timedelta(days=24)) is None  # contraprova


def test_ancora_troca_so_de_dias_de_refeed_nao_reinicia():
    d0 = date(2026, 3, 2)
    refs = (_ref(1, d0), _ref(2, d0 + timedelta(days=14)))
    padroes = {
        1: ph.PhasePattern(Strategy.CUTTING, P.ICECAP, refeed_weekdays=(5,)),
        2: ph.PhasePattern(Strategy.CUTTING, P.ICECAP, refeed_weekdays=(5, 6)),
    }
    assert ph.strategy_anchor(refs, padroes, d0 + timedelta(days=20)) == d0


def test_phase_kind_for_usa_o_padrao_do_plano_vigente_e_o_periodo_vence():
    d0 = date(2026, 3, 2)  # segunda
    sabado = d0 + timedelta(days=5)
    refs = (_ref(1, d0), _ref(2, d0 + timedelta(days=7)))
    padroes = {
        1: ph.PhasePattern(Strategy.CUTTING, refeed_weekdays=(5,)),
        2: ph.PhasePattern(Strategy.MAINTENANCE),
    }
    entradas = ph.PhaseInputs(refs, padroes, (ph.PhasePeriod(ph.PhaseKind.DIET_BREAK, d0 + timedelta(days=9), d0 + timedelta(days=10)),))
    assert ph.phase_kind_for(sabado, entradas) == ph.PhaseKind.REFEED
    assert ph.phase_kind_for(sabado + timedelta(days=7), entradas) is None  # plano 2 vigente (manutenção)
    assert ph.phase_kind_for(d0 + timedelta(days=9), entradas) == ph.PhaseKind.DIET_BREAK  # período vence
    assert ph.phase_kind_for(d0 - timedelta(days=2), entradas) is None
    assert ph.phase_kind_for(sabado, None) is None
    assert ph.phase_kind_for(sabado, ph.PhaseInputs()) is None


def test_phase_kind_for_sem_padrao_nem_periodo_e_sempre_none():
    d0 = date(2026, 3, 2)
    entradas = ph.PhaseInputs((_ref(1, d0),), {1: ph.PhasePattern(Strategy.CUTTING)}, ())
    assert all(ph.phase_kind_for(d0 + timedelta(days=i), entradas) is None for i in range(120))


@pytest.mark.parametrize(
    ("fim", "cancelado", "esperado"),
    [(-1, False, True), (0, False, False), (3, False, False), (3, True, True)],
    ids=["fim_ontem", "fim_hoje", "futuro", "cancelado"],
)
def test_period_is_over(fim, cancelado, esperado):
    hoje = date(2026, 12, 19)
    periodo = ph.PhasePeriod(ph.PhaseKind.REFEED, hoje - timedelta(days=2), hoje + timedelta(days=fim))
    assert ph.period_is_over(periodo, hoje, cancelado) is esperado
