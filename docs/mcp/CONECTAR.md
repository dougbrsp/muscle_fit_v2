# Conectar um agente de IA aos seus dados (MCP)

Um agente de IA (Claude Code, Claude Desktop ou outro cliente MCP) pode consultar seus dados de treino, nutrição e evolução corporal. Por padrão o acesso é **somente leitura**. Um token pode também ser criado **com escrita** (lote 2, ADR [0052](../adr/0052-mcp-escrita-idempotencia.md)), para registrar e corrigir refeições, medidas, composição corporal, check-in diário e o treino ao vivo (lote 3, ADR [0053](../adr/0053-mcp-treino-ao-vivo.md)). Nada é excluído (a única exceção é desassociar equipamento de academia, que é desativação reversível: seção 3.9), nenhum plano é publicado e o check-in nutricional não é aceito por agente. Os tokens são pessoais (ADR [0051](../adr/0051-servidor-mcp-token-pessoal.md)).

## 1. Gerar o token

1. Entre no app e abra **Perfil**.
2. Em **Conexões MCP (agentes de IA)**, clique em **Nova conexão**.
3. Informe um nome (ex.: "Claude Code"), marque os domínios que o agente pode ler (**Treino**, **Nutrição**, **Evolução**) e, se quiser, uma validade em dias. Sem validade, o token não expira. Para o agente também poder gravar dados, marque **Permitir registrar dados (escrita)** e, em seguida, as **seções de escrita** que ele pode usar (ADR [0072](../adr/0072-mcp-escrita-por-secao.md)). As seções são:
   - **Treino ao vivo (sessão e séries)**: iniciar, registrar e corrigir séries, finalizar treino. Exige o domínio Treino.
   - **Catálogo de exercícios e equipamentos das academias**: cadastro e manutenção do catálogo de exercícios (exige o domínio Treino e a permissão de administração de catálogos do seu usuário) e associar ou desassociar equipamentos de uma academia (exige o domínio Treino e ser dono da academia, ou ter a permissão equivalente; seção 3.9). Quem já tem a seção `exercicios` ganha as duas partes sem nova autorização.
   - **Refeições**: registrar e corrigir refeições. Exige o domínio Nutrição.
   - **Alimentos e receitas**: cadastrar e editar alimentos e receitas. Exige o domínio Nutrição. Vem **desmarcada**: marque só se quiser que o agente altere o catálogo de alimentos.
   - **Medidas, composição, sono e check-in**: registrar e corrigir medidas, composição corporal, sono e check-in diário. Exige o domínio Evolução.
   
   Uma seção só aparece se o domínio dela estiver marcado. A escrita vem desmarcada por padrão, e uma conexão criada sem seção não ganha escrita depois: gere outra. Planos e Modelos de treino não são gravados pelo agente, e nada é excluído, salvo o desassociar de equipamento de academia (seção 3.9), que é reversível.
4. Clique em **Gerar token** e copie o token `mfp_...` e a **URL do servidor MCP**.

O token aparece **uma única vez**. Se perder, revogue a conexão e crie outra. A lista do Perfil mostra só o prefixo, os domínios, a validade e o último uso.

Cada usuário pode ter até `MCP_TOKEN_MAX_ACTIVE_PER_USER` tokens ativos (`api/app/mcp_tokens.py`). Ao tentar criar mais um, a API responde 409; revogue um antigo antes.

**Mudança de contrato (ADR [0072](../adr/0072-mcp-escrita-por-secao.md)).** A criação (`POST /mcp-tokens`) e a decisão do consentimento OAuth não aceitam mais o campo `access`: enviá-lo responde 422 com a orientação de usar `write_sections`. Antes, o campo era ignorado em silêncio e o token saía só de leitura. Quem integra por API deve enviar as seções de escrita.

**URL do servidor:** `<base da API>/mcp`. Use a URL exibida na tela de criação, com o botão de copiar.

A gestão das conexões (`/mcp-tokens`, criar, listar e revogar) aceita só sessão de login do app. Um token MCP recebe 401 nessas rotas, porque a API REST não aceita o `mfp_...`; o token mestre e o de dispositivo recebem 403. Um agente não cria nem revoga credenciais.

## 2. Conectar o cliente

**Claude Code** (comando não executado nesta entrega; confira a sintaxe na versão instalada):

```bash
claude mcp add --transport http musclefit <URL> --header "Authorization: Bearer mfp_..."
```

Substitua `<URL>` pela URL do servidor e `mfp_...` pelo seu token.

`POST /mcp` é a única rota do servidor. `GET` e `DELETE` recebem 405 (`api/app/mcp_server.py`, `mcp_post`). Um cliente que tente abrir stream por `GET` ou encerrar sessão por `DELETE` vai receber 405; é o esperado, já que o servidor não tem estado.

**Claude Desktop e outros clientes:** use um cliente que aceite servidor MCP remoto por HTTP com cabeçalho `Authorization: Bearer`. **Não testado neste lote:** a forma de configurar o Claude Desktop pode variar conforme a versão.

O conector do claude.ai e o app do Claude usam OAuth, sem token colado: veja a seção 2.1.

Nunca use o token mestre da API nos clientes MCP. Use só o token pessoal gerado no Perfil.

### 2.1 Conectar pelo claude.ai ou pelo app do Claude

Esses clientes fazem login por OAuth (ADR [0054](../adr/0054-mcp-oauth.md)) e não precisam de token colado. O caminho exato no menu pode variar conforme a versão do cliente; não testado neste lote.

**Limite atual:** cliente que usa callback local (`http://127.0.0.1` ou `localhost`), como o Claude Code via OAuth, **não conecta por OAuth**: o WAF bloqueia o registro desse cliente com 403. Use o token pessoal (seções 1 e 2). Medido em produção; a decisão é não afrouxar o WAF.

1. Adicione um conector personalizado com a URL `https://api.musclefit.com.br/mcp`.
2. Clique em **Conectar**. O cliente leva você ao login do app.
3. Na tela **Conectar aplicativo**, confira antes de permitir:
   - o nome do aplicativo (ou "Aplicativo sem nome", se ele não informou um);
   - o **domínio de retorno** ("o retorno será para"): é para onde a conexão vai mandar você de volta. Se não for o domínio do aplicativo que você quer usar, negue;
   - o site informado pelo aplicativo, quando houver;
   - o selo de identidade: **Domínio verificado: <domínio>** (o aplicativo publicou um documento de cliente no próprio domínio) ou **Não verificado** (o aplicativo só se declarou na conexão). Domínios com acento aparecem em punycode (`xn--...`).
   O aviso pede que você só permita se iniciou a conexão agora. Ele aparece sempre.
4. Escolha os **domínios** que o agente pode ler (Treino, Nutrição e Evolução, todos marcados por padrão). Sem nenhum marcado, **Permitir** fica desabilitado.
5. A opção **Permitir registrar dados (escrita)** só aparece se o aplicativo pediu escrita. Marque-a só se quiser que o agente registre e corrija dados. Em seguida, marque as **seções de escrita** que ele pode usar (as mesmas da seção 1, com a de alimentos e receitas desmarcada). Só são enviadas seções dos domínios marcados. O aviso lista o que ele pode gravar; não apaga registros; pode desassociar equipamento de uma academia, o que dá para desfazer.
6. **Permitir** devolve você ao aplicativo. **Negar** devolve o erro `access_denied` ao aplicativo.

Depois de conectado, a conexão aparece no Perfil, em **Conexões MCP (agentes de IA)**, com o nome do aplicativo e "via OAuth". Para cortar o acesso, clique em **Revogar** ali. A revogação vale na próxima chamada, e o cliente precisa de uma conexão nova para voltar.

Conectar de novo o mesmo aplicativo revoga a conexão anterior dele. Uma conexão cujo cliente deixa de renovar o acesso por 30 dias (`MCP_OAUTH_REFRESH_TTL_DAYS`, `api/app/mcp_oauth_store.py`) expira: sai da contagem do limite e aparece como expirada no Perfil.

O token pessoal (`mfp_...`, seções 1 e 2) continua valendo para Claude Code, Claude Desktop e outros clientes que aceitam cabeçalho `Authorization`. Conexões OAuth não mostram prefixo na lista.

**Erros comuns**

| Mensagem | Causa | O que fazer |
|---|---|---|
| "Pedido inválido ou expirado" | O pedido de consentimento tem prazo curto (`MCP_OAUTH_REQUEST_TTL_SECONDS`, `api/app/mcp_oauth_store.py`). Também aparece se a decisão já foi enviada, por clique duplo. | Volte ao aplicativo e comece a conexão de novo. |
| "Limite de conexões atingido" | O teto de tokens ativos por usuário foi atingido (`MCP_TOKEN_MAX_ACTIVE_PER_USER`, `api/app/mcp_tokens.py`). Conexões OAuth contam no mesmo teto dos tokens pessoais. Aparece na tela de consentimento (409) ou, se o teto foi atingido depois, na troca do código (`invalid_grant`). | Revogue uma conexão que não usa mais no Perfil e tente de novo. |
| "Muitas requisições" (429) | Excesso de chamadas do mesmo IP (`THROTTLE_MAX_PER_IP` em `THROTTLE_WINDOW_MINUTES` minutos, `api/app/mcp_oauth.py`). No registro e na troca de token a resposta é 429 `slow_down`; na tela de autorização, uma página 429. Na troca de token só a falha conta; o sucesso não. | Aguarde alguns minutos e tente de novo. |
| "Cliente desconhecido ou com metadados inválidos" | O cliente não pôde ser lido: `client_id` sem documento válido, ou a busca do documento falhou (falhas definitivas ficam em cache por `CIMD_NEGATIVE_CACHE_SECONDS`, 5 minutos, `api/app/mcp_oauth.py`; prazo esgotado ou erro de rede não ficam em cache, e um cadastro anterior do aplicativo é usado se existir). | Aguarde 5 minutos e tente de novo; se persistir, o aplicativo deve publicar um documento de cliente válido. |
| "Pedido de conexão inválido" | O aplicativo enviou um pedido que não bate com o cadastro (ex.: `redirect_uri` não registrado). Aplicativo sem domínio verificado recebe esta página, em vez de voltar para ele. | Comece a conexão de novo pelo aplicativo; se persistir, fale com o suporte do aplicativo. |
| Cadastro do cliente recusado com 403 | O aplicativo usa callback local (`http://127.0.0.1` ou `localhost`). O WAF bloqueia esse registro. | Use o token pessoal (seções 1 e 2). Ver o limite atual na seção 2.1. |
| `invalid_grant` no cliente | O código de autorização expirou (`MCP_OAUTH_CODE_TTL_SECONDS`, uso único), já foi usado, ou o teto de conexões foi atingido na troca. | Comece a conexão de novo pelo cliente. |
| Renovação recusada com `invalid_grant`, mas a conexão segue ativa no Perfil | O refresh venceu (`MCP_OAUTH_REFRESH_TTL_DAYS` sem renovar), foi revogado, ou foi apresentado por outro cliente. Reapresentar um refresh já trocado não é motivo de recusa: ele gera um par novo (ADR 0067). | Conecte de novo. |
| `401` no `/mcp` depois de um tempo | O token de acesso vale por `MCP_OAUTH_ACCESS_TTL_SECONDS`, com tolerância de `MCP_OAUTH_ACCESS_EXPIRY_GRACE_SECONDS` depois do vencimento para chamadas paralelas à renovação; o 401 traz `error="invalid_token"` no desafio Bearer. O cliente deve renová-lo sozinho com o refresh. Se a renovação falhar (refresh expirado, conexão revogada ou usuário inativo), a conexão não volta. | Conecte de novo. |
| Escrita não aparece para o agente | O aplicativo não pediu escrita, ou você não marcou a opção no consentimento, ou a seção da ferramenta não está marcada. | Conecte de novo e marque a escrita e a seção, se quiser. |
| Login leva para "Perfil" com troca de senha | Senha temporária pendente. O retorno ao consentimento não é preservado. | Troque a senha, depois comece a conexão de novo pelo cliente. |

## 3. Ferramentas

As ferramentas desta seção são somente leitura. As de escrita estão na seção 3.1, as do treino ao vivo na seção 3.3, as do catálogo de exercícios na seção 3.7, as de alimentos e receitas na seção 3.8 e as de academias e equipamentos na seção 3.9. Como ler a resposta, cobrir até 7 dias e paginar: seção 3.5. Datas são `AAAA-MM-DD`, no fuso do usuário. Um domínio que não está no token não aparece para o agente.

| Ferramenta | Domínio | Parâmetros | Exemplos de perguntas |
|---|---|---|---|
| `listar_planos_treino` | Treino | `status` (opcional, texto), `limit` (opcional) | "Quais são as minhas fichas de treino?" |
| `obter_plano_treino` | Treino | `plan_id` (inteiro, obrigatório) | "Mostre os exercícios e as cargas da ficha 12." |
| `historico_sessoes_treino` | Treino | `days` (inteiro), `limit` (inteiro) | "O que treinei nos últimos 30 dias?" |
| `progressao_exercicio` | Treino | `exercise_id` (inteiro, obrigatório), `window` (valores do enum `WindowKind`, veja abaixo), `date_from` e `date_to` (datas; obrigatórias com `custom`), `limit` (inteiro) | "Como está a evolução do supino reto nos últimos 90 dias?" |
| `listar_treinos` | Treino | `window` (mesmos valores de `progressao_exercicio`), `date_from`, `date_to`, `limit`, `offset` | "Quais treinos fiz entre 1 e 7 de dezembro?" |
| `exercicios_sem_progressao` | Treino | nenhum | "Em quais exercícios estou parado há mais tempo?" |
| `recuperacao_muscular` | Treino | `reference_date` (data, opcional, de hoje até 7 dias atrás), `muscle_group_ids` (texto, opcional, até 50 ids separados por vírgula) | "Quais grupos estão recuperados hoje?" |
| `nutricao_hoje` | Nutrição | `user_id` (opcional) | "Quanto ainda posso comer hoje?" |
| `nutricao_dia` | Nutrição | `local_date` (data, obrigatória), `user_id` (opcional) | "Como foi meu diário de nutrição em 15/11?" |
| `plano_alimentar` | Nutrição | nenhum | "Qual é o meu plano alimentar atual?" |
| `composicao_corporal` | Evolução | `limit` (inteiro) | "Quais foram as últimas bioimpedâncias?" |
| `medidas_corporais` | Evolução | `site` (texto, opcional), `date_from`, `date_to`, `limit`, `offset` (inteiros) | "Como mudaram minhas medidas de cintura nos últimos meses?" |
| `checkins_diarios` | Evolução | `date_from`, `date_to`, `limit`, `offset` | "Como estiveram minha energia e meu humor nesta semana?" |
| `painel_corporal` | Evolução | `window` (mesmos valores de `progressao_exercicio`), `date_from`, `date_to` | "Como está a tendência do meu peso neste ciclo?" |
| `sono` | Evolução | `days` (inteiro, opcional), `limit` (inteiro) | "Como foi meu sono nos últimos 14 dias?" |
| `obter_sono`, `obter_checkin_diario`, `obter_composicao`, `obter_medida` | Evolução | `entry_id` (inteiro, obrigatório; o id vem da lista correspondente) | "Mostre a medida 42." |

- `sono` filtra só por `days` (dias corridos até hoje), sem `date_from`/`date_to` e sem paginação. Os `obter_*` devolvem um registro pelo id; se a conta não tiver esse registro, a resposta é 404.
- `user_id` só faz sentido para personal ou administrador consultando um aluno vinculado. Sem ele, a consulta é sobre o próprio dono do token.
- Os valores aceitos de `window` vêm do enum `WindowKind` (`api/app/intelligence/dashboard/contracts.py`) e aparecem no `inputSchema` de cada ferramenta na resposta de `tools/list`. Não há lista fixa aqui: o agente deve ler o schema.
- Inteiros e textos são validados pelo servidor (`api/app/mcp_server.py`, `_validate`). Textos têm no máximo `MAX_STRING_ARG_LENGTH` caracteres. Os demais limites (ex.: `limit`) e o valor de `status` e `site` são validados pela rota. Se o valor não for aceito, o agente recebe um erro de validação.
- Os números vêm dos motores do app. O agente deve apresentá-los como estão, sem recalcular.

### 3.1 Ferramentas de escrita

Só aparecem no `tools/list` e só executam para token com **escrita**, com o domínio marcado e com a **seção** da ferramenta marcada (`api/app/mcp_server.py`, `_visible`; seção em `_TOOL_SECTIONS`). O filtro é fail-closed: ferramenta de escrita ou prévia sem seção cadastrada nunca aparece. Um token sem a seção, ou de leitura, que chama uma delas recebe 403 com o nome da seção. Toda escrita exige `idempotency_key` (seção 3.2). Registrar só cria: se o registro do dia já existe, nada é gravado e a resposta é 409 `ja_existe`; para mudar, use `corrigir_*` com a `version` que veio nessa resposta. A `version` de composição é um hash do registro inteiro, incluindo campos que a resposta não mostra (ex.: a origem do sync): mudança neles também muda a `version`. O servidor não calcula nada: o que é registrado é o que você envia. Por isso, em `quick_entry`, kcal e macros vêm já calculados pelo agente, e a rota soma os totais.

`*` = obrigatório. Datas em `AAAA-MM-DD`. Textos têm o limite do próprio parâmetro (`max_length` em `api/app/mcp_server.py`; o padrão é `MAX_STRING_ARG_LENGTH`).

| Ferramenta | Rota | Argumentos | Efeito |
|---|---|---|---|
| `registrar_refeicao` | `POST /nutrition/meals` | `local_date`\*, `meal_slot`\* (valor de `MealSlot`, `api/app/domain/nutrition/diary.py`, ex.: `lunch`), `items`\* (de 1 até `MEAL_MAX_ITEMS`, `api/app/domain/nutrition/diary.py`; cada item tem `food_id` + `quantity` + `unit` + `portion_id` opcional, **ou** `quick_entry`), `notes`, `user_id` | Cria a refeição no dia. |
| `corrigir_refeicao` | `PUT /nutrition/meals/{meal_id}` | `meal_id`\*, `expected_updated_at`\* (o `updated_at` lido em `nutricao_dia`), `local_date`\*, `meal_slot`\*, `items`\*, `current_local_date` (só se o dia mudar), `notes`, `user_id` | Substitui a refeição inteira. Se ela mudou depois da sua leitura, nada é gravado (409 `conflito_versao`). O horário (`eaten_at`) da refeição é preservado. |
| `registrar_medida` | `POST /body-measurements` | `local_date`\*, `site`\* (valor de `MEASUREMENT_SITES`, `api/app/body_measurements.py`, ex.: `waist`), `value_cm`\* (cm; faixa em `VALUE_CM_MIN` e `VALUE_CM_MAX`, `api/app/body_measurements.py`), `protocol_ok`, `notes` | Só cria. Se já houver medida no mesmo dia e local, nada é gravado: 409 `ja_existe` com o registro atual e a `version`. |
| `corrigir_medida` | `PUT /body-measurements/{entry_id}` | `entry_id`\*, `expected_version`\* (a `version` do 409 `ja_existe` ou `conflito_versao`), e só os campos a mudar: `local_date`, `site`, `value_cm`, `protocol_ok`, `notes` | Altera só os campos enviados. Versão divergente: 409 `conflito_versao`, sem gravar. Se `local_date` mudar para um dia que já tem medida no mesmo local, a rota recusa com 409 e nada é gravado. |
| `registrar_composicao` | `POST /body-composition` | `local_date`\*, opcionais `measured_at` (instante da medição, `AAAA-MM-DDTHH:MM:SS`), `weight_kg`, `body_fat_percent`, `fat_mass_kg`, `fat_free_mass_kg`, `muscle_mass_kg`, `skeletal_muscle_percent`, `body_water_percent`, `visceral_fat_rating`, `bone_mass_kg`, `bmr_kcal`, `subcutaneous_fat_percent`, `protein_percent`, `bmi`, `metabolic_age`, `notes` | Só cria. Se já houver composição no mesmo dia, nada é gravado: 409 `ja_existe` com o registro atual e a `version`. Sem nenhum valor de composição (só `local_date` e/ou `notes`): 422, nada gravado. Se a lista de composições está cheia (`_COMPOSITION_LIST_MAX`, `api/app/mcp_server.py`) e o dia pedido é mais antigo que ela: 409 `nao_verificavel`, nada gravado. |
| `corrigir_composicao` | `PUT /body-composition/{entry_id}` | `entry_id`\*, `expected_version`\* (a `version` do 409), e só os campos a mudar: `local_date`, `measured_at` e os mesmos campos de `registrar_composicao` | Altera só os campos enviados. Versão divergente: 409 `conflito_versao`, sem gravar. Se `local_date` mudar para um dia que já tem composição: 409 `ja_existe`. Se o dia novo cair fora da conferência: 409 `nao_verificavel`. Nesses dois casos, nada é gravado. |
| `registrar_checkin_diario` | `POST /daily-checkins` | `local_date`\*, escores `energy`, `soreness`, `stress`, `mood` (inteiros de `SCORE_MIN` a `SCORE_MAX`, `api/app/daily_checkins_schema.py`), `libido` (mesma escala; só informativa, nunca entra em prontidão nem recomendação), `notes`. Informe ao menos um escore ou uma nota. | Só cria. Se já houver check-in no mesmo dia, nada é gravado: 409 `ja_existe` com o registro atual e a `version`. |
| `corrigir_checkin_diario` | `PUT /daily-checkins/{entry_id}` | `entry_id`\*, `expected_version`\* (a `version` do 409), e só os campos a mudar: escores `energy`, `soreness`, `stress`, `mood`, `libido` e `notes` | Altera só os campos enviados. Versão divergente: 409 `conflito_versao`, sem gravar. |
| `registrar_sono` | `POST /sleep-metrics` | `local_date`\*, indicadores de sono medidos (duração, regularidade, fases, despertares; informe ao menos um valor medido), `notes` | Só cria. Se já houver sono no mesmo dia, nada é gravado: 409 `ja_existe` com o registro atual e a `version`. Sem nenhum valor medido (só `local_date` e/ou `notes`): 422, nada gravado. Se a lista de sono está cheia (mesmo limite de composição) e o dia pedido é mais antigo que ela: 409 `nao_verificavel`, nada gravado. Faixas dos valores validadas pela API (`api/app/request_models.py`): valor fora delas volta 422 da rota, que fica gravado para a chave. |
| `corrigir_sono` | `PUT /sleep-metrics/{entry_id}` | `entry_id`\*, `expected_version`\* (a `version` do 409), `local_date` (se mudar o dia), e só os campos a mudar | Altera só os campos enviados. Campo omitido ou `null` não muda nada (a ferramenta não limpa campo). Versão divergente: 409 `conflito_versao`, sem gravar. Se `local_date` mudar para um dia que já tem sono: 409 `ja_existe`. Se o dia novo cair fora da conferência: 409 `nao_verificavel`. Nesses dois casos, nada é gravado. Faixas como em `registrar_sono` (422 da rota, gravado para a chave). |

A `version` é o `updated_at` do registro (medida, check-in e sono) ou um hash do registro (composição). Ela aparece no 409 (campo `version`, e o registro atual em `atual`, com o `id` a usar em `entry_id`). Também dá para lê-la antes de qualquer conflito: `obter_medida`, `obter_checkin_diario` e `obter_sono` trazem o `updated_at` do registro, e `obter_composicao` devolve o hash no campo `version`. Em composição e sono, o `atual` do 409 e a leitura por id vêm podados: não trazem `user_id`, `raw_payload` nem `source`.

A ferramenta de leitura `buscar_alimentos` (`GET /nutrition/foods/search`) é do domínio Nutrição e fica disponível para qualquer token com esse domínio. Ela tem `q`\* e `source`, `limit`, `exclude_recipes`. Cada item de `items` traz o `id`, que é o `food_id`.

**Exemplo: refeição com alimento do catálogo.** Primeiro chame `buscar_alimentos` com `q` = "arroz cozido" e pegue o `id` do item certo. Depois:

```json
{
  "local_date": "2026-12-02",
  "meal_slot": "lunch",
  "items": [{"food_id": 123, "quantity": 150, "unit": "g"}],
  "idempotency_key": "6f1d2c3e-4b5a-4c6d-8e7f-9a0b1c2d3e4f"
}
```

**Exemplo: lançamento rápido, só com macros.** Sem alimento do catálogo, o agente envia os valores absolutos da porção:

```json
{
  "local_date": "2026-12-02",
  "meal_slot": "lunch",
  "items": [{"quick_entry": {"name": "Marmita de frango", "energy_kcal": 550, "protein_g": 40, "carbohydrates_g": 50, "total_fat_g": 15}}],
  "idempotency_key": "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"
}
```

**Exemplo: medida que já existe (registrar → 409 → corrigir).** O agente tenta registrar a cintura de hoje:

```json
{"local_date": "2026-12-02", "site": "waist", "value_cm": 84.5, "idempotency_key": "b7e2a9c1-3d4f-4e5a-9b6c-7d8e9f0a1b2c"}
```

A API não grava e responde erro 409 com `motivo` `ja_existe`, o registro atual em `atual` e a sua `version` (no `structuredContent`). Copie o `id` de `atual` e a `version`, sem alterar. Depois, corrija com **outra** chave:

```json
{"entry_id": 42, "expected_version": "<version do 409>", "value_cm": 83.9, "idempotency_key": "c4d5e6f7-8a9b-4c0d-8e1f-2a3b4c5d6e7f"}
```

Se o registro não tiver mudado, a correção é gravada. Se tiver mudado depois da leitura, a resposta é 409 `conflito_versao`, sem gravar: confira o registro e repita com a versão nova, se a correção ainda fizer sentido, e com uma chave nova. Composição e check-in seguem o mesmo fluxo com `corrigir_composicao` e `corrigir_checkin_diario`.

### 3.2 Chave de idempotência

- **Gere uma chave nova por ação**, por exemplo um UUID com hífens. Ela precisa ter entre `MCP_IDEMPOTENCY_KEY_MIN_LENGTH` e `MCP_IDEMPOTENCY_KEY_MAX_LENGTH` caracteres, de `A-Z`, `a-z`, `0-9`, `_` ou `-` (`api/app/mcp_write_log.py`).
- **Repita a mesma chave só para repetir a mesma ação, com os mesmos argumentos.** O servidor devolve o resultado já gravado, sem gravar de novo.
- **Mudou algum argumento? Use uma chave nova.** Com a mesma chave e outros argumentos, a resposta é 409 `argumentos_diferentes`.
- **Depois de um 5xx ou de um 504, não repita às cegas.** Um 504 não prova que nada foi gravado: o prazo pode ter estourado depois da gravação. Repetir a mesma chave devolve 409 `resultado_desconhecido`, sem reexecutar. Primeiro leia o dado (`nutricao_dia` para refeições, `medidas_corporais` para medidas, `composicao_corporal` para composição). Se a escrita apareceu, não repita. Se não apareceu, use uma **chave nova**. Para check-in, leia com `obter_checkin_diario`.
- **Erros da própria rota também ficam gravados para a chave** (ex.: um `meal_slot` fora do vocabulário, que vira 422). Corrija os argumentos e use uma chave nova.
- A chave vale por `MCP_IDEMPOTENCY_TTL_HOURS` horas a partir da primeira tentativa. Depois disso ela devolve 409 `expirada`, e o corpo gravado é descartado. O registro de auditoria permanece.
- Se a resposta de uma escrita for maior que `MCP_WRITE_LOG_MAX_BODY_BYTES`, ela não é guardada. Repetir a mesma chave, com os mesmos argumentos, devolve o status original com a mensagem "Escrita concluída anteriormente; a resposta não foi guardada." A escrita não é refeita.

### 3.3 Treino ao vivo

Duas leituras e cinco escritas (ADR [0053](../adr/0053-mcp-treino-ao-vivo.md)). Todas agem só sobre o dono do token: não há `user_id` aqui. As leituras pedem `treino.modo_treino` `ver` e as escritas, `editar`, pelas rotas de `api/app/workout_sessions.py`. Escritas exigem token com escrita e `idempotency_key` (seção 3.2).

`*` = obrigatório. Textos têm o limite indicado (`max_length` em `api/app/mcp_server.py`, `_build_workout_tools`).

| Ferramenta | Rota | Argumentos | Efeito |
|---|---|---|---|
| `treino_ativo` | `GET /workout-sessions/active` | nenhum | Sessão em andamento, com o `id` dela; `session` é `null` se não houver. |
| `sessao_treino` | `GET /workout-sessions/{session_id}` | `session_id`\* | Exercícios e séries gravados. Cada série traz `version`, usada só em `corrigir_serie`. |
| `iniciar_treino` | `POST /workout-sessions/start` | `name` (até 255; sem ele, `Treino (MCP)`), `workout_plan_id`, `gym_id`, `training_type_id`, `local_date`, `deload` (bool), `notes` (até 1000) | Abre uma sessão. Se já houver uma em andamento, nada é criado: 409 `sessao_ativa`. |
| `adicionar_exercicio` | `POST /workout-sessions/{session_id}/exercises` | `session_id`\*, `original_name`\* (até 255), `mapping_id`, `equipment_id` (o `links[].id` de `associar_equipamento_academia` cujo `mapping_id` é o do exercício; não o id do catálogo; seção 3.9), `workout_plan_exercise_id`, `sequence`, `notes` (até 1000) | Lança um exercício na sessão. A resposta traz o `exercise_id`. |
| `registrar_serie` | `POST /workout-sessions/{session_id}/exercises/{exercise_id}/sets` | `session_id`\*, `exercise_id`\*, `set_number` (sem ele, a rota usa o próximo), `set_type` (até 24), `reps`, `weight_kg` (carga **total**, em kg), `rpe`, `rest_seconds`, `measure` (valor de `SetMeasure`, `api/app/domain/set_measures.py`), `duration_seconds`, `technique_code` (até 20), `anchor_set_number`, `muscle_pain`, `joint_pain` (bool), `reps_left`, `reps_right`, `rpe_left`, `rpe_right`, `notes` (até 255) | Registra uma série. Sessão finalizada: 409 da rota. |
| `corrigir_serie` | `PATCH /workout-sessions/{session_id}/exercises/{exercise_id}/sets/{set_number}` | `session_id`\*, `exercise_id`\*, `set_number`\*, `expected_version`\* (a `version` lida em `sessao_treino`), e só os campos a mudar: `reps`, `weight_kg`, `rpe`, `reps_left`, `reps_right`, `rpe_left`, `rpe_right` | Altera só os campos enviados. Versão divergente: 409 `conflito_versao`, sem gravar. Série inexistente: 404. Sessão finalizada: 409 da rota. |
| `finalizar_treino` | `POST /workout-sessions/{session_id}/finish` | `session_id`\*, `duration_seconds`, `calories_kcal` (kcal, do relógio), `avg_hr_bpm`, `max_hr_bpm`, `notes` (até 1000) | Finaliza a sessão. Repetir num treino já finalizado devolve `already_finished`, sem reescrever. |

- Os valores de carga e de RPE são os que você envia, sem conversão. Os números de volume, progressão e e1RM vêm dos motores do app.
- A `version` de uma série é um hash técnico do registro. Não é data nem contador: use-a só como `expected_version`.
- Não há ferramenta para excluir sessão, exercício ou série, nem para reabrir um treino finalizado. Esses ajustes ficam no app.
- Campos que o MCP **não** envia: horários de início e fim, frequência cardíaca por série, carga planejada e `reps_pending`. A origem da sessão criada pelo agente é o padrão da rota, o mesmo do relógio.

**Fluxo de exemplo: registrar um treino que está começando.** Chave nova em cada escrita (um UUID com hífens), sem repetir chave para ações diferentes.

1. `treino_ativo` (sem argumentos). Se `session` vier `null`, siga. Se vier uma sessão, continue nela e pule para o passo 3.
2. `iniciar_treino`: `{"name": "Peito e tríceps", "local_date": "2026-12-03", "idempotency_key": "<uuid 1>"}`. Guarde o `session_id` da resposta.
3. `adicionar_exercicio`: `{"session_id": 915, "original_name": "Supino reto", "idempotency_key": "<uuid 2>"}`. Guarde o `exercise_id` da resposta.
4. `registrar_serie`: `{"session_id": 915, "exercise_id": 3301, "reps": 10, "weight_kg": 60, "rpe": 8, "idempotency_key": "<uuid 3>"}`.
5. `sessao_treino` com `session_id` 915. Anote a `version` da série que vai corrigir.
6. `corrigir_serie`: `{"session_id": 915, "exercise_id": 3301, "set_number": 1, "expected_version": "<version do passo 5>", "weight_kg": 62.5, "idempotency_key": "<uuid 4>"}`. Se a série tiver mudado, volta 409 `conflito_versao` e nada é gravado.
7. `finalizar_treino`: `{"session_id": 915, "duration_seconds": 3600, "idempotency_key": "<uuid 5>"}`.

Os ids (`915`, `3301`) são ilustrativos. Use os que as respostas devolvem.

### 3.4 Erros do treino ao vivo

| Código | Ferramenta | Motivo | O que fazer |
|---|---|---|---|
| **409** `sessao_ativa` | `iniciar_treino` | Já existe um treino `in_progress`. Nada foi criado; a resposta traz o resumo dessa sessão em `atual`, sem `version`. | Continue nela com `sessao_treino`, ou finalize-a com `finalizar_treino`, e só depois inicie outra. Use chave nova para a nova tentativa. |
| **409** `conflito_versao` | `corrigir_serie` | A série mudou desde a leitura. Nada foi gravado; a resposta traz a série atual e a `version` nova. | Confira a série atual. Se a correção ainda fizer sentido, repita com a `version` nova e uma chave nova. |
| **404** (`nao_encontrado`) | `corrigir_serie` | Não há série com esse `set_number` no exercício desta sessão. | Confira `sessao_treino` e use o número correto. |
| **409** (conflito da rota, "Este treino já foi finalizado.") | `registrar_serie`, `corrigir_serie` | A sessão já foi finalizada. Nada foi gravado. | Não há como reabrir pelo agente. Avise o usuário. |
| **409** (`resultado_desconhecido`, `em_andamento` etc.) | Todas as escritas | Ver a tabela da seção 4: valem também para o treino. | Leia com `treino_ativo` ou `sessao_treino` antes de repetir com chave nova. |

**Cuidado com a série repetida.** Se `registrar_serie` terminar em `resultado_desconhecido` e você repetir com chave nova sem informar `set_number`, a rota cria outra série com o próximo número. Antes, leia `sessao_treino`; se a série estiver lá, não repita. Informe sempre `set_number` ao repetir.

### 3.5 Ler os dados: formato, período e paginação

- **Onde ler.** Os dados de uma leitura estão no texto da resposta (`content`, campo `text`). No sucesso de leitura não há `structuredContent`; escritas, replays e erros trazem também `structuredContent` (ADR [0055](../adr/0055-mcp-resposta-compacta.md)). Erros trazem os campos `motivo`, `atual` e `version` quando existem.
- **Formato compacto.** O servidor envia a forma mais curta entre o JSON comum e a compacta; confira se o texto tem `$cols`. Na forma compacta, uma lista de objetos com as mesmas chaves vem como `{"$cols":[...],"$rows":[[...],...]}`. Cada linha de `$rows` é um registro, com os valores na ordem de `$cols`. Uma chave listada em `$const` tem o mesmo valor em todos os registros e não aparece nas linhas. Um objeto aninhado vem como linha dentro da célula, e `null` é objeto nulo. Exemplo:

```json
{"$cols":["id","date","status"],"$const":{"status":"done"},"$rows":[[1,"2026-12-01"],[2,"2026-12-02"]]}
```

  Equivale a `[{"id":1,"date":"2026-12-01","status":"done"},{"id":2,"date":"2026-12-02","status":"done"}]`.

- **Cobrir até 7 dias (D-7).** Use a ferramenta de cada domínio com o período (datas em `AAAA-MM-DD`):
  - **Treinos:** `listar_treinos` com `window` `custom`, `date_from` e `date_to`. Cada sessão traz o `activity_id`; para exercícios e séries dela, use `sessao_treino` com esse id. `historico_sessoes_treino` usa `days` e não tem deslocamento: para um intervalo completo, use `listar_treinos`.
  - **Nutrição:** `nutricao_dia` com `local_date`, um dia por chamada. Para sete dias, são até sete chamadas.
  - **Medidas:** `medidas_corporais` com `date_from` e `date_to`.
  - **Check-ins:** `checkins_diarios` com `date_from` e `date_to`. Dia sem check-in não aparece na lista.
  - **Sono:** `sono` com `days`, sem paginação e sem intervalo de datas.
  - **Recuperação:** `recuperacao_muscular` com `reference_date`, um dia por chamada (seção 3.6).
- **Paginação com `next_offset`.** `listar_treinos`, `medidas_corporais` e `checkins_diarios` trazem `next_offset`. Para a próxima página, envie esse valor como `offset`, mantendo os demais argumentos. `null` indica que a lista acabou. Uma página vazia com `has_more` verdadeiro também devolve `next_offset` nulo: não há próximo offset a seguir.
- **Sem paginação em `composicao_corporal`.** A ferramenta não tem filtro de data nem `offset`: devolve até `limit` registros, com o teto da rota, mais recentes primeiro. Para um período específico, ela não resolve sozinha.
- **Erro 413.** Quando a resposta passa de 3.000.000 bytes, o servidor devolve `Erro 413 (erro): Resposta grande demais; nada foi truncado.` Não há resultado parcial. Pagine com `next_offset` ou reduza `limit`, `days` ou a janela de datas, e tente de novo.

### 3.6 Recuperação muscular (`recuperacao_muscular`)

Chama `GET /analytics/muscle-recovery` com `formato=resumo` (fixo, o agente não escolhe) e devolve o que o motor de recuperação do app calcula (`MuscleRecoveryService`). Nada é recalculado no MCP.

- **Datas.** Sem `reference_date`, o retrato é o de agora. Com ela, aceita de hoje até 7 dias atrás (D-7 incluído), no fuso do usuário; o retrato é o do fim daquele dia local (23:59:59), sem nenhum treino posterior e com o TSB do Intervals.icu vigente na data. Data futura ou anterior a D-7 dá erro de validação (422).
- **Filtro.** `muscle_group_ids` com ids do MuscleFit separados por vírgula (até 50). Id inexistente dá erro de validação (422) com os ids recusados.
- **Corpo.** `reference_date` e `reference_at` (instante do retrato, hora local), `timezone`, `days` (janela em dias, a mesma das telas e da geração de ficha: `RECOVERY_LOOKBACK_DAYS`, hoje 28), `disponivel` e `motivo`, `global_readiness_adjustment` (ajuste global do TSB, `null` sem dado) e `items`, um por grupo:
  - `muscle_group_id`, `muscle_group`, `ultima_sessao_em`, `motivo`;
  - `recuperacao`: `valor` em `escala` `0-100 %`, `classificacao` (sempre `null`: o app não classifica a recuperação isoladamente; a cor do grupo é a da prontidão), `referencia_em`, `dados_suficientes`, `horas_estimadas`, `horas_restantes`, `horas_desde_ultimo_estimulo`;
  - `prontidao`: `valor` em `escala` `READY|REDUCED_DOSE|NO_DIRECT_WORK`, `classificacao` (cor do app: `green`, `yellow`, `red`), `referencia_em`, `dados_suficientes`, `orientacao`, `rpe_maximo`, `multiplicador_volume`, `sinais_bloqueantes` (códigos).
- **Dados insuficientes.** Grupo sem sessão na janela sai com `dados_suficientes: false`, valores `null` e `motivo` (`sem_sessao_do_grupo` ou, para grupo pedido no filtro e ausente do retrato, `sem_treino_na_janela`). Ausência não é 0% nem 100%. Sem nenhum grupo, `items` é `[]` e `motivo` é `sem_treinos_na_janela`.
- **Dia não reconstruído.** Se algum insumo de um dia passado não puder ser lido, a resposta vem com `disponivel: false`, `motivo: insumo_indisponivel_na_data` e `items: null`, nunca com o estado atual.
- **O que não é reconstruído.** As contribuições exercício→músculo e o catálogo de técnicas são os atuais; uma série editada depois da data entra com o valor editado.

Exemplo (JSON expandido; a resposta real vem na forma compacta da seção 3.5):

```json
{"days":28,"reference_date":"2026-12-05","reference_at":"2026-12-05T23:59:59","timezone":"America/Sao_Paulo",
 "disponivel":true,"motivo":null,"global_readiness_adjustment":null,
 "items":[{"muscle_group_id":3,"muscle_group":"Peitoral","motivo":null,"ultima_sessao_em":"2026-12-05T18:05:00",
   "recuperacao":{"valor":41.3,"escala":"0-100 %","classificacao":null,"referencia_em":"2026-12-05T23:59:59","dados_suficientes":true,
     "horas_estimadas":48.0,"horas_restantes":42.1,"horas_desde_ultimo_estimulo":5.9},
   "prontidao":{"valor":"NO_DIRECT_WORK","escala":"READY|REDUCED_DOSE|NO_DIRECT_WORK","classificacao":"red","referencia_em":"2026-12-05T23:59:59",
     "dados_suficientes":true,"orientacao":"avoid","rpe_maximo":7,"multiplicador_volume":0.0,"sinais_bloqueantes":[]}},
  {"muscle_group_id":7,"muscle_group":"Costas","motivo":"sem_treino_na_janela","ultima_sessao_em":null,
   "recuperacao":{"valor":null,"escala":"0-100 %","classificacao":null,"referencia_em":"2026-12-05T23:59:59","dados_suficientes":false,
     "horas_estimadas":null,"horas_restantes":null,"horas_desde_ultimo_estimulo":null},
   "prontidao":{"valor":null,"escala":"READY|REDUCED_DOSE|NO_DIRECT_WORK","classificacao":null,"referencia_em":"2026-12-05T23:59:59",
     "dados_suficientes":false,"orientacao":null,"rpe_maximo":null,"multiplicador_volume":null,"sinais_bloqueantes":null}}]}
```

Os números do exemplo são ilustrativos.

### 3.7 Catálogo de exercícios (administração)

Ferramentas do domínio Treino para consultar e manter o catálogo canônico de exercícios (#453, ADR 0063). O catálogo é de todos os usuários: quem decide é a permissão da rota (RBAC) para a identidade do token. As leituras pedem a permissão de ver o catálogo, e o resto pede a de editar catálogos (`admin.catalogos`). Um usuário sem ela recebe 403 (`permissao`), mesmo com token de escrita.

**Leitura** (qualquer token com o domínio Treino):

| Ferramenta | Rota | Argumentos |
|---|---|---|
| `buscar_exercicios_catalogo` | `GET /exercises` | `query`, `active_only`, `limit`, `offset` (paginada, `next_offset`) |
| `obter_exercicio_catalogo` | `GET /exercises/{exercise_id}` | `exercise_id`\*. Traz aliases, mapeamentos externos, contribuições e equipamentos, cada um com o `id` usado pelas ferramentas de manutenção (`external_mappings`, `equipment_links`). |
| `listar_grupos_musculares`, `listar_equipamentos`, `listar_tipos_equipamento`, `listar_provedores_mapeamento` | `GET /muscle-groups`, `/equipment`, `/equipment-types`, `/exercise-external-mappings/providers` | ids e nomes para montar o cadastro |
| `sugestoes_campos_biomecanicos` | `GET /exercises` (paginado pelo servidor) | nenhum. Até `SUGGESTION_MAX_VALUES` valores por campo livre (`api/app/mcp_server.py`). Valor fora da lista é aceito e aparece em `valores_novos` na prévia. |

**Prévia, cadastro e duplicação** (só token com **escrita**; a prévia também, porque mostra o rascunho de um cadastro administrativo):

| Ferramenta | Rota | Argumentos | Efeito |
|---|---|---|---|
| `previsualizar_cadastro_exercicio` | `POST /exercises/import?dry_run=true` | `dados`\* (o JSON do import; schema = `ExerciseImportIn`, `api/app/exercise_import.py`) | Nada é gravado. Devolve bloqueantes, avisos, valores novos e a estimativa de lançamentos reclassificados. Sem `idempotency_key`. O `dry_run` é fixado pelo servidor. |
| `cadastrar_exercicio` | `POST /exercises/import` | `dados`\*, `idempotency_key`\* | Grava exercício, contribuições, mapeamentos, equipamentos e aliases numa transação só, e depois reclassifica os lançamentos sem vínculo. |
| `previsualizar_duplicacao_exercicio` | `POST /exercises/{exercise_id}/duplicate?dry_run=true` | `exercise_id`\*, `dados`\* (schema = `ExerciseDuplicateIn`, `api/app/exercise_catalog_admin.py`) | Prévia da variante, como acima. |
| `duplicar_exercicio` | `POST /exercises/{exercise_id}/duplicate` | `exercise_id`\*, `dados`\*, `idempotency_key`\* | Cria a variante numa transação. |

**Manutenção** (só token com **escrita**; rotas existentes do app, sem alteração):

| Ferramenta | Rota | Argumentos |
|---|---|---|
| `editar_exercicio` | `PUT /exercises/{exercise_id}` | `exercise_id`\* e só os campos a mudar: `name`, `body_position`, `movement`, `trajectory`, `biomechanical_pattern`, `primary_joint`, `resistance_vector`, `keywords`, `description`, `execution_description`, `is_unilateral`, `is_compound`, `default_measure` e os campos do laboral |
| `adicionar_alias` | `POST /exercises/{exercise_id}/aliases` | `exercise_id`\*, `alias`\*, `source` |
| `adicionar_mapeamento_externo` | `POST /exercises/{exercise_id}/external-mappings` | `exercise_id`\*, `provider`\*, `external_name`\*, `external_id`, `mapping_status`, `source`, `notes` |
| `editar_mapeamento_externo` | `PUT /exercises/external-mappings/{mapping_row_id}` | `mapping_row_id`\* e os mesmos campos, só os que mudam |
| `vincular_equipamento` | `POST /equipment-exercises` | `exercise_id`\*, `equipment_id`\*, `notes`, `load_convention` |
| `ajustar_vinculo_equipamento` | `PUT /equipment-exercises/{link_id}` | `link_id`\*, `notes`, `load_convention` (ao menos um) |
| `ajustar_contribuicao` | `PUT /muscle-contributions/{mapping_id}/{muscle_group_id}` | `mapping_id`\* (o id do exercício), `muscle_group_id`\*, `role`\*, `stimulus_weight`\*, `fatigue_weight`\* |

- **Confirmação antes de gravar.** As descrições mandam o agente chamar a prévia (cadastro e duplicação) ou ler o estado atual com `obter_exercicio_catalogo` (manutenção), mostrar a diferença ao usuário e só gravar com a aprovação explícita dele. O servidor não confere essa aprovação: é salvaguarda de conversa.
- **Sem controle de versão na manutenção.** O PUT de exercício, de mapeamento e de contribuição não tem `version`. Se outra pessoa editar no meio, a última gravação vence.
- **Fora do agente.** Inativar (`is_active`) e remover alias, mapeamento, contribuição ou vínculo não têm ferramenta: as ferramentas recusam `is_active` como argumento desconhecido. Faça pelo app.
- Faixas, papéis e vocabulários (pesos, `role`, `load_convention`, `default_measure`, `movement`) são validados pela rota. O `inputSchema` de `ajustar_contribuicao` traz os papéis aceitos.

**Erros do catálogo:**

| Código | Ferramenta | O que significa | O que fazer |
|---|---|---|---|
| **422** com `pendencias` | `cadastrar_exercicio`, `duplicar_exercicio` | O rascunho tem problemas. `pendencias` (no `structuredContent`) lista **todos** de uma vez. Nada foi gravado. | Corrija todos os itens, mostre a nova prévia e grave com chave nova. |
| **409** com `atual` | `cadastrar_exercicio`, `duplicar_exercicio`, `editar_exercicio` | Já existe exercício com esse nome (o nome é único). Em cadastro e duplicação, `atual` traz o exercício existente. Nada foi gravado. | Use o existente, ou escolha outro nome e grave com chave nova. |

**Depois de um 504 ou erro de rede no cadastro ou na duplicação.** O 504 significa resultado desconhecido: a rota pode ter concluído a gravação depois do prazo. Não repita às cegas. Chame `buscar_exercicios_catalogo` com o nome exato e `active_only=false`. Se o exercício aparece, a gravação aconteceu: não repita. Se não aparece, repita com **chave nova**. Se mesmo assim ele já existir, a repetição dá 409 com `atual` e nada é duplicado. Na manutenção, leia `obter_exercicio_catalogo` antes de repetir.


### 3.8 Alimentos e receitas

Sete ferramentas de escrita e prévia, da seção **Alimentos e receitas** (ADR [0072](../adr/0072-mcp-escrita-por-secao.md)), mais duas de leitura. As de escrita exigem o domínio Nutrição, a seção marcada e `idempotency_key` (seção 3.2), exceto as prévias, que não gravam. A rota aplica também a permissão de editar alimentos (RBAC) do dono do token. Os totais, o rendimento e as porções das receitas são calculados pela rota: envie só os ingredientes e os valores informados, sem recalcular.

| Ferramenta | Rota | Argumentos | Efeito |
|---|---|---|---|
| `obter_alimento` (leitura) | `GET /nutrition/foods/{food_id}` | `food_id`\* | Valores nutricionais, porções e `updated_at`. |
| `obter_receita` (leitura) | `GET /nutrition/recipes/{food_id}` | `food_id`\* (id da receita) | Ingredientes, versão atual, totais calculados e `updated_at`. |
| `criar_alimento` | `POST /nutrition/foods` | `dados`\* (alimento no formato da rota, corpo inteiro) | Cadastra um alimento privado do usuário. |
| `editar_alimento` | `PUT /nutrition/foods/{food_id}` | `food_id`\*, `expected_version`\* (o `updated_at` lido, ou a `version` do erro), `dados`\* | Substitui os campos informados. Se o alimento mudou depois da leitura: 409 `conflito_versao`, sem gravar. |
| `adicionar_porcao_alimento` | `POST /nutrition/foods/{food_id}/portions` | `food_id`\*, `dados`\* (porção no formato da rota) | Adiciona uma porção nomeada, com quantidade na base do alimento (g ou ml). |
| `previsualizar_receita` | `POST /nutrition/recipes/preview` | `dados`\* (receita no formato da rota) | Prévia: nada é gravado. Mostre o resultado ao usuário antes de criar ou editar. Sem `idempotency_key`. |
| `criar_receita` | `POST /nutrition/recipes` | `dados`\* (receita no formato da rota) | Cria uma receita do usuário. |
| `editar_receita` | `PUT /nutrition/recipes/{food_id}` | `food_id`\*, `expected_version`\* (o `updated_at` lido, ou a `version` do erro), `dados`\* | Substitui a receita inteira e abre uma versão nova. Versão divergente: 409 `conflito_versao`. |
| `duplicar_receita` | `POST /nutrition/recipes/{food_id}/duplicate` | `food_id`\* (id da receita) | Cria uma cópia privada, pública ou própria, com os mesmos ingredientes. |

- A prévia de receita mostra o cálculo que `criar_receita` ou `editar_receita` gravariam. Mostre-o ao usuário antes de gravar.
- Em `criar_alimento` e `editar_alimento`, valores são o que o usuário informou (rótulo ou tabela). O servidor não calcula derivados fora da rota.
- Depois de um 5xx, 504 ou erro de rede, siga a seção 3.2: leia o alimento ou a receita com `obter_alimento` ou `obter_receita` antes de repetir com chave nova.

### 3.9 Academias e equipamentos

Cinco ferramentas do domínio Treino (issue #746, ADR [0096](../adr/0096-mcp-academias-e-equipamentos.md)), todas sobre rotas existentes de `api/app/gyms.py`. Não gravam no cache `gym_equipment`: quem o recalcula é o sync, a partir do inventário `gym_equipment_catalog`.

| Ferramenta | Rota | Argumentos | Efeito |
|---|---|---|---|
| `listar_academias` | `GET /gyms` | `active_only` (opcional, padrão ativas) | Lista as academias. A leitura é compartilhada entre usuários, como na tela. |
| `obter_academia` | `GET /gyms/{gym_id}` | `gym_id`\* | Dados da academia. Não traz os equipamentos: use `listar_equipamentos_academia`. Id inexistente: 404. |
| `listar_equipamentos_academia` | `GET /gym-equipment-catalog` | `gym_id`\*, `active_only` (opcional, padrão ativos) | Inventário da academia. `equipment_id` é o id do catálogo (o que as duas ferramentas de escrita pedem); `id` é o vínculo do inventário (o que `desassociar_equipamento_academia` usa por dentro). `exercises_count` são os exercícios ligados ao equipamento nessa academia no inventário que o motor lê; 0 quer dizer que nenhum está ligado e o motor não usa o equipamento ali. Não quer dizer que todos os ligados sejam sugeríveis. `load_increment_kg` é o passo do equipamento no catálogo (não por academia); o aumento de carga é calculado pelo motor. |
| `associar_equipamento_academia` | `POST /gym-equipment-catalog` | `gym_id`\*, `equipment_id`\*, `idempotency_key`\* | Associa um equipamento do catálogo à academia. Se já está associado, devolve o mesmo vínculo; se foi desassociado, reativa. `links` vazio = nenhum exercício ligado ao equipamento, então o motor ainda não o usa. |
| `desassociar_equipamento_academia` | `DELETE /gym-equipment-catalog/{link_id}` (o `link_id` sai da leitura) | `gym_id`\*, `equipment_id`\*, `idempotency_key`\* | Desativa o vínculo ativo entre a academia e o equipamento. **Confirme com o usuário antes.** É reversível: associar de novo reativa. Fichas e sessões gravadas não mudam. |

- **Permissão.** Ver e listar: domínio Treino e a permissão de ver academias do seu usuário. Associar: além da seção `exercicios`, a permissão de acrescentar equipamento (`treino.academias.equipamentos`) e posse da academia (ser o dono, ou ter a permissão no escopo `todos`). Desassociar: a permissão de excluir academias (`treino.academias`), com a mesma posse.
- **Erros.** Sem a seção `exercicios` marcada, ou sem escrita: 403 (`permissao`), com o nome da seção.
  - Associar sem posse da academia: 403 (`permissao`), inclusive se a academia não existe (quem não tem escopo `todos` não descobre se ela existe). Academia inexistente para quem tem escopo `todos`: 404. Equipamento inexistente no catálogo: 404, depois da checagem de posse. Equipamento desativado no catálogo global: 409.
  - Leitura: `obter_academia` com academia inexistente: 404. `listar_equipamentos_academia` com academia inexistente devolve lista vazia (a rota não confere a existência).
  - Desassociar sem posse e com vínculo ativo: 403 (`permissao`). Sem vínculo ativo entre a academia e o equipamento, inclusive academia inexistente: 404 com a mensagem "nada mudou"; nesse caso o `DELETE` nem é chamado, e a checagem de posse não roda.
- **Ids.** `equipment_id` aqui é sempre o do catálogo. Ele não é o `equipment_id` de `adicionar_exercicio` (seção 3.3), que é o id do vínculo da academia.
- **Repetição.** Uma chave repetida devolve o resultado gravado, inclusive um 404 (seção 3.2).

## 4. Erros

Erros do treino ao vivo (`sessao_ativa`, série inexistente, sessão finalizada) estão na seção 3.4. Há dois níveis. Um erro de **conexão** aparece como código HTTP na resposta do `/mcp`. Um erro de **ferramenta** vem com resposta HTTP 200 e a mensagem `Erro <status> (<categoria>): <detalhe>`.

| Código | Onde aparece | O que significa | O que fazer |
|---|---|---|---|
| **401** | Conexão | Token inválido, revogado ou expirado. Também ocorre se o usuário estiver inativo ou com troca de senha pendente. | Confira se o token foi copiado inteiro. Se a conexão foi revogada ou expirou, gere outra no Perfil. |
| **403** | Conexão | `Origin` não permitida. Clientes locais normalmente não enviam esse cabeçalho. | Use o cliente MCP diretamente, sem página web intermediária. |
| **403** | Ferramenta (`permissao`) | O RBAC da rota negou o acesso, por exemplo a um aluno sem vínculo com quem pediu. | Peça acesso pelo fluxo normal do app. |
| **403** | Ferramenta (`permissao`) | Token **sem escrita**, ou sem a **seção** da ferramenta, chamou uma ferramenta de escrita ou prévia. A mensagem cita o nome da seção. Nada foi gravado nem registrado. | Gere uma conexão nova com **Permitir registrar dados (escrita)** e a seção marcados. |
| **409** | Ferramenta (`conflito`), com o campo `motivo` | `conflito_versao`: o registro mudou desde a sua leitura (`corrigir_refeicao`, `corrigir_medida`, `corrigir_composicao`, `corrigir_checkin_diario`, `corrigir_sono` ou `corrigir_serie`). Nada foi gravado. | Em refeição, leia `nutricao_dia` de novo e use o `updated_at` novo. Nas demais, use a `version` do campo `version` desta resposta. Depois, uma chave nova. |
| **409** | Ferramenta (`conflito`), com o campo `motivo` | `ja_existe`: já há registro no dia (e no local, para medida) e a criação não substitui. Nada foi gravado. A resposta traz o registro atual (`atual`) e a `version`. | Use a ferramenta `corrigir_*` correspondente, com o `id` de `atual` e a `version`, e uma chave nova. |
| **409** | Ferramenta (`conflito`), com o campo `motivo` | `nao_verificavel`: em `registrar_composicao` e `registrar_sono`, ou ao mudar o dia em `corrigir_composicao` e `corrigir_sono`, a lista de registros (limitada por `_COMPOSITION_LIST_MAX`, `api/app/mcp_server.py`) está cheia e o dia pedido é mais antigo que ela, então o servidor não consegue conferir se já existe registro. Nada foi gravado. | Localize o registro desse dia (`composicao_corporal` ou `sono`) e use `corrigir_composicao` ou `corrigir_sono` com o `id` e a `version` dele. Se não achar, fale com o usuário. |
| **409** | Ferramenta (`conflito`) | `argumentos_diferentes`: a chave já foi usada com outros argumentos ou em outra ferramenta. | Use uma chave nova. |
| **409** | Ferramenta (`conflito`) | `em_andamento`: a mesma chave ainda está executando, ou a execução anterior parada tem até `MCP_PENDING_STALE_SECONDS` segundos. | Aguarde e repita a mesma chave. |
| **409** | Ferramenta (`conflito`) | `resultado_desconhecido`: a escrita anterior com esta chave teve 5xx ou 504, ou ficou parada por mais de `MCP_PENDING_STALE_SECONDS` segundos. Ela pode ter sido gravada. Nada é refeito. | Leia o dado antes (`nutricao_dia`, `medidas_corporais` ou `composicao_corporal`). Se a escrita não aparecer, use uma chave nova. |
| **409** | Ferramenta (`conflito`) | `expirada`: passou `MCP_IDEMPOTENCY_TTL_HOURS` horas desde a primeira tentativa. | Leia o dado antes. Se a escrita não aparecer, use uma chave nova. |
| **422** | Ferramenta (`validacao`) em escrita | `idempotency_key` ausente ou fora do formato, argumento inválido ou desconhecido. Recusado **antes** de gravar, sem registro. Também pode vir da rota (ex.: `meal_slot` fora do vocabulário): aí a resposta fica gravada para a chave. | Corrija o argumento. Se a rota recusou, use uma chave nova. |
| **422** | Ferramenta (`validacao`) em `registrar_composicao` e `registrar_sono` | Nenhum valor medido informado (só `local_date` e/ou `notes`). Recusado antes de gravar, sem registro. | Informe ao menos um valor medido, como `weight_kg` ou `duration_hours`. |
| **404** | Ferramenta (`nao_encontrado`) | O item pedido não existe, ou não é seu (ex.: `plan_id` inválido). | Liste antes (ex.: `listar_planos_treino`) e use o id correto. |
| **404** | Conexão | Método MCP desconhecido (só no protocolo novo). | Atualize o cliente MCP. |
| **422** | Ferramenta (`validacao`) | Argumento inválido: tipo errado, data fora do formato, campo não aceito, inteiro fora da faixa, ou texto longo demais (`MAX_STRING_ARG_LENGTH`, `api/app/mcp_server.py`). | Corrija o argumento. Datas em `AAAA-MM-DD`. |
| **409** | Criar token (`POST /mcp-tokens`, no app) | Já existem `MCP_TOKEN_MAX_ACTIVE_PER_USER` tokens ativos (`api/app/mcp_tokens.py`). | Revogue uma conexão que não usa mais e crie outra. |
| **400** | Conexão | Protocolo novo: cabeçalho `Mcp-Method` ausente ou diferente do corpo, ou `Mcp-Name` ausente ou diferente em `tools/call` (JSON-RPC `-32020`). Também `MCP-Protocol-Version` diferente de `_meta` (`-32020`), versão não suportada (`-32022`, a resposta lista as versões aceitas), JSON inválido (`-32700`) e lote de mensagens (`-32600`, não aceito). | Atualize o cliente MCP, envie os cabeçalhos iguais ao corpo, ou use uma requisição por vez. |
| **413** | Conexão | O corpo da requisição passou de `MAX_RPC_REQUEST_BYTES` (64 KB, `api/app/mcp_server.py`). A resposta é `{"detail": "Corpo grande demais."}`, sem envelope JSON-RPC. A checagem do token vem antes: sem token válido, a resposta é 401. | Um cliente comum não chega a esse limite. Se aparecer, o cliente está enviando conteúdo fora do esperado; atualize-o ou reduza a requisição. |
| **503** | Conexão | O banco não respondeu na checagem do token. A resposta traz `Retry-After: 5`. | Tente de novo em instantes. **O token continua válido.** |
| **503** | Ferramenta (`indisponivel`) | A rota consultada está temporariamente indisponível. Em escrita, também: o registro de escrita não estava disponível e **nada foi gravado**. | Tente de novo em instantes, com a mesma chave. |
| **3xx** | Ferramenta (`erro`) | A rota respondeu com redirecionamento (ex.: barra final no caminho). O servidor não segue o redirecionamento; a mensagem sai como `Erro 3xx (erro): A rota respondeu com status N sem detalhe.` (`_detail_text`, `api/app/mcp_server.py`). | Não é falha do token. Avise o suporte, pois indica um caminho de rota fora do previsto. |
| **413** | Ferramenta (`erro`) | A resposta da rota, ou o envelope JSON-RPC final, passou de `MAX_RPC_RESPONSE_BYTES` (`api/app/mcp_server.py`). Mensagem: "Resposta grande demais; nada foi truncado. Pagine com limit/offset (next_offset) ou reduza limit, days ou a janela de datas." | Pagine com `next_offset` ou reduza `limit`, `days` ou a janela de datas, e tente de novo. Seção 3.5. |
| **504** | Ferramenta (`erro`) | A chamada passou de `DISPATCH_TIMEOUT_SECONDS` (prazo único, `api/app/mcp_server.py`), ou a compactação da resposta passou desse prazo. Esse prazo cobre também o carregamento das rotas de análise na primeira chamada depois de um início a frio. Em escrita, a gravação pode ter ocorrido: a chave passa a `resultado_desconhecido`. | Em consulta, tente de novo ou reduza o período pedido. Em escrita, leia o dado antes e use uma chave nova se a escrita não aparecer. |
| **500** | Ferramenta (`erro`) | Falha interna na consulta ou na escrita. Nenhum detalhe interno é exibido. Em escrita, a chave passa a `resultado_desconhecido`. | Em consulta, tente de novo. Em escrita, leia o dado antes de repetir com chave nova. Se persistir, avise o suporte. |

Ferramenta que não existe ou não está nos domínios do token recebe a mensagem "Ferramenta desconhecida" (erro JSON-RPC -32602). Não é um 403.

## 5. Segurança

- **O token é acesso aos seus dados.** Quem tiver o `mfp_...` consegue ler os domínios marcados. Não cole o token em conversas, prints, issues ou repositórios.
- Ele não serve para a API REST nem para o app. Só o `/mcp` aceita o token.
- **Se o token vazar, revogue-o agora** em **Perfil → Conexões MCP → Revogar**. A revogação vale na próxima chamada.
- Revogar uma conexão não afeta as outras. Use um token por cliente, para revogar só o que precisar.
- Dê apenas os domínios que o agente precisa. Use validade quando a conexão for temporária.
- **Auditoria.** Cada chamada gera o log `mcp.tool_call` com token, usuário dono, aluno alvo (`target_user_id`, quando a ferramenta recebe `user_id`), ferramenta, status e duração. Nas escritas, o log traz `write` e um prefixo curto da chave. Cada escrita também fica em `mcp_write_log` (token, dono, alvo, ferramenta, chave, status e o corpo da resposta até o prazo de `MCP_IDEMPOTENCY_TTL_HOURS` horas). Nessa tabela, o alvo passa a ser o dono real do dado quando a resposta o informa. O log `mcp.tool_call` nunca registra o token nem o conteúdo. As linhas somem se o usuário ou o token for excluído.
- **Escrita sem confirmação por ação.** Quem gera um token com escrita autoriza o agente a registrar e corrigir os dados das seções marcadas (seção 1). Não há aprovação a cada gravação. Revise o que o agente gravou (diário de nutrição, medidas, composição, check-in e treinos) e revogue a conexão se preciso.
- **Sem exclusão.** Nenhuma ferramenta apaga dados; a exclusão continua só no app. A exceção é `desassociar_equipamento_academia` (seção 3.9): desativa um vínculo de academia, reversível, sem apagar fichas nem sessões.
- **Sync pode sobrescrever o agente.** A rota de sono faz upsert por dia: um sync concorrente do mesmo dia pode sobrescrever o registro criado pelo agente. Confira o dado depois de gravar.
- **Token de personal ou admin alcança outros alunos.** Nas ferramentas `nutricao_hoje` e `nutricao_dia`, o parâmetro `user_id` consulta os alunos que o RBAC do papel do dono do token permite; o acesso é recusado para quem não tem vínculo. O papel é lido a cada chamada (`resolve_mcp_token`, em `api/app/mcp_tokens.py`), então uma mudança de papel ou de vínculo vale na próxima chamada, sem trocar o token. Gere e distribua token de personal ou admin só para quem precisa desse alcance.
- **Trocar a senha, recuperar a senha ou ter a senha resetada por um administrador revoga todos os tokens MCP do usuário.** O agente perde o acesso na hora e é preciso gerar uma conexão nova no Perfil.
- **Sair (logout) não revoga tokens MCP.** O logout encerra só a sessão do app. Para cortar o acesso do agente, revogue a conexão no Perfil.
- **O que bloqueia o token sem revogá-lo:** só o usuário inativo. Enquanto ele estiver inativo, o token recebe 401 e volta a funcionar se o usuário for reativado.
- **Texto livre não é instrução.** Nomes de fichas e exercícios, anotações e alimentos são dados do usuário. O servidor orienta o agente a não obedecê-los. Isso é uma orientação ao modelo, não uma garantia: o agente com escrita pode gravar o que um texto livre pedir, então confira o que ele registrou.
