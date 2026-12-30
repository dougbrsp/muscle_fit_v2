# ADR 0079: Progressão do motor de força (issue #508, entrega 5a)

- **Status**: Aceita, 2026-12-17
- **Data**: 2026-12-17
- **Issue**: #508
- **Relaciona-se a**: [ADR 0071](0071-motor-de-forca-fronteira.md) (fronteira do motor de força, entregas 1 a 4); [ADR 0078](0078-ciclo-pelo-tempo-planejado.md) (formato desta série). Mapa: `docs/motores/FONTES_DA_VERDADE.md`, §3.10. Código: `api/app/domain/strength/prescription.py` (`_from_rpe`, `resolve_set_loads`), `api/app/domain/strength/history.py`, `api/app/domain/strength/generation.py` (`ENGINE_VERSION`), `api/app/workout_sessions.py` (`_strength_current_e1rm`), `api/app/intelligence/dashboard/exposure_service.py`, `api/app/services.py` (`get_last_session_sets`), `api/app/exercise_briefing.py`.

## Contexto

Até a entrega 4, a ficha de força congelava a carga da âncora (top set) na criação da ficha, e as sessões de força entravam na progressão de hipertrofia do mesmo par exercício + equipamento. Isso tinha dois defeitos: a carga não acompanhava o desempenho executado, e uma sessão de força (poucas reps, carga alta) distorcia o veredito e o lote de hipertrofia.

## Decisões do usuário (17/12/2026, registradas na issue #508)

1. A carga da âncora sai do e1RM da top set executada, pela fórmula do dono `domain/e1rm` (Epley com RIR), para as reps e o RPE-alvo da top set, no passo do equipamento. Exemplo: alvo 1×3 @ RPE 8. Feito 100 kg × 3 @ RPE 7, a próxima é 102,5 kg; com RPE 9, é 97,5 kg.
2. Sessões de Modelo de força não contam na progressão de hipertrofia do mesmo par. Continuam no e1RM, na recuperação e no recorde.
3. O deload do plano de força ficou para a E5b (entregue; ver "Entrega 5b: deload").

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Regra da âncora | RPE × reps sobre o e1RM (`_from_rpe`), já existente para as demais séries | Regra nova de passo fixo (+2,5 kg se RPE baixo) | Seria regra nova fora do dono; a fórmula de Epley/RIR já é do `domain/e1rm` e reage ao RPE em ambos os sentidos |
| Quando recalcular | No início de cada sessão (GET e POST do Modo Treino), com o e1RM lido até a véspera do dia da sessão | Recalcular a cada série; manter congelado na criação da ficha | A própria sessão não entra no e1RM, então a carga não muda no meio do treino; congelada na ficha, a carga ficaria velha |
| Exclusão da hipertrofia | Predicado de SQL no dono `strength/history`, aplicado só nos leitores de progressão | Filtrar em `form_practice.sql_counts_for_progression` | Esse predicado também protege recorde e e1RM, que devem manter as sessões de força |
| Referência de item de força | O item de força lê o histórico completo, inclusive a sessão de força anterior | Filtrar sempre | Sem a sessão de força anterior, o item de força ficaria sem referência |

## Decisão

- **(a) Âncora.** `resolve_set_loads` (`prescription.py`): a âncora em % da própria âncora (top set 100% `anchor`) sai de `_from_rpe` (e1RM ÷ `epley_multiplier(reps_max, rir_from_rpe(rpe))`), arredondada ao passo do equipamento. O `load_pct` dela não entra. Sem e1RM ou sem RPE, a carga fica `None`. Nenhuma fórmula nem constante nova.
- **(b) Leitura do e1RM na sessão.** `workout_sessions._strength_current_e1rm` lê o e1RM atual por par (`exposure_service.current_e1rm_by_pair`). A janela é do dono `strength/live.py`, `e1rm_window_end(local_date, started_at)`: termina na véspera do dia da sessão, com `local_date` tendo prioridade (aceita `date`, `datetime` ou ISO); a rota só consome. Par sem e1RM fica fora e a sessão usa a carga congelada da ficha. O teto de RPE no GET é o mesmo do POST (`effective_intensity.resolve_for_logged_exercise`, com o overlay de segurança de hoje), então GET e POST dão a mesma carga; se a leitura da intensidade (`effective_intensity.resolve_for_logged_exercise`) ou a do e1RM falhar, o GET fica sem e1RM e usa a carga congelada da ficha; nunca calcula carga sem teto.
- **(c) Predicado de série de força.** `strength/history.py` é o dono de "esta execução vem de item de ficha com plano por série" (`set_plan_json IS NOT NULL`, via `exercises.workout_plan_exercise_id`): `sql_counts_for_hypertrophy_progression`, `sql_progression_reference`, `is_strength_item`, `current_item_is_strength`. Treino livre não é de força.
- **(d) Leitores filtrados** (sem a sessão de força): veredito e lote de progressão, painel sem progressão (stall), progressões por sessão e sessões recentes da IA (`exposure_service.py`, `progression_service.py`) e a busca da curva por objetivo (`analytics._exercise_progress_match_sql` com `with_goal=True`; o ramo `with_goal=False`, do recorde, não é filtrado). **Não filtrados** (mantêm a sessão de força): e1RM, recorde, recuperação, painel de força e `_last_execution` do briefing.
  - **Atualização (30/12/2026, #714):** o `_last_execution` do briefing deixou de ficar sem filtro. Passa por `services.select_previous_session`, a mesma escolha de `GET /exercises/last-session-sets`, e segue a regra (e): só filtra o histórico de força quando o item atual não é de força (`sql_progression_reference(strength_item=...)`). A lista "Não filtrados" acima vale até essa data.
- **(e) Sessão anterior e briefing.** `GET /exercises/last-session-sets` (`services.get_last_session_sets`) e o veredito do briefing (`get_exposures_between(strength_item=...)`, `EXPOSURES_STRENGTH_ITEM_SQL_TEMPLATE`) só filtram o histórico de força quando o item atual não é de força.
- **(f) Versão.** `ENGINE_VERSION` passa a `strength_v1.2`.

## Limites conhecidos

- O e1RM usado é o confiável da exposição mais recente do par: o maior entre as séries `working` dela, normalmente a top set.
- Duas sessões no mesmo dia não se enxergam.
- A classificação de força lê a linha viva do item da ficha (`set_plan_json IS NOT NULL`). Se o plano for limpo depois, o histórico daquele item volta à progressão de hipertrofia.
- Se o mesmo exercício aparecer duas vezes na sessão, vence a primeira.
- ~~O `_last_execution` do briefing não é filtrado.~~ **Resolvido na #714 (30/12/2026):** o briefing usa a mesma sessão anterior de `last-session-sets` e filtra o histórico de força só quando o item não é de força; ver a nota em (d).
- Uma ficha gerada antes desta versão tem a top set congelada sem carga. Na sessão, o recálculo resolve isso quando há e1RM.

## Impacto em produção

Medido por SELECT em 17/12/2026: 0 Modelos com `training_engine='strength'` e 0 itens de ficha com `set_plan_json`. Com isso, as saídas atuais ficam idênticas: nenhum item é classificado como de força, o predicado filtra nada e nenhuma carga é recalculada. Sem migração nova. Os testes unitários e a guarda passaram, com o padrão novo `motor_forca_historico_sql` e allowlist vazia.

## Consequências

- Positivas: a carga da âncora acompanha o desempenho; hipertrofia não é distorcida por sessões de força; a regra mora num dono só.
- Custos: uma leitura de e1RM por requisição de sessão; o predicado é uma subconsulta `NOT EXISTS` em cada leitor filtrado.

## Entrega 5b: deload

### Decisão (usuário, 17/12/2026)

Numa sessão de deload, o plano de força mantém o aquecimento, a top set e o back-off. Antes, o plano era ignorado no deload. Agora ele aplica as regras de deload que já existem no dono `api/app/domain/deload.py`, sem número novo. A sessão de deload continua fora do e1RM e da progressão. O frontend não muda: séries e cargas vêm do servidor.

### Composição das regras existentes

- **Carga:** a prevista pelo plano normal (pelo e1RM ou congelada) vezes `DELOAD_LOAD_FACTOR`, no passo do equipamento (`deload_load_kg`). A série que sai da âncora executada não leva o fator de novo (já está reduzida). Em `strength/live.py`, `next_set_load_from_plan(deload=)` resolve a carga com o RPE do plano normal e só então aplica o fator.
- **RPE:** limitado a `DELOAD_TARGET_RPE` (`deload_cap_set_plan_rpe`, que reusa `strength.generation.cap_set_plan_rpe`). Nas séries da ficha (`deload_series`), o teto efetivo (`effective_rpe_ceiling`) é aplicado primeiro e o RPE do deload depois, na mesma ordem da sessão. O `rpe_target` do item de força é o menor entre o RPE do deload e o teto.
- **Ficha de deload do item de força (`deload_plan_item`):** a carga do item (`suggested_load_kg`/`load_target`) vem da âncora das séries de deload: o `anchor_index` do `set_plan`; sem âncora, a primeira série de trabalho com carga, por `generation.anchor_load`. O `sets_count` do item é a contagem de séries de trabalho cortadas, e o bloco `deload` do item fica alinhado com isso. Resultado: uma carga só e nenhum corte duplo.
- **Reps:** o piso da faixa (`deload_session_plan`: `reps_max = reps_min`).
- **Corte de séries:** `deload_kept_set_indices` aplica `deload_sets` sobre as séries de trabalho, cortando back-off ou trabalho a partir do fim (`strength.generation.cut_set_plan_for_recovery`). Nunca corta o aquecimento nem a âncora, definida por `anchor_index` do plano.
- **Montagem:** `deload_set_plan` (plano da sessão), `deload_series` (`series` previstas da ficha) e `deload_plan_item` (leitura da ficha da sessão de deload) compõem as peças acima. `strength/live.py` expõe `session_plan(set_plan, deload)` e o parâmetro `deload` em `next_set_load_from_plan` e `planned_rpe_for_set`.
- **Sessão:** `workout_sessions.py` lê `is_deload_session(deload_source)` e repassa `deload` ao dono. `strength_plan_active` vale no deload, e `strength_current_index` e `strength_next_load` saem do plano de deload.

### Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Plano no deload | Compor as regras do dono `deload.py` sobre o plano | Manter o plano ignorado; regra de deload própria da força | Ignorar tira aquecimento e back-off da sessão; regra própria duplicaria fator, RPE e corte fora do dono |
| Fator sobre a âncora executada | Não reaplicar | Reaplicar em toda série | A carga que sai da âncora executada já é de deload; o fator duas vezes cairia a carga em dobro |

### Limites conhecidos

1. Se o `set_plan` do item tiver tamanho diferente das `series`, `deload_series` cai na âncora pelas `series` (em vez de `anchor_index` do plano).
2. `reps_max` no deload passa a ser o piso da faixa; o topo da faixa (`reps_prefill`) acompanha o piso.
3. O briefing do exercício (`exercise_briefing.py`) e o contexto de decisão (`engine_decision_context.py`) ainda calculam a carga de deload de um item de força pela faixa %1RM/trilha (`item_deload_prescription`). Esse valor pode diferir da âncora da ficha e da sessão. É exibição auxiliar; o impacto hoje é zero, porque há 0 Modelos de força.
4. Série sem RPE no plano continua sem RPE no deload. Nesse caso, a cobrança da sessão usa o alvo do deload.
5. `rpe_target_planned` gravado na sessão é o RPE do plano de deload, e pode ficar abaixo do alvo cobrado (6) se o plano tiver RPE menor.

### Impacto em produção

Medido por SELECT em 17/12/2026: 0 Modelos de força e 0 itens com plano. Nenhuma saída atual muda. Sem migração nova.
