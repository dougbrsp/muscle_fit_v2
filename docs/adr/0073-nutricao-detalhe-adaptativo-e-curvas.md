# ADR 0073: detalhe do gasto adaptativo e curvas da projeção (plano × ritmo real)

- **Status**: Proposta, 2026-12-16. Implementação no worktree `C:\muscle_fit-wt\nutri-538` (issue #538), ainda sem merge. Estende a [ADR 0016](0016-kcal-do-intervals-ativa-por-padrao.md) (gasto adaptativo) e o painel de nutrição do N5 (§82 do mapa). Não altera a meta, o plano nem o gasto que já são gravados.
- **Data**: 2026-12-16
- **Issue**: #538
- **Relaciona-se a**: `api/app/domain/nutrition/adaptive_energy.py` (`ObservedTerms`, `AdaptiveEnergyState.observed_terms`, `AdaptiveEnergyState.to_public_dict`), `api/app/domain/nutrition/phases.py` (`project_curves`, `CURVE_*`, `REASON_CURVE_*`), `api/app/domain/nutrition/labels.py` (motivos das curvas), `api/app/domain/nutrition/dashboard.py` (`weight_trend_public`), `api/app/nutrition_dashboard.py` (monta `projection.curves` e `reason_items`), `api/app/nutrition_energy_service.py` (retrato gravado em `inputs_json.energy`), `frontend/src/components/nutrition/AdaptiveCalculationDetails.tsx`, `frontend/src/components/nutrition/ProjectionCurvesChart.tsx`, `frontend/src/lib/nutrition-dashboard.ts` (`curveRows`, `CURVE_STATUS_LABEL`), `frontend/src/app/(app)/dashboard/nutricao/DashboardNutricaoClient.tsx`, `frontend/src/mobile/screens/evolucao/NutricaoScreen.tsx`, `docs/motores/FONTES_DA_VERDADE.md` (§3.7 e §82).

## Contexto

O painel de nutrição mostrava o gasto adaptativo só com o número final, sem como ele foi montado, e a projeção até o alvo só como prazo e data. Pedido do usuário: o detalhe do cálculo adaptativo e duas curvas de peso até o alvo, uma pelo plano e outra pelo ritmo real. Decisões do usuário de 16/12/2026: a entrega vale para o desktop e para o mobile, e as curvas são duas, plano × ritmo real.

Três pontos de partida:

- O gasto observado já é calculado pelo motor (`adaptive_energy`, bloco em sombra: `applied: false`, `adaptive_tdee` do painel). Para mostrar o passo a passo, a tela precisa dos termos que o motor usou, não de uma conta refeita.
- O painel já mostra um ritmo de peso no período (`body.weight_trend.weekly_change_kg`, de `dashboard.weight_trend_public`, que usa a inclinação de `adaptive_tdee.weight_trend`). A curva real precisa do mesmo ritmo que o usuário já lê na tela.
- A projeção do painel já é a do plano (`plan.project_plan_goal`, §82 e §81 do mapa). A curva do plano reaproveita esse resultado, sem caminho paralelo.

## Alternativas consideradas

1. **Ritmo real pela inclinação do `adaptive_energy` (`observed_terms`).** Descartada para a curva. A janela do adaptativo é a de `ADAPTIVE_WINDOW_DAYS` e o bloco está em sombra; a curva ficaria diferente do ritmo que a tela já mostra. A inclinação do `adaptive_energy` continua sendo o dono do termo do gasto observado, que é outra grandeza.
2. **Ritmo real pela inclinação de `body.weight_trend` (escolhida).** É o número que o painel já mostra como "Ritmo no período". Consequência: a janela é a do período escolhido na tela (ver Trade-offs).
3. **Curvas calculadas no frontend.** Descartada. A regra "frontend sem regra numérica" do `CLAUDE.md` e o mapa exigem o dono no motor. O frontend só desenha pontos prontos.
4. **Curva real composta, como a do plano.** Descartada. A curva real é uma leitura do ritmo que a pessoa está fazendo agora, sem supor que ele muda com o tempo; a forma linear é a mais simples de explicar com o ritmo já exibido.
5. **Curva do plano linear.** Descartada. O plano é composto (mesma forma fechada do `project_goal`), e a curva tem que bater com o prazo (`eta_date`) já mostrado.

## Decisão

### 1. Termos do gasto observado (`adaptive_energy`)

`ObservedTerms` guarda os termos com que o motor calculou o observado no dia: `observed = intake_mean_kcal − slope_term_kcal`, onde `slope_term_kcal = inclinação (kg/dia) × energy_density_kcal_per_kg` (a densidade da massa gorda do dia). Campos:

- `intake_mean_kcal`: média de ingestão dos dias completos do período alinhado;
- `intake_days`: quantos dias completos entraram na média;
- `energy_density_kcal_per_kg`: densidade usada (dono `energy_density`);
- `slope_term_kcal`: termo da variação de peso, `slope_kg_per_day × energy_density_kcal_per_kg`;
- `slope_kg_per_day`: inclinação usada no termo (kg/dia). Em suspensão, repete a do último observado válido, como os demais termos;
- `slope_kg_per_week`: `slope_kg_per_day × 7`, calculado no `to_dict` só para leitura (a tela mostra em kg/semana).

O estado público (`AdaptiveEnergyState.to_public_dict`) expõe `observed_terms` (ou `null`) como campo aditivo. Quando o dia está **em suspensão** (`suspension_reasons` não vazio), o motor repete os termos do último observado válido (`prev.observed_terms`), a mesma regra do observado; sem observado válido anterior, `null`.

### 2. Curvas da projeção (`phases.project_curves`)

`project_curves(projection, current_weight_kg, observed_weekly_change_kg, as_of)` devolve `{plan, observed}`:

- **`plan`**: ritmo composto do plano (`projection.weekly_rate_share`), na mesma forma fechada do `project_goal`. O último ponto é o `target_weight_kg` (o alvo exato, não o arredondamento); `weeks` e `eta_date` são os do `project_goal`. Para alvo de %G, a curva usa o peso-alvo derivado (`target_weight_kg`).
- **`observed`**: linear no ritmo real, `peso + ritmo × semanas`, com `ritmo` = `weekly_change_kg` (kg por semana) do painel. Não depende da estratégia: se o plano não tiver curva, a `observed` ainda pode sair `projected`.
- **Status**: `projected`, `goal_reached` (já no alvo: as duas curvas são iguais, com um ponto só na semana 0) ou `unavailable`.
- **Motivos** (`labels.py` traduz, nunca a tela): `projection_observed_rate_missing` (sem ritmo, ou ritmo não finito), `projection_observed_rate_zero` (peso estável), `projection_observed_rate_away_from_target` (ritmo no sentido contrário ao alvo), `projection_plan_curve_unavailable` (fallback do plano sem motivo), além dos motivos já existentes `REASON_MISSING_WEIGHT` e `REASON_BEYOND_HORIZON` (o último quando a distância passa de `PROJECTION_MAX_WEEKS`).
- **Pontos**: `{week, date, weight_kg}`, com `week` e `weight_kg` arredondados por `CURVE_WEEK_DECIMALS` e `CURVE_WEIGHT_DECIMALS`; `date` segue a regra de `eta_date` (dias = teto de semanas × 7 dias), para o último ponto bater com o prazo. `CURVE_WEEK_EPSILON` trata semanas inteiras e fracionárias.
- `weekly_rate_kg` vem preenchido só na `observed` (também quando ela sai `unavailable` por zero, sentido contrário ou horizonte). Na `plan` é sempre `null`.

### 3. Contrato JSON (`GET /nutrition/dashboard`)

Campos aditivos:

```
adaptive_energy.state.observed_terms = null | {
  intake_mean_kcal, intake_days, energy_density_kcal_per_kg, slope_term_kcal,
  slope_kg_per_day, slope_kg_per_week
}

projection.curves = {            # existe sempre que `projection` existe (sem alvo, `projection` é null)
  plan:     Curva,
  observed: Curva
}
Curva = {
  status:          "projected" | "goal_reached" | "unavailable",
  reason:          string | null,          # código de phases.REASON_CURVE_* ou o motivo do alvo
  weeks:           number | null,
  eta_date:        "AAAA-MM-DD" | null,
  weekly_rate_kg:  number | null,          # só na observed
  points:          [{week, date, weight_kg}],
  reason_items:    [{code, label}]         # montado na rota (limitation_items)
}
```

Sem alvo (peso ou %G), `projection` é `null` na rota (`nutrition_dashboard.py`, ~303) e, portanto, `curves` não existe. Com projeção, as duas curvas sempre vêm: sem peso atual, sem ritmo ou sem dado suficiente, a curva sai `unavailable` com o motivo (`REASON_MISSING_WEIGHT`, `projection_observed_rate_missing` ou o motivo do alvo), sem remover a chave. Os rótulos de `reason_items` vêm do `labels.py`.

### 4. Donos e leitura nas telas

- O motor calcula; a rota (`nutrition_dashboard.py`) só chama `project_curves` com a projeção do plano e o ritmo do painel, e monta `reason_items`.
- `AdaptiveCalculationDetails.tsx` mostra o passo a passo do gasto com os termos prontos. Só formata valores (sem conta nem sinal calculado na tela).
- `ProjectionCurvesChart.tsx` desenha os pontos prontos. `curveRows` (`nutrition-dashboard.ts`) junta as séries por data e as pesagens reais, sem cálculo.

### 5. Rótulos de status da curva (exceção nomeada)

`CURVE_STATUS_LABEL` (em `frontend/src/lib/nutrition-dashboard.ts`) traduz `projected`, `goal_reached` e `unavailable` para texto de tela. É **apresentação**: o status vem pronto do motor, e a tela não decide status nem motivo. Os motivos (`reason`) continuam no `labels.py`. A regra geral do mapa (rótulo em `labels.py` e exportado) fica como está; esta exceção só cobre o texto do status, e deve ser revista se o status for exportado para o frontend pelo bloco `nutrition` do JSON gerado.

## Trade-offs

- **Janela do ritmo real.** O ritmo da curva `observed` vem das pesagens do período escolhido na tela (o mesmo recorte do "Ritmo no período"). Trocar o período muda a curva real. O gasto adaptativo usa a janela própria dele (`ADAPTIVE_WINDOW_DAYS`), então o termo do observado e o ritmo da curva podem divergir sem erro: são grandezas de janelas diferentes. Para o leitor, a origem de cada ritmo tem rótulo próprio: no passo 2 do detalhe do gasto (`AdaptiveCalculationDetails.tsx`), "Ritmo da janela do adaptativo (N dias)", com N = `window_days` do estado; na curva real (`ProjectionCurvesChart.tsx`), "Ritmo real: o ritmo do período selecionado na tela".
- **Linearidade da curva real.** A curva real é linear: pressupõe que o ritmo atual se mantém até o alvo. A do plano é composta. As duas não são comparáveis em prazo além de um horizonte curto.
- **Payload.** Cada curva tem até um ponto por semana inteira até o prazo, mais o alvo. Com o teto `PROJECTION_MAX_WEEKS`, são no máximo cerca de `PROJECTION_MAX_WEEKS + 1` pontos por curva. Este é o limite pelo código, não uma medição.
- **Shortcut**: a curva real não considera mudança de composição nem o termo do gasto; é o ritmo de peso e nada mais.

## Consequências

- **Leitura e apresentação**: o desktop e o mobile ganham o detalhe do gasto adaptativo e as curvas, sem comando novo e sem rota nova.
- **Donos**: os termos e as curvas têm dono no motor (`adaptive_energy`, `phases`); a tela não pode calcular curva, ritmo nem termo (proibido no mapa).
- **Testes**: `api/tests/unit/test_nutrition_detalhe_adaptativo_538.py` (termos e suspensão), `api/tests/unit/test_nutrition_projecao_curvas_538.py` (curvas, motivos e horizonte), `api/tests/unit/test_nutrition_adaptive_energy.py` (chave `observed_terms` na lista de campos), e os testes de frontend `AdaptiveCalculationDetails.test.ts` e `nutrition-dashboard.test.ts` (`curveRows`). Esta ADR não registra resultado de execução: os testes precisam ser rodados pelo fluxo de verificação antes do merge.

## Impacto em produção

- **Só leitura.** Nenhuma migração, nenhuma escrita nova no banco por esta mudança do motor, nenhum valor existente alterado: os campos são aditivos (`observed_terms`, `projection.curves`).
- **Payload do dashboard cresce** com os pontos das curvas e com `observed_terms`. Não medido nesta ADR.
- **Hash e versão (confirmado pelo revisor de código)**: `inputs_fingerprint` (`api/app/nutrition_targets_service.py:668-679`) hasheia só `plan_id`, `engine_version`, `subject`, `plan` e `day_context`. O retrato de energia (`inputs_json.energy`, que passa a trazer `observed_terms`) não entra no hash. Logo `observed_terms` não altera o hash das metas e não exige bump de `ENGINE_VERSION`, que não foi alterado.
- **Dias antigos**: dias gravados antes do deploy não têm a chave; a leitura devolve `null` para eles, sem recálculo (por desenho), e a tela mostra um texto próprio para esse caso.
- **Reversão**: reverter o código; os campos aditivos somem da resposta. Nenhum dado a restaurar.

## Referências

- Mapa: `docs/motores/FONTES_DA_VERDADE.md`, §3.7 (linhas de curvas, termos e proibições) e §82 (painel: "Peso", "Projeção até o alvo" e TDEE adaptativo).
- ADR anterior de gasto: [0016](0016-kcal-do-intervals-ativa-por-padrao.md).
- Testes existentes: ver Consequências.

## Correção #542 (2026-12-16)

Ajuste da projeção do dashboard (`api/app/nutrition_dashboard.py`, `get_dashboard`) para partir do peso de tendência, com avisos da curva real. Dono de cada regra: `phases.py` (partida, avisos, curvas), `dashboard.py` (meta média), `labels.py` (textos). A rota só monta.

Esta correção substitui, nas seções 2 e 3 deste ADR, os trechos que diziam que `weekly_rate_kg` da `plan` é sempre `null` e que `warnings`/`warning_items` só existem na `observed`. Agora `weekly_rate_kg` da `plan` vem preenchido (variação da 1ª semana), e `warnings` vem nas duas curvas (na `plan`, `[]`). Só `warning_items` continua exclusivo da `observed`.

Também substitui o ritmo real da curva `observed` que a #538 fixava no recorte da tela: a seção 2 (fonte do ritmo da `observed`), a seção 3 (`observed.source`) e o bullet "Janela do ritmo real" de Trade-offs. Esses trechos ficam como histórico da #538; o que vale é o abaixo.

**Decisão do Tech Lead (rodada 1, 16/12/2026, na #542): o ritmo real tem um dono só, a janela do adaptativo.** `phases.select_observed_rate` devolve a inclinação e a janela de `observed_terms.slope_kg_per_week` (senão `weight_slope_kg_per_week`) do mesmo estado `adaptive_energy`, com `window_days` do mesmo estado (`CURVE_SOURCE_PAST_WINDOW`). Sem bloco `available`, janela ou inclinação, o ritmo cai no do período da tela (`body.weight_trend.weekly_change_kg`, `CURVE_SOURCE_SCREEN_PERIOD`, rótulo "ritmo do período selecionado na tela"). A curva `observed`, o passo 2 do detalhe do gasto (`AdaptiveCalculationDetails.tsx`) e os avisos (`execution_warnings`) leem essa mesma inclinação e essa mesma janela. A rota (`nutrition_dashboard.py`) só chama as funções do motor.

### Contexto

A projeção partia da última pesagem, e o card e as curvas podiam mostrar um peso de partida diferente do que o cartão do gasto adaptativo mostra. Além disso, a curva real não avisava quando o plano mudou na janela nem quando a ingestão recente se afastou da média. A meta média do período também não existia.

### Decisões

1. **Partida pelo peso de tendência.** `phases.select_start_weight(trend_kg, last_weighing_kg)`, sem `goal_kind`, devolve o `trend_weight_kg` do `adaptive_energy` (o mesmo valor do cartão do gasto) quando ele é positivo; sem ele, a última pesagem; sem nenhum, `None`. A origem sai em `START_SOURCE_TREND` (`trend`) ou `START_SOURCE_LAST_WEIGHING` (`last_weighing`). Vale para os dois tipos de meta. A rota (`nutrition_dashboard.py`, `get_dashboard`) chama com `estado_energia.get("trend_weight_kg")` e a última pesagem do sujeito de hoje.
2. **Meta por %G: a tendência só entra no prazo e no ritmo.** Decisão do Tech Lead de 16/12/2026, registrada na #542: o plano vigente do usuário tem alvo por %G (13,5%), e a medição em produção mostrou isso. Na meta de peso, a rota troca o sujeito pelo peso de partida, que já vira o peso atual. Na meta de %G, o sujeito segue com a última pesagem: o peso-alvo sai de `target_weight_for_body_fat` com o % medido no mesmo dia (massa magra pareada), e a tendência chega a `project_goal` como `trend_weight_kg` só quando a origem é `trend`. Em `phases.project_goal`, esse valor substitui o peso só no cálculo de `weeks`, `eta_date` e do ritmo derivado (`weekly_rate_share_for`). `target_weight_kg` continua derivado da última pesagem; `current`, `target` e `progress_percent` seguem em %. `weeks` nunca fica negativo (`max(..., 0)`). `plan.project_plan_goal` repassa `trend_weight_kg` a `project_goal` sem outra regra.
3. **Card e curvas saem do mesmo `project_goal`.** O resultado de `plan.project_plan_goal` alimenta `projection` e `phases.project_curves`. Não há segundo cálculo.
4. **Prévia do plano não muda.** `nutrition_plans.py` (chamada de `project_plan_goal` sem partida nova) segue igual.
5. **Curva `plan`**: `source = {kind: plan_rate}`, `source_label` ("ritmo do plano: …% do peso por semana", `labels.projection_plan_rate_label`), `weekly_rate_kg` assinado (variação da 1ª semana) e `weekly_rate_share` do `project_goal`.
6. **Curva `observed`**: `source = {kind: past_window, window_days}` com a janela do adaptativo, ou `{kind: screen_period, window_days}` só no fallback (ver a decisão acima). `source_label` (`labels.projection_observed_source_label`: "ritmo da janela passada de N dias" ou "ritmo do período selecionado na tela"), `warnings` e `warning_items`.
7. **Avisos (`phases.execution_warnings`)**, sobre a janela do adaptativo (a mesma da inclinação). Recebem só `adaptive_energy`, hoje e os dias com ingestão. Sem bloco `available` ou sem janela, devolvem `[]`; a rota não passa janela nenhuma, então não existe mais o `janela or 0` que deslocava o início da janela:
   - `plan_changed_in_window` (`WARN_PLAN_CHANGED_IN_WINDOW`): há evento de `plan_events` do `adaptive_energy` em data igual ou posterior a `hoje - (window_days - 1)`.
   - `execution_diverges` (`WARN_EXECUTION_DIVERGES`): a média dos últimos `RECENT_INTAKE_DAYS` dias corridos fechados (antes de hoje; com ao menos `MIN_RECENT_INTAKE_DAYS` com ingestão) difere da ingestão média da janela (`observed_terms.intake_mean_kcal`) em mais de `EXECUTION_DIVERGENCE_SHARE` do gasto. O denominador é `observed_tdee`, ou `base_tdee` quando o primeiro falta. O limiar é default de desenho, a confirmar com o usuário. Os valores ficam nas constantes de `phases.py`, não no mapa nem neste ADR.
8. **Meta média no período.** `dashboard.average_target_kcal`: média do `weekly_budget` dos últimos `AVERAGE_TARGET_DAYS` dias corridos que terminam hoje (dias futuros ficam fora), dividida pelos dias que têm meta. Não é a semana de segunda a domingo. Sai no bloco `average_target` (`kcal`, `days_with_target`, `window_days`) e alimenta o passo "Meta média no período" de `AdaptiveCalculationDetails.tsx`.
9. **Rótulo de origem do peso**: `START_WEIGHT_SOURCE_LABEL` em `frontend/src/lib/nutrition-dashboard.ts` é exceção de apresentação, igual a `CURVE_STATUS_LABEL` (seção 5 deste ADR). Só traduz o valor `trend`/`last_weighing` que já vem pronto do motor.

### Contrato (aditivo)

```
projection.start_weight_kg       = number | null
projection.start_weight_source   = "trend" | "last_weighing" | null
projection.curves.{plan,observed}.source        = {kind, window_days?} | null   # plan: plan_rate; observed: past_window | screen_period
projection.curves.{plan,observed}.source_label  = string | null
projection.curves.{plan,observed}.weekly_rate_share  (plan; ritmo do project_goal)
projection.curves.plan.weekly_rate_kg           = número assinado (1ª semana)
projection.curves.{plan,observed}.warnings      = [código] (na plan, sempre [])
projection.curves.observed.warning_items        = [{code, label}]
average_target = {kcal, days_with_target, window_days}
```

`warning_items` existe só na curva `observed`; a `plan` não tem a chave (o frontend a trata como opcional).

### Pendência do usuário (não resolvida aqui)

A pendência abaixo continua aberta: é decisão do usuário, junto com o limiar, antes do merge. As divergências (a) e (b) da conferência anterior foram resolvidas pela decisão de ritmo com dono único (ver acima); (b) agora é silêncio explícito, sem `janela or 0`:

- **(c) Denominador do aviso de divergência.** Usa o gasto observado (ou a base) e não está nomeado no texto da tela. Confirmar com o usuário junto com o limiar.

### Impacto em produção

- **Medido** por leitura de produção em 16/12/2026, no único usuário com plano vigente:
  - plano vigente: cutting, alvo de 13,5% de gordura, sem ritmo explícito (usa o default da estratégia);
  - partida: 89,52 kg de tendência contra 90,0 kg da última pesagem (a partida desce 0,48 kg);
  - ritmo da janela do adaptativo: -0,64 kg/semana em 28 dias (é o ritmo da curva `observed`).
- **Não medidos**: `weeks` e `eta_date` antes e depois, o ritmo do recorte da tela e o disparo dos avisos. Serão conferidos no DEV, com dados de produção, depois do merge, e o resultado vai para a descrição do PR de promoção.
- **Ritmo real da curva e dos avisos**: no código, a origem passa a ser a janela do adaptativo (não o recorte da tela) quando ela existe. O efeito em produção não foi medido, além do ritmo citado acima.
- Curvas, avisos, `average_target` e `start_weight_*` são campos novos e aditivos.
- Sem migração e sem escrita nova no banco. Sem alteração de `ENGINE_VERSION` (o retrato de energia não entra no hash das metas, como já descrito em "Impacto em produção").
- Dias sem `trend_weight_kg` (suspensão, histórico curto) caem na última pesagem e aparecem com a origem `last_weighing`.

### Testes

Rodada 2 (16/12/2026), informada pelo Tech Lead: `test_nutrition_*`, **3663 passed**; guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`, **530 passed**. Números do Tech Lead, não medidos nesta rodada de documentação, que não executou testes.

### Caso de borda: tendência além do peso-alvo (meta por %G)

**Contexto.** Na meta de %G o peso-alvo sai da última pesagem e a tendência só entra no prazo e no ritmo (decisão 2). Assim, a tendência pode já estar do lado do peso-alvo no sentido da estratégia (cutting: tendência ≤ peso-alvo; bulking: tendência ≥ peso-alvo) enquanto o %G ainda não foi atingido. O prazo não pode ficar negativo, e a curva não pode dizer que o alvo foi medido.

**Ordem do cálculo** (comentada em `api/app/domain/nutrition/phases.py`, `project_goal`): 1) o peso-alvo sai da última pesagem com o % atual (`target_weight_for_body_fat`); 2) só então `peso` vira a tendência (`trend_weight_kg`); 3) a checagem de cruzamento compara essa tendência com o peso-alvo.

**Decisões.**

1. `project_goal`, meta de %G ainda não atingida: a tendência cruzou o peso-alvo no sentido da estratégia (`peso <= peso_alvo` em cutting, `peso >= peso_alvo` em bulking). O motivo `REASON_TREND_PAST_TARGET_WEIGHT` (`projection_trend_past_target_weight`) entra em `reasons`, e o status continua `PROJECTED`, com `weeks = 0` (clamp `max(..., 0.0)`), `eta_date = as_of` e `progress_percent` em %. O rótulo em `labels.py` diz que o alvo de gordura depende da próxima medida de composição.
   - Se o %G já passou no sentido certo e a partida também, o resultado é `GOAL_REACHED`; se a partida está do lado errado, `INCOHERENT`. O caso de borda só existe com o %G ainda não atingido.
   - Na meta de peso a tendência é o próprio peso atual: cruzar o alvo já é a meta atingida (`GOAL_REACHED`) ou incoerência. O motivo não é usado ali.
2. `project_curves`, curva `plan`: o sinal de `weekly_rate_kg` vem do sentido da projeção (`projection.current > projection.target` = cutting), não de `alvo < peso`, que a tendência pode inverter. No caso cruzado, `weeks = 0` gera um único ponto exato (o alvo, semana 0), e a partida (tendência, semana 0) entra na frente. A curva fica `projected`, com dois pontos, ambos na semana 0.
3. Curva `observed`: fica `unavailable` com `REASON_TREND_PAST_TARGET_WEIGHT`, antes de `REASON_CURVE_OBSERVED_RATE_ZERO` e `REASON_CURVE_OBSERVED_RATE_AWAY` (o ritmo `rate_away` seria um motivo falso, pois a tendência já está do lado do alvo). Não se usa `goal_reached` porque o alvo de %G ainda não foi medido. A ausência de ritmo observado (`REASON_CURVE_OBSERVED_RATE_MISSING`) continua vindo antes, por ser checada primeiro.

**Trade-offs.**
- O card mostra 0 semanas e a data de hoje enquanto a %G não é medida. Quem lê precisa do motivo, por isso o texto do rótulo é obrigatório junto com o número.
- Mostrar a tendência como partida de uma curva que já está no alvo é mais honesto que esconder o caso, mas pode parecer contraditório; o aviso explica.
- Não usar `goal_reached` evita afirmar uma meta de %G que nenhuma medida confirmou.

**Consequências.** Card e curvas continuam saindo do mesmo `project_goal` (decisão 3). A rota e o frontend não ganham regra nova: só exibem o motivo e os pontos prontos.

**Impacto em produção.** Medido no DEV em 16/12/2026, com dados de produção: a tendência (89,52 kg) ainda está acima do peso-alvo (88,44 kg), então o caso de borda não ocorre hoje para o único usuário com plano.

**Testes.** `api/tests/unit/test_nutrition_projecao_tendencia_542.py`: `test_tendencia_alem_do_peso_alvo_zera_prazo_e_mantem_sinal_da_estrategia` (cutting e bulking cruzados) e `test_tendencia_no_lado_de_ca_do_alvo_nao_marca_cruzou` (sem cruzar). Nesta rodada de documentação os testes não foram executados; o resultado da suíte não é afirmado aqui.
