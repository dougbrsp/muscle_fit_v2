# ADR 0063: Cadastro e manutenção de exercícios do catálogo via MCP

- **Status**: Proposta, 2026-12-08.
- **Data**: 2026-12-08
- **Relaciona-se a**: #453; plano `docs/mcp/PLANO_EXERCICIOS_453.md`; #467 (duplicação de exercício); ADR 0062 (movimento canônico); `api/app/exercise_import.py`; `api/app/exercise_catalog_admin.py`; `api/app/mcp_server.py`; `docs/mcp/CONECTAR.md` (seção 3.7).

## Contexto

- O usuário pediu (05/12) que um agente de IA conectado pelo MCP consiga cadastrar exercícios canônicos completos (exercício, contribuições musculares, mapeamentos externos, equipamentos e aliases) e criar variantes de um exercício existente.
- Só com as rotas que já existiam, o agente teria de fazer cerca de 12 chamadas por cadastro, sem atomicidade: uma falha no meio deixaria um exercício pela metade, e cada passo dispararia uma reclassificação de lançamentos.
- Alternativas avaliadas:
  - MCP-only, orquestrando as rotas existentes (descartada: sem transação, várias reclassificações e um 504 no meio sem retomada segura);
  - rotas novas com transação (escolhida);
  - prévia por validação pura, sem escrita (escolhida), ou por gravação com rollback (descartada: toca o banco e as tabelas do catálogo para só mostrar o rascunho).

## Decisão

- **Rotas novas com transação.** `POST /exercises/import` grava o exercício e todos os filhos numa transação só. Erro em qualquer passo não grava nada e devolve o erro do passo. A reclassificação dos lançamentos sem vínculo roda uma vez, depois do commit.
- **Duplicação estendida de forma aditiva** sobre `POST /exercises/{exercise_id}/duplicate`, a rota da #467 (decisão do Tech Lead). Os campos novos são opcionais, e o corpo antigo continua válido, para não quebrar o `DuplicateExerciseModal` do frontend.
- **Prévia por análise, sem escrita.** As duas rotas aceitam `dry_run=true`. A prévia roda a mesma análise da gravação (bloqueantes, avisos, valores novos e a estimativa de lançamentos que seriam reclassificados) sem abrir escrita.
- **Erros completos.** A validação devolve 422 com todas as pendências em `pendencias`, e o nome repetido devolve 409 com o exercício existente em `atual`. O MCP copia as duas chaves para o `structuredContent`.
- **MCP fino.** As ferramentas só repassam. O corpo de cadastro e de duplicação é um parâmetro `kind="json"` cujo schema é o `model_json_schema()` do modelo da rota (`ExerciseImportIn`, `ExerciseDuplicateIn`), então o schema do MCP não diverge do contrato. Regra, faixa e vocabulário ficam na rota; o papel da contribuição vem do vocabulário do dono, sem cópia.
- **Prévia só com token write.** A prévia não grava, então não passa por `mcp_write_log` nem exige `idempotency_key` (`Tool.preview`, `readOnlyHint: true`). Mesmo assim ela só aparece para token com escrita, porque mostra o rascunho de um cadastro administrativo. O `dry_run` é fixado pelo servidor; o cliente não o envia.
- **Manutenção por rotas existentes, sem alteração.** São 7 ferramentas: `editar_exercicio`, `adicionar_alias`, `adicionar_mapeamento_externo`, `editar_mapeamento_externo`, `vincular_equipamento`, `ajustar_vinculo_equipamento` e `ajustar_contribuicao`. Essas rotas recebem `Dict` sem modelo pydantic, então os campos aceitos são uma lista explícita na ferramenta. `is_active` fica de fora: inativar e remover não são expostos (plano, seção 7.5).
- **Domínio MCP `treino`.** Não foi criado um domínio `catalogo` (decisão do Tech Lead). Quem decide é a permissão RBAC da rota (`admin.catalogos` / editar) para a identidade do token.
- **Confirmação na conversa.** As descrições mandam o agente mostrar a prévia (ou a diferença lida com `obter_exercicio_catalogo`) e só gravar com a aprovação explícita do usuário. O servidor não confere essa aprovação.

## Consequências

- O catálogo ganha uma entrada por contrato único, atômica e com uma reclassificação só, usada pelo MCP e disponível para o app.
- Trade-off: duas rotas com caminho novo de gravação e um helper de gravação compartilhado com as rotas antigas, em troca de atomicidade.
- Escritas seguem `idempotency_key` e `mcp_write_log`. O nome do exercício é único, então repetir um cadastro já gravado dá 409 com `atual` e não duplica.
- Depois de um 504 o resultado é desconhecido, porque a rota síncrona pode concluir depois do prazo. O procedimento é buscar o exercício pelo nome exato (`active_only=false`) antes de repetir com chave nova (`CONECTAR.md`, seção 3.7).
- A manutenção não tem precondição de versão: o PUT de exercício, de mapeamento e de contribuição não tem `version`, e a última gravação vence. É uma limitação conhecida.
- `POST /exercises/import` registra `catalog.import` e a duplicação registra `catalog.duplicate`, só com contagens e status (sem nome nem texto livre). As rotas antigas do catálogo continuam sem `log_event`; a auditoria do MCP fica em `mcp.tool_call` e `mcp_write_log`.
- Assimetria deliberada (decisão do Tech Lead): a regra "exatamente uma contribuição PRIMARY por exercício" vive no dono (`exercise_mapping_catalog.contribution_primary_error`) e só o import a aplica. A duplicação (#467) e o PUT de contribuição não a aplicam, para não mudar a semântica das rotas existentes.
- Corrida no nome: se outra requisição grava o mesmo nome entre a leitura e o INSERT do import, a transação desfaz tudo, a reclassificação não roda e a resposta é 409 com `atual` (leitura curta depois do rollback), como na duplicação.
- Privacidade da prévia: `estimativa_reclassificacao.exemplos` traz só `original_name` distintos, sem `id` de lançamento nem dado de usuário.
- Limites: listas do import com teto nomeado (`contributions` 50, `aliases` 200, `external_mappings` 50, `equipment` 50; 422 acima); a busca de nomes parecidos da prévia escapa `%`, `_` e `\` do LIKE; `sugestoes_campos_biomecanicos` lê no máximo `SUGGESTION_MAX_PAGES` (50) páginas e marca `truncado: true` quando para no teto.
