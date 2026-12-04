# ADR 0055: Resposta do servidor MCP no texto canônico, com formato compacto sem perda, paginação com `next_offset` e teto sem truncar (issue #431)

- **Status**: Aceita, 2026-12-04. Construída sobre o lote 4 (ADR 0054), que está em produção desde 04/12 (promoção #430); esta mudança ainda não foi promovida.
- **Data**: 2026-12-04
- **Relaciona-se a**: issue #431; ADR 0051 (servidor MCP e token pessoal); ADR 0052 (escrita e erros com `structuredContent`); ADR 0053 (treino ao vivo); ADR 0054 (OAuth); `docs/mcp/CONECTAR.md` (guia do usuário e dos agentes); `docs/motores/FONTES_DA_VERDADE.md` (o servidor só reempacota, não calcula).

## Contexto

Antes deste lote, cada resposta do `POST /mcp` saía duas vezes: o JSON no `content` (texto) e o mesmo dado em `structuredContent`. Em leituras grandes isso dobrava o corpo, e o teto de envelope (`MAX_RPC_RESPONSE_BYTES`, 3.000.000 bytes, `api/app/mcp_server.py`) era atingido com poucas sessões.

Em 04/12, uma sonda no DEV mostrou que o Claude Desktop, pelo `mcp-remote`, repassa ao modelo só o `content` (texto). O `structuredContent` chegava ao cliente, mas não ao modelo. Ou seja, o canal que o cliente real usava era o que o servidor tratava como secundário, e os dados duplicados não serviam a ninguém.

Restrições verificáveis no código:

- `_read_result` (`api/app/mcp_server.py`) monta a resposta de leitura: o sucesso de leitura sai só com `content`. `_tool_result` monta erros, conflitos e o sucesso de escrita e de replay de escrita, todos com `content` e `structuredContent`.
- A forma compacta vem de `api/app/mcp_compact.py` (`compact`/`expand`). Ela só muda o formato: não soma, não arredonda, não reordena e não funde registros. `expand(compact(x))` devolve `x` (mesmas chaves, ordem e tipos).
- Em leituras, o servidor escolhe a menor, em bytes (`len(s.encode())`), entre o JSON e a forma compacta, em `_read_result`. Quando o JSON é menor, o texto sai como JSON comum.
- A compactação só roda quando o JSON puro, medido em bytes, cabe em `MAX_RPC_RESPONSE_BYTES`; acima disso a resposta vira 413 sem compactar. Ela roda em threadpool dentro do prazo restante e devolve 504 se estourar. Se a compactação falhar, a resposta cai no JSON puro.
- As listagens paginadas pela rota (`has_more` + `offset`) ganham `next_offset` por `_with_next_offset`: o próximo offset quando há mais, `null` quando a página é a última.
- O teto de resposta não trunca. Quando o corpo da rota ou o envelope JSON-RPC final passa de `MAX_RPC_RESPONSE_BYTES`, `_guarded` e `_rpc_result` devolvem 413 com a mensagem "Resposta grande demais; nada foi truncado" (`_TOO_BIG_DETAIL`).
- A nota completa do formato (`COMPACT_NOTE`, com `$cols`, `$const` e `$rows`) fica só nas instruções do servidor. Cada ferramenta de leitura traz apenas uma dica curta (`COMPACT_HINT`, anexada em `Tool.description` quando a ferramenta não é de escrita; `api/app/mcp_server.py`).
- Página vazia com `has_more` verdadeiro devolve `next_offset` nulo (`test_next_offset_none_com_pagina_vazia_e_has_more`).

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Canal da resposta | Texto (`content`) como canal canônico; sucesso de leitura sem `structuredContent` | `structuredContent` canônico, com texto-resumo | A sonda de 04/12 mostrou que o Claude Desktop (via `mcp-remote`) repassa ao modelo só o texto. Um resumo no texto esconderia o dado que o modelo precisa |
| Tamanho | Forma compacta sem perda, escolhida só quando é menor que o JSON | Subir `MAX_RPC_RESPONSE_BYTES` e manter o JSON duplicado | O teto de 3 MB já deixa margem para o limite de 6 MB da Lambda e para o escape do proxy (comentário em `mcp_server.py`). Subir o teto aproxima o envelope desse limite; deduplicar reduz o dado sem mexer no teto |
| Excesso | 413 sem truncar, com a orientação de paginar | Truncar a lista e marcar como parcial | Truncamento silencioso leva o agente a concluir com dado incompleto. O 413 obriga a pedir uma janela menor ou uma página |
| Continuação | `next_offset` nas listagens com `has_more` e `offset` | Só `has_more`, sem o próximo offset | O agente recebe o próximo passo pronto e não precisa somar `offset` + itens |

## Decisão

- **Texto como canal canônico.** Sucesso de leitura leva só `content`, com JSON sem espaços (`_dumps`). Escrita e replay de escrita mantêm texto JSON e `structuredContent`, porque as respostas são pequenas e o conector OAuth do claude.ai não foi sondado. Erros e conflitos continuam nos dois canais (`content` e `structuredContent`), porque são pequenos e trazem `motivo`, `atual` e `version`, que o agente usa para agir (ADR 0052 e 0053).
- **Formato compacto `{$cols, $const, $rows}`** em listas com dois ou mais objetos de chaves idênticas (`mcp_compact.py`). Coluna com o mesmo valor em todos os registros vai em `$const`. Objeto aninhado de chaves idênticas vira sub-linha na célula; `null` fica `null`. A forma só é usada quando é menor que o JSON.
- **Ida e volta testada.** `expand(compact(x))` devolve `x` com a mesma serialização. Dado com chave começando em `$` não é compactado (`compact` devolve o valor original), para não haver ambiguidade.
- **Ferramentas de cobertura até D-7.** Para cobrir até sete dias, o agente usa `listar_treinos` com `date_from`/`date_to` (ou `sessao_treino` para uma sessão), `nutricao_dia` um dia por vez, `medidas_corporais` e `checkins_diarios` com `date_from`/`date_to`. `historico_sessoes_treino` não tem deslocamento: para intervalo completo, o guia manda usar `listar_treinos`.
- **Paginação com `next_offset`** em `listar_treinos`, `medidas_corporais` e `checkins_diarios`, que têm `has_more` e `offset` na rota.
- **Teto mantido, sem truncar.** `MAX_RPC_RESPONSE_BYTES` continua em 3.000.000. Estourado, a resposta é 413 com a orientação de reduzir `limit`, `days` ou a janela, ou paginar com `next_offset`.

## Medição antes e depois

Números relatados com fakes (corpos de resposta do `POST /mcp`, em bytes). Não são medição de produção; a referência são os números reais da seção "Impacto em produção".

| Ferramenta | Antes | Depois |
|---|---|---|
| `historico_sessoes_treino`, 60 sessões | 53.370 B | 7.388 B |
| `progressao_exercicio` | 183.742 B | 30.413 B |
| `nutricao_dia` | 30.853 B | 6.772 B |

- **Os fakes são repetitivos, e isso favorece a compactação.** Com dados reais, o ganho mínimo esperado é cerca de 2,2×, vindo principalmente do fim da cópia dupla (texto e `structuredContent`) e dos espaços do JSON. A compactação por `$const` e `$rows` depende de repetição de chaves e valores; com registros variados, ela rende menos.

## Trade-offs

- Ganha-se: o modelo recebe o dado pelo canal que o cliente repassa; uma leitura cabe em menos bytes; o agente sabe quando há próxima página.
- Paga-se: o agente precisa ler o formato `$cols`/`$rows` (descrito em `COMPACT_NOTE`, nas instruções do servidor), e a leitura fica menos direta que o objeto por chave. Clientes que dependiam de `structuredContent` no sucesso de leitura perdem esse canal.
- O 413 é uma falha para o agente, não um resultado parcial. Em compensação, nenhum dado sai incompleto sem aviso.

## Consequências e limites

- **`composicao_corporal` não tem filtro de data nem completude.** A rota (`/body-composition`) só recebe `limit`, com o teto da rota e sem janela. Para um período, o agente não consegue pedir só os dias de interesse. Isso é limitação da rota, e este lote não a altera.
- **O teto não foi medido em produção.** O tempo na Lambda real não foi medido; as medições reais (ver "Impacto em produção") vieram de dados de produção copiados para o DEV e de uma máquina local.
- **Clientes que liam `structuredContent` no sucesso de leitura agora leem o texto.** Escritas, replays e erros continuam com os dois canais.
- O servidor escolhe a menor forma por resposta. O agente deve olhar a presença de `$cols` no texto, e não assumir o formato pela ferramenta.
- O guia `docs/mcp/CONECTAR.md` ganhou a seção de leitura, com o formato, a cobertura de sete dias, a paginação e o 413.

## Impacto em produção

Medido pelo Tech Lead em 04/12.

- **Ferramentas novas.** São duas, `listar_treinos` e `checkins_diarios`, sobre rotas GET que já existiam: `/analytics/dashboard/workouts` (engines, permissão `dashboards`/`ver`) e `/daily-checkins` (core, `corpo.checkin`/`ver`). Não há rota nova no API Gateway, porque o `/mcp` despacha em processo. Nenhum motor muda.
- **Mudança de contrato.** O sucesso de leitura sai sem `structuredContent`, e o texto pode vir no formato compacto. Escrita, replay e erro continuam nos dois canais. Rollback: reverter o PR. Não há migração nem infra.
- **Medição com dados reais de produção copiados para o DEV** (usuário 1, `tools/call` no DEV; o "depois" foi calculado com o código desta branch e a ida e volta foi conferida com `expand(compact(x)) == x`). Esta é a referência; a tabela com fakes acima é só ilustrativa. Resposta HTTP antes e depois:

  | Ferramenta | Antes | Depois | Redução |
  |---|---|---|---|
  | `composicao_corporal` | 55.224 B | 7.044 B | 7,8× |
  | `historico_sessoes_treino` | 54.178 B | 8.399 B | 6,5× |
  | `medidas_corporais` | 50.148 B | 10.818 B | 4,6× |
  | `progressao_exercicio` | 10.311 B | 4.779 B | 2,2× |

  A compactação levou de 1 a 6 ms por resposta.
- **Perto do teto.** Uma resposta de histórico replicada até 2,66 MB compactou para 0,80 MB em cerca de 1,3 s, com pico de memória de cerca de 3 MB (tracemalloc, máquina local). Fica bem abaixo do prazo de 25 s. A thread de compactação não é cancelável depois do 504, mas o custo é limitado pelo teto.
- **Ainda não provado, fica para o smoke da promoção:** o conector OAuth do claude.ai lendo uma leitura compacta (o Desktop já foi sondado: lê só o texto); `tools/list`, `listar_treinos` e `checkins_diarios` em produção, com token OAuth e com token pessoal; o tempo da compactação na Lambda real.
- O lote 4 (OAuth) está em produção desde 04/12 (promoção #430, migração 132 aplicada). Este lote ainda não foi promovido.

## Status

Aceita, 2026-12-04.
