# ADR 0067: OAuth do MCP com access de 24 h e refresh sem revogação por rotação ou reuso

- **Status**: Proposta, 2026-12-09. Substitui, no ponto da rotação e do reuso de refresh, a [ADR 0061](0061-mcp-oauth-renovacao-refresh.md) (janela de 60 s, substituição do sucessor, cadeia única) e as decisões 3 e 4 da [ADR 0064](0064-mcp-oauth-tolerancia-access-e-reuso-sem-revogar.md). A tolerância de 120 s do access (ADR 0064) continua.
- **Data**: 2026-12-09
- **Relaciona-se a**: `api/app/mcp_oauth_store.py` (`refresh`, `MCP_OAUTH_ACCESS_TTL_SECONDS`), `api/app/mcp_oauth.py` (`expires_in` da rota `/oauth/token`), `docs/mcp/CONECTAR.md`.

## Contexto

Medido em produção (só leitura) em 09/12, na conexão 11. O Muse roda workers distribuídos: o IP muda a cada chamada, e cada worker guarda os próprios tokens em cache.

- Às 08:05:38 e às 08:05:46 UTC, o Muse renovou duas vezes com o mesmo refresh, o 80. A primeira resposta trouxe o refresh 82. A segunda caiu na janela de 60 s, e `_supersede_successor` revogou o 82 e emitiu o 84.
- O worker que ficou com o 82 o apresentou de novo às 08:47, fora da janela. O servidor recusou ("reuso de refresh recusado na conexao 11"): `/oauth/token` respondeu 400, depois `/mcp` respondeu 401, e o cliente parou.
- Também houve chamada ao `/mcp` com o access de um worker parado (access 79), vencido havia horas.

Com workers que não compartilham tokens, a regra de "uma só cadeia viva" derruba o cliente sempre que dois workers renovam com o mesmo refresh.

## Decisão

1. O access dura 24 h: `MCP_OAUTH_ACCESS_TTL_SECONDS = 86400`, e o `/oauth/token` responde `expires_in` = 86400. A tolerância de `MCP_OAUTH_ACCESS_EXPIRY_GRACE_SECONDS` (120 s) depois do vencimento continua.
2. Todo refresh apresentado gera um par novo (access e refresh), inclusive um refresh já trocado, de qualquer idade. As condições são: o mesmo `client_id`, a conexão utilizável, o refresh dentro do `expires_at` e o refresh não revogado por outro motivo. A rotação e o reuso não revogam nenhum token nem a conexão.
3. Rastreio sem revogação. A rotação não grava `revoked_at` no refresh apresentado, só `replaced_by` = id do refresh emitido. Em renovações concorrentes, vale o último. `revoked_at` num refresh passa a significar só revogação real.
   - Linhas rotacionadas antes desta ADR têm `revoked_at` e `replaced_by` preenchidos. A checagem as aceita: só recusa `revoked_at` com `replaced_by` NULL. Com isso, o refresh 82 da conexão 11 volta a renovar sem reconectar.
   - Motivo da escolha: com nada revogado, não há corrida a decidir. O `UPDATE ... AND revoked_at IS NULL` e o `SELECT ... FOR UPDATE` saem, e duas renovações concorrentes emitem dois pares válidos. São só INSERTs e UPDATEs por id na mesma transação, iguais na RDS Data API e no MySQL. A alternativa, marcar `revoked_at` e tratar `replaced_by` não nulo como válido, deixaria duas semânticas no mesmo campo sem ganho.
4. Saem `_supersede_successor`, `MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS`, os ramos de cadeia bifurcada e os logs de reuso.
5. Continua igual:
   - a janela deslizante da conexão (`mcp_tokens.expires_at` = agora + 30 dias a cada renovação);
   - a revogação da conexão no reuso do código de autorização (`exchange_code`);
   - a revogação da conexão pelo Perfil, a revogação geral e a troca de senha, que cortam access e refresh.

## Consequências

- Workers do mesmo cliente com tokens próprios seguem renovando, sem 401 por rotação concorrente.
- Cada renovação acumula um par novo na conexão. Os refresh antigos não morrem com a rotação: vencem em 30 dias desde a emissão de cada um, e as linhas vencidas há mais de 1 dia são apagadas na renovação seguinte da conexão.
- **Risco aceito**:
  - um refresh vazado vale até vencer (30 dias, e cada uso emite outro refresh de 30 dias) ou até o usuário revogar a conexão no app;
  - o reuso não sinaliza mais roubo, como já ocorria desde a ADR 0064;
  - o access de 24 h amplia para 24 h (mais 120 s) a janela de uso de um access vazado.
- Mitigação: a revogação da conexão no Perfil corta todos os tokens dela de imediato, porque access e refresh checam a conexão a cada uso.

## Impacto em produção

- Sem migração. As conexões vivas seguem sem ação. O refresh 82 da conexão 11 (revogado por `_supersede_successor`, com `replaced_by` preenchido) volta a renovar, se ainda estiver na validade e a conexão não tiver sido revogada.
- Os access emitidos antes do deploy mantêm a validade de 1 h. Só os novos duram 24 h.
- **Consequência de segurança.** Um refresh vazado vale até 30 dias, com janela deslizante (cada uso emite outro refresh de 30 dias), e o reuso não é detectado. Um access vazado vale 24 h mais 120 s. A contenção é revogar a conexão no Perfil, que corta access e refresh na hora.
- **Limpeza oportunista (nova).** Cada `refresh()` apaga, em transação própria e best-effort (falha só é registrada, o par emitido fica), até `MCP_OAUTH_TOKEN_CLEANUP_LIMIT` (100) linhas de `mcp_oauth_tokens` da própria conexão com `expires_at` anterior a agora menos `MCP_OAUTH_TOKEN_CLEANUP_MARGIN` (1 dia). A margem faz um refresh vencido ser recusado pelo vencimento, não por ter sumido. `replaced_by` não tem FK (a migração 132 só tem a FK de `connection_id`), então o DELETE não é bloqueado. Sem a limpeza a tabela só cresceria, com 2 linhas por renovação.
- **Smoke pós-deploy no artefato real (só `SELECT` em produção, sem escrita).**
  - A conexão 11 voltou a renovar: existe refresh em `mcp_oauth_tokens` com `created_at` mais novo que 09/12 08:06 UTC.
  - O `expires_at` do access novo fica cerca de 24 h depois do seu `created_at`.
- **Contagem por conexão, por leitura, antes e depois.** `SELECT connection_id, COUNT(*) FROM mcp_oauth_tokens GROUP BY connection_id`. O "antes" vem do PR (medido antes do deploy). O "depois" é medido após as primeiras renovações: a contagem deve parar de crescer sem limite, porque linhas vencidas há mais de 1 dia saem a cada renovação.
- A medir depois do deploy (só SELECT): os `/oauth/token` 400 e `/mcp` 401 do Muse.
