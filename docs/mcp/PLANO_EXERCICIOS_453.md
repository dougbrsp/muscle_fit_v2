# Plano MCP: cadastro e duplicação de exercícios canônicos (issue #453)

Status: **proposta (somente plano)**. Nenhuma linha de código, migração ou rota muda neste PR.
Branch: `docs/plano-mcp-exercicios-453`. Exemplo real: [exemplos/NOME_GRUPOS_Leg_Press_40.md](exemplos/NOME_GRUPOS_Leg_Press_40.md).
Base: ADRs [0051](../adr/0051-servidor-mcp-token-pessoal.md) (token e leitura), [0052](../adr/0052-mcp-escrita-idempotencia.md) (escrita, idempotência, auditoria), [0053](../adr/0053-mcp-treino-ao-vivo.md) (ferramentas com ação), [0055](../adr/0055-mcp-resposta-compacta.md) (formato compacto).
Motores: [FONTES_DA_VERDADE.md](../motores/FONTES_DA_VERDADE.md) e a guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`.

## 1. Objetivo e escopo

A IA deve cadastrar um exercício **canônico** a partir da classificação `NOME_GRUPOS` (sem o usuário redigitar cada campo) e **duplicar** um exercício existente como **variante**: novo ID, original intacto, sem copiar histórico, progressão ou vínculos com fichas.

Entregas deste plano: inventário, matriz campo → MuscleFit → operação MCP, etapas, permissões, regras de validação, idempotência, auditoria, gravação parcial, efeito na reclassificação, exemplos e cenários.

Fora deste PR: qualquer alteração de código, tabela, migração ou rota.

## 2. Decisões do usuário (05/12) e como o plano as atende

| # | Decisão | Como o plano atende |
|---|---|---|
| 1 | Sem alterar tabelas nem a aplicação. Só trazer rotas existentes para o MCP. Lógica nova na camada MCP (`mcp_server.py` e handlers), consumindo rotas por despacho interno. | Todas as operações usam rotas já existentes (seção 4). Handlers no padrão de `_iniciar_treino` (`mcp_server.py:1087`) e `_corrigir_refeicao` (`mcp_server.py:927`). |
| 2 | Campos biomecânicos em texto livre com sugestões; valor novo aceito e destacado na prévia. | Ferramenta `sugestoes_campos_biomecanicos` (seção 5.1). Valor fora da lista aparece em `valores_novos` na prévia. |
| 3 | Músculos individuais sem tabela nova. | **Revogada pela decisão 5:** músculos não são gravados em lugar nenhum. |
| 4 | Entrega: este documento e resumo na issue. | Este arquivo. |
| 5 (05/12, obrigatória) | "Quem manda no formato é sempre o MuscleFit. Ignore o que existe no NOME_GRUPOS e não existe no MuscleFit." | O contrato de entrada são os campos do MuscleFit (seção 5.2). O NOME_GRUPOS é só uma fonte que a IA traduz para esse contrato. Campos sem destino ficam ignorados (seção 4.1). Faixa de pesos = a da rota, 0,0 a 2,0. |

### 2.1 Decisões de desenho (Tech Lead)

Fecham pontos que antes estavam em aberto. A seção 13 guarda só o que depende de dado real.

1. **Ordem de gravação:** exercício inativo → contribuições → mapeamento externo (GET antes; se o mapeamento já existe, não repete o POST) → `execution_description` → ativação → vínculo de equipamento por último, porque exige exercício ativo (`equipment_exercises.py:371`). O vínculo espelha em tabela legada e sincroniza as academias (`equipment_exercises.py:411-413`; `gym_equipment_sync.py:237`). É o comportamento normal da aplicação; aceito.
2. **`load_convention`:** ausente = NULL = carga total (`equipment_exercises.py:137-162`; convenção do projeto "carga sempre TOTAL").
3. **`reviewed_by` da `execution_description`:** é o dono do token. Aceito, porque o usuário aprovou a prévia.
4. **Retomada explícita:** a resposta `parcial` devolve `exercise_id` e `passos_pendentes`. A nova chamada passa `retomar_exercise_id` com `idempotency_key` nova. Nada de adivinhar inativo homônimo por nome. O homônimo, ativo ou inativo, bloqueia o cadastro (o POST daria 409); só é reaproveitado se o ID vier explícito e bater com o nome.
5. **Prévia:** ferramenta local (handler) somente leitura, que só faz GETs internos. Visível para token de leitura e de escrita. Aceita o rascunho aninhado.
6. **Avisos de reclassificação:** a camada MCP não replica o matcher (regra dos motores). A prévia usa só a busca existente (`GET /exercises?query=` com o nome e cada keyword) e lista os exercícios encontrados como aviso textual. O efeito real é o do dono `exercise_mapping_canonical.py`.
7. **Tamanho de texto:** a prévia bloqueia texto acima do tamanho da coluna. É limite do schema, não regra de motor.
8. **Bloqueantes da prévia:** nome ausente ou já existente; nenhuma contribuição PRIMARY; grupo muscular ou equipamento não encontrado (a IA remove a linha ou o usuário cadastra pelo app); texto acima do tamanho. O resto é aviso. Campo biomecânico ausente vira aviso (ver seção 13, ponto 2).
9. **Prazo:** handler com orçamento de 20 s, conferido antes de cada passo. Se estourar, devolve `parcial` e retoma pelo item 4.
10. **Implementação:** ADR novo (o último indexado é o 0057); atualizar `docs/mcp/CONECTAR.md`. `docs/CODEBASE_MAP.md` fica fora.
11. **Sugestões biomecânicas:** até 50 valores distintos por campo, os mais usados.

## 3. Fatos verificados no código

| Fato | Onde |
|---|---|
| `POST /exercises` insere só colunas básicas, aceita `is_active` (default true) e não grava `execution_description`. Duplicata de nome vira 409. | `exercise_catalog_admin.py:212-263` |
| `PUT /exercises/{id}` é parcial. `execution_description` passa por `store_manual_text`, que marca revisão do dono do token. | `exercise_catalog_admin.py:266-358`; `exercise_description_service.py:238-271` |
| `name` é `UNIQUE`, em `utf8mb4_0900_ai_ci` (ignora acento e caixa). | `db/migrations/002_reestruturacao.sql:47-48` |
| Tamanhos: `body_position`, `movement`, `trajectory`, `resistance_vector` = VARCHAR(120); `biomechanical_pattern`, `primary_joint` = VARCHAR(160); `keywords` = TEXT. Nenhuma migração posterior altera esses tamanhos (busca por MODIFY/CHANGE). | `002_reestruturacao.sql:36-42` |
| `exercise_catalog` não tem coluna de criador. | `002_reestruturacao.sql:33-48` |
| `exercise_external_mappings`: `mapping_status` VARCHAR(30) default `'CONFIRMED'`, `notes` VARCHAR(500), UK `(exercise_id, provider, external_name)`. O POST **não trata a duplicata** da UK. | `002_reestruturacao.sql:68-82`; `exercise_catalog_admin.py:670-712` |
| Contribuições: upsert por `(exercise_id, muscle_group_id)`. Pesos aceitos entre `_MUSCLE_CONTRIBUTION_WEIGHT_MIN = 0.0` e `_MAX = 2.0`. Papel: PRIMARY, SECONDARY ou STABILIZER. Grupo inexistente = 404. | `004_rename_emc_mapping_id_and_catalog_flags.sql:23`; `exercise_mapping_catalog.py:1150-1290` |
| `POST /equipment-exercises` é upsert por UK `(equipment_id, exercise_id)`, **exige `exercise_catalog.is_active = 1`** (404 caso contrário), grava espelho legado e chama `sync_gym_equipment_for_equipment`. | `equipment_exercises.py:349-418` |
| `load_convention` ausente = preserva; `null` = total (NULL). | `equipment_exercises.py:137-162` |
| `GET /exercises/{id}` agrega aliases, mapeamentos, contribuições e equipamentos (só ativos). Equipamentos **sem** `load_convention`. | `exercise_catalog_admin.py:495-567` |
| `GET /exercises`: busca por nome, keywords, movement, biomechanical_pattern e description (**não** aliases). `limit` até 1000. Devolve `ec.*`. | `exercise_catalog_admin.py:154-209` |
| Reclassificação roda depois do COMMIT de cada escrita de catálogo (POST, PUT, alias, mapeamento, contribuição). Só mexe em `exercises.mapping_id IS NULL`. Matcher só considera exercício ativo com grupo PRIMARY fora de "Outros". | `exercise_mapping_canonical.py:186-245, 289-323, 480-501` |
| O matcher usa `needle in key` e `key in needle` (chave ≥5 em nomes e ≥6 em keywords). Nome, aliases e nomes Amazfit entram como chaves fortes. | `exercise_mapping_canonical.py:253-268, 308, 318` |
| O mesmo matcher serve à sessão: `resolve_mapping_id` chama `match_mapping`. | `services.py:313` |
| Escrita MCP: reserva em `mcp_write_log` (TTL 24 h), depois executa, depois `complete`. Mesma chave e mesmos argumentos devolvem o resultado gravado. Argumentos diferentes = 409. | `mcp_write_log.py:21-27, 109-160`; `mcp_server.py:1371-1418` |
| Timeout único de 25 s para a ferramenta inteira. Estourou = 504 gravado e o handler é cancelado no meio. | `mcp_server.py:95, 1128-1138` |
| Limites do MCP: texto curto por padrão = 64 (`MAX_STRING_ARG_LENGTH`); RPC de entrada 64 KB; resposta 3 MB. | `mcp_server.py:99-105` |
| `kind` `items` e `quick` têm campos fixos (`_ITEM_PARAMS`, `_QUICK_PARAMS`). `_validate_object` só aceita escalares. | `mcp_server.py:218-232, 269-284` |
| Identidade interna carrega o dono do token e o papel dele. As permissões são aplicadas pela própria rota. | `mcp_server.py:919`; `exercise_catalog_admin.py:154, 212` |
| Token `read` é barrado antes da rota com 403. | `mcp_server.py:1429-1433`; `mcp_server.py:1346-1347` |
| Rotas de catálogo não chamam `log_event` (zero ocorrências em `exercise_catalog_admin.py`, `exercise_mapping_catalog.py` e `equipment_exercises.py`). | grep |
| Os 7 nomes de grupo do exemplo aparecem nas migrações (seed). A existência no banco não foi verificada. | `db/migrations/001_schema.sql:544, 557, 985-1057`; `002_reestruturacao.sql:179` |

## 4. Inventário e matriz

### 4.1 Classificação `NOME_GRUPOS` → MuscleFit → operação MCP

| Campo da classificação | Destino no MuscleFit | Rota (cadastro) | Observação |
|---|---|---|---|
| `exercise_name` | `exercise_catalog.name` | POST `/exercises` | UNIQUE sem distinção de acento e caixa: duplicata = 409 |
| `body_position` | `body_position` VARCHAR(120) | POST `/exercises` | Prévia confere tamanho |
| `movement` | `movement` VARCHAR(120) | POST `/exercises` | idem |
| `trajectory` | `trajectory` VARCHAR(120) | POST `/exercises` | idem |
| `biomechanical_pattern` | `biomechanical_pattern` VARCHAR(160) | POST `/exercises` | idem |
| `primary_joint` | `primary_joint` VARCHAR(160) | POST `/exercises` | idem |
| `resistance_vector` | `resistance_vector` VARCHAR(120) | POST `/exercises` | idem |
| `keywords` | `keywords` TEXT | POST `/exercises` | Alimentam o matcher (weak keys). Ver seção 7.3 |
| `description` (texto de execução) | `execution_description` | PUT `/exercises/{id}` | Passa por `store_manual_text`: marca revisão do dono do token (decisão 3). O `description` do catálogo não recebe nada do NOME_GRUPOS |
| `primary_muscles`, `secondary_muscles`, `stabilizers` | **Ignorado (sem destino no MuscleFit).** | — | Redundantes com as contribuições |
| `primary_group`, `secondary_group` | **Ignorado (sem destino no MuscleFit).** | — | Redundantes com as contribuições; sem checagem de coerência |
| Tabela "Estímulo e fadiga" | `exercise_muscle_contributions` | PUT `/muscle-contributions/{exercise_id}/{muscle_group_id}`, uma chamada por linha | `role`, `stimulus_weight`, `fatigue_weight`. Grupo resolvido por nome em GET `/muscle-groups`. Grupo inexistente = bloqueante (o MCP não cria grupo) |
| `amazfit_name` | `exercise_external_mappings` com `provider = AMAZFIT` | POST `/exercises/{id}/external-mappings` | GET antes; se já existe, não repete o POST (decisão 1). A rota não trata a UK (seção 13, ponto 1) |
| `mapping_status`, `source` da classificação | — | — | **Ignorados.** A rota usa `mapping_status = 'CONFIRMED'` (`exercise_catalog_admin.py:698`); `source` vai NULL se não vier |
| `notes` ("Amazfit aproximado") | `exercise_external_mappings.notes` | POST `/exercises/{id}/external-mappings` | Campo do MuscleFit; é o único campo do bloco de mapeamento que o rascunho leva |
| `equipment` | `equipment_exercises` | POST `/equipment-exercises` com `equipment_id` resolvido em GET `/equipment` | Equipamento inexistente = bloqueante. Exige exercício ativo (seção 7.4) |
| `load_convention` (não está na classificação) | `equipment_exercises.load_convention` | idem | Ausente = NULL = carga total (decisão 2) |
| "Observações para o MuscleFit" | — | — | **Ignorado (sem destino no MuscleFit).** |
| Campos do catálogo sem par na classificação: `is_unilateral`, `is_compound`, `default_measure`, `is_laboral` | Colunas homônimas | POST `/exercises` | Defaults da rota (`is_unilateral` = 0; `is_compound` = NULL; `default_measure` = NULL). Prévia mostra; a IA pode propor |
| `aliases` | `exercise_aliases` | POST `/exercises/{id}/aliases` | O formato não traz aliases. Etapa 3 |

### 4.2 Rotas usadas

| Método e rota | Arquivo:linha | Permissão | Uso |
|---|---|---|---|
| GET `/exercises` | `exercise_catalog_admin.py:154` | exercicios.catalogo/ver | Buscar, sugestões, duplicata por nome |
| GET `/exercises/{id}` | `exercise_catalog_admin.py:495` | ver | Ler original (duplicação) e estado final |
| POST `/exercises` | `:212` | admin.catalogos/editar | Criar (inativo, seção 7.4) |
| PUT `/exercises/{id}` | `:266` | admin.catalogos/editar | Execução, ativação, edição |
| POST `/exercises/{id}/aliases` | `:592` | editar | Etapa 3 |
| GET/POST `/exercises/{id}/external-mappings` | `:648`, `:670` | ver / editar | Mapeamento Amazfit |
| PUT `/exercises/external-mappings/{id}` | `:715` | editar | Etapa 3 |
| GET `/exercise-external-mappings/providers` | `:859` | ver | Lista de provedores |
| GET `/equipment-types` | `:884` | ver | Lista de tipos |
| GET `/muscle-groups` | `exercise_mapping_catalog.py:992` | ver | Resolver grupos por nome |
| PUT `/muscle-contributions/{id}/{group}` | `:1228` | editar | Gravar cada linha da tabela |
| GET `/equipment` | `gyms.py:539` | ver | Resolver equipamento por nome (catálogo global) |
| GET `/equipment-exercises?exercise_id=` | `equipment_exercises.py:470` | ver | Vínculos com `load_convention` (duplicação) |
| POST `/equipment-exercises` | `:546` | editar | Vincular |

## 5. Etapas

### 5.1 Etapa 1: leituras (GET, formato compacto da #431)

| Ferramenta (nome em português) | Rota | Retorno |
|---|---|---|
| `buscar_exercicios_catalogo` | GET `/exercises` (`query`, `active_only`, `limit`, `offset`) | `next_offset` |
| `obter_exercicio_catalogo` | GET `/exercises/{id}` | aliases, mapeamentos, contribuições, equipamentos |
| `listar_grupos_musculares` | GET `/muscle-groups` | id e nome |
| `listar_equipamentos` | GET `/equipment` | id e nome |
| `listar_tipos_equipamento` | GET `/equipment-types` | |
| `listar_provedores_mapeamento` | GET `/exercise-external-mappings/providers` | |
| `sugestoes_campos_biomecanicos` | GET `/exercises` paginado; monta valores distintos por campo | até 50 valores distintos por campo, os mais usados (decisão 11) |

`sugestoes_campos_biomecanicos` não tem rota própria: pagina GET `/exercises?active_only=false` e agrega no MCP. A listagem traz `ec.*` (textos longos). Por isso a ferramenta pagina e devolve só os valores distintos.

### 5.2 Etapa 2: prévia, cadastro e duplicação

Três ferramentas: `previsualizar_cadastro_exercicio` (somente leitura), `cadastrar_exercicio` (escrita) e `duplicar_exercicio` (escrita). Cadastro e duplicação usam a mesma prévia e a mesma execução.

**Contrato de entrada (rascunho, cadastro). Nomes e faixas são do MuscleFit.** A IA traduz o NOME_GRUPOS para este formato; `muscle_group`, `equipment` e `provider` são nomes resolvidos para ID pelas leituras da etapa 1.

```json
{
  "name": "Leg Press 40°",
  "body_position": "...", "movement": "...", "trajectory": "...",
  "biomechanical_pattern": "...", "primary_joint": "...", "resistance_vector": "...",
  "keywords": ["leg press 40", "40 degree leg press"],
  "execution_description": "texto de execução",
  "muscle_contributions": [{"muscle_group": "Anterior de coxas", "role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 0.9}],
  "equipment": {"name": "Máquina Leg Press 40° Plate-Loaded", "load_convention": null},
  "external_mapping": {"provider": "AMAZFIT", "external_name": "Hack Squat", "notes": "Amazfit aproximado"}
}
```

Campos da classificação sem destino, **ignorados** (não entram no contrato): `primary_muscles`, `secondary_muscles`, `stabilizers`, `primary_group`, `secondary_group`, `mapping_status`, `source` e "Observações para o MuscleFit". Campos do catálogo sem par (`is_unilateral`, `is_compound`, `default_measure`, `laboral`) são opcionais; ausentes usam o default da rota.

Na duplicação, a entrada é `{"exercise_id": <id>, "alteracoes": {...}}`, com as chaves do MuscleFit (`name`, `trajectory`, `execution_description`, `keywords` etc.). As alterações são aplicadas sobre o original lido por ID.

**Contrato de saída da prévia:**

```json
{"status": "previa",
 "bloqueantes": [{"campo": "equipment", "motivo": "não encontrado: Máquina Leg Press 40° Plate-Loaded"}],
 "resolvido": {"muscle_groups": {"Anterior de coxas": "<id>"}, "equipment": null},
 "avisos": [{"tipo": "busca_existente", "termo": "Leg Press 40°", "encontrados": ["<id> ..."]}],
 "valores_novos": [{"campo": "trajectory", "valor": "..."}],
 "plano_de_chamadas": ["POST /exercises (inativo)", "PUT /muscle-contributions x7", "..."]}
```

**Contrato de saída do cadastro:**

```json
{"status": "ok | parcial | bloqueado",
 "exercise_id": "<id>",
 "passos_concluidos": ["..."],
 "passos_pendentes": ["..."]}
```

A resposta `parcial` traz `exercise_id` e `passos_pendentes`. A retomada é uma nova chamada com `retomar_exercise_id: <id>` e `idempotency_key` nova (decisão 4).

Regras da prévia (nada é gravado; decisões 6 a 8):

- Bloqueantes: nome ausente ou já existente (ativo ou inativo, pois o POST daria 409); nenhuma contribuição PRIMARY; grupo muscular ou equipamento não encontrado (a IA remove a linha ou o usuário cadastra pelo app); texto acima do tamanho da coluna.
- Avisos, não bloqueiam: o que a busca existente devolve para o nome e para cada keyword (`GET /exercises?query=`), e campo biomecânico ausente (ver seção 13, ponto 2).
- Valores novos de campo biomecânico: aceitos e destacados em `valores_novos`.
- O cadastro recusa rodar com bloqueante: `status: bloqueado`, zero escritas.

**Prévia como leitura.** `Tool.write` vem do método (`mcp_server.py:154-156`), e em GET todo parâmetro fora do path vira query string (`:202-206`). A prévia é um handler local somente leitura, que recebe o rascunho aninhado como parâmetro `local` (precedente: `sessao_treino`, `:1451`). Só faz GETs internos, e um token `read` também a chama (decisão 5).

**Tipo de parâmetro.** Hoje `items` e `quick` têm campos fixos (`mcp_server.py:218-232`) e `_validate_object` só aceita escalares (`:269-284`). O rascunho precisa de objeto com listas aninhadas. Proposta na camada MCP: um `kind` novo com parâmetros declarados por ferramenta, reaproveitando `_validate_object` e `_validate`. Não é mudança de aplicação.

### 5.3 Etapa 3: manutenção

`editar_exercicio` (PUT `/exercises/{id}`), `adicionar_alias` (POST aliases), `adicionar_mapeamento_externo` e `editar_mapeamento_externo` (POST e PUT external-mappings), `vincular_equipamento` e `ajustar_vinculo_equipamento` (POST e PUT equipment-exercises), `ajustar_contribuicao` (PUT muscle-contributions). Todas usam a prévia de diferenças e a confirmação da seção 7.

Sem precondição de versão: PUT de exercício e de contribuição não têm `version` (diferente de `corrigir_serie`, `mcp_server.py:1106`). A ferramenta lê antes e mostra a diferença na prévia. Concorrência fica como limitação.

### 5.4 Etapa 4: avaliar à parte (destrutivas ou de efeito global)

Não expor agora. Se for expor, só com confirmação explícita fora da conversa de prévia.

| Operação | Rota | Por que fica de fora |
|---|---|---|
| Remover alias, mapeamento, contribuição, vínculo | DELETE em `exercise_catalog_admin.py:629, 759`, `exercise_mapping_catalog.py:1292`, `equipment_exercises.py:629` | Permissão `excluir`. Alteram o matcher |
| Inativar exercício | PUT `is_active = 0` | Some das listas e do matcher de todos os usuários |
| Criar grupo muscular | POST `/muscle-groups` (`exercise_mapping_catalog.py:1017`) | Afeta o catálogo inteiro |
| Criar equipamento | POST `/equipment` (`gyms.py:569`) | Afeta todas as academias |
| Associar lançamentos | POST `/mapping-canonical/associate` (`exercise_mapping_canonical.py:666`) | Grava vínculos em lançamentos antigos |
| Gerar descrição por IA em lote | POST `/exercises/execution-descriptions/generate-batch` (`:399`) e `/{id}/execution-description/generate` (`:454`) | Custo e texto gerado sem revisão |

## 6. Permissões

| Operação | Permissão | Quem barra |
|---|---|---|
| Ler catálogo (buscas, leituras, sugestões) | `exercicios.catalogo` / `ver` | A rota (403) |
| Escrever (cadastro, duplicação, manutenção) | `admin.catalogos` / `editar` | A rota (403). A identidade interna carrega o papel do dono do token (`mcp_server.py:919`) |
| Remover (etapa 4) | `admin.catalogos` / `excluir` | A rota |
| Token `read` chamando escrita | Token precisa de `access = write` e domínio `treino` | O servidor, antes da rota: 403 (`mcp_server.py:1429-1433`) |

Ferramentas de escrita só aparecem para token `write` com domínio `treino` (`mcp_server.py:1346-1347`). Um token com escrita de um dono sem `admin.catalogos` recebe 403 da rota, e a tentativa fica registrada no `mcp_write_log` com status 403.

## 7. Validação, idempotência, auditoria, gravação parcial e reclassificação

### 7.1 Validação

- Camada MCP: tipos, campos desconhecidos recusados (`mcp_server.py:269-275`), tamanho de texto com `max_length` explícito por campo. O padrão `MAX_STRING_ARG_LENGTH = 64` (`:105`) não serve para textos de 120 a 160 caracteres. A prévia bloqueia texto acima do tamanho da coluna (decisão 7).
- Rota: pesos entre 0,0 e 2,0 (`exercise_mapping_catalog.py:1159-1160`); papel (PRIMARY, SECONDARY, STABILIZER); `default_measure` e `laboral` (`exercise_catalog_admin.py:68-114`); `load_convention` (`equipment_exercises.py:137-162`). Os pesos são os da rota: o MCP não impõe faixa própria, e 0 a 1 não é regra.
- Nenhuma faixa nova na camada MCP. Coeficientes não são calculados nem copiados como regra: são dados do rascunho, validados pela rota.

### 7.2 Idempotência

- Cada ferramenta de escrita exige `idempotency_key` (`mcp_server.py:141-170`). Mesma chave e mesmos argumentos: devolve o resultado gravado, sem reexecutar. Chave igual com outros argumentos: 409 `argumentos_diferentes`.
- Repetir após 5xx ou 504 não é seguro. `CONECTAR.md` (seção 3.2) manda ler antes e usar chave nova se a escrita não apareceu.
- A **retomada** é explícita (decisão 4): `cadastrar_exercicio` aceita `retomar_exercise_id`, com `idempotency_key` nova. A ferramenta só reaproveita o exercício se ele existir, estiver inativo e tiver o mesmo nome. O ID vem da resposta `parcial`. Não há busca de inativo homônimo para retomar sem o ID explícito: `exercise_catalog` não tem criador (seção 3), e um inativo pode ser id absorvido pela consolidação, que o matcher ignora (`exercise_mapping_canonical.py:196-200`).
- Os passos são repetíveis: contribuição é upsert; equipamento é upsert pela UK; mapeamento tem GET antes e não repete o POST (decisão 1); execução e ativação são PUT.

### 7.3 Reclassificação de lançamentos antigos

O que acontece: depois de cada escrita, `reclassify_exercises(only_missing=True)` (`exercise_mapping_canonical.py:480-501`) lê os lançamentos com `mapping_id IS NULL` e grava o vínculo que o matcher encontrar. Lançamentos já vinculados não mudam. A escrita é global e não há desfazer.

Riscos concretos, pelo código:

- Nome e aliases são chaves fortes. Por `needle in key` (`:308`), o nome "Leg Press 40°" (chave "leg press 40") casa um lançamento sem vínculo chamado "Leg Press". O mesmo vale para o nome Amazfit "Hack Squat" (`:254-255`).
- Keywords curtas também casam por contenção (`:318`, chave ≥6).
- A sessão usa o mesmo matcher (`services.py:313`). O efeito alcança lançamentos futuros sem vínculo.

Mitigações sem mudar a aplicação:

1. Ativação por último (seção 7.4). Enquanto o exercício está inativo, ele não entra no pool do matcher (`:226`).
2. A prévia faz só a busca existente, `GET /exercises?query=` com o nome e cada keyword, e lista os exercícios encontrados como aviso textual. Não replica o matcher nem compara contenção (decisão 6). A busca faz `LIKE %termo%` sobre nome, keywords, movement, padrão biomecânico e description (`exercise_catalog_admin.py:168-181`); "Leg Press 40°" não encontra "Leg Press 45°".

Limitação: aviso e efeito não coincidem. A busca não olha aliases, que o matcher usa como chave forte (seção 13, ponto 4), e pode trazer exercício que o matcher ignora. O efeito real é o do dono `exercise_mapping_canonical.py`.

### 7.4 Gravação parcial

A rota de cada passo é atômica. A sequência não é. Ordem fixada pela decisão 1:

| # | Passo | Rota | Se falhar aqui |
|---|---|---|---|
| 1 | Criar inativo (`is_active = 0`) | POST `/exercises` | Nada gravado |
| 2 | Contribuições (uma por linha) | PUT `/muscle-contributions/...` | `parcial`; retomar |
| 3 | Mapeamento Amazfit (após verificar) | POST `/exercises/{id}/external-mappings` | `parcial`; retomar |
| 4 | Execução e revisão | PUT `/exercises/{id}` com `execution_description` | `parcial`; retomar |
| 5 | Ativar | PUT `/exercises/{id}` com `is_active = 1` | `parcial`; retomar. Aqui roda a reclassificação com o exercício completo |
| 6 | Vincular equipamento | POST `/equipment-exercises` | `parcial`; retomar. Último passo, porque exige ativo e sincroniza academias (decisão 1) |
| 7 | Conferir | GET `/exercises/{id}` | Leitura |

Falha no meio devolve `status: parcial`, o ID, `passos_concluidos` e `passos_pendentes`. HTTP 200 com `status` no corpo, para não cair no tratamento de erro (`_STATUS_CATEGORY`, `mcp_server.py:1147`; confirmar na implementação como `_tool_result` trata o 200). Timeout de 25 s (`:95`) pode cortar o handler no meio. Para não depender do corte, o handler confere o tempo antes de cada passo e, ao passar de 20 s (decisão 9), para e devolve `parcial` com o ID, que existe desde o passo 1.

Lacuna não decidida: se a resposta `parcial` se perdeu (504 sem corpo), o cliente não recebe o ID e não há como retomar pela decisão 4. Precisa de decisão do usuário.

### 7.5 Auditoria

- `mcp_write_log`: guarda o hash dos argumentos (`request_hash`, `mcp_write_log.py:63-65`), não os argumentos em claro, e o status. O corpo da resposta, que deve listar os IDs gravados, fica até 24 h (`mcp_write_log.py:21, 70-80`). Depois, o corpo é zerado e a linha fica.
- `log_event` `mcp.tool_call` (`mcp_server.py:1459-1469`): token, ferramenta, status, duração, prefixo da chave. Sem conteúdo nem IDs.
- Limitação: as rotas de catálogo não registram `log_event` (seção 3). Não há histórico permanente de "quem mudou o quê". A descrição fica com `reviewed_by` do dono do token. Melhoria futura fora deste plano.

### 7.6 Confirmação antes de gravar

A descrição de `cadastrar_exercicio` e de `duplicar_exercicio` manda o agente mostrar a prévia e só chamar a escrita depois da aprovação explícita do usuário. Essa instrução fica no texto da ferramenta. O servidor não tem como verificar a aprovação. É uma salvaguarda de conversa, não de servidor.

## 8. Exemplo ponta a ponta: Leg Press 40°

Base: [NOME_GRUPOS_Leg_Press_40.md](exemplos/NOME_GRUPOS_Leg_Press_40.md). IDs são ilustrativos (`<id>`): a IA resolve cada um pelas leituras da etapa 1.

**1. Rascunho.** A IA traduz o arquivo para o contrato MuscleFit da seção 5.2: `name` = "Leg Press 40°", 7 entradas em `muscle_contributions` (nome do grupo resolvido por GET `/muscle-groups`), `equipment` = "Máquina Leg Press 40° Plate-Loaded" com `load_convention: null`, `external_mapping` = "Hack Squat" com `notes` "Amazfit aproximado". Ignorados, sem destino no MuscleFit: `primary_muscles`, `secondary_muscles`, `stabilizers`, `primary_group`, `secondary_group`, `mapping_status`, `source` e as "Observações para o MuscleFit". Os textos do exemplo cabem nas colunas: o maior, `movement`, tem cerca de 110 caracteres (limite 120).

**2. Prévia** (`previsualizar_cadastro_exercicio`, sem gravação). Valores ilustrativos: o resultado real depende das leituras.

- `resolvido`: os 7 grupos resolvidos por GET `/muscle-groups`, cada um com `<id>`, se existirem no banco (seção 13, ponto 3).
- `bloqueantes`: equipamento "Máquina Leg Press 40° Plate-Loaded" não encontrado em GET `/equipment`. Não há criação de equipamento pelo MCP (seção 4.2). Se estiver no banco, o bloqueante some.
- `avisos`: o termo "Leg Press 40°" e cada keyword vão para `GET /exercises?query=`; a prévia lista o que a busca devolver (pode ser nenhum). Não há comparação de contenção nem aviso do matcher (decisão 6).
- `valores_novos`: textos de `body_position`, `trajectory` e `resistance_vector` que não estão nas sugestões de `sugestoes_campos_biomecanicos`.
- `plano_de_chamadas`: as chamadas da seção 7.4.

**3. Resultado:** `status: bloqueado`, sem escrita. O usuário escolhe: usar um equipamento que exista, ou pedir ao admin que crie o equipamento no app. Quando a bloqueante some, a IA gera nova prévia.

**4. Cadastro, depois da bloqueante resolvida** (com `equipment_id` = `<id>` resolvido). Ordem da decisão 1:

```
cadastrar_exercicio  (idempotency_key nova)
 1. POST  /exercises                              {name, ..., is_active: 0}            -> exercise_id <id>
 2. PUT   /muscle-contributions/<id>/<grupo>  x7  {role, stimulus_weight, fatigue_weight}
 3. GET   /exercises/<id>/external-mappings        (verificação)
 4. POST  /exercises/<id>/external-mappings        {provider: AMAZFIT, external_name: "Hack Squat", notes: "Amazfit aproximado"}   (só se não existir)
 5. PUT   /exercises/<id>                          {execution_description: "..."}
 6. PUT   /exercises/<id>                          {is_active: 1}                       (reclassifica)
 7. POST  /equipment-exercises                     {equipment_id: <id>, exercise_id: <id>, load_convention: null}
 8. GET   /exercises/<id>                          (conferência)
```

**Resposta final:**

```json
{"status": "ok", "exercise_id": "<id>", "passos_concluidos": ["1..8"], "passos_pendentes": []}
```

Antes do passo 4, a verificação do passo 3 mostra se o mapeamento já existe. Se existir, o passo não é repetido e entra em `passos_concluidos` com a nota "já gravado".

## 9. Exemplo: duplicar "Supino inclinado com halteres" mudando a inclinação para 30°

Chamada: `duplicar_exercicio` com `exercise_id: <id>` e `alteracoes` nas chaves do MuscleFit (ilustrativo; os textos reais vêm de GET `/exercises/<id>`):

```json
{"exercise_id": "<id>",
 "alteracoes": {"name": "Supino inclinado 30° com halteres",
                "trajectory": "<texto com a inclinação ajustada para 30°>",
                "execution_description": "<texto com a inclinação ajustada para 30°>",
                "keywords": ["supino inclinado 30", "incline dumbbell press 30"]}}
```

Passos:

| O que é copiado | De onde (leitura) | Observação |
|---|---|---|
| Campos biomecânicos (`body_position`, `movement`, `primary_joint`, `resistance_vector`, `biomechanical_pattern`) | GET `/exercises/<id>` | Copiados sem alteração |
| `trajectory` e `execution_description` | GET `/exercises/<id>` | **Exigem revisão**: o texto de inclinação precisa ser ajustado |
| Contribuições (papel e pesos) | GET `/exercises/<id>` (`muscle_contributions`) | Copiadas |
| Equipamentos com `load_convention` | GET `/equipment-exercises?exercise_id=<id>` | Copiados, por último (decisão 1). Sincroniza academias |
| `is_unilateral`, `is_compound`, `default_measure`, `laboral` | GET `/exercises/<id>` | Copiados |
| `name` | — | **Exige revisão**: nome novo é obrigatório. Homônimo bloqueia (seção 10) |
| `keywords` | — | **Exigem revisão** (keywords iguais às do original fariam a cópia casar os mesmos lançamentos; o aviso vem da busca, seção 7.3) |
| Aliases e mapeamentos Amazfit | — | **Não** copiados por padrão; só se pedidos |
| Histórico, progressão, IDs legados, vínculos com fichas | — | **Nunca** copiados |

Resultado:

- O original é só lido (GET). Nenhuma escrita nele.
- A cópia segue o mesmo fluxo do cadastro (prévia, passos 1 a 8).
- Em `buscar_exercicios_catalogo` com "supino inclinado", aparecem o original e a cópia (a busca faz `LIKE` sobre o nome).

## 10. Cenários

| Cenário | Entrada | Resposta | Gravou? |
|---|---|---|---|
| Variante já existe (mesmo nome, ignorando acento e caixa) | cadastrar "Leg Press 45°" já existente | `bloqueantes`: nome já existe; `bloqueado` | Não |
| Homônimo inativo | cadastrar com o nome de um inativo | `bloqueado`. Só segue com `retomar_exercise_id` explícito, que bate com o nome (decisão 4) | Não |
| Nome parecido | "Leg Press 40" quando existe "Leg Press 40°" | Aviso na prévia (busca); o usuário decide, e a IA gera nova prévia | Não |
| ID inválido | duplicar `exercise_id: 999999` | 404 `nao_encontrado` na leitura | Não |
| Campos biomecânicos ausentes | cadastrar sem `movement` | Aviso na prévia (não bloqueia). A gravação segue; se a coluna não aceitar NULL, o POST falha sem escrita (seção 13, ponto 2) | Depende da coluna |
| Texto acima do tamanho | `movement` com 130 caracteres | `bloqueantes`; `bloqueado` | Não |
| Equipamento inexistente | `equipment.name` não resolvido | `bloqueantes` com o nome; `bloqueado` | Não |
| Cliente com token read | qualquer escrita | 403 da camada MCP antes da rota | Não |
| Token write sem `admin.catalogos` | cadastrar | 403 da rota; registro com status 403 no `mcp_write_log` | Não |
| Falha no meio | cadastro interrompido após o passo 4 | `parcial` com `exercise_id` e `passos_pendentes` (orçamento de 20 s, seção 7.4). Retomada por `retomar_exercise_id` com chave nova. Se a resposta se perdeu, ver a lacuna da seção 7.4 | Parcial |
| Chave repetida com outros argumentos | mesma `idempotency_key`, outro rascunho | 409 `argumentos_diferentes` | Não |

## 11. Regras dos motores

- A camada MCP não cria regra nem limiar de motor. Faixas e validações são as das rotas (seção 7.1).
- Donos citados em [FONTES_DA_VERDADE.md](../motores/FONTES_DA_VERDADE.md): pesos por papel em `muscle_contribution_resolver` (linha 69); fadiga prévia em `domain/prior_fatigue` (linhas 138, 333); volume em `intelligence/methodology_volume` (linhas 290, 297).
- O plano não cria cálculo de volume, fadiga ou prescrição. Os pesos do rascunho são dados do catálogo, validados pela rota de contribuição.
- Guarda: `api/tests/unit/test_guarda_fontes_da_verdade.py`. Deve continuar verde na implementação (a allowlist só encolhe).
- Pontos de matching (matcher de reclassificação) ficam no dono `exercise_mapping_canonical.py`. A camada MCP não replica o matcher (decisão 6).

## 12. Fora de escopo

- Qualquer mudança de tabela, migração ou rota (decisão 1).
- Ferramentas da etapa 4 (seção 5.4).
- Criação de grupo muscular e de equipamento pelo MCP.
- Geração de descrição por IA pelo MCP.
- Histórico permanente de auditoria das rotas de catálogo.
- Concorrência otimista no catálogo (sem `version`).
- Cadastro de aliases na etapa 2 (só na 3).

## 13. Pontos a verificar na implementação

Só o que depende de dado real ou de leitura não feita. As decisões já tomadas estão na seção 2.1.

1. **Status real do POST de mapeamento repetido.** O INSERT em `exercise_catalog_admin.py:686-703` não trata a UK `(exercise_id, provider, external_name)`. O erro esperado é 500, não 409. O plano evita o POST repetido (GET antes), mas o status real precisa de teste.
2. **Tamanho e `sql_mode`.** As colunas têm 120 e 160 caracteres (`002_reestruturacao.sql:36-42`), e a rota não valida tamanho. Confirmar o `sql_mode` e o erro produzido. Confirmar também se as colunas biomecânicas aceitam NULL: a decisão 8 deixou a ausência como aviso, e se a coluna não aceitar NULL, o cadastro falha sem escrita.
3. **Equipamento e grupos do exemplo no banco.** "Máquina Leg Press 40° Plate-Loaded" e os 7 grupos do exemplo aparecem no seed das migrações (`001_schema.sql:985-1057`), mas o estado atual do banco não foi lido. Conferir com SELECT em DEV e em produção (leitura autorizada), ou com `listar_grupos_musculares` e `listar_equipamentos`.
4. **Busca sem aliases e teto de 3 MB.** `GET /exercises` não busca em aliases (`exercise_catalog_admin.py:168-181`) e devolve `ec.*`, com textos longos. `sugestoes_campos_biomecanicos` pagina, mas a resposta de cada ferramenta tem teto de 3 MB (`mcp_server.py:99`). Medir com ~540 exercícios.
5. **UK de `exercise_aliases`.** `uq_exercise_aliases_alias` (`001_schema.sql:1132`) pode ter sido alterada. Confirmar antes da etapa 3.
6. **`MISSING_RECLASSIFY_LIMIT`.** A reclassificação usa `reclassify_exercises(only_missing=True)` com esse limite (`exercise_mapping_canonical.py:480-501`). Confirmar o valor e se ele limita os lançamentos processados por escrita.

## 14. Testes previstos por etapa

Regra do projeto: agentes rodam só testes unitários antes de publicar. Integração roda no CI (`ci-completo`).

| Etapa | Testes unitários (com fakes) |
|---|---|
| 1 Leituras | Formato compacto de cada leitura; paginação de `sugestoes_campos_biomecanicos`; 404 propagado; token `read` lê |
| 2 Prévia | Resolução de grupos e equipamento por nome (fake de GET `/muscle-groups` e `/equipment`); bloqueantes; avisos da busca sem gravação; `valores_novos`; tamanhos; prévia com token `read` |
| 2 Cadastro | Ordem dos passos (fake de rotas); `parcial` com ID; retomada com `retomar_exercise_id`; homônimo inativo sem ID explícito bloqueia; verificação de mapeamento antes de criar (sem POST repetido); orçamento de 20 s devolve `parcial`; idempotência (mesma chave, mesmo corpo) |
| 2 Duplicação | Original só lido (asserção de nenhuma chamada de escrita sobre o ID original); campos copiados e revisão; alias e mapeamento não copiados |
| 3 Manutenção | Diferenças na prévia; PUT parcial |
| Transversal | `mcp_server` `_visible` (403 read); `_write` com rota negada (403 registrado); guarda de motores verde |

Teste de regra do motor: nenhum teste novo de cálculo, porque a camada não calcula.

## 15. Documentação a atualizar na implementação

- `docs/mcp/CONECTAR.md`: novas ferramentas (seções 3.1 e 3.2), erros de cadastro (`parcial`, `bloqueado`) e a retomada com `retomar_exercise_id` (decisão 10).
- ADR novo sobre o contrato de catálogo pelo MCP (decisão 10).
- `docs/CODEBASE_MAP.md` não é alterado (decisão 10).

## 16. Impacto em produção

**Nenhum neste PR.** Só documentação. Nenhuma migração, rota ou regra muda. Na implementação, a seção 7 e os pontos 1 a 6 da seção 13 devem ter o impacto medido em produção (leitura, sem escrita) antes da promoção.
