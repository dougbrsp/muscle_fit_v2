# ADR 0082: Fator de atividade informado como número no plano alimentar (issue #587)

- **Status**: Aceita, 2026-12-18
- **Data**: 2026-12-18
- **Issue**: #587
- **Relaciona-se a**: mapa dos motores (`docs/motores/FONTES_DA_VERDADE.md`, linha "Fator de atividade informado" e padrão `fator_atividade_informado`). Código: `api/app/domain/nutrition/energy_expenditure.py` (dono), `plan.py`, `daily_target.py`, `weekly_checkin.py`, `labels.py`, `api/app/nutrition_plans.py`, `api/app/nutrition_targets_service.py`, `api/app/request_models.py`, migração `api/db/migrations/143_nutrition_plans_activity_factor.py`.

## Contexto

O gasto-base dos modos não adaptativos é TMB × fator, e o fator vinha só da escala de nível (`ACTIVITY_FACTORS` nos clássicos, `NON_EXERCISE_ACTIVITY_FACTORS` no explícito e no automático). Quem conhece o próprio fator (por exemplo, medido com balanço de peso e ingestão) não conseguia informá-lo: a escala só tem 5 degraus.

## Decisão

- O plano ganha um fator opcional, `activity_factor`, gravado em `nutrition_plans.activity_factor DECIMAL(4,2) NULL` (migração 143, aditiva, idempotente e reversível). `NULL` é o fator pela escala, o caso de todo plano existente.
- Faixa de 1,00 a 2,50 e passo de 0,01, como constantes no dono (`ACTIVITY_FACTOR_INPUT_MIN`, `ACTIVITY_FACTOR_INPUT_MAX`, `ACTIVITY_FACTOR_INPUT_STEP`), exportadas no espelho (`nutrition.activity_factor_input` em `motor-constants.generated.json`). O piso fica abaixo do menor fator da escala (1,2) de propósito. Valor com mais casas que o passo é recusado, não arredondado, porque a coluna `DECIMAL(4,2)` arredondaria sem avisar.
- A API recusa valor fora da faixa com 422 e a mensagem em português do dono (`ACTIVITY_FACTOR_INPUT_ERROR_MESSAGE`). Na edição, campo ausente herda o valor gravado; `null` volta à escala.
- Quando informado, o número substitui o fator da escala:
  - clássico embutido (`included_in_factor`): meta = TMB × fator; o treino segue ignorado;
  - explícito (`explicit_training`): meta = TMB × fator + kcal do treino;
  - automático (`auto_intervals`): o número substitui o fator da ROTINA (sem exercício) e só vale no dia sincronizado com o Intervals, quando o modo efetivo é o explícito. No fallback sem sincronização a base é o fator COM exercício do perfil, e um número sem exercício subestimaria o dia; ali vale a escala do perfil (`informed_factor_for_day`);
  - adaptativo (`adaptive_balance`): não usa TMB × fator; o plano recusa o campo e o motor o ignora.
- A resposta devolve, em `target.tdee`, o fator, a origem (`activity_factor_source`: `informed` ou `level`), a base em kcal (`base_kcal` = TMB × fator) e o rótulo pronto (`activity_factor_label`). A tela não faz conta.
- Sem o fator informado, o resultado e o `to_dict` do TDEE ficam idênticos aos de antes (a origem só entra no `to_dict` quando é `informed`), então o replay e o hash dos planos existentes não mudam.
- Sem a migração 143 aplicada, leitura e escrita usam as variantes de SQL sem a coluna (fator pela escala), como já acontece com as migrações 123 e 128.

## Consequências

- Impacto em produção: nenhum plano existente muda, porque a coluna nasce `NULL` e o caminho sem o fator é o mesmo de antes (testes de replay em `api/tests/unit/test_nutricao_fator_informado_587.py`).
- A guarda ganhou o padrão `fator_atividade_informado`: redefinir faixa ou passo fora do dono falha o teste.
- Promoção exige `RUN_DB_MIGRATIONS=true` por causa da coluna nova.
