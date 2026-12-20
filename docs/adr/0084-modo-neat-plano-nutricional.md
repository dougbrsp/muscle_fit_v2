# ADR 0084: Modo NEAT por passos no plano nutricional (issue #591, fase 1)

- **Status**: Proposta, 2026-12-19
- **Data**: 2026-12-19
- **Issue**: #591
- **Relaciona-se a**: ADR 0082 (fator informado), mapa dos motores (`docs/motores/FONTES_DA_VERDADE.md`, linha "Modo NEAT por passos" e padrão `neat_kcal_por_passo`). Código: `api/app/domain/nutrition/neat.py` (dono do coeficiente, da faixa, da origem dos passos e das atividades que geram passos), `energy_expenditure.py` (dono do modo e do gasto do dia), `plan.py`, `daily_target.py`, `labels.py`, `__init__.py` (espelho), `api/app/nutrition_plans.py`, `api/app/nutrition_targets_service.py`, `api/app/request_models.py`, migração `api/db/migrations/145_nutrition_plans_kcal_per_step.py`.

## Contexto

Os modos atuais estimam a rotina fora do exercício por um fator × TMB. Quem mede os passos do dia tem um dado melhor do que um degrau de escala. O usuário pediu um modo em que o gasto do dia venha dos passos.

## Decisão

- Novo `TdeeMode.NEAT_STEPS` (`neat_steps`): gasto do dia = TMB + passos × kcal/passo + treino de força (mesma regra do explícito, líquido do repouso) + cardio do Intervals que NÃO gera passos. Caminhada, corrida, trilha e esteira (`intervals_activity_kind.STEP_PATTERNS`, por `neat.generates_steps`) ficam fora do cardio, com o motivo `counted_in_steps`, para nada contar duas vezes. **[Trecho superado pela correção #603: a atividade que gera passos agora entra pelo extra; ver a seção abaixo.]**
- Sem fator de atividade: `activity_factor_applies(neat_steps)` é falso e o plano recusa o fator informado.
- Coeficiente padrão (decisão do usuário, 19/12): 0,5 kcal/kg/km × peso × passada, passada = 0,415 × altura (`neat.default_kcal_per_step`, 4 casas). Ajustável: `nutrition_plans.kcal_per_step` DECIMAL(5,4), faixa 0,0050–0,1000, passo 0,0001, recusa sem arredondar; NULL = padrão. Origem `informed`/`default` no payload.
- Passos do dia por parâmetro (`neat.StepsInput`). Sem passos no dia: média dos registros dos 7 dias anteriores (janela `domain/steps.STEPS_AVG_WINDOW_DAYS`, dono de passos da #590; `source = avg7`, limitação `neat_steps_avg7`, nota na composição). Sem nenhum registro: gasto desconhecido e a meta não publica (`neat_steps_missing`). Sem peso ou altura e sem número informado: `neat_kcal_per_step_missing`.
- Composição pronta: `tdee.neat` (passos, origem, data do último registro, coeficiente, origem, kcal), `tdee.neat_label` e `tdee_breakdown` com base `bmr`, parcela `neat`, força e atividades; rótulos em `labels.py`.
- Ciclo de carboidratos: a base sem treino é TMB + passos; o treino segue a regra do explícito.
- Líquido × bruto (pedido do usuário, 19/12): a TMB entra inteira, então tudo o que se soma a ela é LÍQUIDO, acima do repouso.
  - O coeficiente kcal/passo é líquido (`neat.NEAT_COEFFICIENT_NATURE = 'net'`). Os 0,5 kcal/kg/km padrão são o custo líquido da caminhada; o bruto fica em torno de 0,8 a 1,0. O número informado também é lido como líquido.
  - Parcela bruta desconta o repouso da janela, TMB/1440 × minutos, pela regra única `activity_energy.net_of_resting_kcal` (via `energy_expenditure._net_kcal`). Não há fórmula nova.
  - A força por MET (MET × peso × horas) é bruta, porque inclui 1 MET de repouso (`MET_KCAL_CALORIE_MODE = gross`), e é descontada.
  - A kcal informada (sessão do app e atividades do Intervals) segue a ADR 0016: o campo do Intervals é `calories`, sem distinção entre ativa e total, e o padrão é ativa, que entra inteira. Uma correção manual `reclassify` para bruta desconta.
  - O desconto já valia no modo explícito (ADR 0008/0016); o NEAT usa a mesma regra. Os outros modos não mudam (replay).
  - Parcela bruta sem duração: entra como veio, com `rest_not_discounted` e a limitação `training_rest_not_discounted`.
  - Composição:
    - `tdee.neat.kcal_per_step_nature`;
    - `tdee.neat.activity_parcels`: `code`, `energy_nature` (`net`/`gross`), `gross_kcal`, `resting_discount_kcal`, `kcal` e `rest_not_discounted`;
    - em `tdee_breakdown.parts`, só no NEAT: `energy_nature`, `energy_nature_label` e `resting_discount_kcal`;
    - o `neat_label` cita a natureza de cada parcela.
- Fase 1: o provedor de passos do serviço (`nutrition_targets_service.load_steps_by_day`) devolve "sem dados" (comentário `shortcut:`) até o merge da #590, dona do dado de passos. O modo pode ser escolhido e salvo, mas só publica meta na fase 2.

## Correção #603: cardio que gera passos entra pelo extra

Excluir toda caminhada/corrida (`counted_in_steps`) subcontava: os passos do dia vêm do registro de passos, e uma corrida ou caminhada inclinada gasta bem mais do que `passos × kcal/passo`. Decisão do Tech Lead (19/12):
- No modo NEAT a atividade que gera passos deixa de ser excluída; o motivo `counted_in_steps` (`EXCLUDED_STEPS_COUNTED`) saiu do motor. Dias congelados pela #591 podem ainda trazer linhas com esse motivo no payload gravado (`items[].excluded_reason`); ficam só para exibição, com `EXCLUDED_STEPS_COUNTED_LEGACY` e o rótulo "Contada nos passos (regra anterior)". Soma só o **extra** = `min(líquido, max(0, líquido − crédito))`, com crédito = passos da sessão × kcal/passo do plano. Cardio sem passos segue integral; deduplicação, teto, confirmação e correção do usuário valem antes.
- Passos da sessão (dono `neat.step_session`): real = `average_cadence` (por perna, Intervals `raw_json`) × `CADENCE_LEGS` (2) × minutos em movimento; sem cadência, estimado por modalidade a `DEFAULT_WALK_STEPS_PER_MIN` (110) ou `DEFAULT_RUN_STEPS_PER_MIN` (170) × duração, com a marca `steps_estimated`. Sem duração, entra integral.
- Linha da atividade (só no NEAT): `activity_net_kcal`, `steps_credit_kcal`, `steps`, `steps_estimated`, `extra_kcal`; `net_kcal` da linha é o extra. Rótulos em `labels.STEP_SESSION_LABELS` (`labels.step_session` do bloco de atividades).
- Hash dos modos atuais idêntico: cadência e tempo em movimento ficam fora do `to_dict` do `ExtraActivity`; os campos novos só existem na linha NEAT. Limite: mudança só de cadência não muda o hash do dia.
- O SQL das extras lê `JSON_UNQUOTE(JSON_EXTRACT(raw_json, '$.average_cadence'))`.

## Correção #606: previsão do extra de cardio de hoje

Com o extra do #603, quem faz cardio com passos regularmente via a meta de hoje baixa até a sessão ser importada. Decisões do Tech Lead (20/12, comentário na issue #606):
- Dono `neat.py`: `CARDIO_FORECAST_HISTORY_WEEKS` (4), `CARDIO_FORECAST_MIN_REGULAR_DAYS` (3), `CARDIO_FORECAST_REGULAR_EXTRA_KCAL` (50), `cardio_forecast_history_dates`, `cardio_forecast_kcal`, `cardio_forecast_applies`, `cardio_forecast_day_extra` (extra de um dia do histórico), `reconciled_cardio_forecast` (recebe as linhas do extra e decide se há sessão real que gera passos) e `cardio_forecast_dismissal_state` (quando o dia expõe a dispensa). Histórico = os mesmos dias da semana das 4 semanas anteriores; padrão regular = extra acima de 50 kcal em pelo menos 3 dos 4 dias; previsão = a mediana dos 4 extras (dia sem sessão vale 0), nunca acima dela.
- Só o modo NEAT e só HOJE. Dias passados não têm previsão; os futuros já vêm do gasto previsto do equilíbrio semanal (#598), que inclui o cardio do histórico (com `tdee_override_kcal` a previsão não entra).
- O extra do histórico é refeito com o kcal/passo vigente do plano (`step_extra_kcal`), na mesma régua.
- Reconciliação: sessão real que gera passos importada no dia substitui a previsão (nunca somam). Ao virar o dia, o gasto recalculado fica sem ela e o equilíbrio semanal redistribui a diferença; a meta congelada não é regravada.
- Virada com o equilíbrio semanal (#598): o alvo da semana é a soma das metas BRUTAS recalculadas, e o dia passado é recalculado sem a previsão (`cardio_forecast_applies` só vale hoje); a meta congelada dele (com a previsão que recebeu) continua sendo o valor fixo do dia. O que o dia recebeu a mais sai dos dias em aberto. Exemplo medido em `test_previsao_de_ontem_expira_na_virada_e_o_equilibrio_redistribui` (manutenção, previsão 268,5 kcal na quarta, cardio não aconteceu): semana = 15.697 kcal nos dois cenários; quarta congelada 2.511 (sem previsão seria 2.242); quinta a domingo caem de 8.970 para 8.701 kcal (−269, cerca de −67 por dia) e a soma fecha em 15.697. Tirar a previsão do valor fixo faria o contrário: o excedente de ontem nunca seria recuperado.
- Composição: linha `cardio_forecast` "Extra de cardio previsto (estimado)" (`BREAKDOWN_CARDIO_FORECAST`, rótulo em `labels.py`), separada do extra realizado; `target.tdee.neat.cardio_forecast_kcal` e parcela líquida em `activity_parcels`. Só aparece com previsão, então hash e replay dos demais modos (e dos dias NEAT sem previsão) ficam idênticos (`DayContext.cardio_forecast_kcal` só entra no `to_dict` quando informado).
- Dispensa manual por dia: migração 147 (`nutrition_cardio_forecast_dismissals`, UNIQUE (user_id, local_date), FK `users` ON DELETE CASCADE, com down; copiada pelo `prod_to_dev` como tabela do usuário). Rotas `PUT`/`DELETE /nutrition/days/{local_date}/cardio-forecast-dismissal` (RBAC `nutricao.diario` editar/excluir), só para hoje (422 `cardio_forecast_dismissal_not_today`; sem a 147, 503). O dia de hoje no NEAT traz `cardio_forecast_dismissed` só quando há o que dispensar (previsão aplicada no gasto gravado do dia, `tdee.neat.cardio_forecast_kcal`) ou o que desfazer (dispensa gravada); sem padrão regular, com a sessão real importada ou sem a 147, o campo não vem (dono: `neat.cardio_forecast_dismissal_state`). A dispensa não muda o histórico.
- Custo: o histórico só é lido com plano NEAT e hoje na janela; amplia a mesma leitura de sessões, extras e passos para 4 semanas antes de hoje, e as metas brutas dos 4 dias ficam no `week_cache`.

## Consequências

- Modos atuais idênticos: o campo novo só entra no `to_dict` quando informado ou no NEAT; replay coberto em `test_nutricao_modo_neat_591.py`.
- Migração 145 aditiva (coluna nula), com leitura e escrita tolerantes à ausência da coluna.
- Check-in semanal no NEAT fica sem gasto-base até a fase 2 (sem passos no `CheckinInputs`).
- Fase 2: ligar `load_steps_by_day` ao dado da #590; nenhum outro ponto muda.

## Política de passos

- Fase 1: o dia corrente parcial entrava como `day` (substituído pela regra de hoje da fase 2, abaixo).
- 0 passos conta como ausente: o dia cai para a média de 7 dias (`avg7`, com aviso); sem nenhum registro, o gasto é desconhecido e a meta não publica.
- A lista de atividades que geram passos (`STEP_PATTERNS`) é do dono da classificação, `intervals_activity_kind.py`, e é subconjunto de `CARDIO_PATTERNS`. `trilha` e `esteira` passam a contar como cardio, equivalentes em português de `trail` e `treadmill`, que já contavam.

## Impacto em produção

- Leitura em produção de 19/12/2026: 10 planos publicados (`included_in_factor` 3, `explicit_training` 2, `auto_intervals` 2, `adaptive_balance` 3) e nenhum em `neat_steps`.
- Os modos atuais saem idênticos pelo replay GOLDEN (`test_nutricao_modo_neat_591.py`).
- Medição em produção de 19/12/2026, só com leitura: 0 atividades em `intervals_activities` com "trilha" ou "esteira" no tipo ou no nome (0 usuários). A reclassificação dessas atividades como cardio não altera nenhum dado existente.
- #603 (medição de 19/12/2026, só leitura): `average_cadence` presente em todas as atividades Walk (303), VirtualRun (125) e Run (4); JSON `null` em WeightTraining, Elliptical, RockClimbing e StairStepper; SQL NULL em 4 linhas do tipo `activity`. O SQL trata `null`/NULL como sem cadência.
- #606 (medição de 20/12/2026, só leitura, informada pelo Tech Lead): 1 plano publicado em `neat_steps`; a meta de HOJE dele sobe nos dias da semana com padrão regular de cardio com passos (3 de 4 semanas acima de 50 kcal de extra). Os outros 10 planos, em outros modos, não mudam (replay e hash idênticos em `test_nutricao_previsao_cardio_606.py`). Migração 147 aditiva.
- A migração 145 é aditiva (coluna nula). A promoção exige `RUN_DB_MIGRATIONS=true`.
- Smoke pós-migração: `information_schema` mostra `nutrition_plans.kcal_per_step` como `decimal(5,4)` NULL, e os planos existentes ficam com `kcal_per_step` nulo.
- A medição de trilha e esteira é pontual (19/12); a reclassificação afeta só as importações novas.
- Na fase 1, o modo NEAT pode ser salvo como rascunho, mas não publica: `neat_publish_errors` bloqueia a prévia e o `publish_draft` (teste `test_sem_passos_bloqueia`, em `test_nutricao_modo_neat_591.py`).

- #603 (medição de 19/12/2026, só leitura, informada pelo Tech Lead): 1 plano publicado em `neat_steps`; as metas dele sobem nos dias com cardio que gera passos (o extra agora soma, antes ficava 0). Os outros 10 planos, em outros modos, não mudam (replay idêntico em `test_nutricao_modo_neat_591.py` e `test_nutricao_neat_cardio_603.py`). Sem migração.

## Limites conhecidos

- (#603) O crédito de passos usa o tempo em movimento (`moving_time_seconds`), não o decorrido.
- (#603) Esteira sem "run" no tipo ou no nome e sem cadência é estimada como caminhada (`DEFAULT_WALK_STEPS_PER_MIN`).
- (#603) Mudança só na cadência não muda o hash do dia; no dia congelado ela aparece como atividade tardia.

- `generates_steps` casa palavra ou termo inteiro (inclusive partes de CamelCase, como `TrailRun`), em tipo e rótulo. Um treino misto com "corrida" no nome segue descartado do cardio; só sinônimos fora de `STEP_PATTERNS` escapam.
- Os passos de hoje são parciais; a regra de hoje (fase 2) protege contra o subregistro, mas não projeta o dia.

## Fase 2: passos reais (#591)

- Leitura única: `load_steps_by_day` lê `daily_steps` por `app.steps.load_daily_steps` e aplica `domain.steps.daily_max`; a média é a do dono (`domain.steps.avg7`, inteiro, meio para cima). `neat.resolve_steps` não soma nem faz média própria. Schema sem `daily_steps` = sem passos.
- Passos do dia, por data: passado = o registrado, ou a média dos 7 dias anteriores registrados (`avg7`); futuro = a média dos 7 dias até hoje (`avg7`); hoje (dia aberto) = o MAIOR entre o registrado hoje e a média dos 7 dias anteriores (1.500 contra média de 8.000 dá 8.000, fonte `avg7`; 12.000 contra 8.000 dá 12.000, fonte `day`). Empate fica com `day`. A regra de hoje é do NEAT (`neat.py`), sem número novo.
- Limites conhecidos da fase 2: (1) passo 0 conta como ausência só no NEAT (decisão da fase 1), então a média do NEAT ignora zeros e pode diferir da `avg7` do dono mostrada na tela e no MCP; (2) dias futuros usam a média até hoje, que inclui o total parcial de hoje; (3) o check-in recebe um único valor de passos (o de hoje) para toda a janela.
- Sem nenhum registro: `NO_STEPS`, o gasto fica desconhecido e o plano não publica (`neat_steps_missing`). Com registro, a prévia e a publicação liberam. A data do último registro segue na tela.
- A contagem de atividades importadas no plano NEAT exclui as que geram passos, como a meta (`imported_counted_from_extras`).
- Check-in semanal: `CheckinInputs.steps` recebe os passos de hoje pelo mesmo provedor e regra.
- Impacto em produção: nenhum plano publicado em `neat_steps` (0 de 10 em 19/12); os demais modos não mudam (GOLDEN idênticos).
