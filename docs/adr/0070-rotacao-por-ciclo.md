# ADR 0070: rotação das alternativas por ciclo, e não pela semana do calendário

- **Status**: Aceita, 2026-12-13.
- **Data**: 2026-12-13
- **Relaciona-se a**: issue #510; ADR 0039 (alternativas por posição, parte do calendário substituída); ADR 0065 (semana da rotação escolhida na geração, parte do calendário substituída); ADR 0069 (parâmetros por opção, sem mudança); dono `api/app/generation/alternative_rotation.py`; leitor `api/app/generation/mode_b.py` (`rotation_default_cycle`, só consulta SQL); rota `api/app/workout_plan_templates.py` (`get_template_rotation_weeks`); espelho `frontend/src/lib/rotation-week.ts`; guarda `rotacao_alternativas_fora_do_dono` (`api/tests/unit/test_guarda_fontes_da_verdade.py`); `docs/motores/FONTES_DA_VERDADE.md` (linha "Rotação por ciclo das alternativas" da §3.5 e §107).

## Contexto

- Desde a #356 (ADR 0039), a opção de cada posição de Modelo `equipment_series` gira com a semana do calendário: índice = (semana − 1) módulo nº de opções, com a semana 1 sendo a semana da primeira ficha salva do usuário com o Modelo. A #483 (ADR 0065) acrescentou o seletor de semana na geração, com a semana padrão calculada pela mesma base.
- O calendário é um problema para quem treina em ritmo próprio. Quem pula uma semana inteira ou começa a rotina depois faz a rotação andar sem ter treinado: a ficha do próximo dia cai numa opção "da semana" que o usuário ainda não viu. Quem treina duas vezes na mesma semana recebe a mesma opção duas vezes.
- O usuário pediu, na #510, que a rotação avance pela passagem pela sequência dos dias do Modelo, e não pelo tempo.
- A conta precisa ser reproduzível sem contador persistido (motivo já registrado na ADR 0039: um contador se perde ou duplica em regeração e em ficha apagada).
- Hoje o ciclo de cada ficha nova fica gravado em `generation_audit.rotation` (`raw_payload` da ficha salva); a ficha antiga só tem `generation_audit.rotation.week`, com a semana do calendário, lida como ciclo.

## Alternativas consideradas

| Opção | Decisão | Motivo |
|---|---|---|
| Semana do calendário a partir da primeira ficha (ADR 0039/0065) | Recusada | Anda com o tempo: pular uma semana muda a opção sem treino, e treinar duas vezes na mesma semana repete a opção |
| Contador persistido por usuário e posição | Recusada | Exige gravar a cada ficha; se perde ou duplica em regeração e em ficha apagada (ADR 0039) |
| Contar todas as fichas salvas desde a primeira | Recusada | Refazer um dia ou pular outro desloca a conta: o que vale é o dia de posição, não o número de fichas |
| Ciclo pela passagem da sequência dos dias, lido da auditoria das fichas salvas | **Escolhida** | Não depende do calendário; pular não atrasa; refazer o mesmo dia fica no ciclo; sem migração de banco |
| Número de ciclos = mmc do nº de opções das posições (2 e 3 opções dão 6) | Substituída em 13/12/2026 | Primeira versão da #510. No teste do DEV o usuário decidiu que o número de ciclos é o maior nº de opções (N) |

## Decisão

0. **Número de ciclos N** = o MAIOR número de opções entre as posições de equipamento do Modelo (`cycle_length`, com `template_cycle_length` para o Modelo inteiro). Sem posição com alternativas, N = 1. Decisão do usuário no teste do DEV (13/12/2026). Exemplo: Modelo com posições de 3 e de 2 opções → N = 3, não 6. Posição de 3 opções usa as opções 1, 2 e 3 nos ciclos 1, 2 e 3. Posição de 2 opções usa 1, 2 e 1. Depois do ciclo N a contagem volta ao ciclo 1.

1. **Ciclo da ficha do dia de posição k** (k = ordinal dos slots do Modelo ordenados por `sequence`, `slot_positions`; slot gerado fora dos slots do Modelo cai em `FALLBACK_POSITION` = 1, o 1º dia): parte do ciclo C da última ficha salva que tem ciclo (sem nenhuma, ciclo 1), normalizado a 1..N. Vai para C+1 quando o ciclo C já tem ficha de um dia de posição maior que k, isto é, a sequência recomeçou; depois de N, volta ao 1. Um ciclo gravado maior que N é lido dentro da faixa: ((c−1) mod N)+1 (`normalize_cycle`). Pular um dia não atrasa; refazer o mesmo dia mantém o ciclo. Dono: `alternative_rotation.next_cycle`.
2. **Leitor único**: `mode_b.rotation_default_cycle` faz só a consulta SQL ao histórico das fichas do usuário com o Modelo, por `id` ascendente. O caminho do `generation_audit` vem de `generation_runs.audit_sql_expr("raw_payload")`, dono do caminho da auditoria: prefere o nível de cima (`$.generation_audit`, só se for objeto JSON) e cai em `$.generation_context.generation_audit`. Sobre essa expressão, o subcaminho da rotação é `AUDIT_ROTATION_SUBPATH = "$.rotation"` (relativo ao `generation_audit`, em `alternative_rotation.py`). A expressão lê `.cycle` (`AUDIT_CYCLE_KEY`) e, na falta, `.week` (`AUDIT_LEGACY_WEEK_KEY`, lido como ciclo): `COALESCE(NULLIF(JSON_UNQUOTE(JSON_EXTRACT(<audit>, '$.rotation.cycle')), 'null'), JSON_UNQUOTE(JSON_EXTRACT(<audit>, '$.rotation.week')))`, em que `<audit>` = `generation_runs.audit_sql_expr('raw_payload')`. O `NULLIF` trata o JSON `null`, que sem ele vira a string `"null"` e travaria o `COALESCE`. Em Python, o dono transforma o resultado: `history_from_rows` descarta `sequence` que não existe mais no Modelo e converte ciclo não numérico (ausente ou `"null"`) em `None`; `next_cycle` calcula o ciclo. A geração e a rota `GET /workout-plan-templates/{id}/rotation-weeks` chamam essa função; nenhuma das duas faz conta de ciclo.
3. **Migração**: nenhuma no banco. A ficha antiga com só `generation_audit.rotation.week` tem esse número lido como o ciclo. Ficha sem auditoria (Modo A, manual, anterior à #483) não tem ciclo e só conta quando uma ficha posterior tiver.
4. **Escolha na geração**: o seletor oferece os ciclos 1..N com o rótulo "Ciclo N de M" (M = N, o número de ciclos do Modelo; decisão de 13/12/2026). A rota recebe `template_slot_sequence`; sem ele, o padrão é o próximo dia automático. `plan_date` é aceito e ignorado.
5. **Contrato da rota**: as chaves `has_rotation`, `default_week`, `cycle_length` e `weeks[{week, cycle_position}]` são mantidas. `cycle_length` é N (maior nº de opções) e `weeks` lista 1..N. `week` é o número do ciclo (nome legado, por compatibilidade). `monday` e `sunday` saem.
6. **Auditoria**: `generation_audit.rotation = {week, cycle, source}`, com `source` `auto` (ciclo calculado) ou `user` (escolhido). `week` repete `cycle` para clientes antigos. O payload `rotation_week` passa a ser o ciclo escolhido. O registro de cada posição (`build_rotation_audit`) mantém a chave `rotation_week`, que agora guarda o ciclo (nome legado).
7. **Textos**: "Semana N" da rotação passa a "Ciclo N" na geração, na ficha salva e no editor, no web e no mobile. O selo do Comparar passa de "= S1" para "= C1". O rótulo do motivo `WEEKLY_ROTATION` passa a "Rotação do ciclo". A aba "Semana" do editor (grade dos dias) não muda. No mobile, trocar o dia volta ao ciclo padrão.
8. **Removidos do dono**: `rotation_week`, `week_monday`, `rotation_week_monday`, a função `_sunday` do mesmo cálculo, `first_offered_week`, `option_index`, `DAYS_PER_WEEK`. Removidos de `mode_b`: `_first_plan_base_day` e `rotation_reference_days`.

## Trade-offs

- **Ganha**: a rotação segue o treino real do usuário, não o relógio; pular um dia não muda a opção do dia seguinte; a conta é reproduzível a partir do histórico já gravado; sem migração e sem contador.
- **Paga**: a regra depende do `raw_payload` da ficha salva, que o cliente ecoa de volta. Se o cliente perder o bloco de auditoria, o ciclo daquela ficha se perde. Fichas sem auditoria não contam para o ciclo. Reordenar os slots de uma versão nova muda a posição de cada dia, e com ela o ciclo que o próximo dia recebe. A regra é mais difícil de explicar do que "semana". A leitura do JSON fica em SQL, no `mode_b`, e a regra de posição e de ciclo fica em Python no dono: uma mudança de chave de auditoria exige tocar os dois lados.
- Com N = maior nº de opções, a posição de 2 opções repete a opção 1 em ciclos seguidos na volta (ciclos 1, 2, 3, 1, 2, 3 dão as opções 1, 2, 1, 1, 2, 1). É o custo de não usar o mmc.
- O ciclo não tem teto de tempo: um Modelo usado uma vez por mês avança um ciclo por passagem, como uma usada toda semana.

## Consequências

- **Impacto em produção** (medido em 13/12/2026, só leitura de produção):
  - 1 Modelo com rotação gravada, com exercícios de 2 e de 3 opções: N = 3 (com o mmc seria 6). As 3 fichas (dias D1 a D3) estão gravadas no ciclo 8; lidas dentro da faixa 1..3, são o ciclo 2 ((8−1) mod 3 + 1). A opção de cada exercício nessas fichas não muda, porque (8−1) mod 3 = (2−1) mod 3 e (8−1) mod 2 = (2−1) mod 2. O próximo dia (D4) fica no ciclo 2. Antes, pelo calendário, o próximo dia iria para a semana 9 a partir de segunda, 15/12.
  - Os demais Modelos não têm rotação gravada e começam no ciclo 1.
  - Sem migração de banco e sem infra.
- **Prova da leitura do JSON em SQL** (13/12/2026, só SELECT pela RDS Data API em produção, usuário 1, Modelo 36, com o mesmo FROM/WHERE/ORDER BY do código, incluindo `template_slot_sequence IS NOT NULL`): a expressão final de `mode_b.rotation_default_cycle`, com `<audit>` = `generation_runs.audit_sql_expr('raw_payload')` (CASE com `JSON_TYPE` do topo e o fallback para `generation_context`), executou e devolveu `8` para D1 a D3 e nulo para as fichas sem auditoria:
  `COALESCE(NULLIF(JSON_UNQUOTE(JSON_EXTRACT(<audit>, '$.rotation.cycle')), 'null'), JSON_UNQUOTE(JSON_EXTRACT(<audit>, '$.rotation.week')))`.
  Essa é a evidência; o CI de integração não foi usado para isso.
- A guarda `rotacao_alternativas_fora_do_dono` (`api/tests/unit/test_guarda_fontes_da_verdade.py`) foi ampliada para a regra de ciclo. Ela pega `def next_cycle`, `def week_option_index`, `def rotation_week`, `def option_index`, `def week_monday`, `def rotation_week_monday` (nomes do cálculo antigo por calendário), `(cycle - 1) % n` e `(week - 1) % n` fora do dono, e a leitura de `generation_audit.rotation` com `cycle` ou `week` em texto literal, em `api/app/`. A allowlist segue vazia. A guarda varre código, não comentários nem docstrings. O `mode_b` monta o SQL com as constantes `AUDIT_*`, então não tem o texto literal.
- O espelho `export_for_frontend` (tabela `option_by_week`, 1 a N) não muda. O frontend lê `cycle` quando existe (`rotationReference` em `frontend/src/lib/rotation-week.ts`), senão `week`.
- Código e tela com nome legado: `RotationWeekSelector`, `rotationWeek`, `default_week`, `week` nas funções de tela e o campo `week` do registro de posição. Renomear é trabalho à parte; o texto visível já é "Ciclo".

## Status

Aceita em 2026-12-13. Substitui, na parte do calendário da semana, as ADRs 0039 e 0065.

Ajuste do mesmo dia (13/12/2026, teste do DEV): N passa de mmc para o maior nº de opções (Decisão 0 e 1). O código de `alternative_rotation.py` já reflete a regra. Rótulo "Ciclo N de M" entregue no PR #514: `rotationWeekOptionLabel` em `frontend/src/lib/rotation-week.ts`, em produção (o seletor `RotationWeekSelector.tsx` só chama esse formatador).
