# ADR 0094: Etapas guiadas do rest-pause e da família além da falha

- **Status**: Aceita, 2026-12-29.
- **Data**: 2026-12-29
- **Issues**: #701 (entrega 2)
- **Relaciona-se a**: #366 (avanço automático das etapas, revogado nas etapas guiadas por esta ADR).
- Código: `api/app/domain/progression_engine.py` (`REST_PAUSE_INITIAL_PAUSE_SECONDS`), `api/app/periodization/time_estimate.py` (`export_for_frontend`), `frontend/src/lib/motor-constants.generated.json` (`time_estimate.rest_pause_initial_pause_seconds`), `frontend/src/lib/workout-mode-intensive.ts` (`resolveIntensiveProfile`, `initialPauseSeconds`), `frontend/src/app/(fullscreen)/modo-treino/IntensiveStageRest.tsx` despacha `CONFIRM_STAGE` e `ADD_STAGE`; `frontend/src/app/(fullscreen)/modo-treino/IntensiveApplicationCard.tsx` tem a execução e o fim (`COMPLETE_STAGE`, `StagesDone`); `frontend/src/app/(fullscreen)/modo-treino/PlanExecutionScreen.tsx` tem a retenção do exercício (`settleStagesEnd`).

## Contexto

No Modo Treino, depois da última série de trabalho, a família de rest-pause e além da falha se comportava mal:

- a pausa do rest-pause abria a etapa seguinte sozinha, sem a pessoa estar posicionada;
- a etapa nascia gravada com 10 repetições, e a pessoa corrigia por PATCH;
- "parciais × 2" aparecia como 2 repetições;
- nada avisava que a última série era a da técnica.

Na cópia de produção, cerca de um terço das linhas de parciais e um décimo das de mini-blocos têm exatamente 10 repetições. Não dá para saber quais são reais e quais são o valor padrão.

## Alternativas consideradas

- Manter o avanço automático (#366). Recusada: a etapa abria sem a pessoa pronta.
- Usar, antes do 1º mini-bloco, a pausa da ficha. Recusada: a ficha define o intervalo entre séries, não a pausa inicial do rest-pause.
- Ler "parciais × N" como N repetições. Recusada: o número é de séries, como na prescrição.
- Criar fase ou versão nova no estado salvo. Recusada: descartaria o treino em andamento.

## Decisão

Etapas guiadas para rest-pause e para a família além da falha (`partial_reps`, `forced_reps`, `negative_reps`, `cheat_reps`). Drop set, FST-7 e GVT ficam como na #366.

1. Pausa inicial de 10 s só no rest-pause, contada do toque que grava a última série. Dono: `REST_PAUSE_INITIAL_PAUSE_SECONDS` em `progression_engine`. Chega à tela por `export_for_frontend` em `motor-constants.generated.json`. Entre mini-blocos, vale a pausa da técnica na ficha (campo "Pausa (segundos)"). Nas parciais, a 1ª série abre na hora e essa mesma pausa vem entre as séries; sem ela na ficha, não há pausa.
2. "Parciais × N" são N séries depois da última série de trabalho (decisão do mantenedor). Vale só para as parciais; forçadas, negativas e roubadas seguem como repetições extras.
3. Pausa vencida avisa uma vez e espera o toque (`CONFIRM_STAGE`). Isso revoga a #366 nas etapas guiadas.
4. Repetições e RPE são lançados antes de concluir. Sem repetições, não grava. Um POST por etapa. O RPE vem sugerido com o alvo do protocolo, como já era.
5. "Mais um mini-bloco" (`ADD_STAGE`), só no rest-pause: grava uma etapa além da ficha. Os contadores da ficha não mudam.
6. Aviso na última série, moldura e rótulo durante a técnica. O alvo da etapa é o RPE-alvo do protocolo; "até a falha" só quando não há RPE-alvo (o motor pode limitar o esforço). A análise da série não é falada com a técnica aberta.
7. O exercício só fecha depois de o último registro sair (gravado ou na fila offline). A espera é salva com o treino e sobrevive à recarga. Recusa do servidor: "Tentar de novo". Depois de 6 s esperando, "Seguir sem esperar" fecha o exercício e o envio continua. "Pular" e "Encerrar" seguem a mesma regra e preservam a análise da última série.

## Complemento 2027-01-02 (#753): uma tela só para o lançamento

Pedido do mantenedor: "uma tela só para essas informações". Complementa os itens 4 e 6 da decisão; não revoga nenhum item.

- Repetições, RPE e carga da etapa guiada são lançados só na execução (`IntensiveApplicationCard.tsx`, `StageEntry`). Na execução, repetições e RPE (`SteppedField`) entram no registro só ao concluir a etapa. A carga usa `GuidedLoadField` (`IntensiveStageRest.tsx`), sobre `CommitField`: o digitado, com vírgula, vale ao sair do campo, no Enter ou em qualquer toque fora dele (no Safari do iPhone, tocar num botão não tira o foco). − e + valem na hora. Vazio ou fora da faixa mantém o valor anterior, então apagar "10" para redigitar não grava o "1" do meio. Sem digitação, nada é convertido de volta: em lb, o kg gravado não se desloca. O ajuste rápido (`QuickLoadAdjustment`, com `shortcutsOnly`) fica só com os atalhos, sem o valor planejado nem "Editar". Drop set mantém o controle de arraste.
- Na pausa, e no fim do rest-pause, o contador segue correndo e uma linha mostra o que foi lançado, com "Corrigir" (`IntensiveStageRest.tsx`, `RecordSummary`). "Corrigir" abre ali `CorrectionFields`: repetições, RPE e carga, todos sobre `CommitField`, com a mesma regra do digitado.
- A correção usa o caminho que já existia: `UPDATE_RECORD` no reducer de `workout-mode-intensive.ts` e o PATCH da etapa. Há um registro por etapa, com ou sem rede. Corrigir a carga muda a carga de partida da etapa seguinte, porque `intensiveStagePlannedLoad` lê o `weightKg` do último registro.
- Drop set, FST-7 e GVT não mudam. O estado salvo não ganha formato novo.

Impacto em produção: só frontend. Sem migração, SQL, infraestrutura, motor ou contrato novo de API.

## Trade-offs

- Mais toques por série, em troca de a pessoa nunca ser pega desprevenida.
- A pausa inicial vive no motor, então a tela não escreve segundos.

## Impacto em produção

Backend só com a constante e o espelho gerado. Sem migração, SQL ou infraestrutura. Prescrição, cargas e estimativa de tempo ficam idênticas, com teste de paridade. A fórmula do equivalente em séries não muda, mas as entradas sim, só nos treinos novos: repetições lançadas no lugar do 10 e o mini-bloco extra, até o teto por âncora. A dose de recuperação conta cada linha gravada, inclusive o mini-bloco extra. Sem fase nem versão nova no estado salvo.

## Limites

- Treino avulso e o app do relógio ficam de fora.
- Histórico com 10 repetições não é corrigido.
- Com "Seguir sem esperar", o resumo do exercício pode sair sem a última etapa. Se o servidor recusar o registro depois, o exercício volta a ficar pendente, com "Tentar de novo", sem trocar a tela do exercício em andamento e sem aviso imediato.
- Os testes de ponta a ponta do Modo Treino não rodam no CI.

## Desfazer

Repetir o deploy anterior. As linhas gravadas continuam válidas.
