# ADR 0091: Partida da API com inicialização assíncrona e bytecode pré-compilado

- **Status**: Aceita, 2026-12-27. O mantenedor escolheu a opção A na issue #688.
- **Data**: 2026-12-27
- **Issue**: #688
- **Relaciona-se a**: ADR 0089 (rotina diária, que também depende da Lambda `musclefit-intervals-sync` e do despertar do Aurora às 05:45).
- Código: `api/Dockerfile` (`AWS_LWA_ASYNC_INIT=true`, `compileall --invalidation-mode unchecked-hash` sobre `app/`), `api/Dockerfile.engines` (as mesmas duas linhas), `.github/scripts/smoke-lambda-image.sh` (passo 3, que confere a variável e os `.pyc` unchecked-hash em `app/`, sem importar nada de `app/` compilando do `.py`). Adaptador vendorizado: `api/vendor/aws-lambda-web-adapter/README.md`.

## Contexto

A Lambda `api-core` tem 10 s para a inicialização (partida a frio). Medido em produção de 13 a 27/12/2026, só leitura:

- 20.318 chamadas e 2.382 inicializações (uma para cada nove chamadas).
- 1.621 partidas terminaram a tempo, com cerca de 6 s até a resposta (mediana).
- 761 partidas (32%) passaram dos 10 s. A Lambda descarta a partida e recomeça. A primeira chamada ainda leva 11 s (mediana).
- Depois de 30 a 120 min sem uso, 93% das partidas passam do limite. Acima de 2 h, 100%.

A imagem copiava 394 arquivos Python sem `.pyc`. O código era recompilado a cada partida, e isso pesa no tempo de inicialização.

## Alternativas consideradas

- **A. Inicialização assíncrona e `.pyc` no build (escolhida).** O Lambda Web Adapter 0.9.1 libera a inicialização em até 9,8 s e termina de esperar na primeira chamada. O build pré-compila o código. Custo zero.
- **B. Chamar `/health` a cada 5 min.** Custa centavos por mês. Não acorda o banco e cobre só uma cópia da função. Fica em espera.
- **C. Memória de 1.024 para 1.769 MB.** Custa até US$ 1 por mês. Mais CPU na partida. Fica em espera.
- **D. Provisioned concurrency.** Custa US$ 17,20 por mês com 1 GB. Não recomendada.
- **Manter como está.** O Aurora pausa após 30 min sem uso, e acordá-lo soma cerca de 8 s à partida. Mantido.

## Decisão

- Nas imagens da `api-core` (`api/Dockerfile`) e da `engines` (`api/Dockerfile.engines`), `AWS_LWA_ASYNC_INIT=true`.
- Nas duas imagens, `python -m compileall -q --invalidation-mode unchecked-hash /app/app` no build. A imagem é imutável, então o `.pyc` vale sem comparar a data do `.py`. Erro na compilação quebra o build.
- O smoke das imagens confere os dois pontos. Falha se a variável faltar, se algum `.py` de `app/` não tiver `.pyc` unchecked-hash ou se o import compilar código de `app/`.
- DEV, imagem de IA e Terraform não mudam.

## Evidência antes do deploy

Contêiner local, mediana de 3 execuções do `/health`:

| Imagem | CPU | Antes | Depois |
|---|---|---|---|
| api-core | 2 CPUs | 9,84 s | 7,46 s |
| api-core | 0,58 CPU | 16,16 s | 12,35 s |
| engines | — | 7,18 s | 5,49 s |
| engines | — | 11,06 s | 8,94 s |

Emulador da Lambda (RIE 1.37), com partida forçada a 20 s: a inicialização foi liberada em 9,8 s, a primeira chamada retornou 200 e as seguintes saíram normais.

O emulador não reproduz o recomeço da AWS. O ganho real só se confirma em produção.

## Trade-offs

- Ganha-se a partida sem custo e sem mudar a infraestrutura.
- Paga-se com uma partida longa que passa a consumir o tempo da primeira chamada. O limite dela é 29 s.
- A imagem fica 14 MB maior, por causa dos `.pyc`.

## Consequências

- Custo mensal zero.
- A métrica "init acima de 10 s" deixa de servir, porque a partida agora pode passar dos 10 s sem recomeçar. Passa-se a acompanhar a duração da inicialização, a duração da primeira chamada e os 5xx.
- A regra do smoke (passo 3) passa a exigir os dois pontos nas duas imagens.

## Limites

- Uma partida longa ainda pode estourar os 29 s da primeira chamada. Nesse caso a chamada falha.
- O ganho medido localmente é de 1,7 a 3,8 s. Em produção ele ainda não foi medido.
- Enquanto a opção A não for medida em produção, B, C e D continuam em espera.

## Impacto em produção

Medição de 13 a 27/12/2026 (só leitura, api-core): 761 de 2.382 partidas (32%) passaram dos 10 s. Após 30 a 120 min sem uso, 93% passam do limite. A meta da entrega é reduzir essas partidas que recomeçam. O resultado só se confirma com a mesma medição depois do deploy.

## Rollback

Reverter o PR e refazer o deploy do backend. Não há migração nem dado a desfazer.
