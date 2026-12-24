# ADR 0089: Rotina diária que fecha o dia e gera o check-in às 00:01 (issue #643, E2b)

- **Status**: Aceita (decisão do mantenedor, 23/12/2026)
- **Data**: 2026-12-23
- **Issue**: #643
- **Relaciona-se a**: ADR 0088 (divergência entre gasto estimado e implícito, cujo snapshot passa a ser gerado também pela rotina). Não altera o estimador adaptativo (ADRs 0042 a 0077).
- Código: `api/app/domain/nutrition/daily_routine.py` (dono da regra: passos, execução padrão, dia a fechar e janela das metas; versão sem I/O), `api/app/nutrition_daily_routine.py` (orquestração: um commit por passo, a falha de um passo encerra os passos seguintes daquele usuário), `api/app/lambda_intervals_sync.py` (handler; evento `run`), `api/app/nutrition_adjustments.py` (`close_day`, com a origem), `api/db/migrations/149_nutrition_day_closures_source.py` (coluna `source`), `infra/lambda_intervals_sync.tf` (regras `musclefit_nutrition_daily_routine` e `musclefit_intervals_sync_daily`, variáveis `nutrition_daily_routine_schedule_expression` e `intervals_sync_enabled`). Mapa: `docs/motores/FONTES_DA_VERDADE.md` §3.7, linha 405 (rotina diária: passos, execução padrão, falha por passo e dia a fechar; dono `domain/nutrition/daily_routine.py`); §5, linha `rotina_diaria_nutricao` da guarda (dono `domain/nutrition/daily_routine.py`; a coluna de IDs traz `NUT-ADAPT (§99)`, a seção do Lote G); e §83 (check-in).

## Contexto

O check-in semanal só nascia quando o usuário abria o app (decisão D8, §83 do mapa, `gerado ao abrir o app`). Semana sem abrir o app ficava sem check-in e sem snapshot, e o snapshot da ADR 0088 não era gravado. O fechamento do dia também era só manual (`nutrition_day_closures`, migração 108): dia que o usuário não fechava não entrava na janela de completude do estimador adaptativo.

Restrições reais:

- A Lambda `musclefit-intervals-sync` já roda por EventBridge às 05:45 de São Paulo (`cron(45 8 * * ? *)`), e esse horário tem o papel de acordar o Aurora (comentário em `infra/lambda_intervals_sync.tf`, linhas 191 a 228). Mudá-lo para a noite quebraria esse despertador.
- A Lambda não tem retentativa configurada fora do padrão da AWS: o `lambda_async_invoke_config.tf` cobre só as três Lambdas de IA e deixa o sync de fora, de propósito (linhas 4 a 6 e 24). O padrão de invocação assíncrona são 2 retentativas, ou seja, até três tentativas.
- O sync do Intervals só confirma o dia anterior depois de `DAY_CONFIRMATION_LAG_HOURS` = 5 h após o fim do dia (`api/app/domain/nutrition/activity_energy.py`, linha 84). Às 00:01 essa confirmação ainda não existe.

## Alternativas consideradas

- **Aproveitar o sync das 05:45.** Descartado: o horário pedido é 00:01, e o despertador do banco depende de o cron ficar onde está.
- **EventBridge Scheduler com fuso de São Paulo.** Descartado: exigiria uma role própria só para invocar a função. A regra `aws_cloudwatch_event_rule` com cron em UTC é o menor recurso que resolve (comentário em `infra/lambda_intervals_sync.tf`, linhas 185 a 189). O custo é converter o horário para UTC (03:01 UTC = 00:01 de São Paulo, sem horário de verão no Brasil desde 2019).
- **Lambda nova para a rotina.** Descartado: uma função a mais, com imagem, permissão e alarme próprios, para um trabalho que já tem o mesmo acesso ao banco e ao Intervals.
- **Não fechar dia de registro baixo.** Recomendado pelo Tech Lead e recusado pelo mantenedor, que pediu "fechar todos". Por isso `CLOSE_DAY` roda para todo usuário elegível, sem olhar o volume registrado.
- **Refechar dias antigos quando uma noite falha.** Descartado: desfaria uma reabertura feita pelo usuário. Se o fechamento de um dia falhar em todas as tentativas, o dia fica aberto.

## Decisão

- Um segundo agendamento EventBridge, às 03:01 UTC (00:01 de São Paulo), invoca a mesma Lambda com `{"run": "nightly"}`. A regra das 05:45 continua com evento vazio, que o handler trata como `catch_up`.
- Passos da `nightly`, em ordem (`RoutineStep`, `RUN_STEPS` em `daily_routine.py`): sincronizar o Intervals (só para quem o configurou), fechar o dia anterior, recalcular as metas abertas e gerar o check-in vencido.
- A `catch_up` (05:45) faz só o sync e completa o check-in pendente, sem fechar dia.
- Só o evento `run: nightly` explícito fecha dia. Evento sem `run` cai em `catch_up` (`DEFAULT_RUN`).
- Um commit por passo. A falha de um passo encerra os passos seguintes daquele usuário naquela execução (`_run_user` retorna em `nutrition_daily_routine.py`; o check-in não sai depois de um fechamento ou recálculo que falhou). Os outros usuários seguem. Falha na leitura da elegibilidade deixa o usuário de fora só dessa execução. A invocação termina em erro (`DailyRoutineFailed`, em `lambda_intervals_sync.py`) e a AWS repete do começo (até 2 vezes). A repetição é idempotente.
- Conexão própria por unidade de trabalho (`_unit_of_work`): a leitura de elegibilidade e cada passo abrem a sua. Motivo: na Data API a transação só abre ao criar a conexão; depois de um `commit` ou `rollback` a mesma conexão grava em autocommit. Reutilizá-la faria o `dry_run` gravar e deixaria escrita parcial numa falha. No PyMySQL, usado no DEV, esse efeito não aparece.
- Evento aceito só com `days`, `user_ids`, `dry_run` e `run` (`_EVENT_KEYS` em `lambda_intervals_sync.py`). Evento que não seja objeto (nulo vale como evento vazio), campo desconhecido, `days` que não seja inteiro, `user_ids` que não seja lista não vazia de inteiros ou `dry_run` que não seja booleano são recusados antes de qualquer escrita. Sem `run`, vale `catch_up` (`DEFAULT_RUN`), que não fecha dia.
- Importação da rotina depois do sync (import dentro do `try` do handler), para que uma falha ao carregar a rotina não derrube a sincronização das 05:45. Medido na imagem real, com 512 MB e 0,3 vCPU: cerca de 17 s e 81 MB.
- Elegível: usuário ativo com plano publicado em vigor hoje (`is_eligible` e `plan_in_force`), com ou sem Intervals.
- O fechamento automático grava `source = 'auto'` (`CLOSE_SOURCE_AUTO`) na coluna `nutrition_day_closures.source` (migração 149, `VARCHAR(16) NOT NULL DEFAULT 'manual'`). Fechamento de origem desconhecida ou anterior conta como `manual`. Origem e efeito no cálculo são os mesmos; só o rótulo ("Fechado automaticamente") e as contagens mudam.
- Abrir o app continua gerando o check-in, pelo mesmo `ensure_checkin` (`nutrition_checkins.py`).
- O motor é Python puro, sem migração própria. A coluna `source` vem da migração 149 (`nutrition_day_closures`).
- Sem mudança de meta no deploy.

## Trade-offs

- Ganha-se o fechamento e o check-in sem depender de o usuário abrir o app, com a mesma Lambda, o mesmo acesso ao banco e sem papel novo.
- Paga-se com um despertar extra do Aurora por noite (custo estimado, ver Impacto em produção).
- Um dia de registro baixo passa a contar no gasto observado se o usuário não corrigir nem reabrir. É a decisão do mantenedor, e o efeito é visível no rótulo.
- A regra é fixa em UTC: se o cron ou o horário de verão mudarem, é preciso ajustar `nutrition_daily_routine_schedule_expression`.

## Consequências

- Código novo no domínio (`daily_routine.py`, puro), na orquestração (`nutrition_daily_routine.py`) e no handler (`lambda_intervals_sync.py`, campo `run`).
- Terraform: segunda regra e permissão em `infra/lambda_intervals_sync.tf`. A variável `intervals_sync_enabled` desliga as duas regras.
- Alarme: a invocação termina com erro (`DailyRoutineFailed`) quando algum passo falha, e o alarme `musclefit-intervals-sync-errors` avisa.
- **Ordem de deploy**: a migração 149 precisa estar aplicada antes da primeira execução noturna, por isso a promoção exige `RUN_DB_MIGRATIONS=true`. Sem ela, `close_day` com origem `auto` levanta `ClosureSourceColumnMissing` ("migração 149 pendente", `nutrition_adjustments.py`) e o passo de fechamento falha com erro claro. Como a falha encerra os passos seguintes daquele usuário, recálculo e check-in noturnos também não rodam; a invocação falha nas três tentativas, o alarme `musclefit-intervals-sync-errors` dispara e o check-in sai só às 05:45. O manual segue funcionando.
- O snapshot da ADR 0088 e o check-in gerados às 00:01 saem antes da confirmação do dia anterior (ver Limites).

## Limites

- **Fuso a oeste de São Paulo**: às 00:01 de lá ainda é o dia anterior, então o dia fecha na execução seguinte.
- **Falha da noite**: se a noturna falhar em todas as tentativas da AWS, depende do passo que falhou. Se falhar o fechamento, o dia anterior fica aberto e o check-in das 05:45 sai com ele aberto (o check-in é gravado uma vez só). Não há refechamento automático: o dia fica aberto até o usuário fechá-lo. Se falhar o recálculo, o dia já ficou fechado e o check-in das 05:45 sai sem o recálculo das metas feito pela rotina. Abrir o app antes das 05:45 também gera o check-in, como sempre.
- **Repetição da AWS**: se a AWS repetir a rotina, um dia que o usuário reabriu nesse intervalo pode ser fechado de novo.
- **Sem confirmação do dia anterior**: o sync das 00:01 não confirma o dia anterior (folga de 5 h). Quem confirma é o das 05:45. Num plano que use a atividade do relógio, o check-in gerado às 00:01 pode sair com o domingo ainda sem confirmação.
- **Proposta sem app**: a proposta de ajuste gerada sem o app aberto vale os mesmos 3 dias (`PROPOSAL_VALIDITY_DAYS`, `weekly_checkin.py`, linha 129) e pode expirar sem ser vista.
- **Sem notificação**: o app não avisa que o check-in ou o fechamento foram gerados pela rotina.
- **Passos do dia anterior**: entram até o último envio recebido antes da execução.
- **Sem RBAC**: a rotina não consulta permissões. Conta ativa com plano publicado tem o dia fechado e o check-in gerado, mesmo sem acesso ao diário ou ao check-in. A escrita fica nos dados do próprio usuário, e a leitura segue protegida pelas rotas.
- **Lançamento tardio**: um dia fechado pela rotina sem registro que receba depois um lançamento parcial conta como completo até ser completado ou reaberto.
- **Falha permanente**: um usuário com falha permanente mantém o alarme e as repetições toda noite. Aceitável com a base atual.

## Impacto em produção

A rotina alcança só os usuários elegíveis (conta ativa com plano publicado em vigor). Nenhuma meta muda no deploy. O efeito começa na primeira execução noturna, e só em dia que o usuário não fechou. A regra de parada só age quando um passo falha.

Custo: a rotina faz cerca de 16 consultas por usuário numa noite comum e 44 na noite do check-in (medido em teste, com banco em memória). Estimativa de US$ 0,70 por mês, porque o Aurora acorda uma vez a mais por noite. Não medido em produção.

## Rollback

O runner de migrações não tem `down`: o handler de `api/app/migrate.py` aceita só `status`, `dry-run`, `migrate` e `replay-progression`, e `load_python_migration` exige `def up(db)`. Com o código revertido, o arquivo da 149 também sai da imagem. Portanto a migração não é desfeita.

- Reverter o código e o Terraform: a regra das 00:01 some e nenhum fechamento automático é feito. Os fechamentos já gravados pela rotina continuam fechados.
- A coluna `source` fica. Tem default `'manual'` e não atrapalha o código antigo. Removê-la exige uma migração nova, com outro número, e só depois do código revertido: `has_closure_source_column` (`nutrition_schema.py`) guarda em cache só o resultado positivo, e, se a coluna sumisse com o código novo no ar, a leitura dos fechamentos falharia em silêncio e devolveria vazio.
- `intervals_sync_enabled = false` desliga as duas regras (05:45 e 00:01) sem destruir a função.
