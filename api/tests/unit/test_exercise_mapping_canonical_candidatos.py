"""`candidatos_de_reclassificacao` e `linha_do_pool` (#453): estimativa pura
da previa do import, pelo matcher do dono (`exercise_mapping_canonical`)."""

from __future__ import annotations

from app import exercise_mapping_canonical as canon


def _linha(ident, nome, grupo="Anterior de coxas", aliases=(), keywords=None):
    row = {"id": ident, "exercise_name": nome, "keywords": keywords, "primary_group": grupo}
    return canon.linha_do_pool(row, list(aliases), [])


def _lanc(*nomes):
    return [{"id": i, "original_name": nome} for i, nome in enumerate(nomes, start=1)]


def test_conta_quem_casa_com_o_rascunho_e_ignora_quem_nao_casa():
    rascunho = _linha("rascunho", "Leg Press 40°")
    out = canon.candidatos_de_reclassificacao(rascunho, _lanc("Leg Press 40°", "Supino reto"), [])
    assert out["capturariam"] == 1
    assert out["exemplos"] == ["Leg Press 40°"]  # so o nome: sem id nem dado de usuario
    assert out["lancamentos_sem_vinculo_analisados"] == 2
    assert out["teto"] == canon.MISSING_RECLASSIFY_LIMIT == 20000
    assert out["no_pool"] is True


def test_lancamento_que_casa_melhor_com_exercicio_do_pool_nao_conta():
    pool = [_linha(7, "Supino reto")]
    rascunho = _linha("rascunho", "Supino reto com pausa", grupo="Peitoral", keywords="supino")
    out = canon.candidatos_de_reclassificacao(rascunho, _lanc("Supino reto"), pool)
    assert out["capturariam"] == 0


def test_grupo_outros_fica_fora_do_pool_e_nada_e_capturado():
    assert _linha("rascunho", "Leg Press 40°", grupo="Outros") is None
    assert _linha("rascunho", "Leg Press 40°", grupo=None) is None
    out = canon.candidatos_de_reclassificacao(None, _lanc("Leg Press 40°"), [])
    assert (out["capturariam"], out["no_pool"]) == (0, False)


def test_alias_e_chave_forte_do_rascunho():
    rascunho = _linha("rascunho", "Leg Press 40°", aliases=["Leg 40 graus"])
    out = canon.candidatos_de_reclassificacao(rascunho, _lanc("Leg 40 graus"), [])
    assert out["capturariam"] == 1


def test_respeita_o_teto_de_lancamentos_analisados(monkeypatch):
    monkeypatch.setattr(canon, "MISSING_RECLASSIFY_LIMIT", 3)
    rascunho = _linha("rascunho", "Leg Press 40°")
    out = canon.candidatos_de_reclassificacao(rascunho, _lanc(*["Leg Press 40°"] * 5), [])
    assert (out["lancamentos_sem_vinculo_analisados"], out["capturariam"], out["teto"]) == (3, 3, 3)


def test_exemplos_param_no_corte(monkeypatch):
    monkeypatch.setattr(canon, "RECLASSIFY_PREVIEW_EXAMPLES", 2)
    rascunho = _linha("rascunho", "Leg Press 40°")
    nomes = ["Leg Press 40°", "LEG PRESS 40°", "leg press 40°"]
    out = canon.candidatos_de_reclassificacao(rascunho, _lanc(*nomes), [])
    assert (out["capturariam"], out["exemplos"]) == (3, nomes[:2])


def test_exemplos_sao_nomes_distintos():
    rascunho = _linha("rascunho", "Leg Press 40°")
    out = canon.candidatos_de_reclassificacao(rascunho, _lanc(*["Leg Press 40°"] * 4), [])
    assert (out["capturariam"], out["exemplos"]) == (4, ["Leg Press 40°"])


def test_lancamentos_sem_vinculo_pagina_ate_o_teto():
    chamadas = []

    def fake_query(sql, params):
        chamadas.append(params)
        inicio = params[0] - 1 if len(params) == 2 else 100
        lote = params[-1]
        return [{"id": inicio - i, "original_name": f"x{inicio - i}"} for i in range(lote)]

    out = canon.lancamentos_sem_vinculo(query_fn=fake_query, limit=5, page_size=2)
    assert [r["id"] for r in out] == [100, 99, 98, 97, 96]
    assert chamadas == [(2,), (99, 2), (97, 1)]
