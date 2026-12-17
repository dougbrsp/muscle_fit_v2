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
3. O deload do plano de força fica para a E5b.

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
- **(e) Sessão anterior e briefing.** `GET /exercises/last-session-sets` (`services.get_last_session_sets`) e o veredito do briefing (`get_exposures_between(strength_item=...)`, `EXPOSURES_STRENGTH_ITEM_SQL_TEMPLATE`) só filtram o histórico de força quando o item atual não é de força.
- **(f) Versão.** `ENGINE_VERSION` passa a `strength_v1.2`.

## Limites conhecidos

- O e1RM usado é o confiável da exposição mais recente do par: o maior entre as séries `working` dela, normalmente a top set.
- Duas sessões no mesmo dia não se enxergam.
- A classificação de força lê a linha viva do item da ficha (`set_plan_json IS NOT NULL`). Se o plano for limpo depois, o histórico daquele item volta à progressão de hipertrofia.
- Se o mesmo exercício aparecer duas vezes na sessão, vence a primeira.
- O `_last_execution` do briefing não é filtrado.
- Uma ficha gerada antes desta versão tem a top set congelada sem carga. Na sessão, o recálculo resolve isso quando há e1RM.

## Impacto em produção

Medido por SELECT em 17/12/2026: 0 Modelos com `training_engine='strength'` e 0 itens de ficha com `set_plan_json`. Com isso, as saídas atuais ficam idênticas: nenhum item é classificado como de força, o predicado filtra nada e nenhuma carga é recalculada. Sem migração nova. Os testes unitários e a guarda passaram, com o padrão novo `motor_forca_historico_sql` e allowlist vazia.

## Consequências

- Positivas: a carga da âncora acompanha o desempenho; hipertrofia não é distorcida por sessões de força; a regra mora num dono só.
- Custos: uma leitura de e1RM por requisição de sessão; o predicado é uma subconsulta `NOT EXISTS` em cada leitor filtrado.

## Fica para a E5b

- Deload do plano de força (decisão 3).
