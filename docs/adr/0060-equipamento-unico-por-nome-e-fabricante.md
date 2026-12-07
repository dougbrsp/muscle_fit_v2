# ADR 0060: Equipamento único por nome e fabricante

- **Status**: Aceita, 2026-12-06.
- **Data**: 2026-12-06
- **Relaciona-se a**: ADR 0028 (catálogo global no seletor de equipamento); ADR 0032 (acréscimo à academia); ADR 0014 (contexto de equipamento); migração 135 (`api/db/migrations/135_equipment_nome_por_fabricante.py`).

## Contexto

- O catálogo global `equipment` tinha `uq_equipment_name` (`UNIQUE (name)`, nascido na migração 001). Com isso, dois equipamentos iguais de fabricantes diferentes (ex.: "Leg press" de duas marcas) não podiam coexistir.
- Pedido do usuário (2026-12-06): o catálogo deve aceitar o mesmo nome com fabricantes diferentes.
- Em `api/app/gyms.py` (`create_equipment`, ~linhas 566-624), o `INSERT` depende do índice como autoridade e trata duplicata: se o registro existente está inativo, reativa; se está ativo, responde 409.

## Alternativas consideradas

| Decisão | Escolhida | Recusada | Motivo |
|---|---|---|---|
| Forma da unicidade | Índice funcional `uq_equipment_nome_fabricante` em `(name, IFNULL(TRIM(manufacturer), ''))` | Coluna gerada STORED com a mesma expressão | O índice funcional é coluna VIRTUAL oculta: não muda `SELECT *` nem o `INSERT` sem lista de colunas, não reescreve a tabela e é um `ALTER` só na Data API |
| Fabricante vazio | NULL, vazio e só espaços são o mesmo "sem fabricante" | Tratar NULL como distinto | Dois cadastros sem fabricante com o mesmo nome seriam duplicata na prática; `NULL` não gera conflito em `UNIQUE` comum |
| Ordem da troca de índice | Cria o novo antes de remover o `uq_equipment_name` | Remover o antigo antes | A unicidade nunca fica sem proteção durante a migração |
| Execução | `plan(db)` só lê e devolve os statements; `up(db)` executa um por chamada | Um script único | Idempotente; falha sem aplicar nada quando há estado incompatível ou nomes repetidos |

## Decisão

1. O catálogo `equipment` tem unicidade por `(name, IFNULL(TRIM(manufacturer), ''))`, via `uq_equipment_nome_fabricante`. A migração 135 cria o índice novo e só então remove `uq_equipment_name`. Reexecução não altera nada.
2. Se já existirem nomes repetidos com o mesmo fabricante normalizado, a migração falha antes de criar o índice.
3. `POST /equipment` responde 409 com "Já existe um equipamento com esse nome e fabricante.".
4. A reativação de inativo casa por nome + fabricante normalizado (mesma normalização do índice, `strip(" ")` no código e `TRIM` no SQL).
5. A releitura após gravar é por `id`, não por nome.
6. Os seletores do catálogo mostram "Nome · Fabricante" (`frontend/src/lib/equipment-label.ts`).

## Trade-offs

- Ganha: o catálogo aceita equipamentos homônimos de fabricantes diferentes, sem coluna nova e sem mudar o formato da tabela.
- Paga: `equipment_name` é ambíguo fora do catálogo. Quem resolve equipamento só pelo nome escolhe um dos homônimos.
- Paga: a unicidade depende de `IFNULL(TRIM(...))` com a colação da coluna (case-insensitive, como o `UNIQUE(name)` antigo).

## Consequências

- `services.resolve_equipment_id` (`api/app/services.py`, ~linha 396): com `user_id`, o ranking é estrelas, depois o menos usado recentemente pelo usuário, nome e, por último, id. O menor id só decide no empate final; estrelas e recência podem escolher o outro homônimo.
- `reconcile_with_gym_catalog` (`api/app/workout_plan_ai.py`, ~linha 543) casa por `equipment_name` e fica com o primeiro candidato. Com homônimos, o equipamento escolhido pode não ser o do fabricante que a ficha pediu.
- Modo Treino e as demais telas que mostram só `equipment_name` seguem exibindo apenas o nome. Só os seletores do catálogo mostram o fabricante.
- Rollback: o descrito no docstring da migração 135 (recriar `uq_equipment_name` e remover o índice novo). Só é possível sem nomes repetidos; com nomes repetidos é preciso renomear ou desativar antes.
- Sem FK para `exercise_catalog`. Nenhuma linha é alterada pela migração.
