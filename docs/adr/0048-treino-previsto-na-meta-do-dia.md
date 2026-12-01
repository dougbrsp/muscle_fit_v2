# ADR 0048: Treino previsto na meta do dia (issue #385 §5, lote L95a)

- **Status**: Aceita, 2026-11-30. O código está na branch `feat/treino-previsto-l95a-v2` e ainda não foi promovido a produção.
- **Data**: 2026-11-30
- **Relaciona-se a**: issue #385 (§5); ADR 0005 (estimador adaptativo); ADR 0047 (limites finais); `docs/motores/FONTES_DA_VERDADE.md` (bloco "Lote L95a"); `docs/nutricao/CALCULOS_NUTRI.md` §3.1 e §3.4.

## Contexto

Hoje a meta do dia só reflete o treino depois que ele acontece. De manhã a meta nasce no descanso e sobe quando a sessão termina, o que atrapalha quem quer comer pela meta de um dia de treino. O app não tem agenda por data: a ficha é organizada por slots, e a pessoa não declara em que dia treina.

Pontos verificáveis no código:
- `api/app/nutrition_planned_training.py`: serviço do retrato (gravar, cancelar, oferta).
- `api/app/nutrition_days.py` e `api/app/workout_sessions.py`: leitura do dia e início do treino.
- `api/app/domain/nutrition/daily_target.py`: composição da meta; limitação `training_planned`.
- `api/app/domain/nutrition/adaptive_energy.py`: `planned_training_applies`, `planned_training_adjustment`, `PLANNED_TRAINING_MIN_CONFIRMED_DAYS`.
- Migração 129 (`nutrition_planned_training`).
- Teste: `api/tests/unit/test_nutrition_treino_previsto.py`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Quando vale o previsto | Desde a manhã; o realizado substitui; sem treino, volta ao descanso | Só o realizado | Não resolve a queixa: a meta da manhã continua de descanso |
| Como saber o previsto | Botão "Vou treinar hoje" e início do treino no app como confirmação automática | Dias da semana pelo histórico; só ao iniciar o treino | O app não tem agenda por data; o histórico adivinha mal e iniciar o treino é tarde demais para a manhã |
| Adaptativo | Diferença do histórico (média de atividade dos dias de treino confirmados menos média geral) vezes o coeficiente; sem histórico suficiente não sobe e avisa | Só no modo fórmula | O adaptativo é o modo principal; excluí-lo deixaria a maioria sem o recurso |
| Após o congelamento (D+2) | Não reabrir | Reabrir o dia | Reabrir mexe em dia confirmado; fica para o L95b |

## Decisão

Decisões do usuário (2026-11-30): usar o previsto na meta desde a manhã, com o realizado substituindo e o descanso de volta sem treino; confirmar pelo botão ou pelo início do treino; no adaptativo, usar a diferença do histórico; não reabrir após o congelamento.

Regras do Tech Lead:
- **Retrato.** Gravado no toque ou no início do treino: slot, minutos (`estimate_slot_time`) e origem. A coluna `kcal` da migração 129 fica reservada e sempre NULL. A meta lê só o retrato, nunca recalcula o slot.
- **Só hoje.** O previsto nunca vale em dia confirmado, em média, em `replay` nem na calibração.
- **Predicado único.** `adaptive_energy.planned_training_applies`: o previsto só é substituído por sessão do app concluída hoje; atividade importada não o apaga. No adaptativo vale o maior entre previsto e provisório, sem soma. Meta e estimador usam o mesmo fato.
- **Fórmula.** O previsto soma inteiro como treino (MET x minutos, líquido do repouso), sem virar dia de treino; limitação `training_planned`.
- **Adaptativo.** `adaptive_energy.planned_training_adjustment`; com menos de `PLANNED_TRAINING_MIN_CONFIRMED_DAYS` dias confirmados não sobe e avisa (`planned_training_history_short`).
- **Fonte única da kcal exibida.** É o incremento real que a meta somou pelo previsto, `DailyTarget.planned_training_kcal` (dono `daily_target.compute_daily_target`). No explícito, a kcal do treino previsto (MET x minutos, líquida do repouso com a TMB da meta). No adaptativo, o ajuste com previsto menos o ajuste sem previsto (ex.: previsto − provisório). `null` quando a meta não somou (provisório venceu ou histórico curto); aí a tela mostra só slot e minutos. O aviso `training_planned` só aparece quando o previsto somou (ou com histórico curto, junto do aviso próprio).
- **Sem retrato.** Meta e `inputs_fingerprint` idênticos; `ENGINE_VERSION` intacto.
- **Rotas.** POST e DELETE de treino previsto, com a permissão `nutricao.diario` (editar e excluir) do fechamento do dia. Erros: 422 (`planned_training_no_template`, `planned_training_no_estimate`) e 503.
- **Início do treino.** Nunca falha por causa do retrato.

## Trade-offs

- A confirmação manual custa um toque, mas evita adivinhar o dia de treino.
- O retrato gravado dá estabilidade (a meta não oscila se a ficha mudar), ao custo de ficar desatualizado até o realizado substituir.
- No adaptativo a subida depende de histórico; quem está começando não recebe o ajuste e vê o aviso.

## Consequências

- Nova tabela `nutrition_planned_training` (UNIQUE `(user_id, local_date)`, `cancelled_at`).
- O GET do dia de hoje sem retrato resolve a oferta pelos donos do Modelo: algumas leituras a mais por requisição.
- Qualquer outra tela ou relatório só consome a meta pronta; nenhuma regra nova fora dos donos.

## Impacto em produção

Tabela nova e vazia: nenhuma meta muda até alguém tocar o botão ou iniciar um treino. Sem retrato, a meta e o hash ficam iguais, o que é provado por teste em `test_nutrition_treino_previsto.py`. O GET do dia de hoje sem retrato faz algumas leituras a mais (resolução da oferta pelos donos do Modelo). Promover exige `RUN_DB_MIGRATIONS=true` para a migração 129 e devolver a `false` depois.

## Limitações abertas

- A oferta usa o próximo slot da fila: o app não sabe qual treino a pessoa fará.
- A explicação pós-congelamento e a avaliação dos valores 0,60, -250 e +300 ficam para depois (L95b).
- A tela não foi validada em navegador.
