# ADR 0061: Renovação do OAuth do MCP tolera a reapresentação do refresh por 60 s

- **Status**: Proposta, 2026-12-07. Decisão 3 (e o ramo "sucessor já trocado" da decisão 1) revista pela [ADR 0064](0064-mcp-oauth-tolerancia-access-e-reuso-sem-revogar.md): o reuso fora da janela e a cadeia bifurcada só recusam, sem revogar a conexão; com isso o P3 abaixo deixa de existir. A revogação dos access vivos na substituição dentro da janela (decisão 1 e linha "Access do sucessor" da tabela) também foi revista pela ADR 0064: só o refresh sucessor é revogado, e os access já emitidos valem até vencer. **Substituído pela [ADR 0067](0067-mcp-oauth-access-24h-refresh-sem-revogacao-por-reuso.md) no ponto da rotação e do reuso**: a janela de 60 s, a substituição do sucessor, a cadeia única e a cadeia bifurcada deixam de existir; todo refresh válido apresentado, mesmo já trocado, gera um par novo sem revogar nada. O access passa a durar 24 h. O resto desta ADR segue valendo.
- **Data**: 2026-12-07
- **Relaciona-se a**: #465; #417 (lote 4, OAuth do MCP); `api/app/mcp_oauth_store.py` (`refresh`).

## Contexto

- Conexões OAuth do MCP passam a receber 401 algumas horas depois de conectar (relato: cerca de 12h) e exigem reconexão.
- O access dura 1h (`MCP_OAUTH_ACCESS_TTL_SECONDS`). Então a conexão já sobreviveu a várias renovações antes de cair. Uma causa determinística quebraria na primeira renovação, por isso ficam descartados como causa do padrão:
  - discovery: `grant_types_supported` já traz `refresh_token`;
  - `client_id` exigido no refresh;
  - autenticação `none`;
  - formato do erro.
- Nenhuma constante do código vale 12h. Sobra um evento que acontece só em algumas renovações. Em `refresh()`, antes desta mudança:
  - reapresentar um refresh já trocado (`replaced_by` não nulo) revogava a conexão inteira, como detecção de reuso;
  - o perdedor de duas renovações simultâneas recebia `invalid_grant`, e clientes baseados no SDK MCP descartam os tokens ao receber esse erro.
- Evidência de produção (leitura de 07/12):
  - Conexão 8: revogada às 11:07:26; a renovação anterior tinha dado certo às 11:07:22. A revogação veio 3 s depois, o que confirma que o cliente reapresentou o refresh (retry ou chamada concorrente).
  - Conexão 7: revogada às 21:02:50, uma hora depois da última renovação (20:06:28). O banco não mostra se a revogação foi automática ou manual.
  - Conexão 4: renova normalmente desde 04/12.
- Gatilhos plausíveis para a reapresentação (o disparo exato continua não distinguido entre os dois):
  - Resposta perdida por timeout. O API Gateway REST e a Lambda cortam em 29 s (`infra/lambda_api_core.tf`). A Data API espera até 20 s pela retomada do Aurora, que pausa após 600 s ociosos (`infra/variables.tf`). Se a Lambda grava a rotação mas a resposta não chega ao cliente, ele reapresenta o refresh antigo e a conexão é revogada.
  - Renovação concorrente do cliente: chamadas paralelas com o access vencido, todas com o mesmo refresh.

## Alternativas consideradas

| Decisão | Escolhida | Recusada | Motivo |
|---|---|---|---|
| Resposta à reapresentação na janela | Emitir um par novo que substitui o sucessor | Reenviar o mesmo par | Só o hash é guardado; o par cru não existe mais |
| Sucessor anterior | Revogado (refresh e access), se ainda não foi trocado | Continuar válido (par irmão) | Cada reapresentação abriria uma cadeia paralela de 30 dias, sem teto e sem detecção: um refresh roubado e usado em até 60 s viraria acesso permanente |
| Access do sucessor | Revogar todos os access vivos da conexão antes de emitir o novo | Achar o access do mesmo par | Nenhuma coluna liga access e refresh; `created_at` vem do relógio do banco, por statement, e ids não são garantidamente consecutivos. Com uma só cadeia por conexão, os access vivos são dela; o custo é no máximo um 401 seguido de renovação |
| Duração da janela | 60 s (`MCP_OAUTH_REFRESH_REUSE_GRACE_SECONDS`) | Poucos segundos | O teto de 29 s mais o retry do cliente passa de poucos segundos; a janela começa no início da primeira requisição |

## Decisão

1. Um refresh já trocado e reapresentado até 60 s depois da troca, pelo mesmo `client_id`, com a conexão utilizável e o refresh dentro da validade, segue o `replaced_by` até o sucessor (releitura com `SELECT ... FOR UPDATE`, que também serializa retries simultâneos):
   - sucessor ainda não trocado: ele e os access vivos da conexão são revogados, sai um único par novo (access de 1h, refresh de 30 dias, conexão desliza como numa renovação normal), e o `replaced_by` do apresentado e do sucessor revogado passam a apontar o novo. Assim, reapresentar o sucessor revogado dentro da janela cai no mesmo caminho, e só existe uma cadeia viva;
   - sucessor já trocado: a cadeia bifurcou, e a conexão é revogada, como no reuso fora da janela.
2. A corrida perdida (`UPDATE ... rowcount 0`) segue o mesmo caminho, com a releitura travada no lugar da linha lida antes da outra rotação.
3. Fora da janela, a reapresentação continua revogando a conexão inteira.
4. Refresh revogado sem sucessor nunca é tolerado.
5. Escopos, domínios e nível de acesso vêm da conexão e não mudam. O access continua com 1h.
6. Os logs registram só o `connection_id`, nunca o token: substituição na janela (info) e revogação por reuso ou bifurcação (warning, que antes era silenciosa).

## Consequências

- Existe no máximo uma cadeia viva por conexão. N reapresentações na janela emitem N pares, mas cada um revoga o anterior.
- Risco aceito: um refresh vazado e usado em até 60 s depois da troca substitui a cadeia do cliente legítimo. O legítimo recebe 401, a renovação dele cai em `invalid_grant` (ou, se reapresentar o sucessor dentro da janela, retoma a cadeia e derruba a do atacante) e ele reautoriza. Fora da janela a detecção continua valendo, e a revogação no Perfil, ou o reuso fora da janela, corta a cadeia.
- Se o cliente fizer duas renovações concorrentes, guardar a resposta mais antiga e só renovar de novo depois de 60 s, a conexão cai (o sucessor que ele guardou foi revogado e a janela passou). Por isso o cliente deve renovar uma vez por vez (seção abaixo).
- P3, sem correção aqui: o reuso fora da janela revoga a conexão antes de conferir o `client_id`. Quem tiver um refresh já trocado de outra conexão consegue derrubá-la, mas não ganha acesso.
- Lambda e gateway cortam nos mesmos 29 s, e uma Lambda morta no teto não grava a rotação. Por isso, o gatilho por timeout exige que o cliente desista antes de o servidor responder. Os 29 s servem só como limite de quando o retry chega.
- Comportamento esperado por cliente (**não verificado**; nenhum dos dois foi testado de ponta a ponta):
  - Claude: renova no 401 ou pela expiração; retry e chamadas paralelas dentro de 60 s deixam de derrubar a conexão.
  - ChatGPT: idem.
- Achado fora do escopo, sem correção aqui: o 401 do `/mcp` (`api/app/mcp_server.py`, `_unauthorized`) não traz `error="invalid_token"`, e o API Gateway REST remapeia `WWW-Authenticate` para `x-amzn-Remapped-WWW-Authenticate`. Não explica a queda depois de horas, porque afetaria toda renovação.

## Como um cliente deve renovar

- Requisição: `POST <base>/oauth/token`, `Content-Type: application/x-www-form-urlencoded`, com `grant_type=refresh_token`, `refresh_token=<refresh atual>` e `client_id=<o mesmo da autorização>`. Sem segredo: o cliente é público (`token_endpoint_auth_method` `none`).
- Validades (substituído pela ADR 0067: o access dura 24 h, `expires_in` = 86400): o access dura 1 h (`expires_in` = 3600). O refresh dura 30 dias, com janela deslizante: cada renovação emite um refresh novo de 30 dias e estende a conexão.
- Quando renovar: ao receber 401 do `/mcp` ou pouco antes de vencer o `expires_in`.
- A cada renovação, substitua os DOIS tokens (access e refresh). O refresh usado deixa de valer.
- Uma renovação por vez (single-flight): as outras chamadas esperam o resultado dela e usam o par novo, em vez de renovar em paralelo com o mesmo refresh.
- (Substituído pela ADR 0067: reapresentar um refresh já trocado gera um par novo, de qualquer idade.) Retry da mesma renovação (resposta perdida) só até 60 s depois da primeira tentativa. Depois disso, reapresentar o refresh já usado é recusado com `invalid_grant` (antes da ADR 0064, revogava a conexão).
- `invalid_grant`: descarte os tokens e peça nova autorização ao usuário, uma vez, sem repetir a renovação em loop.
- Nunca registre access nem refresh em log.
- Claude e ChatGPT já renovam sozinhos (não verificado de ponta a ponta). As conexões revogadas antes desta mudança precisam reconectar uma vez.

## Impacto em produção

- Sem migração e sem mudança de infra.
- Conexões já revogadas por reuso precisam reautorizar uma vez. As conexões vivas seguem sem ação.
- Medição pendente (só SELECT, quando houver acesso). Conexões revogadas por reuso aparecem como `mcp_tokens.revoked_at` poucos segundos depois do `revoked_at` de um refresh com `replaced_by`:

```sql
SELECT t.id, t.oauth_client_id, t.revoked_at AS conexao_revogada, MAX(o.revoked_at) AS ultima_rotacao
FROM mcp_tokens t JOIN mcp_oauth_tokens o ON o.connection_id = t.id AND o.kind = 'refresh'
WHERE t.kind = 'oauth' AND t.revoked_at IS NOT NULL AND o.replaced_by IS NOT NULL
GROUP BY t.id, t.oauth_client_id, t.revoked_at
HAVING TIMESTAMPDIFF(SECOND, ultima_rotacao, conexao_revogada) BETWEEN 0 AND 120;
```

  Ressalva: `mcp_tokens.revoked_at` usa o relógio do banco, e o `revoked_at` do refresh usa o relógio da aplicação. Quem reconecta o mesmo app também revoga a conexão anterior; por isso, filtre as conexões revogadas que não têm uma conexão nova do mesmo app criada logo em seguida.
