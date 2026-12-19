# ADR 0085 - Equilíbrio semanal do plano alimentar

Status: aceita (19/12/2026). Issue #598.

## Contexto

Nos modos de gasto variável o ajuste do objetivo (déficit/superávit) é cobrado inteiro em cada dia isolado: o dia de treino fica muito acima e o de descanso pode ficar abaixo da TMB.

## Decisão

- Dono único: `api/app/domain/nutrition/weekly_balance.py`. Alvo semanal W = soma dos alvos que o motor daria a cada dia. Dias livres (hoje e futuros) dividem `W − metas já gravadas dos dias passados`: `alvo = restante/n + 0,5 × (gasto do dia − gasto médio dos livres)` (`WEEKLY_BALANCE_SPREAD_SHARE`). Exemplo: 3 descansos de 2.210 e 4 treinos de 3.250, déficit 300: média 2.504, descanso 2.207, treino 2.727 (+1 kcal de arredondamento no dia de maior gasto, para a soma fechar).
- Saldo só pelo gasto: a ingestão passada não altera nada. Dia passado sem meta gravada fica no alvo bruto do motor.
- Piso diário (`weekly_balance_floor_kcal`, NULL = TMB, nunca abaixo do piso de segurança do cutting nem de `daily_kcal_limits`) e teto opcional (`weekly_balance_cap_kcal`): o corte vira dia fixo e é redistribuído entre os demais até estabilizar. Inviável: limitação `weekly_balance_infeasible`, sem erro.
- Ciclo de carboidratos e tetos diários seguem por cima do alvo distribuído (`DayContext.kcal_override` substitui `alvo.kcal` antes do split de macros; entra no hash do dia).
- Chave `weekly_balance` por plano (migração 146: `weekly_balance TINYINT(1) NOT NULL DEFAULT 0`, piso e teto `INT NULL`). Rascunho novo liga; edição herda; coluna ausente = desligado. Ignorada no modo fator incluído e com gramas manuais.
- Prévia e meta do dia expõem `weekly_balance` (gasto médio, alvo médio, piso e teto aplicados, alvos por dia). O "gasto médio" do bloco é a média dos dias LIVRES da semana (hoje e futuros), não dos 7 dias: só coincide com a média de 7 dias quando a semana está completa (segunda-feira, sem dia passado); rótulos em `labels.py`; o front só exibe. Constantes espelhadas em `motor-constants.generated.json`.

- Treino futuro (dono: `forecast_expenditure`, `training_weekdays_from_template`): os dias de treino são os do Modelo ativo. O gasto de um dia ainda por vir (ou de hoje antes de treinar) é a média do gasto real dos mesmos dias da semana nas `WEEKLY_BALANCE_HISTORY_WEEKS` (4) semanas anteriores, treino com treino e descanso com descanso. Sem histórico do tipo: previsto pelos minutos do slot do Modelo (no adaptativo, a estimativa do dia) ou o gasto base. Modelo sem dias da semana: sem previsão, com a limitação `weekly_balance_no_forecast`. Falha na leitura do Modelo: sinal próprio, limitação `weekly_balance_forecast_unavailable` (log com `exc_info`). O histórico da previsão só tem datas anteriores a hoje. Semana inteira já passada fecha nos valores gravados, sem `weekly_balance_infeasible` (só o corte por piso/teto é inviável).
- Limitação conhecida: a semana inteira usa o plano do dia pedido; plano trocado no meio da semana não recompõe os dias já gravados com o plano anterior. A leitura das metas gravadas vai de segunda até `min(hoje, segunda + 7)` (exclusivo).
- Piso e teto do dia compostos no dono (`day_limits`). Dia passado em aberto é recalculado até congelar; o dia fixo usa o alvo pré-ciclo gravado. A base do ciclo de carboidratos é única.
- Custo: +1 SELECT de metas gravadas, mais a leitura do Modelo e do histórico, por carga com o equilíbrio ativo. Os 7 dias brutos e o `distribute()` rodam uma vez por semana e plano (memo em `UserInputs.week_cache`).

## Impacto em produção

Medição em produção de 19/12/2026 (só leitura): 10 planos publicados (adaptive_balance 3, auto_intervals 2, explicit_training 2, included_in_factor 3) e 1 rascunho explicit_training com gramas manuais. Todos ficam com a chave desligada (DEFAULT 0): 0 metas publicadas mudam.

Planos publicados não mudam: a coluna nasce 0 (desligado) e a distribuição só roda com a chave ligada. Só rascunhos criados depois do deploy nascem ligados; ao publicá-los, o plano passa a distribuir a semana. Planos existentes só mudam se o usuário ligar a chave e publicar nova versão. Replay dos modos atuais com a chave desligada idêntico (hash dos planos inalterado).

## Riscos

Ativar no meio da semana faz os dias restantes compensarem metas gravadas pela regra antiga. O dia passado é recalculado até congelar (dois dias após a data); depois a meta gravada fica e o dia fixo usa o alvo pré-ciclo. Sem Modelo com dias da semana, o treino futuro não é previsto (`weekly_balance_no_forecast`).
