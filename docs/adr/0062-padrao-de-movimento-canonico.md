# ADR 0062: Movimento do exercício padronizado em 20 rótulos canônicos

- **Status**: Proposta, 2026-12-07.
- **Data**: 2026-12-07
- **Relaciona-se a**: #460 (seção 3, "Por movimento"); `api/app/domain/movement_patterns.py`; migração 136 (`136_exercise_movement_padronizado.py`); `docs/motores/FONTES_DA_VERDADE.md`.

## Contexto

- O editor de Modelos precisa agrupar e filtrar exercícios "por movimento".
- O campo "Movimento" (`exercise_catalog.movement`) era texto livre e heterogêneo (ex.: "Levantar" num supino, 40 valores distintos em 124 exercícios de produção).
- Uma primeira versão criava uma coluna nova (`movement_pattern`). O usuário decidiu (07/12) não ter campo extra: o próprio "Movimento" passa a ser padronizado.

## Decisão

- Dono, Python puro: `domain/movement_patterns.py`, com 20 pares (código, rótulo pt-BR) fixos, `is_valid_label`, `code_for_label`, `normalize_movement` (rótulo ou código na entrada, rótulo na saída), `UNCLASSIFIED_LABEL` e `export_for_frontend()`.
- `exercise_catalog.movement` guarda o RÓTULO canônico (ex.: "Empurrar horizontal"). Motivo: os consumidores atuais leem o campo como texto legível e continuam sem mudança (motor de redundância, traço "Movimento"; prompts de card, descrição de execução e perfil de resistência).
- Sem DDL. A migração 136 reescreve `movement` de 120 exercícios de produção (124 da proposta revisada pelo usuário menos 4 que já tinham o rótulo). Cada UPDATE exige id e nome exatos e `movement` diferente do novo (`NOT (movement <=> novo)`): o valor existente, mesmo já editado pelo admin, é substituído pelo rótulo padrão (decisão do usuário); ambiente com id ou nome diferente não recebe nada; reexecução gera 0 statements.
- API:
  - `POST /exercises`, `PUT /exercises/{id}` e `POST /exercises/{id}/duplicate` validam `movement` pelo dono e gravam o rótulo; vazio ou null = NULL; fora da lista = 422 "movimento desconhecido";
  - no PUT, `movement` ausente não muda o valor (um legado fica até o admin trocar);
  - `GET /equipment-exercises` devolve `exercise_movement` (`ec.movement`).
- Frontend: o campo "Movimento" do drawer e do modal de duplicar vira Select com os rótulos do espelho (`motor-constants.generated.json`, blocos `movement_patterns` e `movement_unclassified_label`, lidos por `lib/movement-patterns.ts`). Valor legado aparece como opção extra "X (fora do padrão)". O drawer só manda `movement` no PUT quando o admin muda o Select. A lista filtra por `movement`, com "Sem classificação" para vazio.

## Consequências

- Nenhum campo novo; a taxonomia mora num dono só e a tela não tem lista à mão.
- O motor de redundância passa a ver o rótulo canônico no traço "Movimento" (impacto medido abaixo).
- `exercise_mapping_catalog.py` (importação/edição pelo mapeamento de exercícios) normaliza `movement` pelo dono; valor fora da lista dá 400 "movimento desconhecido".
- Duplicar um exercício com valor legado e mantê-lo dá 422; o admin escolhe um rótulo no modal.
- Os prompts de IA passam a receber o rótulo canônico na próxima geração; nada é regerado pela migração (os prompts não fazem hash dos dados).

## Impacto em produção (medido)

Medição com as funções puras de `domain/exercise_redundancy.compare` sobre os 124 exercícios de `catalogo-movimentos-prod.json` (snapshot de produção, 7.626 pares), antes e depois da troca de `movement`. Campos usados: `movement`, `biomechanical_pattern`, `primary_joint` e grupos primários. Posição, trajetória, lateralidade, papéis secundários e perfil de resistência não estão no snapshot e ficaram iguais (vazios) nos dois cenários.

- Sem perfil de resistência (como no snapshot): 0 pares mudam de nível; 8 pares perdem a razão `exercise_traits_differ` (movimento antes diferente, agora igual). Ex.: "Crucifixo na máquina" × "Crucifixo com halteres"; "Tríceps pulley com barra V" × "Extensão de tríceps na máquina"; "Hack squat" × "Agachamento V-Squat".
- Hipótese de pior caso, os dois lados com o mesmo perfil revisado: os mesmos 8 pares sobem de `moderate` para `high` (`same_resistance_signature`). Nenhum par ganha divergência nova.
- Limite: os pares reais dependem dos perfis revisados e dos traços ausentes no snapshot; o número real de mudanças de nível fica entre 0 e 8.

## Rollback

- `down` da 136 restaura o valor antigo onde id e nome batem e `movement` ainda é o rótulo gravado pela migração.
- Código: reverter o PR (a API volta a aceitar texto livre).
