# ADR 0078: Proposta de ciclo de carbo pelo tempo planejado do Modelo (issue #552)

- **Status**: Aceita, 2026-12-17
- **Data**: 2026-12-17
- **Issue**: #552
- **Relaciona-se a**: [ADR 0029](0029-ciclo-de-carboidratos-com-compensacao-em-gordura.md) (ciclo de carbo, dono `carb_cycling.py`); [ADR 0048](0048-treino-previsto-na-meta-do-dia.md) (treino previsto, mesmo estimador de minutos); [ADR 0070](0070-rotacao-por-ciclo.md) (ciclo como sequência do Modelo, não como calendário). Mapa: `docs/motores/FONTES_DA_VERDADE.md`, linha do ciclo de carbo (§3.6). Código: `api/app/domain/nutrition/carb_cycling.py` (`TEMPLATE_CYCLE_TOLERANCE_SHARE`, `day_kinds_from_planned_load`), `api/app/domain/nutrition/plan.py` (`propose_cycle_from_template`), `api/app/nutrition_plans.py` (`cycle_days_from_template`).

## Contexto

O botão "puxar do Modelo" marca alto, normal ou baixo cada dia da semana a partir do Modelo de Ficha atribuído. Antes desta decisão, a marcação usava só *há treino ou não há treino* (`day_kinds_for_week`). Um Modelo que treina todos os dias caía em semana toda normal, e o botão não propunha ciclo. Um Modelo com dias de treino de duração muito diferente (um dia curto e um longo) também saía igual, porque a regra não olhava a duração.

O tempo de cada dia já existe no dono do treino previsto: `periodization/time_estimate.estimate_slot_time` (com o cardio, descanso = 0), usado por `nutrition_plans.py::cycle_days_from_template`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Medida do dia | Minutos planejados por dia (`estimate_slot_time`, com o cardio) | Só dia de treino ou descanso (regra anterior) | Não distingue um dia curto de um longo; ignora o que o Modelo planeja |
| Referência | Desvio relativo à média dos 7 dias | Limiar absoluto em minutos | A média acompanha o volume do Modelo; um limiar fixo exigiria calibração por usuário |
| Tolerância | 10% (`TEMPLATE_CYCLE_TOLERANCE_SHARE`), interpolada nos rótulos | Qualquer diferença vira ciclo | Dia dentro de ±10% da média não tem diferença que justifique carbo diferente |
| Conversão de RPE e fadiga planejados em gasto | Fora | Converter RPE em kcal | Não há regra no motor que converta RPE em gasto; inventar uma seria regra fora do dono |
| Amplitude | Mantém a de sempre (±25%, `CARB_CYCLE_SWING_SHARE`) | Amplitude proporcional ao desvio | Mantém a distribuição semanal do ciclo (soma 7 × alvo) sem nova regra |

## Decisão

- **(a) Medida.** Cada slot de treino soma `estimate_slot_time` em minutos no seu dia da semana; descanso vale 0. A carga do dia é a soma dos slots.
- **(b) Classificação.** `day_kinds_from_planned_load`: o desvio `carga ÷ média − 1` acima de +10% é alto; abaixo de −10% é baixo; dentro (inclusive a borda) é normal. Semana com média zero ou toda dentro da tolerância fica normal (sem ciclo).
- **(c) Proposta.** `propose_cycle_from_template` (`domain/nutrition/plan.py`) devolve `CycleDays`. Sem como mapear os dias da semana, a proposta é `None` e a rota explica em `notes`.
- **(d) Uso.** Só o botão "puxar do Modelo" (`GET /cycle-days/from-template`) usa a proposta. A rota só lê. O usuário revisa e salva o plano pelo fluxo normal; nada é gravado antes disso, e metas existentes não mudam.

## Trade-offs

- **Compatibilidade.** Treino e descanso com sessões iguais e descanso zero dão o mesmo resultado de antes: os dias de treino saem altos e os de descanso baixos, como em `day_kinds_for_week` (a igualdade é conferida no teste `api/tests/unit/test_nutrition_ciclo_volume_planejado_552.py`). Modelo que treina todo dia continua sem ciclo, como antes.
- **Caso que muda.** Numa semana mista, um dia de treino curto pode sair baixo. Exemplo ilustrativo: Seg 60, Ter 90, Qua 45, Qui 60, Sex 60, Sáb 90, Dom 45 minutos. A média é de cerca de 64 min; Ter e Sáb ficam altos (+40%), Qua e Dom ficam baixos (−30%), e Seg, Qui e Sex ficam normais.
- **Limite do cardio.** O tempo do cardio entra no estimador de minutos, mas a kcal do treino previsto usa um MET único de 3,5 (`met_for_session(None)`, `DEFAULT_STRENGTH_MET`, `energy_expenditure.py`) sobre todos os minutos. Um Z2 longo tende a ficar subestimado nessa kcal. A proposta não calcula kcal, então só o gasto do treino previsto carrega esse limite; a classificação usa minutos.
- **RPE e fadiga planejados.** Ficam fora. Não há regra que converta RPE em gasto, e a proposta é só de tempo.

## Consequências

- **Código.** `carb_cycling.py` ganhou `TEMPLATE_CYCLE_TOLERANCE_SHARE` e `day_kinds_from_planned_load`. `plan.py::propose_cycle_from_template` e `nutrition_plans.py::cycle_days_from_template` passaram a usar o tempo planejado. `propose_day_kinds` ficou sem chamador em produção (só testes); `day_kinds_for_week` segue como regra da meta (`daily_target.py`).
- **Mapa e guarda.** `docs/motores/FONTES_DA_VERDADE.md` (linha do ciclo de carbo) registra a função, a constante e o consumo de `estimate_slot_time`. Guarda `test_guarda_fontes_da_verdade.py` executada: 542 passed.
- **Amplitude.** Continua discreta (±25%). Um dia alto ou baixo não escala com o desvio em minutos.
- **Impacto em produção.** Medido em 2026-12-17 por leitura de produção (só SELECT). Foram executadas localmente as mesmas funções do endpoint (`resolve_active_template_id`, `get_template_if_assigned`, `estimate_slot_time`, `propose_cycle_from_template`), com a regra antiga dada por `day_kinds_for_week`. Resultados:
  - 3 Modelos atribuídos e ativos.
  - 2 mudam de proposta e 1 fica igual.
  - 1 passa de "sem ciclo" para "com ciclo": é o Modelo de 7 dias de treino.
  - Nenhum passa de "com ciclo" para "sem ciclo".
  - 4 de 15 dias de treino passam a sair baixos, distribuídos em 2 Modelos. São sessões mais curtas que a média, que antes eram altas por terem treino.
  - Nenhum dia que era alto vira normal.

  Ressalvas: a amostra é pequena; só a proposta do botão muda. Nada é gravado sem o usuário salvar, e nenhuma meta existente muda.
</content>
