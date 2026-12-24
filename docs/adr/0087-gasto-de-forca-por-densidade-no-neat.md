# ADR 0087: Gasto de força por densidade no modo NEAT (issue #643, E1)

- **Status**: Aceita (decisão do usuário, 23/12/2026)
- **Data**: 2026-12-23
- **Issue**: #643
- **Relaciona-se a**: ADR 0084 (modo NEAT por passos), ADR 0016 (kcal informada do Intervals é ativa por padrão), ADR 0008 (desconto do repouso no gasto explícito). Substitui a ADR 0016 em parte: só no modo NEAT e só para o treino de força. Código: `api/app/domain/nutrition/strength_energy.py` (dono do MET de força no NEAT, versão `strength-density-v1`), `energy_expenditure.py` (dono do modo, da precedência da kcal informada e do gasto do dia; constantes `MET_STRENGTH_*`), `activity_energy.py` (regra única do repouso), `periodization/time_estimate.py` (dono de `EXEC_SECONDS_PER_REP`).

## Contexto

No modo NEAT, a kcal do treino de força vinha do relógio. Medição em produção, só leitura, de um único usuário com 157 sessões de 20 minutos ou mais:

- a kcal por minuto acompanha a frequência cardíaca (correlação de 0,97);
- a kcal por minuto não acompanha as séries por hora (correlação de −0,2).

Ou seja, o relógio mede bem o esforço cardíaco e pouco o trabalho muscular da sessão de musculação. A superestimação do gasto é plausível, mas não está provada pela balança: não houve medida de referência do gasto real.

## Alternativas consideradas

- **Fator fixo de 0,5 sobre a kcal do relógio.** Descartado: equivale a um MET perto de 2,7, abaixo do menor valor de musculação usado pelo motor (`MET_STRENGTH_MULTIPLE_EXERCISES` = 3,5, código 02054 do Compendium).
- **Teto por minuto (4,0 kcal/min líquidas).** Descartado: cortaria 89% das sessões. Na prática viraria a regra, e não um limite de segurança.
- **MET fixo para toda sessão de força.** Descartado: ignora a diferença entre uma sessão densa e uma sessão com pausas longas, que é justamente o que a medição sugere.
- **MET pelo RPE.** Descartado: nos dados reais o RPE fica quase sempre entre 9 e 10 e não separa as sessões.
- **Calibrar a força pela balança, por tipo de dia.** Descartado por ora: não há dias de descanso suficientes. O erro-padrão do fator passa de ±1 mesmo com 90 dias. A calibração fica para o E3, com trava de confiança.

## Decisão

- O MET da sessão de força vem da **densidade**: tempo de execução das séries ÷ duração da sessão. `MET = PAUSE_MET + k × densidade`, limitado a `[PAUSE_MET, MET_STRENGTH_VIGOROUS]` (6,0, código 02050).
- `k` é derivado, não digitado: a sessão de referência (ponto médio da faixa de 8 a 15 reps, pausa de 90 s) tem que dar `MET_STRENGTH_MULTIPLE_EXERCISES` (3,5).
- Tempo da série: duração, ou reps × `EXEC_SECONDS_PER_REP` (3 s, dono `periodization/time_estimate`). Agachamento, dobradiça de quadril e avanço/unilateral pesam mais (`HEAVY_MOVEMENT_WEIGHT`, derivado de 5,0 e 3,5). Todas as séries contam, inclusive aquecimento e ajuste.
- A kcal do relógio vira **referência exibida**. A kcal digitada à mão continua mandando. "Digitada à mão" é `activities.calories_source = manual`, gravado só pela edição do treino (`PATCH /workout-sessions/{id}/meta`). A kcal enviada ao finalizar o treino ou pela importação não é marcada como manual, e o modelo a substitui.
- Duração: a do relógio vinculado vem antes da do app. Força importada sem vínculo usa o MET de referência (3,5), sem densidade.
- O previsto usa a **densidade mediana** das sessões dos últimos 28 dias (`RECENT_DENSITY_WINDOW_DAYS`).
- O repouso é descontado pela regra única (TMB/1440 × minutos, `activity_energy.net_of_resting_kcal`), e não por MET − 1.
- Só o modo NEAT muda. Os outros modos ficam idênticos.
- A versão do modelo (`strength-density-v1`) é gravada na meta e entra no hash do dia NEAT.

## Trade-offs

- Ganha-se um sinal que separa sessões pelo trabalho muscular, sem depender de sensor de frequência cardíaca.
- Paga-se com premissas de desenho sem fonte bibliográfica (pausa a 2,0 MET, pausa de referência, faixa de reps e janela de 28 dias). Elas são explícitas no código e nesta ADR, e ficam como premissas até a calibração do E3.
- O valor absoluto não é validado: não há medida de referência do gasto real. A medição de produção mostra só que a kcal do relógio segue a frequência cardíaca e não o volume de séries; não mostra que a densidade acerta o gasto.

## Consequências

- Dias já congelados não mudam: continuam exibidos com a regra antiga.
- Com o equilíbrio semanal (ADR 0085) ligado, a troca no meio da semana concentra a diferença nos dias restantes. Por isso a promoção deve ser feita na virada da semana.
- Modos não NEAT: hash e replay idênticos.
- O hash do dia NEAT muda para quem tem força no modo NEAT, pela versão e pela densidade. Os dias já gravados não são regravados.

## Impacto em produção

Medido em 23/12/2026 (leitura): 1 plano publicado no modo NEAT, os demais idênticos; a conta com a regra anterior reproduziu as metas gravadas; numa semana medida, gasto em média 123 kcal/dia menor; metas não congeladas de 88 a 344 kcal menores, porque o equilíbrio semanal concentra a diferença nos dias restantes. Por isso, promover na virada da semana. O texto do aviso de dia parcialmente estimado mudou em todos os modos; números e hash dos outros modos são idênticos. Sem migração e sem Terraform.

## Limites conhecidos

- Correção manual de atividade feita antes do congelamento entra na meta, mas o cartão do treino de um dia já congelado mostra o valor sem a correção, só em sessão que não usa o modelo (comportamento anterior, mantido).
- Em dia já congelado, o cartão do treino recalcula com o estado atual. Vínculo do relógio feito depois, série editada ou pesagem retroativa podem fazê-lo divergir da parcela gravada na meta. É só exibição.
- Série ainda não confirmada (`reps_pending`) fica fora da densidade.
- Pausa a 2,0 MET, pausa de referência de 90 s, faixa de 8 a 15 reps e janela de 28 dias: premissas de desenho, sem fonte.
- Sessão sem vínculo de relógio e sessão esquecida aberta ainda inflam o gasto, porque a duração do app é a usada nesse caso.
- Um só usuário medido.
- Não há medida de referência para validar o valor absoluto da kcal.

## Próximos passos

- **E2**: divergência entre gasto estimado e gasto implícito, com snapshot semanal no check-in e rotina diária.
- **E3**: calibração do fator com trava de confiança, só quando houver dias de descanso suficientes.

## Rollback

Reverter o código. As metas não congeladas são refeitas na leitura seguinte. Sem migração de banco.

O rollback é assimétrico. Dias NEAT congelados sob a regra nova mantêm a kcal nova. O código revertido recalcula a força sem vínculo pela kcal do relógio e pode mostrar, nesses dias, um aviso falso de "atividade que não entrou na meta". É só exibição; as metas seguem legíveis e congeladas.

Depois de reverter, o cartão de comparação dos dias congelados na regra nova volta a mostrar a kcal do relógio, que pode diferir da meta gravada. É só exibição.
