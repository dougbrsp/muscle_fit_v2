# ADR 0071: motor de força, fronteira e armazenamento (entrega 1)

- **Status**: Proposta, 2026-12-13.
- **Data**: 2026-12-13
- **Relaciona-se a**: issue #508; ADR 0069 (parâmetros por opção, formato de herança); ADR 0070 (rotação por ciclo); M97 / §66 de `docs/motores/FONTES_DA_VERDADE.md` (`training_goal`, objetivo hipertrofia ou força); dono novo `api/app/domain/strength/` (`__init__.py` para o vocabulário do motor, `set_plan_allowed` e a regra de Modelo com motor padrão, e `stale_client_blocked`; `set_plan.py` para o plano por série); guarda `motor_forca_vocabulario` (`api/tests/unit/test_guarda_fontes_da_verdade.py`); `plan_generation_core._dispatch_plan_generation` (`api/app/plan_generation_core.py`); `workout_plan_templates._validate_set_plan_engine` e `_reject_stale_client` (`api/app/workout_plan_templates.py`); migração 138 (`api/db/migrations/138_motor_forca_fronteira.py`); golden `api/tests/unit/test_golden_hipertrofia_508.py`.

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
| Cluster (técnica por série) na v1 | Recusada (decisão do usuário) | O contrato "técnica por série" da #507 não existe; a v1 não tem Cluster |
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
   - cada série tem `type` (`warmup`, `top_set`, `back_off`, `pyramid`), carga relativa (`load_pct` com `load_basis` `anchor` ou `e1rm`) **ou** `load_kg`, nunca as duas;
   - reps (`reps_min`, `reps_max`), e opcionais `rpe`, `rest_seconds`, `tempo` e `note`;
   - RPE: a escala vem do dono existente, `training_history.rpe_target_scale()` (de 1 a 10, passo de 0,5), consumida e não redeclarada;
   - descanso: o teto e o piso vêm de `api/app/domain/prescription_limits.py` (`REST_SECONDS_FIELD_MAX` 600 s, `REST_SECONDS_FIELD_MIN` 1 s), importados no topo por este módulo e por `models.py` (entrega 2: sem import tardio);
   - limites nomeados no módulo (`MAX_SETS = 12`, `LOAD_PCT_MIN/MAX`, `LOAD_KG_MAX`, `REPS_MIN/MAX`, `REST_SECONDS_MIN`, `TEMPO_MAX_LEN`, `NOTE_MAX_LEN`);
   - aceito **só** com `strength_v1`. A regra é `set_plan_allowed(engine)` em `api/app/domain/strength/__init__.py`, consumida por `workout_plan_templates._validate_set_plan_engine`; com motor padrão, 422. Chamada no POST (`create_template`) e no PUT; no PUT `/draft` (`save_template_draft`) só a partir da entrega 2. Correção de texto: a entrega 1 e o mapa diziam que a regra já valia no `/draft`, mas o código não chamava a validação ali (ver "Entrega 2");
   - a forma canônica (`normalize_set_plan`) traz só as chaves preenchidas, em ordem fixa (`FIELDS`), e é gravada à parte da forma canônica do item.
5. **Cliente antigo bloqueado.** PUT e PUT `/draft` de um Modelo `strength_v1` sem `training_engine` no payload devolvem 409 com `STALE_CLIENT_MESSAGE`. O motivo: o PUT substitui o Modelo inteiro, e um PWA antigo, que não ecoa o campo, apagaria o `set_plan_json` em silêncio. Donos: `stale_client_blocked(stored_engine, echoed)` e `STALE_CLIENT_MESSAGE`, em `api/app/domain/strength/__init__.py`; a rota só chama `_reject_stale_client` (`workout_plan_templates.py`). O cliente novo sempre ecoa o campo. Modelo `standard` não é bloqueado.
6. **Frontend sem regra.** O frontend só ecoa `training_engine`, tipado como `string` (`frontend/src/lib/workout-plan-templates-types.ts`, enviado por `WorkoutPlanTemplateBuilderClient.tsx`). Não há literal do vocabulário nem regra de motor na tela.
7. **Meio-estado.** Até a entrega 3, gerar ficha de um Modelo `strength_v1` dá 422 (`STRENGTH_ENGINE_NOT_READY_MESSAGE`), por uma guarda única em `plan_generation_core._dispatch_plan_generation`. A guarda fica antes do ramo `equipment_series` (Modo B) e do legado, então cobre os dois caminhos. A entrega 1 não gera nada de força.
8. **Prova do motor atual inalterado.**
   - Golden `api/tests/unit/test_golden_hipertrofia_508.py`, gravado na base intacta, cobrindo payload, forma canônica e rascunho do Modo B;
   - paridade M97 verde (guarda `objetivo_treino_literal` e `objetivo_treino_filtro_sql` com allowlist vazia);
   - o diff da entrega 1 não toca `mode_b`, `freeze_mode_b`, `prescription` nem os donos de progressão (`progression_engine`, `training_goal`, escada e dose).
9. **Guarda** `motor_forca_vocabulario` (`api/tests/unit/test_guarda_fontes_da_verdade.py`): pega o literal `strength_v1` em qualquer lugar fora do dono, e `standard` só junto de um nome com `engine`. Allowlist nasce vazia. Descrita no mapa, §3.10.
10. **Fatiamento revisto.**
    - Entrega 1: fronteira e armazenamento (esta ADR, migração 138, vocabulário, `set_plan` com formato e limites, guarda e golden).
    - Entrega 2: domínio do motor (plano, âncora, kg a partir de % e RPE, tempo).
    - Entrega 3: geração e Modo Treino desktop, com a cópia para a ficha e o snapshot. Retira o 422 do meio-estado.
    - Entrega 4: editor do modo força.
    - Entrega 5: progressão própria.
    - O Cluster sai da v1, por decisão do usuário.

## Trade-offs

- **Ganha**: o motor novo não mexe em nenhum motor de hipertrofia; o Modelo `standard` continua idêntico; a migração não reescreve dados; o vocabulário de motor e o de objetivo ficam separados e com guardas próprias.
- **Paga**: dois conceitos parecidos (objetivo e motor) convivem até a aposentadoria do M97, e o time precisa lembrar qual é qual. A guarda de vocabulário e o nome da coluna são a defesa contra a confusão. Até a entrega 3, o modo força não gera nada: um Modelo `strength_v1` existe, mas não tem ficha. Há uma pré-condição de deploy: a 138 antes do backend, que o repositório não automatiza (`RUN_DB_MIGRATIONS=false`).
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
- `save_template_draft` chama `_validate_set_plan_engine` (`workout_plan_templates.py`, linha 2358): o `/draft` passa a validar o plano por série;
- o editor hidrata o motor do GET quando o rascunho não traz o campo (`frontend/src/app/(app)/modelos-treino/[id]/WorkoutPlanTemplateBuilderClient.tsx`: `source.training_engine ?? detail.training_engine`).

**Correção da entrega 1.** A entrega 1 (mapa §3.10, linha de `set_plan_allowed`) dizia que a validação valia no PUT e no `/draft`, mas o `save_template_draft` da entrega 1 não a chamava. A entrega 2 acrescenta a chamada. A decisão 4 acima passa a listar as rotas.

**Limites conhecidos:**
- A cadência (`tempo`) não entra no tempo: é texto livre, sem regra no dono do tempo.
- O arredondamento usa `step_kg`, que é igual para composto e isolador. Não há passo por tipo de exercício.
- Numa pirâmide que mistura `load_kg` e `load_pct`, a âncora compara as duas escalas (kg contra %), o que não é comparação real. É limite da v1; revisar na entrega 3.
- O ramo RPE × `reps_max` não é alcançado pela forma canônica (ver acima).

**Impacto em produção** (por leitura do código e do briefing; não medido nesta entrega): nenhum consumidor ainda e nenhuma mudança de comportamento para Modelo `standard`. Duas mudanças visíveis: um `set_plan` com `rest_seconds` 0 é recusado (o piso passou de 0 para 1), e o `/draft` de Modelo `standard` com `set_plan` dá 422. Em produção não há Modelo `strength_v1`: a coluna `training_engine` só existe depois da migração 138, que a promoção ainda não aplicou.

## Status

Proposta em 2026-12-13, entrega 1 da #508; entrega 2 (domínio) no mesmo documento. Vira Aceita quando a entrega 1 for mesclada na `develop` com o golden e a guarda verdes.
