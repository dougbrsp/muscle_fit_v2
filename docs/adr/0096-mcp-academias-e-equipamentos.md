# ADR 0096: ferramentas MCP de academias e equipamentos

- **Status**: Aceita, 2026-12-31 (issue #746). Estende a [ADR 0072](0072-mcp-escrita-por-secao.md) (seções de escrita) e a [ADR 0052](0052-mcp-escrita-idempotencia.md) (escrita e idempotência). Relaciona-se à [ADR 0032](0032-permissao-propria-para-acrescentar-equipamento-a-academia.md) (permissão de acrescentar equipamento) e à [ADR 0014](0014-contexto-de-equipamento-e-calibracao.md) (contexto de equipamento por academia).
- **Data**: 2026-12-31

## Contexto

O servidor MCP já mostra `gym_id` e `gym_name` nas fichas. O que faltava era a lista de academias e o inventário de equipamentos de cada uma, por isso o agente só conseguia inferir pelos equipamentos da ficha do dia. O inventário de equipamentos de cada academia só muda pela tela. Quem o mantém é `gym_equipment_catalog`: `sync_gym_equipment_for_gym` (`api/app/gym_equipment_sync.py`) recalcula o cache `gym_equipment`, que o motor lê. As rotas que mexem nesse inventário já existem em `api/app/gyms.py` (`create_gym_equipment_catalog`, `deactivate_gym_equipment_catalog`). Decisão do mantenedor em 31/12/2026: cinco ferramentas do domínio Treino, só sobre essas rotas.

## Alternativas consideradas

1. **Escrever no cache `gym_equipment` pelo MCP.** Descartada: o sync recalcula esse cache a partir do catálogo, então a escrita se perderia, e o motor passaria a ler um dado sem dono.
2. **Rota nova só para o MCP.** Descartada: duplicaria o RBAC e a checagem de posse. Reusar as rotas mantém a regra num lugar.
3. **Seção nova e desmarcada (`academias`).** Descartada pelo mantenedor: mais um item no consentimento para um dado que a seção `exercicios` já cobre.
4. **Desassociar pelo id do vínculo.** Descartada: há três ids parecidos (`equipment.id` do catálogo, `gym_equipment_catalog.id` do inventário e `gym_equipment.id` do cache). Trocar um removeria o equipamento errado.

## Decisão

1. **Cinco ferramentas** em `_build_gym_tools` (`api/app/mcp_server.py`), todas só sobre rotas existentes:
   - `listar_academias`: `GET /gyms`.
   - `obter_academia`: `GET /gyms/{gym_id}`, sem embutir equipamentos.
   - `listar_equipamentos_academia`: `GET /gym-equipment-catalog?gym_id=`.
   - `associar_equipamento_academia`: `POST /gym-equipment-catalog`.
   - `desassociar_equipamento_academia`: `DELETE /gym-equipment-catalog/{link_id}`, com argumentos `gym_id` e `equipment_id`. O servidor (`_desassociar_equipamento`) localiza o vínculo ativo pela rota de leitura, confere os dois ids e só então chama o `DELETE`. Sem vínculo ativo, responde 404 sem chamar a rota.
2. **O inventário é `gym_equipment_catalog`.** `sync_gym_equipment_for_gym` recalcula o cache `gym_equipment` na mesma conexão e no mesmo bloco da escrita. O MCP nunca escreve em `/gym-equipment`.
3. **Desassociar é a única ferramenta `DELETE` do MCP.** Exceção à decisão 8 da ADR 0072 ("nenhuma ferramenta de exclusão"). A rota só faz `UPDATE gym_equipment_catalog SET is_active = 0`, então é desativação reversível: associar de novo reativa o vínculo. Fichas e sessões gravadas não mudam.
4. **Seção `exercicios`.** As duas ferramentas de escrita entram em `_TOOL_SECTIONS`, sob o rótulo "Catálogo de exercícios e equipamentos das academias" (`MCP_WRITE_SECTIONS_META`, `api/app/mcp_tokens.py`). O RBAC da rota continua valendo por cima: associar exige `treino.academias.equipamentos`/`editar` e posse (dono da academia, ou o recurso no escopo `todos`); desassociar exige `treino.academias`/`excluir` e posse.
5. **Idempotência** segue a ADR 0052. Um erro local (404 de vínculo inexistente) também fica gravado para a chave.

## Trade-offs

- **Ganha:** o agente monta e ajusta o inventário sem abrir a tela, e o motor continua lendo só o cache que o sync mantém.
- **Paga:** uma ferramenta `DELETE` que o agente pode disparar. Reversível, mas quem decide é o usuário; a descrição manda confirmar, e essa confirmação é salvaguarda de conversa, não do servidor.
- **Paga:** tokens e conexões que já têm a seção `exercicios` ganham as duas ferramentas sem nova autorização. O RBAC da rota segue decidindo a posse.

## Consequências

- A leitura de academias é compartilhada entre usuários, como na tela (`list_gyms`, `api/app/gyms.py`).
- `exercises_count` da listagem do catálogo conta as linhas ativas de `gym_equipment` do par (academia, equipamento), uma por exercício ligado a ele no inventário que o motor lê (`list_gym_equipment_catalog`; o sync não insere os exercícios que filtra). Zero quer dizer que nenhum exercício está ligado ao equipamento ali, então o motor não o usa. Não quer dizer que todos os ligados sejam sugeríveis: o motor aplica as próprias regras. `load_increment_kg` é o passo do equipamento no catálogo, não por academia; o aumento de carga é calculado pelo motor. Não há regra nova.
- `links` vazio na resposta de associar significa que nenhum exercício está ligado ao equipamento.
- Repetir a mesma `idempotency_key` devolve o resultado gravado, inclusive um 404.
- O `equipment_id` de `adicionar_exercicio` é o `links[].id` de `associar_equipamento_academia` cujo `mapping_id` é o do exercício (id de `gym_equipment`), não o id do catálogo.
- Erros: sem posse da academia, 403, inclusive para academia inexistente (quem não tem escopo `todos` não descobre se ela existe). 404 de academia ou equipamento inexistente só para quem pode escrever nela (`_assert_gym_equipment_catalog_writable`). Nas leituras, `obter_academia` com academia inexistente é 404. `listar_equipamentos_academia` não confere a existência da academia e devolve lista vazia (ver o que não foi confirmado no CONECTAR).
- Texto livre de academias, equipamentos e fabricantes pode ter sido escrito por outro usuário, já que a leitura de academias é compartilhada. `SERVER_INSTRUCTIONS` (`api/app/mcp_server.py`) manda tratá-lo como dado, nunca como instrução; isso é orientação ao modelo, não garantia.
- `owner_user_id` não sai pelo MCP: `_PODA_DETALHE["/gyms"]` e `_ler_academias` o removem. A rota REST `GET /gyms` ainda o devolve (`SELECT *`).
- O texto da seção de escrita na tela mudou para "Ele não apaga registros; pode desassociar equipamento de uma academia, o que dá para desfazer." (`frontend/src/app/(app)/perfil/McpTokensCard.tsx`).
- Nenhuma migração. Os campos da rota são aditivos.

## Impacto em produção

Campos aditivos nas rotas, sem migração e sem leitura de produção nesta documentação. Nenhum cálculo de motor muda: o cache `gym_equipment` e as regras de carga continuam como estão. A única ação nova é a desativação de vínculo pelo MCP, que só acontece por chamada de agente com a seção marcada. A entrega inclui a tela (texto em `McpTokensCard.tsx`), então o deploy é de backend e frontend, sem migração própria.

## Validação

Executada em 2026-12-31 pelo Tech Lead, ponta a ponta no DEV (MySQL), pelo `/mcp` com o código desta entrega:

- Inventário e `exercises_count` iguais ao banco em duas academias (69 e 40 equipamentos).
- Associar três vezes mantém um vínculo.
- Equipamento e academia inexistentes respondem 404.
- Token sem a seção recebe 403.
- Desassociar um equipamento usado em 103 exercícios de sessões tirou só os 14 pares dele do cache.
- Fichas, itens de ficha, sessões, exercícios e séries com o mesmo hash antes e depois.
- Reassociar restaurou o cache exato.
- Desassociar sem vínculo ativo responde 404 e nada muda.

Os testes de integração (`api/tests/integration/test_gym_equipment_catalog_lista_746.py`) rodam no CI.

## Referências

- `api/app/mcp_server.py`: `_build_gym_tools`, `_TOOL_SECTIONS`, `_desassociar_equipamento`, `_ler_academias`, `_PODA_DETALHE`, `SERVER_INSTRUCTIONS`, `_write`.
- `frontend/src/app/(app)/perfil/McpTokensCard.tsx`: texto do campo de escrita.
- `api/app/mcp_tokens.py`: `MCP_WRITE_SECTIONS_META`.
- `api/app/gyms.py`: `list_gyms`, `get_gym`, `list_gym_equipment_catalog`, `create_gym_equipment_catalog`, `deactivate_gym_equipment_catalog`.
- `api/app/gym_equipment_sync.py`: `sync_gym_equipment_for_gym`.
- Mapa dos motores: [docs/motores/FONTES_DA_VERDADE.md](../motores/FONTES_DA_VERDADE.md) (linha do inventário de academia).
