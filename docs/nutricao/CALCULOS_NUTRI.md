# Cálculos de nutrição: como a meta do dia é montada

- **Data de referência**: 08/11/2026. Atualizado em 17/11/2026 só nas regras da kcal informada (ADR 0016); os exemplos numéricos da seção 6 são de 08/11 (`nutrition-v3`, com a kcal da sessão descontada do repouso) e NÃO foram refeitos: em `nutrition-v5` a kcal informada entra ativa, sem esse desconto.
- **Motor**: `api/app/domain/nutrition/`, `ENGINE_VERSION = "nutrition-v6"` (`daily_target.py`).
- **Código lido**: worktree `agent-a9b5f1502049a983d`, branch `fix/tdee-desconta-repouso-sessao`. A leitura não usou git, então o commit `a091ddb3` informado pelo líder não foi conferido aqui. As linhas citadas foram conferidas nesta leitura e podem deslocar com novos commits; onde não há linha, a referência é o nome da função.
- **Fontes**: ADR 0005 (gasto adaptativo), ADR 0007 (gordura pela fração configurada), ADR 0008 (desconto do repouso, atividades do Intervals e dedup; o desconto da kcal informada foi substituído pela ADR 0016), ADR 0016 (kcal informada ativa por padrão), `docs/motores/FONTES_DA_VERDADE.md` (§3.7 e §100).
- **Convenção**: todo número abaixo vem de uma constante nomeada ou de uma fórmula do código, com o arquivo indicado. Os valores do exemplo da seção 6 são os medidos em produção pela ADR 0008 (só leitura), salvo quando marcados como derivados.

## 1. Visão geral do caminho

O motor calcula um dia por vez. A função de entrada é `daily_target.compute_daily_target`. A ordem é esta:

1. **Perfil e composição.** O sujeito traz sexo, idade, altura, peso, %G, massa livre de gordura (MLG) e nível de atividade (`anthropometrics.Subject`). A MLG vem da bioimpedância ou de peso × (1 − %G) (`body_composition.resolved_ffm_kg`). A massa gorda vem de peso × %G ou de peso − MLG (`resolved_fat_mass_kg`).
2. **TMB.** `bmr.bmr` escolhe a fórmula e calcula o gasto basal (seção 2).
3. **Gasto de atividade do dia.** `energy_expenditure.resolve_sessions_kcal` soma as sessões do app. `extra_activity_kcal` soma as atividades do Intervals sem vínculo, depois de deduplicar e de tirar as duplicatas contra as sessões (seção 4). No modo explícito e no automático sincronizado, a kcal informada (relógio/Intervals) entra ativa, como veio (ADR 0016), e a kcal estimada por MET sai líquida do repouso.
4. **TDEE.** `effective_tdee_basis` decide o modo que vale no dia. `energy_expenditure.tdee` (ou `adaptive_tdee_result`, no adaptativo) monta o gasto total do dia (seção 3).
5. **Meta de kcal.** `strategy.kcal_target` aplica a estratégia (cutting, bulking ou manutenção) sobre o TDEE, com pisos e tetos (seção 3.5).
6. **Macros.** `macros.macro_split_for_priority` reparte a meta em proteína, gordura e carboidrato. A gordura segue a fração configurada sobre as kcal finais do dia (`macros.py`).
7. **Ciclo de carbo.** `carb_cycling.apply_cycle_over_base` aplica o multiplicador do tipo de dia sobre a base do plano. A gordura acompanha a kcal final, pela regra da ADR 0007 (`_day_with_fat_share`).
8. **Fibra e refeições.** A fibra é 14 g por 1.000 kcal (`macros.fiber_target_g`). A proteína por refeição divide a proteína pelo número de refeições (`macros.protein_per_meal`).
9. **Congelamento e regravação.** `nutrition_targets_service.inputs_fingerprint` gera o hash das entradas do dia, com a versão do motor dentro dele. `_unchanged` só deixa a meta como está quando o plano, a versão e o hash coincidem. Dia congelado nunca é escrito.

Não existe meta de água no motor. A água é um campo do diário (`nutrition_days.py`, `PUT /days/{date}`), não entra em macros nem em kcal.

## 2. TMB (taxa metabólica basal)

Dono: `api/app/domain/nutrition/bmr.py`.

| Fórmula | Equação | Constantes | Uso |
|---|---|---|---|
| Mifflin-St Jeor (1990) | 10·kg + 6,25·cm − 5·idade + 5 (homem) ou − 161 (mulher) | `MIFFLIN_*` (L37 a L41) | Padrão sem MLG recente |
| Katch-McArdle | 370 + 21,6·MLG | `KATCH_MCARDLE_INTERCEPT` (L44), `KATCH_MCARDLE_FFM_COEF` (L45) | Padrão com MLG recente |
| Cunningham (1980) | 500 + 22·MLG | `CUNNINGHAM_*` (L48, L49) | Só por escolha explícita |
| Harris-Benedict revisada | coeficientes em `HARRIS_BENEDICT_MALE/FEMALE` (L52, L53) | não | Só comparação, nunca automática |

**Seleção automática** (`bmr.select_formula`):

- Se a MLG existe **e** é recente, usa Katch-McArdle.
- Caso contrário, usa Mifflin-St Jeor.
- "Recente" quer dizer até `FFM_FRESHNESS_MAX_DAYS = 60` dias (L56). MLG sem data conta como recente (`ffm_is_fresh`).
- Sexo "outro" sem MLG não calcula TMB, porque Mifflin exige sexo biológico. Com MLG, usa Katch-McArdle, que não depende do sexo.

**Comparação com a balança.** O `bmr_kcal` da balança nunca é dono da TMB. `bmr.compare_with_scale` calcula o desvio relativo. Se o desvio passa de `SCALE_BMR_DEVIATION_WARN_SHARE = 0,15` (L59), a comparação vira aviso.

**Frescor da massa magra.** No automático, a MLG com mais de 60 dias sai da seleção e a TMB passa a ser de Mifflin, sem limitação. Só a escolha explícita de Katch-McArdle com MLG antiga grava `ffm_stale` (`bmr.bmr`, L197 a L198).

**Exemplo do usuário 1, plano 10.** MLG 76,4 kg, Katch-McArdle: 370 + 21,6 × 76,4 = **2.020,24 kcal**.

## 3. Os quatro modos de gasto

O modo fica em `PlanParams.tdee_mode` (`energy_expenditure.TdeeMode`). O padrão é `explicit_training` (`DEFAULT_TDEE_MODE`).

**Regras que valem em todos os modos:**

- Atividade do Intervals que não é treino do app não faz o dia virar dia de treino. `is_training_day` e o tipo de dia do ciclo de carbo não mudam.
- Dia de treino é definido pela existência de sessão concluída do app, não pela kcal líquida. Uma sessão com kcal líquida igual a zero continua sendo dia de treino (`training_kcal_of_day` trata zero como valor conhecido).
- `ENGINE_VERSION` é `nutrition-v6` (ADR 0034: só para recalcular os dias em aberto e gravar a prioridade do dia; nenhum valor de meta muda). A `nutrition-v5` trouxe a kcal informada ativa (ADR 0016).
- A meta de hoje e a dos dias não congelados recalcula quando chega atividade nova, porque o `inputs_hash` inclui as atividades do contexto do dia. Dia já congelado (`hoje >= dia + TARGET_FREEZE_LAG_DAYS`, 2) não é recalculado, nem por correção manual de atividade (`days_to_materialize`, `daily_target.py`).

### 3.1 Modo explícito (`explicit_training`)

**Fórmula**: TDEE = TMB × fator de não exercício + treino do app + extras do Intervals (kcal informada como veio, ativa; MET líquida do repouso).

- Fator: `NON_EXERCISE_ACTIVITY_FACTORS` (`anthropometrics.py`, L68): sedentário 1,2; leve 1,3; moderado 1,4; ativo 1,5; muito ativo 1,6. Decisão D-A do plano, sem fonte canônica única.
- **Treino do app**: `resolve_sessions_kcal` soma por sessão. A kcal informada é o número do relógio e entra ativa, sem desconto (ADR 0016). Sessão sem kcal usa MET, que sai líquida do repouso: kcal − TMB ÷ 1.440 × minutos, com piso zero. Correção manual `reclassify` da atividade do Intervals vinculada vale para a kcal da sessão; `exclude` é ignorado (a sessão continua contando).
- **Extras do Intervals**: `extra_activity_kcal` soma toda atividade sem vínculo com sessão; a kcal informada entra ativa e a correção manual vale (seção 4).
- Só soma treino e extras quando o dia é conhecido (hoje ou passado). Em dia futuro o treino fica como desconhecido (`LIMIT_TRAINING_UNKNOWN_FUTURE_DAY`).
- **Fallback**: se faltar TMB ou nível de atividade, o TDEE sai `None` e a limitação correspondente aparece (`missing_bmr`, `missing_activity_level`).

### 3.2 Modo embutido no fator (`included_in_factor`)

**Fórmula**: TDEE = TMB × fator com exercício.

- Fator: `ACTIVITY_FACTORS` (`anthropometrics.py`, L59): sedentário 1,2; leve 1,375; moderado 1,55; ativo 1,725; muito ativo 1,9. TEF já embutido.
- Treino e atividades do Intervals são ignorados no gasto, porque já estão no fator.
- O `training_kcal` gravado na meta fica **bruto**, como antes desta mudança. A tela mostra a base sem parcela de treino (`tdee_breakdown`, nota `training_included_in_factor`).

### 3.3 Modo automático pelo Intervals (`auto_intervals`)

Este modo é uma escolha de dois caminhos, decidida dia a dia (`effective_tdee_basis`).

- **Sincronizado** (`intervals_in_sync`): a conta do Intervals está conectada **e** a última sincronização tem até `INTERVALS_SYNC_MAX_AGE_MINUTES = 36 × 60` minutos. O dia vale como explícito, com o nível de **rotina** do plano (`routine_level`). Se o plano não tem rotina, vale `ROUTINE_ACTIVITY_LEVEL_DEFAULT = LIGHT`. Treino do app e extras entram com as mesmas regras do explícito: kcal informada ativa, sem desconto; MET e `gross`/`unknown` explícitos descontam o repouso.
- **Sem sincronização** (sem conexão ou sync parado há mais de 36 h): o dia vale como embutido, com o fator com exercício do **perfil**. Treino e atividades são ignorados no gasto. O `training_kcal` gravado fica **bruto**.
- O plano automático sem nível de atividade no perfil é bloqueado para salvar e publicar (`LIMIT_AUTO_REQUIRES_PROFILE_LEVEL`).
- Janela de frescor: a Lambda de sync roda 1 vez por dia às 05:45 BRT. As 36 h são um ciclo mais 12 h de folga.

### 3.4 Modo adaptativo (`adaptive_balance`)

Este é o quarto modo, criado pela ADR 0005. Ele não usa fator × TMB. O gasto do dia vem de `adaptive_energy.estimate_for_day`.

Estimador `adaptive-v5.2` (vigente; v5 com L92 em sombra, eventos de plano no L93a, fases no L93c1; mistura da v5.1 na ADR 0076; contexto da pesagem, incerteza com salto e faixa da v5.2 na ADR 0077, seção 3.4.3; constantes e critérios): [ADR 0042](../adr/0042-estimador-adaptativo-v3.md), [ADR 0043](../adr/0043-eventos-de-plano-no-estimador-adaptativo.md) e [ADR 0044](../adr/0044-fases-refeed-e-diet-break.md).

- **Sem desconto de repouso do explícito.** O treino do app não entra no gasto confirmado do dia: `compute_daily_target` ignora a kcal da sessão no modo adaptativo e o `training_kcal` gravado fica bruto. O treino lançado só no app entra apenas no ajuste provisório de hoje e do dia anterior não confirmado (seção 108 do mapa dos motores, ADR 0040).
- O desconto do repouso das atividades é próprio deste modo, pelo `watch_calorie_mode` do plano (`activity_energy`, seção 4).
- Atividades do Intervals entram pelo histórico (`load_history`, não auditado nesta leitura), com a deduplicação do `activity_energy`.

**Fórmula do dia**: estimativa = base + ajuste.

- **Base**: `base = média_bootstrap + (adaptativo − média_bootstrap) × mix_weight` (`adaptive_energy._advance`). `mix_weight` (`adaptive-v5.1`, ADR 0076) é 0 até a primeira evidência (dia com atualização válida e `confidence` ≥ `MIX_EVIDENCE_MIN_CONFIDENCE`, 0,40). Depois sobe `MIX_WEIGHT_MAX_DAILY_STEP` (0,05) por dia com atualização válida, até 1, e não recua. A qualidade (`confidence`) não move o peso: com qualidade baixa, a base não volta à fórmula. Em suspensão o peso fica parado. Chegar a 1 leva pelo menos 20 dias com atualização válida após a primeira evidência. Sem gasto adaptativo ainda, a base é a estimativa inicial.
- **Estimativa inicial (bootstrap)**: TMB × `BOOTSTRAP_ACTIVITY_FACTOR` (= fator sedentário 1,2), somada à atividade do dia ou à média da janela.
- **Gasto observado**: `observado = média da ingestão (dias completos) − inclinação do peso (kg/dia) × densidade (kcal/kg)`.
- **Densidade**: `tissue_energy_density` (`energy_density.py`). Fração de gordura = MG / (MG + 10,4). Densidade = fração × 9.400 + (1 − fração) × 1.800 (`FAT_TISSUE_KCAL_PER_KG`, `LEAN_TISSUE_KCAL_PER_KG`).
- **Suavização**: `EXPENDITURE_ALPHA = 0,20`. A variação por atualização é limitada a `EXPENDITURE_MAX_STEP_KCAL = 75` kcal.
- **Ajuste do dia**: `(atividade ativa do dia − média da atividade ativa da janela) × 0,60`, limitado entre −250 e +300 kcal (`ACTIVITY_ADJUSTMENT_*`). O ajuste confirmado vale em dia passado com atividade confirmada. Hoje e o dia anterior ainda não confirmado (até `ACTIVITY_PROVISIONAL_MAX_AGE_DAYS`) recebem o ajuste provisório: mesma fórmula, com a atividade já registrada (importadas do Intervals mais treino só do app), contra a média dos dias confirmados, com piso `ACTIVITY_PROVISIONAL_ADJUSTMENT_MIN_KCAL` e o mesmo teto; sem atividade ou sem média, o ajuste é zero. Na confirmação vale só o Intervals. Dia futuro não recebe ajuste (`day_open`). Detalhes na seção 108 do mapa dos motores.
- **Qualidade (`confidence`, v3, #385)**: o menor de cinco componentes em `quality_components`: dias completos do período alinhado ao peso (rampa de 7 a 21 dias, não a fração), pesagens por semana, maior lacuna sem pesagem, precisão da inclinação em kcal (erro-padrão × densidade) e, quando os dois existem, a estabilidade entre a janela de 28 e a de 42 dias. Cada componente é uma rampa linear de 0 a 1 (constantes `QUALITY_*`). Não é probabilidade de acerto e não move o peso da mistura, que é `mix_weight` (item Base; regra da ADR 0076). Nível público `confidence_level`: baixo abaixo de 0,40, médio de 0,40 a 0,80, alto acima de 0,80.
- **Peso de tendência**: EMA de meia-vida de 7 dias, `WEIGHT_ALPHA = 1 − 2^(−1/7) ≈ 0,0943`, só para exibição e para a regra do outlier (`weight_trend.py`). A inclinação é OLS sobre as pesagens usadas nas datas reais (`assess_window`), com erro-padrão; dia sem pesagem não entra.
- **Degrau de patamar (água/glicogênio)**: sem detecção automática (decisão do usuário, 29/11; medição no ADR 0042, decisão k). Um degrau abaixo de 3 kg (`OUTLIER_DEVIATION_KG`) entra como inclinação, salvo quando há evento de plano na janela (passo abaixo). Mudança de patamar aceita pelo caminho do outlier (`OUTLIER_ACCEPT_STREAK`) é corte de segmento. Limitação sem evento (cenário sintético de +2 kg): observado 17% abaixo do real (v2: 12,6%).
- **Passo dos eventos (`adaptive-v4`, L93a, [ADR 0043](../adr/0043-eventos-de-plano-no-estimador-adaptativo.md))**: eventos vêm do plano, nunca de busca nos pesos. Troca de estratégia do plano vigente, ou mudança da meta média de 7 dias ≥ 300 kcal (`EVENT_TARGET_CHANGE_KCAL`) comparando os 7 dias a partir do dia com os 7 anteriores, ancorado no dia de maior diferença; troca de estratégia descarta mudança de meta a menos de 7 dias dela (antes ou depois); demais eventos a menos de 7 dias do último mantido se fundem; a mudança de meta só vale com troca do plano vigente (`plan_id`) na janela da âncora; a meta do próprio dia não entra na detecção; a mudança de meta é detectada com até 7 dias de atraso. Na regressão do peso, `y ~ a + b·t + Σδ_k·1[t ≥ e_k]`: as pesagens dos 5 dias a partir do evento saem, e o δ só é estimado com pelo menos 3 pesagens de cada lado (`EVENT_MIN_READINGS_EACH_SIDE`; do lado de antes, desde o último evento mantido). Limitação: a inclinação é comum antes e depois do evento; a troca de fase que muda a inclinação real não é separada (replay do cenário 9: observado −3,2%). Sem evento, o cálculo é o da v3.
- **Passo das fases (`adaptive-v5`, vigente `adaptive-v5.1`, L93c1, [ADR 0044](../adr/0044-fases-refeed-e-diet-break.md))**: a fase do dia (refeed ou diet break) vem de `phases.phase_kind_for_day`: período com data vence o padrão do plano. Na meta, o dia de fase vai para a manutenção pela regra existente (refeed com ciclo de carbo é só um dia em manutenção). No estimador, o dia de fase e o assentamento (1 dia após refeed, 3 após diet break; mapa `PHASE_WASHOUT_DAYS`) saem só das pesagens da regressão (água e glicogênio distorcem o peso); o consumo desses dias continua na média e na cobertura, porque a inclinação já contém a energia comida neles. Sem degrau nem evento; a flag é `phase_days_excluded` ("pesagens ... fora do cálculo"). Tratar a fase como evento com degrau foi recusado (secava a regressão). Sem fase, o cálculo é o da v4. Replay sintético (gasto real 2600, marcado / sem marcar): refeed semanal 2605 / 2612; diet break de 7 dias 2551 / 2491; diet break de 14 dias 2637 / 2538. Limitação: no diet break de 14 dias, com 17 dias sem pesagem válida, a regressão fica mais ruidosa (tolerância de teste 6%, demais 3%).
- **Como a fase do dia é resolvida (L93c2, [ADR 0045](../adr/0045-registro-de-refeed-e-diet-break.md))**: um único `PhaseInputs` (planos publicados, padrão de cada plano e períodos com data não cancelados) vai à meta e ao estimador; `phases.phase_kind_for(dia, entradas)` faz, nesta ordem: (1) período com data que contém o dia vence tudo; (2) senão, o padrão do plano VIGENTE no dia (`plan_in_force`): protocolo de diet break (bloco de diet break dá `DIET_BREAK`) e dias da semana de refeed dentro de bloco de cutting (`REFEED`), contados a partir da âncora (`phases.strategy_anchor(refs, patterns, dia)`), o início da sequência contínua de planos com a mesma estratégia E o mesmo protocolo de diet break: republicar ou aceitar check-in com o mesmo padrão não reinicia; troca de protocolo reinicia; troca só dos dias de refeed não reinicia; (3) sem padrão, sem âncora ou dia antes dela: dia comum. O padrão só vale no cutting. O rascunho entra como publicado em `effective_from` na publicação e na prévia (formulário não salvo: vigente desde hoje). Checagens do plano e sugestões julgam o dia sem fase (`without_day_phase`). Períodos: refeed até 3 dias e diet break até 28, sem sobreposição entre si (`MAX_PERIOD_DAYS`, `periods_overlap`). Ao criar ou encerrar um período, só as metas dos dias do período são regravadas (`daily_target.phase_period_target_window`); o assentamento não muda a meta. Sem a migração 128 não há dias de refeed nem períodos.
- **Erro-padrão da inclinação**: só com pelo menos 5 pesagens usadas no segmento (`SLOPE_SE_MIN_READINGS`); abaixo disso o componente de precisão da qualidade vale 0.
- **Janela**: 28 dias (`TREND_WINDOW_DAYS`). Amplia para 42 (`EXTENDED_WINDOW_DAYS`) só se a de 42 passa na amostragem e (a) a de 28 não passa, ou (b) o erro-padrão da inclinação em kcal é acima de 150 kcal/dia ou ausente (`WINDOW_EXTEND_SLOPE_SE_KCAL`). A de 42 só é candidata e comparadora com cobertura de consumo ≥ 0,5 em cada metade do período (`window_comparator_valid`). Não há histerese: perto do limiar a janela pode alternar (o teste `test_trocas_de_janela_em_cenario_limitrofe_documentam_a_falta_de_histerese` fixa 2 trocas em 20 dias).
- **Incerteza do observado**: aproximação de 1 erro-padrão (`observed_uncertainty_kcal`), não intervalo de confiança. A sensibilidade à composição (densidade do dono com a massa gorda × 0,5 e × 2, `COMPOSITION_FAT_MASS_FACTOR_RANGE`) sai à parte (`composition_sensitivity`).

**Suficiência e suspensão**: a atualização só ocorre se a janela estiver suficiente. Os critérios estão nas constantes de `adaptive_energy.py`:

- pelo menos 14 dias completos na janela escolhida (`MIN_COMPLETE_DAYS_IN_WINDOW`) e cobertura de consumo de pelo menos 0,5 do período alinhado ao peso (`MIN_INTAKE_COVERAGE_SHARE`);
- pelo menos 14 dias de histórico de peso (`MIN_HISTORY_DAYS`, em `weight_trend.py`);
- pelo menos 2 pesagens por semana (`MIN_WEIGHINS_PER_WEEK`);
- inclinação plausível: |inclinação| × 7 ≤ 1,5 kg por semana (`MAX_PLAUSIBLE_WEEKLY_CHANGE_KG`);
- gasto observado entre 0,9 e 3,0 × TMB (`OBSERVED_BMR_SHARE_RANGE`);
- massa gorda conhecida (senão `fat_mass_missing`).

Quando há suspensão, a confiança é limitada a 0,5 (`SUSPENDED_CONFIDENCE_CAP`) e o gasto adaptativo não muda naquele dia; incerteza e composição repetem os últimos valores válidos.

**Ingestão válida**: um dia só conta como completo se a ingestão chega a 70% da TMB (`COMPLETE_MIN_INTAKE_BMR_SHARE`). Dia parcial fica fora da média.

**Histórico**: o replay cobre 90 dias (`REPLAY_HISTORY_DAYS`). O estado é recalculado por `replay`, sem tabela persistida (decisão D5 da ADR 0005).

**Sem TMB**: o TDEE é `None` (`LIMIT_ADAPTIVE_ESTIMATE_MISSING`).

**Leitura do histórico falhou**: o motor usa a estimativa inicial marcada com `history_unavailable`, e o serviço não sobrescreve a meta já gravada.

### 3.4.1 Treino previsto de hoje (issue #385 §5, ADR 0048)

O botão "Vou treinar hoje" e o início do treino no app gravam um retrato (slot, minutos e origem; a coluna `kcal` fica reservada, sempre NULL) em `nutrition_planned_training`. A meta de HOJE lê só esse retrato; sem ele, nada muda.
- kcal exibida: o incremento real que a meta somou pelo previsto, `DailyTarget.planned_training_kcal` (fonte única, `daily_target.compute_daily_target`). Explícito: kcal do treino previsto (MET x minutos, líquida do repouso com a TMB da meta). Adaptativo: ajuste com previsto − ajuste sem previsto. `null` quando a meta não somou (provisório venceu ou histórico curto); a tela mostra só slot e minutos. O aviso `training_planned` só aparece quando o previsto somou (ou com histórico curto, junto do aviso próprio).
- Fórmula (treino explícito): o previsto soma inteiro como treino (MET x minutos, líquido do repouso), com a limitação `training_planned` (`daily_target.compute_daily_target`).
- Adaptativo: (média de atividade dos dias de treino confirmados − média geral) × `ACTIVITY_ADJUSTMENT_COEFFICIENT`; vale o maior entre ele e o provisório, sem soma. Com menos de `PLANNED_TRAINING_MIN_CONFIRMED_DAYS` dias, não sobe e avisa (`adaptive_energy.planned_training_adjustment`).
- Sessão do app concluída hoje substitui o previsto (`adaptive_energy.planned_training_applies`); atividade importada não. Nunca vale em dia confirmado, média, replay ou calibração.

### 3.4.2 Atividade fora da meta congelada (issue #385 §5, ADR 0049)

Atividade que chega depois do congelamento (D+2) não reabre a meta; o dia mostra "Atividade que não entrou na meta deste dia: +X kcal" (`training.late_activity`). Só dia congelado, só diferença positiva e ≥ `LATE_ACTIVITY_MIN_KCAL` (20 kcal).
- Explícito: `daily_target.late_activity_kcal` = extra recalculado por `extra_activity_kcal` (TMB gravada) − extra gravado.
- Adaptativo: `daily_target.late_adaptive_activity_kcal` = ajuste de atividade de hoje − `inputs_json.energy.activity_adjustment` gravado; sem aviso além de `REPLAY_HISTORY_DAYS − WINDOW_DAYS` dias.
- Embutido e fallback do automático ficam fora. O texto vem de `labels.late_activity_public`; `nutrition_days.build_day` só consome. Meta, hash e `ENGINE_VERSION` não mudam.

### 3.4.3 Contexto da pesagem, incerteza e faixa do balanço (issue #547, adaptive-v5.2, ADR 0077)

- **Contexto da pesagem.** A inclinação do peso usa mínimos quadrados ponderados. Pesagem fora do horário habitual (mais de 180 minutos de distância circular do horário de referência, com pelo menos 5 horários conhecidos) ou feita logo após o treino entra com variância 4 vezes maior, ou seja, peso menor no ajuste. Sem contexto, ou com contexto neutro, o cálculo é o mesmo de antes (`weight_trend.py`).
- **Incerteza com salto.** Se o gasto por kg de peso de tendência muda mais de 2,5 kcal/kg em 7 dias, só o excesso sobre esse limiar, convertido em kcal, soma-se em quadratura à incerteza exibida. A base do gasto não muda, e o caso não gera aviso (`adaptive_energy.py`).
- **Faixa do balanço real.** A tela mostra o balanço do dia como faixa: gasto do dia ± incerteza, comparada com a meta. A folga é a banda de manutenção do plano (5% do gasto). O status é `ok`, `near_maintenance` (a ponta desfavorável cai dentro da folga) ou `crosses` (a ponta desfavorável passa de zero). Em manutenção, e nos dias de refeed ou diet break, o status é sempre `ok` (`daily_target.target_balance_range`). A faixa é só exibição; não muda a meta.

### 3.5 Meta de kcal (estratégia, ritmo, pisos e tetos)

Dono: `api/app/domain/nutrition/strategy.py`. Entrada: `kcal_target(params, tdee, bmr, peso, massa_gorda)`.

**Cutting**:

- Ritmo: `CUT_WEEKLY_RATE_SHARE_DEFAULT = 0,007` do peso por semana (L67). Faixa 0,5% a 1,0% (L66).
- Déficit diário: `daily_kcal_for_weekly_rate(peso × ritmo, massa gorda)` (`energy_density.py`, L50). Em termos práticos, **déficit (kcal/dia) = peso (kg) × densidade (kcal/kg) ÷ 1.000**, porque 0,007 ÷ 7 = 0,001.
- Teto do déficit: `CUT_MAX_DEFICIT_SHARE = 0,20` do TDEE (L68; era 0,25 até o L94, ADR 0047). Clamp `max_deficit_share`. O mesmo teto vale para a meta final de cada dia (qualquer estratégia): dono `strategy.daily_kcal_limits`. Se o ciclo de carboidrato levaria um dia acima dele, o fator semanal `carb_cycling.cycle_swing_scale` reduz a amplitude (preserva a média com base fixa; base no teto zera o fator) e `macros.apply_daily_kcal_limits` corrige só o carboidrato. Limitações: `cycle_amplitude_reduced`, `daily_deficit_capped`, `daily_surplus_capped` (só bulking), `weekly_budget_adjusted`, `daily_limit_conflict` (proteína e gordura nunca são alteradas). Planos salvos com parâmetro entre 0,20 e 0,25 seguem com clamp.
- Piso de ingestão: `CUT_MIN_INTAKE_BMR_MULTIPLE = 1,0` × TMB (L69). Clamp `min_intake_bmr_multiple`.
- Sem massa gorda, o alvo do cutting não é calculável (`missing_fat_mass`). Não existe densidade fixa de 7.700 kcal/kg (ADR 0005, alternativa 3).

**Bulking**:

- Superávit: 10% do TDEE por padrão (`BULK_SURPLUS_SHARE_DEFAULT = 0,10`, L77). Avançado: 5% (L79).
- Piso de carboidrato: `BULK_CARB_MIN_G_PER_KG = 3,0` (L97). É só um aviso (`carb_below_min_g_per_kg`), não um clamp.

**Manutenção**:

- Ajuste em kcal/dia, padrão zero, faixa ±500 (`MAINT_KCAL_ADJUST_RANGE`, L108).
- Com ajuste negativo, o piso é TMB × 1,0 e o bloqueio mínimo `KCAL_BLOCK_MIN = 800` (`manual_targets.py`, L72). Os dois pisos ficam em `clamped_by` (`_maintenance_with_cut`).

**Fases**: `DIET_BREAK` e `REFEED` levam a estratégia à manutenção (`MAINTENANCE_KCAL_PHASES`, `phases.py`). A proteína e a gordura do plano são mantidas.

### 3.5.1 Modo percentual com proteína e gordura em g/kg (issue #372, ADR 0041)

Dono: `api/app/domain/nutrition/strategy.py` (meta em kcal, `_balance_target`) e `macros.py` (gramas, `macro_split`). Opcional e ortogonal à estratégia: o plano liga o modo com `calorie_balance` (`share` e `fat_g_per_kg`), gravado em `manual_targets_json`. Desligado, nada muda.

**Fórmula.** Com a direção dada pela estratégia (cutting = déficit, bulking = superávit):

- Kcal da meta = gasto do dia × (1 − fração), no cutting; gasto do dia × (1 + fração), no bulking.
- Proteína (g) = `protein_g_per_kg` × peso do dia.
- Gordura (g) = `fat_g_per_kg` × peso do dia.
- Carboidrato (g) = (kcal − proteína × `KCAL_PER_G_PROTEIN` − gordura × `KCAL_PER_G_FAT`) ÷ `KCAL_PER_G_CARB`.

As constantes de kcal por grama são do dono `macros.py` (`KCAL_PER_G_PROTEIN`, `KCAL_PER_G_CARB`, `KCAL_PER_G_FAT`; valores de Atwater, conferidos em 2026-11-29: 4, 4 e 9). Não há arredondamento no motor.

**Referência.** O gasto é o do modo de gasto do plano, no dia (o mesmo da meta de hoje). O peso é o do sujeito no dia (`subject.weight_kg`; a prévia devolve `weight_date`).

**Tetos.** A fração não passa do teto da estratégia: `CUT_MAX_DEFICIT_SHARE` no déficit e `BALANCE_SURPLUS_MAX_SHARE` no superávit (conferidos em 2026-11-30: 0,20 e 0,20; o teto do déficit era 0,25 antes do L94). Na entrada do plano, fração fora de 0 até o teto é recusada (`param_out_of_range:balance_share`). Manutenção não aceita o modo (`param_not_applicable:balance_share`).

**Pisos.** Os pisos de `_intake_floors` vencem a conta e aparecem em `clamped_by`: `CUT_MIN_INTAKE_BMR_MULTIPLE` × TMB (conferido em 2026-11-29: 1,0) e o bloqueio de energia `KCAL_BLOCK_MIN`, limitado ao gasto. O ritmo semanal que a projeção mostra (`weekly_rate_share_for`) usa só o teto, não os pisos.

**Proteína e gordura acima da meta.** O carboidrato fica em zero (limitação `LIMIT_KCAL_BELOW_PROTEIN_AND_FAT`) e o excesso em kcal vai a `protein_fat_excess_kcal`. A publicação fica bloqueada com `calorie_balance_protein_fat_above_target:protein_g_per_kg` ou `:fat_g_per_kg`. O rascunho salva normalmente, e a prévia desabilita Publicar. A viabilidade também é checada na meta de um dia de descanso (`calorie_balance_checks` com `rest_day`, sem ciclo): um bloqueio que só aparece nele sai com o sufixo `_rest_day` e também bloqueia a publicação. No gasto adaptativo (`PlanSettings.is_adaptive`) essa checagem não roda, porque o domínio não recebe a estimativa aprendida e o descanso cairia na estimativa inicial; a viabilidade fica só na meta de hoje.

**Ciclo de carboidratos.** Proteína e gordura ficam fixas em gramas; o ciclo varia só o carboidrato. Se a política pedida era compensação pela gordura, ela é ignorada com o aviso `fat_compensation_ignored_fat_g_per_kg`. Gordura acima do máximo num dia baixo do ciclo vira erro do ciclo (`cycle_fat_share_above_maximum`, de `check_cycle_floors`), que impede salvar. Com o modo ligado e ciclo ativo (fora da compensação pela gordura), a prévia traz o aviso `calorie_balance_with_cycle`.

**Fases.** Pausa (`DIET_BREAK`) e refeed zeram a fração (`as_maintenance`), e a proteína e a gordura em g/kg são mantidas. O dia traz a limitação `balance_share_ignored_phase`, e o percentual não se aplica nele.

**Gramas manuais.** Não combinam com o modo. A entrada recusa os dois juntos (`calorie_balance_with_manual_targets`), e o mesmo vale para prioridade de macros diferente do padrão (`calorie_balance_with_macro_priority`). Ritmo, superávit ou carboidrato mínimo informados junto do modo também são recusados (`calorie_balance_replaces_field:<campo>`).

**Faixas.** A faixa de proteína da estratégia impede salvar, como em todo plano (`param_out_of_range:protein_g_per_kg`). A faixa de gordura em g/kg é só aviso e só existe no bulking (`BULK_FAT_G_PER_KG_RANGE`). Os limites de bloqueio de `manual_targets` sobre as gramas do dia bloqueiam a publicação.

**Check-in semanal.** Preserva o modo. Desde a L93d ([ADR 0046](../adr/0046-revisao-semanal-no-adaptativo.md)) propõe `balance_share`, a fração do gasto, limitada ao teto da estratégia e, no cutting, ao piso de energia. O motivo `calorie_balance_no_auto_proposal` só existe em linhas gravadas antes.

**Passo da revisão semanal (L93d).** No plano adaptativo o ritmo real é a inclinação do peso do estimador, não `meta − gasto` (circular, porque o gasto gravado é a estimativa). Fora da faixa do modo por 2 semanas seguidas na mesma direção, com qualidade do estimador ao menos média e sem fase nem evento de plano na semana, o passo é `CORRECTION_FRACTION` da diferença, entre `MIN_KCAL_STEP` e `MAX_KCAL_STEP_SHARE` do gasto. O passo vira o parâmetro do plano (ritmo, superávit, percentual ou ajuste da manutenção), nunca kcal direto, e a kcal antes e depois sai da estimativa do estimador. Faixas, travas e limitações: ADR 0046 e bloco "Lote L93d" do mapa.

**Exemplo de aceite (issue #372).** Gasto 2.600 kcal, déficit de 10%, 90 kg, proteína 2 g/kg e gordura 0,8 g/kg:

- Meta = 2.600 × 0,90 = **2.340 kcal**.
- Proteína = 2 × 90 = **180 g**.
- Gordura = 0,8 × 90 = **72 g**.
- Carboidrato = (2.340 − 180 × 4 − 72 × 9) ÷ 4 = **243 g**.

O caso existe em `api/tests/unit/test_nutrition_balance_percentual_motor.py` (`test_exemplo_de_aceite_da_issue`). Não foi rodado nesta revisão.

### 3.5.2 Gordura em g/kg em qualquer modo (issue #450, ADR 0057)

Dono: `macros.py` (`macro_split`, `carb_remainder_g`). A gordura do plano é **% das kcal** (padrão, `fat_kcal_share`) ou **g/kg** (`fat_g_per_kg`), em qualquer estratégia, inclusive o Ritmo de perda, sem exigir `calorie_balance`. Em g/kg: gordura (g) = `fat_g_per_kg` × peso do dia (o mesmo peso da proteína), proteína = `protein_g_per_kg` × peso e carboidrato = restante da meta. A meta calórica não muda (ritmo, superávit e manutenção seguem as regras da estratégia).

- Gravação: chave `fat_g_per_kg` em `manual_targets_json` (sem migração). Ausente = percentual, idêntico ao de antes.
- Exemplo: 2.200 kcal, 90 kg, 2,0 g/kg de proteína e 0,8 g/kg de gordura = 180 g de proteína, 72 g de gordura e 208 g de carboidrato.
- Inviável (proteína + gordura acima da meta): carboidrato fica 0, e a publicação é bloqueada com `calorie_balance_protein_fat_above_target:<campo>` (também no dia sem treino); o rascunho salva.
- Não vale junto com `calorie_balance`, gramas manuais ou prioridade de macros diferente da equilibrada (erro de entrada: `fat_g_per_kg_with_balance_or_manual_targets`, `fat_g_per_kg_with_macro_priority`). No bulking, carbo mínimo informado junto é recusado (`fat_g_per_kg_replaces_field:carb_min_g_per_kg`; a tela oculta o campo e envia null). Chave `fat_g_per_kg` presente com null, booleano, texto ou valor ≤ 0 é `param_out_of_range:fat_g_per_kg`; nunca volta a % em silêncio.
- Ciclo de carboidratos: gordura fixa; FAT_COMPENSATION é ignorada com o aviso `fat_compensation_ignored_fat_g_per_kg`.

### 3.6 Ciclo de carbo

Dono: `api/app/domain/nutrition/carb_cycling.py`. Vale quando o plano tem `cycle_kinds`, inclusive com gramas manuais. A gordura acompanha a kcal final do dia só sem gramas manuais (regra da ADR 0007).

- Multiplicadores: alto 1,25, normal 1,0, baixo 0,75 (`CARB_CYCLE_SWING_SHARE = 0,25`).
- Se a semana não tem a mesma quantidade de dias altos e baixos, os multiplicadores são reescalados para somar 7 (`week_multipliers`).
- **Piso do dia baixo**: 1 g/kg de peso (`MIN_LOW_CARB_G_PER_KG`). Se o piso prende, o dia alto absorve o resto. Se nem assim cabe, a semana volta a plana com `carb_floor_prevents_cycle`.
- **Base**: o delta do dia é `carbo da base × (multiplicador − 1)`. A base é a meta do mesmo dia sem o treino explícito (`_cycle_base`). Por isso a soma semanal do ciclo é zero, qualquer que seja o treino de cada dia.
- **Gordura**: com `keep_fat_share=True`, a kcal final é a kcal do dia mais 4 × delta de carbo. A gordura recebe a fração efetiva do dia sobre essa kcal final, e o carbo fica com o resto (`_day_with_fat_share`).
- **Dias do usuário**: o mapa é `"0"` a `"6"`, com `"0"` = segunda-feira. O código usa `day.weekday()`. `plan.cycle_days` confirma a convenção.

#### 3.6.1 Compensar com gordura (issue #242)

Dono: `carb_cycling._day_with_fat_compensation`, chamada por `apply_cycle_over_base(policy=FAT_COMPENSATION)`. Política `fat_compensation` (rótulo "Compensar com gordura"); o padrão `vary_kcal` segue a conta acima, sem mudança. ADR 0029.

- Energia de referência: Atwater do alvo do dia SEM ciclo (`kcal_from_macros` de proteína, carbo e gordura pré-ciclo). Proteína fica como está.
- Carbo do dia: carbo do alvo pré-ciclo + `base.carb_g × (multiplicador do tipo − 1)`, o mesmo delta do modo padrão.
- Gordura: `(energia − proteína × 4 − carbo × 4) ÷ 9`. Sem arredondamento no motor; a kcal do dia é recalculada por Atwater.
- Resultado: kcal e proteína do dia são as do alvo pré-ciclo. O que o carbo ganha ou perde em energia (4 kcal/g) a gordura devolve ou recebe em gramas (9 kcal/g).

Exemplo medido no motor (alvo com gramas manuais de 160 g P / 250 g C / 70 g G = 2.270 kcal; semana de 2 dias altos, 2 normais e 3 baixos, com escala 7 ÷ 6,75 = 1,037):

| Tipo do dia | Carbo | Gordura | Kcal | Proteína |
|---|---|---|---|---|
| Alto (×1,296) | 324,1 g | 37,1 g | 2.270 | 160 g |
| Normal (×1,037) | 259,3 g | 65,9 g | 2.270 | 160 g |
| Baixo (×0,778) | 194,4 g | 94,7 g | 2.270 | 160 g |

A composição da semana não vem do registro da medição: é a que reproduz os números (2 × 1,25 + 2 × 1,0 + 3 × 0,75 = 6,75). Em relação ao alvo (250 g C / 70 g G): nos dias altos o carbo sobe 74,1 g e a gordura cai 32,9 g; nos baixos o carbo cai 55,6 g e a gordura sobe 24,7 g, sempre com a energia de 2.270 kcal.

Inviabilidade (o dia sai SEM ciclo, com a limitação; nunca há recorte silencioso):

- `fat_compensation_infeasible`: carbo ou gordura finais negativos;
- `fat_compensation_target_not_closed`: alvo que não fecha por Atwater, ou com macro nulo.

No plano, o bloqueio dos macros finais de cada tipo de dia (`plan.check_cycle_floors` → `manual_targets.check_manual_targets`) impede salvar e publicar; a faixa da estratégia vira aviso.

#### 3.6.2 Proposta de ciclo pelo tempo planejado do Modelo (issue #552, ADR 0078)

Dono: `api/app/domain/nutrition/carb_cycling.py` (`day_kinds_from_planned_load`, `TEMPLATE_CYCLE_TOLERANCE_SHARE` = 0,10), chamada por `plan.propose_cycle_from_template`. Consumidor: `GET /cycle-days/from-template` (`nutrition_plans.py`), o botão "puxar do Modelo". Só propõe; o usuário revisa e salva, e nada muda antes disso.

- Carga de cada dia = minutos planejados dos slots de treino do Modelo (`estimate_slot_time`, cardio incluso); descanso = 0.
- Média = soma dos 7 dias ÷ 7. Desvio = carga ÷ média − 1. Alto se o desvio passa de +10%; baixo se fica abaixo de −10%; normal dentro (a borda exata é normal).
- Média zero, ou todos os dias dentro da tolerância: semana normal (sem ciclo).
- Amplitude: a mesma do ciclo de carbo (`CARB_CYCLE_SWING_SHARE` = 0,25, ±25%).
- Com sessões iguais e descanso zero, o resultado é o de `day_kinds_for_week` (teste `test_nutrition_ciclo_volume_planejado_552.py`).
- Exemplo ilustrativo: Seg 60, Ter 90, Qua 45, Qui 60, Sex 60, Sáb 90, Dom 45 min. Média ≈ 64,3; Ter e Sáb altos (+40%), Qua e Dom baixos (−30%), os demais normais.
- Limite: a kcal do treino previsto usa MET 3,5 sobre todos os minutos (`met_for_session(None)`), então um Z2 longo fica subestimado nesse gasto. RPE e fadiga planejados não entram: não há regra que converta RPE em gasto.

### 3.6.1 Prioridade nutricional do dia

Dono: `carb_cycling.day_priority` (ADR 0034, issue #272). Compara os macros do dia antes e depois do ciclo. Diferença só conta acima de `DAY_PRIORITY_CARB_TOLERANCE_G` (0,5 g). O resultado é gravado em `DailyTarget.nutrition_priority` e, no banco, dentro de `inputs_json` (chave `nutrition_priority`); não entra no hash das entradas.

| Caso | Código | Rótulo na tela |
|---|---|---|
| Dia alto, carboidrato maior | `carb` | Priorizar carboidrato |
| Dia baixo, carboidrato menor e gordura maior | `fat` | Priorizar gordura |
| Dia baixo, carboidrato menor e gordura sem aumento | `reduced_carb` | Carboidrato reduzido |
| Dia normal; ciclo sem efeito nos macros finais (piso, compensação inviável, semana plana); plano sem ciclo | `normal` | Distribuição normal |
| Meta não calculável | `unavailable` | (sem selo) |

A tela mostra um selo com o rótulo e a explicação em dica, no cabeçalho do dia e no cartão de meta (web e celular). Texto e explicação vêm prontos da API (`labels.DAY_PRIORITY_LABELS`, `DAY_PRIORITY_EXPLANATIONS`). Dia gravado antes da `nutrition-v6` não tem a chave: a API devolve os campos nulos e não há selo.

### 3.7 Macros

Dono: `api/app/domain/nutrition/macros.py`.

- Atwater: proteína 4 kcal/g, carboidrato 4 kcal/g, gordura 9 kcal/g.
- **Proteína**: g/kg × base. A base é o peso corporal total em todas as estratégias (`ProteinBasis.BODY_WEIGHT`, desde nutrition-v4, ADR 0009). Padrão do cutting: 2,6 g/kg de peso (`CUT_PROTEIN_G_PER_KG_DEFAULT`, `strategy.py`), faixa 1,8 a 2,7.
- **Gordura**: fração configurada das kcal finais do dia. Em `fixed_protein` e `balanced`, vale `params.fat_kcal_share`. Em `high_carb`, vale o piso da faixa da estratégia. Em `high_fat`, vale o teto, sem deixar o carboidrato abaixo do piso (`_fat_share_for_priority`).
- **Carboidrato**: resto das kcal, nunca negativo. Se faltar energia, zera e marca `kcal_below_protein_and_fat`.
- **Fibra**: 14 g por 1.000 kcal.
- **Água**: não é calculada pelo motor de meta.

### 3.8 Congelamento e regravação

Dono: `daily_target.py` (`TARGET_FREEZE_LAG_DAYS`) e `nutrition_targets_service.py`.

- `is_target_frozen(dia, hoje) = hoje ≥ dia + 2`. Na data de 08/11, estão congelados até 06/11. Ontem (07/11), hoje (08/11) e os dias futuros ainda mudam.
- `inputs_fingerprint` gera o hash com `plan_id`, `engine_version`, sujeito, parâmetros do plano e contexto do dia.
- `_unchanged` compara plano, versão e hash. Trocar `ENGINE_VERSION` faz as metas não congeladas serem regravadas na próxima leitura (ADR 0007 e ADR 0008).
- **Atividade nova no contexto**: o contexto do dia agora inclui o início e o id externo de cada atividade do Intervals. Isso muda o hash de todo dia que tem atividade extra, e esses dias são regravados uma vez na próxima leitura, mesmo sem mudança de versão.
- Dia congelado sem meta ganha uma meta única, marcada como `target_backfilled` (`backfill_marker`).

## 4. Regras de atividade

### 4.1 Prioridade da kcal do treino

`TRAINING_KCAL_NATURE_PRIORITY` (`energy_expenditure.py`) define a ordem: primeiro `reported` (kcal informada), depois `met` (estimativa). A ordem vale por sessão. Sessão sem kcal usa MET e as demais usam a kcal informada.

**Caveat**: a estimativa por MET usa o tipo da sessão, mas nenhum caminho de produção preenche `session_kind`. Ver seção 8.

### 4.2 Constantes MET

| Código Compendium | Tipo | MET | Constante |
|---|---|---|---|
| 02050 | vigoroso | 6,0 | `MET_STRENGTH_VIGOROUS` (L62) |
| 02052 | agachamento e levantamento terra | 5,0 | `MET_STRENGTH_SQUAT_DEADLIFT` (L63) |
| 02054 | múltiplos exercícios 8 a 15 reps | 3,5 | `MET_STRENGTH_MULTIPLE_EXERCISES` (L64), padrão |
| 02055 | circuito | 5,8 | `MET_STRENGTH_CIRCUIT` (L65) |

Fórmula: kcal = MET × 3,5 × kg ÷ 200 × minutos (`training_kcal_met`). Por kg e por minuto, a conta dá 3,5 × 3,5 ÷ 200 = **0,06125 kcal**. Decisão D-K: não há fórmula por frequência cardíaca (Keytel).

### 4.3 Desconto do repouso

Fórmula da janela: `repouso = TMB ÷ 1.440 × minutos` (`activity_energy.resting_kcal`). Para o plano 10, isso dá 2.020,24 ÷ 1.440 = **1,403 kcal por minuto**.

Regra única (`activity_energy.net_of_resting_kcal`):

- **Modo `active`**: a kcal entra como veio.
- **Modo `gross`** (total, com o repouso dentro): líquida = max(0; kcal − repouso).
- **Modo `unknown` explícito**: tratada como bruta, desconta o repouso, e no adaptativo recebe a marca `reduced_precision`. Tratar `unknown` como ativa continua proibido.
- **MET**: sempre bruta (`MET_KCAL_CALORIE_MODE = GROSS`), sempre desconta.
- **Modo padrão da kcal informada** (modo ausente ou vazio): ativa (`activity_energy.DEFAULT_REPORTED_CALORIE_MODE`, ADR 0016). `DEFAULT_TDEE_CALORIE_MODE` (explícito e automático) e `DEFAULT_WATCH_CALORIE_MODE` (plano adaptativo) derivam dele. Antes da ADR 0016 (até `nutrition-v4`) o padrão era `unknown` e a kcal do relógio era descontada. Precedência: correção manual > modo gravado no plano adaptativo > padrão.
- **Onde se aplica**: explícito e automático sincronizado. No embutido, no fallback do automático e no adaptativo a kcal do treino não é descontada pelo modo explícito (o adaptativo tem o próprio desconto).
- **Sem duração**: a kcal entra como está e sai `training_rest_not_discounted` (`LIMIT_REST_NOT_DISCOUNTED`).
- **Sem TMB**: a kcal entra como está, sem aviso de desconto (o gasto já fica desconhecido por outra limitação).
- O tempo de desconto é o **tempo decorrido** (`elapsed_time_seconds`), com o tempo em movimento só como segunda opção (`activity_duration_seconds`).

### 4.4 Vínculo app × Intervals e casamento por horário

A consulta de atividades do Intervals (`EXTRA_ACTIVITIES_SQL`, `nutrition_targets_service.py`) faz `LEFT JOIN` com `activity_intervals_link` e pega só as linhas sem vínculo (`l.id IS NULL`).

- **Vinculada**: a atividade do Intervals ligada a uma sessão do app soma **uma vez**, pela sessão (kcal e duração da sessão). O vínculo é criado no sync.
- **Não vinculada, mas casada por horário**: mesmo sem vínculo, a atividade do Intervals que é possível duplicata de uma sessão do app de força (início a até 10 minutos e duração dentro de 20%) não soma. A sessão é a que conta.
- **Não vinculada e sem casamento**: soma como atividade extra: a kcal informada entra ativa, sem desconto do repouso (ADR 0016); `gross`/`unknown` explícitos descontam.
- **Dependência**: a proteção contra dupla contagem depende do vínculo e, na falta dele, do horário. A sessão sem `started_at` não entra no casamento por horário. Nesse caso, a musculação do Intervals soma além da sessão até o vínculo existir.

### 4.5 Deduplicação

A deduplicação é a do dono (`activity_energy.deduplicate`), reaproveitada pelos modos explícito e automático. Entram na lista as atividades do Intervals sem vínculo e as sessões do app com horário, como atividades de força.

**Regras**, em ordem:

1. **Mesmo id externo**: duplicata certa. Não soma (`duplicate`).
2. **Mesma impressão** (fonte, início ao minuto, duração ao minuto, tipo e kcal de 5 em 5): duplicata certa, desde que os dois não tenham ids externos distintos. Não soma (`duplicate`).
3. **Possível duplicata contra sessão do app** (mesmo tipo, início a até 10 minutos, duração dentro de 20%): não soma. A sessão conta uma vez (`duplicate`).
4. **Possível duplicata entre atividades do Intervals** (ids distintos): **as duas contam** e a linha recebe o aviso `possible_double_count`. Excluir sem certeza esconderia treino real.
5. **Acima de `MAX_PLAUSIBLE_ACTIVITY_KCAL` (5.000 kcal)**: não soma (`above_ceiling`).
6. **Sem kcal informada**: não soma e não é estimada (`no_kcal`, `extra_activity_without_kcal`).

**Aviso na tela**: o rótulo de `possible_double_count` diz "Possível treino em duplicidade: os dois entraram no gasto; exclua um se for o mesmo" (`labels.py`).

**Correção manual**: desde a ADR 0016, a correção manual de atividade (`activity_energy_corrections`) vale também no gasto explícito e automático (`extra_activity_kcal` e a kcal da sessão vinculada). `exclude` não soma a atividade (`excluded_by_user`); para a atividade vinculada a um treino do app, `exclude` é ignorado e `reclassify` vale para a kcal da sessão. Na ADR 0008 isso não valia.

**Adaptativo**: usa o mesmo tratamento de duplicata e de possível duplicata e aceita a correção manual de atividade.

### 4.6 Quem soma em cada modo

| Item | Explícito | Embutido | Automático sincronizado | Automático fallback | Adaptativo |
|---|---|---|---|---|---|
| Sessão do app (kcal informada) | soma, ativa (sem desconto; `gross`/`unknown` descontam) | não | soma, ativa (idem) | não | não entra no gasto |
| Sessão do app sem kcal | MET, líquida do repouso | não | MET, líquida do repouso | não | não entra no gasto |
| Atividade do Intervals sem vínculo, sem casamento | soma, ativa (idem) | não | soma, ativa (idem) | não | entra pelo histórico |
| Atividade casada por horário com sessão do app | não soma (a sessão conta) | não | não soma | não | conforme o `activity_energy` |
| Duplicata certa (id externo ou impressão) | não soma | não | não soma | não | não conta no total |
| Possível duplicata entre Intervals (ids distintos) | soma as duas, com aviso | não | soma as duas, com aviso | não | conta no total, com aviso |
| Atividade sem kcal | não soma, não estima | não | não soma | não | não conta no total |
| Atividade acima de 5.000 kcal | não soma | não | não soma | não | não conta no total |
| Atividade sem duração | soma bruta, com limitação | não | soma bruta, com limitação | não | fora do total se a kcal for bruta (`missing_duration`); entra se for ativa |
| Dia futuro | não soma treino nem extras | não | não soma | não | só a base, sem ajuste |

## 5. Fontes de erro e sensibilidade

Os valores abaixo são calculados com as constantes do código. Nenhum é medido em produção, exceto onde indicado.

| Fonte de erro | Variação | Efeito no plano 10 |
|---|---|---|
| MLG de bioimpedância | ±1 kg | TMB ±21,6 kcal; gasto ±28,1 kcal (× 1,3); proteína 0 g (a base é o peso) |
| %G quando a MLG vem de peso × (1 − %G) | ±1 ponto percentual | MLG ±0,01 × peso. TMB ±0,216 kcal por kg de peso corporal; por exemplo, 80 kg dão ±17 kcal de TMB e ±22 kcal de gasto |
| Fator de rotina | leve 1,3 para moderado 1,4 | +202 kcal/dia (0,1 × TMB) |
| Kcal do relógio em musculação | cada kcal | 1 para 1, depois de descontar 1,403 kcal/min do repouso |
| Estimativa MET (sem kcal do relógio) | por kg de peso | 0,06125 kcal por kg e por minuto. Em 107 min, 6,6 kcal por kg |
| Desconto do repouso | por minuto | 1,403 kcal/min; a sessão de 107 min perde 150 kcal |
| **Vínculo app × Intervals falhou** | sessão sem `started_at`, ou horário e duração fora da tolerância | a musculação do Intervals soma de novo, além da sessão. No dia 07/11 isso poderia somar até a kcal líquida da sessão, 723,6 kcal |
| **Id externo ausente ou diferente (Zepp + Strava)** | mesmo treino com ids distintos e kcal que não bate na impressão | a dedup não marca duplicata certa. Se início e duração batem, as duas contam e sai `possible_double_count`. O treino entra duas vezes na kcal líquida |
| Déficit do cutting | peso × densidade ÷ 1.000 | depende do peso e da massa gorda, que não estão nos documentos do repositório |
| Atividade do Intervals sem kcal | ausente | zero (nenhuma estimativa) |
| Ciclo de carbo | ±25% do carbo da base | ±213 kcal/dia (carbo base de 213 g) |
| Ingestão subregistrada (adaptativo) | −10% de 2.500 kcal | erro de 250 kcal no gasto observado, com sinal conforme o caso |
| Peso de tendência (adaptativo) | erro de 0,1 kg/semana com densidade de 6.800 kcal/kg | 97 kcal/dia no gasto observado |

Densidade por massa gorda (`tissue_energy_density`): MG 10 kg dá 5.526 kcal/kg; MG 15 kg dá 6.289; MG 20 kg dá 6.800; MG 30 kg dá 7.444.

Registro incompleto de ingestão afeta só o adaptativo: dia parcial sai da média, e a confiança cai com menos dias completos.

## 6. Exemplo numérico: plano 10, usuário 1

### 6.1 Entradas

- Plano 10: cutting, `fixed_protein`, proteína 2,6 g/kg de peso (v4; até a v3 era de MLG), gordura 20% das kcal, ciclo por dias, modo explícito, nível leve (fator 1,3).
- MLG 76,4 kg, TMB 2.020,24 (Katch-McArdle).
- Ritmo 0,7% do peso por semana.
- Ciclo: `{"0":"normal","1":"high","2":"low","3":"normal","4":"normal","5":"high","6":"low"}`. Ou seja: segunda normal, terça alta, quarta baixa, quinta normal, sexta normal, sábado alto, domingo baixo. Ver seção 8 sobre a descrição divergente.

### 6.2 Déficit derivado

O déficit do cutting depende do peso e da massa gorda do usuário, que não estão nos documentos. Por isso, o valor usado aqui é **derivado** das metas gravadas em produção pela versão nutrition-v1, na conta reversa com o ciclo (ADR 0007):

- sábado 07/11 gravado: 3.093,55 kcal;
- domingo 08/11 gravado: 1.896,52 kcal;
- os dois fecham com um déficit de **≈ 568 kcal/dia**. A regra de déficit não mudou entre v1 e v3.
- Teto de 25% do TDEE e piso de TMB não atuaram nesses dias.

### 6.3 Base sem treino (usada pelo ciclo)

- TMB × 1,3 = 2.626,31 kcal.
- Alvo base = 2.626,31 − 568 = **2.058,3 kcal**.
- Proteína 198,64 g (794,56 kcal). Gordura 20%: 411,7 kcal = 45,7 g. Carbo = (2.058,3 − 794,56 − 411,7) ÷ 4 = **213,0 g**.

### 6.4 Sábado 07/11 (alto, multiplicador 1,25)

Gasto do dia:

- Sessão do app: 6.433 s = 107,2 min; kcal informada 874; repouso 1,403 × 107,2 = 150,4; líquida **723,6**.
- Walk 718 s, 36 kcal: repouso 16,8; líquida 19,2.
- Walk 782 s, 73 kcal: repouso 18,3; líquida 54,7.
- Extras líquidos: **73,9**.
- TDEE = 2.626,31 + 723,6 + 73,9 = **3.423,8 kcal**.

As duas caminhadas não casam com a sessão de força (tipo diferente), então nenhuma sai pela dedup contra a sessão. Os horários dos dois Walks não foram verificados. Se estiverem a até 10 minutos um do outro, o aviso `possible_double_count` aparece, mas a kcal não muda, porque as duas já contam.

Meta antes do ciclo:

- Alvo = 3.423,8 − 568 = **2.855,8 kcal**.
- Proteína 198,64 g; gordura 20% = 63,5 g; carbo = (2.855,8 − 794,56 − 571,2) ÷ 4 = **372,5 g**.

Ciclo alto:

- Delta de carbo = 213,0 × 0,25 = 53,3 g, ou 213 kcal.
- kcal final = 2.855,8 + 213,0 = **3.068,8 kcal**.
- Gordura = 0,20 × 3.068,8 ÷ 9 = **68,2 g** (20,0%).
- Carbo = (3.068,8 − 794,56 − 613,8) ÷ 4 = **415,1 g**.
- Fibra = 14 × 3.068,8 ÷ 1.000 = 43,0 g.

**Resultado v3: 3.068,8 kcal, P 198,6 g, C 415,1 g, G 68,2 g.** Gravado em v1: 3.093,6 kcal, C 354,8 g, G 97,7 g (28,4%).

### 6.5 Domingo 08/11 (baixo, multiplicador 0,75)

Gasto do dia (sem sessão do app):

- VirtualRun 2.601 s, 436 kcal: repouso 1,403 × 43,35 = 60,8; líquida **375,2**. Não há sessão de força no dia, então não há casamento.
- TDEE = 2.626,31 + 375,2 = **3.001,5 kcal**.

Meta antes do ciclo:

- Alvo = 3.001,5 − 568 = **2.433,5 kcal**.
- Proteína 198,64 g; gordura 20% = 54,1 g; carbo = (2.433,5 − 794,56 − 486,7) ÷ 4 = **288,1 g**.

Ciclo baixo:

- Delta de carbo = 213,0 × (0,75 − 1) = −53,3 g, ou −213 kcal.
- kcal final = 2.433,5 − 213,0 = **2.220,5 kcal**.
- Gordura = 0,20 × 2.220,5 ÷ 9 = **49,3 g** (20,0%).
- Carbo = (2.220,5 − 794,56 − 444,1) ÷ 4 = **245,5 g**.
- Fibra = 31,1 g.
- O piso de 1 g/kg só prenderia se o peso passasse de 0,75 × 213,0 = cerca de 160 kg. Não prende.

**Resultado v3: 2.220,5 kcal, P 198,6 g, C 245,5 g, G 49,3 g.** Gravado em v1: 1.896,5 kcal, C 121,1 g, G 68,6 g (32,6%).

### 6.6 Tabela de impacto (ADR 0008, versão atual)

Os valores são o gasto total do dia, em kcal. "Antes" é o motor sem o desconto do repouso e sem os extras no explícito. "Depois" é o motor da versão nutrition-v3. Medido em produção em 08/11/2026, só leitura. A revisão desta versão conferiu que a dedup não muda estes números: nenhuma atividade da tabela casa com a sessão de força do dia, e a regra de desconto explícito é a mesma.

| dia | TMB | sessão do app (s / kcal) | repouso da sessão | sessão líquida | atividades do Intervals sem vínculo (s / kcal) | extras líquidos | gasto antes | gasto depois | variação |
|---|---|---|---|---|---|---|---|---|---|
| 02/11 | 2020,24 | 7943 / 763 | 185,7 | 577,3 | VirtualRun 604/36; RockClimbing 1201/206 | 199,8 | 3.389 | 3.403 | +14 |
| 03/11 | 2015,92 | 6357 / 707 | 148,3 | 558,7 | Walk 680/74; Walk 678/56 | 98,3 | 3.328 | 3.278 | −50 |
| 05/11 | 2020,24 | 4859 / 428 | 113,6 | 314,4 | Walk 749/51; VirtualRun 1446/265; Walk 815/79 | 324,6 | 3.054 | 3.265 | +211 |
| 06/11 | 2014,00 | 5304 / 508 | 123,6 | 384,4 | Elliptical 310/25; VirtualRun 1360/233 | 219,1 | 3.126 | 3.222 | +95 |
| 07/11 | 2020,24 | 6433 / 874 | 150,4 | 723,6 | Walk 718/36; Walk 782/73 | 73,9 | 3.500 | 3.424 | −76 |
| 08/11 | 2020,24 | sem sessão | 0 | 0 | VirtualRun 2601/436 | 375,2 | 2.626 | 3.001 | +375 |

Só 07/11 e 08/11 são regravados. Os dias de 02/11 a 06/11 estão congelados e não mudam.

### 6.7 Mudança das metas de 07/11 e 08/11

| dia | v1 gravado (kcal / P / C / G / % gordura) | v3 calculado (kcal / P / C / G / % gordura) | variação kcal |
|---|---|---|---|
| 07/11 (sáb, alto) | 3.093,6 / 198,6 / 354,8 / 97,7 / 28,4% | 3.068,8 / 198,6 / 415,1 / 68,2 / 20,0% | −24,7 |
| 08/11 (dom, baixo) | 1.896,5 / 198,6 / 121,1 / 68,6 / 32,6% | 2.220,5 / 198,6 / 245,5 / 49,3 / 20,0% | +323,9 |

Em 07/11, o gasto cai 76 kcal, e a meta cai as mesmas 76 kcal antes do ciclo. A fração de gordura sai de 28,4% para 20,0%, e o carbo ganha o que a gordura perdeu. Em 08/11, a maior parte da mudança vem do VirtualRun de 375 kcal, que entra no alvo do próprio dia.

## 7. Pontos em aberto e decisões pendentes

Os itens abaixo vêm dos ADRs e do mapa, e foram verificados no código.

- **Duplicata no explícito**: a possível duplicata entre atividades do Intervals (Zepp + Strava, ids distintos) conta as duas e avisa. Desde a ADR 0016 a correção manual (`exclude`) vale no explícito e no automático, então o usuário pode excluir uma delas (a pendência registrada na ADR 0008, limitação 2, foi resolvida).
- **Fator de não exercício sem fonte única** (decisão D-A, `anthropometrics.py`): os valores 1,2 a 1,6 foram adotados com o adaptativo ao lado. Não há citação bibliográfica própria.
- **Defaults de desenho sem validação** do adaptativo: fração 0,70 da TMB, plausibilidade de 1,5 kg/semana, teto de 0,5 em suspensão, limiares de confiança, histórico de 90 dias e sequência máxima de 7 dias de descanso confirmado (ADR 0005).
- **Decisões D2 e D5 da ADR 0005**: resolvidas no Lote C. O adaptativo governa a meta só nos planos que o escolhem, e o estado é recalculado, sem tabela persistida.
- **Lote D (explicabilidade)** e **Lote E (robustez)** do adaptativo: pendentes (ADR 0005). O Lote E inclui fuso do usuário e reclassificação manual mais completa.
- **Musculação ainda não vinculada e sem casamento por horário** soma em dobro até o vínculo existir no sync (ADR 0008, limitação 1).
- **Modo do relógio** no explícito e automático: fixo no padrão ativa (`DEFAULT_TDEE_CALORIE_MODE`, ADR 0016). Se o relógio registrar kcal TOTAL (com o repouso dentro), o repouso não é descontado e o gasto fica a mais; não há campo no plano para isso fora do adaptativo (`watch_calorie_mode`).
- **Faixas de bulking em planos com carbo baixo**: planos `fixed_protein` em bulking podem sair abaixo de 3 g/kg de carbo, com aviso apenas (ADR 0007, nota 2).
- **Dias sem atividade com relógio parado**: com registro de execuções, a trava de sequência vale também dentro da janela de 30 dias. Sem registro (dias antigos), a trava vale só fora dela (`activity_energy.py`). Até 7 dias seguidos sem atividade contam como descanso confirmado, mesmo que o relógio esteja parado.

## 8. Divergências entre código e documentação

- **Descrição do ciclo no briefing**: o pedido descrevia segunda alta, terça baixa, quarta, quinta e domingo normais, sexta alta e sábado baixo. O JSON do plano difere nesses dias: sábado alto e domingo baixo. Este relatório usa o JSON, que bate com a ADR 0007 (sábado alto, domingo baixo) e com os valores medidos.
- **Água como meta**: o briefing listava água entre os itens das macros. O motor de meta não calcula água. Ela existe só como campo do diário (`nutrition_days.py`).
- **MET por tipo de sessão é caminho morto em produção**: `met_for_session` aceita o tipo (02050, 02052, 02055), mas `day_context_for` nunca preenche `session_kind`. Só o teste unitário define o tipo (`test_nutrition_daily_target.py`). Em produção, toda sessão sem kcal usa MET 3,5 (`nutrition_days.py` chama `met_for_session(None)`).
- **Exemplo da ADR 0007**: a ADR diz "pré-ciclo 2.940 kcal e base sem treino ~2.037 kcal". Os valores gravados do usuário 1 dão pré-ciclo ≈ 2.932 e base ≈ 2.058. A diferença sugere outro cenário no exemplo. A ADR não diz qual.
- **Dedup e manutenção manual**: a ADR 0008 dizia que a correção manual não se aplicava ao explícito; a ADR 0016 a estendeu a esses modos (seção 4.5).

## 9. Receitas (alimento composto)

Dono do cálculo: `api/app/domain/nutrition/recipe.py`. Decisão e contrato: [ADR 0035](../adr/0035-receitas-como-alimento-composto.md). A receita é uma linha de `food_items` com `source='recipe'`; o motor só calcula e a rota grava. Os valores abaixo são desenho da implementação, sem fonte bibliográfica, e são estimativas pela composição e pelo rendimento.

- **Total de cada campo** de `catalog.PER_100_FIELDS`: soma, por ingrediente, de (quantidade na base × valor por 100 do snapshot), pelo `meal_math.sum_scaled_fields`.
- **Valor por 100 g da receita pronta**: total ÷ peso final × 100, pelo `meal_math.per_reference_from_serving`.
- **Peso cru**: soma só os gramas. **Ingrediente em ml** entra nos nutrientes (valor por 100 ml × ml), mas ml não vira massa e não entra no peso cru.
- **Rendimento**: peso final ÷ peso cru, sem ingrediente em ml. Com qualquer ingrediente em ml, o rendimento NÃO é calculado (fica vazio) e a trava de rendimento não se aplica; vale só o teto absoluto do peso final (`RECIPE_FINAL_WEIGHT_MAX_G`). Sem ml, a faixa de 10% a 500% é a das constantes: fora dela a receita é recusada (`recipe_yield_implausible`); a faixa só pega erro de digitação, não modela cozimento.
- **Campo incompleto**: se algum ingrediente não informa um campo, o campo vai para `incomplete_fields` e o valor por 100 g dele fica `None`. Nunca vira zero. O total é só um mínimo. A linha da receita no catálogo exige só energia (`catalog.RECIPE_REQUIRED_PER_100_FIELDS`, lote 37c): macro sem informação fica nulo na linha, nunca zero; sem energia, 400 `invalid_food`.
- **Energia**: a checagem de Atwater é a do dono existente, `meal_math.atwater_check`; inconsistência gera o aviso, sem bloquear.
- **Ajuste manual**: `apply_overrides` devolve os efetivos, preserva os calculados e lista os campos substituídos. Só campos de `PER_100_FIELDS`, valor não negativo e plausível. Valor nulo significa "sem substituição": o campo usa o calculado.
- **Limitações**: as do cálculo e as dos ingredientes (ex.: densidade gramas↔ml, de `meal_math.resolve_amount`). A versão grava os códigos em `limitation_codes`, e a leitura devolve a mesma lista (lote 37b).
- **Não modelado**: retenção ou perda de nutriente no cozimento.
- **Teto da quantidade do ingrediente** (lote 40): `RECIPE_INGREDIENT_AMOUNT_MAX` = 20000 g ou ml na base, por ingrediente (igual a `RECIPE_FINAL_WEIGHT_MAX_G`). É maior que o do item do diário (2 kg, `diary.ITEM_AMOUNT_MAX`), porque a receita junta mais massa que uma porção. Decisão do usuário de 23/11/2026. Sem conversão de unidade, vale o erro do diário (`ingredient_amount_errors`).
- **Edição preserva o snapshot** (lote 40): ingrediente igual ao da versão atual (`ingredient_key`: alimento, quantidade, unidade e porção) reaproveita o snapshot gravado, mesmo que o catálogo tenha mudado. "Atualizar ingredientes e recalcular" (`refresh_ingredients`) adota o catálogo atual. Ingrediente indisponível continua válido pelo snapshot. Estado por ingrediente: `ingredient_catalog_status` (`current`, `outdated` ou `unavailable`).
- **Cópia** (lote 40): `copy_name` = nome sem espaços nas pontas + ` (cópia)`, cortado para `RECIPE_NAME_MAX_CHARS` = 255.

Constantes em `recipe.py`: `RECIPE_ENGINE_VERSION = "recipe-v1"`, `RECIPE_MAX_INGREDIENTS` = `diary.MEAL_MAX_ITEMS` (hoje 30), `RECIPE_YIELD_MIN_SHARE = 0.10`, `RECIPE_YIELD_MAX_SHARE = 5.0`, `RECIPE_FINAL_WEIGHT_MAX_G = 20000.0`, `RECIPE_INGREDIENT_AMOUNT_MAX` (igual), `RECIPE_NAME_MAX_CHARS = 255`, `RECIPE_COPY_SUFFIX = " (cópia)"`.

Obrigatório da linha de receita não é de `recipe.py`: é `catalog.RECIPE_REQUIRED_PER_100_FIELDS = ("energy_kcal",)` (`api/app/domain/nutrition/catalog.py`, lote 37c), aplicado em `nutrition_recipes.py::_food_values`.
