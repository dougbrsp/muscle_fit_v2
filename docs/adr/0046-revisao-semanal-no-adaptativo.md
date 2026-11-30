# ADR 0046: Revisão semanal reconciliada com o plano adaptativo e com o modo percentual (issue #385, lote L93d)

- **Status**: Aceita, 2026-11-30. O código está na branch `feat/revisao-semanal-adaptativo-l93d` e ainda não foi promovido a produção.
- **Data**: 2026-11-30
- **Relaciona-se a**: issue #385 (§6); ADR 0041 (modo percentual); ADR 0042 (estimador v3: qualidade e inclinação); ADR 0043 (eventos de plano); ADR 0044 (fases); `docs/motores/FONTES_DA_VERDADE.md` (§83, linha `checkin_semanal` e bloco "Lote L93d"); `docs/nutricao/CALCULOS_NUTRI.md` §3.4 e §3.5.1.

## Contexto

Decisão do usuário (#385 §6): a revisão semanal produz **uma decisão reconciliada, sem dupla correção**. O estimador adaptativo já corrige o gasto sozinho; a revisão só pode mexer no parâmetro do balanço, nunca duplicar a correção do gasto.

Estado anterior:
- No plano adaptativo, o check-in era só informativo (veredito e semana, sem proposta; motivo `checkin_adaptive_informative`).
- O modo percentual (ADR 0041) não tinha proposta (motivo `calorie_balance_no_auto_proposal`).
- O "esperado" `meta − gasto` gravado no check-in fica circular no adaptativo: o gasto gravado nas metas é a própria estimativa do estimador, então o desvio é sempre pequeno e não mede o ritmo real.

Pontos verificáveis no código:
- `api/app/domain/nutrition/weekly_checkin.py`: `_adaptive_review`, `_adaptive_target`, `_balance_share_changes`, `_parametric_changes`, `_propose`, `AdaptiveWeek` e `adaptive_week`, `ADAPTIVE_REVIEW_MIN_QUALITY`, `CHANGE_BALANCE_SHARE`, motivos `REASON_ADAPTIVE_*` e `MISSING_ADAPTIVE_RATE`.
- `api/app/domain/nutrition/strategy.py`: `CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE`.
- `api/app/domain/nutrition/labels.py`: rótulos dos motivos novos.
- `api/app/nutrition_checkins.py`: `_adaptive_week` (lê o estado do estimador e entrega ao dono) e carga da semana anterior.
- `frontend/src/components/nutrition/CheckinReview.tsx`: só exibe o que o backend devolve.
- Testes: `api/tests/unit/test_nutrition_weekly_checkin.py`, `api/tests/unit/test_nutrition_checkins_routes.py`, `frontend/src/components/nutrition/CheckinCard.test.ts`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Ritmo real no adaptativo | Inclinação do peso do estimador (`AdaptiveWeek.weekly_rate_kg`) | `meta − gasto` gravado | Circular: o gasto gravado é a estimativa do estimador |
| O que a revisão altera | O parâmetro do balanço (ritmo, superávit, percentual ou ajuste da manutenção) | Kcal direto, ou corrigir também o gasto | Sem dupla correção: o gasto é do estimador; o passo vira o parâmetro e a meta nova sai do mesmo construtor do plano |
| Faixa de julgamento | Segue o modo escolhido: por ritmo, o ritmo configurado ± `ON_TRACK_TOLERANCE_SHARE`; percentual, faixa de acompanhamento nova; bulking, faixa de ganho por nível | Uma faixa única para todos | A decisão do usuário é que a revisão segue o modo escolhido |
| Confirmação | 2 semanas seguidas fora da faixa, na mesma direção; a semana que propõe zera a contagem | Agir na 1ª semana | Evita reagir a ruído de peso e garante no máximo uma proposta a cada 2 semanas |
| Bioimpedância | Mesma proteção do caminho comum (`_bia_adjust`), sem esperar a 2ª semana | Ignorar no adaptativo | Perda de massa magra no cutting ou ganho de gordura no bulking não devem esperar confirmação; a tendência da BIA já cobre 2 semanas ou mais |
| Efeito do aceite | Publica plano novo sem disparar `target_change` | Tratar como mudança de meta | Passo < 300 kcal (teto = `MAX_KCAL_STEP_SHARE` do gasto), abaixo do limiar de evento do ADR 0043 |

## Decisão

- **(a) Decisão do usuário.** A revisão segue o modo escolhido, percentual ou ritmo. O percentual passa a propor `balance_share` (`CHANGE_BALANCE_SHARE`), a fração do gasto, limitada ao teto da estratégia e, no cutting, ao piso de energia.
- **(b) Ritmo real.** No plano adaptativo, o ritmo real é a inclinação do peso do estimador (`AdaptiveWeek.weekly_rate_kg`, via `adaptive_week`). Sem inclinação, o resultado é inconclusivo com `MISSING_ADAPTIVE_RATE`.
- **(c) Faixas por modo (`_adaptive_target`).** Tolerância `ON_TRACK_TOLERANCE_SHARE` × ritmo só no cutting por ritmo. Cutting percentual: faixa de acompanhamento `CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE` (nova). Bulking: meia-largura da faixa de ganho por nível (`weekly_rate_share_range_for`). Manutenção: banda de manutenção. Todas com piso de ruído da balança (`RATE_NOISE_FLOOR_SHARE`).
- **(c1) Calendário e rótulo.** Dono do calendário: `weekly_checkin.previous_week_start` e `week_end` (o serviço não soma dias). A mudança `balance_share` aparece como "Ajuste calórico percentual" (`labels.py`).
- **(c2) Guarda.** `ADAPTIVE_REVIEW_MIN_QUALITY` está no padrão da chave `checkin_semanal`; `CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE` está no padrão de `strategy` (chave `faixa_proteina`), ambos com exemplos.
- **(d) Travas, na ordem do código.** Qualidade do estimador ≥ `ADAPTIVE_REVIEW_MIN_QUALITY` (`REASON_ADAPTIVE_LOW_QUALITY`); sem fase na semana (`REASON_ADAPTIVE_PHASE_WEEK`); sem evento de plano na semana (`REASON_ADAPTIVE_PLAN_EVENT_WEEK`); aderência válida e kcal dentro da tolerância (`REASON_ADHERENCE_OFF`); confirmação em 2 semanas (`REASON_ADAPTIVE_AWAITING_CONFIRMATION`). A semana anterior só confirma se ela mesma ficou "aguardando confirmação" na mesma direção; a semana que propõe e as travadas não carregam esse motivo, então o mesmo desvio nunca gera duas propostas seguidas.
- **(e) Passo.** Um passo no sentido da correção: `CORRECTION_FRACTION` da diferença, entre `MIN_KCAL_STEP` e `MAX_KCAL_STEP_SHARE` do gasto médio. Convertido no parâmetro do plano por `_parametric_changes` (nunca kcal direto); no plano adaptativo a conversão usa o gasto do estimador, o mesmo das metas antes e depois.
- **(f) Antes e depois.** As metas antes e depois são calculadas pela estimativa do estimador (`_adaptive_estimate`), não pela estimativa inicial.
- **(g) Aceite.** Publica plano novo; como o passo é menor que 300 kcal, não dispara `target_change`.

Constantes (desenho, não calibradas; todas em `weekly_checkin.py`, exceto a faixa):
- `ADAPTIVE_REVIEW_MIN_QUALITY` = `CONFIDENCE_MEDIUM_FROM` (nível "médio" da qualidade do `adaptive_energy`; origem: constante do estimador).
- `CUT_TRACKING_WEEKLY_RATE_SHARE_RANGE` = (0,0025; 0,005) do peso por semana (`strategy.py`; desenho, faixa de acompanhamento do cutting percentual).
- Existentes reaproveitadas: `ON_TRACK_TOLERANCE_SHARE`, `RATE_NOISE_FLOOR_SHARE`, `CORRECTION_FRACTION`, `MAX_KCAL_STEP_SHARE`, `MIN_KCAL_STEP`, `BIA_CORRECTION_FRACTION`, `CUT_WEEKLY_RATE_SHARE_RANGE`.

## Trade-offs

- **Ganha:** uma decisão só por semana, sem competir com a correção do gasto; o modo percentual ganha proposta; o "esperado" deixa de ser circular.
- **Paga:** a revisão é lenta por desenho (2 semanas de confirmação, no máximo uma proposta a cada 2 semanas).
- **Paga:** muitas travas deixam semanas sem proposta (qualidade, fase, evento, aderência).

## Consequências

**Código e mapa.** Dono: `api/app/domain/nutrition/weekly_checkin.py`. Rota e tela só leem e exibem. Mapa: `docs/motores/FONTES_DA_VERDADE.md` §83 (linha `checkin_semanal`) e bloco "Lote L93d". Guarda: `api/tests/unit/test_guarda_fontes_da_verdade.py`, chave `checkin_semanal`. Sem migração.

**Impacto em produção.** Medido em 30/11 na cópia de produção do DEV (tirada em 29/11), só leitura: 1 plano vigente, modo por ritmo de perda; nenhum plano adaptativo nem percentual vigente, então nenhum check-in muda hoje. Leitura direta em produção (SELECT agregado de planos vigentes por modo e com `calorie_balance`) obrigatória antes de `/promover-producao`; o login da AWS estava expirado em 30/11. Planos adaptativos e percentuais passam a receber proposta. Os modos por ritmo (legados) ficam inalterados, o que os testes de regressão de `test_nutrition_weekly_checkin.py` cobrem. Linhas gravadas antes da L93d mantêm o motivo legado `calorie_balance_no_auto_proposal`. Não medido: telas em navegador e custo de tempo.

**Limitações.**
- A primeira semana após o deploy não confirma: não há semana anterior com o motivo de espera.
- `check_cycle_floors` não recebe a estimativa do estimador: um plano adaptativo com ciclo de carbo pode ser barrado contra a estimativa inicial.
- Falha transitória do estimador deixa a semana como informativa, sem nova tentativa (a linha da semana é reaproveitada).
- A confirmação recomeça depois de semana travada.
- `ENGINE_VERSION` não foi alterado: linhas antigas com o motivo legado do percentual convivem com as novas.
- A exceção de aderência do caminho legado não foi espelhada no adaptativo.
- O antes e depois usa o estado do estimador no domingo da semana.
- A faixa esperada aparece só como centro na tela.
- Constantes sem calibração com dados reais.

## Status

Aceita em 2026-11-30. Código na branch `feat/revisao-semanal-adaptativo-l93d`, não commitado no momento da escrita. Sem dados pessoais de usuário real neste documento.
