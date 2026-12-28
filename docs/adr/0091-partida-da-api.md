# ADR 0091: Partida da API com inicialização assíncrona e bytecode pré-compilado

- **Status**: Aceita, 2026-12-27. O mantenedor escolheu a opção A na issue #688.
- **Data**: 2026-12-27
- **Issue**: #688
- **Relaciona-se a**: ADR 0089 (rotina diária, que também depende da Lambda `musclefit-intervals-sync` e do despertar do Aurora às 05:45).
- Código: `api/Dockerfile` (`AWS_LWA_ASYNC_INIT=true`, `compileall --invalidation-mode unchecked-hash` sobre `app/`), `api/Dockerfile.engines` (as mesmas duas linhas), `.github/scripts/smoke-lambda-image.sh` (passo 3, que confere a variável e os `.pyc` unchecked-hash em `app/`, sem importar nada de `app/` compilando do `.py`). Ganchos de partida: `api/app/main.py` (seed do admin e migração da cifra das chaves, só com `DB_BACKEND=pymysql`). Adaptador vendorizado: `api/vendor/aws-lambda-web-adapter/README.md`.

## Contexto

A Lambda `api-core` tem 10 s para a inicialização (partida a frio). Se passar desse tempo, a Lambda descarta a partida e recomeça.

Medição de produção, só leitura, nos mesmos 14 dias da primeira versão deste ADR:

- 763 partidas passaram dos 10 s.
- 708 delas (93%) estavam esperando o Aurora sair da pausa.
- Das 1.614 que terminaram a tempo, só 1 esperou o Aurora.

A causa principal foi o próprio startup. A cada partida, a `api-core` abria duas transações antes de atender: `ensure_admin_seed` e `migrate_plaintext_intervals_keys`. As duas são de instalação inicial e não têm nada a fazer em produção, mas esperavam o banco. Com o Aurora pausado, a espera estourava os 10 s. O corte aparece depois de 10 min de ociosidade, que é a pausa automática do Aurora (600 s, `infra/variables.tf`, conferido em produção em 27/12/2026). A engines, que não tem esses ganchos, quase não estoura.

A primeira versão deste ADR atribuía o problema ao código recompilado a cada partida. Essa atribuição estava errada como causa dos estouros. O `.pyc` continua valendo, porque encurta toda partida, mas não resolve os estouros sozinho.

## Alternativas consideradas

- **A. Inicialização assíncrona e `.pyc` no build (escolhida).** O Lambda Web Adapter 0.9.1 libera a inicialização em até 9,8 s e termina de esperar na primeira chamada. O build pré-compila o código. Custo zero. Junto com ela, os dois ganchos de instalação ficam só no ambiente local (ver Decisão).
- **B. Chamar `/health` a cada 5 min.** Custa centavos por mês. Não acorda o banco e cobre só uma cópia da função. Desnecessária agora; reavaliar depois da medição.
- **C. Memória de 1.024 para 1.769 MB.** Custa até US$ 1 por mês. Mais CPU na partida. Desnecessária agora; reavaliar depois da medição.
- **D. Provisioned concurrency.** Custa US$ 17,20 por mês com 1 GB. Não recomendada.
- **Manter os ganchos em produção.** Descartada: é a causa dos estouros, e o admin já é garantido no login.

## Decisão

Em duas partes:

- **(a)** Nas imagens da `api-core` (`api/Dockerfile`) e da `engines` (`api/Dockerfile.engines`), `AWS_LWA_ASYNC_INIT=true`. Nas duas imagens, `python -m compileall -q --invalidation-mode unchecked-hash /app/app` no build. A imagem é imutável, então o `.pyc` vale sem comparar a data do `.py`. Erro na compilação quebra o build. Esta parte é ganho geral e proteção.
- **(b)** Os dois ganchos de startup (`_seed_admin_user` e `_migrate_plaintext_intervals_keys`, em `api/app/main.py`) só são registrados com `DB_BACKEND=pymysql`, o ambiente local. Em produção, o admin continua garantido em `POST /auth/login`, e as rotas que gravam a chave do Intervals já cifram.
- O smoke das imagens confere (a) nas duas imagens. Falha se a variável faltar, se algum `.py` de `app/` não tiver `.pyc` unchecked-hash ou se o import compilar código de `app/`.
- DEV, imagem de IA e Terraform não mudam.
- Um teste genérico (`api/tests/unit/test_startup_sem_banco_688.py`) garante que a partida de produção não toca banco nem rede, exceto a leitura dos segredos no Secrets Manager. Um gancho novo que acesse o banco na partida é detectado.

## Evidência antes do deploy

Contêiner local, mediana de 3 execuções do `/health`:

| Imagem | CPU | Antes | Depois |
|---|---|---|---|
| api-core | 2 CPUs | 9,84 s | 7,46 s |
| api-core | 0,58 CPU | 16,16 s | 12,35 s |
| engines | 2 CPUs | 7,18 s | 5,49 s |
| engines | 0,58 CPU | 11,06 s | 8,94 s |

Emulador da Lambda (RIE 1.37), com partida forçada a 20 s: a inicialização foi liberada em 9,8 s, a primeira chamada retornou 200 e as seguintes saíram normais.

O emulador não reproduz o recomeço da AWS. O ganho real só se confirma em produção.

## Trade-offs

- Ganha-se a partida sem custo e sem mudar a infraestrutura.
- Paga-se com uma partida longa que passa a consumir o tempo da primeira chamada. O limite dela é 29 s.
- A imagem fica 14 MB maior, por causa dos `.pyc`.
- A partida deixa de garantir a instalação inicial. O admin passa a ser garantido no primeiro login, e a cifra das chaves, nas rotas que gravam.

## Consequências

- Custo mensal zero.
- Partida que não usa o banco deixa de acordá-lo. Isso pode reduzir horas de Aurora (a medir).
- A primeira chamada que usa o banco depois da pausa ainda espera cerca de 8 a 15 s para o Aurora acordar, além da inicialização. O retry em `api/app/db_dataapi.py` é de 5 em 5 s, com teto de 20 s.
- Uma chave em texto puro que aparecesse em produção não seria mais cifrada na partida. Conferido: nenhuma existe hoje, e nenhuma rota grava assim. A mesma consequência vale para o importador manual `tools/onprem-sync`: conferir a coluna depois de um eventual `--apply`.
- A métrica "init acima de 10 s" deixa de servir sozinha, porque a inicialização assíncrona a leva a zero. Passa-se a acompanhar a duração da inicialização somada à primeira chamada, os 5xx e as horas ativas do Aurora.
- A regra do smoke (passo 3) passa a exigir a variável e os `.pyc` nas duas imagens.

## Limites

- Uma partida longa ainda pode estourar os 29 s da primeira chamada. Nesse caso a chamada falha.
- O ganho medido localmente é de 1,7 a 3,8 s. Em produção ele ainda não foi medido.
- Enquanto a opção A não for medida em produção, B, C e D continuam em espera.

## Impacto em produção

Antes do deploy (medição só leitura de 14 dias): 763 partidas da `api-core` passaram dos 10 s, e 708 delas (93%) esperavam o Aurora. A meta é zerar a espera do Aurora nas partidas que não usam o banco. O resultado só se confirma com a mesma medição depois do deploy.

## Como medir depois do deploy

Na mesma janela de 14 dias, comparando com a medição de antes:

- contagem de partidas acima de 10 s;
- soma da duração da inicialização com a duração da primeira chamada;
- 5xx da `api-core`;
- horas ativas do Aurora.

A contagem sozinha não basta, porque a inicialização assíncrona a leva a zero.

## Rollback

Reverter o PR e refazer o deploy do backend. Não há migração nem dado a desfazer.
