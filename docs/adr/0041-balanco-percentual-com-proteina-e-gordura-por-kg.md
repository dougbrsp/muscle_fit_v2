# ADR 0041: Balanço calórico percentual com proteína e gordura em g/kg (issue #372)

- **Status**: Aceita, 2026-11-29. O código está na branch `feat/nutricao-balanco-percentual-l83` e ainda não foi promovido a produção.
- **Data**: 2026-11-29
- **Relaciona-se a**: issue #372; `docs/motores/FONTES_DA_VERDADE.md` (seção 109); `docs/nutricao/CALCULOS_NUTRI.md` §3.5.1; ADR 0007 (gordura como fração das kcal finais), ADR 0009 (proteína do corte em g/kg de peso total), ADR 0029 e ADR 0033 (ciclo de carboidratos e política do ciclo), ADR 0040 (formato de referência desta série).

## Contexto

- Antes desta entrega, o alvo calórico saía da estratégia. No cutting, o ritmo semanal (fração do peso) virava déficit pela densidade energética da massa gorda (`strategy.kcal_target` → `_cutting_target`). No bulking, o superávit era fração do gasto (`surplus_share`). A gordura era só fração das kcal (`fat_kcal_share`, ADR 0007). A proteína já era g/kg de peso total (ADR 0009).
- A issue #372 pede um plano em que a pessoa escolhe Déficit ou Superávit em percentual do gasto diário estimado pelo modo de gasto do plano, fixa proteína e gordura em g/kg do peso corporal, e o carboidrato completa a meta.
- O cálculo é regra de motor (regra permanente "Motores: fonte única da verdade"). Donos: `api/app/domain/nutrition/strategy.py` (meta em kcal) e `macros.py` (gramas). Telas, rotas e check-in só consomem o valor pronto.
- Nenhuma pergunta foi feita nesta issue. O texto da issue é o requisito.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Forma do modo | Parâmetros ortogonais à estratégia: `StrategyParams.balance_share` e `fat_g_per_kg` | Estratégia nova (por exemplo, "déficit percentual") | Duplicaria as regras de cutting e bulking (ritmo, superávit, faixas e pisos) |
| Persistência | Chave `calorie_balance` dentro de `manual_targets_json` | Colunas novas com migração | Evita migração nesta entrega. Custo: a coluna passa a guardar algo que o nome não descreve (ver consequências) |
| Onde o cálculo mora | Motor (`strategy`, `macros`) | Cálculo na tela | Proibido pela regra dos motores |
| Ritmo semanal | Derivado do percentual (`weekly_rate_share_for`) | Campo de ritmo separado | A projeção até o alvo precisa de um ritmo; derivar evita dois valores para a mesma meta |
| Gramas manuais junto do modo | Erro de entrada | Sobrescrever em silêncio | A pessoa precisa saber qual valor vale |

Se o modo ganhar mais parâmetros, colunas próprias com migração passam a ser o caminho. Esta entrega não as cria.

## Decisão

Do usuário: o texto da issue #372 é o requisito.

Do Tech Lead (decisões reversíveis, 2026-11-28 e 2026-11-29):

- **(a) Parâmetros.** `balance_share` (fração; `0,10` = 10%) e `fat_g_per_kg`. A direção vem da estratégia: cutting = déficit, bulking = superávit. Manutenção não aceita o modo (entrada recusa com `param_not_applicable:balance_share`). A proteína reaproveita `protein_g_per_kg`.
- **(b) Persistência sem migração.** `{"calorie_balance": {"share", "fat_g_per_kg"}}` dentro da coluna JSON `manual_targets_json` (constante `CALORIE_BALANCE_KEY`), como chave irmã das gramas manuais e exclusiva com elas.
- **(c) Referência.** O percentual incide sobre o gasto do DIA do modo de gasto do plano (`_balance_target`), o mesmo da meta de hoje.
- **(d) Tetos e pisos.** Déficit pelo teto `CUT_MAX_DEFICIT_SHARE` (conferido em 2026-11-29: 0,25 do gasto). Superávit pelo teto `BALANCE_SURPLUS_MAX_SHARE` (conferido em 2026-11-29: 0,20, igual ao teto superior de `BULK_SURPLUS_SHARE_RANGE`). No motor, a fração acima do teto para no teto e o código vai a `clamped_by` (`CLAMP_MAX_DEFICIT_SHARE`, `CLAMP_MAX_SURPLUS_SHARE`). Na entrada, fração fora de 0 até o teto é recusada (`param_out_of_range:balance_share`). Os pisos existentes (`CUT_MIN_INTAKE_BMR_MULTIPLE` × TMB e o bloqueio de energia `KCAL_BLOCK_MIN`, limitado ao gasto) vencem a conta e aparecem em `clamped_by`.
- **(e) Proteína + gordura acima da meta, e viabilidade no descanso.** O carboidrato fica em zero, a limitação `LIMIT_KCAL_BELOW_PROTEIN_AND_FAT` é registrada e `MacroTargets.protein_fat_excess_kcal` traz o excesso. A publicação é bloqueada com `calorie_balance_protein_fat_above_target:<campo>`, um código para cada campo de `PROTEIN_FAT_EXCESS_FIELDS` (`protein_g_per_kg` e `fat_g_per_kg`). A publicação também é bloqueada se a configuração for inviável HOJE ou num DIA DE DESCANSO: `plan.calorie_balance_checks` recebe `rest_day` e avalia também a meta de um dia sem treino, calculada no domínio com `rest_day_context` (sem ciclo). Do descanso só entram bloqueios, com códigos próprios (sufixo `_rest_day` no prefixo, mapa `_BALANCE_REST_DAY_CODES`) e rótulos em `labels.py` que explicam por que hoje a conta fecha. Motivo (achado da revisão de código de 2026-11-29): nos modos de gasto que variam por dia, uma configuração viável num dia de treino podia ser publicada e ficar inviável no descanso. A prévia e a publicação em `nutrition_plans.py` passam `rest_day`. Salvar o rascunho continua permitido. No modo de gasto adaptativo (`adaptive_balance`; `PlanSettings.is_adaptive`) a checagem do descanso NÃO roda: a viabilidade é conferida só no alvo de hoje, que já usa a estimativa aprendida. Decisão do Tech Lead em 2026-11-29, depois de achado da segunda revisão de código: `rest_day_context` não recebe a estimativa de energia, e o alvo de descanso cairia na estimativa inicial (`adaptive_energy.bootstrap_only_estimate`), gerando falso bloqueio ou deixando de bloquear. Alternativa descartada: passar a estimativa aprendida do serviço ao domínio (mudança maior; fica como evolução possível). Nos demais modos (`explicit_training`, `included_in_factor`, `auto_intervals`), o descanso é conferido: com gasto fixo, o resultado não muda em relação ao de antes desta correção; no treino explícito e no automático pelo Intervals, o descanso é conferido com a rotina.
- **(f) Incompatibilidades viram erro.** Erro 400 `invalid_plan`, por campo, nunca sobrescrita em silêncio: gramas manuais (`calorie_balance_with_manual_targets`); prioridade de macros diferente do padrão (`calorie_balance_with_macro_priority`); ritmo semanal, superávit ou carboidrato mínimo informados junto (`calorie_balance_replaces_field:<campo>`). Os dois valores (`share` e `fat_g_per_kg`) andam juntos (`calorie_balance_incomplete:<campo>`).
- **(g) Ciclo de carboidratos.** Permitido. Proteína e gordura ficam fixas em gramas e o ciclo varia só o carboidrato. Quando a política pedida era compensação pela gordura, ela é ignorada com o aviso `fat_compensation_ignored_fat_g_per_kg` (limitação do dia, repassada à prévia por `check_cycle_floors`). Com outra política e o modo ligado, a prévia traz o aviso `calorie_balance_with_cycle`.
- **(h) Pausa e refeed.** Fração zerada (`StrategyParams.as_maintenance`); g/kg de proteína e gordura mantidos. O dia traz a limitação `balance_share_ignored_phase` (`daily_target.LIMIT_BALANCE_SHARE_IGNORED_PHASE`).
- **(i) Projeção.** O ritmo da projeção até o alvo vem do percentual (`weekly_rate_share_for`).
- **(j) Check-in semanal.** Preserva o modo e não propõe ajuste automático nesta entrega. `weekly_checkin.evaluate_week` devolve o motivo `weekly_checkin.REASON_CALORIE_BALANCE_NO_PROPOSAL` (valor `calorie_balance_no_auto_proposal`), sem proposta.
- **(k) Sugestão por IA.** Oculta no modo. Não conferida no código nesta passada (ver "Não verificado").
- **(l) Versão do motor.** `ENGINE_VERSION` não sobe. A mudança é aditiva: plano sem a chave mantém o hash das entradas e as metas. O valor atual é `nutrition-v8` (`api/app/domain/nutrition/daily_target.py`), e o histórico do comentário não tem entrada da #372.

## Trade-offs e consequências

- Ganho: nenhuma migração; o modo é aditivo; a meta e o ritmo da projeção saem da mesma fração.
- Custo: `manual_targets_json` passa a guardar `calorie_balance`, que o nome da coluna não descreve. Um código anterior a esta entrega, lendo um plano no modo, tende a tratá-lo como plano padrão, sem erro. Num rollback de imagem, o modo se perde sem aviso. Premissa do Tech Lead, não testada.
- O ritmo mostrado pode diferir da meta quando um piso atua (limite 1 abaixo).
- Proteína e gordura acima da meta não travam o rascunho; só a publicação para. A prévia desabilita Publicar (`can_publish`).
- Planos existentes não mudam: sem a chave, o caminho de cálculo é o de antes.
- Campos substituídos pelo modo: a lista é dona em `plan.CALORIE_BALANCE_REPLACES_FIELDS`. O espelho a exporta como `form_ranges.calorie_balance.replaces_fields` (`api/app/domain/nutrition/__init__.py`). O formulário a consome em `withCalorieBalance` (`frontend/src/lib/nutrition-plan-form.ts`), que anula esses campos iterando a lista do espelho, e não tem lista própria. A API recusa os mesmos campos com `calorie_balance_replaces_field:<campo>`.

## Limites que continuam (conferidos no código em 2026-11-29)

1. **Ritmo derivado sem pisos.** `weekly_rate_share_for` usa a fração com o teto (`_balance_share_applied`) e não os pisos de `_intake_floors`.
2. **Base da proteína.** Segue `protein_basis` do plano (padrão `BODY_WEIGHT` desde nutrition-v4; planos antigos podem ter `FAT_FREE_MASS`). A gordura em g/kg usa sempre o peso. Sem peso, a meta não é calculável (`LIMIT_MISSING_PROTEIN_BASIS`).
3. **`fat_kcal_share` ignorado.** Continua gravado no plano; `macro_split` só o usa quando `fat_g_per_kg` está desligado.
4. **Gordura acima do máximo num dia baixo do ciclo.** `check_cycle_floors` gera `cycle_fat_share_above_maximum` com o tipo do dia e o percentual, e o erro impede salvar. O limite vem de `manual_targets` (`FAT_BLOCK_MAX_KCAL_SHARE`, conferido em 2026-11-29: 0,60 das kcal).
5. **Faixa da proteína bloqueia salvar.** `param_out_of_range:protein_g_per_kg` (de `StrategyParams.out_of_range`) entra em `build_plan_settings` como erro, em todos os planos. A faixa de proteína dentro de `manual_targets` é só aviso.
6. **Faixa da gordura em g/kg é só aviso e só existe no bulking.** O código de aviso `param_out_of_range:fat_g_per_kg` fica fora dos erros (`_BALANCE_RANGE_WARNINGS`), e a faixa é `BULK_FAT_G_PER_KG_RANGE` (conferido em 2026-11-29: 0,5 a 1,5 g/kg). No cutting não há faixa de gordura em g/kg. Essa diferença não aparece no mapa §109.
7. **Check-in de plano no modo.** Devolve `calorie_balance_no_auto_proposal` (`REASON_CALORIE_BALANCE_NO_PROPOSAL`), sem ajuste proposto. Veredito e resumo continuam.
8. **Pausa e refeed.** A fração é zerada por `as_maintenance` (que também limpa `balance_share`), e o dia traz `balance_share_ignored_phase`. A limitação `balance_share_ignored_maintenance` (`strategy.kcal_target`) só sai quando a estratégia de manutenção recebe a fração diretamente, sem passar pela entrada do plano, que recusa o modo.
9. **Ciclo e viabilidade no descanso.** Com ciclo de carboidratos, os dias alto e baixo são conferidos por `plan.check_cycle_floors`, que verifica os limites de bloqueio dos macros do dia (gramas) e não lê `protein_fat_excess_kcal`. O alvo de descanso de `calorie_balance_checks` é calculado sem o ciclo. Não testado: se um dia alto ou baixo com excesso de proteína mais gordura é pego pelos limites de bloqueio.
10. **Carboidrato pelo restante (resolvido em 2026-11-29).** A conta vive só em `macros.carb_remainder_g`. `macros.macro_split` e `carb_cycling._day_with_fat_share` a chamam. A guarda `balanco_percentual` não lista mais `carb_cycling.py` como dono: a chamada ao helper não casa, e a forma nova da conta ali é acusada.
11. **Ciclo e gasto adaptativo.** `plan.check_cycle_floors` confere os dias do ciclo de carboidratos com `rest_day_context` sem a estimativa de energia. No adaptativo, os dias do ciclo são conferidos contra a estimativa inicial e não contra o gasto aprendido. Comportamento anterior à #372, mantido nesta entrega.
12. **Descanso no automático fora de sincronia.** Em `auto_intervals`, `plan.calorie_balance_checks` confere o descanso com `daily_target.rest_day_context`, que passa `intervals_in_sync=True`. `energy_expenditure.effective_tdee_basis` põe esse dia como treino explícito com a rotina. O diário, com o Intervals fora de sincronia (`intervals_in_sync` falso), usa o fator do perfil, sem treino nem extras. Logo a checagem pode bloquear uma configuração que fecharia nos dias reais e pode deixar passar uma que fica inviável num descanso fora de sincronia. Não corrigido nesta entrega.

## Impacto em produção

- Medição (leitura do banco de produção de 2026-11-28, Tech Lead, transcrita do mapa §109): 4 usuários; só o usuário 1 tem plano nutricional, publicado em `explicit_training` e com rascunho em `adaptive_balance`.
- Medição (leitura do banco de produção em 2026-11-29): 6 linhas em `nutrition_plans`, todas do usuário 1 (1 rascunho em `adaptive_balance`; publicadas em `explicit_training`, `auto_intervals` e `included_in_factor`, contando versões anteriores). Nenhuma tem `manual_targets_json` preenchido, portanto nenhum plano tem a chave `calorie_balance` nem gramas manuais.
- Sem migração.
- Não medido: o modo num plano real publicado (não existe até agora) e as telas em navegador.

## Não verificado nesta passada

- Execução de qualquer teste. O caso do exemplo de aceite existe em `api/tests/unit/test_nutrition_balance_percentual_motor.py` (`test_exemplo_de_aceite_da_issue`), mas não foi rodado.
- `api/tests/unit/test_nutrition_modos_legados_ouro.py`, citado pelo mapa como prova de que planos sem a chave não mudam: não foi lido nem rodado.
- Guarda `balanco_percentual` em `api/tests/unit/test_guarda_fontes_da_verdade.py`: não conferida.
- Sugestão por IA oculta no modo (`PlanSuggestionPanel.tsx`): não conferida.
- Comparação de `ENGINE_VERSION` com o HEAD: não feita (o checkout tem alterações não commitadas em `daily_target.py`).

## Status

Aceita em 2026-11-29. Código na branch `feat/nutricao-balanco-percentual-l83`, ainda não promovido.
