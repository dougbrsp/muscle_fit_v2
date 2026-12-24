# ADR 0088: Divergência entre gasto estimado e gasto implícito, com snapshot no check-in (issue #643, E2a)

- **Status**: Aceita (decisão do usuário, 23/12/2026)
- **Data**: 2026-12-23
- **Issue**: #643
- **Relaciona-se a**: ADR 0084 (modo NEAT por passos), ADR 0085 (equilíbrio semanal), ADR 0087 (gasto de força por densidade no NEAT, E1). Não altera a ADR 0042 nem a 0076/0077 (estimador adaptativo da #547).
- Código: `api/app/domain/nutrition/expenditure_check.py` (dono da conta, da margem e do snapshot; versão `expenditure-check-v1`), `api/app/nutrition_expenditure_check.py` (rota `GET /nutrition/expenditure-check` e `load_check`, a carga compartilhada com o check-in), `api/app/domain/nutrition/labels.py` (textos pt-BR, a partir da linha 1863), `api/app/nutrition_checkins.py` (gravação do snapshot em `inputs_json.expenditure_check`, linha 386; leitura no histórico, linhas 220 e 221), `api/app/domain/nutrition/adaptive_tdee.py` (`observed_tdee`, as janelas de 14 e 28 dias e os limiares).

## Contexto

Fora do modo adaptativo, a meta vem do gasto estimado pelo modo do plano (TMB × fator, TMB + passos, ou o gasto automático). O usuário não tinha como ver se esse gasto batia com o que a balança indica ao longo do tempo. O estimador adaptativo já calcula o gasto implícito (`observed_tdee`) em sombra, mas esse número só aparecia no dashboard, sem comparação com o plano.

Restrições reais:

- O estimador adaptativo da #547 (ADRs 0076 e 0077) não pode mudar por causa desta entrega; o check só o lê.
- O resíduo diário do peso é autocorrelacionado. O erro-padrão do OLS simples fica otimista e a margem sairia estreita demais.
- Não há tabela de série diária do check. O check-in já é semanal e já grava um snapshot imutável em `inputs_json`.

## Alternativas consideradas

- **Gravar uma série diária do check (tabela nova).** Descartado: a cadência é semanal, então uma tabela nova não se justifica nesta fase, e exigiria migração.
- **Só recalcular o quadro a cada leitura.** Descartado como única forma de guardar: a calibração futura (E3) compararia o modelo com ele mesmo, porque o valor de ontem mudaria com o plano de hoje. Fica como exibição; o snapshot é o registro.
- **Erro-padrão do OLS simples.** Descartado: otimista, porque ignora a autocorrelação dos resíduos do peso.
- **Separar força e base por regressão.** Descartado: os dados não identificam as duas parcelas do gasto.

## Decisão

- O dono `expenditure_check` compara, por janela de 14 e de 28 dias, o **estimado** (gasto recalculado com o plano vigente, na mesma fração mínima de dias registrados do estimador) com o **implícito** (`adaptive_tdee.observed_tdee`), com **margem de 95%**.
- O erro-padrão da inclinação segue um AR(1), com autocorrelação estimada dos resíduos limitada entre 0,5 (piso, premissa de desenho sem fonte bibliográfica) e 0,9. A janela de 14 dias sai sempre marcada como imprecisa.
- Sem dados suficientes, o quadro mostra o motivo (`limitations`, com texto em `labels`), nunca um número.
- É **só leitura**: não muda meta, plano nem o estimador da #547. Não grava nada no banco pela leitura.
- Não se aplica sem plano publicado nem no modo adaptativo, que já segue a balança (`load_check` devolve `applicable = false`).
- As telas recalculam a cada leitura pela rota `GET /nutrition/expenditure-check`.
- O check-in semanal grava um **snapshot imutável** em `inputs_json.expenditure_check` (`nutrition_checkins.py`, linha 386), com a versão do quadro, a versão do modelo de força (quando o modo é NEAT) e a base do estimador com a versão do algoritmo. O histórico mostra o valor da época, não o recalculado.
- Sem migração e sem Terraform: a chave nova entra no JSON que já existe.
- Check-in anterior a esta entrega fica sem snapshot, sem reconstrução.
- No modo automático, vale a sincronia do momento da geração: um sync atrasado na primeira abertura do check-in grava o snapshot daquela semana sem dados, sem nova tentativa. Desde a ADR 0089, o check-in também é gerado pela rotina das 00:01, sem abrir o app; a geração não depende mais só da abertura.
- Se a pesagem que abre um novo patamar cair em dia de fase (refeed, pausa) ou no assentamento seguinte, o salto não é reconhecido e entra na inclinação, como no estimador adaptativo.
- A seleção dos dados é do dono (`check_days`, `_window`): ingestão só de dia completo; pesagem fora da curva, de dia de fase (refeed, pausa) e anterior ao último degrau de patamar do peso ficam fora.
- Com degrau, a conta usa só o trecho posterior ao degrau; o quadro diz quantos dias usou (`used_days`) e sai marcado como impreciso. Trecho com menos de 14 dias sai sem dados.
- O corte no salto de patamar usa `segment_start` de `weight_trend.assess_window`, o mesmo do estimador adaptativo (`adaptive_energy.py`), para os dois lerem o mesmo trecho.
- Títulos e frases de cada janela vêm prontos de `labels`; o dono não escreve texto novo na rota.
- O histórico mostra a janela mais longa que tiver dados.
- Plano automático com o Intervals fora de dia: o estimado fica desconhecido.
- Sem variação nos dados (margem zero), a janela sai sem dados.

## Trade-offs

- Ganha-se a divergência visível e uma base gravada para a calibração do E3, sem tabela nova.
- Paga-se com uma rota a mais que faz dezenas de consultas, carregada à parte da tela principal, e com a primeira geração do check-in na semana passando de 13 para 31 consultas com cache quente (medido em teste).
- Duas premissas sem fonte: o piso 0,5 e o teto 0,9 da autocorrelação dos resíduos.
- O quadro só mede consistência entre registro e balança. Não valida o registro.

## Consequências

- Nova rota `GET /nutrition/expenditure-check`, somente leitura, protegida pela permissão `nutricao.plano` (`ver`).
- Histórico do check-in passa a ter `expenditure_check` com o snapshot da época; `snapshot_public` devolve os textos e o rótulo de data.
- A calibração (E3) lerá o snapshot gravado, não o recalculado.
- Próximos passos: rotina diária das 00:01 (E2b, [ADR 0089](0089-rotina-diaria-fechamento-e-checkin.md), já no código) e calibração com trava de confiança (E3).

## Limites

- A margem não cobre refeição sem registro, erro de massa gorda nem erro de densidade do tecido.
- "Dentro da margem" não valida o registro alimentar.
- No modo NEAT, dia passado sem nenhum passo registrado fica sem estimado, e a janela pode sair sem dados suficientes.
- Criar um período de refeed ou recalcular metas só atualiza o quadro ao reabrir a tela.
- Check-in anterior a esta entrega não tem snapshot e não é reconstruído.
- O quadro não trata os eventos do plano (troca de estratégia ou de meta) como o estimador adaptativo trata (`adaptive_energy`, ADR 0043). O corte do trecho só usa o degrau de patamar do peso. Assim, uma variação pequena de água logo depois de uma troca pode entrar no implícito.
- A janela mostrada no histórico (a mais longa que tiver dados) é escolhida na tela (`frontend/src/lib/nutrition-checkin.ts`, `expenditureHistoryLine`), não no dono; o snapshot grava as duas janelas.
- O snapshot gerado pela rotina das 00:01 (ADR 0089) pode sair antes de o dia anterior ser confirmado pelo Intervals (folga de 5 h). Com o estimado usando a atividade do relógio, o implícito dessa semana pode ficar sem a confirmação do último dia.
- Se o cálculo falhar na geração do check-in, o snapshot daquela semana fica nulo, sem nova tentativa (`load_check` devolve sem quadro e `_insert_checkin` grava `null`).
- O implícito daqui pode diferir do gasto observado mostrado no check-in e no dashboard, que recebem a série de peso sem esses filtros.
- O quadro exige `nutricao.plano:ver` na rota `GET /nutrition/expenditure-check`, inclusive na tela do check-in. O snapshot vem no `GET /checkin` sob `nutricao.checkin:ver`.

## Impacto em produção

Só exibição: nenhuma meta muda. Sem migração e sem Terraform. O check-in semanal passa a gravar uma chave nova em `inputs_json`; os demais campos seguem iguais.

Medido em 23/12/2026 (leitura): 1 usuário vê o quadro; a janela de 14 dias ficou dentro da margem e a de 28 sem dados, por faltarem dias com passos; nenhuma meta muda. A rota faz 57 consultas a frio e 43 com cache quente, cerca de metade delas sondas de esquema que as outras telas de nutrição também fazem. A primeira geração do check-in na semana passou de 13 para 31 consultas com cache quente (medido em teste).

## Rollback

Reverter o código. A chave `expenditure_check` a mais em `inputs_json` é ignorada pelo código antigo, então não há dado a limpar.
