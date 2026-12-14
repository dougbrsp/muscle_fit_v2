# ADR 0052: Escrita pelo servidor MCP com token de escrita, chave de idempotência, versão nas correções e auditoria (issue #417, lote 2)

- **Status**: Aceita, 2026-12-02. O código está na branch `feat/mcp-escrita-417` e ainda não foi promovido a produção. A migração 131 (`mcp_write_log`) só é aplicada na promoção.
- **Data**: 2026-12-02
- **Relaciona-se a**: issue #417; ADR 0051 (servidor MCP somente leitura, que este lote estende); ADR 0011 (RBAC por grupos, que as rotas de escrita continuam aplicando); `docs/mcp/CONECTAR.md` (guia do usuário e dos agentes); `docs/motores/FONTES_DA_VERDADE.md` (o servidor não calcula; o valor vem do motor dono da rota).

## Contexto

O lote 1 (ADR 0051) expôs só leitura. A issue #417 pede escrita confiável: um agente que registra uma refeição, uma medida ou um check-in precisa saber se a ação já foi feita, sem gravar duas vezes quando a resposta se perde no meio do caminho, e sem sobrescrever em silêncio um registro que o usuário já tem. Restrições verificáveis no código:

- O despacho de ferramenta é em processo, por ASGI, com um prazo único de `DISPATCH_TIMEOUT_SECONDS` e resposta limitada a `MAX_RPC_RESPONSE_BYTES` (`api/app/mcp_server.py`, `_guarded`). Um prazo estourado vira 504 mesmo que a rota tenha gravado antes de estourar.
- O cliente MCP pode repetir a chamada após uma falha de rede ou um timeout. Sem chave, a repetição grava de novo.
- Antes deste lote, `security.get_current_identity` (`api/app/security.py`) recusava todo método diferente de `GET` para a identidade de token MCP. Era a barreira de somente leitura.
- O repositório já tem um padrão de idempotência por chave, em `api/app/exercise_card_service.py` (`UNIQUE (exercise_id, idempotency_key)`, erro 409 `idempotency_key_conflict`). Ele é específico da geração de cartões de exercício.
- Os motores são a fonte única das regras (`docs/motores/FONTES_DA_VERDADE.md`). Uma escrita do agente não pode introduzir cálculo no servidor.

O usuário decidiu o escopo deste lote: só nutrição e evolução; sem exclusão, sem publicação de plano e sem aceite de check-in nutricional; escrita opcional por token, desmarcada por padrão; toda escrita com chave de idempotência e auditada.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Permissão de escrita | Campo `access` no token (`read` ou `write`), definido na criação e desmarcado por padrão na interface | Uma credencial separada para escrita; ou escrita liberada a todo token | Um único ponto de consentimento, visível no card do Perfil (`McpTokensCard.tsx`, `allowWrite` começa `false`). Credencial extra dobra a gestão sem ganho de segurança |
| Idempotência | Tabela própria `mcp_write_log`, com `UNIQUE (token_id, idempotency_key)` | Reusar `exercise_card_service` | Aquele padrão é acoplado à geração de cartões e à chave por exercício. Generalizar exigiria mexer num fluxo em produção |
| Idempotência | Chave obrigatória do agente (entre `MCP_IDEMPOTENCY_KEY_MIN_LENGTH` e `MCP_IDEMPOTENCY_KEY_MAX_LENGTH` caracteres, `[A-Za-z0-9_-]`) | Derivar a chave do hash dos argumentos | Duas refeições idênticas no mesmo dia são ações legítimas. Só a chave diz "é a mesma ação" |
| Idempotência | Armazenamento no banco transacional da API | Cache externo | Nova dependência de infraestrutura, e a reserva ficaria fora da transação do banco |
| Corrida entre duas chamadas com a mesma chave | Vencedor decidido pelo `UNIQUE`: o `INSERT` que falha por duplicidade vira leitura da linha existente | `SELECT ... FOR UPDATE` antes do `INSERT` | O `UNIQUE` já garante uma linha só, sem trava explícita. Nenhuma das duas chamadas grava sem reserva |
| Criação (`registrar_*`) | Só cria. Se o registro do dia (e do local, para medida) já existe, responde 409 `ja_existe` com o registro atual e a `version`, sem gravar (`_registrar`) | Substituir o registro existente (comportamento anterior, que a rota faz por upsert) | Substituir em silêncio apaga um dado que o agente pode nem ter lido. A troca fica explícita e versionada na correção |
| Conflito de versão | Precondição em todas as correções: `expected_updated_at` em `corrigir_refeicao` (lido em `nutricao_dia`); `expected_version` em `corrigir_medida`, `corrigir_composicao` e `corrigir_checkin_diario`. A versão é o `updated_at` (medida e check-in) ou o SHA-256 do registro (composição, sem `updated_at`) | Trava de linha no banco; ou correção sem precondição | Lê o registro pela rota GET por id e compara antes do PUT. A rota PUT não recebe a versão, por isso a janela entre leitura e escrita fica (ver Limitações) |
| Cálculo | Nenhum no servidor: `quick_entry` recebe kcal e macros já calculados pelo agente; a rota soma os totais | O servidor calcular kcal a partir de texto ou de porção | Regra de fonte única (`docs/motores/FONTES_DA_VERDADE.md`). Cálculo no servidor duplicaria o motor |
| Confirmação do usuário | Consentimento dado pelo token com escrita; sem confirmação por ação | Aprovação por escrita, exigida no servidor | A ADR 0051 previa "aprovação do usuário antes de gravar" para este lote. O código atual não tem essa etapa. Ver Consequências |

## Decisão

- **Token**: `mcp_tokens.access` aceita `read` (padrão, `MCP_ACCESS_READ` em `api/app/mcp_tokens.py`) e `write`. A ferramenta de escrita é visível e executável só com `access == 'write'` e com o domínio no token (`_visible`, `api/app/mcp_server.py`). Token de leitura que chama uma escrita recebe 403 antes de qualquer reserva.
- **Ferramentas e rotas**: uma ferramenta é de escrita quando `Tool.method != 'GET'` (`Tool.write`). Todas usam rota fixa do `core`:

| Ferramenta | Método e rota | Versão exigida | Domínio |
|---|---|---|---|
| `registrar_refeicao` | `POST /nutrition/meals` | não | nutrição |
| `corrigir_refeicao` | `PUT /nutrition/meals/{meal_id}` | `expected_updated_at` | nutrição |
| `registrar_medida` | `POST /body-measurements` | não (só cria) | evolução |
| `corrigir_medida` | `PUT /body-measurements/{entry_id}` | `expected_version` | evolução |
| `registrar_composicao` | `POST /body-composition` | não (só cria) | evolução |
| `corrigir_composicao` | `PUT /body-composition/{entry_id}` | `expected_version` | evolução |
| `registrar_checkin_diario` | `POST /daily-checkins` | não (só cria) | evolução |
| `corrigir_checkin_diario` | `PUT /daily-checkins/{entry_id}` | `expected_version` | evolução |

  `buscar_alimentos` (`GET /nutrition/foods/search`) é leitura: aparece para qualquer token com o domínio nutrição e serve para obter o `food_id`.
- **Criar só cria** (`_registrar`, `api/app/mcp_server.py`): antes do `POST`, lista o dia (`limit=1` com `date_from`/`date_to` para medida e check-in; para composição, lista até `_COMPOSITION_LIST_MAX` registros, sem filtro de data). Se achar o registro (para medida, com o mesmo `site`), lê-o por id e responde 409 `ja_existe`, com `atual` e `version`; nada é gravado. Se não achar, faz o `POST`. Em composição, se a listagem está cheia (`_COMPOSITION_LIST_MAX`) e o registro mais antigo listado é do dia pedido ou posterior, o dia pode estar fora da janela: responde 409 `nao_verificavel` sem gravar (`_find_day`).
- **Corrigir exige a versão lida** (`_corrigir_versionado` e `_corrigir_refeicao`): `_corrigir_versionado` lê o registro por id; se `_version(atual)` diferir de `expected_version`, responde 409 `conflito_versao` com `atual` e `version`, sem `PUT`. Se bater, faz o `PUT`. A versão vem de `_version`: `updated_at` quando o registro tem, senão o SHA-256 do JSON canônico do registro (`mcp_write_log.request_hash`). Hoje, só composição usa o hash. Para `corrigir_refeicao`, a precondição usa `expected_updated_at` e a mesma leitura pela rota do dia.
- **Mudança de dia em composição** (`_corrigir_versionado`): se `local_date` muda para um dia diferente do atual, o servidor confere o destino antes do `PUT`. Destino ocupado: 409 `ja_existe` com o registro atual. Destino fora da janela de conferência: 409 `nao_verificavel`. Nos dois casos nada é gravado. Medida não faz essa conferência: depende do 409 do `UNIQUE` (dia e local) da própria rota.
- **Horário da refeição** (`_corrigir_refeicao`): se a refeição atual tem `eaten_at`, o servidor repassa esse valor lido ao `PUT`. A rota reescreve a linha, e sem o valor a hora seria apagada. `corrigir_refeicao` não recebe horário do agente.
- **Composição vazia** (`Tool.build`): `registrar_composicao` exige pelo menos um campo de valor (`weight_kg`, `body_fat_percent` etc. ou `metabolic_age`). Só `local_date` e/ou `notes` dão 422 antes da reserva, sem linha em `mcp_write_log`.
- **`idempotency_key` obrigatória** em toda ferramenta de escrita. Ela entra no `inputSchema` como campo obrigatório (`Tool.input_schema`) e é validada antes da reserva (`mcp_write_log.is_valid_idempotency_key`). Ausente ou inválida: 422, sem reserva e sem gravação.
- **`mcp_write_log`** (migração 131, `api/app/mcp_write_log.py`) é a idempotência e a auditoria, na mesma tabela:
  - `reserve` grava `pending` antes do despacho. O hash dos argumentos (`request_hash`) inclui o nome da ferramenta e exclui a chave; assim a mesma chave em outra ferramenta conta como `argumentos_diferentes`.
  - Chave repetida, com a linha já existente, a decisão é, nesta ordem:
    1. `argumentos_diferentes` (hash diferente);
    2. `expirada` (criada há mais de `MCP_IDEMPOTENCY_TTL_HOURS` horas, a partir de `created_at`);
    3. `pending`: `resultado_desconhecido` se a linha tem mais de `MCP_PENDING_STALE_SECONDS` segundos, senão `em_andamento`;
    4. `done` com HTTP 5xx ou 504: `resultado_desconhecido`, sem reexecutar (a escrita pode ter ocorrido antes do erro);
    5. `done` com status abaixo de 500: `Replay`, que devolve o status e o corpo gravados.
  - `Replay` sem corpo: quando a resposta passa de `MCP_WRITE_LOG_MAX_BODY_BYTES` (256_000 bytes, por causa do limite de cerca de 1 MiB da RDS Data API), `complete` grava `response_body` como NULL. Nesse caso o servidor responde "Escrita concluída anteriormente; a resposta não foi guardada." com o status gravado.
  - `complete` roda no `finally` de `_write`, para sucesso, erro, timeout e cancelamento. Se ele falhar, o erro vai para `mcp.write_log_complete_failed` e a resposta da escrita não é mascarada. Em sucesso (status abaixo de 300), `target_user_id` recebe o `user_id` que a rota devolveu, se houver (ver Auditoria).
  - Se a reserva falhar (banco indisponível), a resposta é 503 "nada foi gravado" e a rota não é chamada.
- **Retenção** (`_purge_expired_bodies`, chamada a cada `reserve`): zera `response_body` de linhas de qualquer token com `created_at` mais antigo que `MCP_IDEMPOTENCY_TTL_HOURS`, em lotes de no máximo `MCP_WRITE_LOG_PURGE_BATCH` (500) por reserva, na ordem de `created_at` (`ORDER BY created_at LIMIT`). A purga é best-effort: uma falha só gera o log `mcp_write_log: purga falhou` e não bloqueia a escrita. A consulta usa o índice `idx_mcp_write_log_created` em `created_at`. As linhas ficam como auditoria. As FKs de `token_id` (`mcp_tokens`) e `user_id` (`users`) são `ON DELETE CASCADE`, então a exclusão do usuário (ou do token) apaga as linhas em cascata.
- **Nenhum cálculo no servidor**: o servidor valida tipos, faixas e vocabulário de contrato, e repassa à rota. Totais, saldos e metas continuam nos motores. O teto de itens de refeição, `MAX_MEAL_ITEMS`, é `diary.MEAL_MAX_ITEMS` (`api/app/domain/nutrition/diary.py`): o servidor recusa cedo, sem reserva, o que a rota também recusaria.
- **Marca de escrita em `security.py`**: `_MCP_WRITE` (ContextVar) é publicado por `mcp_internal_identity(..., write=...)`. `_route` só publica `write=True` para `method != 'GET'` de um token `write`. `get_current_identity` recusa método não GET com identidade MCP sem essa marca (403 `MCP_READ_ONLY_DETAIL`). Tokens de sessão, mestre e dispositivo não passam por essa checagem.
- **Auditoria**: o log `mcp.tool_call` (`_tools_call`) registra, além do que já registrava na leitura, `write` e um prefixo curto da chave (`idempotency_key_prefix`). Nunca a chave inteira, o corpo ou o token. Seu `target_user_id` vem do argumento `user_id`. Na linha de `mcp_write_log`, o `target_user_id` começa com o argumento e, em sucesso, passa a ser o dono real do dado quando a resposta da rota traz `user_id` (`_owner`).

## Trade-offs

- Ganha-se: escrita repetida com a mesma chave não duplica dados; criar não substitui nada em silêncio; toda escrita tem linha com ferramenta, alvo, status e hash.
- Paga-se: uma tabela nova, uma leitura extra antes de cada criação e de cada correção, e uma janela de concorrência conhecida em todas as correções e criações.
- A chave é de responsabilidade do agente. Um agente que reuse a chave em outra ação recebe `argumentos_diferentes`, não uma gravação.
- Gravar o resultado de erro também é uma escolha: ver Consequências.
- Quem usava `registrar_*` para substituir passa a receber 409 `ja_existe` e precisa usar `corrigir_*` com a versão. É uma mudança de comportamento visível ao agente.

## Consequências

- **Um 504 ou um 5xx não prova que nada foi gravado.** O prazo estourou, ou o erro ocorreu, depois de a rota poder ter gravado. A resposta fica gravada para a chave; repetir com a mesma chave devolve 409 `resultado_desconhecido`, sem reexecutar.
- **Erros de validação da rota (4xx) também ficam gravados.** Ex.: um `meal_slot` inválido vira 422 gravado para aquela chave, e repetir com a mesma chave devolve o 422 gravado. Para corrigir, o agente muda os argumentos e usa chave nova.
- **Como tentar de novo depois de `resultado_desconhecido`**: o agente primeiro lê o dado (`nutricao_dia` para refeições, `medidas_corporais` para medidas, `composicao_corporal` para composição). Se a escrita apareceu, não repete. Se não apareceu, usa uma **chave nova**. Check-in não tinha ferramenta de leitura no lote 2 (ver Limitações); desde 14/12 (#529) há `obter_checkin_diario`.
- **Expiração**: depois de `MCP_IDEMPOTENCY_TTL_HOURS` a chave devolve `expirada`. A contagem parte de `created_at` (a reserva), não da conclusão. O corpo gravado é anulado pela purga descrita em Decisão; a linha fica.
- **Linha presa**: se `complete` falhar, a linha fica `pending`. Enquanto ela tem até `MCP_PENDING_STALE_SECONDS` segundos, a mesma chave devolve `em_andamento`; depois, `resultado_desconhecido`. Não há reparo automático.
- **Limites da precondição de versão**: a versão é conferida na leitura por id e o `PUT` não a recebe, então uma edição concorrente na janela de milissegundos entre os dois passa (`shortcut:` em `_corrigir_refeicao` e em `_corrigir_versionado`). Para composição e check-in, a versão normalmente chega pelo 409 `ja_existe` ou `conflito_versao`, porque não há ferramenta que exponha a versão de composição (hash de leitura por id) nem leitura de check-in. *Nota (14/12, #529): isto ficou desatualizado; `obter_composicao` (com a `version`) e `obter_checkin_diario` existem hoje (`api/app/mcp_server.py`).*
- **Sem confirmação por ação**: o consentimento é o token com escrita, não uma aprovação por chamada. Isso difere do que a ADR 0051 previa. Uma aprovação por ação, se for exigida, é uma decisão nova (ADR própria).
- **Ferramentas de escrita expostas**: `tools/list` mostra as ferramentas de escrita só a token com `write`. Token de leitura não as vê.
- **Migração**: `mcp_write_log` tem FK para `mcp_tokens` e `users` com `ON DELETE CASCADE`. É aditiva e idempotente (`plan(db)` só lê `information_schema`).

## Impacto em produção

Nova tabela `mcp_write_log` (migração 131, aditiva e idempotente). Novas ferramentas de escrita dentro do `POST /mcp` existente; nenhuma rota REST nova. As rotas de criação e correção usadas (`POST` e `PUT` de `body-measurements`, `body-composition`, `daily-checkins` e `nutrition/meals`) já existiam; o que muda é a camada MCP que confere a versão e recusa a substituição. A checagem de método em `security.get_current_identity` só muda o comportamento da identidade de token MCP, sem alterar tokens de sessão, mestre ou dispositivo. Nenhum cálculo, meta ou motor muda, e nenhuma `ENGINE_VERSION` é alterada. A promoção exige `RUN_DB_MIGRATIONS` para aplicar a migração 131.

## Próximos lotes

- **Treino ao vivo**: registro de série e de execução durante o treino.
- **Rascunhos**: criação de rascunho de ficha ou de plano alimentar, sem publicar (publicação fica fora do escopo do agente).
- **OAuth**: para o conector do claude.ai e clientes sem cabeçalho fixo.
- **Rate limit**: por token, ainda inexistente (ver ADR 0051).
- **Leitura de check-in e de composição por id**: uma ferramenta de leitura para check-in e a versão de composição exposta, para o agente não depender do 409.

## Limitações abertas

- Os testes unitários da escrita existem em `api/tests/unit/test_mcp_write_log.py` e `api/tests/unit/test_mcp_write_tools.py`. Esta ADR não registra execução deles nem validação em cliente real (Claude Code ou Claude Desktop).
- **Janela leitura → escrita** em todas as correções (`shortcut:` em `_corrigir_refeicao` e `_corrigir_versionado`). Fechar exige que as rotas PUT aceitem a versão esperada, como a publicação de plano faz.
- **Janela leitura → criação** em `registrar_*` (`shortcut:` em `_registrar`). A rota de criação é upsert: um registro criado na janela entre a leitura e o `POST`, ou um `POST` concorrente, ainda é sobrescrito. Fechar exige uma rota de criação que recuse duplicata com 409.
- **Composição só enxerga os registros mais recentes**: `_find_day` lista até `_COMPOSITION_LIST_MAX` (500) registros, sem filtro de data. Se a lista está cheia e o dia pedido é mais antigo que o registro mais antigo listado, a escrita não acontece e volta 409 `nao_verificavel`. Dentro da janela, o registro do dia é encontrado. Não há busca além da janela.
- **Sem leitura de check-in, e sem versão de composição exposta**: `registrar_composicao` e `registrar_checkin_diario` não têm ferramenta de leitura própria que devolva a versão. Composição tem só a listagem `composicao_corporal`, que não é a leitura por id usada no cálculo da versão; check-in não tem nenhuma ferramenta de leitura. Por isso, a versão costuma vir do 409 `ja_existe` (ou de `conflito_versao`), e o agente não consegue confirmar um check-in gravado pelo MCP. *Nota (14/12, #529): o texto acima ficou desatualizado; `obter_composicao` e `obter_checkin_diario` existem hoje.*
- **Purga só ao reservar**: `response_body` expirado é zerado só quando há uma nova reserva, em lotes de 500, na ordem de `created_at`. Um backlog grande drena devagar, e uma falha só gera log (ver Decisão). Upgrade: rotina agendada, se o volume justificar.
- O teto de tokens ativos continua sem trava atômica (ADR 0051).
