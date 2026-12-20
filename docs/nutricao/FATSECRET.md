# FatSecret na busca de alimentos (#618)

Fonte externa a mais, no desenho do USDA: o cliente (`api/app/external_food_sources.py`) só transporta; mapeamento,
conversão, teto e TTL são do motor `api/app/domain/nutrition/external_sources.py` (mapa `docs/motores/FONTES_DA_VERDADE.md` §3.7).

## Edição e escopo

Conta **Basic**: sem IP fixo, dataset padrão (EUA, inglês). Entra só a busca por nome. **Fora**: código de barras,
região BR, idioma pt e a busca v6 (não existem na Basic). Mudar de edição é outra issue.

## Endpoints usados

- OAuth: `POST https://oauth.fatsecret.com/connect/token` (`client_credentials`, Basic Auth, escopo `basic`); token em cache no processo.
- Busca: `GET https://platform.fatsecret.com/rest/foods/search/v1` (`foods.search`).
- Detalhe: `GET https://platform.fatsecret.com/rest/food/v4` (`food.get`; se a conta devolver 110/111, a importação responde 503).
- Erros vêm no JSON (`error.code`) com HTTP 200: 105/106 renovam o token uma vez; 108/109 bloqueiam chamadas por uma hora; 3xx = credencial.

## Rotas da API (api-core)

- `GET /nutrition/foods/fatsecret/search?q=` (`nutricao.alimentos`/editar): `{query, total_hits, items[{food_id, name, brand, food_type, description}], unavailable, attribution{text,url}}`. Qualquer falha devolve lista vazia com `unavailable: true`.
- `POST /nutrition/foods/fatsecret/{food_id}/import` (`nutricao.alimentos`/editar): grava `source='fatsecret'`, `source_id=food_id`, base 100 g/ml, porção usada na citação; 201 ao criar, 200 se já existia, 422 sem porção métrica.

## Limites

Basic: 5.000 chamadas por dia. Teto próprio: 4.500 (`FATSECRET_DAILY_CALL_LIMIT`). Cache da busca por termo normalizado
(TTL 6 h).

Tetos por usuário e dia (`FATSECRET_SEARCHES_PER_USER_DAY` = 200, `FATSECRET_IMPORTS_PER_USER_DAY` = 50):
- Busca: conta só o cache miss (a chamada à API). No teto a rota devolve `unavailable=true`, sem erro. Contador em memória por usuário e dia UTC (shortcut: por container).
- Importação: conta só a importação nova (alimento ainda fora do catálogo), pelas linhas `source='fatsecret'` gravadas pelo usuário no dia do fuso dele (SQL, sem migração). No teto: 429 `fatsecret_daily_limit` com `limit`.
- Detalhe: toda chamada a `food.get` (inclusive as que dão 422/404/503) conta por usuário antes da chamada (`FATSECRET_DETAIL_CALLS_PER_USER_DAY` = 100, memória); no teto, 429 `fatsecret_daily_limit`. O SQL segue como teto durável das gravações.
- O dia UTC da busca e do detalhe é por processo, não global.
- O token OAuth não conta no teto diário.
- Folga de concorrência na importação: o SQL conta só o já gravado, então importações simultâneas do mesmo usuário podem passar um pouco do teto (limitado pelo teto em memória do detalhe).
- Contador global, por usuário e bloqueio por limite de uso ficam sob `threading.Lock`.

Contador, cache e token são **por container** (shortcut): o teto somado de vários containers pode passar do valor.

## Atribuição obrigatória

"Powered by fatsecret", com link para https://www.fatsecret.com, na busca e no detalhe sempre que houver dado da FatSecret.
A citação gravada em cada alimento já leva o texto. Colesterol não tem coluna no catálogo e não é importado.
