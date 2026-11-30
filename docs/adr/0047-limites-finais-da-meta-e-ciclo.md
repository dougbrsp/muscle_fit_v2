# ADR 0047: Limites finais da meta e amplitude do ciclo de carboidrato (issue #385, lote L94)

- **Status**: Aceita, 2026-11-30. O código está na branch `feat/limites-finais-meta-l94-v3` e ainda não foi promovido a produção.
- **Data**: 2026-11-30
- **Relaciona-se a**: issue #385 (§8); ADR 0041 (modo percentual); ADR 0044 e 0045 (fases); ADR 0046 (revisão semanal); `docs/motores/FONTES_DA_VERDADE.md` (bloco "Lote L94"); `docs/nutricao/CALCULOS_NUTRI.md` §3.5 e §3.5.1.

## Contexto

Decisão do usuário (2026-11-30): nenhum dia pode ter déficit acima de 20% do gasto previsto. O ciclo de carboidrato reduz a amplitude até caber e explica; a média semanal é preservada quando couber; quando nada couber, o conflito fica visível. O bulking tem o próprio teto de superávit. A TMB continua protegendo a meta-base.

Antes, o teto de 25% valia só para a meta-base. O ciclo de carboidrato (e a manutenção com ajuste negativo, o refeed e o diet break) podia produzir um dia final com déficit maior que o teto, sem aviso.

Pontos verificáveis no código:
- `api/app/domain/nutrition/strategy.py`: `CUT_MAX_DEFICIT_SHARE`, `daily_kcal_limits`, `LIMIT_DAILY_DEFICIT_CAPPED`.
- `api/app/domain/nutrition/carb_cycling.py`: `cycle_swing_scale`, `LIMIT_CYCLE_AMPLITUDE_REDUCED`, `LIMIT_DAILY_LIMIT_CONFLICT`.
- `api/app/domain/nutrition/macros.py`: `apply_daily_kcal_limits`, `LIMIT_DAILY_SURPLUS_CAPPED`, `LIMIT_WEEKLY_BUDGET_ADJUSTED`.
- `api/app/domain/nutrition/plan.py`: `check_cycle_floors`.
- `api/app/domain/nutrition/daily_target.py` e `labels.py`: composição do dia e rótulos das limitações.
- Teste: `api/tests/unit/test_nutrition_limites_finais_meta.py`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Proteção do dia | Teto único de déficit sobre o gasto previsto do dia, reduzindo a amplitude do ciclo | Piso de TMB por dia | O piso por dia é remendo, já recusado; a TMB segue protegendo só a meta-base |
| Dia fora do limite | Reduzir a amplitude, corrigir o carboidrato e mostrar a limitação | Só avisar | Aviso sem correção deixa o dia fora do limite decidido pelo usuário |

## Decisão

- **Teto único.** `strategy.CUT_MAX_DEFICIT_SHARE` passa de 0,25 para 0,20. Vale para a meta-base, para a meta final de cada dia (toda estratégia: manutenção com ajuste negativo, refeed, diet break), para a validação de edição nova, para a revisão semanal e para a projeção de ritmo.
- **Superávit.** O limite diário de superávit só existe no bulking (`BALANCE_SURPLUS_MAX_SHARE`).
- **Dono dos limites do dia.** `strategy.daily_kcal_limits`.
- **Amplitude do ciclo.** `carb_cycling.cycle_swing_scale` calcula o fator semanal de amplitude. Com base fixa, preserva a média semanal. Com a base já no teto, o fator é 0 e a semana fica achatada.
- **Correção final.** `macros.apply_daily_kcal_limits` corrige só o carboidrato, que nunca fica negativo. Proteína e gordura configuradas nunca são alteradas; com gramas manuais, o resultado é `daily_limit_conflict`.
- **Limitações novas.** `cycle_amplitude_reduced`, `daily_deficit_capped`, `daily_surplus_capped`, `weekly_budget_adjusted`, `daily_limit_conflict`.
- **Aviso ao salvar.** `plan.check_cycle_floors` avisa quando o ciclo não cabe.
- **Bloqueio `cycle_kcal_below_minimum`.** O dia do ciclo abaixo de 800 kcal (`manual_targets.KCAL_BLOCK_MIN`) só bloqueia quando o gasto é menor que 1000 kcal (0,8 × gasto < 800). Acima disso, o plano com gramas manuais fora do teto e ciclo tem o ciclo achatado (fator 0) e nenhum dia fica abaixo da base. A base manual abaixo de 800 kcal continua bloqueada (`plan.check_plan_manual_targets`).
- **Compatibilidade.** Planos já salvos com parâmetro entre 0,20 e 0,25 continuam calculando, com clamp; só a edição nova é recusada.
- **Versão.** `ENGINE_VERSION` = `nutrition-v9`.

## Trade-offs

- A decisão protege cada dia, ao custo de achatar o ciclo e de mexer na meta de planos já existentes.
- Corrigir só o carboidrato mantém as metas de proteína e gordura configuradas, mas o dia pode ficar em conflito quando elas já superam o limite.

## Consequências

- O ritmo padrão (0,7% por semana) bate no teto com gasto baixo: a meta sobe e a revisão semanal fica em "no limite" (`checkin_at_strategy_limit`).
- Com dias baixos acima do teto, o ciclo perde amplitude: o dia alto desce e o dia baixo sobe.
- A média semanal com base variável (adaptativo, treino somado) pode ficar abaixo do configurado; a diferença é informada.
- Planos manuais com ciclo antes RECUSADOS ao salvar ou publicar (`cycle_kcal_below_minimum`) agora salvam e publicam com os avisos `cycle_amplitude_reduced` e `daily_limit_conflict` (e `cycle_kcal_below_bmr` quando abaixo da TMB).

## Impacto em produção

Medido na cópia de produção do DEV (2026-11-30), de forma qualitativa: o plano de cutting com ciclo do usuário de teste manteve a média de duas semanas praticamente igual, com o ciclo achatado e os dias sem treino previsto no teto. Leitura de produção pendente antes de promover: contar planos por ritmo ou percentual com déficit acima de 20% do gasto e manutenção com ajuste negativo; planos manuais com ciclo cujo dia baixo ficaria abaixo de 800 kcal (antes recusados, agora salvam com avisos); planos de bulking com `surplus_share` acima do teto de superávit. Sem migração.

## Limitações abertas

- O arredondamento não é feito pelo motor, então não há diferença de arredondamento a informar.
- A asserção do bulking nos testes é disjuntiva.
