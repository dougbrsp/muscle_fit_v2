# ADR 0049: Atividade fora da meta congelada (issue #385 §5, lote L95b)

- **Status**: Aceita, 2026-11-30. O código está na branch `feat/atividade-tardia-l95b` e ainda não foi promovido a produção.
- **Data**: 2026-11-30
- **Relaciona-se a**: issue #385 (§5); ADR 0005 (estimador adaptativo); ADR 0048 (treino previsto, que adiou este ponto); `docs/motores/FONTES_DA_VERDADE.md` (linha "Atividade tardia", após a de Materialização); `docs/nutricao/CALCULOS_NUTRI.md` §3.8 e §3.4.2.

## Contexto

A meta do dia congela em D+2 (`daily_target.is_target_frozen`). Atividade que o Intervals ou a pessoa registra depois disso não entra na meta gravada, e o dia ficava sem explicar a diferença entre o gasto real e o da meta.

Pontos verificáveis no código:
- `api/app/domain/nutrition/daily_target.py`: `late_activity_kcal`, `late_adaptive_activity_kcal`, `LATE_ACTIVITY_MIN_KCAL`.
- `api/app/domain/nutrition/labels.py`: `late_activity_public` (texto pronto).
- `api/app/nutrition_days.py`: `build_day` e `_late_activity` (consomem o valor pronto; chave `training.late_activity`).
- `api/app/nutrition_energy_service.py`: expõe o ajuste do dia ao adaptativo.
- Teste: `api/tests/unit/test_nutrition_atividade_tardia.py`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Atividade após o congelamento | Não reabre a meta; o dia explica a diferença | Reabrir a meta | Histórico e aderência mudariam depois do fato |
| Estimador adaptativo | Usa o dado atual adiante (já fazia: o replay usa a atividade atual) | Congelar também o estimador | O adaptativo aprende com o gasto real; congelar o piora |
| Texto do aviso | "Atividade que não entrou na meta deste dia: +X kcal" | "Depois do fechamento" | A meta só é refeita quando o dia é aberto; a atividade pode ter chegado antes do congelamento e ficado de fora |

## Decisão

Decisão do usuário (2026-11-30): atividade que chega depois do congelamento (D+2) não reabre a meta; o dia explica a diferença.

Regras do Tech Lead:
- **Só dia congelado.** Fora disso a função devolve `None`.
- **Explícito.** `daily_target.late_activity_kcal`: extra de atividade recalculado pelo mesmo cálculo da meta (`extra_activity_kcal`, com a TMB gravada) menos o extra gravado.
- **Adaptativo.** `daily_target.late_adaptive_activity_kcal`: ajuste de atividade que o dono dá hoje menos o ajuste gravado. Sem aviso para dia além de `REPLAY_HISTORY_DAYS − WINDOW_DAYS`, porque a média da janela fica truncada e a diferença seria espúria.
- **Limiar.** `LATE_ACTIVITY_MIN_KCAL` (20 kcal): abaixo é ruído de arredondamento ou de ressincronização do Intervals. Valor de desenho, sem medição.
- **Só positivo.** Diferença negativa não avisa. Modo embutido e fallback do automático ficam fora.
- **Texto.** Montado por `labels.late_activity_public`; `nutrition_days.build_day` só consome.
- **Intactos.** Meta, `inputs_fingerprint` e `ENGINE_VERSION`; sem migração.

## Trade-offs

- Dá transparência sem mexer no passado, ao custo de a meta do dia continuar "errada" em relação ao gasto real.
- O limiar de 20 kcal esconde diferenças pequenas legítimas.
- O aviso não distingue atividade tardia de dia nunca refeito.

## Consequências

- O dia congelado ganha o campo `training.late_activity` quando há diferença.
- Nenhuma regra nova fora dos donos; a tela só mostra o texto pronto.

## Impacto em produção

Nenhuma meta muda; só aparece um aviso em dias congelados com diferença. Custo: no explícito, algumas leituras a mais só ao abrir dia congelado; no adaptativo, reaproveita o histórico já carregado. Sem migração.

## Limitações abertas

- Correção manual depois do congelamento também gera aviso.
- O adaptativo pela rota não tem teste de ponta a ponta; só as funções puras são testadas.
- A tela não foi validada em navegador.
