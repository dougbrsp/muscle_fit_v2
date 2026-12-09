# ADR 0066: `NA` da TACO vale 0 nos óleos, azeites e sais

- **Status**: Proposta, 2026-12-08.
- **Data**: 2026-12-08
- **Relaciona-se a**: migração `api/db/migrations/137_taco_na_zero_oleos_sais.py`; seed congelado 081 e gerador `api/scripts/gerar_seed_taco.py` (`MARCADOR_NAO_APLICAVEL`); migração 084 e proveniência por campo (M85); motor da receita `api/app/domain/nutrition/recipe.py`; dono `api/app/domain/nutrition/catalog.py`; `docs/motores/FONTES_DA_VERDADE.md` (linha "Catálogo de alimentos"); `docs/nutricao/fontes/README.md`.

## Contexto

O seed da TACO 4ª ed. (081) grava NULL nas células `NA` ("não aplicável"). No app, NULL quer dizer "não informado", diferente de 0. O motor da receita não calcula o valor por 100 g de um campo que algum ingrediente não informa. Esse desenho está certo e não muda.

Com isso, a receita 724 de produção (patinho, tomate, cebola e azeite) só calcula energia e gordura por 100 g. O "Azeite, de oliva, extra virgem" (TACO 260) tem NULL em proteína, carboidrato, fibra e sódio. A refeição com essa receita fica incompleta, e a tela mostra "≥" sem o gráfico. O mesmo acontece com os outros óleos e com o sal.

Medição em produção, só leitura, em 2026-12-08: 13 itens da TACO têm NULL em proteína ou carboidrato. O seed 081 confere: 259, 260, 267–272, 450, 472, 516, 517 e 591.

## Decisão

Por decisão do usuário (2026-12-08), nos óleos, azeites e sais da TACO o `NA` passa a valer 0, porque o alimento de fato não tem o nutriente. A migração 137 grava 0 só onde o campo ainda está NULL:

| `source_id` da TACO | alimentos | campos |
|---|---|---|
| 259, 260, 267, 268, 269, 270, 271, 272 | azeites de dendê e de oliva; óleos de babaçu, canola, girassol, milho, pequi e soja | `protein_g`, `carbohydrates_g`, `fiber_g`, `sodium_mg` |
| 516, 517 | sal dietético e sal grosso | `energy_kcal`, `protein_g`, `carbohydrates_g`, `total_fat_g`, `fiber_g` |

- Ids e campos ficam em constantes nomeadas na migração: `OILS_IDS`, `OILS_NA_FIELDS`, `SALTS_IDS` e `SALTS_NA_FIELDS`.
- Os seguintes campos e itens continuam NULL:
  - açúcares e gorduras saturada e trans, porque a TACO não tem esses dados e a saturada do óleo não é 0;
  - o iogurte sabor abacaxi (450);
  - a aguardente (472).
- O que a TACO mediu não entra nas listas: energia e gordura dos óleos e sódio dos sais.
- A migração não usa proveniência por campo (`field_sources_json`) nem cria motivo novo em `FieldSourceReason`. `FieldSource` registra um valor vindo de outra fonte, com fonte, id, citação e licença, e o rótulo vira nota para o usuário e entra no snapshot da refeição. Aqui o 0 é a leitura da legenda da própria TACO, e a linha continua 100% TACO. Sem um marcador, o `down` continua seguro:
  - a 081 grava NULL exatamente nessas células, o que o teste de plano confere;
  - a TACO é somente leitura no app (`READ_ONLY_SOURCES`);
  - nenhuma outra migração escreve esses campos.
  Por isso, um 0 nessas células só pode ter vindo da 137, e o `down` devolve NULL apenas onde o valor é 0.
- A migração não reescreve `meal_items`, `meals` nem `food_recipe_versions`. O diário e as versões de receita continuam congelados.

## Consequências

- Uma receita com óleo ou sal salva de novo passa a ter todos os campos por 100 g que os outros ingredientes informam.
- A reexecução da 137 gera 0 statements, e campo preenchido nunca é sobrescrito (`AND <campo> IS NULL`).
- O `plan` da 081, que está congelada e compara com o próprio seed, passa a ver também os blocos 251–300 e 501–550 como divergentes, além do bloco da 084. O runner nunca reexecuta migração aplicada. Os testes de integração que comparam esse `plan` precisam incluir os ids da 137.

## Impacto em produção

- **Antes**: 13 itens da TACO com NULL em proteína ou carboidrato. Receitas com óleo ou sal só calculam os campos que todos os ingredientes informam, e a refeição com elas aparece incompleta ("≥", sem gráfico).
- **Depois**: 3 itens continuam com NULL em proteína ou carboidrato: 450 (iogurte sabor abacaxi), 472 (aguardente) e 591 (coco verde, `*` sem equivalente no USDA, fora da decisão). Os 10 itens das listas ficam completos nos campos da tabela. A conta vem do seed 081: 15 itens com NULL, menos 457 e 458 (preenchidos pela 084) e os 10 desta migração.
- **O que não muda sozinho**:
  - refeições já registradas e versões de receita já gravadas continuam com o snapshot antigo;
  - para corrigir a receita 724 e outras como ela, o usuário salva a receita de novo, o que cria uma versão nova, e reabre a refeição;
  - itens do diário já lançados com azeite ou sal avulsos ficam como estão.
- **Rollback**: o runner (`api/app/migrate.py`) só carrega `up`; nem o handler nem os workflows chamam `down`. Em produção, o rollback é uma migração nova (138) que devolve NULL às células da lista. O `down`/`plan_down` da 137 ficam como referência (só onde o valor é 0) e são usados pelos testes.
- **Como chega à produção**: a 137 só roda se `RUN_DB_MIGRATIONS=true` no deploy (`deploy-producao.yml:422-432`) ou por `db-migrations.yml` com `action=migrate`.
