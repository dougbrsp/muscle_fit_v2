# ADR 0054: OAuth 2.1 do servidor MCP para o claude.ai e o app do Claude, com conexão por consentimento (issue #417, lote 4)

- **Status**: Aceita, 2026-12-03. O código do lote foi mesclado na develop pelo PR #426 (branch `feat/mcp-oauth-417`, sobre os lotes 1 a 3, ADRs 0051 a 0053). Os ajustes desta rodada estão na branch `fix/mcp-oauth-p3-417`, ainda sem promoção a produção. A migração 132 continua pendente em produção.
- **Data**: 2026-12-03
- **Relaciona-se a**: issue #417; ADR 0051 (token pessoal, revogado na troca de senha); ADR 0052 (token de escrita, `idempotency_key`); ADR 0053 (treino ao vivo); `docs/mcp/CONECTAR.md` (guia do usuário, seção 2.1); `docs/motores/FONTES_DA_VERDADE.md` (o servidor de autorização não calcula nada).

## Contexto

Os lotes 1 a 3 aceitam só token pessoal, colado pelo usuário no cliente (ADR 0051). O conector do claude.ai e o app do Claude exigem OAuth: descobrem o servidor pela especificação MCP de 2026-07-28, fazem o login do usuário e trocam um código por tokens. Sem isso, o conector não funciona, como registra `docs/mcp/CONECTAR.md` (seção 2).

Restrições verificáveis no código:

- O servidor de autorização mora no próprio api-core, no mesmo app FastAPI do `/mcp`: `api/app/mcp_oauth.py` (rotas `/.well-known/*`, `/oauth/authorize`, `/oauth/token`, `/oauth/register`, `/oauth/authorize/requests/{id}` e `/decisao`).
- A sessão de login do app é a única credencial aceita no consentimento (`require_session_credential`, `mcp_oauth.py`, rotas de `/oauth/authorize/requests`). Um token MCP não aprova conexão.
- A conexão é uma linha de `mcp_tokens` com `kind='oauth'`, como determina a migração 132 (`api/db/migrations/132_mcp_oauth.py`, `COLUMNS`). Por isso domínios, escrita, teto e revogação no Perfil são os do token pessoal, sem código novo de gestão.
- O teto de tokens ativos por usuário é o mesmo (`MCP_TOKEN_MAX_ACTIVE_PER_USER`, `api/app/mcp_tokens.py`), e a conexão OAuth conta nele.
- O CORS do app libera só `CORS_ALLOWED_ORIGINS` com credenciais (`api/app/main.py`, comentário da seção de CORS; `infra/lambda_api_core.tf`). Clientes web de outra origem não podem depender do middleware para o registro JSON.
- A URL pública não pode vir só do `Host` recebido: o API Gateway e o `X-Forwarded-*` podem diferir da origem do cliente. Por isso existe `MCP_PUBLIC_BASE_URL`, definida em `infra/lambda_api_core.tf` como `https://${aws_api_gateway_domain_name.api.domain_name}`, que é `api.musclefit.com.br`.

## Alternativas consideradas

| Opção | Decisão e motivo |
|---|---|
| **Cognito** (servidor de autorização gerenciado) | **Descartado (decisão do Tech Lead, 2026-12-03).** Os usuários, o RBAC, `must_change_password` e a revogação por conexão (`revoked_at` em `mcp_tokens`) já vivem no banco da aplicação. Adotar o Cognito obrigaria a migrar ou duplicar contas, com custo e risco de divergência. Além disso, o Cognito não oferece CIMD. |
| **JWT assinado** (access token autocontido) | **Descartado (decisão do Tech Lead, 2026-12-03).** Um token opaco com hash (`_insert_token`, tabela `mcp_oauth_tokens`) permite revogar na hora: a conexão revogada (`revoked_at` em `mcp_tokens`) corta todos os access e refresh dela na próxima consulta ao banco (`resolve_oauth_access_token`, `_connection_usable`, `mcp_oauth_store.py`). Um JWT válido só deixa de valer quando expira; revogá-lo antes exigiria lista de bloqueio, o que anula a vantagem. |
| **Lista fechada de clientes** (só clientes aprovados) | Contraria a decisão do usuário: o servidor fica aberto a qualquer cliente MCP. O consentimento, com nome, domínio de retorno e escolha de domínios, substitui a lista. |
| **Só token pessoal** (status quo) | Não atende o claude.ai nem o app do Claude, que exigem OAuth (`docs/mcp/CONECTAR.md`, seção 2). |

## Decisão

- **Servidor de autorização próprio** no api-core, aberto a qualquer cliente MCP, com **consentimento logado**: o usuário logado escolhe os domínios e, se o cliente pediu `mcp:write`, a escrita. O consentimento só grava `granted_domains` e `granted_access` no pedido (`approve_request`, `api/app/mcp_oauth_store.py`). **A conexão (linha em `mcp_tokens`) nasce só na troca do código** (`exchange_code`).
- **Teto na conexão em dois pontos**: `MCP_TOKEN_MAX_ACTIVE_PER_USER` é checado no consentimento (`approve_request`; excesso vira 409 em `oauth_request_decision`, sem gravar código) e de novo na troca (`exchange_code`; excesso vira `invalid_grant` e consome o código). A segunda checagem cobre conexões criadas entre um e outro. **Reconexão no teto**: a contagem do consentimento desconta a conexão ativa do mesmo app (`approve_request`, `replaced`), porque a troca a revoga antes da checagem (`exchange_code`, `UPDATE mcp_tokens ... oauth_client_id`). Assim reconectar o mesmo app não é barrado pelo próprio teto.
- **Especificação 2026-07-28**, conferida em `mcp_oauth.py` (cabeçalho do módulo):
  - descoberta por RFC 9728 (`/.well-known/oauth-protected-resource/mcp`) e RFC 8414 (`/.well-known/oauth-authorization-server`);
  - cliente público com PKCE S256 obrigatório (`oauth_authorize`, `oauth_token`). `code_challenge` e `code_verifier` são validados pela RFC 7636: 43 a 128 caracteres de `[A-Za-z0-9-._~]` (`PKCE_VALUE_RE`, `mcp_oauth_store.py`);
  - `state` com no máximo `STATE_MAX_LENGTH` (512) caracteres;
  - `resource` (RFC 8707) fixado na URI canônica do `/mcp` (`resource_url`);
  - `iss` na resposta de autorização, inclusive nos erros (RFC 9207, `fail` e `oauth_request_decision`);
  - CIMD preferido: o `client_id` é a URL https do documento (`_load_cimd`, `_is_cimd_client_id`); DCR (RFC 7591, `oauth_register`) por compatibilidade.
- **Erro não redireciona cliente DCR** (RFC 9700 §4.11.2): `fail` (`mcp_oauth.py`) só devolve redirect para cliente CIMD, que tem identidade verificada; para DCR o erro vira página (`_authorize_page_error`). Pedido com `redirect_uri` fora do registrado também vira página, para todos os clientes.
- **Tokens opacos**: access com prefixo `MCP_OAUTH_ACCESS_PREFIX` (`mfa_`) e refresh com `MCP_OAUTH_REFRESH_PREFIX` (`mfr_`), ambos de `MCP_OAUTH_RANDOM_BYTES` (32) bytes aleatórios. Só o hash SHA-256 vai para `mcp_oauth_tokens`. O código de autorização também só existe como hash (`code_hash`). **TTLs por constante**: `MCP_OAUTH_CODE_TTL_SECONDS` (60 s, uso único), `MCP_OAUTH_REQUEST_TTL_SECONDS` (600 s, pedido de consentimento), `MCP_OAUTH_ACCESS_TTL_SECONDS` (3600 s) e `MCP_OAUTH_REFRESH_TTL_DAYS` (30).
- **Limpeza oportunista**: `create_request` apaga pedidos expirados sem código emitido, até `MCP_OAUTH_REQUEST_CLEANUP_LIMIT` (100) por chamada. Não há job agendado.
- **Rotação de refresh com detecção de reuso**: cada refresh trocado grava `replaced_by`. Apresentar de novo um refresh já substituído revoga a conexão inteira (`refresh`, `_revoke_connection`). O mesmo vale para o código de autorização repetido (`exchange_code`).
- **Conexão** = linha em `mcp_tokens` com `kind='oauth'`, `oauth_client_id` e `client_name`. Domínios e escrita são escolhidos no consentimento. A revogação é a do Perfil (`canRevokeMcpToken`, `frontend/src/app/(app)/perfil/McpTokensCard.tsx`), sem rota nova.
  - **Reconexão substitui**: reconectar o mesmo app (mesmo `client_id`) revoga a conexão anterior dele, em `exchange_code` (`UPDATE mcp_tokens ... oauth_client_id`), antes da checagem do teto.
  - **Expiração deslizante**: `mcp_tokens.expires_at` da conexão é o do refresh (`MCP_OAUTH_REFRESH_TTL_DAYS`, 30 dias) e volta a contar a cada renovação (`refresh`). Sem refresh vivo, a conexão sai do teto (`count_active_mcp_tokens` filtra `expires_at`, `api/app/mcp_tokens.py`) e o Perfil a mostra como expirada (`expired`).
- **Consentimento com identidade visível** (`frontend/src/app/(app)/conectar/ConectarClient.tsx`):
  - cliente CIMD: rótulo "Domínio verificado: <host do client_id>", com o host em destaque;
  - cliente DCR: selo "Não verificado", com o host de retorno em destaque;
  - o domínio de retorno aparece sempre; hosts com acento saem em punycode (`ascii_host`, IDNA);
  - o aviso "Só permita se você mesmo iniciou esta conexão agora" fica sempre visível.
- **SSRF no CIMD**: o host precisa resolver só para IPs públicos (`_public_ip`, `_resolve`). `_public_ip` também recusa NAT64 (`64:ff9b::/96`, `64:ff9b:1::/48`) e 6to4 (`2002::/16`), que embutem um IPv4 arbitrário. A conexão vai para o IP já validado (`_PinnedHTTPSConnection`, sem nova resolução), porta 443, sem redirecionamento, corpo limitado a `CIMD_MAX_BYTES` (32 KB).
- **Prazos da busca CIMD**: `CIMD_TIMEOUT_SECONDS` (3 s) vale por operação de socket; `CIMD_TOTAL_DEADLINE_SECONDS` (4 s) é o relógio total da busca (DNS, conexão e leitura). Busca concorrente limitada por `CIMD_FETCH_WORKERS` (4) por Lambda. Documento válido fica em cache por `CIMD_MAX_AGE_HOURS` (24 h).
- **Cache negativo do CIMD**: uma falha definitiva (documento inválido, status diferente de 200, endereço não público, JSON inválido, certificado inválido, DNS inexistente (`EAI_NONAME` ou `EAI_NODATA`)) fica registrada por `CIMD_NEGATIVE_CACHE_SECONDS` (300 s), por `client_id`, em até `CIMD_NEGATIVE_CACHE_MAX` (1000) entradas por processo (`_cimd_remember_failure`). Assim um `client_id` ruim não repete a busca a cada chamada. Certificado inválido (`ssl.SSLCertVerificationError`) vira `CimdError` em `_fetch_json`: falha definitiva, **sem fallback** para cadastro vencido. Falha de DNS (`socket.gaierror`, vindo de `_resolve`) só é definitiva com `EAI_NONAME` ou `EAI_NODATA` (`_DNS_DEFINITIVO`, `CimdError`); `EAI_AGAIN` e `EAI_FAIL` viram `CimdTransientError` (ver Fallback abaixo).
- **Fallback para CIMD vencido**: só **prazo esgotado, erro de rede ou DNS transitório** (`CimdTransientError`) usam o fallback, e não entram no cache negativo. Se já houver cadastro CIMD do cliente vencido, ele é usado somente se foi buscado há menos de `CIMD_STALE_FALLBACK_MAX_DAYS` (7) dias (`metadata_fetched_at`, `_client_for_authorize`). Caso contrário, a tela responde cliente desconhecido e a próxima chamada refaz a busca.
- **Limite por IP** (`THROTTLE_MAX_PER_IP` em `THROTTLE_WINDOW_MINUTES` minutos, tabela `password_reset_attempts`, helpers `_ip_blocked` e `_ip_attempt`). Um balde por rota, para que uma rota não bloqueie as outras:
  - `oauth_register`: escopo `THROTTLE_SCOPE_REGISTER` (`mcp_oauth_reg`); toda chamada conta, antes da validação; excesso responde 429 `slow_down`.
  - `oauth_authorize`: escopo `THROTTLE_SCOPE_AUTHORIZE` (`mcp_oauth_auth`); toda chamada conta, inclusive a busca CIMD; excesso responde a página 429 "Muitas requisições".
  - `_token_sync`: escopo `THROTTLE_SCOPE_TOKEN` (`mcp_oauth_tok`); o portão só lê (`_ip_blocked`) e **só a falha conta** (cliente desconhecido, código ou refresh rejeitado). Excesso responde 429 `slow_down`. Assim um cliente hospedado que renova tokens com sucesso não é punido, e muitos authorize do mesmo IP não bloqueiam a renovação.
  - **Limpeza dos baldes**: `_ip_attempt` chama `_cleanup_attempts`, que apaga, em best-effort, as linhas de `password_reset_attempts` com `scope IN` (as três constantes `THROTTLE_SCOPE_REGISTER`, `THROTTLE_SCOPE_AUTHORIZE` e `THROTTLE_SCOPE_TOKEN`) mais velhas que `THROTTLE_WINDOW_MINUTES` (15), até `THROTTLE_CLEANUP_LIMIT` (500) por chamada. Roda em ~1 de cada `THROTTLE_CLEANUP_EVERY` (20) chamadas, por sorteio (`random.randrange`), não por contador exato. Falha só registra log e não bloqueia a requisição. A limpeza não altera a contagem, porque a janela de leitura (`_ip_count`) é a mesma.
- **CORS só sem credenciais**: descoberta e token respondem `Access-Control-Allow-Origin: *` no próprio handler (`CORS_PUBLIC`), sem cookie nem `Authorization`. `*` nunca vale com credenciais.
- **`MCP_PUBLIC_BASE_URL` como origem canônica**: `public_base_url` usa a env quando existe. Na Lambda (`em_lambda_real`), sem ela as rotas `/oauth/*` e `/.well-known/*` respondem **503** ("Servidor OAuth sem base publica configurada."), sem derivar a origem de `X-Forwarded-*`. O `/mcp` **não** responde 503 por isso: o 401 sai sem `resource_metadata` (`_unauthorized`, `api/app/mcp_server.py`, que captura o `HTTPException`). Fora da Lambda (DEV), a origem é derivada de `X-Forwarded-*`. Em produção, `infra/lambda_api_core.tf` define a env.

## Trade-offs

- **Ganha-se**: nenhum sistema de login novo; a revogação e o teto de conexões são os do lote 1; o cliente não guarda segredo (cliente público com PKCE); o usuário vê o domínio de retorno e escolhe o que o agente lê e grava.
- **Paga-se**: o servidor de autorização é código próprio, com superfície pública (registro, token, descoberta, autorização) e SSRF tratado à mão. Há busca de metadados CIMD na rota de autorização, limitada por prazo, cache negativo e limite por IP.
- **Limite por IP não é garantia forte**: `_ip_attempt` grava a tentativa antes de contar, então as tentativas já confirmadas de requisições concorrentes entram na contagem. Mesmo assim, requisições em voo ainda não confirmadas podem passar do limite por algumas unidades. Serve para anti-abuso, não para cota exata.
- **Reuso do limite de senha**: o limite por IP grava na tabela `password_reset_attempts`, com um escopo por rota (`THROTTLE_SCOPE_REGISTER`, `THROTTLE_SCOPE_AUTHORIZE`, `THROTTLE_SCOPE_TOKEN`; cada um cabe no VARCHAR(16)). Reaproveita a tabela para não criar outra, ao custo de misturar os contadores no mesmo lugar.

## Consequências e limites

- Código novo: `api/app/mcp_oauth.py` (camada HTTP), `api/app/mcp_oauth_store.py` (banco, sem HTTP), tela `frontend/src/app/(app)/conectar/ConectarClient.tsx` (consentimento) e `api/db/migrations/132_mcp_oauth.py`.
- O `/mcp` aceita o access `mfa_` por `resolve_oauth_access_token` (`mcp_oauth_store.py`), além do `mfp_` pessoal. Para o `mfa_`, a conexão só vale com usuário ativo, sem troca de senha pendente, sem revogação e com `expires_at` nulo ou no futuro (`_connection_usable`, que confere `connection_expires_at`; chamado em `refresh` e em `resolve_oauth_access_token`). Essa checagem é defesa em profundidade: o refresh já mantém a expiração da conexão, e o `expires_at` do próprio access é conferido à parte em `resolve_oauth_access_token`.
- A escolha de escrita não pode ser ampliada depois: a conexão grava `access` no consentimento. Para escrever com outro nível, gera-se outra conexão.
- Nenhum motor muda: o servidor de autorização não calcula nada, e não há `ENGINE_VERSION` alterada.
- Clientes registrados por DCR ficam em `mcp_oauth_clients` sem limpeza automática; o crescimento depende do limite por IP.
- **Observação de produto (CIMD compartilhado)**: no CIMD o `client_id` é a URL do documento, a mesma em todas as instalações do mesmo app. Conectar o mesmo app em outro dispositivo substitui a conexão anterior do mesmo usuário (`exchange_code`, revogação por `user_id` e `oauth_client_id`): o dispositivo antigo perde o acesso e precisa conectar de novo. Com CIMD não há conexões paralelas do mesmo app; no DCR cada registro tem o seu `client_id`, então esse efeito não existe.
- **Erro de DNS no CIMD** (tratado nesta rodada): `_resolve` (`socket.getaddrinfo`) deixa o `socket.gaierror` subir, e `_fetch_json` decide pelo `errno`. `EAI_NONAME` e `EAI_NODATA` (host inexistente ou sem registro) são `CimdError`: cache negativo por `CIMD_NEGATIVE_CACHE_SECONDS` (300 s), sem fallback. `EAI_AGAIN` e `EAI_FAIL` (falha temporária do resolvedor) são `CimdTransientError`: sem cache negativo, com o fallback de CIMD vencido. `EAI_NODATA` só existe onde `socket` o define (`hasattr`).

### Limites medidos em produção (WAF atual)

Medido pelo Tech Lead em produção, com o WAF atual (`infra/api_gateway_borda.tf`):

- **Fluxo web passa**: `GET /oauth/authorize` com URLs https na query, `POST /oauth/token` com formulário, descoberta `/.well-known/*` e `POST /oauth/register` com redirect https.
- **Loopback bloqueado**: `POST /oauth/register` com redirect de loopback (`http://127.0.0.1` ou `localhost`) é bloqueado pelo WAF com **403**. Clientes nativos que fazem OAuth com callback local (ex.: Claude Code via OAuth) **não conectam por OAuth**.
- **Caminho deles**: continuam pelo token pessoal `mfp_...` (ADR 0051). **Decisão: não afrouxar o WAF** para liberar o loopback.

### Riscos e mitigações

- **Nome de app falso**: um cliente pode se registrar com qualquer nome. Mitigação: a tela mostra o **domínio de retorno** (`redirect_host`, `formatRedirectHost`), o site informado pelo cliente (`client_uri`, só https), o selo **"Domínio verificado"** (CIMD) ou **"Não verificado"** (DCR), e o aviso "Só permita se você mesmo iniciou esta conexão agora". O nome é exibido, mas não é prova de identidade.
- **Spam de DCR**: qualquer um pode criar clientes. Mitigação: `THROTTLE_MAX_PER_IP` em `oauth_register`, contando cada chamada antes da validação. Os clientes ficam gravados em `mcp_oauth_clients`; não há limpeza automática (ver Próximos passos).
- **`must_change_password` descarta o retorno do login**: um usuário com troca de senha pendente é levado para `/perfil?troque-senha=1` (`frontend/src/app/LoginClient.tsx`, ramo `must_change_password`), e o `nextPath` que traria de volta ao `/conectar?pedido=...` é descartado. O pedido tem vida de `MCP_OAUTH_REQUEST_TTL_SECONDS`, e a consulta e a decisão usam `require_session_credential`, que depende de `get_current_identity` (`api/app/security.py`, que responde 403 `must_change_password` fora de `_MUST_CHANGE_EXEMPT`). Resultado: o usuário precisa trocar a senha e iniciar a conexão de novo pelo cliente. Não há perda de dados nem de acesso indevido.
- **Refresh vazado**: o reuso revoga a conexão (ver Decisão). O custo é uma reconexão.
- **Pedido ou código expirado**: a tela mostra "Pedido inválido ou expirado" (404/410); a troca de código depois de `MCP_OAUTH_CODE_TTL_SECONDS` vira `invalid_grant`.
- **Código aprovado e revogação geral** (**risco aceito**): um código já aprovado sobrevive à revogação geral de conexões (troca ou reset de senha, `revoke_all_mcp_tokens`) por até `MCP_OAUTH_CODE_TTL_SECONDS` (60 s). `exchange_code` não confere a revogação, então a troca ainda cria uma conexão. Explorar isso exige sessão já comprometida, e a troca de senha revoga as outras sessões do usuário (`token_hash <> %s`, `api/app/auth.py`).

## Impacto em produção

- **Migração 132** (`api/db/migrations/132_mcp_oauth.py`): aditiva e idempotente. Acrescenta três colunas a `mcp_tokens` (`kind` com padrão `pessoal`, `oauth_client_id`, `client_name`) e cria `mcp_oauth_clients`, `mcp_oauth_requests` e `mcp_oauth_tokens`. Não reescreve linhas existentes. Falha se `mcp_tokens` não existir, sem executar nenhum statement. **Sem a migração 132, o token pessoal responde 503** (informado pelo Tech Lead; o código novo lê `kind` em `mcp_tokens`).
- **Promoção**: exige `RUN_DB_MIGRATIONS=true` (para aplicar a 132) e `run_terraform=true` (env), para que `MCP_PUBLIC_BASE_URL` entre na Lambda. Sem `RUN_DB_MIGRATIONS=true` a promoção não está completa.
- **Smoke após o deploy**: `GET https://api.musclefit.com.br/.well-known/oauth-authorization-server` deve devolver `issuer` = `https://api.musclefit.com.br`, e `GET https://api.musclefit.com.br/.well-known/oauth-protected-resource/mcp` deve apontar o `resource` para `https://api.musclefit.com.br/mcp`. Pendente: a executar na promoção.
- **Rotas públicas novas**: `/.well-known/oauth-*`, `/oauth/*` no api-core. Entram pelo `{proxy+}` (`infra/api_gateway.tf`, recurso de `path_part = "{proxy+}"`), que já encaminha `/mcp*` (`api/app/main.py`, comentário do catch-all). Nenhuma rota nova no API Gateway.
- **Terraform**: `infra/lambda_api_core.tf` ganha `MCP_PUBLIC_BASE_URL`. Sem ela, as rotas OAuth respondem 503 (ver Decisão).
- **WAF** (`infra/api_gateway_borda.tf`): a regra `limite-auth-por-ip` cobre só `POST` em `/auth/*` e `/devices/pair`; as rotas `/oauth/*` ficam fora dela. Elas entram no limite geral por IP (`waf_rate_limit_geral_5min`) e no limite próprio do app (`THROTTLE_MAX_PER_IP`). O Core Rule Set (`aws-crs`, em bloqueio) inspeciona URI e query string. O efeito medido está em "Limites medidos em produção": o loopback no registro é bloqueado com 403.
- Sem migração de dados, sem mudança de motor e sem `ENGINE_VERSION`.

## Próximos passos

- **Revogação RFC 7009** (`/oauth/revoke`): não existe no código. Só entra se um cliente precisar revogar por protocolo; hoje a revogação é pelo Perfil.
- **Rate limit por token**: ainda inexistente (ADR 0051), e agora também para o access `mfa_`.
- **Callback local (loopback)**: só se o usuário decidir abrir exceção no WAF. Hoje a decisão é não afrouxar.
- **Limpeza de `mcp_oauth_clients` (DCR sem uso)**: hoje nenhum cliente DCR é apagado (ver Consequências e limites); a contenção é só o limite por IP em `oauth_register`. Entra com critério de desuso definido.
