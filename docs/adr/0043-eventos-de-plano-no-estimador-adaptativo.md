# ADR 0043: Eventos de plano no estimador adaptativo (`adaptive-v4`), em sombra (issue #385, lote L93a)

- **Status**: Aceita, 2026-11-29. O código está na branch `feat/adaptativo-eventos-l93a` e ainda não foi promovido a produção.
- **Data**: 2026-11-29
- **Relaciona-se a**: issue #385; ADR 0042 (estimador `adaptive-v3`, decisão k e limitação do degrau de patamar; nota de atualização no próprio ADR 0042); ADR 0040 (ajuste provisório do mesmo dia, formato de referência); ADR 0005 (gasto adaptativo em sombra); `docs/motores/FONTES_DA_VERDADE.md` (§94, bloco "Lote L93a"); `docs/nutricao/CALCULOS_NUTRI.md` §3.4.

## Contexto

O estimador da v3 (ADR 0042) não tem detecção de degrau de peso. Um degrau persistente abaixo de `OUTLIER_DEVIATION_KG` (3 kg), típico de água e glicogênio na troca de fase, entra na regressão como inclinação. No replay sintético de +2 kg sem nenhum evento (cenário 6b de `api/tests/unit/test_nutrition_adaptive_v3_replay.py`), o observado da v3 fica 17% abaixo do gasto real.

A detecção automática foi testada e recusada (ADR 0042, decisão k): em simulação de Monte Carlo ela criou degrau falso em 42% a 68% das séries, e um falso degrau suspende a atualização por cerca de 2 semanas. Procurar degrau nos próprios pesos continua fora do escopo.

O usuário decidiu (29/11/2026) tratar o degrau por **eventos conhecidos**: mudanças que o próprio plano registra. Este lote implementa a parte de eventos de plano: troca de estratégia e mudança de meta. Refeed e diet break ainda não têm registro próprio (próxima execução, L93c).

Há também o P3 do L92, registrado aqui porque é tratado no mesmo código: logo depois de um degrau de patamar, a inclinação tem poucas pesagens no segmento novo, o erro-padrão ainda não existe, a qualidade cai a 0 por falta de dado (não por evidência ruim), e o peso da mistura (`mix_weight`) caía junto. *Nota (ADR 0076, `adaptive-v5.1`, #547): o `mix_weight` desta ADR foi revisto. Ele é 0 até a primeira evidência, sobe até 1 e não recua; a qualidade não o move. As bases citadas nesta ADR são da `adaptive-v4`.*

Pontos verificáveis no código:
- `api/app/domain/nutrition/adaptive_energy.py`: `detect_plan_events` (troca de estratégia, mudança de meta com `plan_id`, fusão), constantes `EVENT_*`, `ALGORITHM_VERSION = "adaptive-v4"`, `_advance` (lookback, detecção sem o próprio dia e o P3); `DayInput.plan_id` e `WindowDay.plan_id`.
- `api/app/domain/nutrition/weight_trend.py`: `assess_window(points, history_days, events, transition_days)`, `_event_fit`, `EVENT_MIN_READINGS_EACH_SIDE`, flags `FLAG_WEIGHT_EVENT_STEP` e `FLAG_WEIGHT_EVENT_STEP_UNESTIMABLE`.
- `api/app/nutrition_energy_service.py`: `load_shadow_rows` (metas por dia na mesma consulta da TMB gravada; planos via `_load_plan_strategies`), `_load_plan_strategies` (planos via `nutrition_targets_service.load_published_plans`, com `FOR SHARE`), `compute_history` (estratégia, meta gravada e `plan_id` do plano em vigor em cada dia).

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Origem do degrau | Eventos que o plano registra: troca de estratégia e mudança de meta | Detecção automática nos pesos (ADR 0042, k) | Falso degrau em 42% a 68% das séries sintéticas; decisão do usuário de nunca procurar degrau nos pesos |
| Critério de mudança de meta | Média da meta dos 7 dias a partir do dia menos a média dos 7 anteriores, com abs(diferença) ≥ `EVENT_TARGET_CHANGE_KCAL` (300), e só com troca do plano vigente (`plan_id`) no bloco da âncora ou nos 7 dias anteriores | Comparar a meta de um dia com a do dia anterior, ou aceitar qualquer mudança de meta | Um dia de meta alterada por ciclo de carboidrato ou dia de treino não é troca de fase; a média de 7 dias filtra isso. Sem troca de plano, a meta gravada só acompanha a própria estimativa (realimentação), então não é evento |
| Âncora do evento | Dia de maior abs(diferença) dentro da sequência acima do limiar (o primeiro em empate) | Primeiro dia acima do limiar | A transição costuma ser mais nítida no pico; o primeiro dia pode ser só o começo da rampa |
| Meta do próprio dia | Excluída da detecção (`replace(novo, kcal_target=None)`) | Incluída | A meta de hoje depende deste próprio estimador; incluí-la criaria realimentação |
| Prioridade entre eventos | Troca de estratégia tem prioridade: mudança de meta a menos de `EVENT_MIN_SPACING_DAYS` (7) dela, antes ou depois, é descartada. Entre os demais, evento a menos de 7 dias do último mantido se funde nele (o primeiro) | Manter todos; ou a mudança de meta vence por ser a de maior diferença | A data exata da troca de estratégia é o dado mais nítido; a meta não a desloca nem oscila entre dias próximos |
| Tratamento do degrau na regressão | `y ~ a + b·t + Σδ_k·1[t ≥ e_k]`, com as pesagens dos `EVENT_TRANSITION_DAYS` (5) dias a partir do evento fora do ajuste | Cortar o segmento no evento, como o `level_shift` do outlier | O corte joga fora a inclinação anterior ao evento; o degrau com δ estimado preserva a inclinação com menos dados |
| Mínimo de pesagens para estimar δ | ≥ `EVENT_MIN_READINGS_EACH_SIDE` (3) pesagens usadas de cada lado; entre eventos mantidos consecutivos, o lado de antes conta só desde o último mantido | Estimar δ sempre | Com 1 ou 2 pesagens de um lado, o δ oscila demais em dados de desenvolvimento; sem o mínimo, o evento fica sem δ e marcado como não estimável |
| Sem eventos | Caminho idêntico ao da v3 (`_ols_fit`, sem alteração) | Reescrever a regressão | Preserva os 9 cenários antigos do replay e o comportamento de quem não tem evento |
| Carga dos dados | Planos por `load_published_plans` (via `_load_plan_strategies`, `FOR SHARE`) e metas por dia na consulta que já lia a TMB gravada (`load_shadow_rows`) | Tabela nova ou migração | Sem migração; um SELECT a mais de planos por carga, que o serviço já sabe ler |
| Versão | `ALGORITHM_VERSION = "adaptive-v4"`; `ENGINE_VERSION` (`nutrition-v8`) intacto | Subir `ENGINE_VERSION` | Mesma razão do ADR 0042 (a): o estimador está em sombra e planos sem o bloco adaptativo não mudam |
| Constantes | Todas "desenho", sem calibração com dados reais | Calibrar antes de entregar | Não há histórico real de usuário disponível para calibrar; ficam marcadas para revisão |

## Decisão

Do Tech Lead (decisões reversíveis, 2026-11-29):

- **(a) Evento.** Um evento do plano é (i) troca de estratégia do plano vigente (`EVENT_KIND_STRATEGY` = `strategy_change`), ou (ii) mudança da meta média materializada de 7 dias ≥ `EVENT_TARGET_CHANGE_KCAL` = 300 kcal (`EVENT_KIND_TARGET` = `target_change`). Dia sem estratégia conhecida (`None`) não conta como troca e não apaga a última conhecida.
- **(b) Âncora e troca de plano.** Numa sequência de dias acima do limiar de mudança de meta, o evento cai no dia de maior abs(diferença) (`detect_plan_events`). Só entram na detecção de meta os dias em que as 14 metas (7 antes e 7 depois) estão gravadas. Além disso, a mudança de meta só vale se houver troca do plano vigente (`plan_id` diferente do último conhecido) no bloco de 7 dias que começa na âncora ou no bloco de 7 dias que a antecede. Sem `plan_id`, nenhuma mudança de meta é evento.
- **(b2) Trecho truncado à esquerda.** `target_change` é descartado quando o trecho acima do limiar começa no primeiro dia avaliável da sequência: o degrau de meta provavelmente já saiu do histórico, e a âncora geraria um evento espúrio.
- **(c) Sem realimentação.** A meta do próprio dia não entra na detecção de hoje (`_advance`). Uma meta que depende deste estimador não pode disparar o evento que a altera.
- **(d) Fusão.** A troca de estratégia tem prioridade: mudança de meta a menos de `EVENT_MIN_SPACING_DAYS` = 7 dias dela (antes ou depois) é descartada, na data exata da troca. Entre os demais, evento a menos de 7 dias do último mantido se funde nele; o primeiro prevalece.
- **(e) Latência.** Uma mudança de meta só é detectada depois de 7 dias da nova meta, então a latência é de até 7 dias. A troca de estratégia é detectada no próprio dia.
- **(f) Degrau na regressão do peso.** Com eventos na janela, `weight_trend.assess_window` ajusta `y ~ a + b·t + Σδ_k·1[t ≥ e_k]`. As pesagens dos `EVENT_TRANSITION_DAYS` = 5 dias a partir de cada evento saem do ajuste. O erro-padrão é o do coeficiente `b`.
- **(g) Mínimo para δ.** Um δ só é estimado com pelo menos `EVENT_MIN_READINGS_EACH_SIDE` = 3 pesagens usadas de cada lado do evento. Do lado de antes, a contagem começa no último evento mantido (as pesagens da transição dele já saíram). Do lado de depois, contam as pesagens a partir do evento. Evento sem δ leva a flag `weight_event_step_unestimable` e a transição continua excluída. Se o δ falta por pesagens insuficientes DEPOIS do evento (< `EVENT_MIN_READINGS_EACH_SIDE`), todas as pesagens a partir do evento saem do ajuste até haver 3: isso evita que 1 a 2 pesagens já no novo patamar enviesem a inclinação no fim da janela. Se falta ANTES, só a flag é mantida. Evento com δ estimado leva `weight_event_step`.
- **(h) Sem eventos, idêntico à v3.** Sem evento na janela, a regressão é a da v3 (`_ols_fit`).
- **(i) Carga.** O serviço monta `DayInput.strategy` (estratégia do plano vigente no dia), `DayInput.kcal_target` (meta gravada do dia) e `DayInput.plan_id` (plano vigente no dia; `WindowDay.plan_id` recebe o mesmo valor). Ele não detecta evento: a detecção é do dono (`adaptive_energy.detect_plan_events`).
- **(j) Versão.** `ALGORITHM_VERSION = "adaptive-v4"`. `ENGINE_VERSION` continua `nutrition-v8`. As metas adaptativas não congeladas mudam de hash, porque a base muda nos dias com evento; nenhum plano publicado usa `adaptive_balance` (medição de 28/11, ver `FONTES_DA_VERDADE.md` §108).
- **(k) P3 do L92.** Quando o segmento de peso começa num degrau de patamar (`segment_start > 0`), ainda não há EP (menos de `SLOPE_SE_MIN_READINGS` = 5 pesagens no segmento), e o `mix_weight` fica parado no valor do dia anterior. A falta de EP não é evidência ruim, então a qualidade não deve puxar a mistura para a fórmula. *Nota (ADR 0076, `adaptive-v5.1`): a mistura foi revista; este item (k) continua valendo como bloqueio de suspensão, e a regra geral da mistura é a da ADR 0076.*
- **(l) Campos novos na saída.** `plan_events` (dia e `kind`) e `event_steps_kg` (dia e degrau estimado, ou `None`), aditivos ao payload da v3.
- **(m) Carga e travas.** `load_shadow_rows` lê os planos com `load_published_plans` (`FOR SHARE`, `nutrition_targets_service.py`), uma consulta a mais por carga, somada às que já existiam. Não há inversão de trava: publicação e aceite do check-in travam o plano vigente com `FOR UPDATE` antes de qualquer leitura `FOR SHARE` (`nutrition_checkins.py`, linhas 519 a 520), e o cálculo de metas já lia os planos com `FOR SHARE` (`nutrition_targets_service.py`, linhas 117 a 132). Os caminhos de leitura não pedem `FOR UPDATE` depois.

Constantes ("desenho", não calibradas): `EVENT_TARGET_WINDOW_DAYS` = 7, `EVENT_TARGET_CHANGE_KCAL` = 300, `EVENT_MIN_SPACING_DAYS` = 7, `EVENT_TRANSITION_DAYS` = 5 (`adaptive_energy.py`); `EVENT_MIN_READINGS_EACH_SIDE` = 3 (`weight_trend.py`).

## Trade-offs

- **Ganha:** o caso de +2 kg com troca de plano (`6b com evento`) recupera o gasto real; o degrau não é mais procurado nos pesos, então não há falso degrau automático.
- **Paga:** a correção depende de o plano registrar a mudança. Mudança de meta só é detectada até 7 dias depois. Refeed, diet break, carboidrato extra e qualquer troca de fase sem registro continuam lidos como inclinação.
- **Paga:** a inclinação é comum antes e depois do evento (ver Limitações).
- **Ganha:** sem migração e sem tabela nova. **Paga:** um SELECT de planos a mais por carga do histórico, e a detecção roda a cada dia do replay sobre o buffer da janela mais os 7 dias de lookback (uma varredura curta por dia). Custo de tempo não medido.
- **Paga:** a regressão com degraus depende de poucas pesagens de cada lado; com a restrição de 3 pesagens, o δ pode ficar sem estimativa e a inclinação segue com a transição excluída.

## Consequências

**Código e mapa.** Os arquivos de código são `api/app/domain/nutrition/adaptive_energy.py`, `api/app/domain/nutrition/weight_trend.py` e `api/app/nutrition_energy_service.py`. O mapa dos motores (`docs/motores/FONTES_DA_VERDADE.md`, §94, bloco "Lote L93a") registra o dono de cada constante e a limitação da inclinação comum.

**Impacto em produção.** Medido por replay sintético (`api/tests/unit/test_nutrition_adaptive_v3_replay.py`, gasto verdadeiro de 2600 kcal, média dos últimos 21 dias de estado):
- Cenário 6b com evento (+2 kg e troca de plano no mesmo dia): observado 2513 kcal (−3,3% contra o real), base 2500, qualidade 0,98. Sem evento, o mesmo degrau dá 2152 (ver ADR 0042).
- Cenário 9 (troca cutting → manutenção, meta de +500 kcal, inclinação zerada, água de +1,5 kg nos dias da transição): observado 2518 kcal (−3,2%), base 2496, qualidade 0,83. A base varia no máximo 75 kcal por dia (asserção do teste).
- Os 9 cenários antigos têm os mesmos valores do L92 (asserção com tolerância de 2% no teste), porque não têm evento.
- Dados reais (qualitativo): no DEV, com cópia de produção e só leitura, a medição foi refeita após a regra de `plan_id`, com o mesmo resultado qualitativo: um evento de mudança de meta, que coincide com troca de plano, e base estável. Sem números publicados por privacidade.
- Produção: nenhum plano publicado usa `adaptive_balance`, então nenhuma meta publicada muda. Muda só o bloco de sombra (painel e diário). Sem migração e sem escrita. Custo de carga: +1 SELECT de planos por carga.
- Não medido: telas em navegador e custo de tempo da detecção.

**Limitações.**
- δ instável com poucas pesagens dos dois lados. O efeito na base é limitado pela suavização (`EXPENDITURE_ALPHA` e `EXPENDITURE_MAX_STEP_KCAL`), mas não foi medido em dados reais.
- **Inclinação comum antes e depois do evento.** O δ corrige o nível, mas a inclinação é uma só para o segmento inteiro. Uma troca de fase que muda a inclinação real (por exemplo, cutting para manutenção) não é separada. O replay do cenário 9 (troca de plano com meta +500 kcal) dá observado 3,2% abaixo do real; esta versão não corrige esse efeito.
- Refeed e diet break ainda não geram evento. Ficam para a próxima execução (L93c); até lá lidos como inclinação.
- Cobertura de testes dos eventos. Motor (`api/tests/unit/test_nutrition_adaptive_energy.py`): `test_degrau_de_2kg_com_evento_recupera_o_gasto_real` e os testes de evento de meta (`test_mudanca_de_meta_so_vale_com_troca_de_plano`, `test_troca_de_estrategia_prevalece_sobre_meta_proxima_em_todos_os_dias` e `test_degrau_de_meta_truncado_na_borda_esquerda_nao_vira_evento`). Replay (`api/tests/unit/test_nutrition_adaptive_v3_replay.py`): `test_6b_com_evento_recupera_o_gasto_real` e `test_troca_cutting_manutencao_trata_a_transicao`. Serviço (`api/tests/unit/test_nutrition_energy_service.py`): `test_troca_de_estrategia_registra_o_evento_e_o_observado_nao_cai_bruscamente`, `test_meta_que_deriva_no_mesmo_plano_nao_e_evento`, `test_load_shadow_rows_mapeia_kcal_target_do_sql` e `test_load_shadow_rows_entrega_meta_e_estrategia_de_cada_plano` (planos por `plan_id`).
- **Descarte do trecho truncado (b2).** Ele também tira um evento real cerca de 2 dias antes de ele sair da janela de 42; nesses dias o degrau volta a entrar como inclinação. Efeito pequeno.
- Sem histerese entre as janelas de 28 e 42 dias (ADR 0042).
- Constantes sem calibração.
- O teste `test_limitacao_degrau_persistente_lido_como_inclinacao` continua válido: o cenário 6b não tem evento. O caso com evento está em `test_6b_com_evento_recupera_o_gasto_real`.

**Próximos lotes.** L93c: refeed e diet break como eventos de plano. L93d: revisão semanal reconciliada, que é o lote em que `adaptive_tdee.py` passa a consumir a v3 (ADR 0042, item d). L94 a L96 seguem o plano da ADR 0042.

## Status

Aceita em 2026-11-29. Código na branch `feat/adaptativo-eventos-l93a`, ainda não promovido a produção. Sem dados pessoais de usuário real neste documento.
