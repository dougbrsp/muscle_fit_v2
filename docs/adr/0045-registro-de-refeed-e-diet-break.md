# ADR 0045: Registro de refeed e diet break (padrão no plano e períodos com data), com a mesma fase na meta e no estimador (issue #385, lote L93c2)

- **Status**: Aceita, 2026-11-30. O código está na branch `feat/fases-registro-l93c2-v3` e ainda não foi promovido a produção.
- **Data**: 2026-11-30
- **Relaciona-se a**: issue #385 (§7); ADR 0044 (motor das fases, L93c1: resolvedor `phase_kind_for_day` e exclusão no estimador); ADR 0043 (eventos de plano); ADR 0046 (revisão semanal, L93d); ADR 0041 (modo percentual); `docs/motores/FONTES_DA_VERDADE.md` (§94, bloco "Lote L93c2"); `docs/nutricao/CALCULOS_NUTRI.md` §3.4.

## Contexto

Decisão do usuário (#385 §7): refeed e diet break valem **por padrão no plano** e **por períodos com data**; o período com data prevalece sobre o padrão. O L93c1 (ADR 0044) entregou só o motor: o resolvedor da fase do dia, o efeito na meta e a exclusão das pesagens no estimador. Os serviços recebiam parâmetros de fase vazios, então nada era marcado. Faltavam o armazenamento do padrão e dos períodos, a âncora do padrão, a rota de cadastro, a ligação de todos os chamadores e as telas.

Pontos verificáveis no código:
- `api/db/migrations/128_nutrition_phase_periods.py`: tabela `nutrition_phase_periods` e coluna `nutrition_plans.refeed_weekdays`.
- `api/app/domain/nutrition/phases.py` (dono): `parse_refeed_weekdays`, `MAX_REFEED_WEEKDAYS`, `validate_phase_period`, `periods_overlap`, `MAX_REFEED_PERIOD_DAYS`, `MAX_DIET_BREAK_PERIOD_DAYS`, `MAX_PERIOD_DAYS`, `PhaseInputs`, `strategy_anchor`, `phase_kind_for`, `phase_kind_for_day`.
- `api/app/domain/nutrition/daily_target.py`: `phase_period_target_window` (janela de regravação das metas ao criar ou encerrar período).
- `api/app/domain/nutrition/plan.py`: campos `break_protocol` e `refeed_weekdays` de `PlanSettings`, `phase_pattern()`.
- `api/app/nutrition_phase_periods.py`: rotas `/nutrition/phase-periods`.
- `api/app/nutrition_targets_service.py`: `load_phase_inputs`, `needs_phase_inputs`, `without_day_phase`, `PublishedPlans.with_draft`.
- `api/app/nutrition_plans.py`: prévia do formulário não salvo, `_published_with_draft`, `_week_past_and_checks`.
- `api/app/nutrition_schema.py`: `has_plan_refeed_column`.
- `api/app/domain/nutrition/weekly_checkin.py`: aceite preserva o padrão; semana com fase trava a revisão adaptativa.
- Frontend: `PlanForm.tsx` (protocolo e dias de refeed), `PhasePeriodsCard.tsx` e `lib/nutrition-phase-periods.ts` (períodos).
- Testes: `api/tests/unit/test_nutrition_phases.py` e os testes dos serviços e das rotas de nutrição; `PhasePeriodsCard.test.ts`.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Onde guardar o padrão | Plano: `diet_break_pattern` (já existia, 078) passa a guardar o protocolo; coluna nova `refeed_weekdays` | Tabela própria do padrão, ou JSON em `energy_params_json` | O padrão é parâmetro do plano e acompanha publicação e congelamento; reaproveita coluna existente; coluna nullable aditiva |
| Onde guardar os períodos | Tabela por usuário (FK `users`), com `cancelled_at` | Linhas por plano | Período com data vale por dia civil e atravessa a troca de plano; cancelar sem apagar preserva o histórico |
| Sobreposição | Regra de intervalo na aplicação (`periods_overlap`), sob trava da linha do usuário | `UNIQUE` no banco | Intervalo não é expresso por UNIQUE; mesmo padrão das migrações 094 e 123 |
| Âncora do padrão | Início da sequência contínua de planos com a mesma estratégia E o mesmo protocolo de diet break (`strategy_anchor`) | Data de publicação do plano | Republicar ou aceitar check-in com o mesmo padrão não reinicia; troca de protocolo reinicia; troca só dos dias de refeed não reinicia |
| Entradas de fase | Um único `PhaseInputs` para a meta e o estimador, em todos os chamadores | Cada serviço montar o seu | Meta e estimador não podem divergir sobre o mesmo dia |
| Padrão fora do cutting | Descartado na validação (sem efeito, normalizado) | Guardar e ignorar na leitura | Um valor sem efeito mudaria o hash do plano sem mudar a meta |
| Rascunho | Prévia e publicação veem o padrão do rascunho a partir de `effective_from`; formulário não salvo vale como vigente a partir de hoje | Ver só o padrão publicado | A prévia precisa mostrar o que a publicação vai fazer |
| Checagens e sugestões | Julgam o dia SEM a fase (`without_day_phase`) | Julgar o dia de fase | Piso, teto e sugestão avaliam o plano, não um dia de manutenção por refeed |
| Regravação ao criar ou encerrar período | Só os dias do período, no dono `daily_target.phase_period_target_window` | Regravar a partir do período em diante, ou criar metas novas | O assentamento só muda as pesagens do estimador, não a meta; nenhuma meta nova é criada |
| Permissão das rotas | A do plano (`nutricao.plano`, ver e editar) com `resolve_target_user` | Permissão nova | Quem edita o plano edita as fases; sem recurso novo no RBAC |

## Decisão

- **(a) Migração 128.** Cria `nutrition_phase_periods` (`id`, `user_id` com FK `users` e `ON DELETE CASCADE`, `kind` ENUM `refeed`/`diet_break`, `starts_on`, `ends_on` inclusivos, `created_at`, `cancelled_at` NULL = ativo; índice `idx_npp_user_period` em `user_id, starts_on, ends_on`) e adiciona `nutrition_plans.refeed_weekdays VARCHAR(16) NULL` com `ALGORITHM=INSTANT`. `diet_break_pattern` (078) não é alterada: passa a guardar o protocolo. Sem backfill. A leitura é tolerante sem a migração (`has_plan_refeed_column`, `has_table` com cache do resultado positivo): sem a 128 não há dias de refeed nem períodos, e o comportamento é o anterior.
- **(b) Padrão no `PlanSettings`.** `break_protocol` e `refeed_weekdays` são validados no dono (`parse_refeed_weekdays`: ordena, recusa dia fora de 0 a 6, repetido ou acima de `MAX_REFEED_WEEKDAYS`). Só têm efeito no cutting; fora dele são descartados na validação e não entram no hash. O padrão só entra no hash e no payload quando difere do padrão do sistema (planos antigos mantêm o hash).
- **(c) Rotas** (`nutrition_phase_periods.py`), com a permissão das rotas de plano: `GET /nutrition/phase-periods` (ver), `POST /nutrition/phase-periods` e `POST /nutrition/phase-periods/{id}/cancel` (editar), com `resolve_target_user`. A regra mora em `phases.validate_phase_period`: 422 com código do dono para tipo inválido, fim antes do início ou duração acima do teto do tipo; 409 `phase_period_overlap` para sobreposição com período ativo (qualquer tipo); 404 `user_not_found` no POST com aluno inexistente; 503 `nutrition_phase_periods_table_missing` sem a migração nas escritas. Criar e encerrar período travam primeiro o plano vigente do aluno (mesma consulta `FOR UPDATE` da publicação) e depois a linha de `users`, na mesma ordem da publicação e do aceite do check-in (evita deadlock); a checagem de sobreposição lê de forma corrente (`FOR UPDATE`) depois do lock, e o encerramento também trava. O cancelamento é idempotente e período alheio sem acesso devolve 404, igual ao inexistente. Os tetos chegam à tela pelas constantes da rota.
- **(d) Âncora.** `strategy_anchor(refs, patterns, day)` volta pela sequência contínua de planos publicados (vigência pelo dono `plan.plan_in_force`) enquanto a estratégia E o protocolo de diet break forem os do plano vigente no dia. Republicar ou aceitar check-in com o mesmo padrão não reinicia; a troca de protocolo reinicia; a troca só dos dias de refeed não reinicia.
- **(e) Um único `PhaseInputs`** (planos publicados, padrão por `plan_id`, períodos) vai à meta (`compute_day`) e ao estimador (`load_history`). `phases.phase_kind_for(day, inputs)` escolhe o padrão do plano vigente no dia. As entradas só são lidas quando há plano de cutting ou adaptativo em jogo (`needs_phase_inputs`); os demais não pagam consultas.
- **(f) Publicação e prévia com o rascunho.** `PublishedPlans.with_draft` põe o rascunho como publicado em `effective_from` (vence o publicado do mesmo dia, como a publicação). O padrão do rascunho vale a partir dessa data. O formulário ainda não salvo entra como vigente a partir de hoje.
- **(g) Checagens e sugestões julgam o dia sem fase** (`without_day_phase`): piso, teto, prévia de cálculo e sugestões (inclusive a por IA) avaliam o plano, não o dia de manutenção.
- **(h) Check-in.** O aceite do check-in semanal preserva o padrão de fases no plano novo. Semana com dia de fase ou assentamento trava a revisão adaptativa da L93d (`REASON_ADAPTIVE_PHASE_WEEK`).
- **(i) Telas.** `PlanForm` (protocolo e dias de refeed; os campos de padrão aparecem só no cutting; os dias não são ordenados na tela, a ordenação é do dono) e `PhasePeriodsCard` (lista, cria e cancela períodos; o cartão aparece sempre na página do plano, porque período em plano que não é cutting não muda a meta). Opções, rótulos e tetos vêm do backend; o frontend não escreve número.
- **(j) Regravação das metas ao criar ou encerrar período.** Só os dias do próprio período, na janela do dono `daily_target.phase_period_target_window` (de `max(início, primeiro dia recomputável)` até o fim). O assentamento não muda a meta e nenhuma meta nova é criada. As metas abertas já guardadas desses dias são regravadas sob o lock do aluno (até 28 dias num diet break, 3 num refeed); o tempo não foi medido. Se a regravação falhar, a próxima materialização corrige (idempotente pelo hash).
- **(k) Guarda.** Padrão `teto_periodo_fase` (`MAX_REFEED_WEEKDAYS`, `MAX_REFEED_PERIOD_DAYS`, `MAX_DIET_BREAK_PERIOD_DAYS`, `MAX_PERIOD_DAYS`; dono `phases.py`) impede repetir os tetos fora do dono; citado no mapa.

Constantes (desenho, não calibradas): `MAX_REFEED_WEEKDAYS` = `REFEED_DAYS_PER_WEEK_DEFAULT` (2, o típico do protocolo); `MAX_REFEED_PERIOD_DAYS` = 3; `MAX_DIET_BREAK_PERIOD_DAYS` = 28 (4 semanas). `REFEED_WEEKDAYS_SEPARATOR` = ",". Todas em `phases.py`.

## Trade-offs

- **Ganha:** meta e estimador leem a mesma fase, por um dono só; registro por padrão e por data; migração aditiva e leitura tolerante, sem acoplar deploy e migração.
- **Paga:** consultas extras (planos e períodos) por carga quando há plano de cutting ou adaptativo; a tabela de períodos é por usuário e não por plano.
- **Paga:** o padrão fora do cutting é descartado; voltar ao cutting exige informá-lo de novo.

## Consequências

**Código e mapa.** Dono da fase do dia: `api/app/domain/nutrition/phases.py`. Mapa: `docs/motores/FONTES_DA_VERDADE.md` §94, bloco "Lote L93c2". Cálculo: `docs/nutricao/CALCULOS_NUTRI.md` §3.4. A guarda (`api/tests/unit/test_guarda_fontes_da_verdade.py`) é mantida verde no mesmo lote.

**Impacto em produção.**
- Medido em 30/11, só leitura: na cópia de produção do DEV (tirada em 29/11) há 7 planos, nenhum com `diet_break_pattern` nem `refeed_days_per_week`; com o código desta entrega no esquema real sem a migração 128, as metas de três dias do usuário de teste saíram idênticas às da develop (mesmas kcal e mesmo hash). A tabela de períodos é nova e vazia.
- Antes de `/promover-producao`: leitura direta em produção (planos vigentes com `diet_break_pattern`) e `RUN_DB_MIGRATIONS=true` para a 128, devolvendo a false depois. Smoke da promoção: após a 128, `GET /nutrition/phase-periods` responde 200 e a meta de hoje fica igual.
- Quando o usuário cadastrar padrão ou período: a meta de TODOS os modos de plano (nos planos de cutting) vai para a manutenção nos dias de fase, com mudança de hash nesses dias, e o estimador exclui as pesagens do dia de fase e do assentamento (ADR 0044).
- Migração 128 aditiva (tabela nova e coluna nullable, `ALGORITHM=INSTANT`). Sem a migração, a leitura é tolerante e as escritas de período devolvem 503.
- Ao criar ou encerrar período, as metas abertas já guardadas dos dias do período são regravadas sob o lock do aluno (até 28 dias num diet break, 3 num refeed). Se a regravação falhar, a próxima materialização corrige (idempotente pelo hash).
- Não medido: telas em navegador e no iPhone; custo de tempo das consultas novas e da regravação.

**Limitações.**
- O padrão se perde ao passar de cutting para bulking e voltar (é descartado fora do cutting).
- Valor inválido gravado na coluna volta ao padrão do sistema, sem log.
- Telas não validadas em navegador nem no iPhone.
- Constantes de teto (3 e 28 dias, 2 dias por semana) são de desenho.
- As do ADR 0044 permanecem (assentamento sem calibração; diet break de 14 dias mais ruidoso).

## Status

Aceita em 2026-11-30. Código na branch `feat/fases-registro-l93c2-v3`. Sem dados pessoais de usuário real neste documento.
