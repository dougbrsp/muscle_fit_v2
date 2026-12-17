"""Replay sintético v2 -> v3 do estimador adaptativo ("impacto medido").

Só consome `replay`/`DayInput` do dono (`adaptive_energy`); a referência v2 é a fixture dourada `_V2_DOURADO`
(o commit 2f4f2613 do git só é usado para regenerá-la, com `MUSCLEFIT_REGENERAR_V2=1`). Os números dos cenários são DADOS de entrada sintéticos (peso, consumo, TMB), não regras.
"""

from __future__ import annotations

import importlib.util
import os
import random
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.domain.nutrition import adaptive_energy as v3
from app.domain.nutrition.dashboard import DayState
from app.domain.nutrition.phases import PhaseKind, PhasePeriod, phase_kind_for_day

_PKG = "app.domain.nutrition"
_REPO = Path(__file__).resolve().parents[3]
_ARQ = "api/app/domain/nutrition/"

D0 = date(2026, 1, 1)
DIAS, AVALIADOS = 70, 21
TMB, GASTO_REAL, PESO0, MASSA_GORDA = 1800.0, 2600.0, 80.0, 16.0
TOLERANCIA_BASE = 0.05  # ruído amostral aceitável da base entre cenários (não é regra do motor)
KCAL_POR_KG = 7700.0  # só para fabricar o consumo sintético; o motor usa a própria densidade


_COMMIT_V2 = "2f4f261330701f7a00a078735c2abd66cfb3bd13"  # ultimo commit com adaptive-v2 (antes do merge da v3)
# O CI faz checkout raso (sem esse commit): a v2 vai como fixture dourada; o git so regenera sob a flag.
# Regenerar: MUSCLEFIT_REGENERAR_V2=1 pytest -s tests/unit/test_nutrition_adaptive_v3_replay.py -k regenerar
_REGENERAR = bool(os.environ.get("MUSCLEFIT_REGENERAR_V2"))
_SEM_V2 = {"6b com evento", "9 cutting->manutencao"}  # + cenarios de fase (v5), ver _CENARIOS_FASE
_V2_DOURADO: dict[str, dict[str, float | None]] = {
    "1 perda estavel": {"obs": 2505.174, "base": 2507.693, "conf": 1.0, "janela": 21.0},
    "2 manutencao ruido": {"obs": 2571.35, "base": 2579.683, "conf": 1.0, "janela": 21.0},
    "3 ganho": {"obs": 2621.092, "base": 2627.382, "conf": 1.0, "janela": 21.0},
    "4 perda 8d sem peso": {"obs": 2458.076, "base": 2481.525, "conf": 1.0, "janela": 21.0},
    "5 perda 40% parcial": {"obs": 2517.911, "base": 2291.854, "conf": 0.361, "janela": 21.0},
    "6a outlier +4kg": {"obs": 2496.674, "base": 2502.561, "conf": 1.0, "janela": 21.0},
    "6b degrau persistente": {"obs": 2271.804, "base": 2363.077, "conf": 1.0, "janela": 21.0},
    "7 perda 3 pesagens/sem": {"obs": 2461.01, "base": 2450.594, "conf": 1.0, "janela": 21.0},
    "8 lacuna + consumo recente": {"obs": 2446.363, "base": 2229.348, "conf": 0.286, "janela": 21.0},
}


def _carregar_v2(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("v2")
    nomes = {}
    for base in ("weight_trend", "adaptive_energy"):
        try:
            txt = subprocess.run(
                ["git", "show", f"{_COMMIT_V2}:{_ARQ}{base}.py"], cwd=_REPO, capture_output=True, text=True,
                encoding="utf-8", check=True,
            ).stdout
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            pytest.fail(f"commit {_COMMIT_V2} indisponivel no git local ({exc}); nao da para regenerar a v2")
        nomes[base] = f"{_PKG}._v2_{base}"
        txt = txt.replace("from .weight_trend import", f"from {_PKG}._v2_weight_trend import")
        arq = pasta / f"_v2_{base}.py"
        arq.write_text(txt, encoding="utf-8")
        spec = importlib.util.spec_from_file_location(nomes[base], arq)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[nomes[base]] = mod
        spec.loader.exec_module(mod)
    mod = sys.modules[nomes["adaptive_energy"]]
    assert mod.ALGORITHM_VERSION == "adaptive-v2", mod.ALGORITHM_VERSION
    return mod


@pytest.fixture(scope="module")
def v2(tmp_path_factory):
    if not _REGENERAR:
        yield None
        return
    mod = _carregar_v2(tmp_path_factory)
    yield mod
    for n in (f"{_PKG}._v2_weight_trend", f"{_PKG}._v2_adaptive_energy"):
        sys.modules.pop(n, None)


def _serie(slope_kg_dia: float, *, ruido: float = 0.3, sem_peso=(), sem_consumo=(), parcial_share: float = 0.0,
           outlier_dia=None, degrau=None, seed: int = 7, evento=None, troca_manutencao=False, agua=None,
           fases=(), agua_fase=()):
    """Especificação neutra de módulo: (dia, consumo, pesos, parcial, plano). `evento=(dia, meta_antes, meta_depois)`
    marca troca de estratégia/meta no plano; `troca_manutencao` zera a inclinação e sobe o consumo a partir dele;
    `agua=(dia, kg)` soma água transitória nos EVENT_TRANSITION_DAYS dias seguintes."""
    rng = random.Random(seed)
    linhas = []
    em_fase = lambda i: any(p.start <= D0 + timedelta(days=i) <= p.end for p in fases)  # noqa: E731
    for i in range(DIAS):
        manut = troca_manutencao and i >= evento[0]
        # `fases`: dias de refeed/diet break nao acumulam deficit (consumo ~ manutencao, +300 no refeed);
        # `agua_fase=[(dia, kg)]`: agua que decai linearmente em 3 dias.
        ativos = sum(1 for j in range(i) if not em_fase(j))
        peso = PESO0 + slope_kg_dia * (min(i, evento[0]) if troca_manutencao else ativos) + rng.gauss(0, ruido)
        peso += sum(kg * max(0.0, 1 - (i - d) / 3) for d, kg in agua_fase if i >= d)
        if agua and agua[0] <= i < agua[0] + v3.EVENT_TRANSITION_DAYS:
            peso += agua[1]
        if degrau and i >= degrau[0]:
            peso += degrau[1]
        if i == outlier_dia:
            peso += 4.0
        consumo = GASTO_REAL + (0.0 if manut else slope_kg_dia * KCAL_POR_KG)
        if em_fase(i):
            consumo = GASTO_REAL + (300.0 if any(p.kind is PhaseKind.REFEED and p.start <= D0 + timedelta(days=i) <= p.end for p in fases) else 0.0)
        parcial = rng.random() < parcial_share
        plano = None if evento is None else (("cutting", evento[1]) if i < evento[0] else ("outro", evento[2]))
        linhas.append((D0 + timedelta(days=i), None if i in sem_consumo else consumo * (0.5 if parcial else 1.0),
                       () if i in sem_peso else (round(peso, 2),), parcial, plano))
    return linhas


def _executar(mod, linhas, periodos=()):
    entradas = [
        mod.DayInput(day=d, day_state=DayState.NO_RECORD if c is None else DayState.INCOMPLETE if parcial else DayState.LOGGED,
                     intake_kcal=c,
                     bmr_kcal=TMB, weights_kg=p, fat_mass_kg=MASSA_GORDA,
                     **({"phase_kind": phase_kind_for_day(d, periods=periodos)} if periodos else {}),
                     **({"strategy": plano[0], "kcal_target": plano[1]} if plano else {}))
        for d, c, p, parcial, plano in linhas
    ]
    return mod.replay(entradas)[-AVALIADOS:]


def _media(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _resumo(estados):
    return {
        "obs": _media(e.observed_kcal for e in estados),
        "base": _media(e.base_kcal for e in estados),
        "conf": _media(e.confidence for e in estados),
        "janela": _media(e.window_days for e in estados),
        "inc": _media(getattr(e, "observed_uncertainty_kcal", None) for e in estados),
        "mix": _media(getattr(e, "mix_weight", None) for e in estados),
    }


_PERDA, _GANHO = -0.005 * PESO0 / 7, 0.0025 * PESO0 / 7
_CENARIOS = {
    "1 perda estavel": lambda: _serie(_PERDA),
    "2 manutencao ruido": lambda: _serie(0.0, ruido=0.5),
    "3 ganho": lambda: _serie(_GANHO),
    "4 perda 8d sem peso": lambda: _serie(_PERDA, sem_peso=range(58, 66)),
    "5 perda 40% parcial": lambda: _serie(_PERDA, parcial_share=0.4),
    "6a outlier +4kg": lambda: _serie(_PERDA, outlier_dia=60),
    "6b degrau persistente": lambda: _serie(_PERDA, degrau=(55, 2.0)),
    "7 perda 3 pesagens/sem": lambda: _serie(_PERDA, sem_peso=[i for i in range(DIAS) if i % 7 not in (0, 2, 4)]),
    # padrao real que derrubava a v3: 8 dias sem pesar no meio da janela de 42 d e consumo so na metade recente
    "8 lacuna + consumo recente": lambda: _serie(_PERDA, sem_peso=range(52, 60), sem_consumo=range(28, 49)),
    # L93a: o mesmo degrau do 6b, agora com troca de plano (meta -500 kcal) no dia do salto
    "6b com evento": lambda: _serie(_PERDA, degrau=(55, 2.0), evento=(55, 2300.0, 1800.0)),
    # cutting -> manutencao: meta +500, inclinacao zera, agua +1,5 kg nos dias da transicao
    "9 cutting->manutencao": lambda: _serie(_PERDA, evento=(45, 2100.0, 2600.0), troca_manutencao=True, agua=(45, 1.5)),
}


def _periodos(kind, dias):
    return tuple(PhasePeriod(kind, D0 + timedelta(days=i), D0 + timedelta(days=i)) for i in dias)


def _bloco(kind, ini, fim):
    return (PhasePeriod(kind, D0 + timedelta(days=ini), D0 + timedelta(days=fim)),)


# L93c1 (adaptive-v5): fases marcadas por `phase_kind_for_day` (periodos com data). nome -> (fases, agua [(dia, kg)])
_REFEED = _periodos(PhaseKind.REFEED, [i for i in range(14, DIAS) if i % 7 in (4, 5)])
_CENARIOS_FASE = {
    "10a refeed semanal 2d": (_REFEED, [(i + 1, 0.8) for i in range(14, DIAS) if i % 7 == 5]),
    "10b diet break 7d": (_bloco(PhaseKind.DIET_BREAK, 49, 55), [(49, 1.0)]),
    "10c diet break 14d": (_bloco(PhaseKind.DIET_BREAK, 42, 55), [(42, 1.0)]),
}
_SEM_V2 |= {n for k in _CENARIOS_FASE for n in (k, k + " (sem marcar)")}


@pytest.fixture(scope="module")
def resultados(v2):
    res = {}
    for nome, fab in _CENARIOS.items():
        linhas = fab()
        est3 = _executar(v3, linhas)
        if nome in _SEM_V2:  # cenários de evento (v4) não existem na v2: compara só contra o gasto real
            r2 = dict.fromkeys(("obs", "base", "conf", "janela"))
        else:
            r2 = _resumo(_executar(v2, linhas)) if v2 else _V2_DOURADO.get(nome)
        assert r2 is not None, f"sem v2 dourada para {nome!r}: regenerar com MUSCLEFIT_REGENERAR_V2=1"
        res[nome] = (r2, _resumo(est3), est3)
    for nome, (fases, agua) in _CENARIOS_FASE.items():
        linhas = _serie(_PERDA, fases=fases, agua_fase=agua)
        for rotulo, periodos in ((nome, fases), (nome + " (sem marcar)", ())):
            est = _executar(v3, linhas, periodos)
            res[rotulo] = (dict.fromkeys(("obs", "base", "conf", "janela")), _resumo(est), est)
    return res


def test_regenerar_v2_dourada(resultados, capsys):
    """So sob MUSCLEFIT_REGENERAR_V2: imprime o dicionario para colar em _V2_DOURADO."""
    if not _REGENERAR:
        pytest.skip("defina MUSCLEFIT_REGENERAR_V2=1 para regenerar a fixture dourada da v2")
    with capsys.disabled():
        print("\n_V2_DOURADO = {")
        for n, (a, _, _) in resultados.items():
            if n in _SEM_V2:
                continue
            print(f"    {n!r}: {({k: (None if x is None else round(x, 3)) for k, x in a.items()})!r},")
        print("}")


def _f(x, d=0):
    return "-" if x is None else f"{x:.{d}f}"


def test_tabela_v2_vs_v3(resultados, capsys):
    with capsys.disabled():
        print(f"\n(gasto verdadeiro sintetico = {GASTO_REAL:.0f} kcal; media dos ultimos {AVALIADOS} dias)")
        print(f"{'cenario':24}|{'ver':>3}|{'observado':>10}|{'base':>7}|{'conf/qual':>9}|{'janela':>7}|{'incert.':>8}|{'mix':>5}")
        for nome, (a, b, _) in resultados.items():
            for ver, r in (("v2", a), ("v5", b)):
                print(f"{nome:24}|{ver:>3}|{_f(r['obs']):>10}|{_f(r['base']):>7}|{_f(r['conf'], 2):>9}|"
                      f"{_f(r['janela'], 1):>7}|{_f(r.get('inc')):>8}|{_f(r.get('mix'), 2):>5}")
    assert len(resultados) == len(_CENARIOS) + 2 * len(_CENARIOS_FASE)


def test_qualidade_cai_com_dado_pior(resultados):
    q = {n: r[1]["conf"] for n, r in resultados.items()}
    assert q["4 perda 8d sem peso"] < q["1 perda estavel"]
    assert q["5 perda 40% parcial"] < q["1 perda estavel"]


def test_base_nao_cai_por_falta_de_dado(resultados):
    base1 = resultados["1 perda estavel"][1]["base"]
    assert base1 is not None
    for n in ("4 perda 8d sem peso", "5 perda 40% parcial"):
        assert resultados[n][1]["base"] is not None, n
        assert resultados[n][1]["base"] >= base1 * (1 - TOLERANCIA_BASE), n


def test_observado_v3_perto_do_gasto_real(resultados):
    obs = resultados["1 perda estavel"][1]["obs"]
    assert obs == pytest.approx(GASTO_REAL, rel=0.10)


def test_v3_registra_janela_e_motivo(resultados):
    for n, (_, _, estados) in resultados.items():
        ult = estados[-1]
        assert ult.algorithm_version == "adaptive-v5.2", n
        assert ult.window_days > 0, n
        assert ult.window_selection_reason, n
        assert ult.to_dict()["window_selection_reason"] == ult.window_selection_reason, n


def test_outlier_isolado_nao_explode_o_observado(resultados):
    """Qualitativo: só o cenário do outlier (+4kg); o v3 não se afasta do gasto real mais que ±25%."""
    obs = resultados["6a outlier +4kg"][1]["obs"]
    assert obs is None or obs == pytest.approx(GASTO_REAL, rel=0.25)


# v3 documentada (mapa/ADR 0042): (observado, base, qualidade, janela). Tolerancias declaradas: 2% nos kcal,
# 0,03 na qualidade, janela exata. Se mudar, atualizar a tabela do ADR junto. v5.1 (#547): a base passou a seguir o
# adaptativo depois da evidência (a mistura não recua com a qualidade): 4, 5, 6b, 8, 6b com evento e 9 mudaram de base.
_V3_DOC = {
    "1 perda estavel": (2506, 2507, 1.00, 28),
    "2 manutencao ruido": (2567, 2568, 1.00, 28),
    "3 ganho": (2616, 2617, 1.00, 28),
    "4 perda 8d sem peso": (2511, 2510, 0.85, 28),
    "5 perda 40% parcial": (2506, 2507, 0.71, 28),
    "6a outlier +4kg": (2502, 2504, 1.00, 28),
    "6b degrau persistente": (2152, 2268, 0.66, 28),
    "7 perda 3 pesagens/sem": (2512, 2505, 1.00, 28),
    "8 lacuna + consumo recente": (2554, 2560, 0.21, 28),
    "6b com evento": (2513, 2508, 0.98, 28),
    "9 cutting->manutencao": (2518, 2528, 0.83, 28),
}
TOL_KCAL_REL, TOL_QUALIDADE = 0.02, 0.03


@pytest.mark.parametrize("nome", list(_V3_DOC))
def test_v3_bate_com_a_documentacao(resultados, nome):
    obs, base, qual, janela = _V3_DOC[nome]
    r = resultados[nome][1]
    assert r["obs"] == pytest.approx(obs, rel=TOL_KCAL_REL), nome
    assert r["base"] == pytest.approx(base, rel=TOL_KCAL_REL), nome
    assert r["conf"] == pytest.approx(qual, abs=TOL_QUALIDADE), nome
    assert r["janela"] == janela, nome


def test_limitacao_degrau_persistente_lido_como_inclinacao(resultados):
    """LIMITACAO documentada: sem deteccao automatica de degrau (falso positivo 42-68% no Monte Carlo), o degrau
    de peso vira inclinacao e o observado fica abaixo do real. O L93 trata por evento; ao tratar, inverter."""
    v2, v3, _ = resultados["6b degrau persistente"]
    assert v3["obs"] < GASTO_REAL * 0.90
    assert v3["obs"] <= v2["obs"]
    assert v3["obs"] >= v2["obs"] * 0.90  # faixa declarada: no maximo 10% pior que a v2


def test_lacuna_com_consumo_recente_base_estavel(resultados):
    estados = resultados["8 lacuna + consumo recente"][2]
    assert all(e.window_days == 28 for e in estados)
    bases = [e.base_kcal for e in estados]
    assert all(b is not None for b in bases)
    assert max(abs(b - a) for a, b in zip(bases, bases[1:])) <= 75.0


def test_6b_com_evento_recupera_o_gasto_real(resultados):
    est = resultados["6b com evento"][2]
    assert resultados["6b com evento"][1]["obs"] == pytest.approx(GASTO_REAL, rel=0.10)
    assert any(k == "strategy_change" for _, k in est[-1].plan_events)
    assert est[-1].plan_events


def test_troca_cutting_manutencao_trata_a_transicao(resultados):
    _, r, est = resultados["9 cutting->manutencao"]
    assert any(k == v3.EVENT_KIND_STRATEGY for _, k in est[-1].plan_events)
    assert r["obs"] == pytest.approx(GASTO_REAL, rel=0.10)
    bases = [e.base_kcal for e in est]
    assert all(b is not None for b in bases)
    assert max(abs(b - a) for a, b in zip(bases, bases[1:])) <= 75.0


@pytest.mark.parametrize("nome", list(_CENARIOS_FASE))
def test_fase_marcada_recupera_o_gasto_real(resultados, nome):
    _, r, est = resultados[nome]
    assert r["obs"] == pytest.approx(GASTO_REAL, rel=0.10), nome
    bases = [e.base_kcal for e in est]
    assert all(b is not None for b in bases), nome
    assert max(abs(b - a) for a, b in zip(bases, bases[1:])) <= 75.0, nome
    assert est[-1].to_dict()["phase_excluded_days"], nome


@pytest.mark.parametrize("nome", list(_CENARIOS_FASE))
def test_fase_marcada_nao_pior_que_sem_marcar(resultados, nome):
    marcado = resultados[nome][1]["obs"]
    sem = resultados[nome + " (sem marcar)"][1]["obs"]
    assert abs(marcado - GASTO_REAL) <= abs(sem - GASTO_REAL), nome
