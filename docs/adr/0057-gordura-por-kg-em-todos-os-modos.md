# ADR 0057: Gordura em g/kg em todos os modos do plano (issue #450)

- **Status**: Proposta, 2026-12-05 (branch `feat/gordura-gkg-todos-modos`, ainda não publicada).
- **Relaciona-se a**: issue #450; ADR 0041 (modo percentual com gordura em g/kg); `docs/motores/FONTES_DA_VERDADE.md` (seção do balanço percentual); `docs/nutricao/CALCULOS_NUTRI.md` §3.5.2.

## Contexto

Em Nutrição → Plano a gordura só podia ser % das kcal, exceto no modo percentual (#372), que a fixava em g/kg. A #450 pede o seletor "% das kcal / g/kg" em todos os modos que mostram "Gordura (% das kcal)", inclusive o Ritmo de perda. Decisão do usuário: vale em todos os modos. O cálculo já existia: `macros.macro_split` usa `StrategyParams.fat_g_per_kg` em qualquer estratégia; o bloqueio estava só na entrada (`plan.build_plan_settings`).

## Decisão

- Chave de nível de plano `fat_g_per_kg` em `manual_targets_json`, irmã de `calorie_balance` (sem migração). `PlanSettings.fat_g_per_kg` alimenta `StrategyParams.fat_g_per_kg`; com `calorie_balance` ligado, vale o dele.
- Nenhuma regra nova de cálculo: gordura = g/kg × peso (o da proteína), carboidrato pelo restante (`carb_remainder_g`). Valor > 0, decimais aceitos; faixa de aviso e limites de bloqueio são os já usados pelo modo percentual (`BULK_FAT_G_PER_KG_RANGE` só aviso; `check_manual_targets` bloqueia a publicação).
- Inviável (proteína + gordura > meta): carboidrato 0 e publicação bloqueada pelos mesmos códigos `calorie_balance_protein_fat_above_target:<campo>`, na prévia, na publicação e no dia sem treino. Sem carboidrato negativo e sem ajuste silencioso. O modo em % mantém o comportamento atual (carboidrato 0 com limitação, sem bloqueio novo).
- Incompatíveis (erro de entrada, nada é ignorado em silêncio): `calorie_balance`, gramas manuais (`fat_g_per_kg_with_balance_or_manual_targets`) e prioridade de macros diferente da equilibrada (`fat_g_per_kg_with_macro_priority`).
- Ciclo de carboidratos: gordura fixa, só o carboidrato varia; FAT_COMPENSATION é ignorada com o aviso `fat_compensation_ignored_fat_g_per_kg`.

## Contrato (frontend)

- Entrada (criar/editar plano): `manual_targets: {"fat_g_per_kg": 0.8}`. Percentual: omitir a chave (ou `manual_targets` nulo) e enviar `fat_kcal_share` como hoje. Não combinar com `calorie_balance`, gramas manuais ou prioridade.
- Plano (`plan_public`): `fat_g_per_kg` (número ou `null`; `null` = % das kcal). A unidade escolhida é derivada dele.
- Prévia: `calorie_balance` não nulo também com só g/kg: `{fat_g_per_kg, protein_g_per_kg, tdee_kcal, weight_kg, weight_date}` (sem `share`); a meta e os gramas dos três macros seguem em `target.macros`. `blocking`/`can_publish`/`warnings` como no modo percentual.
- Espelho: `nutrition.form_ranges.fat_g_per_kg` = `{key, decimals, warning_range, labels}`.

## Impacto em produção

Planos existentes não mudam. Prova, nos testes `test_nutrition_gordura_gkg_todos_modos.py` e nos de balanço percentual:

- Plano só em % (sem a chave): `fat_g_per_kg` nulo, `strategy_params().fat_g_per_kg` nulo, `manual_targets_json()` nulo, e `to_dict`/`fingerprint_dict` sem a chave nova, então o hash das entradas e as metas já gravadas são idênticos.
- Plano com `calorie_balance`: a releitura devolve o mesmo JSON, os mesmos parâmetros (`fat_g_per_kg` do balanço) e a mesma referência da prévia.
- Sem migração, sem coluna nova, sem mudança em SQL. As linhas de produção nunca tiveram a chave de nível de plano (antes desta entrega a API não a gravava).
- Medido em 2026-12-05 17:39 (horário do banco), SELECT em produção na tabela `nutrition_plans`: 8 planos no total, 2 com `manual_targets_json` não nulo, ambos com a chave `calorie_balance`, 0 com a chave de nível de plano `fat_g_per_kg`. Nenhum plano existente muda de leitura.
- Com a gordura em g/kg o carbo mínimo (bulking) não se aplica: informado junto, recusa com `fat_g_per_kg_replaces_field:carb_min_g_per_kg`; omitido, fica gravado nulo. `fat_g_per_kg: null` na chave é `param_out_of_range:fat_g_per_kg`, nunca volta a % em silêncio.
- Rollback: o código anterior (`origin/develop`, `_manual_macros`) recusa qualquer chave fora de `MANUAL_KEYS` com `invalid_code:manual_targets`; um plano com a chave nova deixaria de ser lido. Antes de reverter a Lambda, limpar a chave por migração condicional: `UPDATE nutrition_plans SET manual_targets_json = JSON_REMOVE(manual_targets_json, '$.fat_g_per_kg') WHERE JSON_CONTAINS_PATH(manual_targets_json, 'one', '$.fat_g_per_kg')` (o plano volta ao percentual padrão da estratégia). Risco só existe depois que a tela nova gravar a chave.

## Consequências

- `manual_targets_json` guarda mais uma chave que o nome não descreve (mesma dívida do ADR 0041).
- Os códigos de bloqueio mantêm o prefixo `calorie_balance_*` por reuso; a mensagem fala em g/kg.
