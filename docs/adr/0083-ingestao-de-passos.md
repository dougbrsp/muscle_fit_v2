# ADR 0083: Ingestão de passos diários com token próprio (issue #590)

- **Status**: Aceita, 2026-12-19
- **Data**: 2026-12-19
- **Issue**: #590
- **Relaciona-se a**: mapa dos motores (`docs/motores/FONTES_DA_VERDADE.md`, seção "Passos diários" e padrão `passos_media_teto`); #591 (NEAT por passos) consome o dono.

## Contexto

O usuário quer enviar o total de passos do dia a partir de um app ou atalho do celular (Health Connect, Apple Health), sem sessão do navegador, e ver os passos nos Indicadores físicos e no MCP. O total do dia cresce ao longo do dia e o mesmo dia pode chegar de mais de uma fonte.

## Decisão

- Tabela `daily_steps` (migração 144, aditiva, idempotente e reversível): uma linha por (`user_id`, `local_date`, `source`), UNIQUE nessa tripla. O upsert grava `GREATEST(steps, VALUES(steps))`: reenvio igual é idempotente e reenvio menor não reduz.
- Regras no dono `api/app/domain/steps.py`: teto de 0 a `STEPS_MAX_PER_DAY` (100.000) por dia, fonte curta normalizada, maior valor entre fontes do mesmo dia (nunca a soma), ausência é ausência (`null`, nunca 0, fora da média) e média de `STEPS_AVG_WINDOW_DAYS` (7) dias só dos dias registrados.
- Token de ingestão próprio, `mfs_` + 32 bytes aleatórios, por usuário, revogável, no máximo 5 ativos. Guardado só o SHA-256 (`steps_ingest_tokens.token_hash`) e um prefixo de exibição; o token cru aparece uma única vez, na resposta da criação.
- `POST /ingest/steps` com `Authorization: Bearer mfs_...` usa uma dependência própria (`require_ingest_token`): o dono vem só do token (o corpo recusa campos extras, como `user_id`). Token inválido, revogado ou de usuário inativo: 401.
- O token de ingestão não abre nenhuma outra rota: `security.resolve_identity` recusa qualquer token com prefixo `mfs_` (header `X-API-Token` ou cookie) com 401, antes de consultar sessão, dispositivo ou token mestre, como já faz com o `mfp_` do MCP.
- Rotas do usuário com RBAC `corpo.indicadores`: `GET /steps` (ver; dias do período, último registro e média prontos), `POST /steps` (editar; mesmo upsert). Gestão dos tokens (`GET`/`POST /steps/ingest-tokens`, `DELETE /steps/ingest-tokens/{id}`) exige sessão de usuário: token MCP, dispositivo e token mestre recebem 403.
- MCP: leitura `passos` (período) e escrita `registrar_passos` na seção `evolucao`, com `idempotency_key`. Nomes em português como as demais ferramentas (`registrar_sono`). Por não ser "só cria", `registrar_passos` fica fora da checagem de registro existente (`_EXISTING_LOOKUP`).

- A ingestão reavalia `corpo.indicadores:editar` do dono a cada chamada (403 genérico se perdeu a permissão; mesma função de permissões do `require_permission`). A rota fica nas públicas aprovadas da guarda de cobertura (autenticação no handler, como `POST /mcp`).
- A data aceita vai até hoje em UTC mais 1 dia (`local_date_max()`), a mesma regra das medidas corporais; um registro com data futura não aparece no GET.

## Consequências

- Impacto em produção: só tabelas novas; nenhum dado existente muda. Promoção exige `RUN_DB_MIGRATIONS=true`.
- Contrato para a #591: `steps_for_day(rows, day) -> StepsForDay(steps, source 'day'|'avg7', last_date)`, `STEPS_AVG_WINDOW_DAYS` e o leitor `app/steps.load_daily_steps(conn_or_cur, user_id, start, end)`.
- Impacto em produção (complemento): `infra/` não muda, pois `/ingest/steps` é coberta pelo `{proxy+}` ANY em `infra/api_gateway.tf`, com a autenticação feita no FastAPI. `users.id` bigint e collation `utf8mb4_0900_ai_ci` InnoDB medidos em produção em 19/12. Smoke pós-promoção: `POST /ingest/steps` sem token devolve 401; com um token criado, grava o registro.
- Limite conhecido: o `GREATEST` impede corrigir um valor para baixo; a correção manual é uma melhoria futura.
- Limite conhecido (shortcut): o teto de tokens não é atômico; a contagem de tokens ativos não trava a linha; duas criações simultâneas podem passar do teto por um.
- A guarda ganhou o padrão `passos_media_teto`: `AVG(steps)`/`SUM(steps)` ou redefinir `STEPS_MAX_PER_DAY` fora do dono falha o teste.

## Nota de 19/12 (#594)

Decisão de 19/12 (#594): a ingestão é feita só pelo MCP (`registrar_passos`). As rotas de token (`/steps/ingest-tokens`, `POST /ingest/steps`) continuam no backend, sem uso pela interface.
