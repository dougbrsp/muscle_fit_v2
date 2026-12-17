# ADR 0076: Mistura da base do adaptativo sem âncora na fórmula (`adaptive-v5.1`, issue #547)

- **Status**: Aceita, 2026-12-17. Código na branch da #547 (worktree `C:\muscle_fit-wt\v5-547`), ainda sem merge. Decisão do usuário em 17/12 (#547). Revê a decisão (l) da [ADR 0042](0042-estimador-adaptativo-v3.md) (mistura que persegue a qualidade) e a parte de incerteza da decisão (i) da mesma ADR.
- **Data**: 2026-12-17
- **Issue**: #547
- **Relaciona-se a**: [ADR 0042](0042-estimador-adaptativo-v3.md) (mistura e incerteza originais); [ADR 0043](0043-eventos-de-plano-no-estimador-adaptativo.md) (`adaptive-v4`); [ADR 0044](0044-fases-refeed-e-diet-break.md) (`adaptive-v5`); ADR 0040 (ajuste provisório do mesmo dia; regravação de meta por hash); `docs/motores/FONTES_DA_VERDADE.md` §94, bloco "Lote #547". Código: `api/app/domain/nutrition/adaptive_energy.py`, cabeçalho (linhas 52–59), constantes (linhas 210–217 e 227–230), incerteza em `_advance` (linhas 1071–1080) e mistura em `_advance` (linhas 1097–1113).

## Contexto

Até a `adaptive-v5`, o peso da mistura era a própria qualidade (`confidence`), e a base era `base = média_bootstrap + (adaptativo − média_bootstrap) × mix_weight`, com `mix_weight` perseguindo a qualidade a 0,05 por dia. Efeito: quando a confiança oscilava para baixo, a base deslizava de volta para a fórmula, mesmo com o adaptativo já aprendido. O próprio cabeçalho de `adaptive_energy.py` (linhas 52–59) registra o caso medido em #547: base ancorada no bootstrap, com `mix_weight` de cerca de 1/3 e confiança média.

A incerteza exibida também não reagia a isso: a diferença entre as janelas de 28 e 42 dias não entrava na incerteza, e em suspensão a incerteza guardada ficava parada, então a tela mostrava a mesma precisão com a base voltando à fórmula.

Decisão do usuário (17/12): a fórmula vale só como partida. Depois da primeira evidência suficiente, a base não volta para ela.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Alvo da mistura | Sobe até 1 e não recua: `peso = min(1, anterior + 0,05)` em todo dia com atualização válida depois da evidência | Perseguir a qualidade (até a v5) | A qualidade oscila dia a dia; a base não deve voltar para a fórmula por causa de um dia ruim |
| Início da mistura | 0 até a primeira evidência: dia com atualização válida e `confidence` ≥ `MIX_EVIDENCE_MIN_CONFIDENCE` (= `CONFIDENCE_MEDIUM_FROM`, 0,40) | Sair de 0 no primeiro adaptativo | Abaixo de 0,40 a tela já diz confiança baixa; mover a base com isso seria seguir ruído |
| Suspensão | `mix_weight` parado | Decair para a fórmula | Suspensão não é evidência contra o adaptativo já aprendido |
| Incerteza com as janelas | Quadratura de: EP da inclinação × densidade, EP da média do consumo e diferença entre os observados de 28 e 42 dias | Só o EP da inclinação (v3) | A diferença 28 × 42 mede estabilidade; alarga a incerteza sem mexer na base |
| Incerteza em suspensão | Cresce como `sqrt(última² + idade × 25²)` (`UNCERTAINTY_DRIFT_KCAL_PER_SQRT_DAY`) | Congelar a última incerteza | O gasto real continua andando enquanto o adaptativo fica parado; a incerteza precisa refletir a idade do dado |
| Estado da mistura | Recalculado por replay (sem coluna nova) | Persistir `mix_weight` (migração) | Mantém a decisão (c) da ADR 0042: o estado vem do replay de 90 dias |

## Decisão

- **(a) Partida.** `mix_weight` = 0 até a primeira evidência: dia com atualização válida e `confidence` ≥ `MIX_EVIDENCE_MIN_CONFIDENCE`. Antes disso a base é o bootstrap (a fórmula).
- **(b) Depois da evidência.** `mix_weight` sobe `MIX_WEIGHT_MAX_DAILY_STEP` (0,05) por dia com atualização válida, até 1, e nunca recua. Em suspensão fica parado. O bloqueio do P3 da v4 (degrau de patamar sem EP, com menos de `SLOPE_SE_MIN_READINGS` pesagens no segmento) continua valendo.
- **(c) Confiança.** `confidence` segue sendo a qualidade para exibição, `confidence_level` e bloqueio; não move o peso.
- **(d) Incerteza.** Com atualização válida: `observado_uncertainty_base = sqrt(EP_inclinação_kcal² + EP_consumo² + (observado_28 − observado_42)²)`, quando os dois observados existem. Em suspensão: `sqrt(base² + idade × UNCERTAINTY_DRIFT_KCAL_PER_SQRT_DAY²)`, com `idade` em dias desde a última atualização válida. A última incerteza válida fica em `observed_uncertainty_base_kcal`.
- **(e) Constantes (desenho, não calibradas).** `MIX_WEIGHT_MAX_DAILY_STEP` = 0,05; `MIX_EVIDENCE_MIN_CONFIDENCE` = `CONFIDENCE_MEDIUM_FROM` = 0,40; `UNCERTAINTY_DRIFT_KCAL_PER_SQRT_DAY` = 25 (default de desenho; o comentário do código dá a ordem de grandeza: 25 × √14 ≈ 95 kcal).
- **(f) Versão.** `ALGORITHM_VERSION = "adaptive-v5.1"`. A EMA do peso e o restante da v5 (exclusão de pesagens de fase, eventos da v4, janelas, qualidade) não mudam. `ENGINE_VERSION` não muda.

## Trade-offs

- **Ganha.** A base não volta para a fórmula por oscilação de confiança. A incerteza mostra quando o adaptativo está velho ou quando as janelas discordam.
- **Paga.** A base fica presa ao adaptativo já aprendido, inclusive quando ele está enviesado. Exemplo do replay sintético (cenário 6b, degrau persistente de +2 kg, real 2600): a base caiu de 2289 para 2268, 21 kcal mais perto do observado (2152) e 21 kcal mais longe do real.
- **Paga.** O cenário 8 (lacuna de 8 dias com consumo recente) sobe de 2207 para 2560. Antes a base ficava perto do bootstrap (cerca de 2160 nos sintéticos); agora ela segue o adaptativo (observado 2554).

## Consequências

**Riscos conhecidos (não resolvidos nesta versão).**
- O termo 28 × 42 entra em toda atualização válida em que os dois observados existem, com confiança alta ou baixa. Em janela estável ele ainda alarga a incerteza exibida.
- A trava "nunca recua" vale só dentro do replay de 90 dias (`REPLAY_HISTORY_DAYS`), porque o estado é recalculado a cada leitura e não é persistido. Um histórico que sai do horizonte recomeça com `mix_weight` = 0.
- Os 25 kcal por raiz de dia não foram calibrados com dados reais de usuário.

**Código e testes.** `adaptive_energy.py` (versão e `_advance`). Testes que fixam a versão e a regra: `api/tests/unit/test_nutrition_adaptive_v5_sem_ancora.py`, `api/tests/unit/test_nutrition_adaptive_energy.py` (inclui `ALGORITHM_VERSION == "adaptive-v5.1"` e `mix_weight` até 1) e `api/tests/unit/test_nutrition_adaptive_v3_replay.py` (`_V3_DOC`, com as bases da v5.1 dos cenários 4, 5, 6b, 8, 6b com evento e 9). Esta ADR não registra execução desses testes nesta entrega.

**Hash e regravação.** `base_kcal` e `estimated_kcal` entram no hash das entradas do dia (ADR 0042, decisão m). Por isso as metas adaptativas não congeladas são regravadas na leitura, como nas versões anteriores (ADRs 0040 e 0042). Metas congeladas não mudam. Sem migração.

**Mapa.** `docs/motores/FONTES_DA_VERDADE.md` §94, bloco "Lote #547" (regra da mistura, incerteza e versão).

**Impacto em produção.** Medido em replay no DEV com dados de produção, só leitura. Um único usuário, sem identificação. Diferença da base, depois − antes (kcal):

| Data | Δ base |
|---|---|
| 01/12 | −92 |
| 05/12 | −186 |
| 10/12 | −145 |
| 15/12 | −45 |
| 17/12 | −38 |

Na mesma medição, o peso da mistura vai a 1 e a incerteza exibida fica cerca de 2,7 vezes maior (17/12).

Leitura: a correção foi maior entre 01 e 10/12, quando a âncora na fórmula pesava mais, e caiu para −45 e −38 kcal em 15 e 17/12. Hoje a diferença é pequena porque o próprio adaptativo já está alto. Os números desta ADR são de um único usuário e servem como ordem de grandeza.

**Leitura de produção em 17/12 (só leitura, sem identificação).** Três planos publicados com o gasto adaptativo (`energy_model_version` = `adaptive-v5`), de um usuário. Vinte metas diárias com a estimativa da v5; só as dos últimos dias, ainda não congeladas (D+2), são regravadas na leitura, cerca de 5. Metas congeladas não mudam. A medição de 28/11 (ADR 0042, §94), que não achou plano com `adaptive_balance`, é de outro momento e não é comparável a esta leitura.

**Resíduo.** A correção não leva a base até a manutenção estimada na issue. O resíduo fica com o aviso de divergência entre janelas, que é a próxima frente da #547, por decisão do usuário. Esta ADR não declara a correção definitiva.

**Relação com a v6.** A v6 foi abandonada por decisão do usuário em 17/12. Não há código da v6 nesta entrega, e esta ADR não a altera. Resumo da varredura que a motivou:
- nenhum ponto da varredura cumpre platô ≤ 14 dias e degrau ±150 em ≤ 21 dias;
- o detector perfeito leva 17 dias no platô;
- pelo GLS, 20 de 40 sementes ficam em ±150 aos 14 dias.

O que a v6 deixa para a próxima frente da v5.1 (nenhum item implementado nesta ADR): janelas 7/14/28/42; aviso de divergência entre janelas com a opção de recalibrar pela janela curta; peso menor para pesagem fora do horário ou após treino.

## Status

Aceita em 2026-12-17. Código na branch da #547, sem merge. Parâmetros de desenho sem calibração. Correção não definitiva: o resíduo fica para o aviso de divergência entre janelas (próxima frente da #547). v6 abandonada em 17/12.
