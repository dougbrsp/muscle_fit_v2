# ADR 0065: semana da rotação das alternativas escolhida na geração da ficha

> **Nota de 2026-12-13 (ADR 0070): vigente é o ciclo, não a semana.** O texto abaixo é a decisão de 08/12 e fica como histórico. Substituídos pela 0070: a semana 1 e a base pelo calendário (itens 1, 2, 4 e 6), `rotation_week_monday`, `first_offered_week`, `rotation_reference_days`, `monday`/`sunday` da rota, e a auditoria `generation_audit.rotation = {week, monday, source}`, que passa a `{week, cycle, source}`. Continuam: o campo de escolha na geração (agora ciclo), o seletor e o teto `MAX_ROTATION_WEEK`.

- **Status**: Proposta, 2026-12-08. Parte da semana do calendário: Substituída por 0070 (2026-12-13); o ciclo, o seletor e a auditoria `{week, cycle, source}` seguem a 0070.
- **Data**: 2026-12-08
- **Relaciona-se a**: issue #483; #356 (alternativas por posição e rotação semanal); dono `api/app/generation/alternative_rotation.py`; `api/app/generation/mode_b.py`; `api/app/workout_plan_templates.py`; `docs/motores/FONTES_DA_VERDADE.md` (linha "Rotação semanal das alternativas").

## Contexto

Desde a #356, cada posição de um Modelo `equipment_series` pode ter até 3 opções. A ficha usa a opção da semana: semana 1 é a da primeira ficha salva do usuário com o Modelo, e o índice é (semana − 1) módulo nº de opções. O usuário não conseguia escolher outra semana, nem ver na ficha qual semana foi aplicada.

## Decisão

1. **Toda a conta fica no dono** (`alternative_rotation.py`):
   - `week_option_index(week, n)`: índice da opção numa semana dada; `option_index` passou a usá-la, então há uma só fórmula;
   - `cycle_length(counts)`: mmc do nº de opções das posições (2 e 3 dão 6); sem rotação, `NO_ROTATION_CYCLE` = 1;
   - `template_cycle_length`, `cycle_position`, `rotation_week_monday`, `offered_weeks` e `week_reference`;
   - `MAX_ROTATION_WEEK` = 2000, o teto do campo. A semana cresce com o tempo desde a primeira ficha, então o teto não é o ciclo.
2. **Base e dia da ficha numa só função**: `mode_b.rotation_reference_days` (primeira ficha do usuário com o Modelo; `plan_date` ou hoje do usuário). A geração e a rota nova chamam essa função, e por isso a semana padrão oferecida é a mesma que o gerador usaria.
3. **Campo novo** `WorkoutPlanGenerateIn.rotation_week`: `Optional[int]`, de 1 a `MAX_ROTATION_WEEK`. Ele segue pelo job assíncrono (`model_dump`) até `mode_b`.
   - Ausente: tudo como antes.
   - Presente: cada posição usa `week_option_index(rotation_week, n)`.
   - A base não muda, e a escolha não avança a rotação das próximas fichas.
   - O fallback de opção indisponível ou já usada segue igual, em `alternative_rotations` e `substitutions`.
   - O motor `legacy` e o Modo A ignoram o campo.
4. **Rota nova** `GET /workout-plan-templates/{template_id}/rotation-weeks?plan_date=AAAA-MM-DD`, no `me_router` (`modelos.treino`/`ver`, sem escopo mínimo). A posse é a mesma da geração (`get_template_if_assigned`): Modelo não atribuído ao usuário, ou inativo, dá 404. A rota devolve `{has_rotation, default_week, cycle_length, weeks: [{week, monday, sunday, cycle_position}]}`, com `cycle_length` semanas a partir de `default_week`. Modelo sem alternativas, ou fora do Modo B, devolve `has_rotation=false` e `weeks=[]`.
5. **Auditoria** `generation_audit.rotation = {week, monday, source}`, com `source` igual a `auto` (semana da data) ou `user` (escolhida). Entra sempre que o Modelo tem rotação (`template_cycle_length` > 1, a mesma condição de `has_rotation` da rota), em qualquer slot gerado, mesmo sem alternativas nele. O save grava `raw_payload` inteiro (`dict[str, Any]`), então a referência persiste e não é recalculada ao reabrir. Ficha antiga não tem a chave, e nada é inferido.
6. **Data anterior à base** dá semana ≤ 0 no gerador. A rota oferece como padrão a semana ≥ 1 com a mesma posição no ciclo (`first_offered_week`), e as opções de cada posição são as mesmas. Para manter a semana automática, o frontend deve omitir o campo.

## Consequências

- **Impacto em produção**: aditivo, sem migração e sem infra.
  - A rota nova roda na api-core, coberta pelo `{proxy+}`.
  - `rotation_week` segue no job assíncrono até a `plan-generator`, na mesma imagem ai-generators e no mesmo commit.
  - Sem `rotation_week`, as opções escolhidas e o restante da auditoria são idênticos aos de antes.
  - A chave `generation_audit.rotation` só existe em Modelos com rotação e muda o `audit_hash`, calculado no save a partir do mesmo bloco (`generation_runs.py:145`, `:228`, `:257`), então a ligação rascunho → ficha continua.
  - Fichas antigas ficam sem a chave.
  - Frontend web e mobile entram nesta entrega, com deploy depois do backend (`needs` em `.github/workflows/deploy-producao.yml:499`).
- A guarda `rotacao_alternativas_fora_do_dono` (ampliada pela 0070) segue com allowlist vazia: a rota e o `mode_b` não fazem conta de ciclo, só chamam o dono.
- O frontend está incluído: seletor no `GenerateDraftModal` (web) e no `GerarPlanoView` (mobile), linha "Semana da rotação" no rascunho e na ficha salva (`PlanDetailClient`) e selo "Opção X de N" na ficha reaberta.
- Data perto de 9999 com semana alta: o dono levanta `ValueError`; a rota responde 422 e a geração, `WorkoutPlanGenerationError`.
