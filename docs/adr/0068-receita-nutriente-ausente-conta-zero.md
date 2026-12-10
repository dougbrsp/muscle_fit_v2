# ADR 0068: Receita, nutriente ausente no ingrediente conta 0

- **Status**: Proposta, 2026-12-09.
- **Data**: 2026-12-09
- **Relaciona-se a**: issue #491; ADR 0035 (item 5, substituído); ADR 0066; `api/app/domain/nutrition/recipe.py`; mapa `docs/motores/FONTES_DA_VERDADE.md`.

## Contexto

O motor da receita marcava como incompleto o campo que algum ingrediente não informa: `por_100` ficava `None`, entrava `recipe_incomplete:<campo>` e o total era só a soma parcial. Na receita 727 "Sorvete chocolate maltado" (peso final 401 g) isso mostrava 30,7 g de açúcares totais e 177,1 mg de sódio no total, sem o valor por 100 g (esperado: cerca de 7,7 g e 44,2 mg). Xilitol, goma xantana, cacau, creme de leite, Bio Casein e leite não trazem esses dados.

## Decisão

Por decisão do usuário (2026-12-09), na receita o ingrediente sem o nutriente contribui 0.

- Total e por 100 g saem numéricos para todos os campos de `catalog.PER_100_FIELDS`, inclusive o que nenhum ingrediente informa (0), exceto a energia (abaixo).
- `incomplete_fields` e `missing_by_field` ficam vazios e não há `LIMIT_INCOMPLETE`. O contrato JSON não muda (lista e objeto vazios); a constante e o rótulo permanecem para versões antigas gravadas.
- Vale só para a receita (`recipe.calculate_recipe`). `meal_math.sum_scaled_fields` não mudou: o diário e as refeições continuam marcando incompleto.
- `RECIPE_REQUIRED_PER_100_FIELDS` (energia) continua. Energia que NENHUM ingrediente informa fica `None` e a rota devolve o 400 do catálogo; se ao menos um informa, a ausência nos outros vale 0, como nos demais campos. Motivo: 0 kcal completo subestimaria o diário e a semana sem nenhum aviso.
- `RECIPE_ENGINE_VERSION` sobe para `recipe-v2`, para distinguir as versões gravadas com a regra nova.

## Consequência

- O valor por 100 g pode subestimar quem tem nutriente real não cadastrado; é a escolha do usuário. A substituição manual continua disponível.
- Versões gravadas não são recalculadas. O `PUT /nutrition/recipes/{id}` grava versão nova e recalcula com o motor atual; com `refresh_ingredients: true` também relê o catálogo. Basta o usuário salvar de novo.

## Impacto em produção

Medido pelo Tech Lead por SELECT (leitura) em 2026-12-09:

- `food_recipe_versions`: 22 versões, todas com `incomplete_fields`.
- Versão atual das 15 receitas, campos incompletos: `total_sugars_g` 14, `added_sugars_g` 15, `saturated_fat_g` 15, `trans_fat_g` 15, `sodium_mg` 14, `fiber_g` 13.
- `SELECT COUNT(DISTINCT mi.food_id) FROM meal_items mi JOIN food_items f ON f.id = mi.food_id WHERE f.source = 'recipe'`: 12 receitas já usadas no diário.

Efeitos:

- Nada é reescrito; sem migração e sem mudança de esquema.
- A linha de `food_items` da receita só passa de NULL para 0 no próximo `PUT`, que grava uma versão nova com `recipe-v2`.
- No diário, as refeições já gravadas não mudam: `nutrition_meals` guarda os valores do item congelados (snapshot; confirmado por leitura de `api/app/nutrition_meals.py`).
- Os lançamentos novos de uma receita salva de novo deixam de ser marcados como incompletos nesses campos (efeito desejado pelo usuário).
- Semanas já calculadas não mudam.
- Pode surgir um `WARN_ATWATER` novo na prévia ou no `PUT`, porque os campos antes ausentes passam a valer 0.
- O rollback do código não desfaz receitas já salvas de novo.

## Não verificado

Integração (`test_nutrition_recipes_dataapi.py`) só roda no CI; tela `RecipeEditor.tsx` não testada (a lista vazia some do aviso).
