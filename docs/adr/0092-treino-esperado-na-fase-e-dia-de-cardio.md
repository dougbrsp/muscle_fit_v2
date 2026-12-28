# ADR 0092: Treino esperado na fase e dia de cardio

- **Status**: Aceita, 2026-12-28. Decisões do mantenedor (28/12/2026):
  - perguntar "vai treinar nesses dias?" no cadastro do período e entregar as duas coisas na mesma vez (com o tratamento do cardio importado);
  - pausa de dieta sem resposta supõe o treino pelo Modelo, como o "sim". O refeed sem resposta segue a 0090.
- **Data**: 2026-12-28
- **Issues**: #695 e #698
- **Relaciona-se a**: ADR 0048 (treino previsto na meta do dia), ADR 0059 (atividade importada que conta como treino realizado), ADR 0084 (modo NEAT por passos), ADR 0085 (equilíbrio semanal). Revisa em parte o adendo #623 da ADR 0085. Revisa em parte a ADR 0090 (refeed e pausa sem previsão pelo histórico).
- Código: `api/app/domain/nutrition/weekly_balance.py` (dono: `maintenance_rule_applies`, que recebe `is_adaptive`; `cardio_forecast_off_in_phase`, `phase_off_reason`, `is_declined_reason`, `cardio_predominant`, `strength_slot`, `strength_day`, `cardio_weekday`, `ForecastModel`, `forecast_model`, `sheet_minutes_by_date`), `api/app/domain/nutrition/neat.py` (`is_cardio_activity`, `reconciled_cardio_forecast`, `cardio_forecast_replaced_without_steps`), `api/app/domain/nutrition/phases.py` (`training_expected_for`, `effective_training_expected`, `PHASES_ASSUMING_TRAINING`, campo `training_expected` de `PhasePeriod`), `api/app/domain/nutrition/labels.py` (`FORECAST_OFF_PHASE_REASONS`, `FORECAST_DAY_KIND_LABELS`, `UNANSWERED_TRAINING_NOTES`, `unanswered_training_note`, texto de `planned_training_no_estimate`), `api/app/nutrition_phase_periods.py` (`POST /nutrition/phase-periods` e `PATCH /nutrition/phase-periods/{period_id}`, com `_require_training_column` e `_lock_period`), `api/app/nutrition_planned_training.py` (`ModelSlots.forecast_slots`, `strength_sheet_slots`, `has_cardio_slot`, `_strength_of`), `api/app/nutrition_targets_service.py` (`_forecast_comp`, `_sums_extras`, `inputs_fingerprint`, com `training_declined` e `cardio_forecast_replaced`), `api/db/migrations/151_phase_periods_training_expected.py`, `frontend/src/components/nutrition/PhasePeriodsCard.tsx`.

## Contexto

Antes da ADR 0090, a previsão pelo histórico somou 552 kcal ao gasto num feriado sem treino. A 0090 passou a contar só a ficha com a data, o que acertou aquele caso. Na pausa em que há treino, a mesma regra erra para o outro lado: a meta sai cerca de 550 kcal abaixo da manutenção. O app não tem como saber se haverá treino sem perguntar.

Havia também um problema no cardio. Um slot do Modelo em que o cardio ocupava a maior parte do tempo contava como treino de força. Cardio importado sem passos não substituía o previsto. Por isso, o gasto do próprio dia saía de 189 a 357 kcal acima do real e só se corrigia no dia seguinte.

## Alternativas consideradas

- **Pausa sempre com treino.** Recusada como regra única: erra a pausa sem treino, como no feriado que originou a 0090, e o usuário pode responder "não". Sem resposta, ela virou o padrão (ver Decisão).
- **Limite fixo de minutos para classificar o slot como cardio.** Recusado: seria um número sem fonte. A comparação é entre o cardio e a força do próprio slot.
- **Descontar o cardio de todo slot de força.** Recusado: muda os dias comuns, que não estavam errados.
- **Somar todo o cardio do dia para classificar o dia realizado.** Recusada: várias caminhadas curtas venceriam um treino de força completo. Por isso vale a maior sessão de cardio, não a soma.
- **Orçamento semanal congelado (#697).** Cancelada pelo mantenedor em 28/12/2026. Na simulação, com o mesmo gasto, dava as mesmas metas do modelo atual, e se afastava do déficit prescrito quando o treino real diferia do previsto.

## Decisão

- **Pergunta no período.** `training_expected` (migração 151, `TINYINT(1)` NULL) em `nutrition_phase_periods`. NULL = não informado. Entra no `POST` e no `PATCH /nutrition/phase-periods/{period_id}` (permissão `nutricao.plano`, editar). Período cancelado devolve 409. Sem a 151, gravar sim ou não devolve 503. O `PATCH` que muda a resposta regrava as metas do período (`_rewrite_targets`); mesmo valor devolve 200 sem gravar. O `PATCH` e o cancelamento releem o período com `FOR UPDATE` depois dos locks (`_lock_period`).
- **Dia de fase fora da conta da semana.** Em `weekly_balance.distribute`, dia com `phase_fixed` (refeed ou pausa) entra na soma da semana com o valor em que ficou fixo (meta gravada, ou manutenção com piso e teto), nunca com o recalculado. O desconto da fase (`phase_discount_kcal`) usa o mesmo valor e pode ser negativo. Dia comum passado segue a ADR 0085. Nos dois sentidos: o dia livre não desconta o que o previsto passou do real, e também não recebe a sobra quando o real passou do previsto. Dia de fase cortado por piso ou teto, inclusive a vir, também não passa a diferença adiante; numa semana sem dia livre, a diferença do próprio dia de fase deixa de gerar `weekly_balance_infeasible`; a diferença de um dia comum passado ainda pode gerar o aviso. O plano em vigor não tem piso nem teto próprios. **Motivo:** se a meta da fase contou com treino que não aconteceu, a diferença era descontada dos dias livres, até o limite de 20% de déficit: a pausa virava corte nos dias seguintes. Isso revisa em parte o adendo #623 da ADR 0085.
- **"Sim".** A previsão é a de um dia comum, inclusive o cardio previsto de hoje. A meta segue fixa na manutenção. Exceção, em `maintenance_rule_applies`: Modelo que não treina no dia, com ficha, e sem adaptativo, usa a ficha.
- **Pausa de dieta sem resposta.** Vale como "sim": `phases.effective_training_expected` devolve True para `PHASES_ASSUMING_TRAINING` (só `DIET_BREAK`) quando não há resposta. Vale para o período e para a pausa do protocolo do plano (MATADOR/ICECAP). A API devolve `training_unanswered_note` (texto de `labels.unanswered_training_note`) enquanto a resposta é nula: `Sem resposta, vale como "Vou treinar".` ou `Sem resposta, vale como "Não vou treinar".`. As notas não prometem conta que dependa do modo do plano.
- **"Não" e refeed sem resposta.** Mesma conta da ADR 0090 (regra da #673). O "não" só troca o motivo gravado (`:declined`, em `phase_off_reason`) e entra no hash (`training_declined`) quando há aviso. O texto desse aviso fica em `labels` (`FORECAST_OFF_PHASE_REASONS`). Ficha, "Vou treinar hoje", início do treino e atividade importada continuam por cima. No plano adaptativo a ficha não entra, como na 0090.
- **Aviso de previsão desligada na pausa sem resposta.** Não aparece nos dias em que o Modelo treina. Nos dias sem treino do Modelo com ficha, aparece a mesma nota do "sim" (ver Limites).
- **Classificação do slot.** O cardio é predominante quando ocupa mais tempo que a força; empate fica força (`cardio_predominant`, sem limite numérico). O slot de cardio predominante sai da previsão de força e da ficha (`strength_slot`). Dois casos:
  - com alguma força: o retrato "Vou treinar hoje" e o início do treino num dia de cardio levam só os minutos de força;
  - só de cardio: a força é zero, e o "Vou treinar hoje" fica indisponível (422 `planned_training_no_estimate`).
  O slot de força fica inteiro, com o cardio.
- **Dia realizado.** Muda só no dia da semana que deixa de ser de força por causa do cardio (`cardio_weekday`) e só nos modos que somam as atividades importadas (`forecast_model`). Compara a força do dia (sessão do app mais força importada) com a maior sessão de cardio que conta, pela kcal inteira da sessão (`step_session.net_kcal` quando a atividade gera passos). Cardios curtos não somam entre si; empate fica força (`strength_day`).
- **Cardio importado.** Cardio importado que conta substitui o previsto, com ou sem passos (`neat.is_cardio_activity`, `neat.reconciled_cardio_forecast`). Força e classe `other` não substituem. O cardio previsto (#606) aprende pelo mesmo critério. Quando um cardio sem passos substitui o previsto, o hash ganha o marcador `cardio_forecast_replaced` (`cardio_forecast_replaced_without_steps`), para a meta de hoje já gravada ser refeita.
- **Alcance.** A regra do dia de cardio (#698) não muda o adaptativo nem o automático sem sincronização, que ficam idênticos em kcal e hash: `_sums_extras` é falso e `forecast_model` devolve o Modelo completo (`ForecastModel`, `ModelSlots.strength_sheet_slots` só entra quando o dia soma). A exceção é o retrato: nesses modos, o "Vou treinar hoje" e o início do treino num dia só de cardio deixam de somar treino, porque o retrato vale em todos os modos de gasto. A pausa sem resposta (#695) muda também nesses modos, como o "sim". Nenhum desses modos está em vigor.
- **Rótulos.** "de descanso" na média pelo histórico virou "sem treino de força" (`FORECAST_DAY_KIND_LABELS`). O aviso de "Vou treinar hoje" indisponível (`planned_training_no_estimate`) cobre "só cardio".
- **Sem mudança.** `template_slots_of` e `plan.propose_cycle_from_template` não usam `strength_slot`; seguem como estavam.

## Trade-offs

- Ganha-se uma meta que segue o que o usuário informou. Paga-se com uma pergunta a mais no cadastro do período.
- Uma semana com slot de cardio fica com metas menores, porque a previsão inflada saiu.
- Dias com respostas diferentes pedem períodos separados.
- Quem não treinar na pausa e não responder "não" come cerca de 550 kcal acima do gasto, e isso não é descontado depois. Na dúvida, errar para cima custa cerca de 550 kcal num dia; errar para baixo transforma a pausa em corte.
- As leituras de períodos usam `SELECT *`, que funciona antes e depois da 151.

## Consequências

- Um campo novo no período e no formulário. Sem backfill: períodos existentes ficam como não informado. Mesmo assim, uma pausa já cadastrada sem resposta muda no deploy, sem que ninguém responda (ver Impacto).
- A classificação de força muda só nos slots de cardio predominante. No dia realizado, muda só no `cardio_weekday` e nos modos que somam as atividades.
- O hash muda onde a conta muda (dias com "sim", pausas sem resposta, dias de cardio e os outros dias em aberto da mesma semana, pela redistribuição) e no "não", quando há aviso. Sem fase e sem slot de cardio predominante, kcal e hash ficam idênticos, exceto no dia em que um cardio sem passos já foi importado, porque o previsto deixa de somar.
- A regra da pausa sem resposta não muda respostas dadas, dias sem fase nem semanas sem fase, em kcal e hash (17.920 combinações comparadas com a versão anterior, sem divergência). A regra do dia de fase muda os dias livres de semanas com dia de fase cuja meta gravada difere da recalculada, com qualquer resposta; semanas sem fase ficam idênticas.
## Limites

- Na manhã de um dia de cardio, antes da importação, a meta usa TMB, passos e o cardio previsto (#606). O cardio previsto só aprende com sessões que geram passos, e pode sair menor que a previsão da véspera. Quem só pedala pode ver queda maior até importar.
- A classe da atividade decide, não o nome. Força importada com nome de caminhada ou esteira não substitui o previsto.
- O "sim", e a pausa sem resposta, em dia que o Modelo não treina, com ficha, ainda podem mostrar a nota de previsão desligada (`forecast_off_phase`).
- A tela obriga a escolha ao cadastrar: sem "Vou treinar" ou "Não vou treinar" o botão fica desabilitado. Por isso, "não informado" só existe em período anterior à 151 ou em chamada direta à API com `null` (a API aceita `null` no `POST` e no `PATCH`).
- Cardio feito dentro de uma sessão do app, com a atividade do relógio vinculada, conta como força e fica fora da média do dia de cardio. A vinculada não vira linha extra (`energy_expenditure`), e a sessão já é o treino.
- "Vou treinar" em dia que o Modelo não treina, sem ficha, não soma treino (`maintenance_rule_applies`).
- Na exceção do Impacto (força com nome de caminhada), a meta de hoje já gravada não é refeita. O marcador `cardio_forecast_replaced_without_steps` cobre só o cardio sem passos que sai da previsão.
- Pausa por protocolo do plano não tem pergunta na tela. Para dizer "não", cadastre um período sobre as datas.
- Período sem resposta também pode vir de tela antiga em cache.
- Dia de fase passado sem meta gravada continua contando pelo gasto real.
- Responder depois que o dia passou não muda a meta dele: a regravação do período só atinge metas não congeladas.
- Encerrar um período no meio cancela também os dias que já passaram, e tudo o que eles tiveram acima do corte normal é descontado dos dias restantes. Já era assim (#702).

## Impacto em produção

Medido no DEV, com cópia de produção de 27/12/2026, em diferenças (não repetível pelo repositório). Referência: segunda-feira, com a semana inteira em aberto.

- Gasto mostrado no próprio dia de cardio, em três dias reais: −189, −261 e −196 kcal. Passa a ser igual ao do dia seguinte.
- Dia com pedalada importada: −357 kcal, porque o cardio previsto deixa de somar ao real.
- Da véspera para a manhã do dia de cardio, cinco dias reais: gasto de −64 a +142 kcal; meta de −76 a +114.
- Pausa sem resposta (período ou protocolo), dois dias medidos: +556 e +640 kcal na meta. Sobe no deploy, sem resposta do usuário.
- Sem a regra do dia de fase fora da conta, a pausa sem resposta cortaria 133 e 163 kcal nos dois dias seguintes a uma pausa em que o treino não acontece. Com ela, não há corte. Essa diferença entre a meta gravada e a recalculada já ocorre hoje, para mais ou para menos. Exemplos: passos do dia abaixo da média de 7 dias usada na meta, ficha marcada e não treinada, e atividade ou passos que entraram depois da última gravação.
- Metas de dias passados: nenhuma muda.
- Quando aparece: na primeira leitura do diário ou do painel depois do deploy, ou na rotina das 00:01.
- Desconto da fase exibido em semanas passadas pode mudar, porque passa a usar a meta que valeu. As metas não mudam.
- A regra da pausa sem resposta não muda refeed, respostas dadas, dias sem fase nem dias passados (17.920 combinações comparadas com a versão anterior, sem divergência).
- Semana com dia de cardio em aberto: −226 kcal na meta desse dia; −38 a −42 nos outros dias de corte.
- Deploy no meio da semana: a meta de hoje ainda não está congelada e pode mudar na hora. Quanto menos dias livres restarem, maior a parte de cada um. Estimativa para quarta-feira: cerca de −250 kcal nesse dia e −63 nos outros dois.
- Pela regra do dia de cardio (#698), não mudam: metas de dias passados, metas congeladas e planos cujo Modelo não tem dia de cardio predominante. Exceções: dia em que um cardio sem passos já foi importado; e força importada com nome de caminhada ou esteira, que deixa de substituir o cardio previsto (nenhuma entre 641 atividades importadas em produção desde julho).
- Alcance: 1 plano em vigor, por passos e com equilíbrio semanal. A regra do dia de cardio não muda planos adaptativos nem automáticos sem sincronização; a pausa sem resposta muda neles.
- Alcance, por leitura em produção (28/12): 1 período de pausa a vir e 0 planos com refeed ou pausa por protocolo.
- Sem migração nova: usa a coluna da 151, do PR #700, na mesma promoção. Sem a coluna, toda pausa conta como sem resposta.
- Tela nova com a API anterior: o campo é opcional, e a nota não aparece.
- Check-in: usa as metas gravadas e o gasto final dos dias. Muda só pelo que as metas da semana mudarem.

Ordem de deploy: migração 151, backend, frontend.

1. Antes do deploy, conferir por leitura em `schema_migration_files` que todas as migrações até a 150 estão aplicadas, para o deploy aplicar só a 151.
2. `RUN_DB_MIGRATIONS=true` só para este deploy, com backend e frontend no mesmo run. O workflow aplica a migração, depois a API, depois a tela, e para se um passo falhar.
3. Conferir no log que a 151 foi aplicada e voltar a variável para `false`.
4. Conferir em produção: coluna criada, `/health`, lista de períodos, troca da resposta e metas da semana.

Sem a variável, a API e a tela subiriam sem a coluna, e todo cadastro de período devolveria 503. Nesse caso, rodar `migrate` pelo `db-migrations.yml`; não precisa de novo deploy.

## Rollback

Reverter o código (o commit na `main` e na `develop`, por PR) e repetir o deploy, sem remover a coluna: a API em execução conta com ela, e a antiga a ignora. Com a API antiga, a pausa sem resposta volta à conta anterior (sem treino, salvo ficha). Se a reversão vier no meio de uma semana com pausa gravada e treino que não aconteceu, o desconto volta nos dias em aberto. O pipeline não executa o `down` da migração. Uma tela nova ainda em cache contra a API revertida recebe 422 ao cadastrar um período, até recarregar. As metas já congeladas ficam como foram gravadas.
