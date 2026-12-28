# ADR 0090: Refeed e pausa sem previsão pelo histórico

> Nota (28/12/2026): parte desta decisão foi revista pela [ADR 0092](0092-treino-esperado-na-fase-e-dia-de-cardio.md). O período agora pergunta se haverá treino ("sim" mantém a previsão de um dia comum), e o cardio predominante sai da previsão de força e da ficha. Os itens revistos estão marcados abaixo.

- **Status**: Aceita, 2026-12-25. A regra geral vem da issue #673, aberta a pedido do usuário. Usar a ficha com data como sinal de sessão programada, e as recusas abaixo, foram decisões do Tech Lead, registradas na issue e comunicadas ao usuário.
- **Data**: 2026-12-25
- **Issue**: #673
- **Relaciona-se a**: ADR 0048 (treino previsto na meta do dia), ADR 0059 (atividade importada que conta como treino realizado), ADR 0084 (modo NEAT por passos), ADR 0085 (equilíbrio semanal, com o adendo #623). Não altera a ADR 0085 nas regras de distribuição.
- Código: `api/app/domain/nutrition/weekly_balance.py` (dono: `forecast_pending`, `sheet_minutes_by_date`, `maintenance_forecast`, `cardio_off_forecast`, `FORECAST_SHEET`, `FORECAST_CARDIO_OFF`), `api/app/domain/nutrition/neat.py` (`cardio_forecast_applies`, com o parâmetro `maintenance_day`), `api/app/domain/nutrition/energy_expenditure.py` (`has_counted_strength`), `api/app/domain/nutrition/labels.py` (`forecast_off_label`), `api/app/nutrition_planned_training.py` (`ModelSlots`, `load_sheet_minutes`, que só lê as fichas (desde a 0092, `load_sheet_variants`)), `api/app/nutrition_targets_service.py` (`_forecast_comp`, `_model_weekdays`, leitura das fichas em `load_user_inputs`).

## Contexto

Refeed e pausa de dieta já levam a meta à manutenção fixa (#623, ADR 0085). Mas o gasto do dia ainda incluía a previsão pelo histórico do dia da semana (#598, ADR 0085) e o cardio previsto (#606, ADR 0084).

Em 25/12/2026, feriado sem treino, a previsão pelo histórico somou 552 kcal ao gasto. O Modelo tinha treino às sextas, e o app não conhece feriado. O cardio previsto (136 kcal) também ficou fora do gasto, porque o gasto previsto (`tdee_override_kcal`) o substitui.

## Alternativas consideradas

- **Seguir o dia de treino do Modelo.** Recusada: não resolve o feriado, porque o app não sabe que o dia é feriado.
- **Botão para desligar a previsão.** Recusado: a decisão tem de ser prévia e automática. Depender de clique deixa o usuário com a meta errada no dia.
- **Qualquer atividade importada apaga a ficha, como na ADR 0059.** Recusada: a meta cairia depois de uma caminhada e antes do treino. Só força que conta encerra a ficha.
- **Passos esperados reduzidos em dia de descanso.** Recusada nesta entrega: é decisão à parte. Mantém-se a média de 7 dias.
- **Base diferente na pausa longa.** Recusada: vale a mesma regra para refeed e pausa.

## Decisão

- Em dia de fase de manutenção (`maintenance_phase_applies`), hoje ou a vir, o gasto do dia fica na manutenção. Não entram (revisto pela 0092: com "sim", a previsão de um dia comum volta):
  - a previsão pelo histórico do dia da semana;
  - o treino previsto pelo dia da semana do Modelo;
  - o cardio previsto (#606), em `neat.cardio_forecast_applies(..., maintenance_day=True)`.
- **Sessão programada.** Enquanto o treino do dia está por vir (`forecast_pending`), soma a ficha do dia: a sessão com status `planned`, com a data do dia, do Modelo ativo. O motor soma os minutos do slot dela (`load_sheet_minutes`, `ModelSlots`; desde a 0092, `load_sheet_variants`). A ficha vale mesmo se o Modelo não treina nesse dia da semana.
- **Só com equilíbrio semanal.** A ficha só soma com o equilíbrio semanal ligado. Sem ele, a ficha não é lida, e o aviso não a cita (`FORECAST_CARDIO_OFF`).
- **Caminhada importada.** Uma caminhada importada derruba o retrato "Vou treinar hoje" (ADR 0059). Havendo ficha, ela passa a valer. A ficha não segue a ADR 0059 porque quem caminha antes do treino veria a meta cair.
- **Qual ficha** (revisto pela 0092: slot de cardio predominante não conta). Só conta a ficha não executada (`status` planned), do Modelo ativo, de slot de TREINO e com minutos. Havendo mais de uma que conta na data, vale a de maior `id`. Ficha de descanso, mesmo com cardio prescrito, não conta e não esconde a de treino: o cardio entra pelo gasto real quando é importado.
- **Quando a ficha deixa de valer.** A ficha vale até a sessão do app ser concluída ou chegar força importada que conta (`has_counted_strength`). Cardio importado soma o próprio gasto e não apaga a ficha.
- **Por que a ficha (evidência).** Medição em produção em 25/12/2026, só leitura: 107 fichas desde agosto, nenhuma sem data, 77% criadas antes do dia. Os 31 treinos desde 15/11 tinham ficha com a data do dia.
- **Precedência.** O retrato "Vou treinar hoje" tem precedência e segue a ADR 0048. Com retrato, a ficha não soma. Retrato e ficha nunca somam.
- **Adaptativo.** A ficha não soma. O estimador só conhece o retrato.
- **Aviso** (revisto pela 0092: com 'não vou treinar', o aviso diz que o usuário informou). Quando a fase desliga algo que teria entrado, a composição do gasto traz a nota `forecast_off_phase`. O texto vem de `labels.forecast_off_label`, pelo modo.
- Dias sem fase de manutenção, plano de manutenção e dias passados ficam idênticos em kcal, contexto e hash.

## Trade-offs

- Ganha-se uma meta que segue a fase, sem depender de calendário nem de clique.
- Paga-se com uma meta mais baixa para quem treina no refeed sem ter gerado a ficha antes. A meta volta a subir quando a sessão começa.
- A ficha exige que o Modelo tenha minutos no slot. Sem eles, a previsão cai para zero no dia.

## Consequências

- Um SELECT a mais (a leitura das fichas), só quando há dia de fase de manutenção de hoje em diante e o equilíbrio semanal está ligado.
- Quem treina no refeed sem gerar a ficha antes vê a manutenção mais baixa até iniciar o treino.
- Ficha sem Modelo, de outro Modelo ou sem minutos não conta.
- Dias sem fase: idênticos em kcal e hash. Sem migração.

## Limites

- No automático sem sincronização em dia, o treino já está no fator de atividade. A ficha não soma ao gasto: somá-la contaria o treino duas vezes.
- Ficha gerada sem data (o campo é opcional) não conta.
- Slot de treino com cardio prescrito: os minutos da ficha incluem o cardio. Se ele for importado antes de a sessão ser concluída no app, conta duas vezes até a conclusão. (Revisto pela 0092: slot em que o cardio predomina não gera previsão de força nem ficha que conta.)
- Os minutos vêm da versão atual do Modelo, pela sequência do slot. Se o Modelo for republicado com os slots em outra ordem, uma ficha antiga pode usar os minutos de outro slot.
- A nota `forecast_off_phase` aparece quando a fase desliga a previsão pelo histórico, o treino previsto pelos minutos do Modelo (sem ficha) ou o cardio previsto. Ela pode aparecer mesmo quando a previsão não mudaria o gasto, porque o código vê o marcador, não o valor.
- A regra vale só para os modos que usam essas previsões (explícito, automático, NEAT e adaptativo, cada um com o seu limite acima).

## Impacto em produção

Medição de 25/12/2026 (só leitura): 11 planos publicados de 1 usuário; 1 NEAT com equilíbrio ligado (o vigente); nenhum NEAT publicado sem equilíbrio; nenhum com padrão de refeed ou pausa. Dois períodos: refeed de 24 e 25/12 (ativo) e pausa de 31/12 e 01/01 (futura).

Simulação em memória, com dados reais, no gasto do dia: refeed sem ficha −552 kcal; pausa sem ficha −444 (31/12) e −542 (01/01); refeed com treino marcado −178 (cardio previsto); dias sem fase das três semanas simuladas idênticos.

Dias passados guardam a meta gravada. Sem migração.

## Rollback

Reverter o código. A chave `forecast` em `inputs_json` fica fora do hash e é ignorada pelo código antigo.
