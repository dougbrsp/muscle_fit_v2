# ADR 0058: Código de barras: revisar antes de gravar (issues #443, #444, #445)

- **Status**: Aceita, 2026-12-05.
- **Data**: 2026-12-05
- **Relaciona-se a**: issues #443, #444, #445; `api/app/nutrition_external_foods.py`; `docs/motores/FONTES_DA_VERDADE.md` §3.7 e §49 (limite do OFF).

## Contexto

`GET /nutrition/foods/barcode/{ean}` consultava o Open Food Facts (OFF) e já gravava o alimento público antes de a tela mostrar algo. O usuário não podia corrigir nome, porção ou nutrientes antes do cadastro, e o dado errado do OFF virava catálogo para todos.

## Decisão

- `GET /nutrition/foods/barcode/{ean}`: quando o dado vem do OFF, devolve uma **prévia não persistida** (`persisted: false`, `id: null`, `from_cache: false`) com os campos mapeados pelo motor (`per_100`, `serving`, `basis`, `citation`, `license`, `warnings`, `atwater`). Cache do OFF já gravado ou alimento existente com o código seguem devolvendo o alimento salvo, agora com `persisted: true` (`from_cache: true`). A cota diária continua checada no GET que chamaria o OFF.
- Novo `POST /nutrition/foods/barcode/{ean}` (201): corpo igual ao do cadastro (`FoodItemIn`, mesma validação `_validated_write_values`). **Decisão do usuário (2026-12-05): o alimento confirmado é PÚBLICO e EDITÁVEL.** Grava cadastro comum (`catalog.USER_ENTRY_SOURCE`, `source='user'`, `owner_user_id` NULL, `barcode` = GTIN canônico, sem `source_id`), e não `source='off'` (somente leitura), para que admin com `admin.catalogos`/`editar` corrija depois e o "Substituir" (#445) funcione (`can_edit_food`). Nada digitado pelo usuário é atribuído ao OFF: a linha não leva citação nem licença do OFF (a prévia as mostra como origem do dado). Não chama o OFF. Exige `nutricao.alimentos`/`editar` (igual ao `create_food`); quem só tem `ver` recebe 403. Código já visível: 409 `barcode_already_registered`. **Aplica a cota diária** (429 `off_daily_limit`, sem gravar). Limite conhecido: `barcode` não é UNIQUE, então duas confirmações simultâneas do mesmo código podem gravar duas linhas (shortcut comentado na rota); conflito visível segue 409.
- A regra "a confirmação nasce pública" vive no motor do fluxo (`external_sources.BARCODE_CONFIRMATION_IS_PUBLIC` e `barcode_confirmation_owner`); a rota só grava o dono devolvido.
- Corrigir ou substituir um alimento existente (#443, #445) é `PUT /nutrition/foods/{id}`: as permissões não mudam (público só com `admin.catalogos`/`editar`) e os itens de refeição guardam snapshot, então o histórico não muda.

## Consequências

- O cliente que lia `id` da resposta do GET precisa tratar `persisted: false` e chamar o POST ao salvar; cancelar não cria cadastro.
- A cota diária (`OFF_LOOKUPS_PER_USER_DAY` = 30, dono `external_sources`) conta as **confirmações**: linhas `source='user'` com `barcode`, públicas (`owner_user_id` NULL) e criadas pelo usuário desde o início do dia dele (fuso por `time_windows`). O motor define a fonte contada (`OFF_LOOKUP_COUNTED_SOURCE`) e o limite; o filtro de público e de código de barras é SQL da rota (`OFF_LOOKUPS_TODAY_SQL`). GET (sem cache) e POST consultam a mesma contagem. Admin que cadastra à mão um produto público com EAN também gasta a cota. Como a prévia não grava, **consultas ao OFF não têm limite próprio** (risco aceito; só o throttling do API Gateway). Seguimento: log de consultas (migração e ajuste no motor), fora deste PR.
- Linhas `source='off'` antigas (cache de antes) seguem somente leitura (`READ_ONLY_SOURCES`) e continuam servindo de cache no GET; deixam de ser contadas na cota.
- A linha confirmada não guarda `source_version` nem a base original digitada (`table_base_amount`); os valores ficam por 100 g/ml, já convertidos pelo motor.
- Impacto em produção (medido pelo Tech Lead em 2026-12-05, SELECT em produção, `food_items` com `source='off'`): 38 linhas desde 2026-11-03, 1 usuário, máximo de 6 por usuário por dia, última em 2026-12-04. Muito abaixo de 30/dia: a cota nova (confirmações) não bloqueia o uso real. Mudança de contrato do GET (campo `persisted`, sem `id` na prévia) e rota nova (POST exige `editar`); sem migração; as 38 linhas OFF existentes não mudam e seguem somente leitura. Linhas novas confirmadas são `source='user'`, públicas e editáveis.
- Medição adicional do Tech Lead (2026-12-05, SELECT em produção, população da cota nova: `food_items` com `source='user'`, `owner_user_id` NULL e `barcode` não nulo): 15 linhas, 1 usuário, máximo de 3 por usuário por dia. Longe do limite de 30/dia.

## Riscos aceitos

Decisão do usuário (2026-12-05): o alimento confirmado é público e editável. Riscos aceitos com essa decisão:

- **Envenenamento do catálogo.** Qualquer usuário com `nutricao.alimentos`/`editar` grava linha pública, com nome e nutrientes livres, presa a um EAN real. O primeiro a confirmar fixa os valores para todos. O autor não corrige: `can_edit_food` exige `admin.catalogos`/`editar`, então a correção é do admin via `PUT /nutrition/foods/{id}`. `created_by` fica gravado para auditoria. O volume é limitado pela cota.
- **Cota com janela de corrida.** Contagem e INSERT não são atômicos: rajadas paralelas podem passar do teto. Junto com a duplicata por `barcode` (não UNIQUE), a leitura devolve a linha de menor id.
- **Colisão com linha pública.** Usuário comum que colide com linha pública só pode **Manter**. **Substituir** exige `admin.catalogos`/`editar`.
- **Escopo da cota.** A cota passa a contar também o cadastro manual público com EAN feito por admin.
