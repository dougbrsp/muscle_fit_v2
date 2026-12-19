# ADR 0081: Cluster por série e onda 3/2/1 no motor de força (issue #508, entrega 6)

- **Status**: Aceita, 2026-12-18
- **Data**: 2026-12-18
- **Issue**: #508
- **Relaciona-se a**: [ADR 0071](0071-motor-de-forca-fronteira.md) (fronteira do motor de força); [ADR 0079](0079-progressao-do-motor-de-forca.md) (progressão, `strength_v1.2`). Mapa: `docs/motores/FONTES_DA_VERDADE.md`, §3.10. Código: `api/app/domain/strength/set_plan.py`, `prescription.py`, `structures.py`, `generation.py`, `live.py`.

## Contexto e premissa corrigida

A ADR 0071 registrou o cluster como recusado na v1 porque supunha reaproveitar o contrato "técnica por série" da #507. Esse contrato não existe: a técnica avançada mora no item (`technique_volume`, `technique_accounting`) e não na série. O cluster da E6 é, portanto, um campo do próprio `set_plan` do motor de força e não toca o motor de hipertrofia.

## Decisões do usuário (18/12/2026, comentário na issue #508)

1. **Cluster** é um campo opcional da série: `cluster: {blocks, reps_per_block, intra_rest_seconds}`. O `type` da série continua valendo para a âncora, a carga e o tipo registrado.
2. A série é registrada **numa linha**, com as reps totais (`blocks × reps_per_block`), e conta como **1 série de trabalho** no volume da força. O motor de hipertrofia, `technique_volume` e `technique_accounting` não mudam.
3. O **RPE-alvo** vale para o último bloco.
4. **Carga**: uma por série, igual em todos os blocos, pelo caminho de `resolve_set_loads`.
5. **Tempo**: execução das reps de todos os blocos + `(blocks − 1) × intra_rest_seconds` + `rest_seconds` da série (`estimate_set_plan_seconds`).
6. **Onda**: só a 3/2/1, como estrutura pronta `wave_321`: duas ondas de 3/2/1 reps em % do e1RM, 85/90/95 e 87,5/92,5/97,5 (2ª onda +2,5 p.p.), 180 s de descanso, sem aquecimento (como as demais estruturas).

## Decisões técnicas

| Decisão | Escolha | Motivo |
|---|---|---|
| Reps da série com cluster | A forma canônica deriva `reps_min = reps_max = blocks × reps_per_block` (`cluster_total_reps`); reps enviadas são substituídas | Uma só fonte para as reps totais. Derivados, prefill, alinhamento ao vivo e deload (`reps_max = reps_min`) funcionam sem mudança, e a tela não faz conta |
| Limites do cluster | `set_plan.py`: blocos 2 a 6, reps por bloco 1 a 5, descanso entre blocos 5 a 60 s, total ≤ `REPS_MAX` (defaults de desenho, revisáveis) | Limites de formato do plano moram no dono do formato; `prescription_limits.py` fica para limites compartilhados com o motor padrão |
| RPE × reps na série com cluster | `_from_rpe` usa as reps totais (`reps_max`), sem mudança de código | Leitura conservadora: a carga é a de uma série contínua das mesmas reps, mais leve que a de um bloco isolado |
| Âncora da onda | Tipo `pyramid` nas 6 séries; `anchor_index` não muda | A âncora vira a de maior carga (97,5%). Ampliar `anchor_index` mudaria a regra para os planos existentes sem ganho |
| Exposição | `cluster` só aparece em `series[]` do snapshot, em `next_planned_set` e no payload `PlannedNextSetLoad.to_dict()` quando a série tem cluster | Plano sem cluster gera saída idêntica (replay) |
| `ENGINE_VERSION` | Fica em `strength_v1.2` | Nenhuma entrada existente muda de saída; o cluster é entrada nova, identificável pela própria chave |

## Limites conhecidos

- **e1RM e recorde** (decidido pelo usuário em 18/12/2026): a série em cluster NÃO alimenta e1RM, recorde, progressão nem referência de carga; CONTINUA no volume, na tonelagem, na recuperação, no tempo e na aderência. Marca: `exercise_sets.is_cluster TINYINT(1) NOT NULL DEFAULT 0` (migração 142, aditiva e reversível); o `set_type` continua `working`. Gravação no POST e no PUT da série pela posição no plano da sessão, deload incluso (`strength/live.cluster_set_numbers`, via `workout_sessions._sync_cluster_flags`); a edição pós-treino preserva a marca (`SERVER_KEPT_SET_FIELDS`) e série nova nasce 0. Predicado único no dono `app/set_types.py` (`sql_counts_for_e1rm`, `is_cluster_set`, `counts_for_e1rm`), lido por `session_records` (recorde), `exposure_service` (e1RM e melhor carga; reps e tonelagem contam), `analytics._fetch_group_e1rm_rows`, `services.get_last_session_sets` (referência) e `training_history.progression_view*` (progressão). O motor de hipertrofia não muda. Guarda: `api/tests/unit/test_motor_forca_cluster_e1rm_508.py`.
- **Exceção explícita (recuperação):** os sinais de recuperação MANTÊM o cluster (`volume_service.best_e1rm`/`reference_e1rm_candidates`, que alimentam o `load_spike_factor`, e `exercise_performance._raw_exposure`, a razão de desempenho da recuperação), assim como a média descritiva e os relatórios (decisão do usuário: o cluster conta na recuperação). Impacto hoje nulo: 0 Modelos `strength_v1`.
- **Série de tipo diferente na posição do cluster**: uma série registrada com tipo diferente do item, na posição de um cluster, não é marcada (`live.cluster_set_numbers` casa por tipo).
- **Plano alterado no meio da sessão**: `_sync_cluster_flags` recalcula as marcas de todas as séries confirmadas pelo `set_plan_json` atual, então mudar o plano no meio da sessão recalcula as marcas. Na edição pós-treino a marca é preservada por `set_number`.
- **Corte por recuperação na onda**: o corte tira séries do fim sem cortar a âncora; com 3 séries permitidas, a onda fica 85/90/97,5.
- **RPE do último bloco**: o motor não valida o RPE por bloco; o RPE registrado é o da linha única.

## Impacto em produção

Medido pelo Tech Lead em 18/12/2026 (só leitura): 0 Modelos `strength_v1` e 0 itens com `set_plan_json`. Planos sem cluster têm saída idêntica (teste de replay em `api/tests/unit/test_motor_forca_cluster_ondas_508.py`). O cluster do plano vive dentro do JSON já existente (`set_plan_json`, `prescription_json.series`). A única mudança de esquema é a migração 142 (`exercise_sets.is_cluster`, DEFAULT 0): toda série existente segue contando no e1RM e no recorde; nenhuma série em cluster existe em produção.
