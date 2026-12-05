# ADR 0056: Reiniciar a progressão por exercício canônico (issue #421)

- **Status**: Aceita, 2026-12-04.
- **Data**: 2026-12-04
- **Relaciona-se a**: issue #421; ADR 0055 e a regra de prática de forma (`api/app/domain/form_practice.py`, issue #196); correção pelo Registro (#205, `progression_state.reevaluate_after_correction`); `docs/motores/FONTES_DA_VERDADE.md` (linha do dono `progression_reset.py`); migração 134.

## Contexto

A issue #421 pede "Reiniciar progressão por exercício": o usuário que muda de fase, volta de lesão ou troca a técnica quer que a progressão, os recordes e o e1RM de um exercício recomecem do zero, sem apagar o diário. Hoje a progressão lê todo o histórico do exercício, então o passado pesa para sempre. O corte precisa valer em todos os leitores que já respeitam a prática de forma (progressão, recorde, e1RM, referência de carga, exposições), sem regra copiada em cada um (regra permanente de fonte única, `docs/motores/FONTES_DA_VERDADE.md`).

## Decisões do usuário

- O reset vale para o exercício canônico inteiro (todos os aparelhos e academias).
- Recordes e e1RM recomeçam.
- O gráfico esconde o que vem antes do reset.
- Reset bloqueado com 409 durante treino em andamento, com o exercício lançado ou planejado na ficha.
- Não há desfazer.

## Alternativas consideradas

| Opção | Resultado | Motivo |
|---|---|---|
| Marca por linha em `exercises` (coluna gravada no reset) | Recusada | A marca vaza pelos caminhos de escrita que recriam ou criam linhas: reimportação (`PUT /activities/{id}` apaga e recria), POST retroativo, PUT de exercício e sync. Cada um teria de lembrar de copiar ou aplicar a marca |
| Reusar `form_practice = 2` | Recusada | O diário passaria a mostrar "Técnica" para execuções que não são técnica, e o PUT do Registro regrava a coluna, desfazendo o corte |
| Tabela de reinícios + `EXISTS` composto no predicado-dono | Escolhida | O corte depende só do instante da sessão, não da linha; qualquer escrita futura já nasce certa |
| Reavaliar a progressão de forma síncrona no reset (`reevaluate_after_correction` desde a 1ª sessão) | Recusada | Medido no DEV com os dados de produção (usuário 1, exercício mais executado): cerca de 5 s e cerca de 525 comandos SQL. Pela Data API, com uma chamada por comando, isso fica perto dos 29 s do API Gateway e do timeout da api-core |

## Decisão

- **Tabela e fragmento no dono.** `exercise_progression_resets` (migração 134: `user_id`, `canonical_exercise_id`, `reset_at`) e o dono `api/app/domain/progression_reset.py` com `sql_excluded_by_reset`, `sql_insert_reset`, `sql_latest_reset_at` e `excluded_by_reset`. O predicado-dono `form_practice.sql_counts_for_progression(alias)` passa a ser `(<alias>.form_practice = 0 AND NOT <EXISTS do reset>)`, e `counts_for_progression(valor, reset_excluded)` compõe `excluded_by_reset`. Os leitores SQL herdam; os leitores Python projetam `{sql_excluded_by_reset('e')} AS {PROGRESSION_RESET_COLUMN}` e passam o valor ao predicado.
- **Instante do corte.** `COALESCE(ended_at, started_at, CAST(local_date AS DATETIME)) < reset_at`, em hora de parede do usuário (`reset_at = user_now(fuso do usuário)`, sem microssegundos). Sem `created_at`: medido em 04/12, em produção ele está em UTC (+3 h), enquanto `started_at` e `ended_at` estão em hora de parede. O `EXISTS` começa por `activities` (PK de `e.activity_id`) e termina em `exercise_progression_resets` pelo índice `(user_id, canonical_exercise_id, reset_at)`. O canônico da linha é `COALESCE(exercise_legacy_id_map.canonical, e.mapping_id, wpe.mapping_id)`, igual a `training_history.SESSIONS_SQL`.
- **Serviço transacional** (`api/app/progression_reset_service.py`): duas etapas.
  - Etapa 1, numa transação: checagens 404/409, INSERT do reset e DELETE das `progression_tracks` do canônico e dos ids legados (as decisões caem em cascata pela FK `track_id`), depois commit.
  - Etapa 2, numa transação nova aberta depois do commit: recongelamento das fichas `planned` futuras do canônico. Precisa ser depois do commit porque `list_exercise_logs` abre uma conexão própria, que não enxergaria um reset ainda não confirmado.
  - Se a etapa 2 falhar, o reset continua aplicado, a resposta é 200 com `refreeze_failed: true` e `refrozen_plans: 0`, e não há retentativa. A ficha volta ao certo quando for reaberta ou atualizada.
  - Sem reavaliação síncrona: a próxima execução válida cria a base nova (`on_session_finish`), os estados de grupo muscular se recompõem nos treinos seguintes e o replay (`rebuild_for_user`) respeita o corte.
  - Resposta: `{exercise_id, reset_at, removed_tracks, refrozen_plans, refreeze_failed}`.
- **Recongelamento no reset.** `_refreeze_planned_rows` repete a sequência da troca de equipamento (M8): `load_target = NULL`, `services._freeze_plan_prescriptions(..., source=SOURCE_REFRESH)` e `sync_load_target_from_frozen_suggestion`. Alcança só as linhas do canônico e dos ids legados nas fichas `planned` do usuário com `plan_date` maior ou igual à data local do reset. Roda na etapa 2 (ver "Serviço transacional"); a falha dela não desfaz o reset. Falhas internas do motor durante o congelamento são logadas e caem no caminho legado, comportamento próprio de `_freeze_plan_prescriptions`.
- **Rota** `POST /exercises/{exercise_id}/progression-reset`, permissão `progressao`/`editar` (`api/app/main.py`). 404 para exercício fora do catálogo; 409 com treino `in_progress` que lançou ou planejou o canônico.
- **Leitura.** O progresso do exercício traz `progression_reset_at` (`exposure_service`, `contracts.py`). "Sem referência" = `INSUFFICIENT_DATA` mais essa data.
- **Efeitos colaterais acompanhados.** Grupos musculares não são recomputados no reset; recompõem-se nos treinos seguintes. A referência de e1RM da recuperação (`volume_service`) também é cortada pelo mesmo predicado.
- **Fora do corte.** Diário, volume e recuperação-dose ficam como estão: o reset tira só o que a prática de forma já tira da progressão.
- **Guarda.** Padrão `reinicio_progressao_fora_do_dono` (allowlist vazia) em `api/tests/unit/test_guarda_fontes_da_verdade.py` e teste positivo `api/tests/unit/test_progression_reset_consumidores.py`.

## Trade-offs

- Ganha-se: uma regra só, herdada por todos os leitores do predicado; nenhum caminho de escrita precisa conhecer o reset; o diário fica intacto.
- Paga-se: um `EXISTS` a mais por linha nos leitores em lote; e o reset é irreversível por decisão do usuário (as trilhas e decisões apagadas não voltam; a tabela de reinícios, sozinha, não reconstrói isso).

## Consequências e limites

- Mudar o instante ou o canônico do corte é mudança no dono, nunca no leitor.
- Execuções posteriores ao `reset_at` contam normalmente, inclusive uma sessão retroativa lançada depois com data anterior (ela fica antes do corte e sai).
- Sem trilha, a sugestão do exercício fica "sem referência" até a próxima execução válida, que cria a base nova.
- Limites aceitos:
  - um `load_target` digitado à mão numa linha planejada desse exercício também é recalculado no recongelamento, como já acontece na troca de equipamento;
  - os estados de grupo muscular (`progression_group_states`) e as decisões sem trilha não são zerados no reset; recompõem-se nos treinos seguintes;
  - uma sessão sem horários (`started_at` e `ended_at` nulos) lançada no dia do reset, mas depois dele, fica antes do corte, porque usa `local_date` à meia-noite;
  - existe uma corrida de milissegundos entre a checagem do 409 e o INSERT;
  - um treino em andamento que use o exercício substituído ou sem `mapping_id` pode escapar do 409.

## Impacto em produção

- Sem nenhum reset, o `EXISTS` é sempre falso e as saídas ficam idênticas às de antes. Isso está provado em teste com a tabela vazia.
- Medição no MySQL do DEV (usuário 1, 956 exercises), em ms (sem fragmento / tabela vazia / 1 reset): `SESSIONS_SQL` ~270 / ~350 / 338; BATCH ~126 / ~132 / 124; `_FULL_HISTORY` ~46 / ~53 / 51; `list_exercise_logs` ~137 / ~145 / 149. O custo por linha é constante, independente do total de reinícios.
- Na promoção é OBRIGATÓRIO `RUN_DB_MIGRATIONS=true`: sem a tabela da migração 134, todos os leitores de progressão quebram.
- Smoke obrigatório na promoção, antes de liberar o uso: `information_schema.TABLES` com `exercise_progression_resets` presente e um GET de progressão respondendo 200.
- Recongelamento, medido em 05/12 só com leitura: 1 ficha `planned` futura, 10 linhas, no máximo 1 linha por exercício; custo hoje de 1 ficha por reset. Depois do primeiro reset real, conferir no CloudWatch o log `progression.reset` (`duration_ms` e `refrozen_plans`).
- Rollback: primeiro o código, depois a tabela.
- Há migração (134) e SQL novo: o PR leva o rótulo `ci-completo`, só no último push.

## Status

Aceita, 2026-12-04.
