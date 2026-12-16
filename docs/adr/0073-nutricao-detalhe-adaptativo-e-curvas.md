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
