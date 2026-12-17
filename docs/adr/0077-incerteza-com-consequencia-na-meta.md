# ADR 0077: Contexto da pesagem, incerteza com salto de kcal/kg e faixa do balanço real na meta (`adaptive-v5.2`, issue #547)

- **Status**: Aceita, 2026-12-17. Código na branch da #547 (worktree `C:\muscle_fit-wt\trend-547`), ainda sem merge. Decisão do usuário em 17/12 (#547). Complementa a [ADR 0076](0076-adaptive-v5-sem-ancora-da-formula.md) (v5.1) e não a substitui na parte da mistura.
- **Data**: 2026-12-17
- **Issue**: #547 (esta entrega). Fora de escopo: importação de histórico externo (issue #550).
- **Relaciona-se a**: [ADR 0042](0042-estimador-adaptativo-v3.md) (estimador, incerteza em kcal); [ADR 0043](0043-eventos-de-plano-no-estimador-adaptativo.md) (degrau por evento); [ADR 0044](0044-fases-refeed-e-diet-break.md) (fases fora da regressão); [ADR 0076](0076-adaptive-v5-sem-ancora-da-formula.md) (mistura sem âncora, v5.1). Mapa: `docs/motores/FONTES_DA_VERDADE.md` §3.7, §93, §94 (bloco "Lote #547 v5.2"). Código: `api/app/domain/nutrition/weight_trend.py` (`_context_priors`, `_wls_beta`, `_clock_distance`, constantes `OFF_HOUR_MINUTES`, `OFF_HOUR_VARIANCE_FACTOR`, `POST_WORKOUT_VARIANCE_FACTOR`, `CONTEXT_MIN_TIMED_READINGS`); `api/app/domain/nutrition/adaptive_energy.py` (`_advance`, constantes `KCAL_PER_KG_JUMP_DAYS` e `KCAL_PER_KG_JUMP_THRESHOLD`, `ALGORITHM_VERSION = "adaptive-v5.2"`); `api/app/domain/nutrition/daily_target.py` (`target_balance_range`, `BalanceRange`); `api/app/domain/nutrition/labels.py` (`target_balance_range_public`); `api/app/nutrition_days.py` (`target_balance_range_block`).

## Contexto

A v5.1 ([ADR 0076](0076-adaptive-v5-sem-ancora-da-formula.md)) tirou a base da âncora na fórmula, mas deixou dois problemas da #547 sem solução:

1. **Pesagem fora do padrão pesa igual às demais.** A inclinação da janela (OLS sobre as pesagens usadas, [ADR 0042](0042-estimador-adaptativo-v3.md)) trata toda pesagem como igualmente confiável. Pesagem em horário atípico e pesagem logo após treino tendem a ter variância maior (água, glicogênio, composição do momento). No histórico medido há poucos dados com contexto: só 2 dias do usuário de referência têm contexto gravado hoje (migração 141, `body_composition.weigh_context`, `WEIGH_CONTEXTS` = `post_workout`).
2. **A incerteza exibida não reage a mudanças grandes do gasto.** Quando a base sobe ou cai de forma rápida em kcal por kg de tendência, a tela continuava mostrando a mesma precisão.

Além disso, o usuário precisava saber se o sentido do plano (cortar, manter, ganhar) se sustentava diante da incerteza do gasto do dia. A meta isolada não diz isso.

### O que foi testado e descartado (limite estatístico)

- **Detector de platô e degrau (v6).** Abandonada em 17/12 por decisão do usuário. Varredura com janelas 7/14/28/42: nenhum ponto cumpriu platô ≤ 14 dias e degrau de ±150 kcal em ≤ 21 dias. O detector perfeito leva 17 dias no platô. Pelo GLS, 20 de 40 sementes ficam em ±150 aos 14 dias. Não há código da v6 nesta entrega.
- **Tendência robusta (Huber/IRLS).** Descartada: no replay real piorou a base em +40 kcal sobre a v5.1 e descarta o repique final, que é justamente o sinal que interessa.
- **Outras retas robustas (Theil-Sen, Siegel).** Nenhuma reta (OLS, Huber, Theil-Sen, Siegel) chegou à inclinação compatível com o alvo do usuário.
- **Alvo de balanço por subperíodo como sinal.** Não se distingue da base com 95% de confiança: z de 1,46 e 1,80, em subperíodos de 9 e 16 dias.
- **Aviso de divergência acionável.** Descartado porque dispara em cerca de 80% dos dias: aviso que aparece na maioria dos dias não informa.
- **Importação de histórico externo.** Fora desta entrega (issue #550).

Como a v5.1 moveu a base em −38 kcal no dia da medição (ADR 0076), o resíduo que sobrou é pequeno, mas a convergência do alvo não tinha sinal confiável para ser lida na inclinação.

## Alternativas consideradas

| Alternativa | Decisão | Motivo |
|---|---|---|
| v6 com janelas 7/14/28/42 e detector de platô e degrau | Abandonada | Limite estatístico (acima): nenhum ponto da varredura cumpriu os critérios |
| Regressão robusta (Huber/IRLS) | Descartada | Piorou a base em +40 kcal no replay real e descarta o repique final |
| Theil-Sen, Siegel | Descartadas | Nenhuma reta chegou à inclinação compatível com o alvo do usuário |
| Pesos por contexto em WLS, peso a priori 1/fator | **Escolhida** | Com contexto neutro é o OLS da v5.1 bit a bit; só pesagem marcada muda |
| Aviso de divergência entre base e alvo | Descartada | Dispara em cerca de 80% dos dias |
| Faixa do balanço com gasto ± incerteza, sem aviso | **Escolhida** | Mostra a incerteza sem mover a base e sem alarmar o usuário |
| Incerteza com salto de kcal/kg somado em quadratura | **Escolhida** | Só o excesso sobre o limiar entra; sem o excesso, a incerteza não muda |

## Decisão

- **(a) Contexto da pesagem em `weight_trend`.** A inclinação vira mínimos quadrados PONDERADOS (WLS) com peso a priori 1 / fator de variância de cada dia (`_context_priors`, `_wls_beta`). Pesagem a mais de `OFF_HOUR_MINUTES` = 180 min do horário de referência (distância circular em 24 h, `_clock_distance`) recebe fator `OFF_HOUR_VARIANCE_FACTOR` = 4,0. Pesagem `post_workout` recebe `POST_WORKOUT_VARIANCE_FACTOR` = 4,0. A referência é a pesagem com menor soma de distâncias circulares às demais, exigindo `CONTEXT_MIN_TIMED_READINGS` = 5 horários. Dia com várias pesagens usa a média dos fatores. Com todos os pesos 1 (sem contexto ou contexto neutro), o caminho é o OLS da v5.1, literalmente.
- **(b) Erro-padrão.** O erro-padrão é o do OLS com os resíduos NÃO ponderados em torno da reta WLS, nunca abaixo do OLS.
- **(c) Incerteza com salto de kcal/kg em `adaptive_energy._advance`.** `kcal_por_kg` = base ÷ tendência de peso. Se o módulo da diferença para o valor de `KCAL_PER_KG_JUMP_DAYS` = 7 dias antes excede `KCAL_PER_KG_JUMP_THRESHOLD` = 2,5 kcal/kg, o excesso × tendência em kcal entra em quadratura na incerteza exibida. Só o excesso entra. A base não se move.
- **(d) Faixa do balanço real em `daily_target.target_balance_range`.** O balanço do dia é gasto − meta (positivo = déficit). A faixa é `gasto ± incerteza − meta`. Folga = `strategy.MAINT_TOLERANCE_SHARE` (5%) × gasto, a mesma banda de manutenção do dono `strategy`, sem constante nova. Status: `crosses` se a ponta desfavorável passa de zero; `near_maintenance` se ela fica dentro da folga; `ok` no resto. Em plano de manutenção, ou dia de fase de manutenção (`MAINTENANCE_KCAL_PHASES`), o status é sempre `ok` e a faixa só é exibida. Sem meta, sem gasto ou sem incerteza (plano não adaptativo), não há faixa.
- **(e) Exposição.** Rótulos em `labels.target_balance_range_public`; bloco pronto por `nutrition_days.target_balance_range_block` em `GET /nutrition/today`, `GET /dashboard` e `GET /days/{date}`. O frontend só exibe, pelo componente `TargetBalanceRange`, no card de hoje (`NutritionTodayCard`), no `TargetVsIntakeCard` do desktop e no diário mobile (`MobileTargetVsIntake`). Não calcula nada.
- **(f) Versão.** `ALGORITHM_VERSION = "adaptive-v5.2"`. Metas adaptativas não congeladas são regravadas na leitura, por causa do hash das entradas (ADR 0042, decisão m). Metas congeladas não mudam.

## Trade-offs

- **Ganha.** O contexto da pesagem entra sem mexer na base quando ele é neutro. A incerteza mostra quando o gasto mudou depressa. O usuário vê se o sentido do plano se sustenta, sem aviso que dispare toda hora.
- **Paga.** Três defaults de desenho (fator 4, 180 min, 2,5 kcal/kg/7 dias) não foram calibrados com dados de usuário. Eles devem ser confirmados nos sintéticos da #547. A faixa é mais larga que a meta, então pode parecer mais incerta do que é em dias com gasto estável.
- **Paga.** A base continua presa ao adaptativo aprendido (ADR 0076). A v5.2 não corrige o viés residual; ele fica para a convergência prevista abaixo.

## Consequências

**Convergência projetada.** A base projetada chega à faixa do alvo em cerca de 8 dias (por volta de 25/12/2026), quando a queda de 26/11 a 06/12 sai da janela de 28 dias. A conferência no replay nessa data está registrada na issue #547. Se a base não convergir naquela data, a issue reabre. Esta ADR não declara a convergência como medida.

**Código e testes.** `weight_trend.py` (WLS, `_context_priors`, `_clock_distance`), `adaptive_energy.py` (`_advance`, `ALGORITHM_VERSION`), `daily_target.py` (`target_balance_range`), `labels.py`, `nutrition_days.py`, frontend `TargetBalanceRange.tsx` e os testes correspondentes em `api/tests/unit/` (motor e serviço de nutrição). Esta ADR não registra a execução desses testes: o resultado da guarda e dos unitários fica no relatório da entrega.

**Dependência de produção.** A migração 141 (`body_composition.weigh_context`, PR #548) é pré-requisito. `_COMPOSITION_SQL` (`nutrition_targets_service`) passa a ler a coluna, e sem ela a consulta falha (MySQL 1054), derrubando a leitura de composição e o cálculo da meta. O deploy desta mudança precisa de `RUN_DB_MIGRATIONS=true` com a 141 incluída, ou de a 141 já estar aplicada. No `deploy-producao.yml`, o `migrate` roda antes do `update-function-code` das Lambdas da aplicação. Depois do deploy, confira a coluna por leitura (`information_schema`).

**Mapa.** `docs/motores/FONTES_DA_VERDADE.md` §3.7 (faixa e contexto), §93 (regra do contexto da pesagem), §94 (bloco "Lote #547 v5.2").

**Impacto em produção.** Medido só em deltas, com um usuário de referência, sem identificação:
- A base não muda: é idêntica à da v5.1 quando o contexto é neutro. Só 2 dias do histórico têm contexto gravado hoje, e a base do restante não se altera.
- A incerteza exibida alarga entre 0 e +51 kcal nos dias em que o salto de kcal/kg supera o limiar. Fora desses dias, nada muda.
- Nova faixa do balanço na tela (`TargetBalanceRange`), sem aviso.
- `ALGORITHM_VERSION` muda para `adaptive-v5.2`; as metas adaptativas não congeladas são regravadas na leitura com a mesma base.
- Depende da migração 141 em produção, como acima. Deltas medidos por replay no DEV com cópia dos dados de produção (só leitura), v5.1 contra v5.2, de 22/11 a 17/12.

## Status

Aceita em 2026-12-17. Código na branch da #547, sem merge. Parâmetros de desenho sem calibração. Convergência projetada para cerca de 25/12, conferência registrada na issue #547; se não convergir, a issue reabre.
