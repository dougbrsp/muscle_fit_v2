# Plano MCP: cadastro e duplicação de exercícios canônicos (issue #453)

Status: **proposta (somente plano)**. Nenhuma linha de código, migração, tabela ou rota existente muda neste PR. Revisado em 05/12: o cadastro e a duplicação passam a usar **rotas novas de API** (seção 2.2).
Branch: `docs/plano-453-rotas-novas`. Exemplo real: [exemplos/NOME_GRUPOS_Leg_Press_40.md](exemplos/NOME_GRUPOS_Leg_Press_40.md).
Base: ADRs [0051](../adr/0051-servidor-mcp-token-pessoal.md) (token e leitura), [0052](../adr/0052-mcp-escrita-idempotencia.md) (escrita, idempotência, auditoria), [0053](../adr/0053-mcp-treino-ao-vivo.md) (ferramentas com ação), [0055](../adr/0055-mcp-resposta-compacta.md) (formato compacto).
ADR novo a criar na implementação: próximo número após o 0057 (último indexado), sobre o contrato de catálogo por rotas novas e MCP fino.
Motores: [FONTES_DA_VERDADE.md](../motores/FONTES_DA_VERDADE.md) e a guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`.

## 1. Objetivo e escopo

A IA deve cadastrar um exercício **canônico** a partir da classificação `NOME_GRUPOS` (sem o usuário redigitar cada campo) e **duplicar** um exercício existente como **variante**: novo ID, original intacto, sem copiar histórico, progressão ou vínculos com fichas.

Como: duas rotas novas de API (`POST /exercises/import` e `POST /exercises/{exercise_id}/duplicate`), cada uma com prévia (`dry_run=true`), e quatro ferramentas MCP finas que as chamam 1:1. Leituras, manutenção e a etapa de avaliação à parte continuam como na seção 7.

Fora deste PR: qualquer alteração de código, tabela, migração ou rota existente.

## 2. Decisões do usuário e como o plano as atende

| # | Decisão | Como o plano atende |
|---|---|---|
| 1 (05/12, substitui "não alterar a aplicação") | Usar rotas NOVAS de API para cadastro e duplicação. Sem migração, sem alterar tabelas, sem mudar as rotas existentes. | Duas rotas novas (seção 4). As rotas atuais continuam iguais; os helpers extraídos mantêm o comportamento (seção 3.2). |
| 2 | Campos biomecânicos em texto livre com sugestões; valor novo aceito e destacado na prévia. | `sugestoes_campos_biomecanicos` (etapa 1); `valores_novos` na prévia. |
| 3 | Músculos individuais sem tabela nova. | **Revogada pela decisão 5:** músculos não são gravados em lugar nenhum. |
| 4 | Entrega: este documento e resumo na issue. | Este arquivo. |
| 5 (05/12, obrigatória) | "Quem manda no formato é sempre o MuscleFit. Ignore o que existe no NOME_GRUPOS e não existe no MuscleFit." | O contrato de entrada são os campos do MuscleFit (seção 5). Campos só do NOME_GRUPOS ficam fora. Faixa de pesos = a da rota (0,0 a 2,0). |

### 2.1 Decisões de desenho (Tech Lead, revisadas)

1. **Transação única.** Toda a gravação de cadastro ou duplicação roda numa conexão, com um único commit. Falha em qualquer passo = nenhuma linha gravada. Ressalva: o espelho legado de vínculo (`_mirror_create_legacy`) é melhor-esforço e nunca levanta (`equipment_exercises.py:256-303`); a falha dele vira aviso, não rollback.
2. **Reclassificação uma vez, depois do commit.** `reclassify_after_catalog_change` roda após o `COMMIT`, uma vez por chamada (`exercise_mapping_canonical.py:480-501`). Ele abre as próprias conexões, por isso não pode rodar dentro da transação.
3. **Ordem sem inativo.** Como a gravação é atômica e a reclassificação só roda após o commit, o exercício entra **ativo** direto. A ordem inativo→ativo da versão MCP-only deixa de existir. O vínculo de equipamento exige exercício ativo (`equipment_exercises.py:371`), e a transação já vê a linha nova.
4. **`load_convention`:** ausente = NULL = carga total (`equipment_exercises.py:137-162`; convenção "carga sempre TOTAL").
5. **`reviewed_by` da `execution_description`:** é o dono do token, porque o usuário aprovou a prévia (`exercise_description_service.py:238`).
6. **Prévia consulta o dono da regra.** O efeito na reclassificação é calculado pela função do dono `exercise_mapping_canonical.py` (seção 4.3), nunca replicado na camada MCP.
7. **Texto acima do tamanho da coluna:** a prévia mostra como **aviso**, conforme o briefing. Divergência: a gravação recusa com 422, porque truncar em silêncio não é aceitável. Se a prévia deve bloquear, a classificação muda (decisão do usuário, ver seção 17, ponto 2).
8. **Bloqueantes da prévia:** nome já existente (ativo ou inativo, pelo UNIQUE de `exercise_catalog.name`); nenhuma contribuição PRIMARY; mais de uma PRIMARY no payload (ponto a confirmar, seção 17); grupo muscular ou equipamento não encontrado (o MCP não cria grupo nem equipamento); mapeamento ou alias repetido no próprio payload. Campo biomecânico ausente é aviso.
9. **Sugestões biomecânicas:** até 50 valores distintos por campo, os mais usados.
10. **Idempotência:** a do MCP (`mcp_write_log`) continua. Repetir o cadastro com o mesmo nome dá 409 (seguro). Não há retomada parcial, porque não há estado parcial.

### 2.2 Troca de decisão (05/12): de MCP-only para rotas novas

- **Antes:** nenhuma rota nova. O MCP orquestrava cerca de 12 chamadas de escrita (ordem inativo→ativo, `retomar_exercise_id`, orçamento de 20 s, resposta `parcial`).
- **Agora:** rotas novas de API. Porquê:
  - **transação única:** tudo ou nada no banco, sem estado parcial para retomar;
  - **reclassificação uma vez**, após o commit, em vez de a cada uma das ~12 escritas;
  - **prévia consulta o dono** da regra do matcher, em vez de a camada MCP adivinhar;
  - **validação estrita no backend** (pydantic com `extra=forbid`), com as mesmas funções de regra das rotas atuais;
  - **chamada curta:** uma requisição dentro do prazo de 25 s, em vez de uma cadeia de 12;
  - **MCP fino 1:1:** nenhuma regra nova na camada MCP.
- **Removido com a troca:** ordem inativo→ativo; `retomar_exercise_id`; orçamento de 20 s e resposta `parcial`; a lacuna do 504 sem corpo (ver seção 7.4); avisos de reclassificação só pela busca.

## 3. Fatos verificados no código

### 3.1 Fatos gerais

| Fato | Onde |
|---|---|
| `POST /exercises` insere as colunas básicas, aceita `is_active` (default true) e não grava `execution_description`. Duplicata de nome vira 409. | `exercise_catalog_admin.py:212-263` |
| `PUT /exercises/{id}` é parcial. `execution_description` passa por `store_manual_text`, que marca revisão do dono do token. | `exercise_catalog_admin.py:266-358`; `exercise_description_service.py:238-271` |
| `name` é `UNIQUE` (`uq_exercise_catalog_name`), em `utf8mb4_0900_ai_ci` (ignora acento e caixa). O default do schema é esse. | `db/migrations/002_reestruturacao.sql:47`; `001_schema.sql:4` |
| Tamanhos: `body_position`, `movement`, `trajectory`, `resistance_vector` = VARCHAR(120); `biomechanical_pattern`, `primary_joint` = VARCHAR(160); `keywords` = TEXT. | `002_reestruturacao.sql:36-42` |
| `exercise_catalog` não tem coluna de criador. | `002_reestruturacao.sql:33-48` |
| `exercise_external_mappings`: UK `(exercise_id, provider, external_name)`. O POST **não trata** a duplicata da UK. | `002_reestruturacao.sql:80`; `exercise_catalog_admin.py:686-709` |
| `keywords` é texto (TEXT), separado pelo matcher com `split_values`. Não é lista. | `exercise_catalog_admin.py:243`; `exercise_mapping_canonical.py:131, 265` |
| Contribuições: upsert por `(exercise_id, muscle_group_id)`; `stimulus_weight` e `fatigue_weight` entre 0,0 e 2,0; papéis de `_MUSCLE_CONTRIBUTION_ROLES` (PRIMARY, SECONDARY, STABILIZER). A rota **não** impede duas PRIMARY. | `exercise_mapping_catalog.py:1181-1193, 1235-1266` |
| `_upsert_role_contribution` (um peso, um papel, desativa o anterior) e `_upsert_amazfit_external_mapping` (sem `notes` nem `external_id`) são **legados**: não servem ao contrato novo. | `exercise_mapping_catalog.py:209-252, 255-291` |
| `POST /equipment-exercises` é upsert pela UK `(equipment_id, exercise_id)` e **exige** `exercise_catalog.is_active = 1` (404 caso contrário). Grava o espelho legado e chama `sync_gym_equipment_for_equipment`. | `equipment_exercises.py:349-418`; `:546` (rota) |
| `load_convention`: campo ausente preserva; `null` ou vazio = NULL (total); valor inválido = `ValueError`. | `equipment_exercises.py:137-162` |
| `GET /exercises/{id}` agrega aliases, mapeamentos, contribuições e equipamentos (só ativos). Equipamentos **sem** `load_convention`. | `exercise_catalog_admin.py:495-567` |
| `GET /exercises`: busca por nome, keywords, movement, biomechanical_pattern e description (**não** aliases). `limit` até 1000. Devolve `ec.*`. | `exercise_catalog_admin.py:154-209` |
| Reclassificação roda depois do COMMIT de cada escrita de catálogo. Só mexe em `exercises.mapping_id IS NULL`. Pool: exercício ativo com grupo PRIMARY fora de "Outros". | `exercise_mapping_canonical.py:186-245, 289-323, 480-501` |
| Teto da reclassificação: `MISSING_RECLASSIFY_LIMIT = 20000` por chamada; página de 1000. | `exercise_mapping_canonical.py:154, 158` |
| `reclassify_exercises` aceita `query_fn` e `execute_fn` injetados. Conta casamentos de qualquer exercício e corta `examples` em 20. | `exercise_mapping_canonical.py:332-341, 466-477` |
| O matcher é `match_mapping(original, mapped, mappings)`, com `needle in key` e `key in needle` (chave ≥5 em nomes e ≥6 em keywords). Nome, aliases e nomes Amazfit entram como chaves fortes. | `exercise_mapping_canonical.py:289-323` |
| O mesmo matcher serve à sessão: `resolve_mapping_id` chama `match_mapping`. | `services.py:313` |
| **O matcher e a reclassificação não aparecem em `FONTES_DA_VERDADE.md`** (busca por `exercise_mapping_canonical`, `match_mapping` e `reclassif` sem resultado). Precisam de linha no mapa (seção 12). | `docs/motores/FONTES_DA_VERDADE.md` |
| `GET /muscle-groups` e `POST /muscle-groups`: router com prefixo `/muscle-groups` (`exercise_mapping_catalog.py:869`); criação em `create_muscle_group` (`:1018`). Resolução por nome é igualdade pelo collation. | `exercise_mapping_catalog.py:869, 1018` |
| `GET /equipment` (catálogo global) e `POST /equipment`. `uq_equipment_name`. | `gyms.py:539, 569`; `001_schema.sql:186` |
| Escrita MCP: reserva em `mcp_write_log` (TTL 24 h), executa, depois `complete`. Mesma chave e mesmos argumentos devolvem o resultado gravado. Argumentos diferentes = 409. | `mcp_write_log.py:21-27, 109-160`; `mcp_server.py:1371-1418` |
| Timeout de 25 s para a ferramenta inteira, por `asyncio.wait_for`. | `mcp_server.py:95, 1128-1138` |
| Tool de escrita = método diferente de GET. Todo POST exige `idempotency_key` e passa pelo `mcp_write_log`. | `mcp_server.py:154-156, 1434` |
| O despacho de escrita passa query vazia (`""`) para a rota. Query string não chega à rota em escrita. | `mcp_server.py:1405` |
| Token `read`: a tool de escrita fica invisível e a chamada devolve 403 antes da rota. | `mcp_server.py:1346-1347, 1429-1433` |
| Um POST interno de token MCP sem a marca de escrita é recusado (`MCP_READ_ONLY_DETAIL`). Só o despacho de escrita de token `write` publica a marca. | `security.py:325-343, 479`; `mcp_server.py:918` |
| `_tool_result` copia para `structuredContent` só `status`, `category`, `detail`, `motivo` e `atual`. Qualquer outra chave da resposta de erro some. | `mcp_server.py:1183-1203` |
| `_detail_text` corta o detalhe em 500 caracteres quando ele não é texto. | `mcp_server.py:1158-1164` |
| Validador de parâmetro: `kind` = int, number, bool, date, enum, str, text, items e quick. Não existe tipo objeto livre. `_validate_object` só aceita escalares. | `mcp_server.py:128-138, 218-232, 269-316` |
| Parâmetro `in_body` vai para `body[p.name]`: o nome do parâmetro vira chave do corpo. Um objeto que é o corpo inteiro não cabe nesse caminho. | `mcp_server.py:180-206` |
| Os validadores atuais levantam `HTTPException` um por vez, com status diferentes. | `exercise_catalog_admin.py:68-78` (400), `:92-114` (400); `exercise_mapping_catalog.py:1185-1191` (422); `equipment_exercises.py:369-390` (404/503) |
| Os PUTs de catálogo usam `with _connect() as conn`. Em Data API, `__exit__` faz commit sem exceção e rollback com exceção. | `db_dataapi.py:935-942`; `exercise_catalog_admin.py:223, 275` |
| O transaction helper existe nos dois backends. | `db_dataapi.py:802-1007` (`Connection.rollback`, `transaction()`); `db_pymysql.py:243-317` |
| `sync_gym_equipment_for_equipment` e `sync_gym_equipment_for_gym` não fazem commit nem abrem conexão: usam a conexão recebida. | `gym_equipment_sync.py:237-255` (grep sem resultado para `commit(`, `get_conn(`, `_connect(`, `rollback(`) |
| Rotas de catálogo não chamam `log_event`. `log_event` está em `observability` e é usado em outros módulos. | grep em `exercise_catalog_admin.py`, `exercise_mapping_catalog.py`, `equipment_exercises.py` |
| Guarda de cobertura de rotas: dict `ROTAS_NOVAS_POS_RETRATO` (`rota -> (permissão, ação)`). A paridade importa esse dict. | `tests/unit/test_access_guarda_cobertura_rotas.py:164`; `test_access_paridade_guards.py:101` |

### 3.2 Reuso por conexão (gravação dentro da transação)

| Função | Recebe conexão ou cursor hoje? | Ação |
|---|---|---|
| `upsert_equipment_exercise(conn, ...)` | **Sim** (`equipment_exercises.py:349`). Usa `conn.cursor()` e `sync_gym_equipment_for_equipment(conn, ...)`. | Sem refatoração. Efeitos colaterais dentro da transação: sync de academias (`gym_equipment_sync.py:237`) e espelho legado (`:256-303`, melhor-esforço). |
| `store_manual_text(cursor, ...)` | **Sim** (`exercise_description_service.py:238`). | Sem refatoração. |
| `_store_default_measure(cursor, ...)` e `_store_laboral(cursor, ...)` | **Sim** (`exercise_catalog_admin.py:81, 117`). | Sem refatoração. |
| INSERT de exercício | **Não**: inline em `create_exercise` (`:226-263`). | Extrair `inserir_exercicio(cursor, campos) -> id`. `create_exercise` chama o helper e mantém o 409. |
| Gravação de contribuição | **Não**: inline em `upsert_muscle_contribution` (`exercise_mapping_catalog.py:1252-1266`). | Extrair `gravar_contribuicao(cursor, exercise_id, muscle_group_id, role, stimulus_weight, fatigue_weight)`. A rota chama o helper. Não reaproveitar `_upsert_role_contribution` (`:209`). |
| INSERT de mapeamento externo | **Não**: inline em `create_exercise_external_mapping` (`:686-709`). | Extrair `inserir_mapeamento_externo(cursor, exercise_id, item)`. |
| INSERT de alias | **Não**: inline em `create_exercise_alias` (`:606-623`). | Extrair `inserir_alias(cursor, exercise_id, alias, source)`. |
| Leitura de `GET /exercises/{id}` (duplicação) | **Não**: inline (`:495-567`). | Extrair `ler_exercicio_completo(cursor, exercise_id)`. A rota `GET` chama o helper. |
| Validadores (`clean_default_measure` 400, `clean_laboral_fields` 400, `_clean_contribution_weight` 422) | Levantam `HTTPException` direto. | Extrair o núcleo puro, que levanta `ValueError`. A rota atual converte para o mesmo status e o mesmo `detail`. A rota nova coleta as mensagens numa lista (seção 5.5). |
| `normalize_load_convention_field` e `normalize_notes` | Já levantam `ValueError`. | Reuso direto. |

A regra de cada validador continua **uma só** (no dono): a rota nova chama o mesmo núcleo. A conversão de status fica na borda de cada rota.

### 3.3 Transação e rollback

- **Data API** (`db_dataapi.py`): `Connection.__init__` abre a transação (`_begin`, `:819-820`). `commit()` e `rollback()` existem (`:838-852`). `__exit__` faz commit sem exceção e rollback com exceção (`:935-942`). A função `transaction()` faz o mesmo com `contextmanager` (`:998-1007`).
- **pymysql** (`db_pymysql.py`): `Connection.commit()`, `rollback()` e `__exit__` (`:243-264`); `transaction()` (`:311-317`).
- Conclusão: a atomicidade já é a do `with _connect() as conn`. Todas as escritas da rota nova usam **a mesma** conexão, e o commit é o do fim do `with`.

### 3.4 Matcher e reclassificação

- Pool: `load_mapping_rows` (`exercise_mapping_canonical.py:185-286`) lê exercícios ativos, descarta grupo PRIMARY "Outros" e monta `strong_keys` (nome, aliases, nomes Amazfit) e `weak_keys` (keywords). Usa `query` (uma conexão por consulta).
- Casamento: `match_mapping(original_name, None, mappings)` (`:289-323`) recebe o pool já montado. A ordem de decisão é a do código.
- Reclassificação: `reclassify_exercises(only_missing=True)` (`:332-477`) lê os `mapping_id IS NULL` e grava com `execute_fn`. `examples` para em 20 (`:443`).
- Os trechos de linhas acima são os que a seção 4.3 reaproveita. Nenhum deles é replicado na camada MCP.

## 4. Rotas novas (contrato)

### 4.1 `POST /exercises/import` (cadastro)

- Permissão: `admin.catalogos` / `editar` (`require_permission`), como as rotas de escrita atuais.
- Corpo: modelo pydantic com `extra="forbid"`, formato MuscleFit (seção 5.1).
- Parâmetro de consulta: `dry_run` (bool, default `false`). Com `true`, faz a mesma validação e a mesma resolução, **não grava** e devolve a prévia (seção 4.3).
- Resposta de gravação: 200 com `status: "ok"`, o exercício criado e os IDs gravados.
- Erros: 409 se o nome já existe; 422 com pendências (lista estruturada, seção 5.5); 403/401 padrão.

### 4.2 `POST /exercises/{exercise_id}/duplicate` (variante)

- Permissão: `admin.catalogos` / `editar`.
- Corpo: `name` obrigatório, mais sobrescritas parciais no mesmo formato do import (seção 5.4). Campos omitidos são copiados do original.
- Flags: `copy_external_mappings` (default `false`) e `copy_aliases` (default `false`).
- Parâmetro de consulta: `dry_run` (default `false`), com o mesmo comportamento de 4.1.
- O original é **só lido** (`ler_exercicio_completo`). Não há escrita nele.
- Erros: 404 se o original não existe (`Exercício não encontrado.`, como em `_require_exercise_exists`, `exercise_catalog_admin.py:143-146`); 409 se o nome existe; 422 com pendências.

### 4.3 Prévia (`dry_run=true`) e a escolha entre (a) e (b)

Duas formas possíveis:

- **(a) Validação pura com leituras.** Nada é gravado. Faz a validação, a resolução de nomes e a checagem de duplicata por `SELECT`. O efeito na reclassificação sai de uma função pura nova no dono (abaixo).
- **(b) Executar na transação e fazer rollback.** Roda a gravação inteira e depois chama `rollback`. Reaproveita a própria gravação, então pega erro de constraint do banco.

**Recomendação: (a).** Motivos:
- (b) é tecnicamente viável (`transaction()` e `rollback()` existem, seção 3.3), mas dobra o custo da chamada e roda o sync de academias e o espelho legado sem necessidade. O AUTO_INCREMENT é consumido a cada prévia.
- A estimativa de reclassificação precisa do pool **com o rascunho**. Antes da gravação, o rascunho não existe no banco. Em (b), o `query_fn` veria a linha, mas a leitura de até 20000 lançamentos cairia dentro da transação, sob o prazo de 25 s.
- Em (a), o `load_mapping_rows` lê só o que já está no banco, e o rascunho entra como uma linha extra do pool.
- O custo de (a): erros de constraint do banco (UK de mapeamento, tamanho de coluna em modo estrito) só aparecem na gravação real. A gravação é atômica, então o erro não deixa lixo.

**Função nova no dono** (`exercise_mapping_canonical.py`), a ser criada na implementação:

- `linha_do_pool(...)`: extraída de `load_mapping_rows` (`:241-284`). Monta a linha do pool a partir de campos já lidos. Usada pelo `load_mapping_rows` e pelo rascunho. Mesma regra nos dois casos (inclui o descarte de "Outros").
- `candidatos_de_reclassificacao(linha_do_rascunho, lancamentos_sem_vinculo, pool) -> dict`: pura. Para cada lançamento sem vínculo, roda `match_mapping(original, None, pool + [linha_do_rascunho])`. Conta os que casariam com o rascunho e não casam sem ele. Limita o teto de exemplos. Usa o mesmo `MISSING_RECLASSIFY_LIMIT` (20000, `:158`).
- A leitura dos lançamentos fica numa função de leitura separada (`SELECT id, original_name FROM exercises WHERE mapping_id IS NULL LIMIT 20000`), para a função pura ser testável sem banco.
- Registro: uma linha nova em `docs/motores/FONTES_DA_VERDADE.md` para o matcher de catálogo canônico (dono `exercise_mapping_canonical.py`). A guarda deve continuar verde.

A camada MCP e as rotas novas **não** reimplementam `needle in key`, o tamanho de chave nem a ordem de confiança. Quem chama `candidatos_de_reclassificacao` é a rota.

**Saída da prévia (sem gravação):**

- `status: "previa"` com HTTP 200. O corpo tem as pendências. Não é 422, porque o MCP corta o detalhe de erro em 500 caracteres (seção 3.1).
- `bloqueantes`, `avisos`, `valores_novos`, `resolvido`, `plano_de_chamadas` e `estimativa_reclassificacao` (seção 5.3).

### 4.4 Ordem de gravação (uma transação)

1. Validar tudo: pydantic (estrutura) e os núcleos de validação (regra). Juntar as pendências. Se houver, 422 e nada gravado.
2. Checar o nome: `SELECT` por nome (collation). Se existe, 409 com `atual` (id, nome, ativo).
3. `inserir_exercicio` (ativo). Depois `_store_default_measure` e `_store_laboral`.
4. Contribuições: `gravar_contribuicao` para cada linha. Os grupos já foram resolvidos no passo 1 por nome.
5. Mapeamento externo: `inserir_mapeamento_externo` (a UK do payload já foi checada no passo 1).
6. Aliases: `inserir_alias`, se houver.
7. Execução: `store_manual_text(cursor, id, texto, reviewer_user_id=token)`, se houver.
8. Vínculos de equipamento: `upsert_equipment_exercise(conn, equipment_id, exercise_id, load_convention=..., load_convention_provided=...)`. Por último, porque exige o exercício ativo (`equipment_exercises.py:371`) e sincroniza academias dentro da transação.
9. `COMMIT` (saída do `with`).
10. `reclassify_after_catalog_change("catalog.import")`, **uma vez**, fora da transação.
11. `log_event("catalog.import", ...)` sem conteúdo livre (seção 9.5).

Na duplicação, os passos 3 a 8 usam os valores do original (lidos com `ler_exercicio_completo`) e as sobrescritas do corpo. O passo 10 usa `"catalog.duplicate"`.

## 5. Contratos JSON

### 5.1 Corpo de `POST /exercises/import` (formato MuscleFit)

```json
{
  "exercise": {
    "name": "Leg Press 40°",
    "body_position": "<texto, até 120>",
    "movement": "<texto, até 120>",
    "trajectory": "<texto, até 120>",
    "biomechanical_pattern": "<texto, até 160>",
    "primary_joint": "<texto, até 160>",
    "resistance_vector": "<texto, até 120>",
    "keywords": "leg press 40, 40 degree leg press",
    "is_unilateral": false,
    "is_compound": true,
    "default_measure": null,
    "...campos laborais (nomes de domain/laboral.py, CATALOG_FIELDS)": null
  },
  "execution_description": "<texto de execução>",
  "contributions": [
    {"muscle_group_name": "Anterior de coxas", "role": "PRIMARY", "stimulus_weight": 1.0, "fatigue_weight": 0.9}
  ],
  "external_mappings": [
    {"provider": "AMAZFIT", "external_name": "Hack Squat", "notes": "Amazfit aproximado"}
  ],
  "equipment": [
    {"equipment_name": "Máquina Leg Press 40° Plate-Loaded"}
  ],
  "aliases": []
}
```

Regras do contrato:

- `contributions[]`: exatamente um de `muscle_group_id` ou `muscle_group_name`. Nome resolvido no servidor por igualdade (collation). Grupo inexistente = bloqueante. Nunca cria grupo.
- `equipment[]`: exatamente um de `equipment_id` ou `equipment_name`. Campo `load_convention` opcional (ausente = NULL = total). `is_preferred` **fica fora** do contrato: `upsert_equipment_exercise` não recebe esse campo (ponto 11, seção 17).
- `external_mappings[]`: `provider`, `external_name` obrigatórios; `external_id` e `notes` opcionais. `notes` com até 500 (`NOTES_MAX_LENGTH`, `equipment_exercises.py`).
- `aliases[]`: lista de textos. Repetido no próprio payload = bloqueante.
- `keywords`: texto (TEXT), não lista.
- Campos da classificação sem destino no MuscleFit: **ignorados pelo MCP** e fora do contrato: `primary_muscles`, `secondary_muscles`, `stabilizers`, `primary_group`, `secondary_group`, `mapping_status`, `source` e "Observações para o MuscleFit". Se vierem no corpo, o pydantic os recusa (`extra="forbid"`): quem traduz do NOME_GRUPOS não os envia.
- Tamanhos das colunas: `resistance_vector`, `body_position`, `movement`, `trajectory` = 120; `biomechanical_pattern`, `primary_joint` = 160 (seção 3.1).

### 5.2 Resposta de gravação (200)

```json
{"status": "ok", "item": {"id": "<id>", "name": "Leg Press 40°", "is_active": true},
 "gravado": {"contributions": 7, "external_mappings": 1, "equipment": 1, "aliases": 0},
 "reclassificacao": {"processed": "<n>", "updated": "<n>", "written": "<n>"}}
```

### 5.3 Resposta da prévia (`dry_run=true`, 200)

```json
{"status": "previa",
 "bloqueantes": [{"campo": "equipment[0]", "motivo": "não encontrado: Máquina Leg Press 40° Plate-Loaded"}],
 "avisos": [{"campo": "exercise.name", "tipo": "busca_existente", "termo": "Leg Press 40°", "encontrados": ["<id> ..."]},
            {"campo": "exercise.movement", "tipo": "texto_acima_do_tamanho", "limite": 120, "tamanho": 130}],
 "valores_novos": [{"campo": "trajectory", "valor": "<texto>"}],
 "resolvido": {"contributions": [{"muscle_group_name": "Anterior de coxas", "muscle_group_id": "<id>"}], "equipment": [{"equipment_name": "...", "equipment_id": null}]},
 "estimativa_reclassificacao": {"lancamentos_sem_vinculo_analisados": "<n>", "capturariam": "<n>", "exemplos": [{"id": "<id>", "original_name": "..."}], "teto": 20000},
 "plano_de_chamadas": ["INSERT exercise_catalog (ativo)", "contribuições x7", "mapeamento externo x1", "vínculo de equipamento x1", "COMMIT", "reclassificação x1"]}
```

Os valores acima são ilustrativos. Os reais vêm das leituras e do matcher.

### 5.4 Corpo de `POST /exercises/{exercise_id}/duplicate`

```json
{"name": "Supino inclinado 30° com halteres",
 "exercise": {"trajectory": "<texto com a inclinação 30°>",
              "keywords": "supino inclinado 30, incline dumbbell press 30"},
 "execution_description": "<texto com a inclinação 30°>",
 "copy_external_mappings": false,
 "copy_aliases": false}
```

- `exercise`: sobrescritas parciais. Campo omitido = valor do original.
- `contributions` e `equipment`: se omitidos, são copiados do original. Se enviados, **substituem** a cópia.
- `execution_description`: se omitido, é copiado do original. Se enviado, passa por `store_manual_text`.
- Nunca copiados: histórico, progressão, IDs legados, vínculos com fichas, `reviewed_by` (o texto copiado ganha revisão nova do token, se for enviado).

### 5.5 Pendências (422)

```json
{"detail": "Não foi possível cadastrar: corrija as pendências.",
 "pendencias": [{"campo": "contributions[1].stimulus_weight", "motivo": "deve estar entre 0.0 e 2.0", "tipo": "bloqueante"}]}
```

- A validação roda inteira antes de responder: a lista traz **todas** as pendências, não só a primeira.
- A mensagem de cada validador vem do núcleo puro (seção 3.2). Os status de origem (400, 422, 404) não aparecem na resposta da rota nova: a rota nova junta tudo como 422.
- Para o MCP, o `pendencias` precisa chegar a `structuredContent`. Hoje `_tool_result` não copia essa chave (`mcp_server.py:1183-1203`). Proposta mínima na seção 8.3.

## 6. Matriz de campos (JSON do import x NOME_GRUPOS x destino)

| Campo do JSON | Campo da classificação | Destino no MuscleFit | Função de gravação | Observação |
|---|---|---|---|---|
| `exercise.name` | `exercise_name` | `exercise_catalog.name` | `inserir_exercicio` | UNIQUE sem distinção de acento e caixa: 409 |
| `exercise.body_position` | `body_position` | `body_position` VARCHAR(120) | `inserir_exercicio` | Tamanho na prévia (aviso) e na gravação (422) |
| `exercise.movement` | `movement` | `movement` VARCHAR(120) | idem | idem |
| `exercise.trajectory` | `trajectory` | `trajectory` VARCHAR(120) | idem | idem |
| `exercise.biomechanical_pattern` | `biomechanical_pattern` | VARCHAR(160) | idem | idem |
| `exercise.primary_joint` | `primary_joint` | VARCHAR(160) | idem | idem |
| `exercise.resistance_vector` | `resistance_vector` | VARCHAR(120) | idem | idem |
| `exercise.keywords` | `keywords` | `keywords` TEXT | idem | Alimentam o matcher (chaves fracas). Ver seção 9.3 |
| `execution_description` | `description` (texto de execução) | `execution_description` | `store_manual_text` | Marca revisão do dono do token. O `description` do catálogo não recebe nada do NOME_GRUPOS |
| `exercise.is_unilateral`, `is_compound` | Sem par na classificação | Colunas homônimas | `inserir_exercicio` | Defaults da rota (`is_unilateral` = 0; `is_compound` = NULL) |
| `exercise.default_measure` | Sem par | `default_measure` | `_store_default_measure` | Vocabulário de `set_measures.parse_measure` (`domain/set_measures.py:221`) |
| campos laborais | Sem par | colunas de `domain/laboral.py` | `_store_laboral` | Só os presentes entram |
| `contributions[].muscle_group_*` + `role` + pesos | Tabela "Estímulo e fadiga" | `exercise_muscle_contributions` | `gravar_contribuicao` | Grupo por nome; inexistente = bloqueante |
| `external_mappings[]` | `amazfit_name` (provider AMAZFIT), `notes` | `exercise_external_mappings` | `inserir_mapeamento_externo` | `mapping_status` default CONFIRMED (`:698`) |
| `equipment[]` | `equipment` | `equipment_exercises` | `upsert_equipment_exercise` | Equipamento por nome; inexistente = bloqueante |
| `equipment[].load_convention` | Não está na classificação | `equipment_exercises.load_convention` | idem | Ausente = NULL = total |
| `aliases[]` | Não está na classificação | `exercise_aliases` | `inserir_alias` | Etapa 3 para edição; aqui só no import |
| `mapping_status`, `source`, "Observações para o MuscleFit" | — | — | — | **Ignorados** (fora do contrato) |
| `primary_muscles`, `secondary_muscles`, `stabilizers`, `primary_group`, `secondary_group` | — | — | — | **Ignorados**: redundantes com `contributions` |

## 7. Etapas

### 7.1 Etapa 1: leituras (GET, formato compacto da #431)

| Ferramenta (nome em português) | Rota | Retorno |
|---|---|---|
| `buscar_exercicios_catalogo` | GET `/exercises` (`query`, `active_only`, `limit`, `offset`) | `next_offset` |
| `obter_exercicio_catalogo` | GET `/exercises/{id}` | aliases, mapeamentos, contribuições e equipamentos |
| `listar_grupos_musculares` | GET `/muscle-groups` | id e nome |
| `listar_equipamentos` | GET `/equipment` | id e nome |
| `listar_tipos_equipamento` | GET `/equipment-types` | |
| `listar_provedores_mapeamento` | GET `/exercise-external-mappings/providers` | |
| `sugestoes_campos_biomecanicos` | GET `/exercises` paginado; monta valores distintos por campo | até 50 valores distintos por campo, os mais usados (ponto 9 da seção 2.1) |

`sugestoes_campos_biomecanicos` não tem rota própria: pagina GET `/exercises?active_only=false` e agrega no MCP. A listagem traz `ec.*` (textos longos). Por isso a ferramenta pagina e devolve só os valores distintos.

### 7.2 Etapa 2: prévia, cadastro e duplicação (rotas novas)

Quatro ferramentas finas, cada uma chamando uma rota nova 1:1:

| Ferramenta | Rota | Tipo |
|---|---|---|
| `previsualizar_cadastro_exercicio` | POST `/exercises/import?dry_run=true` | prévia (seção 8.2) |
| `cadastrar_exercicio` | POST `/exercises/import` | escrita, com `idempotency_key` |
| `previsualizar_duplicacao_exercicio` | POST `/exercises/{exercise_id}/duplicate?dry_run=true` | prévia |
| `duplicar_exercicio` | POST `/exercises/{exercise_id}/duplicate` | escrita, com `idempotency_key` |

A camada MCP **não** valida regra de negócio. Valida só o que o contrato de transporte exige (tipos, campos desconhecidos, tamanho do corpo). A regra fica na rota.

As descrições das ferramentas de escrita mandam o agente mostrar a prévia e só chamar a escrita depois da aprovação explícita do usuário (seção 9.6).

### 7.3 Etapa 3: manutenção

`editar_exercicio` (PUT `/exercises/{id}`), `adicionar_alias` (POST aliases), `adicionar_mapeamento_externo` e `editar_mapeamento_externo` (POST e PUT external-mappings), `vincular_equipamento` e `ajustar_vinculo_equipamento` (POST e PUT equipment-exercises), `ajustar_contribuicao` (PUT muscle-contributions). Todas usam a prévia de diferenças e a confirmação da seção 9.6. **Rotas existentes, sem alteração.**

Sem precondição de versão: PUT de exercício e de contribuição não tem `version` (diferente de `corrigir_serie`, `mcp_server.py:1106`). A ferramenta lê antes e mostra a diferença na prévia. Concorrência fica como limitação.

### 7.4 Atomicidade e o 504

- A gravação de cadastro ou duplicação é **uma transação** (seção 4.4). Erro em qualquer passo = nada gravado, e a resposta é o erro do passo.
- O limite do MCP é de 25 s (`mcp_server.py:95, 1128-1138`). Se estourar, o servidor responde 504 e a ferramenta devolve erro. **Ponto a confirmar** (seção 17, ponto 7): `asyncio.wait_for` cancela a corrotina, mas o endpoint `def` síncrono roda em thread e não é interrompido. Se isso se confirmar, o 504 significa "resultado desconhecido", e o commit pode ter acontecido depois da resposta.
- Procedimento seguro após 504 ou erro de rede: `buscar_exercicios_catalogo` pelo nome exato (`active_only=false`). Se o exercício existe, a escrita aconteceu. Se não existe, pode repetir com **chave nova**. Uma repetição com o mesmo nome, com o exercício já criado, dá 409: é a proteção final, porque o nome é UNIQUE.
- Esse procedimento substitui a lacuna da versão anterior (504 sem corpo, sem ID para retomar).

### 7.5 Etapa 4: avaliar à parte (destrutivas ou de efeito global)

Não expor agora. Se for expor, só com confirmação explícita fora da conversa de prévia.

| Operação | Rota | Por que fica de fora |
|---|---|---|
| Remover alias, mapeamento, contribuição, vínculo | DELETE em `exercise_catalog_admin.py:629, 759`, `exercise_mapping_catalog.py:1292`, `equipment_exercises.py:629` | Permissão `excluir`. Alteram o matcher |
| Inativar exercício | PUT `is_active = 0` | Some das listas e do matcher de todos os usuários |
| Criar grupo muscular | POST `/muscle-groups` (`exercise_mapping_catalog.py:1018`) | Afeta o catálogo inteiro |
| Criar equipamento | POST `/equipment` (`gyms.py:569`) | Afeta todas as academias |
| Associar lançamentos | POST `/mapping-canonical/associate` (`exercise_mapping_canonical.py:666`) | Grava vínculos em lançamentos antigos |
| Gerar descrição por IA em lote | POST `/exercises/execution-descriptions/generate-batch` (`:399`) e `/{id}/execution-description/generate` (`:454`) | Custo e texto gerado sem revisão |

## 8. MCP: ferramentas e mudanças mínimas na camada

### 8.1 Por que a prévia é ferramenta de escrita (token write)

- A prévia é um POST com `dry_run`. Pela regra atual do servidor, POST de token MCP só passa com a marca de escrita (`security.py:479`), e a marca só vale para o despacho de escrita de token `write` (`mcp_server.py:918`). Um token `read` seria recusado pela própria rota, de qualquer forma.
- **Recomendação: exigir token `write` também para a prévia.** Motivo: a prévia mostra o rascunho de um cadastro administrativo e a estimativa de efeito no catálogo. Quem não pode gravar também não deve ver isso. Consistente com a decisão de não criar leitura especial para dado de admin.
- A prévia **não** passa por `mcp_write_log` e **não** exige `idempotency_key`, porque não grava. Por isso ela não é `Tool.write` no sentido atual (que é "método diferente de GET").
- `annotations`: `readOnlyHint: true` e `destructiveHint: false` (a prévia não grava). A visibilidade continua restrita a token `write`.

### 8.2 Mudanças mínimas em `mcp_server.py`

1. **`Tool.preview: bool = False`.** `write` passa a ser `method != "GET" and not preview`. `_visible` passa a exigir `access == "write"` também para `preview` (`mcp_server.py:1346-1347`).
2. **Ramo de prévia em `_tools_call`.** Sem reserva no `mcp_write_log`. Chama `_route(tool.app, "POST", path, "dry_run=true", record, body)` com `_guarded` e `_read_result`. A query `dry_run=true` é **fixada pelo servidor** na ferramenta: o cliente não envia `dry_run`. Mesmo padrão do `sessao_treino` (`mcp_server.py:1451`) e da injeção de `client_key` (`:1392-1393`).
3. **Parâmetro `kind="json"` com `schema`.** `Param` ganha `schema: Optional[dict]`. `_param_schema` devolve esse schema quando `kind == "json"`. `_validate` aceita só `dict` e confere o tamanho pelo limite de requisição (`MAX_RPC_REQUEST_BYTES`, `:100`).
4. **Corpo inteiro.** Hoje `build()` põe `body[p.name] = valor` (`:198-199`). Para `kind="json"` com `in_body=True`, o dict vira o próprio corpo (`body.update(valor)`). Assim o corpo da rota é exatamente o JSON do import.
5. **Schema único.** `schema` é `ExerciseImportIn.model_json_schema()` (e o equivalente para duplicação), gerado do modelo pydantic da rota. Assim o schema do MCP não diverge do contrato. Teste: o schema do MCP é igual ao do modelo.
6. **Chave nova em `structuredContent` para 422.** Em `_tool_result`, copiar `pendencias` quando vier no corpo (uma linha, como já se faz com `atual`, `mcp_server.py:1192-1193`). Efeito: só as respostas de erro com a chave nova mudam. Nenhuma resposta atual tem `pendencias`.

### 8.3 Ferramentas (parâmetros)

| Ferramenta | Parâmetros | Observação |
|---|---|---|
| `previsualizar_cadastro_exercicio` | `dados` (json, schema do import) | prévia; `dry_run` fixado pelo servidor |
| `cadastrar_exercicio` | `dados` (json), `idempotency_key` | escrita |
| `previsualizar_duplicacao_exercicio` | `exercise_id` (int, path), `dados` (json) | prévia |
| `duplicar_exercicio` | `exercise_id` (int, path), `dados` (json), `idempotency_key` | escrita |

Descrições: `cadastrar_exercicio` e `duplicar_exercicio` mandam chamar a prévia antes e só gravar com aprovação do usuário.

## 9. Validação, idempotência, auditoria e reclassificação

### 9.1 Validação

- **Camada de transporte (MCP):** tipos, campos desconhecidos e tamanho de corpo. Nada de regra.
- **Contrato (pydantic, rota):** `extra="forbid"` em todos os níveis; `contributions[]` e `equipment[]` com "um de dois" (id ou nome); tipos e obrigatórios.
- **Regra (núcleos puros, rota):** pesos 0,0 a 2,0; papel; `default_measure` (`set_measures.parse_measure`); campos laborais (`clean_laboral_fields`); `load_convention` (`normalize_load_convention_field`); `notes` (`normalize_notes`).
- **Tamanho de texto:** aviso na prévia, 422 na gravação (ponto 2 da seção 17).
- Nenhuma faixa nova. Os coeficientes são dados do rascunho, validados pela rota de contribuição.

### 9.2 Idempotência

- Escrita MCP: `idempotency_key` e `mcp_write_log`, como hoje (`mcp_server.py:141-170`). Mesma chave e mesmos argumentos: devolve o resultado gravado. Chave igual com outros argumentos: 409 `argumentos_diferentes`.
- Repetição de cadastro: o nome é UNIQUE. Segunda gravação do mesmo nome dá 409 com `atual`. Isso é seguro e dispensa a retomada da versão anterior.
- Após 504: procedimento da seção 7.4.

### 9.3 Chaves do matcher (keywords, nome e aliases)

- Nome e aliases são chaves fortes. Por `needle in key` (`exercise_mapping_canonical.py:308`), "Leg Press 40°" (chave "leg press 40") casa um lançamento sem vínculo chamado "Leg Press". "Hack Squat" (nome Amazfit) entra do mesmo jeito (`:253-255`).
- Keywords entram como chaves fracas. Chave ≥6 casa por contenção (`:318`).
- Duplicação: copiar `keywords` iguais ao original faz a cópia casar os mesmos lançamentos. A prévia mostra **aviso** se `keywords`, `trajectory` ou `execution_description` ficarem iguais ao original.
- `copy_aliases=true` copia as chaves fortes do original para a cópia. Também é aviso na prévia, e o padrão é `false`.
- A reclassificação só grava em `mapping_id IS NULL`. Lançamentos já vinculados não mudam. A escrita é global e não tem desfazer.

### 9.4 Reclassificação

- Uma chamada por cadastro ou duplicação, depois do commit (seção 4.4, passo 10).
- A estimativa da prévia vem de `candidatos_de_reclassificacao` (seção 4.3). Ela aponta o que **teria** sido capturado, com o mesmo teto (20000).
- A diferença entre aviso e efeito: a busca de aviso (`GET /exercises?query=`) não olha aliases; o matcher olha. Por isso o aviso da busca não entra na estimativa. A estimativa é a fonte de verdade para o efeito, e a busca fica como ajuda visual.

### 9.5 Auditoria

- `log_event("catalog.import", ...)` e `log_event("catalog.duplicate", ...)` na rota nova, com `user_id`, `exercise_id` (do original, na duplicação), `item_id` (do criado), contagens (`contributions`, `external_mappings`, `equipment`, `aliases`), `reclassificacao` (processed, updated, written) e `dry_run`. **Sem** `name`, texto livre nem `execution_description`.
- `mcp_write_log`: guarda o hash dos argumentos (`request_hash`, `mcp_write_log.py:63-65`), não os argumentos em claro, e o status. O corpo da resposta fica até 24 h (`mcp_write_log.py:21, 70-80`).
- `mcp.tool_call` (`mcp_server.py:1459-1469`): token, ferramenta, status, duração, prefixo da chave. Sem conteúdo.
- As rotas atuais de catálogo continuam sem `log_event` (fora deste plano). A descrição revisada fica com `reviewed_by`.

### 9.6 Confirmação antes de gravar

A descrição de `cadastrar_exercicio` e `duplicar_exercicio` manda o agente mostrar a prévia e só chamar a escrita depois da aprovação explícita do usuário. O servidor não verifica essa aprovação. É salvaguarda de conversa, não de servidor.

## 10. Exemplos

### 10.1 Leg Press 40° (cadastro)

Base: [NOME_GRUPOS_Leg_Press_40.md](exemplos/NOME_GRUPOS_Leg_Press_40.md).

**1. Tradução.** A IA traduz o NOME_GRUPOS para o JSON da seção 5.1. Os 7 grupos de "Estímulo e fadiga" viram `contributions[]` com `muscle_group_name`. O equipamento vira `equipment[]` com `equipment_name` e sem `load_convention` (NULL = total). O mapeamento Amazfit vira `external_mappings[]` com `provider: AMAZFIT`, `external_name: "Hack Squat"` e `notes: "Amazfit aproximado"`. Ignorados: os campos da seção 5.1 marcados como fora do contrato.

**2. Prévia** (`previsualizar_cadastro_exercicio`, sem gravação). Valores ilustrativos.

- `resolvido`: grupos resolvidos por nome, com id (se existirem no banco, ponto 3 da seção 17).
- `bloqueantes`: se "Máquina Leg Press 40° Plate-Loaded" não existir, bloqueante `equipment[0]`. O MCP não cria equipamento.
- `avisos`: a busca de "Leg Press 40°" (e das keywords), e o tamanho dos textos.
- `valores_novos`: textos que não estão nas sugestões de `sugestoes_campos_biomecanicos`.
- `estimativa_reclassificacao`: quantos lançamentos sem vínculo casariam com o novo exercício, pelo matcher do dono.

**3. Resultado da prévia com bloqueante:** `status: "previa"`, `bloqueantes` preenchido. Nada gravado. O usuário escolhe: usar um equipamento que exista, ou pedir ao admin que crie o equipamento no app. Com a pendência resolvida, a IA gera nova prévia.

**4. Cadastro** (`cadastrar_exercicio`, com `idempotency_key` nova), depois da prévia aprovada:

```
POST /exercises/import
  transação:
    INSERT exercise_catalog (ativo)
    _store_default_measure / _store_laboral (se houver)
    gravar_contribuicao x7
    inserir_mapeamento_externo (Hack Squat / AMAZFIT)
    store_manual_text (se houver execution_description)
    upsert_equipment_exercise (equipment_id, load_convention NULL)
    sync de academias e espelho legado (dentro da transação)
  COMMIT
  reclassify_after_catalog_change("catalog.import")   (uma vez)
  log_event("catalog.import", ...)
```

Resposta (seção 5.2): `{"status": "ok", "item": {"id": "<id>", ...}, "gravado": {"contributions": 7, "external_mappings": 1, "equipment": 1, "aliases": 0}, "reclassificacao": {...}}`.

### 10.2 Duplicar "Supino inclinado com halteres" para 30°

Chamada: `duplicar_exercicio` com `exercise_id: <id>` e o corpo da seção 5.4. Passos:

| O que é copiado | De onde (leitura do original) | Observação |
|---|---|---|
| Campos biomecânicos (`body_position`, `movement`, `primary_joint`, `resistance_vector`, `biomechanical_pattern`) | `ler_exercicio_completo` | Copiados sem alteração |
| `trajectory` e `execution_description` | idem | Enviados no corpo: substituem a cópia. Se não forem enviados, o aviso da prévia fica |
| `keywords` | idem | Enviadas no corpo com a inclinação. Se iguais ao original, aviso |
| Contribuições (papel e pesos) | `ler_exercicio_completo` | Copiadas, a não ser que o corpo traga `contributions` |
| Equipamentos com `load_convention` | `equipment_exercises.py:470` (`GET /equipment-exercises?exercise_id=`) e a leitura do helper | Copiados e gravados por último (passo 8 da seção 4.4) |
| `is_unilateral`, `is_compound`, `default_measure`, campos laborais | `ler_exercicio_completo` | Copiados |
| `name` | corpo | Obrigatório e novo. Nome existente = 409 |
| Aliases e mapeamentos Amazfit | — | **Não** copiados por padrão (`copy_aliases`, `copy_external_mappings` = false) |
| Histórico, progressão, IDs legados, vínculos com fichas | — | **Nunca** copiados |

Resultado: o original é só lido. A cópia segue o fluxo de 4.4. Em `buscar_exercicios_catalogo` com "supino inclinado", aparecem o original e a cópia (a busca faz `LIKE` sobre o nome).

## 11. Cenários

| Cenário | Entrada | Resposta | Gravou? |
|---|---|---|---|
| Variante já existe (mesmo nome, ignorando acento e caixa) | cadastrar "Leg Press 45°" já existente | 409 com `atual` (id, nome, ativo) | Não |
| Homônimo inativo | cadastrar com o nome de um inativo | 409 com `atual`. O UNIQUE vale para inativo também | Não |
| Nome parecido | "Leg Press 40" quando existe "Leg Press 40°" | Aviso na prévia (busca). O usuário decide e a IA gera nova prévia | Não |
| ID inválido | duplicar `exercise_id: 999999` | 404 `Exercício não encontrado.` (prévia e gravação) | Não |
| Campo obrigatório ausente | sem `exercise.name` | 422 do pydantic (contrato) | Não |
| Campo de contrato desconhecido | `exercise.foo` | 422 do pydantic (`extra="forbid"`) | Não |
| Contribuição fora da faixa | `stimulus_weight: 2.5` | 422 com `pendencias` (todas as pendências juntas) | Não |
| Sem contribuição PRIMARY | nenhuma contribuição com `role: PRIMARY` | 422 com `pendencias` (bloqueante) | Não |
| Equipamento inexistente | `equipment_name` não resolvido | 422 com bloqueante `equipment[i]` | Não |
| Campo biomecânico ausente | sem `movement` | Aviso na prévia. A gravação segue, se a coluna aceitar NULL (ponto 2 da seção 17) | Depende da coluna |
| Texto acima do tamanho | `movement` com 130 caracteres | Aviso na prévia. Gravação: 422 com pendência | Não |
| Valor biomecânico novo | `trajectory` fora das sugestões | Aviso em `valores_novos` (não bloqueia) | Conforme o gate |
| Token `read` | qualquer prévia ou escrita | 403 da camada MCP (`_visible`), antes da rota | Não |
| Token `write` sem `admin.catalogos` | cadastrar | 403 da rota. A tentativa de escrita fica no `mcp_write_log` com status 403. A prévia não é registrada | Não |
| Falha no meio do cadastro | erro em um dos passos (ex.: falha de constraint) | Erro do passo. Transação revertida, nada gravado. Sem estado parcial | Não |
| 504 (estouro de 25 s) | cadastro lento | Erro de ferramenta. Procedimento da seção 7.4 (ler pelo nome; chave nova só se não existe) | Pode ter gravado (ponto 7) |
| Chave repetida com outros argumentos | mesma `idempotency_key`, outro corpo | 409 `argumentos_diferentes` | Não |

## 12. Regras dos motores

- A camada MCP não cria regra nem limiar de motor. Faixas e validações são as das rotas e dos núcleos puros (seção 9.1).
- O matcher e a reclassificação são de `exercise_mapping_canonical.py`. A prévia usa `candidatos_de_reclassificacao` (função nova no dono). A camada MCP e as rotas **não** replicam o matcher.
- A função nova do dono e a linha no mapa `FONTES_DA_VERDADE.md` são entregues na implementação. Este PR não altera o mapa.
- Donos citados em [FONTES_DA_VERDADE.md](../motores/FONTES_DA_VERDADE.md): pesos por papel em `muscle_contribution_resolver` (linha 69 do mapa, não reconferida nesta revisão); fadiga prévia em `domain/prior_fatigue` (linhas 138 e 333 do mapa; a 138 não foi reconferida); volume em `intelligence/methodology_volume` (linhas 290 e 297, conferidas).
- O plano não cria cálculo de volume, fadiga ou prescrição. Os pesos do rascunho são dados do catálogo, validados pela rota de contribuição.
- Guarda: `api/tests/unit/test_guarda_fontes_da_verdade.py`. Deve continuar verde na implementação (a allowlist só encolhe).

## 13. Testes previstos

Regra do projeto: agentes rodam só testes unitários antes de publicar. Integração roda no CI (`ci-completo`, seção 14).

| Área | Testes unitários (com fakes) |
|---|---|
| Transação tudo ou nada | Falha injetada no meio (ex.: no INSERT de contribuição, no mapeamento, no vínculo de equipamento): nenhuma linha fica, e o `COMMIT` não ocorre. Com fake de conexão que registra `commit` e `rollback` |
| Dry-run não grava | Com `dry_run=true`, nenhuma chamada de escrita (INSERT, UPDATE) e nenhum commit. Reclassificação não chamada |
| Reclassificação uma vez | Com sucesso, `reclassify_after_catalog_change` é chamada exatamente uma vez, depois do commit. Com falha de gravação, não é chamada |
| 409 | Nome existente (ativo e inativo): 409 com `atual`, nada gravado |
| 422 com pendências | Lista com todas as pendências (não só a primeira). Peso fora da faixa. Sem PRIMARY. Grupo ou equipamento inexistente. PRIMARY repetido (se confirmado) |
| 403 sem permissão | Sem `admin.catalogos`/`editar`: 403, nada gravado. Teste com identidade de papel sem a permissão |
| Paridade de acesso | Registrar as duas rotas novas em `ROTAS_NOVAS_POS_RETRATO` (`test_access_guarda_cobertura_rotas.py:164`). `test_access_paridade_guards.py` importa esse dict (`:101`), então a paridade cobre as rotas sem alteração de lista |
| Contrato estrito | Campo desconhecido em qualquer nível: 422. `contributions[]` com id e nome ao mesmo tempo: 422. Campo obrigatório ausente: 422 |
| Núcleos puros | Os validadores extraídos devolvem a mesma mensagem e o mesmo status na rota atual (teste de regressão nas rotas existentes) |
| Helpers extraídos | Rotas atuais (`create_exercise`, `upsert_muscle_contribution`, `create_exercise_external_mapping`, `create_exercise_alias`) continuam com o mesmo comportamento: testes existentes passam sem mudança |
| Matcher (dono) | `candidatos_de_reclassificacao` com pool e lançamentos fake: casa, não casa, respeita "Outros" (via `linha_do_pool`), respeita o teto de 20000 |
| Duplicação | Original só lido (nenhuma escrita com o ID original). Campos copiados. Aliases e mapeamentos não copiados por padrão. `load_convention` copiado. Histórico nunca copiado |
| Contrato MCP | Schema gerado (`kind="json"`) igual ao `model_json_schema()` da rota. Despacho: o corpo da rota é o JSON do import, sem o nome do parâmetro. `dry_run=true` fixado pelo servidor na prévia. Prévia sem `idempotency_key` e sem `mcp_write_log` |
| MCP visibilidade | Token `read` não vê as quatro ferramentas e recebe 403. Token `write` vê e pode chamar a prévia |
| MCP erro | 422 com `pendencias` aparece em `structuredContent` |
| Idempotência | Mesma chave, mesmo corpo: resultado gravado. Chave nova com nome repetido: 409 |
| Guarda de motores | `test_guarda_fontes_da_verdade.py` verde |

## 14. Documentação, ADR e rótulo de CI

- **ADR novo** (próximo número após o 0057): contexto (pedido do usuário em 05/12), alternativas (MCP-only com ~12 chamadas; rotas novas com transação; prévia por validação pura ou por rollback), decisão (rotas novas, prévia (a), MCP fino, prévia com token write), trade-offs (duas rotas novas e o helper extraído, em troca de atomicidade e de uma reclassificação), consequências (catálogo passa a ter entrada por contrato único).
- `docs/mcp/CONECTAR.md`: ferramentas novas (prévia, cadastro e duplicação), erros 409/422 com `pendencias`, o procedimento após 504 (seção 7.4).
- `docs/motores/FONTES_DA_VERDADE.md`: uma linha para o matcher de catálogo canônico e a função nova (implementação, não este PR).
- `docs/CODEBASE_MAP.md` não é alterado por este plano (decisão anterior).
- **Rótulo `ci-completo`:** obrigatório na implementação se o PR mexer em SQL (ex.: o `SELECT` do `candidatos` e as leituras por nome), em migração ou em `db_dataapi`/`db_pymysql`. Este PR é só documentação: não precisa do rótulo.
- Não há migração nesta entrega.

## 15. Impacto em produção

**Nenhum neste PR.** Só documentação. Nenhuma migração, rota ou regra muda.

Na implementação:

- **Rotas novas** (`POST /exercises/import` e `POST /exercises/{exercise_id}/duplicate`): aditivas. Não alteram o comportamento de nenhuma rota existente.
- **Sem migração.** Nenhuma tabela ou coluna muda. As gravações usam as tabelas e colunas atuais.
- **Rotas atuais intactas.** Os helpers extraídos (seção 3.2) mantêm o mesmo comportamento, coberto pelos testes existentes.
- **MCP:** nova chave `pendencias` em respostas de erro 422 (`_tool_result`). Nenhuma resposta atual usa essa chave.
- **Efeito de dados:** cada cadastro ou duplicação pode vincular lançamentos antigos sem vínculo (reclassificação). Isso é o efeito já existente das rotas atuais de catálogo, com estimativa na prévia. Medir antes da promoção, por leitura autorizada: quantos `exercises` têm `mapping_id IS NULL` hoje.
- **Escrita em produção** só com aval específico na conversa, conforme as regras do projeto.

## 16. Fora de escopo

- Alteração de tabela, migração ou rota existente.
- Ferramentas da etapa 4 (seção 7.5).
- Criação de grupo muscular e de equipamento pelo MCP.
- Geração de descrição por IA pelo MCP.
- Histórico permanente de auditoria das rotas de catálogo.
- Concorrência otimista no catálogo (sem `version`).
- Cadastro de aliases fora do import e da duplicação com `copy_aliases` (edição de aliases é etapa 3).
- `is_preferred` no vínculo de equipamento (seção 17, ponto 11).

## 17. Pontos a verificar na implementação

Só o que depende de dado real, de leitura não feita ou de decisão. Itens já verificados nesta revisão (reuso por conexão, transação, sync de academias, validadores, escrita MCP, guarda de cobertura) estão nas seções 3 e 8.

1. **Status real do POST de mapeamento repetido.** `exercise_catalog_admin.py:686-709` não trata a UK `uq_eem_exercise_provider_name` (`002_reestruturacao.sql:80`). O erro esperado é 500, não 409. A rota nova evita o caso (checa duplicata no payload e insere mapeamento de exercício recém-criado), mas a rota atual precisa de teste.
2. **Tamanho e `sql_mode`.** Confirmar o `sql_mode` do Aurora e o erro produzido por texto acima do tamanho. Confirmar se as colunas biomecânicas aceitam NULL (`002_reestruturacao.sql:36-42`). A decisão de texto como aviso na prévia e 422 na gravação (seção 2.1, ponto 7) depende disso. Se a prévia deve bloquear, a classificação muda: decisão do usuário.
3. **Equipamento e grupos do exemplo no banco.** "Máquina Leg Press 40° Plate-Loaded" e os 7 grupos aparecem no seed (`001_schema.sql:985-1057`), mas o estado atual do banco não foi lido. Conferir com `listar_grupos_musculares` e `listar_equipamentos`, ou com SELECT em DEV e em produção (leitura autorizada). Confirmar também o collation por tabela de `muscle_groups` e `equipment` (o default do schema é `utf8mb4_0900_ai_ci`, `001_schema.sql:4`).
4. **Busca sem aliases e teto de 3 MB.** `GET /exercises` não busca em aliases (`exercise_catalog_admin.py:168-181`) e devolve `ec.*`. `sugestoes_campos_biomecanicos` pagina, mas cada ferramenta tem teto de 3 MB (`mcp_server.py:99`). Medir com cerca de 540 exercícios.
5. **UK de `exercise_aliases`.** `uq_exercise_aliases_alias` (`001_schema.sql:1132`) pode ter sido alterada. Confirmar antes de `copy_aliases` e da etapa 3.
6. **Teto da reclassificação.** Resolvido: `MISSING_RECLASSIFY_LIMIT = 20000` (`exercise_mapping_canonical.py:158`), página de 1000 (`:154`). Por chamada, a estimativa usa o mesmo teto.
7. **Cancelamento e transação.** `asyncio.wait_for` (`mcp_server.py:1128-1138`) cancela a corrotina, mas o endpoint síncrono roda em thread (FastAPI). Confirmar em teste: se a thread continua, a transação pode commitar depois do 504. Se confirmado, a seção 7.4 vale e o 504 é "resultado desconhecido".
8. **Duração da transação na Data API.** Não medido: o limite de duração de uma transação da Data API e o tempo real do cadastro (dezenas de statements, mais o sync de academias). Medir em DEV antes da promoção.
9. **Latência do import.** Medir em DEV a chamada completa com 7 contribuições, 1 mapeamento e 1 equipamento. Precisa caber nos 25 s com folga.
10. **Uma PRIMARY por exercício.** A rota PUT não impede duas PRIMARY (`exercise_mapping_catalog.py:1252-1266`), e `load_mapping_rows` usa a primeira por id. Decidir se o import bloqueia mais de uma PRIMARY (a proposta é bloquear). Decisão do Tech Lead ou do usuário.
11. **`is_preferred`.** `upsert_equipment_exercise` não recebe o campo (`equipment_exercises.py:349-357`). Fica fora do contrato. Confirmar se a preferência deve ser gravada por outra rota (hoje não há, no escopo lido).
12. **Campos laborais.** Os nomes dos campos vêm da tupla `laboral_domain.CATALOG_FIELDS` (`domain/laboral.py`). Ler antes de fechar o JSON de 5.1.
13. **Linhas do mapa citadas na seção 12.** As linhas 290 e 297 foram conferidas. A 69 e a 138 não foram reconferidas, e a 333 (`prior_fatigue`) não foi lida. Reconferir ao implementar.
14. **Matcher ausente do mapa.** Confirmado: `FONTES_DA_VERDADE.md` não cita `exercise_mapping_canonical`, `match_mapping` nem a reclassificação. Registrar na implementação (seção 12).
15. **Corte de detalhe em 500 caracteres.** `_detail_text` corta (`mcp_server.py:1158-1164`). A proposta da seção 8.2 (chave `pendencias`) evita o corte da lista, mas ainda não foi testada.
16. **(a) ou (b).** Recomendado (a) na seção 4.3. (b) é viável com `transaction()` e `rollback()` (`db_dataapi.py:998-1007`, `:847-852`; `db_pymysql.py:311-317`). Confirmar com o Tech Lead antes da implementação.
17. **Campos de duplicação não copiados.** `is_preferred` e `notes` dos vínculos de equipamento não são copiados (proposta). Confirmar.
18. **Divergência de prévia e gravação em texto grande.** Ver ponto 2. A prévia mostra aviso; a gravação recusa com 422.
