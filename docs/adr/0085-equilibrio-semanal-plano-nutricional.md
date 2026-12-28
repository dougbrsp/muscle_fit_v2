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

## Adendo #623 (21/12/2026): dia de fase fixo e decomposição do déficit

Decisão do mantenedor (opção A+B da issue #623):

- **Dia de fase fixo.** O dia de fase de manutenção (refeed ou diet break num plano que não é de manutenção, regra `daily_target.maintenance_phase_applies`) entra no `distribute` fixo no alvo de manutenção, com as guardas de piso e teto, e fica fora da redistribuição. O alvo semanal W não muda. Os dias livres de corte repartem W menos os fixos, então o refeed fica com déficit 0 e os dias de corte cumprem o prescrito proporcional. Antes, o refeed era diluído e saía com déficit.
- **Campos novos no bloco da semana** (`WeekDistribution.to_dict`, em `weekly_balance` da meta do dia e da prévia do plano), em kcal/semana, com déficit positivo = abaixo do gasto:
  - `prescribed_weekly_deficit_kcal`: soma do déficit que o motor daria a cada dia sem a fase (≈ 7 × D pela densidade do motor); fora do cutting por ritmo (`configured_rate` nulo) vem nulo, junto de `phase_discount_kcal`.
  - `phase_discount_kcal`: déficit que os dias de fase deixam de fazer.
  - `cycle_delta_kcal`: kcal que o ciclo de carboidratos e os tetos diários somaram à semana (positivo = menos déficit).
  - `target_weekly_deficit_kcal`: soma de (gasto − meta final).
  - `effective_weekly_rate`, `configured_rate` (só no cutting por ritmo) e `energy_density_kcal_per_kg`. A taxa efetiva usa a referência: peso e massa gorda do domingo da semana.
  - Por dia, `phase_fixed`.
  - Identidade aproximada: prescrito − desconto − Δ ciclo ≈ déficit das metas. O resíduo vem de dia passado gravado ou de corte por piso/teto.
- **`rate_applied`.** O `rate_applied` do dia redistribuído segue o delta real (`energy_density.weekly_rate_share_for_daily_kcal`); negativo significa superávit. O dia sem ritmo, como o de fase, continua `None`.
- **Check-in semanal.** O resumo (`WeekSummary.to_dict`) traz `prescribed_weekly_deficit_kcal`, `target_weekly_deficit_kcal`, `executed_weekly_deficit_kcal` e `weekly_deficit_limitations` (dono `weekly_balance.week_deficits`). O executado só sai com os dias completos mínimos da semana válida. A rota de detalhe expõe `weekly_deficit_items` com rótulos. Check-in antigo não tem as chaves (nulo).
- **Impacto em produção.** Medição de 21/12/2026, só leitura: 1 usuário com plano publicado e `weekly_balance` ligado, 0 planos publicados com padrão de fase; 1 período ativo de refeed (24 e 25/12). Mudam só as metas não congeladas da semana de 21 a 27/12 desse usuário: o refeed passa ao nível de manutenção e os dias de corte descem, com a soma semanal igual. Em semanas sem fase, kcal e hash ficam idênticos; muda só `rate_applied` no payload ao vivo. Sem migração e sem mudança de `ENGINE_VERSION`.

Nota (ADR 0092, 28/12/2026): desde a ADR 0092, o dia de fase entra na soma da semana com o valor em que ficou fixo, então o alvo semanal muda com ele, e o desconto da fase pode ser negativo.

## Nota #622 (21/12/2026): apresentação do gasto previsto pelo histórico

- Opção A do mantenedor: muda só a apresentação. Metas, `tdee_kcal`, previsão e `inputs_hash` continuam iguais (teste de linha de base em `test_nutricao_previsao_gasto_622.py`).
- Com `tdee_override_kcal` gravado na meta (em qualquer dia, inclusive passado congelado), a base da composição volta a ser a do modo: TMB no NEAT, TMB × fator no explícito, automático e embutido, gasto adaptativo médio no adaptativo. O resto vira a parcela `history_forecast`, estimada e com sinal (a média pode ficar abaixo da base + passos). A soma fecha com o total publicado. Dono: `energy_expenditure.tdee_breakdown(history_forecast=True)`.
- `Forecast` expõe `sample_size` e `day_kind`, e `Forecast.marker()` grava `{source, sample_size, day_kind}` em `inputs_json.forecast`, fora do `day_context` e do `inputs_hash`. O detalhe do dia relê o marcador na MESMA consulta do `tdee` gravado (`read_stored_energy`, sem SELECT extra) e o expõe como `forecast` (origem `history`, treino ou descanso), sem mudar `is_training_day` nem `training_kcal` e sem ler o Modelo atual.
- O rótulo traz o N e o tipo do dia ("média de 4 segundas com treino"). Meta gravada antes do #622 não tem o marcador e cai no rótulo genérico até ser regravada; como o marcador fica fora do hash, isso só acontece quando outra entrada do dia muda. Dia com sessão importada não tem override e segue o gasto real, sem a parcela.
- Impacto em produção: Leitura em 21/12: 5 metas com override, 1 usuário, 22 a 27/12, nenhuma no passado; muda só a exibição; kcal e hash idênticos. Sem migração e sem mudança de `ENGINE_VERSION`; o campo `inputs_json.forecast` fica fora do hash; as linhas já gravadas ficam sem o marcador (rótulo genérico) até o hash mudar, sem backfill.
