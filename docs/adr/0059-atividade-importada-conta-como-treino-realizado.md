# ADR 0059: Atividade importada do Intervals conta como treino realizado

- **Status**: Aceita, 2026-12-06.
- **Data**: 2026-12-06
- **Relaciona-se a**: ADR 0040 (ajuste provisório, #364); #385 L95a (treino previsto); `docs/motores/FONTES_DA_VERDADE.md` (seção 108, treino previsto).

## Contexto

- Em produção (06/12/2026), no gasto adaptativo, o usuário fez uma "Morning Virtual Run" importada do Intervals (548 kcal, 64 min). O card "Treino do dia" dizia "Nenhum treino concluído neste dia" e mostrava o "Treino Cardio Z2 previsto" (~64 min, 90 kcal) com selo PREVISTO. O "Gasto do dia" usava "Ajuste pela atividade 90 kcal" no estado PREVISTO.
- Causa: `adaptive_energy.planned_training_applies` só considerava a sessão do app concluída (L95a); a atividade importada não apagava o previsto. No adaptativo as atividades nem chegavam ao card (só eram carregadas onde algum plano soma extras).

## Alternativas consideradas

| Decisão | Escolhida | Recusada | Motivo |
|---|---|---|---|
| Efeito da atividade importada no tipo de dia | Não muda `is_training_day`, `day_kind` nem o ciclo de macros | A atividade importada também vira dia de treino no ciclo | Carbo e flags da semana dependem de treino de força registrado; uma caminhada não deve virar dia de carbo alto |
| Quais atividades contam | As que contam no dia pelo dono `activity_energy` (`DayActivity.counted`), de qualquer tipo | Só cardio, ou só acima de N minutos | Mesmas exclusões (duplicata certa, correção do usuário, sem kcal) que alimentam o provisório; sem limiar novo |
| Onde mora o fato | `adaptive_energy.has_realized_training`, ao lado de `planned_training_applies` | Decidir na rota ou na tela | Regra permanente de fonte única dos motores |

## Decisão

Do usuário (06/12/2026): a atividade importada do Intervals conta como treino REALIZADO no card e SUBSTITUI o previsto no ajuste de energia.

1. Treino realizado = sessão do app concluída OU ao menos uma atividade importada que conta no dia. Com ele, o previsto não vale (`planned_training` nulo, estado `planned` some); valem o provisório/confirmado (adaptativo) ou os extras (explícito/automático).
2. O tipo de dia do ciclo (`is_training_day`, `day_kind`) segue só pelas sessões do app.
3. O bloco `training` do diário ganha `realized_imported_activities` (id, nome, tipo, início local, duração, kcal do motor), só para exibição em todos os modos de gasto; nos modos que não somam extras nada entra na meta.
4. Sem migração e sem SELECT novo: a contagem do dia é UMA, vinda do dono (`activity_energy.DayActivity.counted`) e entregue por parâmetro (`imported_activities_today`); `day_context_for` não recalcula nada.
   - Adaptativo: meta e estimador leem `EnergyHistory.counted_imported_on` (o histórico já carregado); o diário lê o `DayActivity` do mesmo histórico (`realized_public`).
   - Explícito e automático: a meta lê `nutrition_targets_service.imported_counted_from_extras` (resultado de `energy_expenditure.extra_activity_kcal`, que usa a normalização e a desduplicação do dono) sobre as extras já carregadas, sem exigir sincronização em dia; o diário lê o mesmo `DayActivity`. Mesmo critério (teto, exclusão do usuário, sem kcal, duplicata certa), com teste de paridade meta x card.
   - Embutido (`included_in_factor`): não carrega extras nem retrato; o previsto nunca vale ali (a meta não o soma). O diário mostra as realizadas só como exibição.

## Consequências

- O hash do contexto do dia muda só quando havia previsto e há atividade importada hoje (o previsto sai do contexto); a meta de hoje é recalculada nesse caso.
- Uma atividade importada curta (ex.: caminhada de 5 minutos) apaga o previsto do dia. Aceito pelo usuário; revisitar se aparecer reclamação.
- Atividade excluída pelo usuário ou duplicata certa volta a mostrar o previsto.
- Degradação conhecida: se `energy_detail` falhar (exceção capturada e registrada em log), o diário não recebe as realizadas e o card volta a mostrar o previsto naquele carregamento; a meta gravada e o estimador não são afetados. Na tela, a desduplicação por id no `TrainingKcalRow` é só exibição.

## Impacto em produção

O previsto só vale para hoje; dias passados não mudam. Só muda a meta de hoje de quem tem retrato de previsto ativo e atividade importada que conta no mesmo dia.

Medição em produção em 2026-12-06 (leitura somente com SELECT). As consultas reproduzem o critério do dono (`activity_energy`) assim: kcal informada > 0 e <= `MAX_PLAUSIBLE_ACTIVITY_KCAL` (5000), exclusão do usuário (`activity_energy_corrections.action = 'exclude'`, chave `activity_id` = `intervals_activities.id`), desduplicação por `external_id` (já única por usuário: `uq_intervals_activities_user_external`), atividade vinculada a sessão do app fora (`activity_intervals_link`) e dia sem sessão do app concluída. NÃO reproduzíveis em SQL: a desduplicação por impressão digital (início, duração e kcal próximos) e a conversão para o dia local do usuário (`activity_date` já é o dia local gravado pelo sync). Por isso a consulta 1 é LIMITE SUPERIOR de dias afetados.

Consulta 1: dias dos últimos 30 em que há retrato de previsto ativo E atividade importada que conta (afetados), por usuário.

```sql
SELECT p.user_id, COUNT(DISTINCT p.local_date) AS dias_afetados
FROM nutrition_planned_training p
JOIN intervals_activities ia ON ia.user_id = p.user_id AND ia.activity_date = p.local_date
LEFT JOIN activity_intervals_link l ON l.intervals_activity_id = ia.id AND l.user_id = ia.user_id
LEFT JOIN activity_energy_corrections c
  ON c.user_id = ia.user_id AND c.activity_id = CAST(ia.id AS CHAR) COLLATE utf8mb4_0900_ai_ci AND c.action = 'exclude'
WHERE p.cancelled_at IS NULL
  AND p.local_date >= CURRENT_DATE - INTERVAL 30 DAY
  AND ia.calories_kcal > 0 AND ia.calories_kcal <= 5000
  AND l.id IS NULL
  AND c.activity_id IS NULL
  AND NOT EXISTS (
    SELECT 1 FROM activities a
    WHERE a.user_id = p.user_id AND a.session_status = 'done' AND a.local_date = p.local_date
  )
GROUP BY p.user_id;
```

Consulta 2: quantos usuários têm retrato de previsto ativo (migração 129, tabela `nutrition_planned_training`) hoje e nos últimos 30 dias.

```sql
SELECT COUNT(DISTINCT user_id) AS usuarios_com_previsto_ativo_30d,
       COUNT(DISTINCT CASE WHEN local_date = CURRENT_DATE THEN user_id END) AS usuarios_com_previsto_ativo_hoje
FROM nutrition_planned_training
WHERE cancelled_at IS NULL AND local_date >= CURRENT_DATE - INTERVAL 30 DAY;
```

Resultado (2026-12-06):

- Consulta 2: 1 usuário com previsto ativo nos últimos 30 dias; 5 dias marcados, de 2026-12-02 a 2026-12-06 (o recurso é recente); 1 usuário com previsto hoje.
- Consulta 1 (limite superior de dias afetados): 1 usuário, 2 dias (2026-12-02 e 2026-12-06).
- Conclusão: efeito restrito ao dia corrente; nos dois dias o ajuste PREVISTO teria dado lugar ao provisório pela atividade real; dias passados e metas gravadas não são recalculados.
