# ADR 0044: Fases de refeed e diet break na meta e no estimador adaptativo (`adaptive-v5`), em sombra (issue #385, lote L93c1)

- **Status**: Aceita, 2026-11-30. O código está na branch `feat/fases-refeed-dietbreak-l93c1` e ainda não foi promovido a produção.
- **Data**: 2026-11-30
- **Relaciona-se a**: issue #385 (§7); ADR 0043 (eventos de plano, `adaptive-v4`, mecânica do degrau recusada aqui para fases); ADR 0042 (estimador v3); ADR 0005 (gasto adaptativo em sombra); `docs/motores/FONTES_DA_VERDADE.md` (§94, bloco "Lote L93c1"); `docs/nutricao/CALCULOS_NUTRI.md` §3.4.

> **Versão vigente: `adaptive-v5.1` (ADR 0076, #547).** Esta ADR registra a v5 como foi aceita. A v5.1 não muda a exclusão de pesagens de fase, mas muda a mistura da base e a incerteza (ADR 0076). Os cenários 4, 5, 6b, 8, 6b com evento e 9 de `_V3_DOC` mudaram de base na v5.1 (ADR 0042).

## Contexto

Refeed e diet break mudam peso (água e glicogênio) e consumo por poucos dias. Sem registro, o estimador lê essa oscilação como inclinação (limitação do ADR 0043: "refeed, diet break ... continuam lidos como inclinação").

Decisão do usuário (#385 §7): refeed e diet break valem **por padrão no plano** e **por períodos com data**; o período com data prevalece sobre o padrão. O padrão já existia como calendário em `phases.propose_calendar` (diet break) e `phases.refeed_dates` (dias da semana de refeed no cutting), mas nenhum consumidor os aplicava ao dia.

Medição do Tech Lead no DEV (qualitativa, cópia de produção só leitura, sem números publicados): tratar o início e o fim da fase como **evento com degrau** (a mecânica do ADR 0043) seca a regressão com refeed semanal e com diet break de 14 dias (eventos e transições de 5 dias consomem as pesagens) e distorce a inclinação com 7 dias. Essa abordagem foi recusada.

Pontos verificáveis no código:
- `api/app/domain/nutrition/phases.py`: `PhasePattern`, `PhasePeriod`, `DAY_PHASE_KINDS`, `phase_kind_for_day` (resolvedor único).
- `api/app/domain/nutrition/daily_target.py`: `day_context_for(..., phase_kind=...)` e uso de `MAINTENANCE_KCAL_PHASES` em `compute_daily_target`.
- `api/app/domain/nutrition/adaptive_energy.py`: `ALGORITHM_VERSION = "adaptive-v5.1"` (era `"adaptive-v5"` quando esta ADR foi aceita; v5.1 na ADR 0076), `PHASE_WASHOUT_DAYS` (mapa por tipo: refeed 1, diet break 3; `PHASE_WASHOUT_DAYS_REFEED` e `PHASE_WASHOUT_DAYS_DIET_BREAK` alimentam o mapa), `DayInput.phase_kind`, `WindowDay.phase_excluded`, `phase_excluded_days` na saída, flag `phase_days_excluded` (`FLAG_PHASE_DAYS_EXCLUDED`).
- `api/app/nutrition_energy_service.py` e `api/app/nutrition_targets_service.py`: parâmetros `phase_pattern`, `phase_anchor`, `phase_periods` (vazios nesta entrega); cada serviço chama `phase_kind_for_day` e entrega o resultado.
- Testes: `api/tests/unit/test_nutrition_phases.py`, `test_nutrition_daily_target.py`, `test_nutrition_adaptive_energy.py`, `test_nutrition_adaptive_v3_replay.py` (cenários 10a, 10b, 10c).

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Tratamento no estimador | Excluir só as pesagens do dia de fase e do assentamento (o consumo fica na média e na cobertura) | Início e fim da fase como evento com degrau (ADR 0043) | Medição do Tech Lead no DEV: seca a regressão com refeed semanal e diet break de 14 dias; distorce com 7 dias |
| Onde se decide a fase do dia | Resolvedor único `phase_kind_for_day`, consumido pela meta e pelo estimador | Cada consumidor decidir a sua fase | Regra dos motores: um dono, nenhuma cópia; meta e estimador não podem divergir sobre o mesmo dia |
| Precedência | Período com data vence o padrão (o primeiro da sequência, se sobrepostos) | Padrão vence, ou soma | Decisão do usuário |
| Meta no dia de fase | Dia em manutenção pela regra existente (`MAINTENANCE_KCAL_PHASES`); refeed com ciclo de carbo é só um dia em manutenção | Regra nova de kcal ou de carbo para refeed | Sem regra paralela; o ciclo de carbo não ganha ramo novo |
| Assentamento | 1 dia após refeed (`PHASE_WASHOUT_DAYS_REFEED`), 3 dias após diet break (`PHASE_WASHOUT_DAYS_DIET_BREAK`) | Sem assentamento | O peso só volta ao patamar depois do fim da fase; valores de desenho |
| Âncora do padrão | Início da sequência de planos publicados com a mesma estratégia (calculada no L93c2) | Data de publicação do plano | Republicar o plano não deve reiniciar o protocolo |
| Versão | `ALGORITHM_VERSION = "adaptive-v5"` nesta decisão (vigente: `adaptive-v5.1`, ADR 0076); `ENGINE_VERSION` intacto | Subir `ENGINE_VERSION` | Estimador em sombra; sem fase, o resultado é o da v4 (mesma razão dos ADRs 0042 e 0043) |

## Decisão

- **(a) Resolvedor único.** `phases.phase_kind_for_day(day, pattern, anchor, periods)` devolve `REFEED`, `DIET_BREAK` ou `None`. Período com data que contém o dia vence o padrão. O padrão usa o calendário de `propose_calendar` a partir da âncora: bloco de diet break dá `DIET_BREAK`; dia de refeed dentro de bloco de cutting dá `REFEED`. Sem padrão, sem âncora ou dia antes da âncora, devolve `None`.
- **(b) Meta.** `day_context_for` recebe `phase_kind` já resolvido (também em dia futuro). Em `MAINTENANCE_KCAL_PHASES` o dia vai para a manutenção pela regra existente de `compute_daily_target`. Refeed com ciclo de carbo ligado é só um dia em manutenção; nenhuma regra extra de carbo foi criada.
- **(c) Estimador.** Só as PESAGENS do dia de fase e do assentamento seguinte (1 dia após refeed, 3 após diet break) ficam fora da regressão (sem degrau, sem evento). O CONSUMO desses dias continua na média e na cobertura. Motivo (balanço energético): água e glicogênio distorcem o peso, não a energia comida; a inclinação do peso já contém a energia desses dias, então tirar o consumo e manter a variação de peso do período descasaria o balanço. A versão anterior desta decisão excluía também o consumo e piorou o observado (refeed semanal: 2394 contra 2612 sem marcar, real 2600); foi corrigida após a revisão. A suficiência do peso (pesagens por semana, maior lacuna) conta as pesagens reais, como na transição da v4. Marca: `WindowDay.phase_excluded`, lista `phase_excluded_days` na saída e flag `phase_days_excluded`.
- **(d) Âncora.** O padrão é ancorado no início da sequência de planos publicados com a mesma estratégia. Esse cálculo, o armazenamento do padrão e dos períodos e as telas são do L93c2. Nesta entrega os serviços aceitam `phase_pattern`, `phase_anchor` e `phase_periods`, mas recebem os valores vazios, então nada é marcado em produção.
- **(e) Versão.** `ALGORITHM_VERSION = "adaptive-v5"` nesta decisão; vigente: `adaptive-v5.1` (ADR 0076). `ENGINE_VERSION` não muda. Sem fase marcada, a exclusão não atua, e a v5 manteve a mistura e a base da v4 (a v5.1 mudou a mistura, ADR 0076).

Constantes ("desenho", não calibradas): `PHASE_WASHOUT_DAYS_REFEED` = 1, `PHASE_WASHOUT_DAYS_DIET_BREAK` = 3 (`adaptive_energy.py`).

## Trade-offs

- **Ganha:** uma regra de fase com um dono, usada pela meta e pelo estimador; sem degrau nem evento, portanto sem secar a regressão.
- **Paga:** pesagens excluídas reduzem a amostra; a qualidade cai com muitas fases (ver Limitações).
- **Paga:** nesta entrega nada é marcado (parâmetros vazios); o ganho só aparece com o L93c2.

## Consequências

**Código e mapa.** Dono: `api/app/domain/nutrition/phases.py` (fase do dia) e `adaptive_energy.py` (exclusão no estimador). Mapa: `docs/motores/FONTES_DA_VERDADE.md` §94, bloco "Lote L93c1". A guarda de fontes (`api/tests/unit/test_guarda_fontes_da_verdade.py`) foi atualizada no mesmo lote.

**Impacto em produção.** Medido por replay sintético (`api/tests/unit/test_nutrition_adaptive_v3_replay.py`, gasto verdadeiro de 2600 kcal, média dos últimos 21 dias de estado; cada cenário roda marcado e "sem marcar", e `test_tabela_v2_vs_v3` imprime a tabela completa):
- Cenários: 10a refeed semanal de 2 dias (água de +0,8 kg no dia seguinte), 10b diet break de 7 dias (+1,0 kg no início), 10c diet break de 14 dias (+1,0 kg no início).
- Observado (real 2600), marcado / sem marcar: 10a 2605 / 2612; 10b 2551 / 2491; 10c 2637 / 2538.
- `test_fase_marcada_nao_pior_que_sem_marcar` afirma que o marcado fica pelo menos tão perto do real quanto o sem marcar. Os testes sintéticos do motor usam tolerância de 3% (diet break de 14 dias, 6%).
- Os cenários anteriores não têm fase e mantinham os valores da `adaptive-v4` (`_V3_DOC`, tolerância de 2%). Na v5.1 (ADR 0076), os cenários 4, 5, 6b, 8, 6b com evento e 9 mudaram de base (ADR 0042, tabela "Replay v5.1"). Os cenários 10a a 10c abaixo são da v5 e não foram reconferidos na v5.1 nesta entrega.
- Dados reais (qualitativo): sem fase marcada no DEV, nada muda; a comparação com evento com degrau foi feita pelo Tech Lead e motivou a recusa dessa opção. Sem números publicados por privacidade.
- Produção: nenhum plano publicado usa `adaptive_balance` (medição de 28/11), e os serviços recebem parâmetros de fase vazios; nenhuma meta publicada muda. Sem migração e sem escrita.
- Não medido: telas e custo de tempo.

**Limitações.**
- Diet break de 14 dias: com 17 dias sem pesagem válida (fase mais assentamento), a regressão fica mais ruidosa; por isso a tolerância do teste é 6% (demais 3%).
- Constantes de assentamento (1 e 3 dias) sem calibração com dados reais.
- A âncora, o armazenamento e as telas não existem ainda (L93c2); sem eles nada é marcado.

**Próximo lote.** L93c2: armazenamento do padrão e dos períodos, cálculo da âncora e telas. A L93c2 terá o próprio "Impacto em produção" medido: ao passar padrão e períodos, a meta de TODOS os modos de plano vai para a manutenção nos dias de fase e os hashes dessas metas mudam. L93d segue conforme o ADR 0043.

## Status

Aceita em 2026-11-30. Código na branch `feat/fases-refeed-dietbreak-l93c1`. Sem dados pessoais de usuário real neste documento.
