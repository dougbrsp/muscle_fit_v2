# Editor desktop de modelos de treino (#460): inventário de controles e destino

Base: `origin/develop`. Só desktop (`isDesktop`, `useMediaQuery('(min-width: 62em)')`, `WorkoutPlanTemplateBuilderClient.tsx:290`). No mobile o layout atual fica intacto: todo controle abaixo continua onde está. Este arquivo é o contrato das próximas tarefas e o checklist do revisor.

Regra dos motores: o redesenho só consome valores prontos (`.claude/CLAUDE.md`, "Motores: fonte única da verdade"; mapa `docs/motores/FONTES_DA_VERDADE.md`; guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`). Os cálculos locais que já existem estão na seção 8.1. O redesenho não os altera nem cria outro.

Abreviações de destino (componentes novos):
- **H** = `DesktopEditorHeader.tsx` (cabeçalho persistente).
- **W** = `WeekOverview.tsx` (aba Semana, lista compacta do ciclo, ~65%).
- **P** = `ItemSidePanel.tsx` (painel "Editar exercício", ~35%, com a seção indicada).
- **C** = `CompareDays.tsx` (aba Comparar, só "Por músculo").
- **S** = `TemplateSettingsView.tsx` (aba Configurações).
- **S/Grade** = vista secundária "Grade" dentro de S, com a grade configurável atual.

Arquivos citados sem pasta ficam em `frontend/src/app/(app)/modelos-treino/[id]/`. `Builder` = `WorkoutPlanTemplateBuilderClient.tsx`. Arquivos em `../` ficam em `modelos-treino/`. Números de linha são da base atual; os marcados com `~` são aproximados.

## 1. Cabeçalho e ações do modelo (Builder)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino no desktop novo |
|---|---|---|---|---|---|
| 1 | Voltar (ActionIcon) | Builder:908 | sempre | `router.push('/modelos-treino')` | H, à esquerda do nome |
| 2 | Título "Novo modelo / Editando: nome / Rascunho gerado (não salvo)" + Badge de versão | Builder:921-930 | novo, salvo, `periodizationSeed`, versão vigente | `name`, `templateQuery.data.current_version` | H: nome do modelo e selo de versão |
| 3 | Subtítulo explicativo dos slots cíclicos | Builder:932 | sempre | texto fixo | S (descrição curta no topo). Sai do cabeçalho |
| 4 | Descartar rascunho (periodização) | Builder:936 | só `periodizationSeed` | `discardDraft` (L860; limpa a seed e vai à lista) | H, ação secundária (menu "mais") |
| 5 | Janelas (reabrir janelas fechadas) | Builder:947 | só desktop | `floatingPanels.reopen(closedPanelIds)`; desabilitado sem janela fechada | H, menu de diagnósticos e prévias |
| 6 | Diagnóstico de volume | Builder:958 | desabilitado se novo ou sem id | `router.push('/diagnostico-volume/{id}')` | H, menu de diagnósticos |
| 7 | Diagnóstico de redundância | Builder:967 | desabilitado se novo ou sem id; `aria-expanded` | `redundancyOpen` (`useDisclosure`, L388) | H, menu de diagnósticos; o painel abre em S, seção Diagnósticos |
| 8 | Atribuir usuários | Builder:976 | desabilitado se novo ou `!itemCtrl.canAssign` | `openAssign` abre o `AssignTemplateModal` | H, ação secundária; modal inalterado |
| 9 | Salvar rascunho | Builder:987 | `!isNew && !readOnly` | `saveDraftMutation` (L731); loading; desabilitado durante publicação | H, sempre visível em qualquer aba |
| 10 | Publicar modelo | Builder:997 | `!readOnly`; no novo é o único (cria v1) | `handleSave` (L839) e `saveMutation` (L789) | H, ação primária, sempre visível |
| 11 | Alerta de somente leitura | Builder:1011 | `showReadOnlyNotice` (L423) | texto novo/salvo | H, faixa abaixo do cabeçalho em qualquer aba |
| 12 | `TemplateDraftBanner` + botão Descartar rascunho (modal de confirmação) | Builder:1022; `TemplateDraftBanner.tsx:28-63` | `!isNew && draftUpdatedAt`; dentro de `fieldset disabled={readOnly}` | `discardDraftMutation` (L759); botão `:33`; confirmar/cancelar `:45-51` | H, faixa persistente sob o cabeçalho; modal inalterado |
| 13 | Alerta "Rascunho ainda não salvo" (periodização) | Builder:1032 | só `periodizationSeed` | texto fixo | H, faixa persistente |
| 14 | Texto "Publique o modelo primeiro para poder atribuí-lo" | Builder:1042 | `isNew && !periodizationSeed` | texto | H, tooltip/aviso junto ao botão Atribuir (#8) |
| 15 | Tela de erro de carga/403 + "Voltar para modelos de treino" | Builder:871-893 | `!isNew && templateQuery.isError` | `forbidden` (403) | Antes do layout (inalterado) |
| 16 | Loader de inicialização | Builder:896 | `!initialized` | `initialized` | Antes do layout (inalterado) |
| 17 | Abas Semana / Comparar / Configurações | (novo) | desktop | estado de aba; abre em Semana | H (novo) |
| 18 | `RotationWeekSelector` (Semana 1/2/3, SegmentedControl) | `RotationWeekSelector.tsx:33`; Builder:1386 | só renderiza se `maxOptions > 1` | `rotationWeek`/`setRotationWeek` (L229-233); `clampRotationWeek`; só prévia | H, visível nas 3 abas; mesmo estado em Semana, Comparar e prévias |

## 2. Metadados e configuração (Builder, Paper de campos)

Hoje no `Paper` de `Builder:1054-1142`, dentro de `<fieldset disabled={readOnly}>`. Tudo vai para S, exceto onde indicado.

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 19 | Nome (`BlurCommitTextInput`, obrigatório) | Builder:1058 | readOnly desabilita | `name`; commit no blur | H (título) e S; um só estado `name` |
| 20 | Ativo/Inativo (Switch) | Builder:1060 | readOnly desabilita | `isActive` | S |
| 21 | Visibilidade (Select público/privado) | Builder:1068 | descrição extra se há atribuições; `visibility=null` no novo (backend aplica default) | `visibility`; `modeloTreinoDefaultVisibility` | S |
| 22 | Descrição (`BlurCommitTextarea`) | Builder:1087 | readOnly desabilita | `description` | S |
| 23 | Meta de ativação associada (Select) | Builder:1094 | só `volumeMode==='percent_budget'` | `trainingTypeId`; `trainingTypesQuery` | S, seção "Volume e ativação" |
| 24 | Modo de volume (Select) | Builder:1107 | sempre | `volumeMode`; `handleVolumeModeChange` (L601) | S |
| 25 | Contagem do volume (Select) | Builder:1117 | só `equipment_series` | `countingMode`; entra no preview de metodologia | S |
| 26 | Objetivo (Select, valores da API) | Builder:1130 | desabilitado até carregar; erro mostra placeholder | `trainingGoal`; `useTrainingGoals` | S |
| 27 | `PeriodizationDraftPanel` (badges, justificativa, fontes) | Builder:1146; `PeriodizationDraftPanel.tsx` | só `periodizationSeed` | só leitura | S, seção própria; selo em H |
| 28 | Alerta "N itens a revisar por segurança" | Builder:1152 | `safetyItemCount > 0` | `safetyWarnings`; `countSlotSafetyWarnings` | H (selo com contagem) + S (detalhe); o aviso por item continua em W e P |
| 29 | Alerta "Cobertura de volume (não bloqueante)" | Builder:1168 | `warnings.length > 0` | `warnings` (vem da API no save) | S, seção Diagnósticos; selo em H |
| 30 | Alerta de erro de grupos musculares | Builder:1262 | `muscleGroupsQuery.isError` | `muscleGroupsQuery` | W (faixa no topo da lista) |

## 3. Grade e ciclo (Builder)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 31 | Select Linhas | Builder:1196 | desabilitado em `legacyOverflow` | `grid.rows`; `resizeGrid` (L561, bloqueia reduzir abaixo dos slots) | S/Grade |
| 32 | Select Colunas | Builder:1206 | idem | `grid.cols`; `resizeGrid` | S/Grade |
| 33 | Recolher todos (slots) | Builder:1216 | desabilitado sem slots | `setAllSlotsCollapsed(true)` (L366) | S/Grade; em W, equivalente age sobre o mesmo `collapsedSlotIds` |
| 34 | Expandir todos (slots) | Builder:1226 | desabilitado sem slots recolhidos | `setAllSlotsCollapsed(false)` | S/Grade; idem em W |
| 35 | Adicionar slot (cabeçalho, Tooltip do motivo) | Builder:1239 | desabilitado se `!slotAddAllowed` | `addSlot` (L554); `addSlotBlockedReason` | W ("Adicionar dia") e S/Grade |
| 36 | Aviso de legado >8 slots | Builder:1255 | `legacyOverflow` | `isLegacyOverflow` | W (faixa) e S/Grade |
| 37 | Células livres "Dia N (livre)" + Adicionar slot | Builder:~1346-1361 | desktop mostra todas as livres; mobile mostra 1 (L552) | `emptyCellCount`; `addSlot` | S/Grade (inalterado); em W, linha final "Adicionar dia" |
| 38 | `DndContext`/`SortableContext`/sensores/`DragOverlay`/`SlotDragPreview` de slots | Builder:1268-1385; `SlotEditor.tsx:153` | readOnly: fieldset desabilita | `handleDragStart/handleDragEnd` (L652); `activeDragSlotId`; `slotAwareCollision` | S/Grade (inalterado); W reordena por setas (#46/#47) e DnD próprio reusando `moveSlot` |
| 39 | Título "Slots do ciclo" e instrução de leitura da grade | Builder:1190 | sempre | texto | S/Grade |
| 40 | Estado vazio "Nenhum slot configurado" | Builder:1372 | `slots.length===0` | texto | W (estado vazio com botão adicionar) |
| 41 | Dica "slots descanso só aceitam cardio" + Tooltip de 3 priorizados | Builder:1378 | sempre | texto | W (rodapé) e S/Grade |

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
| 109 | `MethodologyVolumePanel` (Select Intenção declarada; MultiSelect Grupos-alvo; tabela) | `../MethodologyVolumePanel.tsx:77,91`; Builder:1395 | todos os modos; erro e vazio tratados no painel | `methodologyIntent`, `methodologyTargetGroupIds`; `useMethodologyVolumeQuery` | S, seção "Metodologia de volume" (recolhida por padrão) |
| 110 | `IntensityDensityTable` | `../IntensityDensityTable.tsx`; Builder:1415 | com preview | `intensityDensityRows` (cálculo local, ver 8.1) | S, seção "Intensidade × Densidade" |
| 111 | Prévia de ativação semanal, grupos primários (`WeeklyActivationPreviewTable`, `primary_equivalent`) | `../WeeklyActivationPreviewTable.tsx`; Builder:1427 | sempre | `previewSlots`, `volumeMode`, `trainingTypeId` | S, seção "Prévias" |
| 112 | Prévia de ativação semanal completa | Builder:1438 | sempre | idem | S, seção "Prévias" |
| 113 | Janela flutuante "Séries por grupo" | `../WeeklySetsFloatingPanel.tsx`; Builder:1455 | só desktop e `equipment_series`; `floatingPanels.isClosed` | `methodologyVolumeQuery`; `useFloatingPanels` | Mantida flutuante (inalterada); reabrir em H (#5) |
| 114 | Janela flutuante "Ativação por participação" | `../RoleActivationFloatingPanel.tsx`; Builder:1464 | só desktop | `activationPreviewQuery` | Idem |
| 115 | Janela flutuante "Intensidade × Densidade" | `../IntensityDensityFloatingPanel.tsx`; Builder:1473 | só desktop | `intensityDensityRows` | Idem |
| 116 | `RedundancyDiagnosticPanel` (diagnóstico do modelo salvo; loading, erro, pares) | `RedundancyDiagnosticPanel.tsx:115`; Builder:1009 | só `redundancyOpen && !isNew && numericId` | `fetchRedundancyDiagnostic` (API) | S, seção Diagnósticos, aberto pelo #7 |
| 117 | `TemplateVersionHistoryPanel`: Switch "Mostrar arquivadas", Ver, Reverter, Arquivar, Desarquivar | `TemplateVersionHistory.tsx:269,119,129,140,152`; Builder:1482 | só `!isNew && numericId`; ações exigem `canManage` (= `itemCtrl.canWrite`); aviso se há rascunho | `archiveMutation` (L220), `revertMutation` (L237) | S, seção "Histórico de versões" |
| 118 | Modais de reverter (confirmação, aviso de rascunho descartado) e de ver versão (`TemplateVersionSummary`) | `TemplateVersionHistory.tsx:303,323,337,343,352`; `TemplateVersionSummary.tsx` | confirmar/cancelar | `confirming`, `viewingId`; `onReverted` recarrega o builder (Builder:~1488: `forgetDraft`, `setInitialized(false)`) | S (modais inalterados); `onReverted` continua ligado ao Builder |
| 119 | Alerta "Reversão bloqueada" | `TemplateVersionHistory.tsx:173` | erro de reversão | `revertError` | S (inalterado) |
| 120 | `AssignTemplateModal` (MultiSelect Usuários, Atribuir, encerrar atribuição, "Seguindo hoje", "Já seguiram") | `../AssignTemplateModal.tsx:112-224`; Builder:1503 | só `!isNew && numericId`; `assignOpened` | `openAssign`/`closeAssign`; `onAssigned` invalida a query do modelo | H (aberto pelo #8; modal inalterado) |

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

## 9. Estados que precisam sobreviver à troca de aba

Todos moram no `WorkoutPlanTemplateBuilderClient` (pai das abas). Nenhuma aba mantém estado próprio nem desmonta o pai com perda. As abas só trocam a vista.

- Rascunho em tela: `slots`, `name`, `description`, `isActive`, `visibility`, `trainingTypeId`, `volumeMode`, `countingMode`, `trainingGoal`, `grid`, `savedSlotCount`.
- Semana escolhida: `rotationWeekChoice` (derivada `rotationWeek` com `clampRotationWeek`), compartilhada por Semana, Comparar, prévias e H.
- Estado de rascunho de servidor e de salvamento: `draftUpdatedAt`, `itemIdsFromDraft`, `itemServerIds`, `savedSlotsSnapshot`, `initialized`, `warnings`, `safetyWarnings`, `periodizationSeed`.
- Seleção (novo): item selecionado em W/P, por `localId` de slot e de item; sobrevive à troca de aba e à reordenação.
- Edições pendentes do painel P (novo): o painel só grava no rascunho em tela com Aplicar; Cancelar descarta. Trocar de seleção, de aba ou fechar com alterações pendentes não perde dados em silêncio (confirmar ou manter o rascunho do painel).
- Colapsos: `collapsedSlotIds`, `collapsedItemIds` (persistidos em `localStorage` por modelo via `itemServerIds`), `expandedItemIds` ("Configurações avançadas"), `redundancyOpen`; e, novos, o estado de cada seção recolhível de P.
- Metodologia: `methodologyIntent`, `methodologyTargetGroupIds`.
- Comparar (novo): os dois dias escolhidos (exatamente 2 slots), preservados ao voltar para a aba; se um for removido ou reordenado, reajustar sem deixar número de outra seleção na tela.
- Janelas flutuantes: estado de `useFloatingPanels` (fechada/posição), independente da aba.
- Estados efêmeros locais, hoje não persistidos (só podem ser perdidos na troca de aba se nada digitado ficar pendente): lote de % (`SlotBatchPctShortcut`), `open` de `OptionComparison`, dismiss de `RedundancyWarning`, `selectedUserIds` do `AssignTemplateModal`, modais abertos.
- Queries React Query ficam em cache pela mesma `queryKey`; nenhuma requisição nova por aba.

## 10. Lacunas de dados conhecidas

- Padrão de movimento: não há padrão canônico. `exercise_catalog` tem `movement: string | null` (texto livre, `frontend/src/lib/exercise-catalog-admin-types.ts:49`) e `biomechanical_pattern`, mas nenhum está em `EquipmentExerciseLink` nem em `workout-plan-templates-types.ts`, e o texto não é enum. Por decisão do usuário, "Por movimento" fica ADIADO; Comparar traz só "Por músculo". Não inventar heurística nem classificar por nome.
- Séries indiretas por slot: confirmado, `frontend/src/lib/methodology-volume-types.ts` não fornece. Por sessão (`MethodologySessionDirectWork`, L67-76) há só `direct_sets`, `direct_exercises` e `technique_equivalent`. Por item (`MethodologyItemGroupShare`, L115-125) há `direct_sets`, `weight`, `is_primary` e `slice_group_*`. No modo ponderado o secundário já entra em `direct_sets` multiplicado por `weight`; só `is_primary` distingue a origem. A aba "Por músculo" mostra o direto como a API entrega e marca o indireto como "indisponível" (nunca zero). Separar o indireto exige campo novo no motor de metodologia (backend), fora deste escopo.
- Não somar séries da metodologia com séries equivalentes da ativação (unidades diferentes; cada painel escreve a sua).
- Alternativas: só conta a opção planejada da posição na semana escolhida (`slotsForRotationWeek`); a prévia e a metodologia já recebem `previewSlots`.
- Item "motor escolhe o exercício" (`FREE_EXERCISE_VALUE`, M101b) não tem nome nem exercício canônico: W e C exibem "motor escolhe" com o grupo, sem inventar nome.

## 11. Checklist do revisor

- Os 120 controles acima têm destino; nenhum some (conferir por arquivo).
- Aviso bloqueante continua na ação afetada (Publicar/Salvar rascunho em H; avisos de segurança junto ao campo, em P).
- `readOnly`: fieldset desabilita editores; P e abas respeitam; botões de H seguem as mesmas condições (#9, #10, #12).
- Modelo novo: sem Salvar rascunho, sem Atribuir, sem Diagnósticos, sem Histórico (`isNew`).
- Mobile (`!isDesktop`) renderiza o layout atual, sem os componentes novos.
- Nenhum cálculo novo (8.1); metodologia, prévia de ativação e `IntensityDensityTable` seguem as mesmas queries (sem requisição extra).
