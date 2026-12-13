# ADR 0039: Alternativas por posição do slot com rotação semanal (issue #356)

- **Status**: Aceita, 2026-11-28. Fases A (dados e validação), B (geração) e C (interface) entregues. Parte da semana do calendário (decisão 2 e as regras de semana da seção Decisão e Consequências): Substituída por 0070 (2026-12-13), que passa a rotacionar por ciclo.
- **Data**: 2026-11-28
- **Relaciona-se a**: `docs/motores/FONTES_DA_VERDADE.md` (seção 107; guarda `rotacao_alternativas_fora_do_dono`); migração `api/db/migrations/127_template_item_alternatives.py`.

## Contexto

- Um card (posição) de slot de Modelo por equipamento fixa um único par exercício + equipamento. A issue #356 pede até 3 opções por posição, com a ficha gerada usando uma só, em rotação semanal.
- A rotação é regra de domínio dos motores de criação de fichas: precisa de um dono único (regra permanente "Motores: fonte única da verdade"). Além disso, a ficha salva, o casamento ficha → posição, o planejado do dashboard e o objetivo da linha precisam reconhecer a linha como uma das opções da posição.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Armazenamento das opções 2 e 3 | JSON no item (`alternatives_json`), opção 1 na linha do item | Tabela de alternativas com FK | No máximo 2 opções extras, sempre lidas junto do item; sem tabela e sem FK. Custo: duas leituras do formato (ver consequências) |
| Estado da rotação | Rotação calculada pela data da ficha | Contador persistido por usuário e posição | O contador exige gravar a cada ficha e se perde ou duplica em regeração, ficha apagada e fichas na mesma semana; o cálculo é reproduzível |
| Âncora da semana 1 | Semana da primeira ficha salva do usuário com o Modelo (decisão do usuário) | Publicação da versão; calendário fixo | A publicação pertence ao Modelo, não ao usuário, e uma versão nova reiniciaria a sequência; o calendário fixo ignora quando o usuário começou |
| Prescrição | Toda comum à posição (decisão do usuário) | Mista; por alternativa | Séries, reps, RPE e técnica ficam no item; evita editar 3 prescrições por card e mantém volume e segurança da posição estáveis |
| Auditoria da rotação | Chave própria `generation_audit["alternative_rotations"]` | Dentro de `substitutions[]` | `substitutions[]` descreve troca por indisponibilidade (D13/M6); misturar a rotação regular com ela mudaria o significado dos consumidores dessa lista |

## Decisão

Do usuário (28/11/2026):

1. Prescrição toda comum à posição.
2. Semana 1 da rotação = a semana (segunda a domingo, fuso do usuário) da primeira ficha salva do usuário com o Modelo. [Substituída pela ADR 0070 (2026-12-13): a rotação segue o ciclo, pela passagem da sequência dos dias do Modelo.]
3. Interface dentro do card atual (fase C).

Do Tech Lead:

4. Só Modelos `equipment_series` e item de equipamento com par fixo aceitam alternativas; até 3 opções por posição.
5. Opção 1 na linha do item; opções 2 e 3 em `alternatives_json`, sem tabela nova e sem FK.
6. Sem contador persistido: a opção é (ciclo − 1) módulo nº de opções [na versão de 28/11 era (semana − 1); ADR 0070], calculada no dono `api/app/generation/alternative_rotation.py`, protegido pela guarda `rotacao_alternativas_fora_do_dono`.
7. Exercício já usado em outra posição do slot é pulado.
8. Opção indisponível na academia tenta as outras em ordem circular a partir da prevista; se nenhuma serve, segue o fluxo existente de substituição a partir da prevista.
9. A rotação é auditada em chave própria, fora de `substitutions[]`.
10. Motor `legacy` e Modo A seguem na opção 1; planejado do dashboard e prévias contam a posição como um exercício (opção 1); a ficha salva não guarda a origem da rotação nesta fase (o vínculo é re-derivado, com a opção 1 tendo precedência).

## Trade-offs e consequências

- Reordenar ou editar a lista de opções muda a opção do ciclo seguinte, e a edição abre uma versão nova do Modelo. (ADR 0070: o ciclo vem do histórico de fichas; reordenar slots também muda a posição de cada dia.)
- [Substituídas pela ADR 0070] Apagar a primeira ficha do usuário com o Modelo desloca a base; a conta agora vem do histórico de ciclos das fichas que restam.
- [Substituída pela ADR 0070] Fichas geradas na mesma semana usam a mesma opção; agora são as do mesmo ciclo.
- Três leituras do formato das alternativas, mantidas separadas: `template_versions._alternative_pairs` (nunca levanta: JSON malformado, valor que não é lista ou entrada inválida devolvem `[]`; trunca em `MAX_OPTIONS - 1`; difere do dono só no item sem par fixo, em que lê as alternativas; ao salvar, um `alternatives_json` corrompido grava o item sem alternativas; a reversão de versão copia por SQL (`COPY_ITEMS_SQL`) e não passa por essa função), `template_safety_validation._item_alternatives` e a tolerante da geração (`alternative_rotation.item_options` ignora alternativa corrompida e nunca levanta). O limite do campo `alternatives` do modelo de entrada é `MAX_OPTIONS - 1`, importado do dono, com teste de contrato (`test_template_alternativas_contrato.py`).
- Técnica avançada incompatível com a opção da semana: a rotação não pula; a ficha sai sem a técnica, com o aviso `MODEL_TECHNIQUE_INVALID` de `deterministic_prescription.prescribe_pairs` (decisão de 29/11/2026).
- [Substituída pela ADR 0070] Base da rotação = primeira ficha salva do usuário com o Modelo (menor id); hoje a base é o histórico de ciclos das fichas salvas. Alternativa salva com exercício desativado depois não bloqueia a edição do Modelo (o card mostra "Exercício inativo"); reverter revalida todas. Exercício laboral pode ser alternativa, sem tratamento especial. O aviso em texto de `volume_planning.warnings` não tem tela própria; a interface mostra o aviso estruturado da auditoria.
- Sem a origem gravada na ficha, o vínculo linha → posição é re-derivado pelo exercício: uma troca manual de exercício para outra opção é lida como essa opção.
- Rollback de imagem para código anterior à fase A ignora `alternatives_json` e descarta as alternativas ao copiar a versão do Modelo; a coluna fica, sem leitura. Não testado.
- A tela não repete a rotação: lê a tabela `option_by_week` e os rótulos dos motivos exportados pelo dono (`alternative_rotation.export_for_frontend`, bloco `alternative_rotation` de `motor-constants.generated.json`). Mudar o número máximo de opções ou a ordem da rotação no dono exige regravar o espelho (`test_m76_lote1b_espelhos_fe.py --gravar`); o teste falha se o JSON divergir.
- O `PUT` do Modelo valida o catálogo só das alternativas novas; criar e reverter versão validam todas. Um exercício desativado depois de salvo como alternativa não bloqueia o `PUT` desse Modelo, mas bloqueia criar e reverter uma versão que o contenha; a geração pula a opção indisponível na academia e registra o fallback.
- Limites da interface: o editor de Modelo não está na interface mobile do iPhone (rota `/modelos-treino` com `desktopOnly`); o selo "Opção k de N" e o aviso de fallback aparecem no rascunho recém-gerado, no desktop e no mobile (`GerarPlanoView.tsx`, `PlanExercisesEditor.tsx`), não na ficha salva (sem a origem gravada).
- Não será feito sem pedido do usuário: rotação no painel `/dashboard/engine`; avaliação de redundância de uma alternativa contra outras posições do mesmo dia; editor de Modelo no iPhone (rota `/modelos-treino` `desktopOnly`, parte do redesenho amplo da página).
- A migração 127 é aditiva e nula; a promoção exige `RUN_DB_MIGRATIONS=true`. Em produção (leitura de 28/11/2026) nenhum item tem alternativas, e nenhuma ficha muda até que alguém as cadastre.

## Status

Aceita em 2026-11-28. Fase C (card do editor, seletor de semana da rotação, comparação entre opções e selo no rascunho gerado) entregue. A origem da rotação na ficha pode ser revista se a tela precisar exibi-la.
