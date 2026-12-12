# ADR 0069: parâmetros próprios de cada opção da rotação

- **Status**: Aceita, 2026-12-12.
- **Data**: 2026-12-12
- **Relaciona-se a**: issue #507; ADR 0039 (alternativas por posição); ADR 0065 (semana da rotação escolhida na geração); dono `api/app/generation/alternative_rotation.py`; `docs/motores/FONTES_DA_VERDADE.md` (linha "Rotação semanal das alternativas" e §107 e §112).

## Contexto

Desde a #356, cada posição de um Modelo `equipment_series` tem até 3 opções de exercício (a do item e até 2 em `alternatives_json`). A ficha usa a opção da semana. Até aqui, séries, RPE-alvo, descanso e medida valiam para a posição inteira: uma alternativa herdava a prescrição do item. O usuário pediu, em 12/12 (registro na #507), que cada opção tenha os seus próprios parâmetros.

## Decisão

1. **Dono único** em `api/app/generation/alternative_rotation.py`:
   - `OPTION_PARAM_FIELDS` = `sets_count`, `rpe_target`, `rest_seconds`, `measure`, `time_window_seconds`;
   - `PLANNED_PARAM_FIELDS` = `sets_count`, `rpe_target`: o subconjunto que o planejado do dashboard (`engine_service`) lê da opção casada;
   - `OPTION_SETS_MIN` = 1: a alternativa exige `sets_count >= 1`, o mesmo mínimo do item de equipamento, e não tem teto;
   - `entry_params(entry)`: parâmetros preenchidos de uma alternativa; chave ausente ou nula não entra;
   - `option_params(item, k)`: parâmetros da opção `k` (0-based; `k = 0` é a opção 1, que são as colunas do item e devolve `{}`);
   - `effective_param(item, k, field)`: valor efetivo de um campo na opção `k` (o próprio ou, se ausente/nulo, o do item). Usado por `template_safety_validation._options` para o RPE;
   - `effective_item(item, k)`: item com o par e os parâmetros da opção `k`. Campo ausente ou nulo herda do item. Se a opção troca a medida, a duração herdada (`duration_seconds_target`) é zerada e a janela passa a ser só a da opção (`time_window_seconds`, ou nenhuma).
2. **Consumidores só leem o dono**: `mode_b`, `freeze_mode_b`, `engine_service`, `template_safety_validation`, a validação do save e a forma canônica de versão.
3. **Entrada**: `SlotItemAlternativeIn` (`models.py`) aceita os campos de `OPTION_PARAM_FIELDS`. `REST_SECONDS_FIELD_MAX` (600 s) vale para o `rest_seconds` do item e da alternativa.
4. **Validação**: `workout_plan_templates._validate_option_measures` valida a medida efetiva de cada alternativa que declara medida ou janela, pelo dono `set_measures.validate_item_measure`. Erro vira 422 com "alternativa k".
5. **Versões**: `template_versions._alternative_pairs` e `_canonical_item`. Alternativa sem parâmetros mantém a forma canônica de antes. Mudar um parâmetro abre versão nova.
6. **Segurança**: `template_safety_validation` usa o RPE efetivo de cada opção; o achado traz `option_index` quando a opção é 2 ou 3.
7. **Geração**: em `mode_b`, a opção escolhida com parâmetros passa por `effective_item` e depois por `normalize_item_for_goal`. Em `freeze_mode_b`, os parâmetros da opção casada entram antes da normalização; a linha segue casada pelo par da opção 1.
8. **Planejado**: `engine_service` usa a opção casada e aplica só `PLANNED_PARAM_FIELDS`.
9. **RPE sem séries próprias**: alternativa sem `sets_count` próprio, com `rpe_target`, é renormalizada com o `sets_count` do item (`normalize_rpe_target(collapse_tail=...)`, no validador do item em `models.py`).
10. **Reps não mudam**: o número de reps continua vindo do motor de progressão. `max_reps` já existia como medida e segue igual.
11. **Fora da issue**: Myo-Reps e Cluster, por decisão do usuário em 12/12.

## Limites

- **Duração não é por opção.** Não existe `duration_seconds_target` por alternativa: o alvo de tempo vem só do item. Por isso, uma alternativa com medida `duration` só passa se o item também for `duration`. Se o item for por reps, `effective_item` zera o alvo herdado, `validate_item_measure` exige o alvo, e `_validate_option_measures` devolve 422.
- **Congelamento.** Uma linha da ficha com séries diferentes das da opção e da dose reduzida é tratada como edição do usuário. É o comportamento existente de `freeze_mode_b.base_sets_for_freeze`, que compara a linha com as séries da opção (o `model_item` já é o efetivo da opção) e reaplica a regra única de redução.

## Alternativas consideradas

- **Parâmetros só no item (status quo).** Rejeitado: não atende a decisão do usuário de prescrição própria por opção.
- **Tabela própria para as opções.** Rejeitado: `alternatives_json` já é JSON, então a mudança cabe nele sem migração.
- **Reps por opção.** Rejeitado: o motor de progressão não muda, e as reps seguem dele por decisão do usuário.
- **Herança por campo, sem zerar a janela ao trocar a medida.** Rejeitado: uma duração de outra medida viraria alvo inválido (ex.: segundos de um exercício por tempo aplicados a um exercício por reps).

## Trade-offs

- **Volume e tempo do Modelo salvo no servidor seguem pela opção 1.** Isso fica explícito como limite. O volume exibido no editor pode não bater com a opção que o usuário escolheu.
- **Herança por campo ausente.** Remover um parâmetro da opção faz ela voltar a herdar do item. Isso é intencional, mas exige que o editor saiba enviar `null` para não herdar.
- **`engine_service` aplica só `sets_count` e `rpe_target` no planejado.** Descanso e medida da opção não aparecem na coluna planejada do dashboard.
- **Versão nova a cada mudança de parâmetro.** Alterar só a série de uma alternativa gera versão nova do Modelo, como já acontece com o par.
- **Duração por opção fica para depois.** Exigiria um campo novo por alternativa; até lá, a medida `duration` fica restrita aos itens `duration`.

## Consequências

- **Impacto em produção**: aditivo, sem migração e sem infra. Leitura de produção de 12/12 (SELECT): 238 itens de Modelo têm alternativas e nenhum tem parâmetros próprios por opção. Nada muda para dados existentes: sem parâmetros, a geração, a validação e a forma canônica são as de antes.
- Ficha gerada com opção que tem parâmetros usa a prescrição da opção; ficha antiga não muda.
- Guarda: nenhuma regra nova. `rotacao_alternativas_fora_do_dono` continua cobrindo a conta de semana e não cobre herança de parâmetros.
- Frontend: o editor precisa enviar os parâmetros por opção, e a execução 2 (prévia com a semana da rotação) fica no frontend, fora deste ADR.
