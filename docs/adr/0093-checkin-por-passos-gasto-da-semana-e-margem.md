# ADR 0093: Check-in por passos, gasto da semana e margem de erro

- **Status**: Aceita, 2026-12-28.
- **Data**: 2026-12-28
- **Issues**: #696 (a janela de 56 dias fica para a #663)
- **Relaciona-se a**: ADR 0046 (revisão semanal no adaptativo), ADR 0085 (equilíbrio semanal), ADR 0088 (divergência entre gasto estimado e implícito; a conta do erro da inclinação vem dela). Issue #663 (janela maior, em 26/01/2027).
- Código: `api/app/domain/nutrition/weekly_checkin.py` (`_week_spend`, `_day_macros`, `_propose`, `_weight_rate_margin`, `evaluate_week`, `_builder_args`, `SCOPE_WEEK_AVERAGE`, `REASON_WITHIN_WEIGHT_MARGIN`), `api/app/domain/nutrition/expenditure_check.py` (`weight_slope_standard_error`, `CHECK_MARGIN_Z`), `api/app/domain/nutrition/labels.py` (`CHECKIN_SCOPE_LABELS` e os textos dos motivos), `api/tests/unit/test_nutricao_checkin_neat_696.py`.

## Contexto

No plano por passos (`neat_steps`), quando havia correção a fazer, o check-in semanal respondia "no limite da estratégia" em vez de propor o ajuste. O ajuste era calculado sobre um dia sem treino (`_base_tdee`), cuja meta já está no piso. A tela do "antes e depois" usava esse mesmo dia.

O motivo "no limite" saía nos dois sentidos, inclusive quando a faixa não impedia nada. Além disso, o veredito comparava o ritmo do peso com a meta sem considerar o erro da balança. Com 14 dias de balança, ele alternava de uma semana para a outra. No DEV, com a cópia de produção de 27/12, as duas últimas semanas saíram em sentidos opostos: uma "abaixo do ritmo", a outra "acima do ritmo, no limite".

## Alternativas consideradas

- **(a) Só trocar a base, sem margem.** Recusada. O veredito continuaria reagindo ao ruído da balança, e o ajuste mudaria de uma semana para outra por causa de 14 pesagens.
- **(b) Conversão própria, com recuo iterativo do passo até o efeito bater com o pedido.** Recusada. No ritmo do plano vigente, dava o mesmo resultado. Tinha mais código e propunha valores abaixo do mínimo.
- **(c) Janela de 56 dias agora.** Adiada para a #663, em 26/01/2027. Uma correção por vez.

## Decisão

1. **Gasto do ajuste.** No plano por passos sem gramas manuais, o ajuste sai do gasto médio da semana avaliada, e não de um dia sem treino. `_week_spend` lê o gasto gravado de cada dia da semana. Dia sem gasto recebe a média dos demais. Sem nenhum gasto, vale o dia sem treino, como antes. O efeito mostrado é a média das metas dos 7 dias, cada uma com o seu gasto, os seus pisos e o seu tipo de dia no ciclo (`SCOPE_WEEK_AVERAGE`, rótulo "Média da semana"). Planos com gramas manuais seguem pelo dia sem treino nesta parte.

   A condição é o plano por passos, e não o equilíbrio semanal. Com equilíbrio semanal ou sem, a meta de cada dia parte do gasto desse dia (ADR 0085). Por isso a proposta precisa partir do mesmo gasto. A condição é `is_neat`, que não depende do equilíbrio semanal.

2. **Margem de erro.** No plano por passos, quando o veredito medido não é "no ritmo", a margem é 95% da inclinação do peso nas pesagens dos 14 dias: `CHECK_MARGIN_Z` × `weight_slope_standard_error` × 7 (`_weight_rate_margin`). Se o desvio do ritmo não passa dessa margem, o veredito sai "Inconclusivo", com o motivo `checkin_within_weight_margin`, e as metas ficam. Com menos de 5 pesagens (`SLOPE_SE_MIN_READINGS`), não há margem, e a semana conta como dentro dela. A margem vale também na semana com troca de estratégia.

   A conta do erro-padrão da inclinação é a mesma do quadro "Gasto estimado × balança" (ADR 0088), mas o check-in não reaproveita o quadro inteiro. O quadro parte do último degrau de peso e soma o erro da ingestão. O check-in usa os 14 dias inteiros e só o erro da inclinação do peso.

   O veredito dentro da margem é "Inconclusivo", e não "No ritmo". A balança não sustenta nenhuma das duas afirmações. Dentro da margem, ela não mostra que o peso saiu do ritmo, e também não mostra que está no ritmo. "No ritmo" afirmaria que o plano funciona. "Abaixo" ou "Acima" pediriam um ajuste em cima de ruído. "Inconclusivo" diz que a semana não decide nada.

   Sem proposta, `checkin_within_weight_margin` é o primeiro motivo do "Inconclusivo". Na semana com troca de estratégia, o motivo dela (`checkin_strategy_changed_in_week`) vem depois. Com a proposta de alívio da bioimpedância, o motivo da margem não aparece.

   A correção pela bioimpedância não passa pela margem. Nesse caso, o veredito pode sair "Inconclusivo" junto com uma proposta que alivia o corte.

3. **Motivo certo.** Efeito menor que `MIN_KCAL_STEP` (50 kcal por dia) sai como `checkin_adjustment_below_minimum`, com o texto "dentro do ruído: nada muda", que fala da mudança nas metas. `checkin_at_strategy_limit` ("no limite") só sai quando a faixa da estratégia ou o piso de ingestão, calculado sobre o gasto médio, corta o movimento para menos de 50 kcal por dia.

4. **Aceite preserva o equilíbrio semanal.** Em todos os modos, `weekly_checkin._builder_args` repassa `weekly_balance`, `weekly_balance_floor_kcal` e `weekly_balance_cap_kcal`. Antes, aceitar uma proposta publicava o plano novo com a chave, o piso e o teto desligados.

## Trade-offs

- Ganha-se um veredito que não muda com o ruído da balança. Paga-se com poucas propostas: com 14 dias de balança, o ajuste deve sair raramente, e a janela maior fica para a #663.
- Um dia do ciclo preso no piso não se move, então a meta proposta pode ser menor que o pedido.
- Alívio abaixo de 50 kcal por dia não é proposto.

## Consequências

- A margem, o gasto da semana e o motivo "no limite" mudam só o plano por passos. O veredito fora do ritmo dentro da margem vira "Inconclusivo". A proposta parte do gasto da semana. A tela mostra "Média da semana" como escopo das metas antes e depois.
- Os itens 3 e 4 da Decisão valem em todos os modos: o texto "dentro do ruído" e o aceite com equilíbrio semanal.
- Planos adaptativos (ADR 0046) não mudam quanto à margem: a revisão adaptativa sai antes desse bloco em `evaluate_week`.
- Sem migração, sem infraestrutura e sem mudança de tela. `ENGINE_VERSION` (`nutrition-v9`, em `daily_target.py`) não muda, então nenhuma meta é recalculada.
- As metas do dia não mudam: nenhum arquivo do cálculo delas está no diff.
- A margem reusa `expenditure_check.weight_slope_standard_error`. Quem precisar da margem em outro lugar chama essa função, e não copia a conta (mapa §83 e guarda `divergencia_gasto`).
- Os testes estão em `api/tests/unit/test_nutricao_checkin_neat_696.py`. Cobrem o gasto da semana nos dois sentidos, a margem e seu motivo, a bioimpedância, o aceite e o resultado dos outros modos. Esta ADR não registra execução deles.

## Limites

- Dia preso no piso não se move: o efeito pode ser menor que o pedido.
- O alívio por perda de massa magra pode ficar abaixo de 50 kcal e não ser proposto. Antes, com o dia sem treino no piso, ele não saía em caso nenhum.
- Plano por passos com gramas manuais recebe a margem, mas o ajuste segue pelo dia sem treino.
- **Aceite no meio da semana:** com o equilíbrio semanal, os dias que já passaram ficam com a meta antiga, e a diferença deles vai para os dias restantes, dentro dos pisos. É o mesmo comportamento de publicar um plano no meio da semana. Aceitar na segunda não tem esse efeito.

## Impacto em produção

Medido no DEV, com cópia de produção de 27/12/2026, em memória. Não é repetível pelo repositório.

- **Alcance (leitura em 28/12):** 1 plano em vigor; 9 check-ins gravados, de 1 usuário, todos informativos, nenhum com proposta. O item 4 nunca chegou a acontecer.
- **Prazo:** o check-in da semana é gravado uma vez, às 00:01 de segunda, e não é refeito. Para valer no de 04/01, o deploy precisa sair antes das 00:01 desse dia. Depois disso, o primeiro com a regra nova é o de 11/01.
- **Reavaliação em memória das duas últimas semanas:** as duas saem "Inconclusivo", sem proposta, antes e depois. Antes, uma saía "abaixo do ritmo" e a outra "acima do ritmo, no limite". O desvio do ritmo foi de 73% e 23% da margem de erro.
- **Com o passo máximo forçado nessas semanas:** o corte propõe −122 e −113 kcal por dia na média da semana. O alívio responde "no limite", porque o ritmo do plano está perto do mínimo da faixa.
- **Na prática:** com 14 dias de balança, a proposta será rara. A avaliação com janela maior é da #663, em 26/01/2027.
- **Sem migração,** sem infraestrutura e sem mudança de tela. `ENGINE_VERSION` não muda, então nenhuma meta é recalculada.

## Reversão

Reverter este PR. Check-ins gravados continuam legíveis, mas o motivo novo aparece como código, sem texto. Com a versão anterior, aceitar uma proposta volta a desligar o equilíbrio semanal (item 4 da Decisão).
