# ADR 0050: Resumo explicável do estimador (issue #385 §9 e §3, lote L96a)

- **Status**: Aceita, 2026-11-30. O código está na branch `feat/resumo-estimador-l96a-v3` e ainda não foi promovido a produção.
- **Data**: 2026-11-30
- **Relaciona-se a**: issue #385 (§9 e §3); ADR 0005 (estimador adaptativo); ADR 0046 (revisão semanal); `docs/motores/FONTES_DA_VERDADE.md`; `docs/CODEBASE_MAP.md`. A tela é o lote L96b (PR #401).

## Contexto

O estimador adaptativo já calcula confiança, motivos de qualidade, incerteza, lacuna de pesagem, janela, eventos do plano, dias de fase e suspensões. Cada consumidor (check-in, relatório, tela) montava ou omitia essa explicação por conta própria, e o check-in não guardava por que o estimador estava confiante naquele domingo.

Pontos verificáveis no código:
- `api/app/domain/nutrition/labels.py`: `adaptive_explanation(state)` (e `PLAN_EVENT_KIND_LABELS`).
- `api/app/domain/nutrition/report_window.py`: `adaptive_report_summary` (campo `explanation`).
- `api/app/nutrition_checkins.py`: grava `estimator` em `inputs_json` e o expõe no detalhe.
- `api/app/intelligence/report/markdown_renderer.py`: `_nutrition_adaptive_explanation`.
- `api/app/domain/nutrition/__init__.py`: espelho `adaptive_energy_labels` (grupos `quality_component`, `window_selection_reason`, `plan_event_kind`).
- Testes: `api/tests/unit/test_nutrition_resumo_estimador.py`, `test_nutrition_checkins_routes.py`, `test_nutrition_lote_g_motor.py`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Onde montar o resumo | Função única em `labels.py`, sobre `to_public_dict` | Cada consumidor monta o seu; ou dentro de `adaptive_energy` | Evita dois pontos com a mesma regra; `labels` já importa o motor, o inverso seria circular |
| Check-in | Congelar o resumo em `inputs_json["estimator"]` | Recalcular na leitura | O estado de domingo muda com novas pesagens; a explicação deve ser a da decisão |
| Efeito no check-in | Só exibição | Usar o resumo na decisão | A decisão segue o ADR 0046; sem mudança de semântica |
| Rótulos na tela | Espelho `adaptive_energy_labels`, gerado do backend | Texto escrito no frontend | Regra de fontes únicas dos motores |

## Decisão

- `labels.adaptive_explanation(state)` monta, sem cálculo novo, o resumo: base e fonte, confiança e nível, motivos de qualidade com rótulo, incerteza, maior lacuna de pesagem, idade da estimativa, janela e motivo de seleção, eventos do plano, dias de fase excluídos e suspensões. JSON puro (datas em ISO).
- Consumidores: check-in (`estimator` gravado e exposto no detalhe), relatório (resumo em `adaptive_report_summary` e linhas no markdown) e telas, que usam o mesmo estado e os rótulos do espelho no bloco único "Por que essa confiança?" (L96b).
- Código sem rótulo aparece como o próprio código; um código novo nunca derruba o check-in.

## Trade-offs

- Um contrato único evita divergência, mas acopla a forma do resumo a três consumidores.
- Congelar `estimator` aumenta um pouco o `inputs_json`.
- Código sem rótulo aparece cru até alguém cadastrar o texto.

## Consequências

- Check-in, relatório e tela explicam a confiança com os mesmos números e textos.
- Novo motivo de qualidade exige rótulo em `labels.py` (o espelho sai do backend).

## Impacto em produção

Só exibição. Nenhum cálculo, meta ou hash muda; sem migração. Check-ins antigos não têm `estimator` e mostram nada.

## Limitações abertas

- Validação visual web e iPhone pelo usuário no DEV (tela em L96b).
