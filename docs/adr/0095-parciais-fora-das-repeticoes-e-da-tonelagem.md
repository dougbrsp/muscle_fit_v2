# ADR 0095: Parciais fora das repetições totais e da tonelagem

- **Status**: Aceita, 2026-12-30.
- **Data**: 2026-12-30
- **Issues**: #701 (entrega 3)
- **Relaciona-se a**: ADR 0094 (etapas guiadas do rest-pause e das parciais).
- Código: `api/app/set_types.py` (`sql_counts_in_rep_totals`, `counts_in_rep_totals`, `PARTIAL_REPS_CODE`); `api/app/load_conventions.py` (`sql_counts_in_tonnage`, que compõe com o dono); `api/app/services.py` (`compute_exercise_stats`, nos caminhos de sessão, edição e importação); `api/app/workout_sessions.py` (`_refresh_exercise_aggregates`) e `api/app/intelligence/slot_session_comparison.py` (`tonnage_n`); migração `api/db/migrations/152_parciais_fora_dos_totais.py`.

## Contexto

A repetição parcial tem amplitude reduzida. Mesmo assim, somava nas repetições totais e na tonelagem como se fosse completa. A issue pede que as parciais fiquem separadas do total.

## Alternativas consideradas

- Tirar toda técnica dos totais. Recusada: rest-pause e drop set são repetições completas.
- Filtrar só por `set_type`. Recusada: forçadas, negativas e roubadas usam o mesmo `forced_rep`, então o filtro pegaria coisas que devem continuar somando.
- Recalcular o histórico só na leitura. Recusada: o Registro lê o agregado gravado, então a leitura teria de duplicar a regra.

## Decisão

1. A série parcial (`technique_code = 'partial_reps'` que é aplicação da técnica: tipo de aplicação ou âncora preenchida) não soma em repetições totais nem em reps × kg.
2. Rest-pause, drop set, forçadas, negativas e roubadas continuam somando.
3. Dono: `api/app/set_types.py` (`sql_counts_in_rep_totals`, `counts_in_rep_totals`, `PARTIAL_REPS_CODE`). `load_conventions.sql_counts_in_tonnage` compõe com ele.
4. O agregado gravado (`services.compute_exercise_stats`) corta só `reps_total` e `volume_kg`, nos três caminhos de escrita (sessão, edição e importação).
5. O peso médio do mapa de calor divide o volume só pelas séries que entram nele (`tonnage_n`). Antes, o divisor também incluía séries por tempo.

## O que não muda

- Número de séries e equivalente em séries.
- Dose de recuperação, RPE, melhor carga, calorias da força e unidades de trabalho.
- Progressão e recorde.
- `NEAT_SETS_SQL` continua contando as repetições das parciais.
- O relatório em Markdown já somava só séries de trabalho.
- `get_volume_by_split_day` (kg × reps × RPE) continua contando as parciais, por ser dose.
- A versão `tonnage-v1` não sobe: ela só rotula a resposta da API, e nada fica gravado por versão.

## Trade-offs

- Os totais de repetições e de tonelagem ficam menores, em troca de refletirem só repetições completas.
- A regra vive num ponto só, mas a leitura do agregado gravado depende de a migração 152 ter rodado.

## Impacto em produção

Comparação de 68 rotas antes e depois, com cópia dos dados:

- só mudaram repetições, quilos e percentuais derivados;
- a diferença é igual à soma das parciais no banco;
- a mudança fica em cerca de 1% do total;
- nenhum rótulo de volume por grupo mudou;
- listas ordenadas por volume podem trocar a posição de grupos próximos, e um grupo perto do corte pode sair da lista curta enviada à IA; nenhuma decisão de treino usa essa lista;
- o peso médio do mapa de calor também muda em grupos com séries por tempo, que saem do divisor;
- `tonnage_excluded_sets` passa a contar as parciais.

## Histórico

A migração 152 recalcula só `reps_total` e `volume_kg` dos exercícios com parciais. Antes de alterar, ela guarda backup em `data_migration_701_backup`.

Ela roda depois do código novo no ar (promoção com `RUN_DB_MIGRATIONS` desligado; depois `db-migrations.yml`, primeiro `dry-run` e depois `migrate`). Um treino gravado pelo código antigo depois da migração voltaria a somar as parciais, por isso a ordem importa.

## Desfazer

Repetir o deploy anterior. A restauração das duas colunas usa o backup `data_migration_701_backup` (o SQL está no cabeçalho da migração 152) e entra por migração nova, nunca à mão em produção.
