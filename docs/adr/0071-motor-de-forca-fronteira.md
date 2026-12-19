# ADR 0071: motor de força, fronteira e armazenamento (entregas 1 a 4)

- **Status**: Proposta, 2026-12-13; entrega 4 (geração e Modo Treino) registrada em 2026-12-15.
- **Data**: 2026-12-13
- **Relaciona-se a**: issue #508; ADR 0069 (parâmetros por opção, formato de herança); ADR 0070 (rotação por ciclo); M97 / §66 de `docs/motores/FONTES_DA_VERDADE.md` (`training_goal`, objetivo hipertrofia ou força); dono novo `api/app/domain/strength/` (`__init__.py` para o vocabulário do motor, `set_plan_allowed` e a regra de Modelo com motor padrão, e `stale_client_blocked`; `set_plan.py` para o plano por série; `generation.py` e `live.py` na entrega 4); guarda `motor_forca_vocabulario` (`api/tests/unit/test_guarda_fontes_da_verdade.py`); `plan_generation_core._dispatch_plan_generation` (`api/app/plan_generation_core.py`); `workout_plan_templates._validate_set_plan_engine` e `_reject_stale_client` (`api/app/workout_plan_templates.py`); migração 138 (`api/db/migrations/138_motor_forca_fronteira.py`) e migração 140 (`api/db/migrations/140_ficha_set_plan.py`); golden `api/tests/unit/test_golden_hipertrofia_508.py`.

## Contexto

- O app tem um motor de hipertrofia (Modo A, Modo B, progressão, escada, dose e snapshots). O objetivo `training_goal=strength` do M97 (§66) já existe, mas só carimba o objetivo e separa a progressão por objetivo; ele não cria prescrição de força própria.
- O usuário pediu um motor de força com prescrição própria: plano por série, carga em % de âncora ou de e1RM, ou em kg, tempo e Modo Treino. O motor de força vale para o Modelo inteiro, não para cada ficha.
- Os dois conceitos são diferentes: o objetivo de treino (M97) é do Modelo com override por item; o motor é a regra de como o Modelo é prescrito. Misturar os dois nomes na mesma coluna confunde quem lê o código e o banco.
- Em produção, em 13/12/2026 (só leitura), há 0 Modelos, 0 itens e 0 linhas de ficha com `training_goal = 'strength'`. Por isso o modo força do M97 pode conviver com o motor novo sem migrar dados.
- O motor novo tem de nascer sem tocar nos motores atuais: progressão, escada, dose, Modo B, `freeze_mode_b`, `prescription` e os snapshots das fichas.
- O repositório tem `vars.RUN_DB_MIGRATIONS=false`, então o deploy de produção não roda migração. A 138 precisa ser aplicada antes do backend, como foi a 137.

## Alternativas consideradas

| Opção | Decisão | Motivo |
|---|---|---|
| Reaproveitar `training_goal=strength` como motor | Recusada | Dois conceitos na mesma coluna: objetivo (M97) e regra de prescrição. Quem já usa o objetivo ganharia um motor sem ter pedido |
| Aposentar o M97 agora | Recusada (decisão do usuário) | Os dois convivem. O modo força atual fica intocado; a aposentadoria fica para depois, com dados já medidos |
| Flag booleana `strength_engine` | Recusada | Não cabe um terceiro motor sem nova coluna. Um vocabulário fechado (`standard`, `strength_v1`) cresce sem migração de forma |
| Tabela própria de séries | Recusada | `alternatives_json` (ADR 0069) já mostrou que o campo JSON cabe, sem join nem migração de dados; o plano por série é lido sempre junto do item |
| Cluster (técnica por série) na v1 | Recusada (decisão do usuário); substituída pela [ADR 0081](0081-cluster-e-ondas-motor-de-forca.md) | O contrato "técnica por série" da #507 não existe; o cluster entrou na #508 E6 como campo da série do `set_plan`, fora do e1RM e do recorde (ADR 0081) |
| Motor de força como segundo caminho dentro de `mode_b` | Recusada | Entraria no motor de hipertrofia e no `freeze_mode_b`; a regra é não tocar esses motores |

## Decisão

1. **Fronteira.** O motor de força compartilha com o motor padrão: o catálogo de exercícios, as versões do Modelo, o registro bruto de execução e o teto de segurança e de recuperação. Ele nunca toca progressão, escada, dose nem snapshots do motor atual.
2. **Convivência com `training_goal=strength` (M97).** O modo força atual fica intocado. Os dois conceitos são independentes: um Modelo com `training_engine = 'strength_v1'` pode ter objetivo `hypertrophy`, e o inverso também.
3. **`training_engine` por Modelo.**
   - Vocabulário próprio do dono `api/app/domain/strength/__init__.py`: `standard` (`ENGINE_STANDARD`, default) e `strength_v1` (`ENGINE_STRENGTH_V1`), reunidos em `TRAINING_ENGINES`. O nome `training_engine` não é `training_goal`, para não confundir os conceitos.
   - Migração 138 aditiva e idempotente, com `down`: coluna `training_engine` com default `standard`. O ENUM vai com valores em minúsculas (`ENGINE_DDL`). `plan()` compara o tipo em minúsculas e não executa nada se a coluna já estiver correta (reexecução = 0 statements).
   - PUT sem o campo preserva o valor atual. Valor inválido dá 422 (`optional_engine_value`).
   - Entra na forma canônica da versão só quando difere do padrão, para que Modelos `standard` mantenham a forma canônica de antes.
   - Duplicar o Modelo copia o valor.
   - Leitura tolerante (`engine_value`): ausente ou desconhecido vira `standard`.
4. **Contrato do `set_plan_json`** (por item do Modelo, dono `api/app/domain/strength/set_plan.py`):
   - cada série tem `type` (`warmup`, `top_set`, `back_off`, `pyramid`, e `work` desde a entrega 3, tipo neutro de série igual), carga relativa (`load_pct` com `load_basis` `anchor` ou `e1rm`) **ou** `load_kg`, nunca as duas;
   - reps (`reps_min`, `reps_max`), e opcionais `rpe`, `rest_seconds`, `tempo` e `note`;
   - RPE: a escala vem do dono existente, `training_history.rpe_target_scale()` (de 1 a 10, passo de 0,5), consumida e não redeclarada;
   - descanso: o teto e o piso vêm de `api/app/domain/prescription_limits.py` (`REST_SECONDS_FIELD_MAX` 600 s, `REST_SECONDS_FIELD_MIN` 1 s), importados no topo por este módulo e por `models.py` (entrega 2: sem import tardio);
   - limites nomeados no módulo (`MAX_SETS = 12`, `LOAD_PCT_MIN/MAX`, `LOAD_KG_MAX`, `REPS_MIN/MAX`, `REST_SECONDS_MIN`, `TEMPO_MAX_LEN`, `NOTE_MAX_LEN`);
   - aceito **só** com `strength_v1`. A regra é `set_plan_allowed(engine)` em `api/app/domain/strength/__init__.py`, consumida por `workout_plan_templates._validate_set_plan_engine`; com motor padrão, 422. Chamada no POST (`create_template`) e no PUT; no PUT `/draft` (`save_template_draft`) só a partir da entrega 2. Correção de texto: a entrega 1 e o mapa diziam que a regra já valia no `/draft`, mas o código não chamava a validação ali (ver "Entrega 2");
   - a forma canônica (`normalize_set_plan`) traz só as chaves preenchidas, em ordem fixa (`FIELDS`), e é gravada à parte da forma canônica do item.
5. **Cliente antigo bloqueado.** PUT e PUT `/draft` de um Modelo `strength_v1` sem `training_engine` no payload devolvem 409 com `STALE_CLIENT_MESSAGE`. O motivo: o PUT substitui o Modelo inteiro, e um PWA antigo, que não ecoa o campo, apagaria o `set_plan_json` em silêncio. Donos: `stale_client_blocked(stored_engine, echoed)` e `STALE_CLIENT_MESSAGE`, em `api/app/domain/strength/__init__.py`; a rota só chama `_reject_stale_client` (`workout_plan_templates.py`). O cliente novo sempre ecoa o campo. Modelo `standard` não é bloqueado.
6. **Frontend sem regra.** O frontend só ecoa `training_engine`, tipado como `string` (`frontend/src/lib/workout-plan-templates-types.ts`, enviado por `WorkoutPlanTemplateBuilderClient.tsx`). Não há literal do vocabulário nem regra de motor na tela.
7. **Geração (substitui o meio-estado da decisão 7 original).** Desde a entrega 4, gerar ficha de um Modelo `strength_v1` só é aceito com `volume_mode = equipment_series` (Modo B, que monta o item de força via `generation.build_strength_item`). Modo A e o caminho legado dão 422 com `STRENGTH_ENGINE_NEEDS_EQUIPMENT_SERIES_MESSAGE`, pela guarda única em `plan_generation_core._dispatch_plan_generation`, antes dos ramos, então cobre os dois. O 422 `STRENGTH_ENGINE_NOT_READY_MESSAGE` (todo Modelo de força até a entrega 4) saiu do código. Ver "Entrega 4".
8. **Prova do motor atual inalterado.**
   - Golden `api/tests/unit/test_golden_hipertrofia_508.py`, gravado na base intacta, cobrindo payload, forma canônica e rascunho do Modo B;
   - paridade M97 verde (guarda `objetivo_treino_literal` e `objetivo_treino_filtro_sql` com allowlist vazia);
   - o diff da entrega 1 não toca `mode_b`, `freeze_mode_b`, `prescription` nem os donos de progressão (`progression_engine`, `training_goal`, escada e dose). Essa afirmação vale só para a entrega 1: a entrega 4 altera `mode_b.py` (ver "Entrega 4").
9. **Guarda** `motor_forca_vocabulario` (`api/tests/unit/test_guarda_fontes_da_verdade.py`): pega o literal `strength_v1` em qualquer lugar fora do dono, e `standard` só junto de um nome com `engine`. Allowlist nasce vazia. Descrita no mapa, §3.10.
10. **Fatiamento revisto.**
    - Entrega 1: fronteira e armazenamento (esta ADR, migração 138, vocabulário, `set_plan` com formato e limites, guarda e golden).
    - Entrega 2: domínio do motor (plano, âncora, kg a partir de % e RPE, tempo).
    - Entrega 3: editor do modo força (seção "Entrega 3" abaixo).
    - Entrega 4: geração e Modo Treino desktop, com a cópia para a ficha e o snapshot (seção "Entrega 4"). Retira o meio-estado: a geração vale para o Modo B, e Modo A e legado seguem com 422 e mensagem própria. Back-off recalculado ao vivo sobre a carga executada na âncora. Sem histórico de força, a carga em % do e1RM usa o e1RM do histórico do motor padrão; sem e1RM, a carga fica `None` e o usuário digita. Teto de RPE, teto de carga do par e dor entram no plano desta entrega (ver "Segurança no plano").
    - Entrega 5: progressão própria.
    - Decisões do usuário de 14/12/2026 que mudaram esta ordem e os itens acima: E3 é o editor, E4 é geração e Modo Treino desktop, E5 é progressão.
    - O Cluster sai da v1, por decisão do usuário.

## Trade-offs

- **Ganha**: o motor novo não mexe em nenhum motor de hipertrofia; o Modelo `standard` continua idêntico; a migração não reescreve dados; o vocabulário de motor e o de objetivo ficam separados e com guardas próprias.
- **Paga**: dois conceitos parecidos (objetivo e motor) convivem até a aposentadoria do M97, e o time precisa lembrar qual é qual. A guarda de vocabulário e o nome da coluna são a defesa contra a confusão. Até a entrega 4, o modo força não gera nada: um Modelo `strength_v1` existe, mas não tem ficha. Há uma pré-condição de deploy: a 138 antes do backend, que o repositório não automatiza (`RUN_DB_MIGRATIONS=false`).
- O `set_plan_json` é JSON livre no banco: a validação em `set_plan.py` é o único controle, e tem de rodar em toda gravação do item.

## Consequências

- **Impacto em produção** (medido em 13/12/2026, só leitura de produção): 0 Modelos, 0 itens e 0 linhas de ficha com `training_goal = 'strength'`. A migração 138 é aditiva (coluna com default `standard`); nenhum Modelo existente muda, porque todos ficam `standard`. Nenhuma geração muda: o único caminho novo é o 422 do `strength_v1`, que nenhum Modelo tem hoje. Essa leitura não cobre a execução da migração: a 138 altera o schema de produção, e por isso entra na promoção abaixo.
- **Promoção (ordem obrigatória; o PR da entrega 1 leva o rótulo `ci-completo`, por causa da migração 138)**:
  1. Rodar a migração 138 antes do backend. O repositório tem `vars.RUN_DB_MIGRATIONS=false`, então o deploy de produção não a aplica. Ela sai pelo `db-migrations.yml`, como foi a 137.
  2. Conferir as 3 colunas com `action=status` do `db-migrations.yml` ou com leitura de `information_schema.COLUMNS` (só SELECT, permitido pela regra de leitura de produção):
     - `workout_plan_templates.training_engine` e `workout_plan_template_versions.training_engine`: `enum('standard','strength_v1')`, `NOT NULL`, default `standard`;
     - `workout_plan_template_slot_items.set_plan_json`: `json`, `NULL`.
  3. Só então subir o deploy do backend. Sem a 138, os SELECTs que leem `training_engine` dão 500 para todos os Modelos.
  4. Smoke depois da promoção, logado: GET e PUT de um Modelo `standard`.
  - A promoção da entrega 4 segue outra regra (ver "Entrega 4"): a 140 sobe pelo `RUN_DB_MIGRATIONS=true`.
- **Rollback**:
  - O `down` da 138 (`DROP COLUMN` das 3 colunas) é seguro só antes de existir algum Modelo `strength_v1`. Depois disso, ele perde dados: o motor de cada Modelo `strength_v1` e todo `set_plan_json`.
  - Reverter só o backend não exige o `down`: o código antigo não referencia as colunas novas.
- Ficha gerada, versão e duplicação de Modelo `standard` seguem como antes; a forma canônica não ganha chave nova para eles.
- A aposentadoria do M97 não entra nesta entrega.

## Entrega 2: domínio do motor de força

Donos: `api/app/domain/strength/prescription.py` (carga, âncora e tempo do plano por série; Python puro, só consome os donos listados abaixo) e `api/app/domain/prescription_limits.py` (teto e piso do descanso). Testes: `api/tests/unit/test_motor_forca_dominio_508.py`. Nada chama `prescription.py` ainda: o consumo começa na entrega 3.

**Bases de carga e ordem de prioridade (`resolve_set_loads`).**
- Série âncora: 1) `anchor_kg` recebido, sem arredondar, mesmo que a série tenha `load_kg`; 2) `load_kg` da própria série, absoluto; 3) `load_pct` sobre o e1RM (`load_basis = e1rm`), arredondado; 4) RPE × `reps_max` pelo e1RM, arredondado; 5) sem nenhuma referência, `None`. Um `load_pct` com `load_basis = anchor` sem `anchor_kg` dá `None`.
- Demais séries: 1) `load_kg`, absoluto, sem arredondar; 2) `load_pct` sobre a âncora (`load_basis = anchor`) ou sobre o e1RM (`e1rm`), arredondado; 3) RPE × `reps_max` pelo e1RM, arredondado; 4) sem referência, `None`.
- Arredondamento: `progression_engine.round_to_equipment_step` com o `step_kg` do `LoadIncrement` que o chamador resolve. Só % e RPE são arredondados; `load_kg` é valor digitado e passa como está.
- Ramo RPE × `reps_max`: com a forma canônica de `set_plan.normalize_set_plan`, toda série traz `load_kg` ou `load_pct`, então esse ramo não é alcançado pela entrada validada. Fica como defesa e é candidato a remoção na entrega 3.

**Regra da âncora (`anchor_index`).** A primeira `top_set`. Sem ela, numa pirâmide, a série de maior carga (`load_kg`, senão `load_pct`), com empate na primeira. Sem `top_set` nem pirâmide, não há âncora. `warmup` e `back_off` nunca são âncora.

**Tempo (`estimate_set_plan_seconds`).** Por série: `periodization/time_estimate.reps_execution_seconds(reps_max, peak_contraction_seconds)` mais `rest_seconds`; sem descanso, `REST_WHEN_UNDEFINED_SECONDS`, o mesmo padrão da estimativa do Modelo.

**Donos consumidos (nenhuma fórmula nova):** `domain/e1rm.py` (`epley_multiplier`, `rir_from_rpe`); `domain/progression_engine.py` (`LoadIncrement`, `round_to_equipment_step`); `periodization/time_estimate.py` (`reps_execution_seconds`, `REST_WHEN_UNDEFINED_SECONDS`); `domain/strength/set_plan.py` (tipos e bases de carga); `domain/prescription_limits.py` (descanso).

**Pendências P2 e P3 da revisão da entrega 1, resolvidas.** A lista da revisão não está no repositório; os itens abaixo são o que foi resolvido, pelo conteúdo:
- o teto e o piso do descanso têm um dono só, `domain/prescription_limits.py`, importado no topo por `models.py` e `set_plan.py`;
- o piso do descanso do plano por série passou de 0 para 1 s (`REST_SECONDS_MIN` = `REST_SECONDS_FIELD_MIN`);
- `save_template_draft` chama `_validate_set_plan_engine` (`workout_plan_templates.py`): o `/draft` passa a validar o plano por série;
- o editor hidrata o motor do GET quando o rascunho não traz o campo (`frontend/src/app/(app)/modelos-treino/[id]/WorkoutPlanTemplateBuilderClient.tsx`: `source.training_engine ?? detail.training_engine`).

**Correção da entrega 1.** A entrega 1 (mapa §3.10, linha de `set_plan_allowed`) dizia que a validação valia no PUT e no `/draft`, mas o `save_template_draft` da entrega 1 não a chamava. A entrega 2 acrescenta a chamada. A decisão 4 acima passa a listar as rotas.

**Limites conhecidos:**
- A cadência (`tempo`) não entra no tempo: é texto livre, sem regra no dono do tempo.
- O arredondamento usa `step_kg`, que é igual para composto e isolador. Não há passo por tipo de exercício.
- Numa pirâmide que mistura `load_kg` e `load_pct`, a âncora compara as duas escalas (kg contra %), o que não é comparação real. É limite da v1; revisar na entrega 3.
- O ramo RPE × `reps_max` não é alcançado pela forma canônica (ver acima).

**Impacto em produção** (por leitura do código e do briefing; não medido nesta entrega): nenhum consumidor ainda e nenhuma mudança de comportamento para Modelo `standard`. Duas mudanças visíveis: um `set_plan` com `rest_seconds` 0 é recusado (o piso passou de 0 para 1), e o `/draft` de Modelo `standard` com `set_plan` dá 422. Em produção não há Modelo `strength_v1`: a coluna `training_engine` só existe depois da migração 138, que a promoção ainda não aplicou.

## Entrega 3: editor do modo força

Decisões do usuário de 14/12/2026, registradas na issue #508:
- **Seletor de motor** nas configurações do Modelo (`TrainingEngineSelect.tsx`, rótulos do dono). Sair de Força para Padrão pede confirmação ("Trocar o motor do Modelo?") e, ao confirmar, tira o `set_plan` de todos os itens (`withoutSetPlans`); só vale depois de salvar. Ir de Padrão para Força não pede confirmação.
- **Estruturas** (dono `api/app/domain/strength/structures.py`, `STRUCTURES`; a tela só copia as linhas):
  - Séries iguais: 5×5 a 80% do e1RM, RPE 8, 180 s, tipo `work`;
  - Top + back-off: top 1×3 a RPE 8, mais 3×5 a 85% da âncora, 180 s. A top set é a própria âncora (`load_pct` 100, base `anchor`), porque a forma canônica exige carga em toda série;
  - Pirâmide: 70/75/80/85/90% do e1RM com 8/6/5/3/2 reps, 150 s;
  - sem aquecimento.
  - O tipo `work` ("Trabalho") entra em `set_plan.py` (`TYPE_WORK`, `SET_TYPES`), para a série igual não usar `top_set` nem `back_off`.
- **Campos de item derivados** (`derive_item_fields`, `set_plan.py`), aplicados em `models.py` (`_rpe_target_resolved`) quando há `set_plan`. Sobrescrevem `sets_count` (só séries de trabalho), `reps_target` (faixa do plano), `rpe_target` (rampa por `compose_rpe_target`, só se toda série de trabalho tem RPE) e `rest_seconds` (o primeiro não nulo entre as séries de trabalho; `None` se nenhuma tem), e zeram `rpe_targets_by_set`. Nenhuma conta é feita no frontend.
- **Rótulos**: `ENGINE_LABELS` em `strength/__init__.py`; `SET_TYPE_LABELS` e `LOAD_BASIS_LABELS` em `set_plan.py`.
- **Espelho**: seção `strength_editor` de `frontend/src/lib/motor-constants.generated.json` (motores, tipos, bases, limites, estruturas e defaults da linha nova: `strength_engine`, `warmup_template`, `new_set_template`, `default_load_pct_by_basis`), gerada por `structures.export_for_frontend` e conferida por `test_m76_lote1b_espelhos_fe.py`. `frontend/src/lib/strength-set-plan.ts` só consome: o motor de força é o segundo item do catálogo (`ENGINE_OPTIONS[1]`), sem literal.
- **Interface**: `StrengthSetPlanTable.tsx` no bloco "Séries válidas" do editor avançado (só desktop); `ItemEditForm.tsx` mostra o "Plano por série" só leitura para item de força, no lugar de Prescrição e Intensidade; `WorkoutPlanTemplateBuilderClient.tsx` liga o seletor e a troca.

- **Validação e defaults.** `LOAD_KG_MIN` = 0,5 kg (`set_plan.py`) é validado em `normalize_set_plan`. Mudança de semântica: antes a carga absoluta exigia só `> 0`; agora 0 e valores abaixo de 0,5 são recusados. O aquecimento padrão (`WARMUP_TEMPLATE` em `structures.py`: 50% do e1RM, 8 reps, 60 s, sem RPE) é decisão do Tech Lead, revisável pelo usuário. A linha nova do editor copia `new_set_template` (primeira série de "Séries iguais") e a troca de base usa `default_load_pct_by_basis` (e1RM 80, âncora 100).

**Limites da v1:**
- os cards do mobile (`EquipmentSeriesItemCard.tsx`, `PercentBudgetItemCard.tsx`) mostram os campos de item já derivados (séries, reps, RPE, descanso), não a tabela por série;
- Modelo de força com `volume_mode` `percent_budget` não abre o editor avançado (`advancedEditorModel.ts`, `canOpenAdvanced`); o plano por série só é editável em `equipment_series`;
- o 422 do meio-estado da geração (`STRENGTH_ENGINE_NOT_READY_MESSAGE`) continua até a entrega 4;
- os P3 da revisão da entrega 2 seguem abertos; a lista não está no repositório.

**Impacto em produção** (14/12/2026, por leitura do código; não medido): nenhum Modelo `standard` muda, e nenhuma geração muda. Só um Modelo `strength_v1` passa a gravar `set_plan`, e a validação de `load_kg` passa a recusar valores abaixo de 0,5 kg; em produção não há Modelo `strength_v1` (medição de 13/12, na seção Consequências). Não verificado nesta entrega: execução de testes e da guarda, e a tela no navegador.

## Entrega 4: geração e Modo Treino

Decisões do usuário de 15/12/2026, registradas na issue #508:
- **Tela única do Modo Treino**, para celular e desktop.
- **Tipo da série registrada**: `top_set`, `work` e `pyramid` viram `working`; `back_off` vira `backoff`; `warmup` continua `warmup` (`generation.LOGGED_SET_TYPES`, dono `generation.logged_set_type`).
- **Recuperação baixa** (`generation.cut_set_plan_for_recovery`): corta séries de trabalho do fim, sem tocar no aquecimento nem na âncora, e deixa no mínimo 1 série de trabalho.

Decisões de 14/12 que continuam valendo:
- **Back-off recalculado ao vivo** sobre a carga executada na âncora (`live.next_planned_set`).
- **Sem histórico**, a carga em % do e1RM usa o e1RM do histórico do motor padrão (`current_e1rm_by_pair`, todos os objetivos). Sem e1RM, a carga fica `None` e o usuário digita.

Decisões do Tech Lead:
- **Migração 140** (`api/db/migrations/140_ficha_set_plan.py`), aditiva: `workout_plan_exercises.set_plan_json` `JSON NULL`, sem backfill, sem FK. `NULL` = ficha sem plano por série (toda ficha antiga e a de motor padrão).
- **Geração só para Modelos com `volume_mode = equipment_series`** (Modo B). Modo A e o caminho legado seguem com 422, agora com `STRENGTH_ENGINE_NEEDS_EQUIPMENT_SERIES_MESSAGE` (`plan_generation_core._dispatch_plan_generation`). Isso substitui o meio-estado da decisão 7 original.

Donos novos:
- `api/app/domain/strength/generation.py`: `logged_set_type`, `cut_set_plan_for_recovery`, `cap_rpe`, `cap_set_plan_rpe` (corte do RPE e `safety_clamps`), `build_strength_item` (item de ficha: `set_plan` cortado, campos de `derive_item_fields`, `load_target_kg` da âncora, `series` e `safety_clamps`), `work_sets_count`, `ENGINE_VERSION` (`strength_v1.1`, gravada em `workout_plan_exercises.engine_version` do snapshot de força). Chamado por `generation/mode_b.py` (ramo `is_strength`, em `generate_plan_draft_from_equipment_template`) e `services.py` (`_strength_rows_snapshots`).
- `api/app/domain/strength/live.py`: `next_planned_set`, `next_set_load_from_plan` (o `NextSetLoad` do Modo Treino, com `PlannedNextSetLoad.plan_index`), `recorded_through`, `planned_rpe_for_set`, `plan_position` (sobre `_align`, a única contagem de posição), `read_plan`. Consome de `next_set_load.py` a dor (`pain_next_set_load`) e a direção (`derived_direction`); `live.py` não define mais `_PAIN_ONLY`. Consumidos só por `workout_sessions.py`.

**Segurança no plano (decisão 1 da entrega 4, 15/12/2026).**
- O RPE do plano é cortado pelo teto de segurança efetivo (`effective_rpe_ceiling`) com `cap_rpe`, que usa `progression_engine.set_effort_target` (o menor entre teto e RPE). Na ficha, o corte fica em `safety_clamps` da geração (`cap_set_plan_rpe`, somado em `mode_b.py`). Na sessão, `planned_rpe_for_set` e `next_set_load_from_plan` devolvem o RPE já cortado, mas não gravam `safety_clamps`.
- A carga da série, congelada ou recalculada ao vivo, respeita o teto de carga do par (`cap_load_to_ceiling`, em `next_planned_set` e em `build_strength_item`).
- **Dor (rodada 2, dono `api/app/domain/next_set_load.py`).** `pain_next_set_load(facts)` devolve só a regra de dor de `DEFAULT_RULESET` (o `_PAIN_ONLY` privado do dono, `replace(DEFAULT_RULESET, rules=())`); `derived_direction` dá a direção. O motor padrão não muda. `live.next_set_load_from_plan` aplica a dor só na série de trabalho registrada (`set_type == WORKING`) e, com dor, a carga é o menor valor entre a carga de dor (executada menos um passo do equipamento) e a carga do plano, depois o teto do par (`cap_load_to_ceiling`). Sem carga de dor (não há carga positiva abaixo), vale a carga do plano. As demais regras de carga do ruleset não se aplicam ao plano.

**Contrato da posição (dono `live.py`: `_align`, `plan_position`).**
- `_align` alinha em ordem: aquecimento pendente do plano é pulado quando a série registrada não é aquecimento; aquecimento registrado quando o próximo item do plano não é aquecimento é extra, além dos do plano, e é ignorado (não consome item); tipo que o plano não usa não conta; tipo que não casa consome o item sem virar âncora.
- Só contam as séries de `set_number` menor que a atual (`recorded_through`, POST e PUT da série, edição pós-treino). O GET da sessão (`strength_current_index` e `strength_next_load`) usa só as séries confirmadas (as com `reps_pending` ficam de fora).
- O servidor devolve `next_set_load.plan_index` no POST e no PUT, e `strength_plan_index` na raiz da resposta do POST e do PUT (igual ao tamanho do plano quando o plano termina; `null` com próxima série). No GET `/workout-sessions/{id}` (`workout_sessions.get_session_detail`) devolve `strength_plan_active`, `strength_current_index` e `strength_next_load` (ver "Rodada 3" abaixo). O frontend só lê esses valores; não conta séries nem calcula posição.
- **Snapshot `prescription_json.series`**: congelado ao salvar a ficha (`services.py`, `_strength_rows_snapshots`), com prioridade sobre os demais snapshots. A prioridade é decisão do Tech Lead e é coberta por `api/tests/unit/test_motor_forca_snapshot_508.py` (`test_forca_tem_prioridade_sobre_laboral_deterministic_e_manual`). A leitura é `ex["series"]` (`services.py`, montagem da ficha), com o teto vigente do par aplicado a `load_kg` na exibição (`services._expose_frozen_prescriptions`, `cap_load_to_ceiling`).
- **`set_plan` e `series` na leitura da ficha**: `GET /workout-plans/{id}` devolve `set_plan` (de `set_plan_json`) e `series` (de `prescription_json`).
- **Frontend só consome**: `frontend/src/app/(fullscreen)/modo-treino/StrengthPlanSets.tsx` e `frontend/src/lib/workout-mode-strength.ts`. Sem cálculo de carga, âncora ou corte. Precedência da carga da próxima série: `next_set_load` (POST/PUT), depois `strength_next_load` (GET), depois o plano. `strength_plan_index` com o tamanho do plano fecha o exercício (`strengthSavedPlanIndex`). O pulo local do aquecimento (`strengthSkips`) zera só ao salvar série que não é preparatória (`strengthSkipsAfterSave`).

**Rodada 3 (15/12/2026): GET da sessão, deload e reps pré-preenchidas.**
- **O GET aplica a dor.** `strength_next_load` vem de `live.next_load_after_confirmed` (`api/app/domain/strength/live.py`): a última série confirmada (carga, tipo, reps, `muscle_pain` e `joint_pain`) segue o mesmo caminho de `next_set_load_from_plan` do POST. Recarregar a tela deixa de mostrar carga diferente da resposta do POST/PUT, salvo pelas leituras da seção de custo e risco abaixo.
- **Deload.** No GET, em sessão de deload (`is_deload_session`): `strength_plan_active` = `false`, `strength_next_load` e `strength_current_index` = `None`. `_strength_plan_index` também devolve `None`. O POST já ignorava o plano nesse caso. O frontend (`strengthPlanApplies`, `frontend/src/lib/workout-mode-strength.ts`) desliga o plano com `false`.
- **Reps pré-preenchidas.** O dono é `generation.REPS_PREFILL_FIELD = "reps_max"` (topo da faixa), exposto por `generation.reps_prefill` em `series[]` (`build_strength_item`) e em `next_planned_set`. O frontend usa `reps_prefill ?? reps_max`; o `reps_max` só cobre fichas antigas, que não têm o campo.
- **Custo do GET.** `_strength_pair_inputs_bulk` (`workout_sessions.py`, só chamado pelo GET) tem custo fixo por requisição, qualquer que seja o número de exercícios. A resolução do par e o teto vêm do dono `equipment_load_ceiling` (rodada 4): `resolve_pairs` (2 SELECTs, `gym_equipment` e `exercise_legacy_id_map`), `load_equipment_steps` e `ceilings_for_pairs`, que reaproveita o `resolved` e tem memo por requisição GET (`catalog_reads.equipment_rows`, `equipment_load_ceiling.load_user_ceilings`). A convenção do par (`read_pair_load_convention`) não tem memo: uma leitura por exercício, e só quando a última série confirmada teve dor. Sem dor, o custo é fixo; com dor, cresce com o número de exercícios com dor. Não medido.
- **Risco (falha de leitura).** `safe_read` (`api/app/engine_decision_context.py`) devolve o `default` e loga. Falha em `_strength_pair_inputs_bulk` (log `strength.pair_inputs_failed`) vira passo `None` e teto `None`: o GET mostra a carga sem o teto do par e sem o passo do equipamento (`increment_for_step(None)`). Falha na convenção (`strength.pair_convention_failed`) vira convenção `None` (a regra vale como `total`). Na prática a falha de convenção quase sempre é engolida antes, por `read_pair_load_convention`, que loga `engine_decision_context.load_convention_failed`. O POST/PUT não passa por `_strength_pair_inputs_bulk`; só a releitura do GET pode mostrar carga acima do teto do par.
- **Impacto em produção** (15/12/2026, por leitura do código; não medido): nenhum Modelo `standard` muda; a releitura de Modelo `strength_v1` passa a aplicar a dor. Em produção não há Modelo `strength_v1` (medição de 13/12, seção Consequências).

**Rodada 4 (15/12/2026): resolução do par e teto num dono só.** O guardião apontou a resolução do par e do teto repetida em três consumidores. Ela foi movida para `api/app/equipment_load_ceiling.py`, com estas funções públicas:
- `resolve_pairs(conn, pairs)` → `ResolvedPair` (`exercise_id` canônico, `equipment_id` do catálogo e `ceiling`). Custo fixo: 2 SELECTs (`equipment_ids_by_gym_equipment` e `canonical_exercise_ids`), qualquer que seja o número de pares.
- `ceilings_for_pairs(conn, user_id, pairs, *, resolved=None)`: devolve só os pares COM teto. Sem teto marcado, nenhuma consulta extra. `resolved` reaproveita um `resolve_pairs` já feito, sem repetir os SELECTs.
- `equipment_ids_by_gym_equipment`: 1 SELECT (0 sem ids). A canonicalização de `resolve_pairs` usa `domain/equipment_pair.canonical_exercise_ids` (1 SELECT, 0 sem ids; rodada 5).

Consumidores:
- `workout_sessions._strength_pair_inputs_bulk` (GET): chama `resolve_pairs` e passa o `resolved` a `ceilings_for_pairs`. O número de SELECTs é o mesmo da rodada 3 (verificado por leitura do código, não por medição).
- `services._ceilings_by_row`: usa `ceilings_for_pairs` e mantém só a carga atual da trilha.
- `services._safety_by_exercise_row` e `services._strength_rows_snapshots`: usam `equipment_ids_by_gym_equipment`.
- Fora da rodada: a gravação da ficha (`_strength_rows_snapshots`) ainda lê o teto por linha com `read_pair_load_ceiling` (`engine_decision_context.py`, que delega a `pair_ceiling`, do mesmo dono). Uma consulta por linha, como antes.
- Homônimo (removido na rodada 5): `equipment_load_ceiling.py` tinha um `canonical_exercise_ids` local, com outra assinatura. O dono da canonicalização é `api/app/domain/equipment_pair.py` (`canonical_exercise_ids(cur, exercise_ids)`).
- Paridade: `api/tests/unit/test_teto_carga_equipamento.py` (`test_ceilings_for_pairs_tem_paridade_com_pair_ceiling`) compara `ceilings_for_pairs` com `pair_ceiling`. Não executado nesta rodada: a execução dos testes unitários e da guarda não tem evidência neste registro.
- **Impacto em produção** (15/12/2026, por leitura do código; não medido): nenhuma resposta muda; o número de consultas do GET é o mesmo (leitura do código, não medido).

**Mudança no motor de hipertrofia (registro honesto).** `generation/mode_b.py` passa a ler `training_engine` (`is_strength`, em `generate_plan_draft_from_equipment_template`) e a chamar o dono de força nos ramos `is_strength`. O caminho padrão não muda; o golden do Modo B é a prova. Isto contradiz a frase "o diff da entrega 1 não toca `mode_b`" (decisão 8) e a de "Meio-estado" (entregas 1 a 3), que só valem até a entrega 3.

**Limites da v1:**
- a IA por série não passa pelo dono;
- a sessão usa as cargas congeladas como referência de fallback (`prescription_json.series`): a carga vem do plano (absoluta ou % da âncora executada) e, sem referência, da prevista. O e1RM não entra na sessão (`_evaluate_set` não o passa), então a série em % do e1RM não é recalculada ao vivo;
- o GET não usa o e1RM: a série em % do e1RM só tem carga pela referência congelada (`prescription_json.series`); sem ela, a carga fica `None`;
- o botão "Pular aquecimento" é local (`strengthSkips` em `PlanExecutionScreen.tsx`) até a próxima resposta do servidor; recarregar antes de registrar perde o pulo;
- um tipo registrado diferente do esperado avança o plano (`_align` consome o item);
- série pendente registrada fora de ordem pode deslocar a posição no plano, porque as séries entram na conta pela ordem de `set_number`;
- o corte do RPE na sessão não grava `safety_clamps`; só a ficha grava (ver "Segurança no plano");
- o veredito de esforço da série (`reading`, `effective_intensity.set_intensity_reading`) ainda é cobrado contra o `rpe_target` da ficha (com a rampa da ficha), e não contra o RPE da série do plano. O RPE do plano entra só no `rpe_target_planned` gravado (`workout_sessions._strength_planned_rpe`). Limite da v1; o veredito do plano fica para depois.

**Impacto em produção** (15/12/2026):
- 0 Modelos `strength_v1` (medição de 13/12, só leitura), então o motor padrão não muda; o golden fica inalterado. A execução do golden e dos testes unitários não foi verificada por este registro e precisa de evidência antes do merge.
- **Pré-condição de deploy**: o SELECT da ficha (`services.py`, `get_workout_plan`) e o INSERT da ficha (`services.py`, `_replace_plan_exercises`) passam a citar `set_plan_json`; as leituras de `workout_sessions.py` também. Sem a coluna 140, essas leituras e gravações falham para todos os usuários, não só para os de força. Por isso o deploy que levar esta entrega **precisa rodar com `RUN_DB_MIGRATIONS=true`**, que atualiza a Lambda de migrações e roda a 140 antes das Lambdas da app. A 140 não segue a ordem manual da 138 (`db-migrations.yml` antes do backend).
- **Passo verificável da promoção** (ordem de `.github/workflows/deploy-producao.yml`: código de `musclefit-migrations`; passo `migracoes de banco - migrate (musclefit-migrations)`, só com o gate; depois as Lambdas da app):
  1. Antes: `gh variable get RUN_DB_MIGRATIONS` deve devolver `true`. Com outro valor, o passo de migrate é pulado e o log mostra o aviso `aviso - migracoes desligadas`.
  2. Depois: no log do deploy, o passo `migracoes de banco - migrate (musclefit-migrations)` termina com sucesso. E `information_schema.COLUMNS` (só SELECT) mostra `workout_plan_exercises.set_plan_json` com tipo `json` e `IS_NULLABLE = YES`.
  3. Sem a coluna, a ficha e a sessão dão 500 para todos.
- Smoke depois da promoção, logado: GET e PUT de um Modelo `standard`, e a geração de uma ficha de Modelo `standard` no Modo B.

**Rollback**: o `down` da 140 (`DROP COLUMN workout_plan_exercises.set_plan_json`) só é seguro antes de existir ficha com `set_plan_json`; depois perde o plano por série dessas fichas. Reverter só o backend não exige o `down`.

**Rodada 5 (15/12/2026): dono único da canonicalização e leitura do passo.**
- `resolve_pairs` usa `domain/equipment_pair.canonical_exercise_ids`; o homônimo local de `equipment_load_ceiling.py` saiu.
- `generation/mode_b.strength_load_inputs` lê o passo por `progression_state.load_equipment_steps` + `engine_decision_context.equipment_step_kg`, sem SELECT próprio. Não verificado nesta rodada: testes unitários e guarda.

## Status

Proposta em 2026-12-13, entrega 1 da #508; entrega 2 (domínio) no mesmo documento; entrega 3 (editor), registrada em 2026-12-14; entrega 4 (geração e Modo Treino), registrada em 2026-12-15. Vira Aceita quando a entrega 1 for mesclada na `develop` com o golden e a guarda verdes.
