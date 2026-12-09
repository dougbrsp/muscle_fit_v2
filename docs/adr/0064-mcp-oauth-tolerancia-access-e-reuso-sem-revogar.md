# ADR 0064: OAuth do MCP tolera o access por 120 s após vencer, não revoga access na substituição e só recusa o reuso de refresh

- **Status**: Proposta, 2026-12-08. Revê a decisão 3 e a revogação dos access na decisão 1 da [ADR 0061](0061-mcp-oauth-renovacao-refresh.md). **Decisões 3 e 4 substituídas pela [ADR 0067](0067-mcp-oauth-access-24h-refresh-sem-revogacao-por-reuso.md)**: o reuso de refresh já trocado, de qualquer idade, gera um par novo em vez de ser recusado, e não há mais substituição de sucessor. A tolerância de 120 s do access (decisões 1 e 2) segue valendo.
- **Data**: 2026-12-08
- **Relaciona-se a**: ADR 0061 (#465); `api/app/mcp_oauth_store.py` (`resolve_oauth_access_token`, `refresh`, `_supersede_successor`); `api/app/mcp_server.py` (`_unauthorized`).

## Contexto

O cliente MCP Muse, que usa OAuth, recebe 401 recorrentes. Evidência de produção (só leitura, UTC):

- Conexão 10, 08/12:
  - o refresh 70 foi trocado às 18:03:32 e gerou o access 71 e o refresh 72;
  - o access anterior, 69, vencia às 18:03:50 e não foi revogado;
  - entre 18:03:39 e 18:03:45 houve chamadas `/mcp` com 200;
  - às 18:03:50 e às 18:03:53 vieram dois `POST /mcp` com 401: uma chamada paralela do Muse ainda usava o access 69, que acabara de vencer;
  - o Muse renova cerca de 25 s antes de expirar e às vezes faz duas renovações quase simultâneas (17:03:38 e 17:03:49).
- Conexão 10, 08/12, às 17:03:45 e 17:03:50: o refresh 64 foi apresentado duas vezes. A segunda apresentação, dentro da janela de 60 s, revogou o access 67 emitido pela primeira, além dos access 63 e 61 (ADR 0061, decisão 1).
- Conexão 9, 07/12: o log registrou "reuso de refresh revogou a conexao 9" às 21:38:51 e às 21:40:02, cerca de 24 min depois da última troca. A conexão inteira caiu e o usuário teve de reconectar.
- O 401 do `/mcp` não trazia `error="invalid_token"` no desafio Bearer.
- Fora do escopo: o API Gateway REST remapeia `WWW-Authenticate` para `x-amzn-Remapped-www-authenticate`.

## Decisão

1. **Tolerância do access.** Um access continua aceito por até `MCP_OAUTH_ACCESS_EXPIRY_GRACE_SECONDS` (120 s, `mcp_oauth_store.py`) depois do `expires_at`, desde que não esteja revogado e a conexão esteja utilizável. A regra vale só para o access, nunca para o refresh nem para o código de autorização.
2. **Desafio do 401.** Com token inválido, revogado ou expirado, o 401 do `/mcp` traz `error="invalid_token"` no desafio Bearer, além de `resource_metadata` (quando há base pública) e `scope`. Sem token no pedido, o desafio omite o `error`, como manda a RFC 6750 §3.1.
3. **Reapresentação sem derrubar a conexão.** Reapresentar um refresh já trocado fora da janela de `MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS`, ou com a cadeia bifurcada (sucessor já trocado), só recusa com `invalid_grant`: não revoga a conexão nem a cadeia viva. O log de warning segue só com o `connection_id` ("reuso de refresh recusado").
4. **Substituição sem revogar access.** Dentro da janela, a reapresentação de um refresh cujo sucessor ainda não foi trocado (`_supersede_successor`) revoga só o refresh sucessor e emite o par novo; uma única cadeia de refresh segue viva. Os access já emitidos na conexão deixam de ser revogados e valem até vencer, no máximo 1 h (mais a tolerância da decisão 1).
5. Continua igual: a substituição do sucessor ainda não trocado dentro da janela (ADR 0061), exceto pelo item 4, a recusa de refresh revogado sem sucessor e a revogação da conexão no reuso do código de autorização (`exchange_code`).

## Consequências

- O access anterior a uma renovação normal não gera mais 401 em chamadas paralelas logo depois de vencer.
- Duas renovações com o MESMO refresh dentro da janela não derrubam mais os access emitidos pela primeira (caso do refresh 64, 08/12); a chamada paralela que os usa segue com 200.
- Uma renovação concorrente ou atrasada do cliente com um refresh já trocado recebe `invalid_grant`, mas a conexão e o refresh mais recente seguem valendo.
- O P3 da ADR 0061 (revogar antes de conferir o `client_id`) deixa de existir, porque o reuso não revoga mais nada.
- Risco aceito:
  - **Perda da detecção de roubo de refresh.** Com a recusa sem revogar, o reuso de um refresh já trocado deixa de sinalizar roubo. Um atacante que use primeiro o refresh vazado fica com a cadeia viva e segue renovando, e a conexão desliza por 30 dias a cada renovação. O usuário legítimo só recebe `invalid_grant`. Só a revogação da conexão no Perfil ou a troca de senha encerra a cadeia do atacante. O sinal disso é o warning "reuso de refresh recusado" no log (com o `connection_id`), que deve ser observado.
  - **Access não revogado na substituição (decisão 4).** Um refresh roubado e usado dentro da janela de 60 s rende ao atacante um access de até 1 h (mais 120 s de tolerância), que continua valendo mesmo que a reapresentação seguinte revogue o refresh que ele recebeu.
  - Um access vazado vale até 1 h + 120 s.

## Impacto em produção

- Sem migração nem mudança de contrato de rota. Conexões já revogadas antes desta mudança precisam reconectar uma vez.
- Não verificado de ponta a ponta com o Muse nem com outros clientes; medir depois do deploy se os 401 logo após a renovação e as quedas por "reuso de refresh" desaparecem.
