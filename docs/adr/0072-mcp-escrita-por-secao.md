# ADR 0072: escrita do MCP marcada por seção (token pessoal e conexão OAuth)

- **Status**: Proposta, 2026-12-14. Implementação no worktree `C:\muscle_fit-wt\mcp-526` (branch `feat/mcp-escrita-secoes-526`), ainda sem merge. Estende a [ADR 0051](0051-servidor-mcp-token-pessoal.md), a [ADR 0052](0052-mcp-escrita-idempotencia.md) e a [ADR 0053](0053-mcp-treino-ao-vivo.md) (escrita) e a [ADR 0054](0054-mcp-oauth.md) (consentimento). Não altera a leitura, que continua por domínio.
- **Data**: 2026-12-14
- **Issue**: #526
- **Relaciona-se a**: `api/app/mcp_tokens.py` (`MCP_WRITE_SECTIONS_META`, `normalize_write_sections`, `access_for`, `record_from_row`, `reject_legacy_access`), `api/app/mcp_server.py` (`Tool.section`, `_TOOL_SECTIONS`, `_visible`, `_tools_call`), `api/app/mcp_oauth.py` (decisão do consentimento, `SCOPE_WRITE`), `api/app/mcp_oauth_store.py` (`approve_request`, `exchange_code`), `api/db/migrations/139_mcp_secoes_escrita.py`, `frontend/src/app/(app)/perfil/McpTokensCard.tsx`, `frontend/src/app/(app)/conectar/ConectarClient.tsx`, `docs/mcp/CONECTAR.md`.

## Contexto

Até aqui, o token pessoal (ADR 0051) tinha um único interruptor de escrita, `access = write`, e a escrita valia para todos os domínios marcados. Com isso, quem permitia registrar refeições também permitia, sem outra escolha, gravar treino ao vivo, editar o catálogo de exercícios (quando o RBAC do dono permitisse) e, com a chegada das receitas e dos alimentos, alterar o catálogo de alimentos. Esses dados têm donos e riscos diferentes: o catálogo de alimentos e de exercícios é compartilhado e o treino ao vivo grava séries reais.

A issue #526 pede que a escrita seja concedida por seção, sem mudar a leitura. Decisões do usuário em 14/12:
- escrita de planos e de Modelos de treino fica para outra issue;
- nenhuma ferramenta de exclusão.

Seções (rótulo e domínio exigido, fonte única em `MCP_WRITE_SECTIONS_META`):

| Seção | Domínio exigido | Ferramentas de escrita ou prévia |
|---|---|---|
| `treino_ao_vivo` | treino | `iniciar_treino`, `adicionar_exercicio`, `registrar_serie`, `corrigir_serie`, `finalizar_treino` |
| `exercicios` | treino | prévias e cadastro/duplicação de exercícios, `editar_exercicio`, aliases, mapeamentos, vínculos de equipamento e contribuições |
| `nutricao` | nutrição | `registrar_refeicao`, `corrigir_refeicao` |
| `alimentos_receitas` | nutrição | `criar_alimento`, `editar_alimento`, `adicionar_porcao_alimento`, `previsualizar_receita`, `criar_receita`, `editar_receita`, `duplicar_receita` |
| `evolucao` | evolução | `registrar_medida`, `corrigir_medida`, `registrar_composicao`, `corrigir_composicao`, `registrar_checkin_diario`, `corrigir_checkin_diario` |

A ferramenta `_TOOL_SECTIONS` em `api/app/mcp_server.py` é o único lugar que liga cada ferramenta de escrita ou prévia à sua seção (`Tool.section`). Ferramenta de escrita ou prévia sem seção nunca fica visível (`_visible`, decisão 6), então não ganha permissão.

## Alternativas consideradas

1. **Manter só o interruptor por domínio.** Descartada: um token de nutrição ganharia a escrita de alimentos e receitas, que alteram o catálogo, sem decisão separada do usuário.
2. **Escopos OAuth por seção (`mcp:write:exercicios` etc.).** Descartada: o conjunto de escopos é fixo no cliente, o token pessoal não tem escopos, e o consentimento ficaria com uma lista de escopos que o usuário não entende. As seções valem igual nos dois caminhos, em uma coluna só.
3. **Permissão por ferramenta.** Descartada: granularidade demais para a tela de consentimento (são 20 ferramentas de escrita). A seção é o agrupamento que o usuário consegue decidir.
4. **Seções em tabela própria (`mcp_token_secoes`).** Descartada: duas tabelas novas para um conjunto de no máximo cinco valores. Segue o padrão já usado para `domains` (CSV com `FIND_IN_SET`).

## Decisão

1. **Coluna CSV.** `mcp_tokens.write_sections` e `mcp_oauth_requests.granted_write_sections` (`VARCHAR(255) NOT NULL DEFAULT ''`), na migração 139. A conexão OAuth vive em `mcp_tokens` (kind='oauth'), então a coluna serve às duas origens.
2. **Dono das constantes.** `api/app/mcp_tokens.py`: `MCP_WRITE_SECTIONS_META` (rótulo e domínio), com a ordem canônica usada na coluna. `normalize_write_sections` ordena, remove repetições e recusa, com `McpSectionError`, seção desconhecida ou sem o domínio concedido.
3. **Backfill.** Todo registro com `access = 'write'` recebe as seções que já escrevia, limitadas aos domínios concedidos: treino → `treino_ao_vivo,exercicios`; nutrição → `nutricao`; evolução → `evolucao`. `alimentos_receitas` nasce desmarcada em todos. O backfill é planejado em toda execução como UPDATE condicionado (`WHERE access = 'write' AND write_sections = ''`, e o mesmo com `granted_access` e `granted_write_sections`). O `ALTER` faz commit implícito: se o UPDATE falhar depois do DDL, rodar a migração de novo refaz o backfill; nas execuções seguintes, o UPDATE não afeta nenhuma linha.
4. **`access` vira derivado.** `access = write` se houver ao menos uma seção, senão `read`. Sai de `McpTokenIn` como entrada. `record_from_row` só considera as seções cujo domínio está concedido, então uma seção sobrando no banco nunca concede escrita.
5. **API.**
   - `POST /mcp-tokens` e a decisão OAuth recebem `write_sections`. Seção fora do domínio concedido, ou desconhecida, responde **422**.
   - Campo `access` no corpo de `POST /mcp-tokens` ou da decisão OAuth responde **422**, com a orientação de usar `write_sections` (`reject_legacy_access`, `api/app/mcp_tokens.py`; validador da decisão em `api/app/mcp_oauth.py`). **Mudança de contrato**: antes, o campo era ignorado em silêncio e o token saía só de leitura.
   - `GET /mcp-tokens` devolve `write_sections_catalog` (id, rótulo e domínio de cada seção), que o frontend usa para montar as caixas de seleção.
   - O scope `mcp:write` continua obrigatório: seções enviadas sem o scope pedido respondem 400 na decisão (`api/app/mcp_oauth.py`).
6. **Permissão no despacho.** `_visible` (`api/app/mcp_server.py`) é fail-closed: exige o domínio e, para escrita e prévia, uma seção (`tool.section is not None`) presente no token. Ferramenta de escrita ou prévia sem seção nunca fica visível. Ferramenta sem a seção marcada responde 403 com o nome da seção. O RBAC da rota continua valendo por cima: a seção abre a porta, a rota ainda decide.
7. **Ferramentas novas.** Na seção `alimentos_receitas`, as sete de escrita e prévia acima. Só leitura: `obter_receita` e `obter_alimento` (domínio nutrição, sem seção). `buscar_alimentos` já existia. `criar_alimento` e `editar_alimento` respeitam a permissão de editar alimentos (RBAC) do dono, e isso vale por cima da seção.
8. **Sem exclusão e sem escrita de planos ou Modelos.** Nenhuma ferramenta nova apaga dados. Planos e Modelos de treino continuam só de leitura, até a issue própria.

## Trade-offs

- **Um campo a mais no consentimento.** O usuário precisa ler as seções. Em troca, a escrita fica explícita por área, e o padrão de seção desmarcada protege `alimentos_receitas`, que altera o catálogo.
- **Limite de tamanho.** `VARCHAR(255)` cabe as cinco seções (somadas, com vírgulas, são 63 caracteres). Uma sexta seção exigiria alargar a coluna, por migração.
- **Sem FK e sem checagem no banco.** A validação vale no backend (`normalize_write_sections`, `record_from_row`), como nos domínios. Um valor estranho gravado direto no banco é ignorado na leitura, não concede escrita.
- **Corrida na criação.** A checagem de teto de tokens continua sem trava (shortcut já documentado em `create_mcp_token`); não muda com esta ADR.

## Consequências

- **Tokens com escrita atuais** continuam escrevendo, nas seções equivalentes ao que já faziam. Como `alimentos_receitas` começa desmarcada, nenhum token existente ganha a escrita de alimentos ou receitas sem ação do usuário.
- **Contrato da API de criação (mudança de contrato).** `access` deixa de ser entrada. Antes desta entrega, o Pydantic ignorava o campo extra, e um cliente que enviasse `access: "write"` recebia um token só de leitura, sem erro. Agora o campo `access` no corpo de `POST /mcp-tokens` ou da decisão OAuth responde **422** com a orientação de usar `write_sections`. O frontend do Perfil já envia `write_sections`. Qualquer outro cliente da API precisa mandar as seções.
- **Ordem de deploy.** A migração 139 precisa terminar, com o run verde do `db-migrations`, antes do backend novo, porque o login do MCP (`mcp_oauth_store.py`, `resolve_mcp_token`) lê a coluna `write_sections` e `granted_write_sections`. Com o backend novo e sem a migração, o login quebra.
- **Smoke pós-deploy (só SELECT).** `SELECT id, access, write_sections FROM mcp_tokens WHERE access='write' AND write_sections=''` deve voltar 0 linhas. Se voltar alguma, basta rodar a migração 139 de novo: ela refaz o backfill, e nas execuções seguintes o UPDATE não afeta nenhuma linha.
- **Rollback.** `down()` da migração 139 remove as duas colunas (`DROP COLUMN`). As conexões ficam sem seção, então a escrita some até o usuário marcar de novo. O `access` antigo continua gravado, então o backend anterior volta a funcionar, com escrita sem seção.
- **Erros do MCP.** A resposta de seção negada (403) traz o nome da seção no texto de erro. A tabela de erros em `docs/mcp/CONECTAR.md` ganha esse caso.

## Impacto em produção

- **Migração 139 (pendente de aplicação).** Duas `ALTER TABLE ... ADD COLUMN` e dois `UPDATE` condicionados (`WHERE access = 'write' AND write_sections = ''`, um por tabela).
- **Medição de produção em 14/12/2026**, feita pelo Tech Lead com SELECT somente de leitura: havia 7 tokens MCP ativos (não revogados nem vencidos), 2 pessoais e 5 OAuth. Todos com `access = 'read'` e domínios treino, nutrição e evolução. Como nenhum tem `access = 'write'`, o backfill não altera nenhuma linha de `mcp_tokens` em produção.
- **Limites da medição.** Ela cobre só os tokens ativos. Tokens revogados ou vencidos não foram medidos; a migração os alcança do mesmo jeito, se tiverem `access = 'write'`, porque o UPDATE não filtra por ativo. A tabela `mcp_oauth_requests` também não foi medida nesta ADR.
- **Efeito no comportamento de hoje.** Pela medição acima, nenhum token ativo ganha escrita nova. Os que tiverem escrita passam a ter as seções equivalentes. A única mudança prática é em `alimentos_receitas`, que começa desmarcada: nenhum token atual escrevia alimentos pelo MCP, porque a ferramenta é nova.
- **Não medido nesta ADR:** tokens revogados ou vencidos com `access = 'write'`, pedidos em `mcp_oauth_requests`, e se algum cliente externo envia `access` na API de criação.

## Referências

- Testes novos da entrega: `api/tests/unit/test_mcp_secoes_escrita_526.py` (conteúdo não lido nesta curadoria).
- Testes existentes que tocam o token e o OAuth: `api/tests/unit/test_mcp_tokens.py`, `api/tests/unit/test_mcp_oauth.py`, `api/tests/unit/test_mcp_oauth_store.py`.
