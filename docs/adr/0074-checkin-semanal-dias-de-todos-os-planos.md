# ADR 0074: check-in semanal conta os dias dos dois planos quando o plano muda na semana

- **Status**: Aceita, 2026-12-16. Implementação na branch da issue #541 (worktree `C:\muscle_fit-wt\checkin-541`), ainda sem merge. Decisão do usuário em 16/12 (issue #541): contar os dias dos dois planos e a proposta ajustar o plano vigente. Estende a [ADR 0046](0046-revisao-semanal-no-adaptativo.md) e o §83 de `docs/motores/FONTES_DA_VERDADE.md` (lote N7, check-in semanal).
- **Data**: 2026-12-16
- **Issue**: #541
- **Relaciona-se a**: `api/app/domain/nutrition/weekly_checkin.py` (`CheckinDay.strategy`, `CheckinInputs.days`, `CheckinInputs.strategy_changed_in_week`, `_summary`, `evaluate_week`, `_adaptive_review`, `MISSING_PLAN_CHANGED_IN_WEEK`, `MIN_DAYS_UNDER_CURRENT_PLAN`), `api/app/nutrition_checkins.py` (`_build_inputs`, que preenche `plan_id` e `strategy` de cada dia), `api/app/nutrition_targets_service.py` (`read_targets`, que devolve a meta com o `plan_id` gravado), `api/app/domain/nutrition/labels.py` (rótulos dos códigos legados), `api/tests/unit/test_nutrition_weekly_checkin.py` (`test_plano_mudou_no_meio_da_semana_todos_os_dias_julgam`, `test_plano_mudou_com_poucos_dias_completos_segue_inconclusivo`, `test_troca_de_estrategia_na_semana_da_veredito_sem_proposta`), `api/tests/unit/test_nutrition_checkins_routes.py`.

## Contexto

O check-in avalia a semana fechada (segunda a domingo) e propõe novas metas (ADR 0046 e §83). Até aqui, o motor só julgava o ritmo com os dias da semana sob o plano VIGENTE (`plan_id`). Quando o plano era publicado ou aceito no meio da semana, os dias anteriores ficavam fora: se sobrassem menos de `MIN_DAYS_UNDER_CURRENT_PLAN` (5) dias sob o plano novo, o veredito saía `inconclusive` com o motivo `checkin_plan_changed_in_week`.

Na prática, a troca de plano é comum (ajuste de meta, aceite de um check-in anterior, republicação) e o resultado era uma semana inteira sem julgamento, mesmo com diário e pesagens completos. Medição de 16/12/2026, só por leitura: 7 check-ins de 1 usuário, dos quais 3 ficaram inconclusivos: 2 por `checkin_plan_changed_in_week` (semanas de 2026-11-02 e 2026-12-07) e 1 por `checkin_few_complete_days`.

Cada dia já grava a sua meta e o seu gasto, com o `plan_id` do plano que valia naquele dia (`read_targets`). Então a informação para julgar cada dia contra o próprio plano existe.

## Alternativas consideradas

1. **Manter o status quo** (só os dias do plano vigente, inconclusivo abaixo do mínimo). Descartada: deixa sem veredito semanas com dados completos, só porque o plano mudou.
2. **Avaliar os dois trechos da semana separadamente**, um veredito por plano. Descartada: pesagens e aderência de poucos dias dão tendência ruidosa; dois vereditos para uma semana confundem a tela e a proposta.
3. **Contar todos os dias e propor para o plano antigo também.** Descartada: o plano antigo já não vale; a proposta só faz sentido sobre o plano que está em vigor.
4. **Contar todos os dias (cada um contra a meta e o gasto do próprio plano) e propor ajustando o plano vigente.** Escolhida (decisão do usuário, 16/12).
5. **Contar todos os dias e não propor nada quando o plano mudou.** Não escolhida como regra geral, mas é o comportamento para a troca de ESTRATÉGIA (abaixo), porque o ajuste de um parâmetro da estratégia vigente não corrige a diferença de uma estratégia anterior.

## Decisão

1. **Todos os dias da semana com meta contam.** `weekly_checkin._summary` usa `inputs.week_days` inteiro. Meta, gasto e saldo de cada dia vêm do plano gravado naquele dia (`CheckinDay.plan_id`, preenchido por `nutrition_checkins._build_inputs` a partir de `read_targets`). O saldo planejado, a média de metas e a aderência são da mistura dos dias.
2. **O parâmetro `plan_days` foi removido** de `CheckinInputs`. O filtro por plano vigente sai do motor. O plano vigente (`plan_id`) continua sendo o alvo da proposta.
3. **Os mínimos não mudam:** `MIN_COMPLETE_DAYS` (5) dias completos entre os 7, e os mínimos de pesagens da §83. A troca de plano não reduz o mínimo.
4. **Códigos legados.** `MISSING_PLAN_CHANGED_IN_WEEK` (`checkin_plan_changed_in_week`) não é mais gerado. A constante `MIN_DAYS_UNDER_CURRENT_PLAN` e o rótulo em `labels.py` ficam para ler linhas já gravadas.
5. **Troca de ESTRATÉGIA na semana** (`CheckinInputs.strategy_changed_in_week`, a partir de `CheckinDay.strategy`, que vem de `load_published_plans`):
   - o veredito sai pela mistura dos dias, com o motivo `checkin_strategy_changed_in_week` (`REASON_STRATEGY_CHANGED_IN_WEEK`);
   - **sem proposta**: o parâmetro que a proposta mexe é o da estratégia vigente, que não corrige a diferença de dias de outra estratégia;
   - na manutenção, a direção do desvio vem do sinal do esperado (sem a direção de cutting/bulking);
   - **bioimpedância pulada** nessa semana.
   - Dia com plano que não está em `load_published_plans` fica com `strategy` None e conta como a mesma estratégia.
6. **Plano adaptativo.** A revisão do adaptativo (`_adaptive_review`, ADR 0046) não lê a troca de estratégia. Nele, a troca de estratégia ou de meta na semana já é tratada por `AdaptiveWeek.plan_event_in_week` (motivo `checkin_adaptive_plan_event_week`, sem proposta). `REASON_STRATEGY_CHANGED_IN_WEEK` não é gerado nesse caminho.
7. **Guarda e motor.** Nenhuma constante de faixa, tolerância ou passo mudou. A chave da guarda continua `checkin_semanal` (§83). Nenhuma regra nova fica na rota: ela só preenche `plan_id` e `strategy` de cada dia.

## Trade-offs

- **Semana mista.** Uma média de saldo entre dois planos é uma aproximação. Em troca, a semana volta a ter veredito e a aderência usa todos os dias completos que existem.
- **Proposta sobre o plano vigente.** Se o usuário mudou o plano no meio da semana, a proposta ajusta o plano novo a partir de uma semana que também teve o antigo. Isso é aceito: é o que a decisão do usuário pede, e o aceite segue as travas normais (plano vigente, expiração em 3 dias, D7).
- **Troca de estratégia fica sem proposta.** Uma semana assim sai só com o veredito. Mais conservador que a regra geral; evita proposta que mexe na estratégia errada.
- **Legado no código.** Constante e rótulo sem uso de geração. Removê-los quebraria a leitura de linhas gravadas antes de #541, então ficam.

## Consequências

- Semanas com troca de plano passam a ter veredito, em vez de `inconclusive` por `checkin_plan_changed_in_week`, desde que os dias completos mínimos existam.
- Check-ins já gravados não são reavaliados: a linha guarda a foto da geração (`inputs_json`, `result_json`). Só a próxima geração usa a regra nova.
- Sem migração, sem env, sem Lambda nova e sem mudança de rota ou de contrato. A tela já mostra o motivo pelo `labels.py`.
- Semana com menos de `MIN_COMPLETE_DAYS` dias completos segue inconclusiva, agora pelo motivo `checkin_few_complete_days`, sem o motivo de troca de plano.

## Impacto em produção

- **Medido por leitura em 16/12/2026** (só SELECT): 7 check-ins, de 1 usuário; 3 inconclusivos: 2 por `checkin_plan_changed_in_week` (semanas de 2026-11-02 e 2026-12-07) e 1 por `checkin_few_complete_days`.
- **Não medido nesta ADR:** o veredito e a proposta que essas duas semanas teriam com a regra nova. Isso exige reavaliar as entradas congeladas, o que não foi feito.
- Os check-ins gravados não mudam. Não há migração nem alteração de dados.
- A versão do motor de metas (`nutrition-v9`, `domain/nutrition/daily_target.py`) não é tocada: a mudança não altera a meta de nenhum dia.

## Referências

- Testes unitários do motor: `api/tests/unit/test_nutrition_weekly_checkin.py` (funções `test_plano_mudou_no_meio_da_semana_todos_os_dias_julgam`, `test_plano_mudou_com_poucos_dias_completos_segue_inconclusivo`, `test_troca_de_estrategia_na_semana_da_veredito_sem_proposta`).
- Testes de rota: `api/tests/unit/test_nutrition_checkins_routes.py` (asserções sobre `MISSING_PLAN_CHANGED_IN_WEEK` ausente de `missing_items`).
- Guarda: `api/tests/unit/test_guarda_fontes_da_verdade.py` (chave `checkin_semanal`, padrão de `MIN_DAYS_UNDER_CURRENT_PLAN`).
- Mapa: `docs/motores/FONTES_DA_VERDADE.md` §83.
- Execução dos testes desta curadoria: não rodada. A curadoria é só de documentação e não tem comando de teste disponível nesta tarefa.
