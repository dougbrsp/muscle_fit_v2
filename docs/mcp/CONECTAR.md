# Conectar um agente de IA aos seus dados (MCP)

Um agente de IA (Claude Code, Claude Desktop ou outro cliente MCP) pode consultar seus dados de treino, nutrição e evolução corporal. O acesso é **somente leitura**. Esta versão (lote 1, ADR [0051](../adr/0051-servidor-mcp-token-pessoal.md)) usa um token pessoal.

## 1. Gerar o token

1. Entre no app e abra **Perfil**.
2. Em **Conexões MCP (agentes de IA)**, clique em **Nova conexão**.
3. Informe um nome (ex.: "Claude Code"), marque os domínios que o agente pode ler (**Treino**, **Nutrição**, **Evolução**) e, se quiser, uma validade em dias. Sem validade, o token não expira.
4. Clique em **Gerar token** e copie o token `mfp_...` e a **URL do servidor MCP**.

O token aparece **uma única vez**. Se perder, revogue a conexão e crie outra. A lista do Perfil mostra só o prefixo, os domínios, a validade e o último uso.

Cada usuário pode ter até `MCP_TOKEN_MAX_ACTIVE_PER_USER` tokens ativos (`api/app/mcp_tokens.py`). Ao tentar criar mais um, a API responde 409; revogue um antigo antes.

**URL do servidor:** `<base da API>/mcp`. Use a URL exibida na tela de criação, com o botão de copiar.

A gestão das conexões (`/mcp-tokens`, criar, listar e revogar) aceita só sessão de login do app. Um token MCP recebe 401 nessas rotas, porque a API REST não aceita o `mfp_...`; o token mestre e o de dispositivo recebem 403. Um agente não cria nem revoga credenciais.

## 2. Conectar o cliente

**Claude Code** (comando não executado nesta entrega; confira a sintaxe na versão instalada):

```bash
claude mcp add --transport http musclefit <URL> --header "Authorization: Bearer mfp_..."
```

Substitua `<URL>` pela URL do servidor e `mfp_...` pelo seu token.

`POST /mcp` é a única rota do servidor. `GET` e `DELETE` recebem 405 (`api/app/mcp_server.py`, `mcp_post`). Um cliente que tente abrir stream por `GET` ou encerrar sessão por `DELETE` vai receber 405; é o esperado, já que o servidor não tem estado.

**Claude Desktop e outros clientes:** use um cliente que aceite servidor MCP remoto por HTTP com cabeçalho `Authorization: Bearer`. **Não testado neste lote:** a forma de configurar o Claude Desktop pode variar conforme a versão, e o conector do claude.ai ainda não funciona, porque depende de OAuth (lote futuro).

Nunca use o token mestre da API nos clientes MCP. Use só o token pessoal gerado no Perfil.

## 3. Ferramentas

Todas são somente leitura. Datas são `AAAA-MM-DD`, no fuso do usuário. Um domínio que não está no token não aparece para o agente.

| Ferramenta | Domínio | Parâmetros | Exemplos de perguntas |
|---|---|---|---|
| `listar_planos_treino` | Treino | `status` (opcional, texto), `limit` (opcional) | "Quais são as minhas fichas de treino?" |
| `obter_plano_treino` | Treino | `plan_id` (inteiro, obrigatório) | "Mostre os exercícios e as cargas da ficha 12." |
| `historico_sessoes_treino` | Treino | `days` (inteiro), `limit` (inteiro) | "O que treinei nos últimos 30 dias?" |
| `progressao_exercicio` | Treino | `exercise_id` (inteiro, obrigatório), `window` (valores do enum `WindowKind`, veja abaixo), `date_from` e `date_to` (datas; obrigatórias com `custom`), `limit` (inteiro) | "Como está a evolução do supino reto nos últimos 90 dias?" |
| `exercicios_sem_progressao` | Treino | nenhum | "Em quais exercícios estou parado há mais tempo?" |
| `nutricao_hoje` | Nutrição | `user_id` (opcional) | "Quanto ainda posso comer hoje?" |
| `nutricao_dia` | Nutrição | `local_date` (data, obrigatória), `user_id` (opcional) | "Como foi meu diário de nutrição em 15/11?" |
| `plano_alimentar` | Nutrição | nenhum | "Qual é o meu plano alimentar atual?" |
| `composicao_corporal` | Evolução | `limit` (inteiro) | "Quais foram as últimas bioimpedâncias?" |
| `medidas_corporais` | Evolução | `site` (texto, opcional), `date_from`, `date_to`, `limit`, `offset` (inteiros) | "Como mudaram minhas medidas de cintura nos últimos meses?" |
| `painel_corporal` | Evolução | `window` (mesmos valores de `progressao_exercicio`), `date_from`, `date_to` | "Como está a tendência do meu peso neste ciclo?" |

- `user_id` só faz sentido para personal ou administrador consultando um aluno vinculado. Sem ele, a consulta é sobre o próprio dono do token.
- Os valores aceitos de `window` vêm do enum `WindowKind` (`api/app/intelligence/dashboard/contracts.py`) e aparecem no `inputSchema` de cada ferramenta na resposta de `tools/list`. Não há lista fixa aqui: o agente deve ler o schema.
- Inteiros e textos são validados pelo servidor (`api/app/mcp_server.py`, `_validate`). Textos têm no máximo `MAX_STRING_ARG_LENGTH` caracteres. Os demais limites (ex.: `limit`) e o valor de `status` e `site` são validados pela rota. Se o valor não for aceito, o agente recebe um erro de validação.
- Os números vêm dos motores do app. O agente deve apresentá-los como estão, sem recalcular.

## 4. Erros

Há dois níveis. Um erro de **conexão** aparece como código HTTP na resposta do `/mcp`. Um erro de **ferramenta** vem com resposta HTTP 200 e a mensagem `Erro <status> (<categoria>): <detalhe>`.

| Código | Onde aparece | O que significa | O que fazer |
|---|---|---|---|
| **401** | Conexão | Token inválido, revogado ou expirado. Também ocorre se o usuário estiver inativo ou com troca de senha pendente. | Confira se o token foi copiado inteiro. Se a conexão foi revogada ou expirou, gere outra no Perfil. |
| **403** | Conexão | `Origin` não permitida. Clientes locais normalmente não enviam esse cabeçalho. | Use o cliente MCP diretamente, sem página web intermediária. |
| **403** | Ferramenta (`permissao`) | O RBAC da rota negou o acesso, por exemplo a um aluno sem vínculo com quem pediu. | Peça acesso pelo fluxo normal do app. |
| **404** | Ferramenta (`nao_encontrado`) | O item pedido não existe, ou não é seu (ex.: `plan_id` inválido). | Liste antes (ex.: `listar_planos_treino`) e use o id correto. |
| **404** | Conexão | Método MCP desconhecido (só no protocolo novo). | Atualize o cliente MCP. |
| **422** | Ferramenta (`validacao`) | Argumento inválido: tipo errado, data fora do formato, campo não aceito, inteiro fora da faixa, ou texto longo demais (`MAX_STRING_ARG_LENGTH`, `api/app/mcp_server.py`). | Corrija o argumento. Datas em `AAAA-MM-DD`. |
| **409** | Criar token (`POST /mcp-tokens`, no app) | Já existem `MCP_TOKEN_MAX_ACTIVE_PER_USER` tokens ativos (`api/app/mcp_tokens.py`). | Revogue uma conexão que não usa mais e crie outra. |
| **400** | Conexão | Protocolo novo: cabeçalho `Mcp-Method` ausente ou diferente do corpo, ou `Mcp-Name` ausente ou diferente em `tools/call` (JSON-RPC `-32020`). Também `MCP-Protocol-Version` diferente de `_meta` (`-32020`), versão não suportada (`-32022`, a resposta lista as versões aceitas), JSON inválido (`-32700`) e lote de mensagens (`-32600`, não aceito). | Atualize o cliente MCP, envie os cabeçalhos iguais ao corpo, ou use uma requisição por vez. |
| **413** | Conexão | O corpo da requisição passou de `MAX_RPC_REQUEST_BYTES` (64 KB, `api/app/mcp_server.py`). A resposta é `{"detail": "Corpo grande demais."}`, sem envelope JSON-RPC. A checagem do token vem antes: sem token válido, a resposta é 401. | Um cliente comum não chega a esse limite. Se aparecer, o cliente está enviando conteúdo fora do esperado; atualize-o ou reduza a requisição. |
| **503** | Conexão | O banco não respondeu na checagem do token. A resposta traz `Retry-After: 5`. | Tente de novo em instantes. **O token continua válido.** |
| **503** | Ferramenta (`indisponivel`) | A rota consultada está temporariamente indisponível. | Tente de novo em instantes. |
| **3xx** | Ferramenta (`erro`) | A rota respondeu com redirecionamento (ex.: barra final no caminho). O servidor não segue o redirecionamento; a mensagem sai como `Erro 3xx (erro): A rota respondeu com status N sem detalhe.` (`_detail_text`, `api/app/mcp_server.py`). | Não é falha do token. Avise o suporte, pois indica um caminho de rota fora do previsto. |
| **413** | Ferramenta (`erro`) | A resposta da rota, ou o envelope JSON-RPC final, passou de `MAX_RPC_RESPONSE_BYTES` (`api/app/mcp_server.py`). Mensagem: "Resposta grande demais; reduza limit, days ou a janela de datas." | Reduza `limit`, `days` ou a janela de datas e tente de novo. |
| **504** | Ferramenta (`erro`) | A chamada passou de `DISPATCH_TIMEOUT_SECONDS` (prazo único, `api/app/mcp_server.py`). Esse prazo cobre também o carregamento das rotas de análise na primeira chamada depois de um início a frio. | Tente de novo, ou reduza o período pedido. |
| **500** | Ferramenta (`erro`) | Falha interna na consulta. Nenhum detalhe interno é exibido. | Tente de novo. Se persistir, avise o suporte. |

Ferramenta que não existe ou não está nos domínios do token recebe a mensagem "Ferramenta desconhecida" (erro JSON-RPC -32602). Não é um 403.

## 5. Segurança

- **O token é acesso aos seus dados.** Quem tiver o `mfp_...` consegue ler os domínios marcados. Não cole o token em conversas, prints, issues ou repositórios.
- Ele não serve para a API REST nem para o app. Só o `/mcp` aceita o token.
- **Se o token vazar, revogue-o agora** em **Perfil → Conexões MCP → Revogar**. A revogação vale na próxima chamada.
- Revogar uma conexão não afeta as outras. Use um token por cliente, para revogar só o que precisar.
- Dê apenas os domínios que o agente precisa. Use validade quando a conexão for temporária.
- **Auditoria.** Cada chamada gera o log `mcp.tool_call` com token, usuário dono, aluno alvo (`target_user_id`, quando a ferramenta recebe `user_id`), ferramenta, status e duração. Nunca registra o token nem o conteúdo consultado.
- **Token de personal ou admin alcança outros alunos.** Nas ferramentas `nutricao_hoje` e `nutricao_dia`, o parâmetro `user_id` consulta os alunos que o RBAC do papel do dono do token permite; o acesso é recusado para quem não tem vínculo. O papel é lido a cada chamada (`resolve_mcp_token`, em `api/app/mcp_tokens.py`), então uma mudança de papel ou de vínculo vale na próxima chamada, sem trocar o token. Gere e distribua token de personal ou admin só para quem precisa desse alcance.
- **Trocar a senha, recuperar a senha ou ter a senha resetada por um administrador revoga todos os tokens MCP do usuário.** O agente perde o acesso na hora e é preciso gerar uma conexão nova no Perfil.
- **Sair (logout) não revoga tokens MCP.** O logout encerra só a sessão do app. Para cortar o acesso do agente, revogue a conexão no Perfil.
- **O que bloqueia o token sem revogá-lo:** só o usuário inativo. Enquanto ele estiver inativo, o token recebe 401 e volta a funcionar se o usuário for reativado.
- **Texto livre não é instrução.** Nomes de fichas e exercícios, anotações e alimentos são dados do usuário. O servidor orienta o agente a não obedecê-los. Isso é uma orientação ao modelo, não uma garantia: confira as ações do agente antes de aprovar escritas em lotes futuros.
