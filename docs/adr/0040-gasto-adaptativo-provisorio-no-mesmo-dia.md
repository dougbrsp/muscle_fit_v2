# ADR 0040: Gasto adaptativo com ajuste provisório pela atividade do mesmo dia (issue #364)

- **Status**: Aceita, 2026-11-28.
- **Data**: 2026-11-28
- **Relaciona-se a**: issue #364; `docs/motores/FONTES_DA_VERDADE.md` (seção 108); `docs/nutricao/CALCULOS_NUTRI.md` §3.4; `docs/nutricao/ANALISE_SINAIS_CORPORAIS_364.md`; ADR 0005 (gasto energético adaptativo como 4º modo, em sombra primeiro), ADR 0008 (o gasto explícito/automático desconta o repouso da janela do treino) e ADR 0016 (a kcal informada do Intervals é caloria ativa por padrão).

## Contexto

- No plano nutricional em gasto adaptativo, o ajuste pela atividade só entrava depois da confirmação do dia, isto é, depois de uma sincronização do Intervals que termina depois do fim do dia. Hoje, o ajuste ficava sempre em zero.
- Sem ajuste no próprio dia, a pessoa não conseguia orientar a alimentação por um treino já feito (issue #364).
- O cálculo é regra dos motores e precisa de dono único (regra permanente "Motores: fonte única da verdade"). O dono é `api/app/domain/nutrition/adaptive_energy.py`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Sentido do ajuste provisório | Piso próprio do provisório (`ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`) e teto existente; nunca reduz a meta | Simétrico, como o confirmado | Dia ainda incompleto tem atividade parcial; reduzir a meta por um dia que pode receber mais treino empurra para comer menos |
| Treino lançado só no app | Entra só no provisório (decisão do usuário); na confirmação vale só o Intervals | Entrar também no confirmado, na média e na calibração | Média e calibração dependem de uma fonte homogênea; misturar o app mudaria o histórico do estimador |
| Persistência | Recalcular a cada leitura; a conciliação é o recálculo quando o dia confirma | Persistir o valor provisório | Persistir exigiria migração e uma regra de substituição; o recálculo é reproduzível |
| Atualização após treino ou sincronização | Invalidação das leituras no cliente ao concluir, editar e excluir treino | Gatilho de servidor após treino ou sincronização | O gatilho para sincronizar o Intervals fica fora desta entrega; a invalidação cobre o treino do app |
| Versão do algoritmo | `adaptive-v2` | Manter `adaptive-v1` | O hash das entradas das metas muda; manter a versão regravaria metas sem marca da mudança |
| Dias elegíveis | Hoje e o dia anterior não confirmado (`ACTIVITY_PROVISIONAL_MAX_AGE_DAYS`) | Só hoje | A sincronização termina depois do fim do dia; só hoje deixaria o dia anterior sem ajuste até a confirmação |

## Decisão

Do usuário (28/11/2026): treino lançado só no app entra só no provisório; na confirmação vale só o que veio do Intervals.

Do Tech Lead:

1. Mesma fórmula e mesmo coeficiente do ajuste confirmado, com piso próprio do provisório (`ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL`) e o teto existente.
2. Vale para hoje e para o dia anterior não confirmado (`ACTIVITY_PROVISIONAL_MAX_AGE_DAYS`).
3. Média histórica, replay e calibração só com dias confirmados.
4. Nada é persistido; a conciliação é o próprio recálculo quando o dia confirma.
5. Treino do app sem calorias entra pela estimativa existente.
6. Sessão vinculada ao Intervals não conta, inclusive quando a importada foi excluída. Duplicata certa ou possível de uma importada conta uma vez.
7. Versão `adaptive-v2`; sem migração.
8. Invalidação no cliente ao concluir, editar e excluir treino.
9. A avaliação de sinais de composição corporal fica como documento de análise, sem mudar o estimador.

## Trade-offs e consequências

- Num dia com treino só do app, o ajuste aparece no dia e some na confirmação. A meta de um dia já passado muda até congelar em D+2.
- Dia que congela sem confirmação guarda o retrato que tinha.
- Excluir a atividade importada vinculada ao treino deixa o dia sem ajuste.
- Atividade importada pelo job do Intervals só aparece na leitura seguinte (cache do cliente).
- A troca de versão muda o hash das metas adaptativas dos dias não congelados (regravadas na leitura).
- O provisório nunca reduz a meta: um dia de descanso só reduz depois da confirmação.

## Impacto medido

Transcrito da seção 108 do mapa:

- Sem migração. Produção (leitura de 2026-11-28, Tech Lead): só o usuário 1 tem plano nutricional; o plano publicado vigente (desde 2026-11-06) está em `explicit_training` (não adaptativo); há um rascunho em `adaptive_balance`. Hoje nenhuma meta do dia muda em produção: o provisório aparece só na simulação (Evolução e Prévia) até um plano adaptativo ser publicado.
- DEV com cópia dos dados de produção do usuário 1 e o código desta entrega, bloco adaptativo da Evolução em 2026-11-28: uso `preview`; base adaptativa 2.638,6 kcal; atividade provisória do dia 931,0 kcal, toda importada (parcela só do app 0,0); média de atividade 692,8 kcal; ajuste provisório +142,9 kcal ((931,0 − 692,8) × 0,60); gasto estimado hoje 2.781,5 kcal; estado `provisional`. Antes desta entrega o mesmo bloco mostraria ajuste 0 e atividade de hoje vazia.
- `adaptive-v2` muda o hash das entradas das metas de plano adaptativo dos dias ainda não congelados (regravadas na leitura); não há plano adaptativo publicado em produção.
- Não medido: dia com treino só do app; conciliação na virada do dia com dados reais; efeito num plano adaptativo publicado.

## Status

Aceita em 2026-11-28.
