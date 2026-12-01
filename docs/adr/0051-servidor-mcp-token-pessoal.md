# ADR 0051: Servidor MCP somente leitura com token pessoal (issue #417, lote 1)

- **Status**: Aceita, 2026-12-01. O código está na branch `feat/mcp-leitura-417` e ainda não foi promovido a produção. A migração 130 (`mcp_tokens`) só é aplicada na promoção.
- **Data**: 2026-12-01
- **Relaciona-se a**: issue #417; ADR 0011 (RBAC por grupos, que as rotas consultadas continuam aplicando); ADR 0050 (contrato único do resumo do estimador, lido pelo servidor como qualquer rota); `docs/CODEBASE_MAP.md` (Lambda `api-core` e `engines`); `docs/motores/FONTES_DA_VERDADE.md` (os valores vêm dos motores, o servidor não calcula).

## Contexto

Agentes de IA (Claude Code, Claude Desktop e outros clientes MCP) pediram acesso aos dados do próprio usuário para responder perguntas sobre treino, nutrição e evolução corporal. Restrições verificáveis no código:

- A API autentica por `X-API-Token` ou pelo cookie `musclefit_session` (`api/app/security.py`, `get_current_identity` e `resolve_identity_from_credentials`). Há três fontes: token mestre, token de dispositivo pareado (relógio) e sessão de login. Nenhuma delas serve para um agente: o token mestre dá acesso amplo, e a sessão expira e não é revogável por finalidade.
- O backend é uma base de código que gera imagens de Lambda. A imagem `api-core` copia `app/` inteiro (`api/Dockerfile`, `COPY app /app/app`), então `main` e `main_engines` estão no mesmo processo.
- O API Gateway REST v1 não faz streaming de resposta (`docs/CODEBASE_MAP.md`, roteamento por path entre `api-core` e `engines`), e o limite de integração é de 29 s.
- Os motores já são a fonte única das regras (`docs/motores/FONTES_DA_VERDADE.md`). Qualquer cálculo novo no servidor violaria essa regra.

O lote 1 precisa de uma credencial que o usuário possa criar, limitar e revogar, sem expor o token mestre nem a sessão de login.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Autenticação do agente | Token pessoal `mfp_...`, só hash SHA-256 no banco, exibido uma vez, revogável, validade opcional, domínios `treino`/`nutricao`/`evolucao` | OAuth 2.1 agora | OAuth exige metadados, registro de cliente, redirecionamento e tela de consentimento. É necessário para o conector do claude.ai, mas não para Claude Code nem Claude Desktop com cabeçalho. Fica para lote próprio |
| Autenticação do agente | Token pessoal | Reusar o token mestre ou a sessão de login | Dão acesso total ou expiram sem controle por finalidade. O token mestre nunca é sugerido para MCP |
| Número de servidores | Um servidor `POST /mcp` com ferramentas por domínio, filtradas pelo token | Um servidor por domínio (treino, nutrição, evolução) | Uma credencial, um ponto de autenticação e uma só Lambda. A filtragem por domínio é feita no `tools/list` e no `tools/call` (`api/app/mcp_server.py`, `_find_tool`) |
| Implementação do protocolo | Implementação própria, sem estado, com respostas JSON | SDK oficial `mcp` com transporte Streamable HTTP | Sem streaming no API Gateway REST v1, o transporte se resume a JSON por POST, o que é simples de implementar. Não foi adicionada dependência nova (`api/requirements*.txt` não lista `mcp`). Reavaliar se o lote de escrita precisar de sessão ou notificações do servidor |
| Execução das ferramentas | Despacho ASGI em processo para a rota REST existente (`_asgi_get`), com a identidade publicada por contextvar | Chamar a API pública por HTTP | Herda RBAC, validação e valores dos motores sem duplicar código e sem salto de rede pela borda. Um HTTP interno exigiria outra credencial e passaria pelo WAF e pelo API Gateway |
| Acesso do token | O `mfp_` só autentica em `/mcp`; a API REST o recusa com 401 (`resolve_identity`) | O `mfp_` também autenticar na API REST | Limita o raio de dano de um token vazado às leituras expostas pelas ferramentas |
| Gestão dos tokens | Só por sessão de login (`require_session_credential`, `api/app/mcp_tokens.py`) | Gerir tokens com token MCP ou mestre | Um agente não cria nem revoga credenciais. Token mestre e dispositivo também recebem 403 |

## Decisão

- Um único endpoint `POST /mcp` no `api-core` (`api/app/mcp_server.py`), com JSON-RPC 2.0, respostas `application/json` e sem estado. `GET` e `DELETE` respondem 405. Versão do protocolo: `2026-07-28` e, para clientes antigos, `2025-11-25`, `2025-06-18` e `2025-03-26`.
- Autenticação por `Authorization: Bearer mfp_...`. `resolve_mcp_token` (`api/app/mcp_tokens.py`) aceita o token só se não estiver revogado nem expirado, e se o usuário estiver ativo e sem troca de senha pendente. Falha de banco vira 503, nunca 401.
- Gestão em `POST /mcp-tokens`, `GET /mcp-tokens` e `DELETE /mcp-tokens/{id}`, só com sessão de login. O token cru aparece uma única vez, na resposta da criação. A tela é o card "Conexões MCP" do Perfil (`frontend/src/app/(app)/perfil/McpTokensCard.tsx`).
- Ferramentas são fixas no código (`_build_tools`): cada uma tem método `GET` e caminho fixo. O agente nunca escolhe o caminho; parâmetros de caminho são inteiros ou datas ISO validados antes da montagem da URL (`Tool.build`).
- Cada chamada é despachada em processo para `main` (domínio `core`) ou `main_engines` (domínio `engines`). A identidade do dono do token vai por contextvar (`security.mcp_internal_identity`), e a própria rota aplica RBAC. O servidor não calcula nem reinterpreta nada.
- Ferramentas do lote 1 (todas com `readOnlyHint`):

| Ferramenta | Domínio | Rota consultada | Parâmetros |
|---|---|---|---|
| `listar_planos_treino` | treino | `/workout-plans` | `status` (texto), `limit` |
| `obter_plano_treino` | treino | `/workout-plans/{plan_id}` | `plan_id` (obrigatório) |
| `historico_sessoes_treino` | treino | `/analytics/dashboard-workout-sessions` | `days`, `limit` |
| `progressao_exercicio` | treino | `/analytics/dashboard/exercises/{exercise_id}/progress` | `exercise_id` (obrigatório), `window`, `date_from`, `date_to`, `limit` |
| `exercicios_sem_progressao` | treino | `/analytics/dashboard/exercises/progression-stall` | nenhum |
| `nutricao_hoje` | nutricao | `/nutrition/today` | `user_id` (opcional) |
| `nutricao_dia` | nutricao | `/nutrition/days/{local_date}` | `local_date` (obrigatório), `user_id` |
| `plano_alimentar` | nutricao | `/nutrition/me/plan` | nenhum (só o próprio dono) |
| `composicao_corporal` | evolucao | `/body-composition` | `limit` |
| `medidas_corporais` | evolucao | `/body-measurements` | `site`, `date_from`, `date_to`, `limit`, `offset` |
| `painel_corporal` | evolucao | `/analytics/dashboard/body` | `window`, `date_from`, `date_to` |

- Argumentos desconhecidos são recusados (`additionalProperties: false`). Strings são limitadas a `MAX_STRING_ARG_LENGTH` caracteres e inteiros a `MAX_INT_DIGITS` dígitos em texto e ao intervalo não negativo abaixo de 2^63 (`api/app/mcp_server.py`, `_validate`). Valor inválido vira erro de ferramenta (422 `validacao`), nunca 500. `window` usa o enum `WindowKind` (`api/app/intelligence/dashboard/contracts.py`), publicado no `inputSchema` do `tools/list`.
- As instruções do servidor (`SERVER_INSTRUCTIONS`) mandam o agente tratar texto livre (nomes, anotações, alimentos) como dado, não como instrução. É orientação ao modelo, não barreira técnica.
- Respostas limitadas por `MAX_RPC_RESPONSE_BYTES` (`api/app/mcp_server.py`, 3 MB). A margem sob o limite de 6 MB da Lambda síncrona cobre o escape ou base64 que o proxy aplica ao corpo. O teto é aplicado em `_asgi_get`, que interrompe a leitura da rota ao passar do teto, e de novo na resposta da rota (`dispatch_tool`) e no envelope JSON-RPC final (`_rpc_result`). Estouro vira erro de ferramenta 413 com a mensagem `_TOO_BIG_DETAIL`, nunca resposta truncada.
- Corpo da requisição limitado por `MAX_RPC_REQUEST_BYTES` (64 KB, `mcp_post`). Estouro responde HTTP 413 de conexão, `{"detail": "Corpo grande demais."}`, sem envelope JSON-RPC. A checagem do token vem antes, então um corpo grande sem token válido recebe 401 e não é lido.
- Redirecionamento (3xx) da rota não é seguido e vira erro de ferramenta (`_tool_result`, status >= 300).
- Cada usuário tem no máximo `MCP_TOKEN_MAX_ACTIVE_PER_USER` tokens ativos (não revogados e não expirados). A criação além do teto responde 409 (`api/app/mcp_tokens.py`).
- Logs: `mcp.tool_call` registra só `token_id`, `user_id` (dono do token), `target_user_id` (aluno alvo, só quando a ferramenta recebe `user_id`), ferramenta, status e duração. Nunca o token nem o conteúdo consultado. O `target_user_id` é a trilha de auditoria de leitura de aluno por personal ou admin. Ele fica `null` quando a validação falha antes do despacho.

## Trade-offs

- Sem OAuth, o conector do claude.ai não funciona neste lote. Ganha-se um lote menor e revisável; paga-se a espera pelo fluxo OAuth.
- Sem SDK, o código de protocolo é próprio e precisa acompanhar as revisões da especificação. Em troca, não há dependência nova nem transporte com estado.
- Despacho em processo acopla o servidor às rotas: uma mudança de contrato numa rota altera a ferramenta na mesma entrega. Em troca, não há duplicação de regra nem credencial interna.
- Um token com papel de personal ou admin alcança dados de terceiros através de `user_id`, sempre limitado pelo RBAC da rota. Quem gera o token responde pelo que o agente pode ler.
- Sem paginação por deslocamento no histórico de sessões: para ver períodos mais antigos, reduz-se `days`.

## Consequências

- Um token vazado dá leitura dos domínios marcados, até ser revogado ou expirar. Por isso a interface avisa e a revogação é imediata (`resolve_mcp_token` consulta `revoked_at` a cada chamada).
- Troca de senha pelo próprio usuário e logout **não revogam** tokens MCP: `auth.py` (`/auth/logout`, `/auth/change-password`) só revoga `user_sessions`. Trocar a senha não é o caminho para cortar um vazamento; a revogação da conexão é.
- Reset administrativo (`users.py`) liga `must_change_password` e revoga as sessões. `resolve_mcp_token` recusa o token enquanto a flag estiver ligada, mas a flag cai quando o usuário troca a senha, e o token volta a valer sem ação do dono. Risco aceito no lote 1; a documentação manda revogar a conexão se o reset foi feito por suspeita de vazamento. Fechar isso exigiria revogar tokens no reset, o que fica para o lote de escrita.
- Usuário inativo bloqueia o token na chamada seguinte, sem revogação.
- Falha na importação do router MCP não derruba a API: `main.py` registra o erro em log e `/mcp` deixa de existir (404).
- O limite de 25 s por despacho (`DISPATCH_TIMEOUT_SECONDS`, prazo único que inclui o import preguiçoso das rotas de análise na primeira chamada) fica abaixo dos 29 s do API Gateway; estouro vira 504 de ferramenta.
- Mudanças de contrato nas rotas consultadas precisam de teste nas ferramentas: `api/tests/unit/test_mcp_server.py` e `api/tests/unit/test_mcp_tokens.py` existem na branch, e a execução deles é do lote de verificação.
- A migração 130 cria `mcp_tokens` com `UNIQUE` em `token_hash` e chave estrangeira com `ON DELETE CASCADE`. É aditiva e idempotente.

## Impacto em produção

Nova rota `POST /mcp` e rotas `/mcp-tokens`, nova tabela `mcp_tokens` (migração 130, aditiva). Pelos trechos de identidade lidos em `security.py` (`resolve_identity`, `_MCP_IDENTITY`, `mcp_internal_identity`), a mudança acrescenta a recusa de prefixos `mfp_` e `mcpi_` no header e o contexto do despacho interno; nenhuma rota existente muda de resposta para tokens comuns. Nenhum cálculo, meta ou motor muda, e nenhuma `ENGINE_VERSION` é alterada. A promoção exige `RUN_DB_MIGRATIONS` para aplicar a migração 130.

## Próximos lotes

- **Lote 2: escrita.** Idempotência por chave, auditoria de cada escrita e aprovação do usuário antes de gravar.
- **Lote 3: rascunhos de planos.** Criação de rascunho de ficha ou de plano alimentar, sempre sem publicar.
- **Lote 4: OAuth.** Necessário para o conector do claude.ai e para clientes que não aceitam cabeçalho fixo.

## Limitações abertas

- Os testes unitários do servidor e dos tokens existem na branch; a execução e a validação em cliente real (Claude Code e Claude Desktop) ainda não foram registradas.
- Não há limite de taxa por token no código do servidor.
- Os parâmetros `status` (ficha) e `site` (medidas) são validados pela rota, não pelo servidor.
- O teto de tokens ativos não tem trava: a contagem e o insert não são atômicos (`api/app/mcp_tokens.py`, comentário `shortcut`). Duas criações simultâneas podem passar do teto em 1. Aceito no lote 1; a correção é uma trava por usuário.
- Sem política de reset de tokens MCP ao trocar senha ou ao resetar por administrador (ver Consequências).
