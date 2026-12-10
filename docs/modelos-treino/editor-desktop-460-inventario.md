# Editor desktop de modelos de treino (#460): inventário de controles e destino

Base: `origin/develop`. Só desktop (`isDesktop`, `useMediaQuery('(min-width: 62em)')`, `WorkoutPlanTemplateBuilderClient.tsx:290` na base). No mobile o layout atual fica intacto: todo controle abaixo continua onde está. Este arquivo é o contrato das próximas tarefas e o checklist do revisor.

Estado desta versão: fatia B1 da #494 (cabeçalho, abas, Análises e Configurações), conferida no código da branch `feat/editor-estrutura-494`. Os destinos são os que o código entrega hoje.

Nota B1 (#494): os itens 3 (Semana) e 4 (painel) da #494 virão nas fatias B2 e B3.

Números de linha: os das linhas 18, 27, 109-117, 121-132 e os citados em `CompareDays.tsx` e `CompareWeeks.tsx` são da branch `feat/editor-estrutura-494`; os demais são da base.

Regra dos motores: o redesenho só consome valores prontos (`.claude/CLAUDE.md`, "Motores: fonte única da verdade"; mapa `docs/motores/FONTES_DA_VERDADE.md`; guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`). Os cálculos locais que já existem estão na seção 8.1. O redesenho não os altera nem cria outro.

Abreviações de destino (componentes novos):
- **H** = `DesktopEditorHeader.tsx` (cabeçalho persistente, com as abas).
- **W** = `WeekOverview.tsx` (aba Semana, lista compacta do ciclo, ~65%).
- **P** = `ItemSidePanel.tsx` (painel "Editar exercício", ~35%, com a seção indicada).
- **C** = aba Comparar (`CompareDays.tsx`; a vista "Entre semanas" fica em `CompareWeeks.tsx`).
- **A** = aba Análises (`AnalysesView.tsx`).
- **S** = aba Configurações (`TemplateSettingsView.tsx`), com sub-vistas **S › Geral**, **S › Grade**, **S › Diagnósticos** e **S › Histórico de versões**. `S/Grade` = S › Grade.

Arquivos citados sem pasta ficam em `frontend/src/app/(app)/modelos-treino/[id]/`. `Builder` = `WorkoutPlanTemplateBuilderClient.tsx`. Arquivos em `../` ficam em `modelos-treino/`. Números de linha são da base atual; os marcados com `~` são aproximados.

## 1. Cabeçalho e ações do modelo (Builder)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino no desktop novo |
|---|---|---|---|---|---|
| 1 | Voltar (ActionIcon) | Builder:908 | sempre | `router.push('/modelos-treino')` | H, à esquerda do nome |
| 2 | Título "Novo modelo / Editando: nome / Rascunho gerado (não salvo)" + Badge de versão | Builder:921-930 | novo, salvo, `periodizationSeed`, versão vigente | `name`, `templateQuery.data.current_version` | H: nome editável inline (mesmo `name`), selo de versão ao lado, até 2 linhas. "Editando:" saiu do texto; o placeholder é "Novo modelo de treino" ou "Rascunho gerado (não salvo)" (periodização) |
| 3 | Subtítulo explicativo dos slots cíclicos | Builder:932 | sempre | texto fixo | S, descrição curta no topo de Configurações (acima das sub-vistas). Sai do cabeçalho |
| 4 | Descartar rascunho (periodização) | Builder:936 | só `periodizationSeed` | `discardDraft` (L860; limpa a seed e vai à lista) | Mais ações (item direto, sem modal, como no código) |
| 5 | Janelas (reabrir janelas fechadas) | Builder:947 | só desktop | `floatingPanels.reopen(closedPanelIds)` (base) | Eliminado no desktop: não há botão nem estado de janela. O conteúdo virou cards em A (#113-#115) |
| 6 | Diagnóstico de volume | Builder:958 | desabilitado se novo ou sem id | `openVolumeDiagnostic`: `window.open('/diagnostico-volume/{id}/', '_blank', 'noopener')` | Mais ações e S › Diagnósticos; abre em nova aba |
| 7 | Diagnóstico de redundância | Builder:967 | desabilitado se novo ou sem id; `aria-expanded` | `redundancyOpen` (`useDisclosure`, L388); `toggleRedundancyInSettings` | Mais ações, que leva a S › Diagnósticos (painel abre lá). O botão de S › Diagnósticos (`toggleRedundancy`) abre e fecha o mesmo painel |
| 8 | Atribuir usuários | Builder:976 | desabilitado se novo ou `!itemCtrl.canAssign` | `openAssign` abre o `AssignTemplateModal` | Mais ações; modal inalterado |
| 9 | Salvar rascunho | Builder:987 | `!isNew && !readOnly` | `saveDraftMutation` (L731) via `requestSave('draft')`; loading; desabilitado durante publicação | H, em todas as abas; oculto em modelo novo e em leitura |
| 10 | Publicar modelo | Builder:997 | `!readOnly`; no novo é o único (cria v1) | `requestSave('publish')` → `handleSave` (L839) e `saveMutation` (L789) | H, ação primária, em todas as abas |
| 11 | Alerta de somente leitura | Builder:1011 | `showReadOnlyNotice` (L423) | `readOnlyNotice` | Faixa abaixo do cabeçalho em todas as abas. O ponto de H mostra "Somente leitura" (#122) |
| 12 | `TemplateDraftBanner` + botão Descartar rascunho (modal de confirmação) | Builder:1022; `TemplateDraftBanner.tsx:28-63` | `!isNew && draftUpdatedAt` | `draftBanner` (só renderizado no mobile) | Desktop: o banner sai do layout. O estado vai para o ponto de H (tooltip com a data do rascunho). "Descartar rascunho" vai para Mais ações e usa o mesmo modal (`DiscardTemplateDraftModal`, `TemplateDraftBanner.tsx`) |
| 13 | Alerta "Rascunho ainda não salvo" (periodização) | Builder:1032; `periodizationAlert` | só `periodizationSeed` | texto fixo | Faixa abaixo do cabeçalho em todas as abas (não está dentro de H) |
| 14 | Texto "Publique o modelo primeiro para poder atribuí-lo" | Builder:1042; item de Mais ações | `isNew && !periodizationSeed` | texto | Mais ações, como texto do item "Atribuir usuários" |
| 15 | Tela de erro de carga/403 + "Voltar para modelos de treino" | Builder:871-893 | `!isNew && templateQuery.isError` | `forbidden` (403) | Antes do layout (inalterado) |
| 16 | Loader de inicialização | Builder:896 | `!initialized` | `initialized` | Antes do layout (inalterado) |
| 17 | Abas: Semana / Comparar / Análises / Configurações | `DesktopEditorHeader.tsx` (SegmentedControl); Builder (`desktopTab`, `changeDesktopTab`) | desktop | estado de aba no builder; abre em Semana; troca passa por `guardedLeave` | H (4 abas, novo) |
| 18 | `RotationWeekSelector` (Semana 1/2/3, SegmentedControl) | `RotationWeekSelector.tsx:23-70`; Builder:1898 (`compactWeekSelector`) | só renderiza se `maxOptions > 1` | `rotationWeek`/`setRotationWeek` (L229-233); `clampRotationWeek`; só prévia | Fora de H. Faixa "Prévia: Semana N" no topo de Semana, Comparar e Análises, com o mesmo `rotationWeek`. Não aparece em Configurações |

### 1.1 Controles novos do cabeçalho (#494, B1)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 121 | Botão "Mais ações" (menu) | Builder, `desktopActions` (~L1793) | sempre no desktop | `Menu` do Mantine | H, à direita, depois de Salvar rascunho e Publicar |
| 122 | Ponto de estado + rótulo (Salvo / Alterações não salvas / Rascunho não publicado / Somente leitura) | `DesktopEditorHeader.tsx` (`StatusDot`); `editorHeaderModel.ts` (`editorStatus`, `EDITOR_STATUS_LABEL`) | sempre no desktop | `editorStatus({ readOnly, isNew, dirty, hasServerDraft })`; prioridade: leitura > não salvo > rascunho no servidor > salvo | H, após o título. O rótulo fica sempre visível na linha; o tooltip mostra a data do rascunho quando há, e fica desabilitado sem ela |
| 123 | Editar nome (ícone de lápis) | `DesktopEditorHeader.tsx` (`aria-label="Editar nome do modelo"`) | `!readOnly` | `setEditingName`; commit em `setName` (mesmo `name` de S › Geral) | H, ao lado do título |
| 124 | Duplicar modelo | Builder, `duplicateMutation` (~L975); `editorHeaderModel.ts` (`duplicateBlockedReason`) | `itemCtrl.canDuplicate`; desabilitado se modelo novo, com alterações pendentes ou sem id | `POST /workout-plan-templates/{id}/duplicate`; ao sucesso, abre a cópia | Mais ações |
| 125 | Descartar alterações (+ modal de confirmação) | Builder, `discardChanges` e Modal "Descartar alterações" (~L2164) | `!readOnly`; desabilitado sem alterações (`dirty`) ou em modelo novo sem seed | rehidrata do último carregado ou salvo (`setInitialized(false)`) | Mais ações; modal próprio |

## 2. Metadados e configuração (Builder, Paper de campos)

Hoje no `Paper` de `Builder:1054-1142`, dentro de `<fieldset disabled={readOnly}>`. Na B1 o bloco `metadataGrid` (`Builder:1274`) é renderizado em S › Geral. Os campos abaixo vão para S › Geral, exceto onde indicado.

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 19 | Nome (`BlurCommitTextInput`, obrigatório) | Builder:1058 | readOnly desabilita | `name`; commit no blur | H (título editável, #2 e #123) e S › Geral; um só estado `name` |
| 20 | Ativo/Inativo (Switch) | Builder:1060 | readOnly desabilita | `isActive` | S › Geral |
| 21 | Visibilidade (Select público/privado) | Builder:1068 | descrição extra se há atribuições; `visibility=null` no novo (backend aplica default) | `visibility`; `modeloTreinoDefaultVisibility` | S › Geral |
| 22 | Descrição (`BlurCommitTextarea`) | Builder:1087 | readOnly desabilita | `description` | S › Geral |
| 23 | Meta de ativação associada (Select) | Builder:1094 | só `volumeMode==='percent_budget'` | `trainingTypeId`; `trainingTypesQuery` | S › Geral |
| 24 | Modo de volume (Select) | Builder:1107 | sempre | `volumeMode`; `handleVolumeModeChange` (L601) | S › Geral |
| 25 | Contagem do volume (Select) | Builder:1117 | só `equipment_series` | `countingMode`; entra no preview de metodologia | S › Geral |
| 26 | Objetivo (Select, valores da API) | Builder:1130 | desabilitado até carregar; erro mostra placeholder | `trainingGoal`; `useTrainingGoals` | S › Geral |
| 27 | `PeriodizationDraftPanel` (badges, justificativa, fontes) | Builder:1372; `PeriodizationDraftPanel.tsx` | só `periodizationSeed` | só leitura | S › Geral. O aviso "Rascunho ainda não salvo" fica na faixa abaixo do cabeçalho (#13); não há selo de periodização em H |
| 28 | Alerta "N itens a revisar por segurança" | Builder:1152 | `safetyItemCount > 0` | `safetyWarnings`; `countSlotSafetyWarnings` | H (selo com contagem, `desktopBadges`); S › Diagnósticos (alerta completo). O aviso por item continua em W e P |
| 29 | Alerta "Cobertura de volume (não bloqueante)" | Builder:1168 | `warnings.length > 0` | `warnings` (vem da API no save) | H (selo "Cobertura: N avisos"); S › Diagnósticos (alerta completo) |
| 30 | Alerta de erro de grupos musculares | Builder:1262 | `muscleGroupsQuery.isError` | `muscleGroupsQuery` | W (faixa no topo da lista, dentro de `weekView`) |

## 3. Grade e ciclo (Builder)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 31 | Select Linhas | Builder:1196 | desabilitado em `legacyOverflow` | `grid.rows`; `resizeGrid` (L561, bloqueia reduzir abaixo dos slots) | S/Grade |
| 32 | Select Colunas | Builder:1206 | idem | `grid.cols`; `resizeGrid` | S/Grade |
| 33 | Recolher todos (slots) | Builder:1216 | desabilitado sem slots | `setAllSlotsCollapsed(true)` (L366) | S/Grade; em W ainda não há equivalente em `WeekOverview.tsx` (alvo B2) |
| 34 | Expandir todos (slots) | Builder:1226 | desabilitado sem slots recolhidos | `setAllSlotsCollapsed(false)` | S/Grade; em W ainda não há equivalente (alvo B2) |
| 35 | Adicionar slot (cabeçalho, Tooltip do motivo) | Builder:1239 | desabilitado se `!slotAddAllowed` | `addSlot` (L554); `addSlotBlockedReason` | W ("Adicionar dia", `WeekOverview.tsx:282`, já na Semana) e S/Grade |
| 36 | Aviso de legado >8 slots | Builder:1255 | `legacyOverflow` | `isLegacyOverflow` | W (faixa, `weekView`) e S/Grade |
| 37 | Células livres "Dia N (livre)" + Adicionar slot | Builder:~1346-1361 | desktop mostra todas as livres; mobile mostra 1 (L552) | `emptyCellCount`; `addSlot` | S/Grade (inalterado); em W, o botão "Adicionar dia" já existe (`WeekOverview.tsx:282`) |
| 38 | `DndContext`/`SortableContext`/sensores/`DragOverlay`/`SlotDragPreview` de slots | Builder:1268-1385; `SlotEditor.tsx:153` | readOnly: fieldset desabilita | `handleDragStart/handleDragEnd` (L652); `activeDragSlotId`; `slotAwareCollision` | S/Grade (inalterado); W move o dia por setas (`onMoveSlot`, `WeekOverview.tsx:223-227`); DnD próprio fica para B2 |
| 39 | Título "Slots do ciclo" e instrução de leitura da grade | Builder:1190 | sempre | texto | S/Grade |
| 40 | Estado vazio "Nenhum slot configurado" | Builder:1372 | `slots.length===0` | texto | W (estado vazio com botão adicionar; alvo B2, `WeekOverview.tsx` ainda não tem o texto) |
| 41 | Dica "slots descanso só aceitam cardio" + Tooltip de 3 priorizados | Builder:1378; `weekView` (rodapé) | sempre | texto | Rodapé da Semana continua nesta fatia (pendente para B2). O texto diz que nome, tipo, dia, objetivo do dia, % em lote e arraste ficam em Configurações › Grade. Também S/Grade |

## 4. Slot (`SlotEditor.tsx`)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 42 | Alça de arraste do dia | `SlotEditor.tsx:347` | readOnly desabilita | `slotHandle`; `useSortable` | W (alça por dia); S/Grade |
| 43 | Badge "Dia N" | `SlotEditor.tsx:349` | só expandido | `slotIndex` | W (rótulo do dia, ordem real do ciclo) |
| 44 | Recolher/expandir todos os cards do slot | `SlotEditor.tsx:358` | slot aberto com itens | `onSetItemsCollapsed`; `cardsCollapsed` | S/Grade; em W não há card por item (some sem perda) |
| 45 | Recolher/expandir slot | `SlotEditor.tsx:371` | sempre | `collapsedSlotIds`; `toggleSlotCollapsed` (L357) | W (recolher a faixa do dia) e S/Grade |
| 46 | Mover para cima | `SlotEditor.tsx:382` | desabilitado no 1º | `moveSlot(-1)` (L578) | W e S/Grade |
| 47 | Mover para baixo | `SlotEditor.tsx:392` | desabilitado no último | `moveSlot(1)` | W e S/Grade |
| 48 | Remover slot | `SlotEditor.tsx:402` | readOnly desabilita | `removeSlot` (L574) | W (menu do dia, com confirmação se houver itens) e S/Grade |
| 49 | Nome do slot (`BlurCommitTextInput`) | `SlotEditor.tsx:418` | só expandido | `onChangeSlot({name})`; `updateSlot` (L586) | W (rótulo do dia, edição inline) e S/Grade |
| 50 | Tipo do slot (Select normal/descanso/...) | `SlotEditor.tsx:432` | só expandido | `slot_type`; `SLOT_TYPE_OPTIONS` | W (menu do dia) e S/Grade |
| 51 | Dia da semana, informativo (Select limpável) | `SlotEditor.tsx:440` | só expandido | `weekday` | W (menu do dia) e S/Grade; não vira dia fixo do calendário |
| 52 | Badge "N itens a revisar" do slot | `SlotEditor.tsx:453` | `safetyWarningCount>0` | `countSlotSafetyWarnings` | W (selo no dia) |
| 53 | Alerta "Slot sem exercícios, é descanso?" + Marcar como descanso | `SlotEditor.tsx:466-472` | `isNormalSlotWithoutItems` | `onChangeSlot({slot_type:'descanso'})` (#318) | W, no slot vazio (mesmo texto e ação) |
| 54 | `SlotBatchPctShortcut` (Min % lote, Max % lote, Aplicar) | `SlotBatchPctShortcut.tsx:46,56,66`; `SlotEditor.tsx:484` | só `supportsBatchPct(volumeMode)` (`percent_budget`) | `applyBatchPctToSlot` (L699); rascunho do lote local, não salvo | W (ação do dia, popover); estado do lote é local |
| 55 | `SlotGoalShortcut` "Objetivo do dia" (Select + badges) | `SlotEditor.tsx:~577-640` (função local) | `trainingGoals` e slot não descanso e algum item aceita objetivo | `applySlotGoal` grava item a item | W (menu do dia) |
| 56 | `SlotTotalTime` (tempo total estimado, Tooltip com detalhe) | `SlotTotalTime.tsx:13`; `SlotEditor.tsx:497` | só `equipment_series` e com itens | `estimateSlotTime` (cálculo local, ver 8.1) | W (selo no dia) |
| 57 | `SlotCollapsedSummary` (nome, tipo, avisos, séries por grupo, tempo) | `SlotEditor.tsx:73` | slot recolhido | `groupSets` (useMemo L222), `collapsedTotalSeconds` (L246) | W (base da linha compacta do dia) |
| 58 | Adicionar equipamento | `SlotEditor.tsx:560` | `equipment_series`; desabilitado em descanso | `addItem('equipment')` (L590) | W (por dia) |
| 59 | Adicionar grupo muscular | `SlotEditor.tsx:571` | `percent_budget`; desabilitado em descanso | `addItem('muscle_group')` | W (por dia) |
| 60 | Adicionar cardio | `SlotEditor.tsx:582` | ambos os modos | `addItem('cardio')` | W (por dia) |
| 61 | "Nenhum item neste slot ainda" | `SlotEditor.tsx:544` | slot sem itens | texto | W (slot vazio) |
| 62 | `SortableItem` (DnD de itens, alça) | `SlotEditor.tsx:~500`; `sortable.tsx` | readOnly desabilita | `handleDragEnd` (L652) | W (reordenar itens, mesmo handler) |
| 63 | `RedundancyWarning` (alerta "Exercício parecido neste dia" + Dispensar) | `RedundancyWarning.tsx:61,105`; `SlotEditor.tsx:540` | só `equipment_series` | `previewRedundancy` (API, debounce); dismiss local | W (selo no item) e P (detalhe); distinto da comparação de padrões |

## 5. Item de equipamento (`EquipmentSeriesItemCard.tsx`, modo `equipment_series`)

Hoje o card tem estado recolhido (`ItemCollapsedSummary`) e expandido. No desktop novo o recolhido vira a linha de W e o expandido vira o painel P.

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 64 | `ItemCollapsedSummary` (resumo, selos, faixa de fadiga, "+N opções") | `ItemCollapsedSummary.tsx:37`; `EquipmentSeriesItemCard.tsx:270` | item recolhido | `collapsedItemIds`; `otherOptionsBadgeText`; `cardioShortDescribe` | W (linha do exercício: nome, séries × reps/tempo, selos) |
| 65 | `ItemCollapseToggle` | `ItemCollapsedSummary.tsx:~66`; `EquipmentSeriesItemCard.tsx:318,380` | sempre | `onToggleItemCollapsed` | Some em W (linha sempre compacta); o estado persistido continua gravado |
| 66 | Alça de arraste do item | `EquipmentSeriesItemCard.tsx:347` | readOnly desabilita | `dragHandle` | W (alça da linha) |
| 67 | Badge número do item | `EquipmentSeriesItemCard.tsx:349` | sempre | `itemIndex` | W |
| 68 | Miniatura/foto do equipamento (abre lightbox) | `EquipmentSeriesItemCard.tsx:351` | só com `equipment_id` | `lightbox`; `equipmentPhotoUrl` | P, cabeçalho do painel |
| 69 | Grupo muscular (Select; troca zera equipamento, exercício e alternativas) | `EquipmentSeriesItemCard.tsx:363` | sempre | `muscle_group_id` | P, à vista |
| 70 | Equipamento — Exercício (Select; opção "O motor escolhe o exercício", M101b) | `EquipmentSeriesItemCard.tsx:386` | desabilitado sem grupo | `pairs` (`GET /equipment-exercises`); `pairSelectionPatch`; `FREE_EXERCISE_PATCH` | P, à vista; W mostra "motor escolhe" sem inventar nome |
| 71 | Erro de carga de equipamentos | `EquipmentSeriesItemCard.tsx:554` | `equipmentOptionsQuery.isError` | alerta | P |
| 72 | `ItemAlternatives` (opções, mover esquerda/direita, remover, adicionar opção, sequência da rotação) | `ItemAlternatives.tsx:113,123,134,163` | só equipamento; opções do mesmo grupo | `onUpdate({alternatives})`; `MAX_ALTERNATIVE_OPTIONS`; `optionForWeek` | P, seção "Alternativas"; W mostra só a opção da semana e selo "N alternativas" |
| 73 | `OptionComparison` (Button abre Collapse com comparação de opções) | `OptionComparison.tsx:108,118` | há mais de uma opção | `previewRedundancy` por opção (API); `open` local | P, seção "Alternativas" |
| 74 | `ItemGoalSelect` (Objetivo do item) | `ItemGoalSelect.tsx:26`; `EquipmentSeriesItemCard.tsx:430` | `trainingGoals` carregado | `training_goal` (override do modelo) | P, à vista |
| 75 | Medida (Select reps/tempo/máx. reps) | `EquipmentSeriesItemCard.tsx:438` | sempre | `measure`; `measureChangePatch`; `normalizeMeasure` | P, à vista |
| 76 | Séries de trabalho (NumberInput) | `EquipmentSeriesItemCard.tsx:448` | sempre | `sets_count` | P, à vista |
| 77 | Reps | `EquipmentSeriesItemCard.tsx:457` | `repBased` | `reps_target` (texto) | P, à vista |
| 78 | Tempo por série (s) | `EquipmentSeriesItemCard.tsx:466` | `measure==='duration'` | `duration_seconds_target` | P, à vista |
| 79 | Janela (s, opcional) | `EquipmentSeriesItemCard.tsx:478` | `measure==='max_reps'` | `time_window_seconds` | P, à vista |
| 80 | Descanso (s) | `EquipmentSeriesItemCard.tsx:492` | sempre | `rest_seconds` | P, à vista |
| 81 | `RpePerSetField` (RPE por série; modal com 1 NumberInput por série, Salvar/Limpar) | `RpePerSetField.tsx:56,61,72,84,108`; `EquipmentSeriesItemCard.tsx:500` | mostra texto gravado se sem lista | `rpe_targets_by_set`, `rpe_target:null`, `rpe_edited:true`; `MIN_SETS_COUNT` | P, seção recolhível "RPE por série" |
| 82 | Priorizado (Checkbox) | `EquipmentSeriesItemCard.tsx:512` | limite de 3 por slot validado no save | `prioritize` | P, à vista; selo em W |
| 83 | Selo "aviso de segurança" (Tooltip) | `EquipmentSeriesItemCard.tsx:518` | `!expanded && warnings>0` | `safetyWarnings` | W (selo) |
| 84 | Botão "Configurações avançadas" (expande Collapse) | `EquipmentSeriesItemCard.tsx:525` | só `repBased` | `expandedItemIds`/`onToggleItemExpanded` (L378); em readOnly tudo expandido (`ALL_ITEMS_EXPANDED`, L157) | P: some como botão; #86-#91 viram seções recolhíveis (estado por seção) |
| 85 | Remover item | `EquipmentSeriesItemCard.tsx:538` | readOnly desabilita | `removeItem` (L685) | W (ação da linha) e P (rodapé) |
| 86 | Técnica avançada (Select do catálogo) | `EquipmentSeriesItemCard.tsx:567` | `repBased`; catálogo da API com fallback | `advanced_technique`; `getAdvancedTechniqueOptions` | P, seção "Aquecimento e técnicas" |
| 87 | Aviso "técnica bloqueada pelo objetivo" | `EquipmentSeriesItemCard.tsx:591` | `techniqueBlockedByGoal` | `data-testid=technique-blocked-by-goal` | P, mesma seção, junto ao campo |
| 88 | Nº de aplicações e Pausa (s) | `EquipmentSeriesItemCard.tsx:607,617` | desabilitados sem técnica; ocultos em técnica só-séries (FST-7/GVT, `setsOnlyTechnique`) | `advanced_technique_applications`, pausa | P, mesma seção |
| 89 | Aquecimento: Séries, Reps, Descanso | `EquipmentSeriesItemCard.tsx:635,643,651` | `repBased` | `warmup_sets_count`, `warmup_reps`, `warmup_rest_seconds` | P, seção "Aquecimento e técnicas" |
| 90 | Série de ajuste: Séries, Reps, Descanso | `EquipmentSeriesItemCard.tsx:668,676,684` | `repBased` | `feeler_set_*` | P, mesma seção |
| 91 | Pico de contração (Checkbox + Segundos) | `EquipmentSeriesItemCard.tsx:693,700` | `repBased` | `peak_contraction_seconds` (2 ao ligar) | P, mesma seção |
| 92 | `ItemSafetyWarnings` (Alert por aviso) | `ItemSafetyWarnings.tsx:16`; `EquipmentSeriesItemCard.tsx:336,559` | `safetyWarnings.length>0` | `safetyWarningsForItem(slotIndex,itemIndex)` | W (selo) e P (alerta no topo, junto ao campo afetado) |
| 93 | `ItemActivationLine` (ativação do item, `item_budgets`, pendente) | `../ItemActivationLine.tsx`; `EquipmentSeriesItemCard.tsx:~211` | só com preview carregado | `itemActivationByKey` (preview da API) | P, bloco de leitura; em W só selo de pendência |
| 94 | `ItemDirectSetsLine` (séries diretas por bloco, nota de técnica) | `../ItemDirectSetsLine.tsx`; `EquipmentSeriesItemCard.tsx:200` | só `equipment_series` | `itemDirectShareByKey` (`item_shares` da API); `buildItemDirectSetsShareLines`; `formatItemPlannedSetsNote` | P, bloco de leitura |
| 95 | Faixa de fadiga prévia (`PriorFatigueStripe`) | `ItemCollapsedSummary.tsx`; `EquipmentSeriesItemCard.tsx:270` | com preview | `itemPriorFatigueByKey` | W (faixa lateral da linha) |

## 6. Item de cardio (`CardioPrescriptionEditor.tsx`, `item_kind=cardio`, ambos os modos)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 96 | Tipo de cardio (SegmentedControl Normal/HIIT) | `CardioPrescriptionEditor.tsx:116,121` | sempre | `CARDIO_MODE_OPTIONS` | P, à vista |
| 97 | Campos de prescrição (zona de FC por Select, ou NumberInput por campo) | `CardioPrescriptionEditor.tsx:83,97` | por modo e campo (`CARDIO_FIELD_LABELS`); zonas via `useTemplateHrZones` | `onUpdate({[field]})` | P, à vista |
| 98 | Total de cardio estimado | `CardioPrescriptionEditor.tsx:111` | sempre | `cardioTotalSeconds` (cálculo local, ver 8.1) | P, bloco de leitura |
| 99 | Priorizado, avisos, remover e arrastar do cardio | `EquipmentSeriesItemCard.tsx:319,328,336`; `PercentBudgetItemCard.tsx` equivalente | cardio | `prioritize`, `onRemove` | P (priorizado, remover); W (alça) |

## 7. Item de grupo muscular (`PercentBudgetItemCard.tsx`, modo `percent_budget`)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 100 | Resumo recolhido | `PercentBudgetItemCard.tsx:76` | `collapsed` | `collapsedItemIds` | W (linha: grupo e faixa de %) |
| 101 | Alça, número, remover, alternar recolher | `PercentBudgetItemCard.tsx:113-145` | readOnly desabilita | `onRemoveItem`, `onToggleCollapsed` | W (alça, remover); toggle some (ver #65) |
| 102 | Tipo do item (Select) | `PercentBudgetItemCard.tsx:121` | sempre | `item_kind` | P, à vista |
| 103 | Grupo muscular (Select) | `PercentBudgetItemCard.tsx:154` | sempre | `muscle_group_id` | P, à vista |
| 104 | Séries (NumberInput, ou "—" com Tooltip) | `PercentBudgetItemCard.tsx:178-192` | "—" quando o modelo tem meta de ativação (o motor v2 ignora o valor) | `sets_count` | P, à vista (mesma regra do "—") |
| 105 | Reps (texto) | `PercentBudgetItemCard.tsx:200` | sempre | `reps_target` | P, à vista |
| 106 | Priorizado | `PercentBudgetItemCard.tsx:219` | sempre | `prioritize` | P, à vista |
| 107 | % meta mín. / % meta máx. | `PercentBudgetItemCard.tsx:~230,248` | modo `percent_budget` | `pct_min`, `pct_max` | P, à vista |
| 108 | `ItemGoalSelect`, `ItemSafetyWarnings`, `ItemActivationLine`, faixa de fadiga | `PercentBudgetItemCard.tsx` | idem #74, #92, #93, #95 | idem | idem |

## 8. Painéis analíticos, prévias e histórico (Builder)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 109 | `MethodologyVolumePanel` (Select Intenção declarada; MultiSelect Grupos-alvo; tabela) | `../MethodologyVolumePanel.tsx:77,91`; Builder:1395 (`methodologyPaper`, L1603) | todos os modos; erro e vazio tratados no painel | `methodologyIntent`, `methodologyTargetGroupIds`; `useMethodologyVolumeQuery` | A, painel "Metodologia de volume por grupo" (`panels`). Sai de S |
| 110 | `IntensityDensityTable` | `../IntensityDensityTable.tsx`; Builder:1415 (`intensityPaper`, L1623) | com preview | `intensityDensityRows` (cálculo local, ver 8.1) | A, painel "Intensidade × Densidade por grupo". Sai de S |
| 111 | Prévia de ativação semanal, grupos primários (`WeeklyActivationPreviewTable`, `primary_equivalent`) | `../WeeklyActivationPreviewTable.tsx`; Builder:1427 (`previewPrimaryPaper`, L1642) | sempre | `previewSlots`, `volumeMode`, `trainingTypeId` | A, painel de prévia (`panels`). Sai de S |
| 112 | Prévia de ativação semanal completa | Builder:1438 (`previewFullPaper`) | sempre | idem | A, painel de prévia (`panels`). Sai de S |
| 113 | Janela flutuante "Séries por grupo" (agora card fixo) | `../WeeklySetsFloatingPanel.tsx` (`WeeklySetsCard`); Builder:2073 | só `volumeMode === 'equipment_series'` | `methodologyVolumeQuery`; sem estado de janela | A, card "Séries por grupo" (`cards`). Não é mais flutuante; o botão Janelas (#5) foi eliminado |
| 114 | Janela flutuante "Ativação por participação" (agora card fixo) | `../RoleActivationFloatingPanel.tsx` (`RoleActivationCard`); Builder:2079 | sempre | `activationPreviewQuery` | A, card "Ativação por participação" |
| 115 | Janela flutuante "Intensidade × Densidade" (agora card fixo) | `../IntensityDensityFloatingPanel.tsx` (`IntensityDensityCard`); Builder:2084 | sempre | `intensityDensityRows` | A, card "Intensidade × Densidade" |
| 116 | `RedundancyDiagnosticPanel` (diagnóstico do modelo salvo; loading, erro, pares) | `RedundancyDiagnosticPanel.tsx:115`; Builder `redundancyPanel` (L1241) | só `redundancyOpen && !isNew && numericId` | `fetchRedundancyDiagnostic` (API) | S › Diagnósticos, aberto pelo #7 |
| 117 | `TemplateVersionHistoryPanel`: Switch "Mostrar arquivadas", Ver, Reverter, Arquivar, Desarquivar | `TemplateVersionHistory.tsx:269,119,129,140,152`; Builder `versionHistory` (L1674) | só `!isNew && numericId`; ações exigem `canManage` (= `itemCtrl.canWrite`); aviso se há rascunho | `archiveMutation` (L220), `revertMutation` (L237) | S › Histórico de versões |
| 118 | Modais de reverter (confirmação, aviso de rascunho descartado) e de ver versão (`TemplateVersionSummary`) | `TemplateVersionHistory.tsx:303,323,337,343,352`; `TemplateVersionSummary.tsx` | confirmar/cancelar | `confirming`, `viewingId`; `onReverted` recarrega o builder (Builder:~1488: `forgetDraft`, `setInitialized(false)`) | S › Histórico de versões (modais inalterados); `onReverted` continua ligado ao Builder |
| 119 | Alerta "Reversão bloqueada" | `TemplateVersionHistory.tsx:173` | erro de reversão | `revertError` | S › Histórico de versões (inalterado) |
| 120 | `AssignTemplateModal` (MultiSelect Usuários, Atribuir, encerrar atribuição, "Seguindo hoje", "Já seguiram") | `../AssignTemplateModal.tsx:112-224`; Builder:1503 | só `!isNew && numericId`; `assignOpened` | `openAssign`/`closeAssign`; `onAssigned` invalida a query do modelo | H, aberto por Mais ações › Atribuir usuários (#8); modal inalterado |

### 8.1 Cálculos locais existentes (apontados, sem alterar)

O redesenho consome os valores já calculados e não duplica nenhum destes. Quem for tocar neles deve consultar antes `docs/motores/FONTES_DA_VERDADE.md`.

- `buildIntensityDensityByGroup` (`@/lib/intensity-density`, Builder:260): calcula a direção Intensidade/Densidade no cliente (`itemIntensity`, `densitySubindices`, `rpeIntensityPoints`, `parseRpeRamp`, `isFailureTechnique`). Os pesos vêm do preview da API, mas RPE, reps, descanso, pico e técnica são lidos de `previewSlots` e recalculados no cliente. Candidato a dono único no backend.
- `estimateSlotTime` / `collapsedSlotTotalSeconds` / `repsExecutionSeconds` / `parseRepsTarget` (`@/lib/template-time-estimate`, usados em `SlotTotalTime.tsx:13` e `SlotEditor.tsx:246`): estimativa de tempo do slot no cliente (descanso + execução; "repetições vazias contam como 10"; `EXEC_SECONDS_PER_REP`).
- `cardioTotalSeconds` (`CardioPrescriptionEditor.tsx:111`) e `cardioShortDescribe` (resumo recolhido; "espelho com paridade" do dono, segundo o comentário do arquivo).
- `formatItemPlannedSetsNote` / `techniqueCatalogFromItems` (`EquipmentSeriesItemCard.tsx:175-190`): somam o equivalente planejado da técnica às séries no card, com coeficientes do catálogo da API.
- `groupSets` do resumo do slot (`SlotEditor.tsx:222`): séries por grupo no resumo recolhido, derivadas no cliente.
- `slotsForRotationWeek`, `maxOptionsInSlots`, `optionForWeek` (`@/lib/alternative-rotation`): regra de rotação de alternativas (#356) espelhada no cliente. W e C devem reusá-la, não reescrevê-la.
- `slotsToPayload`, `canAddSlot`, `gridCapacity`, `isLegacyOverflow` (`@/lib/workout-plan-template-form`): regras de grade e limite de slots (`MAX_TEMPLATE_SLOTS`) no cliente.
- `countSlotSafetyWarnings` / `safetyWarningsForItem`: só contam e casam avisos que vieram da API.

### 8.2 Controles da aba Comparar

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 126 | Modo do Comparar: Entre semanas / Entre dias (SegmentedControl) | `CompareDays.tsx:81-91` | sempre | `compareMode` (padrão `semanas` no builder, L906) | C, no topo da aba |
| 127 | Entre semanas: "Escolha o dia" (radio por dia) | `CompareWeeks.tsx:89-115` (`compare-weeks-day-select`) | modo Entre semanas | `compareWeeksDay` (localId; `setCompareWeeksDay`, Builder:2061) | C, coluna à esquerda. A tabela Posição × semanas é só leitura, sem "Editar este dia" |
| 128 | Entre dias: escolha de 2 dias (checkbox por dia) | `CompareDays.tsx:173-207` (`compare-days`) | modo Entre dias | `comparePair` (localIds, `changeComparePair`); `togglePair` | C, coluna à esquerda |
| 129 (B1 #494) | Chips A/B removíveis (Pill com botão remover) | `CompareDays.tsx:211-229` (`compare-chips`) | com 2 ou mais dias | `removeFromPair` (sem completar); `compareSelection` completa o par só se um dos dois dias sumiu do modelo | C, acima da comparação |
| 130 | Vista do Comparar: Por movimento / Por músculo (SegmentedControl) | `CompareDays.tsx:236-246` (`compare-view-toggle`) | modo Entre dias | `compareView` (padrão `movimento` no builder, L905). Ver §10 (ADR 0062) | C, à direita do título do par |
| 131 (B1 #494) | Linha explicativa dos toggles | `CompareDays.tsx:248-251` (`compare-view-help`) | modo Entre dias | texto fixo (cita as duas vistas) | C, abaixo da vista |
| 132 (B1 #494) | "Editar este dia" por coluna | `CompareDays.tsx:143-157` (`EditDayButton`) | modo Entre dias; `onEditDay` presente | `editDay` → `guardedLeave` → `setDesktopTab('semana')` e foco no dia (`focusDaySeq`) | C, em cada coluna; leva à Semana |

## 9. Estados que precisam sobreviver à troca de aba

Todos moram no `WorkoutPlanTemplateBuilderClient` (pai das abas). Nenhuma aba mantém estado próprio nem desmonta o pai com perda. As abas só trocam a vista.

- Rascunho em tela: `slots`, `name`, `description`, `isActive`, `visibility`, `trainingTypeId`, `volumeMode`, `countingMode`, `trainingGoal`, `grid`, `savedSlotCount`.
- Semana escolhida: `rotationWeekChoice` (derivada `rotationWeek` com `clampRotationWeek`), compartilhada por Semana, Comparar, Análises e a faixa "Prévia" (H não tem seletor).
- Estado de rascunho de servidor e de salvamento: `draftUpdatedAt`, `itemIdsFromDraft`, `itemServerIds`, `savedSlotsSnapshot`, `initialized`, `warnings`, `safetyWarnings`, `periodizationSeed`.
- Seleção (novo): item selecionado em W/P, por `localId` de slot e de item; sobrevive à troca de aba e à reordenação.
- Edições pendentes do painel P (novo): o painel só grava no rascunho em tela com Aplicar; Cancelar descarta. Trocar de seleção, de aba ou fechar com alterações pendentes não perde dados em silêncio (confirmar ou manter o rascunho do painel).
- Colapsos: `collapsedSlotIds`, `collapsedItemIds` (persistidos em `localStorage` por modelo via `itemServerIds`), `expandedItemIds` ("Configurações avançadas"), `redundancyOpen`; e, novos, o estado de cada seção recolhível de P.
- Metodologia: `methodologyIntent`, `methodologyTargetGroupIds`.
- Comparar (novo): `comparePair` guarda os dois dias escolhidos como localIds (não como posição, para sobreviver à reordenação); `compareSelection` converte em posição. Com dois dias guardados, completa a escolha se um deles sumiu do modelo; com um chip removido (`removeFromPair`), a escolha fica parcial. Também `compareMode`, `compareView` e `compareWeeksDay`, todos no builder.
- Aba e Configurações (novo, no lugar do estado de `useFloatingPanels`, que não existe mais no frontend): `desktopTab` (aba ativa, abre em Semana) e `settingsView` (sub-vista de S: geral, grade, diagnosticos, historico), ambos no builder para sobreviver à troca de aba. Os cards de Análises não guardam estado de janela.
- Estados efêmeros locais, hoje não persistidos (só podem ser perdidos na troca de aba se nada digitado ficar pendente): lote de % (`SlotBatchPctShortcut`), `open` de `OptionComparison`, dismiss de `RedundancyWarning`, `selectedUserIds` do `AssignTemplateModal`, modais abertos.
- Queries React Query ficam em cache pela mesma `queryKey`; nenhuma requisição nova por aba.
- Troca de modelo (`[id]` de A para B): o estado do editor é limpo (seleção, painel pendente, par do Comparar, pedido de saída e diagnóstico de redundância fechado), e os colapsos em `localStorage` só são gravados para o modelo já hidratado (`hydratedIdRef`, `WorkoutPlanTemplateBuilderClient.tsx:532-547`; limpeza em `:990-1000`).

## 10. Lacunas de dados conhecidas

- Padrão de movimento: **texto superado.** A ADR 0062 (`docs/adr/0062-padrao-de-movimento-canonico.md`) padroniza `exercise_catalog.movement` em 20 rótulos canônicos, com dono em `api/app/domain/movement_patterns.py` (`export_for_frontend`, `UNCLASSIFIED_LABEL`). `GET /equipment-exercises` devolve `exercise_movement` (`api/app/equipment_exercises.py:532`); o builder lê esse campo em `movementByPair` (`WorkoutPlanTemplateBuilderClient.tsx:1104`) e `CompareDays.tsx` usa o valor pronto na vista "Por movimento" (§8.2, #130). Não há heurística por nome nem classificação no cliente. A ADR ainda está com status "Proposta" (2026-12-07); o estado da migração 136 em produção não foi conferido nesta revisão.
- Séries indiretas por slot: confirmado, `frontend/src/lib/methodology-volume-types.ts` não fornece. Por sessão (`MethodologySessionDirectWork`, L67-76) há só `direct_sets`, `direct_exercises` e `technique_equivalent`. Por item (`MethodologyItemGroupShare`, L115-125) há `direct_sets`, `weight`, `is_primary` e `slice_group_*`. No modo ponderado o secundário já entra em `direct_sets` multiplicado por `weight`; só `is_primary` distingue a origem. A aba "Por músculo" mostra o direto como a API entrega e marca o indireto como "indisponível" (nunca zero). Separar o indireto exige campo novo no motor de metodologia (backend), fora deste escopo.
- Não somar séries da metodologia com séries equivalentes da ativação (unidades diferentes; cada painel escreve a sua).
- Alternativas: só conta a opção planejada da posição na semana escolhida (`slotsForRotationWeek`); a prévia e a metodologia já recebem `previewSlots`.
- Item "motor escolhe o exercício" (`FREE_EXERCISE_VALUE`, M101b) não tem nome nem exercício canônico: W e C exibem "motor escolhe" com o grupo, sem inventar nome.

## 11. Checklist do revisor

- Os 132 controles acima têm destino; nenhum some (conferir por arquivo).
- Vista "Por movimento" (#130) consome só `exercise_movement` pronto da API; nenhuma classificação no cliente (§10, ADR 0062).
- Aviso bloqueante continua na ação afetada (Publicar/Salvar rascunho em H; avisos de segurança junto ao campo, em P).
- `readOnly`: fieldset desabilita editores; P e abas respeitam; botões de H seguem as mesmas condições (#9, #10, #12, #124, #125).
- Modelo novo: sem Salvar rascunho, sem Atribuir, sem Duplicar, sem Diagnósticos, sem Histórico (`isNew`).
- Mobile (`!isDesktop`) renderiza o layout atual, sem os componentes novos.
- Nenhum cálculo novo (8.1); metodologia, prévia de ativação e `IntensityDensityTable` seguem as mesmas queries (sem requisição extra).
