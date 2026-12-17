# ADR 0042: Estimador adaptativo v3 (`adaptive-v3`), em sombra (issue #385, lote L92)

- **Status**: Aceita, 2026-11-29. O código está na branch `feat/adaptativo-v3-estimador-l92` e ainda não foi promovido a produção.
- **Data**: 2026-11-29
- **Relaciona-se a**: issue #385; `docs/motores/FONTES_DA_VERDADE.md` (§94, bloco "Lote L92 (2026-11-29, #385)", e §93 para o peso de tendência); `docs/nutricao/CALCULOS_NUTRI.md` §3.4; ADR 0005 (gasto adaptativo em sombra, quarto modo); ADR 0040 (ajuste provisório do mesmo dia, formato de referência desta série); ADR 0041 (último ADR de nutrição, mesmo formato).

> **Atualizado por ADR 0043 (L93a, #385):** eventos de plano (troca de estratégia e mudança de meta) passam a tratar o degrau de patamar quando o plano registra a mudança, em `adaptive-v4`. Sem evento, vale a decisão k deste ADR. Detalhes e limitações no ADR 0043.

> **Atualizado por ADR 0076 (`adaptive-v5.1`, #547):** a decisão (l) (mistura que persegue a qualidade) e a parte de incerteza da decisão (i) foram revistas. `mix_weight` fica em 0 até a primeira evidência, sobe até 1 e não recua; em suspensão a incerteza cresce com a idade do dado. As bases dos cenários 4, 5, 6b, 8, 6b com evento e 9 mudaram na v5.1 (tabela "Replay v5.1" abaixo).

## Contexto

O estimador da v2 (`ALGORITHM_VERSION = "adaptive-v2"`, em `api/app/domain/nutrition/adaptive_energy.py`) tinha cinco limitações que afetam a qualidade do gasto habitual:

1. **Dias sem pesagem viravam pontos planos.** A inclinação do peso era ajustada sobre a EMA diária, e um dia sem pesagem entrava como ponto repetido, achatando a regressão.
2. **Consumo e inclinação não estavam alinhados.** A média de ingestão usava os dias completos da janela inteira, enquanto a inclinação usava o período do peso. Quando o peso tinha um degrau de patamar antes do período, a inclinação e o consumo descreviam intervalos diferentes.
3. **Confiança só por contagem de dias.** A rampa da v2 (7 a 21 dias completos) não via a qualidade real da inclinação nem a cobertura do consumo. Oito dias sem pesagem e 40% de dias parciais podiam parecer "confiança alta" ou "baixa" sem refletir o erro real.
4. **Janela fixa de 21 dias.** Em usuários com pouca amostragem, 21 dias não passavam nos critérios e a estimativa ficava suspensa; não havia ampliação.
5. **Degrau persistente lido como inclinação.** Uma troca de fase com água e glicogênio muda o peso em um patamar; a v2 só tratava salto isolado (outlier) e não distinguia o patamar persistente da tendência. A v3 não resolve esse ponto por detecção automática (ver Decisão, item k): o tratamento por eventos conhecidos fica para o L93.

O contrato da issue #385 pede três resultados: (a) gasto habitual com qualidade; (b) gasto previsto do dia; (c) meta final. O L92 entrega só o primeiro. Os outros dois ficam para L93 a L96 (ver "Próximos lotes").

Regra permanente de motores (`CLAUDE.md` do projeto): a regra do gasto mora no motor dono (`adaptive_energy.py`, `weight_trend.py`). Telas, SQL e prompts só consomem o valor pronto.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Versão do estimador | Nova `ALGORITHM_VERSION` = `adaptive-v3`, `ENGINE_VERSION` intacto (`nutrition-v8`) | Subir `ENGINE_VERSION` | A mudança é do estimador em sombra; subir o motor inteiro mexeria em todas as metas. Planos sem o bloco adaptativo publicado não mudam |
| Persistência do estado | Sem migração: estado recalculado por replay de 90 dias (`step`/`replay`) | Colunas novas com estado persistido | Evita migração neste lote. Custo: o replay custa mais a cada chamada (janela de 90 dias) |
| Payload | Aditivo (`confidence` e campos novos; campos antigos mantidos) | Trocar o formato | Consumidores atuais continuam lendo |
| Inclinação | OLS sobre as pesagens reais nas datas medidas | EMA como regressão (v2) | A EMA é boa para exibir, mas dia sem pesagem não pode virar ponto. A EMA segue só para exibição e para a regra do outlier |
| Erro-padrão da inclinação | Só com ≥ `SLOPE_SE_MIN_READINGS` (5) pesagens usadas no segmento; abaixo disso o componente de precisão vale 0 | EP com menos de 5 pesagens | Com poucas pesagens, `SSR / (n − 2)` é instável demais para medir a precisão da inclinação |
| Janela | 28 dias; ampliada para 42 só com critério de amostragem ou de inclinação imprecisa, e só se a de 42 passa na amostragem e tem consumo nas duas metades | Janela fixa de 42 ou de 28 | 28 responde mais rápido; 42 só entra quando 28 não tem sinal suficiente |
| Qualidade | `confidence` = menor componente (cobertura do consumo, pesagens por semana, maior intervalo sem pesagem, precisão da inclinação em kcal, estabilidade 28 × 42 dias) | Média dos componentes ou probabilidade | Média esconde o componente fraco; o menor é conservador e explicável. Não é probabilidade (ver Decisão) |
| Rampa do consumo na qualidade | Dias completos do período alinhado ao peso (`QUALITY_INTAKE_COMPLETE_DAYS_RAMP`, 7 a 21) | Fração de dias completos do período | Depois de um corte de segmento o período encurta e a fração inflaria para 1,0 com poucos dias |
| Peso da mistura da base | `mix_weight` persegue a qualidade com passo máximo de 0,05 por dia (v5.1, ADR 0076: alvo 1 após a evidência, sem recuo); ele também faz a transição bootstrap → adaptativo | `base = lerp(..., qualidade)` direto | Com a qualidade direta, um componente que despenca num dia faz a base pular 100 a 300 kcal. O passo limita o salto da base; o passo de 75 kcal de `EXPENDITURE_MAX_STEP_KCAL` só protege o adaptativo, não a mistura |
| Degrau de peso (patamar < 3 kg) | Sem detecção automática. Tratamento por evento conhecido do plano (troca de estratégia e mudança de meta) no L93; refeed e diet break no L93c. Mudança de patamar ≥ 3 kg segue pelo caminho do outlier (`OUTLIER_DEVIATION_KG`, `OUTLIER_ACCEPT_STREAK`), como no develop | Detecção causal com confirmação (4 pesagens e 1,0 kg); tratar como outlier com limiar menor; regressão robusta | Medição no Monte Carlo (Decisão, item k): a detecção dava falso degrau em 42–68% das séries. Um falso degrau suspende a atualização por cerca de 2 semanas |
| Incerteza | 1 erro-padrão, EP da inclinação × densidade e EP da média do consumo em quadratura | Intervalo de confiança formal | Hipóteses de independência e normalidade não foram testadas; 1 EP é a leitura honesta do que o dado sustenta |
| Sensibilidade da composição | Densidade do dono com a massa gorda × 0,5 e × 2 | Fração de gordura ± 0,15 (v3 inicial) | A entrada que varia é a massa gorda, que é o dado da bioimpedância; a curva continua só no dono |

## Decisão

Do Tech Lead (decisões reversíveis, 2026-11-29):

- **(a) Versão.** `ALGORITHM_VERSION = "adaptive-v3"` (`adaptive_energy.py`). `ENGINE_VERSION` continua `nutrition-v8` (`daily_target.py`). O bloco adaptativo é só simulação (sombra).
- **(b) Payload aditivo.** `confidence` passa a ser a qualidade (0 a 1), igual ao menor componente de `quality_components`. Campos novos: `window_selection_reason`, `intake_coverage`, `quality_components`, `quality_reasons`, `quality_inputs`, `weight_slope_se_kg_per_day`, `max_weighin_gap_days`, `observed_uncertainty_kcal`, `composition_sensitivity`, `estimate_age_days` e `mix_weight`. Não há campo nem flag de degrau (ver k).
- **(c) Sem migração, estado por replay.** O estado é reconstruído por `replay` sobre 90 dias de entradas, com a mesma função `step` usada pela sombra. Não há coluna nova.
- **(d) `adaptive_tdee.py` intocado até o L93.** Ele atende o check-in e a sugestão por IA (ADR 0005), que não fazem parte deste lote.
- **(e) Janela e critérios.** Janela principal de 28 dias (`WINDOW_DAYS`), ampliada para `EXTENDED_WINDOW_DAYS` = 42 pelos motivos `WINDOW_REASON_EXTENDED_LOW_SAMPLING` ou `WINDOW_REASON_EXTENDED_IMPRECISE_SLOPE` (EP da inclinação × densidade acima de `WINDOW_EXTEND_SLOPE_SE_KCAL`, ou EP ausente). A ampliação só acontece se a janela de 42 passa no critério de amostragem e tem cobertura de consumo ≥ `MIN_INTAKE_COVERAGE_SHARE` em cada metade do período (`worst_half_share`). Sem isso, a de 42 não é candidata nem comparadora da estabilidade; `window_comparator_valid` registra o caso. Não há histerese entre 28 e 42 (ver Limitações).
- **(f) OLS sobre pesagens reais.** Pesagem carregada (dia sem pesagem medida) não é ponto. `weight_trend.assess_window` faz a regressão sobre as datas reais. `TREND_WINDOW_DAYS` de 21 para 28 (`weight_trend.py`).
- **(g) Consumo alinhado ao peso.** A média de ingestão começa no último degrau de patamar (corte de segmento) e exige `MIN_INTAKE_COVERAGE_SHARE` = 0,5 de cobertura, além de `MIN_COMPLETE_DAYS_IN_WINDOW`.
- **(h) Qualidade não é probabilidade.** `confidence` mede a robustez do dado disponível. Não é a chance de o gasto estimado estar certo. A UI e o texto devem usar "qualidade", não "probabilidade" ou "acerto".
- **(i) Incerteza = 1 erro-padrão.** `observed_uncertainty_kcal` é um erro-padrão, não um intervalo de confiança. As fontes (inclinação e consumo) são tratadas como independentes; isso é uma premissa. Em suspensão, a incerteza e a composição repetem os últimos valores válidos.
- **(j) Sensibilidade da composição.** `composition_sensitivity` recalcula o observado com a densidade do dono (`energy_density.tissue_energy_density`) para a massa gorda × `COMPOSITION_FAT_MASS_FACTOR_RANGE` (0,5 e 2,0). Varia a entrada, não a curva; a faixa mostra a sensibilidade, não corrige viés.
- **(k) Degrau de patamar: sem detecção automática (decisão do usuário, 29/11).** A versão inicial do L92 detectava degrau causal (confirmação com 4 pesagens, `STEP_*`, campos `weight_step_*`, flag `weight_step_detected`). Ela foi removida antes do merge. Medição (Monte Carlo sintético, 200 séries de 90 dias, σ de 0,7 a 1,0 kg, cerca de 20% dos dias sem pesagem): de 42% a 68% das séries tiveram degrau falso; a sensibilidade para +2 kg foi de 48% a 66%. Margens relativas ao ruído (k × MAD) não atingiram ao mesmo tempo ≤ 2% de falso e ≥ 80% de sensibilidade (k = 3: 9% a 12% de falso, 12% a 38% de sensibilidade). Um falso degrau suspende a atualização por cerca de 2 semanas. O script dessa simulação não está versionado no repositório (busca por Monte Carlo em 29/11 sem resultado); a medição é registrada aqui como fato do Tech Lead, não como teste da suíte. **Regra que fica:** degrau abaixo de `OUTLIER_DEVIATION_KG` (3 kg) entra como inclinação até o L93, que o trata por evento conhecido (troca de fase, refeed, diet break, aumento de carbo). Mudança de patamar ≥ 3 kg segue pelo caminho do outlier (`OUTLIER_ACCEPT_STREAK`), que re-semeia a EMA e marca `level_shift`; o corte de segmento da regressão vale só para esse `level_shift`.
- **(l) Peso da mistura (decisão do usuário, 29/11).** A base é `base = média_bootstrap + (adaptativo − média_bootstrap) × mix_weight`. `mix_weight` persegue a qualidade com passo máximo `MIX_WEIGHT_MAX_DAILY_STEP` = 0,05 por dia, partindo de 0. Com qualidade baixa (por exemplo, lacuna de pesagem), a base se aproxima da fórmula gradualmente, em vez de congelar no último valor. Efeito: até 20 dias para o peso chegar a 1 após o primeiro adaptativo. `confidence` continua sendo a qualidade (exibição e bloqueio), não o peso. **Revista pela ADR 0076 (v5.1):** o peso sai de 0 só com evidência (`MIX_EVIDENCE_MIN_CONFIDENCE` = 0,40), sobe até 1 com passo de 0,05 por dia e não recua; parado em suspensão.
- **(m) Hash.** `mix_weight` não entra no hash das entradas do dia, mas `base_kcal` e `estimated_kcal` entram. Por isso as metas adaptativas não congeladas mudam de hash. Nenhum plano publicado usa `adaptive_balance`.
- **(n) Rampas da qualidade.** `QUALITY_INTAKE_COMPLETE_DAYS_RAMP` = (7; 21) dias completos do período alinhado ao peso: conta dias completos, não a fração do período (o corte de segmento encurta o período, e a fração inflaria a qualidade). `QUALITY_WEIGHINS_PER_WEEK_RAMP` = (1,0; 3,0). As demais estão na tabela abaixo.
- **(o) Erro-padrão mínimo.** `SLOPE_SE_MIN_READINGS` = 5 (`weight_trend.py`): o EP da inclinação só existe com ≥ 5 pesagens usadas no segmento. Sem EP, o componente `QUALITY_SLOPE_PRECISION` vale 0 e a janela é ampliada pelo motivo de inclinação imprecisa (ver (e)).

### Tabela de constantes novas e alteradas

Todas com origem "desenho" (escolha de projeto, sem fonte bibliográfica e sem calibração com dados reais). Os nomes são os do dono (`adaptive_energy.py`, `weight_trend.py`); os valores são os do código atual.

| Constante | Valor | Origem |
|---|---|---|
| `ALGORITHM_VERSION` | `"adaptive-v3"` | versão do estimador |
| `EXTENDED_WINDOW_DAYS` | 42 | desenho |
| `WINDOW_EXTEND_SLOPE_SE_KCAL` | 150 kcal | desenho |
| `MIN_INTAKE_COVERAGE_SHARE` | 0,5 | desenho |
| `QUALITY_INTAKE_COMPLETE_DAYS_RAMP` | (7; 21) dias completos do período alinhado | desenho (reproduz a rampa da v2) |
| `QUALITY_WEIGHINS_PER_WEEK_RAMP` | (1,0; 3,0) | desenho |
| `QUALITY_WEIGHIN_GAP_DAYS_RAMP` | (14; 3) dias | desenho |
| `QUALITY_SLOPE_SE_KCAL_RAMP` | (400; 100) kcal | desenho |
| `QUALITY_WINDOW_DIFF_KCAL_RAMP` | (400; 100) kcal | desenho |
| `COMPOSITION_FAT_MASS_FACTOR_RANGE` | (0,5; 2,0) | desenho (substitui `COMPOSITION_FAT_SHARE_DELTA`, que saiu do código) |
| `MIX_WEIGHT_MAX_DAILY_STEP` | 0,05 por dia | desenho |
| `SLOPE_SE_MIN_READINGS` | 5 pesagens | desenho (`weight_trend.py`) |
| `TREND_WINDOW_DAYS` (alterada) | 21 → 28 | desenho (`weight_trend.py`) |

Removidas antes do merge (não existem no código; ver k): `STEP_CONFIRM_READINGS`, `STEP_REFERENCE_MIN_READINGS`, `STEP_MIN_KG`.

`ENGINE_VERSION` (`nutrition-v8`) não muda.

## Impacto em produção

**Replay sintético (medido).** Teste `api/tests/unit/test_nutrition_adaptive_v3_replay.py`, executado com 17 passed e 1 skipped (o de regeneração da fixture de v2 só roda com a flag `MUSCLEFIT_REGENERAR_V2`). A v2 é a fixture dourada `_V2_DOURADO` (commit `2f4f261`, último com `adaptive-v2`), e a v3 é fixada em `_V3_DOC` (tolerância de 2% nos kcal, 0,03 na qualidade e janela exata). Gasto verdadeiro sintético: 2600 kcal. Cada número é a média dos últimos 21 dias de estado (`AVALIADOS`, `_resumo`). Os números são de dados sintéticos de entrada, não de usuário.

| cenário | v2 observado / base / qualidade / janela | v3 observado / base / qualidade / janela |
|---|---|---|
| 1 perda estável | 2505 / 2508 / 1,00 / 21 | 2506 / 2507 / 1,00 / 28 |
| 2 manutenção com ruído | 2571 / 2580 / 1,00 / 21 | 2567 / 2568 / 1,00 / 28 |
| 3 ganho | 2621 / 2627 / 1,00 / 21 | 2616 / 2617 / 1,00 / 28 |
| 4 8 dias sem pesagem | 2458 / 2482 / 1,00 / 21 | 2511 / 2471 / 0,85 / 28 |
| 5 40% dos dias parciais | 2518 / 2292 / 0,36 / 21 | 2506 / 2411 / 0,71 / 28 |
| 6a outlier +4 kg | 2497 / 2503 / 1,00 / 21 | 2502 / 2504 / 1,00 / 28 |
| 6b degrau persistente +2 kg (limitação) | 2272 / 2363 / 1,00 / 21 | 2152 / 2289 / 0,66 / 28 (degrau lido como inclinação) |
| 7 três pesagens por semana | 2461 / 2451 / 1,00 / 21 | 2512 / 2505 / 1,00 / 28 |
| 8 lacuna de 8 dias + consumo só na metade recente | 2446 / 2229 / 0,29 / 21 | 2554 / 2207 / 0,21 / 28 (base varia no máximo 75 kcal por dia) |

Replay v5.1 (#547, ADR 0076), mesmos cenários e `_V3_DOC` de `api/tests/unit/test_nutrition_adaptive_v3_replay.py` (gasto verdadeiro 2600 kcal; média dos últimos 21 dias de estado). "Base antes" é a da tabela acima (v3), exceto "6b com evento" e "9", cujas bases antes são da v4 (ADR 0043, §94). Só mudam as bases dos cenários abaixo; 1 a 3, 6a e 7 mantêm a base.

| cenário | base antes (v3 ou v4) | base v5.1 | observado v5.1 | qualidade v5.1 | janela v5.1 |
|---|---|---|---|---|---|
| 4 8 dias sem pesagem | 2471 | 2510 | 2511 | 0,85 | 28 |
| 5 40% dos dias parciais | 2411 | 2507 | 2506 | 0,71 | 28 |
| 6b degrau persistente +2 kg (limitação) | 2289 | 2268 | 2152 | 0,66 | 28 |
| 8 lacuna de 8 dias + consumo recente | 2207 | 2560 | 2554 | 0,21 | 28 |
| 6b com evento | 2500 (v4) | 2508 | 2513 | 0,98 | 28 |
| 9 cutting→manutenção | 2496 (v4) | 2528 | 2518 | 0,83 | 28 |

Leitura:

- Cenários estáveis (1 a 3 e 6a): v3 e v2 dão resultados próximos. O observado fica cerca de 94 kcal abaixo do gasto sintético nas duas versões. Não é erro de estimador; é a premissa de densidade (Forbes/Hall do motor frente aos 7700 kcal/kg usados para fabricar o dado sintético).
- Dias sem pesagem e parciais (4 e 5): a qualidade cai (0,85 e 0,71) em vez de ficar alta, e a base da v3 não cai por falta de dado.
- Degrau (6b): **a v3 não detecta o degrau** (decisão k). O observado (2152) fica 17% abaixo do sintético de 2600; a v2 ficava 12,6% abaixo. Ou seja, nesse cenário a v3 é pior no observado e a base fica mais baixa que a v2 (2289 contra 2363). Isso é a limitação aceita até o L93.
- Lacuna com consumo recente (8): sem degrau, a janela fica em 28 e a base varia pouco. A qualidade de 0,21 sinaliza a fraqueza.
- Nos sintéticos, o bootstrap fica em ~2160 kcal (sem atividade). Por isso a base com qualidade baixa fica abaixo do real (cenários 4, 5 e 8).

**Dados reais (medido no DEV).** Medido em 29/11 no DEV com cópia de produção: 1 usuário com histórico, sem plano adaptativo publicado, só leitura. Números não publicados por privacidade. Resultado qualitativo: sem degraus falsos (não há mais detecção de degrau); variação diária da base pequena e limitada pelo passo de `mix_weight`; qualidade limitada pela lacuna de pesagem; base acima da v2 enquanto a lacuna estiver na janela, por decisão do usuário de manter a aproximação gradual da fórmula (`mix_weight`).

**Em produção.** Nenhum plano publicado usa `adaptive_balance` (`docs/nutricao/ANALISE_SINAIS_CORPORAIS_364.md`), então nenhuma meta publicada muda. Muda só o bloco em simulação (sombra) do painel e do diário. Metas adaptativas não congeladas são regravadas com a nova versão do hash, como na v2. Sem migração. `ENGINE_VERSION` intacto.

**Não medido:** telas em navegador. A UI ainda não mostra `quality_reasons`, nem os rótulos de janela e de componente (ver Limitações).

## Limitações

- **Consumo e peso não separam erros.** Um erro sistemático no registro de alimentos e um erro na balança entram juntos no gasto observado. A incerteza trata as fontes como independentes; se não forem, o intervalo real é maior.
- **Degrau de patamar sem tratamento (cenário 6b).** Sem detecção automática (decisão k), um degrau persistente abaixo de 3 kg (água e glicogênio após troca de fase) entra como inclinação da regressão. No cenário sintético de +2 kg, o observado fica 17% abaixo do real (v2: 12,6%), e a qualidade (0,66) não identifica o degrau. Sem evento conhecido do plano na janela, o gasto desse intervalo não é confiável. O teste `test_limitacao_degrau_persistente_lido_como_inclinacao` fixa esse caso (sem evento) e continua válido; o caso com evento de plano fica para o L93. Refeed e diet break continuam sem evento até o L93c.
- **Sem histerese 28 × 42.** Perto do limiar de precisão da inclinação, a janela alterna entre 28 e 42. O teste `test_trocas_de_janela_em_cenario_limitrofe_documentam_a_falta_de_histerese` fixa 2 trocas em 20 dias num cenário limítrofe; uma histerese futura deve reduzir essa contagem.
- **Mistura lenta.** Com qualidade baixa, a base fica perto da estimativa inicial por até 20 dias após o primeiro adaptativo (ver (l)). É a decisão do usuário, mas quem lê a base precisa saber que ela não é o último gasto aprendido.
- **Sem calibração.** Todas as constantes novas são de desenho. Não foram calibradas com dados reais; a calibração precisa de histórico real de usuário.
- **Densidade de tecido.** A densidade (Forbes/Hall) pesa diretamente no observado; a sensibilidade da massa gorda (× 0,5 e × 2) só mostra a faixa, não corrige um viés.
- **Rótulos sem consumidor.** `labels.WINDOW_SELECTION_REASON_LABELS` e `labels.QUALITY_COMPONENT_LABELS` existem, mas a tela ainda não os consome, e `quality_reasons` não aparece na UI. Consumo pela tela: L96.

## Próximos lotes

- **L93:** eventos de plano (troca de estratégia e mudança de meta) como degrau de peso.
- **L93c:** refeed e diet break como eventos (o registro ainda não existe).
- **L93d:** política por objetivo, revisão semanal reconciliada, fases. Aqui `adaptive_tdee.py` passa a consumir a v3.
- **L94:** macros, ciclo e limites.
- **L95:** treino no dia (ajuste provisório e confirmação).
- **L96:** telas (inclui exibir `quality_reasons` e os rótulos de janela e de componente).

## Decisões pendentes do usuário

1. Déficit do cutting por percentual do gasto ou por ritmo semanal.
2. Dia baixo do ciclo abaixo da TMB: permitir ou bloquear.
3. Treino só do app: entra no gasto após confirmação (ADR 0040).

## Status

Aceita em 2026-11-29. Código na branch `feat/adaptativo-v3-estimador-l92`, ainda não promovido a produção. Sem dados pessoais de usuário real neste documento.
