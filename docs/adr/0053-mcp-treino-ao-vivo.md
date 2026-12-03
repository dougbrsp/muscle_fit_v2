# ADR 0053: Treino ao vivo pelo servidor MCP, com leitura da sessão ativa e escrita por versão e chave (issue #417, lote 3)

- **Status**: Aceita, 2026-12-03. O código está na branch `feat/mcp-treino-417`, sobre o lote 2 (ADR 0052), e ainda não foi promovido a produção. Não há migração neste lote.
- **Data**: 2026-12-03
- **Relaciona-se a**: issue #417; ADR 0051 (servidor MCP somente leitura e token pessoal); ADR 0052 (escrita com token `write`, `idempotency_key`, `mcp_write_log` e versão nas correções); ADR 0011 (RBAC por grupos, que as rotas do treino continuam aplicando); `docs/mcp/CONECTAR.md` (guia do usuário e dos agentes); `docs/motores/FONTES_DA_VERDADE.md` (o servidor não calcula).

## Contexto

Os lotes 1 e 2 cobriram nutrição, medidas, composição e check-in. A issue #417 também pede que o agente registre o treino enquanto ele acontece. Antes deste lote, o servidor MCP não tinha:

- uma leitura da sessão em andamento: não havia rota para "a sessão ativa agora", nem para o detalhe da sessão com a versão de cada série. As duas nascem neste lote em `api/app/workout_sessions.py` (`ROTAS_NOVAS_TREINO_AO_VIVO` na guarda de rotas);
- escrita de treino. Os lançamentos do relógio (`api/app/workout_sessions.py`, `SessionStartIn.source_name = "amazfit-zepp"`) já são idempotentes por `client_key` no banco, mas o agente não tem chave própria para isso.

Restrições verificáveis no código:

- O despacho é em processo, por ASGI, com prazo único de `DISPATCH_TIMEOUT_SECONDS` (`api/app/mcp_server.py`, `_guarded`). Um prazo estourado vira 504 mesmo que a rota tenha gravado.
- A rota de `POST /workout-sessions/start` não impede duas sessões `in_progress` (comentário em `_iniciar_treino`). A precondição tem que estar no MCP.
- Séries não têm `updated_at`. A versão de uma série precisa ser um hash técnico do registro lido (`_serie_version`).
- O padrão de versão e idempotência do lote 2 (`_version`, `mcp_write_log.reserve` e `complete`, `_write`) já resolve a escrita. Este lote só acrescenta as ferramentas e as precondições de treino.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Leitura da sessão | Duas rotas GET novas, `GET /workout-sessions/active` e `GET /workout-sessions/{session_id}`, com `treino.modo_treino` `ver`, só do dono | Ler pelo `GET /workout-sessions` existente, ou um endpoint só para o MCP | Rotas do app com RBAC próprio. A leitura usa o mesmo caminho de autorização dos outros domínios. O endpoint dedicado duplicaria o contrato |
| Versão da série | Hash técnico (`_serie_version` = `_version` sobre a série sem a própria `version`) | Número de revisão no banco; ou `updated_at` | Não há coluna de revisão nem `updated_at` em série, e criar uma migração para isso foge do lote. O hash cobre qualquer mudança no registro lido |
| Sessão ativa | Precondição no MCP (`_iniciar_treino`): lê `/workout-sessions/active` antes do POST e responde 409 `sessao_ativa` | Restrição única no banco; ou restrição na rota | A rota de start também é usada pelo relógio (`SessionStartIn`, `source_name`). Mudar a regra lá afeta fluxos que não são do MCP. A restrição ficou restrita ao agente |
| Idempotência de série e exercício | `client_key` derivado da `idempotency_key` (`_client_key`, `_CLIENT_KEY_TOOLS`) | Mandar a chave do agente direto para a rota; ou derivar do hash dos argumentos | A rota já deduplica por `client_key` (`uq_exercise_sets_exercise_client_key`). O prefixo `mcp:` evita colisão com o app. O hash dos argumentos não distingue duas séries iguais feitas de propósito |
| Nome da sessão | `name` padrão "Treino (MCP)" quando o agente não envia (`_iniciar_treino`) | Deixar o padrão da rota | A rota rotula a sessão como Zepp sem `name`. O nome padrão do MCP evita que a sessão do agente pareça do relógio |
| `source_name` | O MCP não envia `source_name`; vale o default da rota (`SessionStartIn.source_name`, `amazfit-zepp`) | Mandar `"mcp"` como origem | Criar uma origem nova exigiria mudar o cadastro de fontes de `source_id`. Fica como limite conhecido (ver Consequências) |
| Cálculo | Nenhum no servidor. Séries, duração, kcal e frequência cardíaca são enviados como vieram do agente | Calcular volume, e1RM ou progressão no MCP | Regra de fonte única (`docs/motores/FONTES_DA_VERDADE.md`). O motor de progressão continua o dono das cargas |
| Registro das rotas novas | Entram em `ROTAS_NOVAS_TREINO_AO_VIVO` e em `ROTAS_NOVAS_POS_RETRATO` (`api/tests/unit/test_access_guarda_cobertura_rotas.py`) | Deixar fora da guarda | A guarda de cobertura (`api/tests/unit/test_access_guarda_cobertura_rotas.py`) confere cada rota nova com a permissão esperada; sem o registro, essas rotas ficam fora da conferência |

## Decisão

- **Leitura** (`api/app/workout_sessions.py`), duas rotas novas, só do dono do token (o `user_id` vem da identidade, sem parâmetro de aluno), permissão `treino.modo_treino` `ver`:
  - `GET /workout-sessions/active` devolve `{"session": …}` com a sessão `in_progress` mais recente, ou `null`;
  - `GET /workout-sessions/{session_id}` devolve a sessão com exercícios e séries gravados; outro usuário recebe 404.
- **Ferramentas** (`_build_workout_tools`, `api/app/mcp_server.py`), sete no total:
  - leituras (domínio `treino`): `treino_ativo` (`GET /workout-sessions/active`) e `sessao_treino` (`GET /workout-sessions/{session_id}`, com `version` em cada série);
  - escritas (`Tool.write`, exigem token `write` e `idempotency_key`): `iniciar_treino` (`POST /workout-sessions/start`), `adicionar_exercicio` (`POST …/exercises`), `registrar_serie` (`POST …/exercises/{exercise_id}/sets`), `corrigir_serie` (`PATCH …/sets/{set_number}`) e `finalizar_treino` (`POST …/finish`).
- **Versão da série**: `corrigir_serie` exige `expected_version` (`_VERSION_PARAM`). `_corrigir_serie` relê a sessão, compara com `_serie_version` da série e responde 409 `conflito_versao`, com a série atual, sem `PATCH`, se não bater. A `version` vem de `sessao_treino`.
- **Sessão ativa única pelo MCP**: `_iniciar_treino` lê `/workout-sessions/active`. Se houver sessão, responde 409 `sessao_ativa` com o resumo dela e sem `version` (`_conflict(..., com_version=False)`), sem criar. A leitura e o POST não são atômicos: essa é a janela de corrida, marcada como `shortcut:` no código.
- **Idempotência**: `client_key` = `"mcp:" + request_hash({token_id, key})[:32]` (`_client_key`), enviado só em `adicionar_exercicio` e `registrar_serie` (`_CLIENT_KEY_TOOLS`). Todas as escritas passam por `mcp_write_log` como no lote 2 (`_write`).
- **Sessão finalizada**: as rotas respondem 409 (`_ensure_not_finished`, "Este treino já foi finalizado.") para registrar e corrigir série. Repetir `finalizar_treino` devolve `already_finished`, sem reescrever.
- **Registro na guarda**: as duas rotas entram em `ROTAS_NOVAS_TREINO_AO_VIVO`, que é somado a `ROTAS_NOVAS_POS_RETRATO`.

## Trade-offs

- Ganha-se: o agente lê a sessão e a versão de cada série antes de corrigir; uma correção de série não sobrescreve uma edição do app; a chave repetida não duplica série nem exercício; a regra de sessão única fica no agente sem mexer no app.
- Paga-se: uma leitura extra em `iniciar_treino` e em `corrigir_serie`, e a janela de corrida em `iniciar_treino`.
- Uma série com chave nova sempre é uma série nova. Não há como o servidor saber que é a mesma série.

## Consequências e limites

- **Sem exclusão e sem edição pós-treino**: nenhuma ferramenta apaga sessão, exercício ou série. `corrigir_serie` só mexe em reps, carga, RPE e lados. A edição de treino encerrado continua só no app (ADR 0018).
- **Campos fora deste lote**: datas e horas de início e fim (`started_at`, `ended_at`), frequência cardíaca por série, carga planejada e `reps_pending` não estão nas ferramentas. Dá para informar a frequência cardíaca média e máxima só em `finalizar_treino`.
- **Série duplicada possível**: se o agente recebe `resultado_desconhecido` em `registrar_serie`, lê a sessão e não vê a série, mas repete com **chave nova** sem informar `set_number`, a rota cria outra série com o próximo número. O mesmo vale para `adicionar_exercicio` com chave nova: pode criar outro exercício com o mesmo nome. O `CONECTAR.md` manda ler `sessao_treino` antes e informar o `set_number`.
- **Janela de corrida em `iniciar_treino`**: dois starts concorrentes podem criar duas sessões `in_progress`. Fechar exige a regra no banco ou na rota de start (ver Próximos passos).
- **Janela leitura → escrita em `corrigir_serie`**: a versão é conferida na leitura, e o `PATCH` não a recebe. Uma edição concorrente no intervalo de milissegundos passa (`shortcut:` em `_corrigir_serie`).
- **Origem da sessão**: o MCP não envia `source_name`, então a sessão criada pelo agente recebe o default da rota (`amazfit-zepp`). O nome "Treino (MCP)" não muda isso. Não há origem própria que separe essas sessões das do relógio.
- **Finalização sem reabertura**: `finalizar_treino` não tem ferramenta para reabrir. Um treino finalizado por engano só volta pelo app.
- O teto de tokens e a leitura sem limite de taxa continuam como no lote 2 (ADR 0051).

## Impacto em produção

Duas rotas GET novas, do dono do token, sob `treino.modo_treino` `ver`. Cinco ferramentas de escrita novas dentro do `POST /mcp` existente, sob o mesmo `mcp_write_log` do lote 2. Nenhuma migração: as tabelas de sessão, exercício e série já existem. Nenhuma `ENGINE_VERSION` nem motor muda, e o servidor não calcula nada. Este lote não adiciona migração. A migração 131 do lote 2 (ADR 0052) continua a única pendente de promoção, se o lote 2 ainda não estiver em produção.

## Próximos passos

- **OAuth**: para o conector do claude.ai e clientes sem cabeçalho fixo (ADR 0052, Próximos lotes).
- **Rate limit por token**: ainda inexistente (ADR 0051).
- **Fechar as janelas de corrida**: uma restrição de sessão ativa no banco ou na rota de start, para `iniciar_treino`; e a versão de série aceita pela rota de `PATCH`, para `corrigir_serie`.
- **Origem própria para o MCP**, se o relatório de treino precisar separar as sessões criadas pelo agente.
