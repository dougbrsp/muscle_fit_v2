# Editor desktop de modelos de treino (#460): inventário de controles e destino

Base: `origin/develop`. Só desktop (`isDesktop`, `useMediaQuery('(min-width: 62em)')`, `WorkoutPlanTemplateBuilderClient.tsx:319` no worktree; `:290` na base). No mobile o layout atual fica intacto: todo controle abaixo continua onde está. Este arquivo é o contrato das próximas tarefas e o checklist do revisor.

Estado desta versão: fatia B3 da #494 (painel `ItemSidePanel`: aplicação automática, Desfazer, seções de P), conferida no código do worktree `C:\muscle_fit-wt\painel-494`, branch `feat/editor-painel-494`. Os destinos são os que o código entrega hoje. Fatias: B1 (cabeçalho, abas, Análises e Configurações) entregue; B2 (Semana) entregue; B3 (painel P) entregue. Fase 1 da #494 concluída.

Nota B2 (#494): B2 entregue. Nota B3 (#494): B3 entregue; Fase 1 da #494 concluída. Pendências e decisões em aberto de B2 e B3 estão na seção 12.

Nota #499, fatia 2 (conferida no worktree `C:\muscle_fit-wt\avancado2-499`): a Lista da Semana ganhou resumo e selos do bloco, faixa de fadiga, selo Priorizado, redundância por dia, "Detalhes do dia" desabilitado em leitura e Desfazer sem item; a remoção pela lixeira usa modal; Voltar e Diagnóstico passam por `guardedLeave`. A Edição avançada ganhou grid, alerta de leitura e a correção de aquecimento e ajuste (§12 e §13).

Números de linha: os de `WeekOverview.tsx`, `weekOverviewModel.ts`, `SlotEditor.tsx` (trechos 440-682), `TemplateSettingsView.tsx` e `WorkoutPlanTemplateBuilderClient.tsx` foram conferidos na B2, no worktree. Os de `ItemSidePanel.tsx`, `itemSidePanelState.ts`, `ItemEditForm.tsx`, `itemEditFormModel.ts`, `RpePerSetField.tsx` e do Builder usado pelo painel (Desfazer, flush, remoção) foram conferidos na B3, no worktree `painel-494`. Os demais são da B1 ou da base e não foram reconferidos na B2; os marcados com `~` são aproximados.

Regra dos motores: o redesenho só consome valores prontos (`.claude/CLAUDE.md`, "Motores: fonte única da verdade"; mapa `docs/motores/FONTES_DA_VERDADE.md`; guarda `api/tests/unit/test_guarda_fontes_da_verdade.py`). Os cálculos locais que já existem estão na seção 8.1. O redesenho não os altera nem cria outro.

Abreviações de destino (componentes novos):
- **H** = `DesktopEditorHeader.tsx` (cabeçalho persistente, com as abas).
- **W** = vista Lista da Semana (`WeekOverview.tsx`: um card por dia, ~65%).
- **G** = Semana › Grade (`slotGridPaper` do builder, grade de slots com `SlotEditor`; alterna com a Lista pelo toggle "Vista da semana").
- **P** = `ItemSidePanel.tsx` (painel "Editar exercício", ~35%, com a seção indicada).
- **C** = aba Comparar (`CompareDays.tsx`; a vista "Entre semanas" fica em `CompareWeeks.tsx`).
- **A** = aba Análises (`AnalysesView.tsx`).
- **S** = aba Configurações (`TemplateSettingsView.tsx`), com sub-vistas **S › Geral**, **S › Grade**, **S › Diagnósticos** e **S › Histórico de versões**. `S/Grade` = S › Grade (só Linhas, Colunas e o alerta de legado; não é a grade de slots, que é G).

Arquivos citados sem pasta ficam em `frontend/src/app/(app)/modelos-treino/[id]/`. `Builder` = `WorkoutPlanTemplateBuilderClient.tsx`. Arquivos em `../` ficam em `modelos-treino/`. Números de linha são do worktree quando citados como tal; os demais são da base ou da B1.

## 1. Cabeçalho e ações do modelo (Builder)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino no desktop novo |
|---|---|---|---|---|---|
| 1 | Voltar (ActionIcon) | Builder:908 | sempre | `router.push('/modelos-treino')` | H, à esquerda do nome |
| 2 | Título "Novo modelo / Editando: nome / Rascunho gerado (não salvo)" + Badge de versão | Builder:921-930 | novo, salvo, `periodizationSeed`, versão vigente | `name`, `templateQuery.data.current_version` | H: nome editável inline (mesmo `name`), selo de versão ao lado, até 2 linhas. "Editando:" saiu do texto; o placeholder é "Novo modelo de treino" ou "Rascunho gerado (não salvo)" (periodização) |
| 3 | Subtítulo explicativo dos slots cíclicos | Builder:932 | sempre | texto fixo | S, descrição curta no topo de Configurações (acima das sub-vistas). Sai do cabeçalho |
| 4 | Descartar rascunho (periodização) | Builder:936 | só `periodizationSeed` | `discardDraft` (L860; limpa a seed e vai à lista) | Mais ações (item direto, sem modal, como no código) |
| 5 | Janelas (reabrir janelas fechadas) | Builder:947 | só desktop | `floatingPanels.reopen(closedPanelIds)` (base) | Eliminado no desktop: não há botão nem estado de janela. O conteúdo virou cards em A (#113-#115) |
| 6 | Diagnóstico de volume | Builder:958 | desabilitado se novo ou sem id | `openVolumeDiagnostic`: `window.open('/diagnostico-volume/{id}/', '_blank', 'noopener')` | Mais ações e S › Diagnósticos; abre em nova aba |
| 7 | Diagnóstico de redundância | Builder:967 | desabilitado se novo ou sem id; `aria-expanded` | `redundancyOpen` (`useDisclosure`, L388); `toggleRedundancyInSettings` (Builder:1831-1842) | Mais ações, que leva a S › Diagnósticos (painel abre lá). O botão de S › Diagnósticos (`toggleRedundancy`) abre e fecha o mesmo painel |
| 8 | Atribuir usuários | Builder:976 | desabilitado se novo ou `!itemCtrl.canAssign` | `openAssign` abre o `AssignTemplateModal` | Mais ações; modal inalterado |
| 9 | Salvar rascunho | Builder:987 | `!isNew && !readOnly` | `saveDraftMutation` (L731) via `requestSave('draft')`; loading; desabilitado durante publicação | H, em todas as abas; oculto em modelo novo e em leitura |
| 10 | Publicar modelo | Builder:997 | `!readOnly`; no novo é o único (cria v1) | `requestSave('publish')` → `handleSave` (L839) e `saveMutation` (L789) | H, ação primária, em todas as abas |
| 11 | Alerta de somente leitura | Builder:1011 | `showReadOnlyNotice` (Builder:443) | `readOnlyNotice` | Faixa abaixo do cabeçalho em todas as abas. O ponto de H mostra "Somente leitura" (#122) |
| 12 | `TemplateDraftBanner` + botão Descartar rascunho (modal de confirmação) | Builder:1022; `TemplateDraftBanner.tsx:28-63` | `!isNew && draftUpdatedAt` | `draftBanner` (só renderizado no mobile) | Desktop: o banner sai do layout. O estado vai para o ponto de H (tooltip com a data do rascunho). "Descartar rascunho" vai para Mais ações e usa o mesmo modal (`DiscardTemplateDraftModal`, `TemplateDraftBanner.tsx`) |
| 13 | Alerta "Rascunho ainda não salvo" (periodização) | Builder:1032; `periodizationAlert` (Builder:1306) | só `periodizationSeed` | texto fixo | Faixa abaixo do cabeçalho em todas as abas (não está dentro de H) |
| 14 | Texto "Publique o modelo primeiro para poder atribuí-lo" | Builder:1042; item de Mais ações | `isNew && !periodizationSeed` | texto | Mais ações, como texto do item "Atribuir usuários" |
| 15 | Tela de erro de carga/403 + "Voltar para modelos de treino" | Builder:871-893 | `!isNew && templateQuery.isError` | `forbidden` (403) | Antes do layout (inalterado) |
| 16 | Loader de inicialização | Builder:896 | `!initialized` | `initialized` | Antes do layout (inalterado) |
| 17 | Abas: Semana / Comparar / Análises / Configurações | `DesktopEditorHeader.tsx` (SegmentedControl); Builder (`desktopTab`, `changeDesktopTab`, Builder:984-986) | desktop | estado de aba no builder; abre em Semana; troca passa por `guardedLeave` | H (4 abas) |
| 18 | `RotationWeekSelector` (Semana 1/2/3, SegmentedControl) | `RotationWeekSelector.tsx:23-70`; Builder:1950-1952 (`compactWeekSelector`) | só renderiza se `maxOptions > 1` | `rotationWeek`/`setRotationWeek` (L229-233); `clampRotationWeek`; só prévia | Fora de H. Faixa "Prévia: Semana N" no topo de Semana (Lista e Grade), Comparar e Análises, com o mesmo `rotationWeek`. Não aparece em Configurações |

### 1.1 Controles novos do cabeçalho (#494, B1)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 121 | Botão "Mais ações" (menu) | Builder, `desktopActions` (Builder:1845) | sempre no desktop | `Menu` do Mantine | H, à direita, depois de Salvar rascunho e Publicar |
| 122 | Ponto de estado + rótulo (Salvo / Alterações não salvas / Rascunho não publicado / Somente leitura) | `DesktopEditorHeader.tsx` (`StatusDot`); `editorHeaderModel.ts` (`editorStatus`, `EDITOR_STATUS_LABEL`) | sempre no desktop | `editorStatus({ readOnly, isNew, dirty, hasServerDraft })`; prioridade: leitura > não salvo > rascunho no servidor > salvo | H, após o título. O rótulo fica sempre visível na linha; o tooltip mostra a data do rascunho quando há, e fica desabilitado sem ela |
| 123 | Editar nome (ícone de lápis) | `DesktopEditorHeader.tsx` (`aria-label="Editar nome do modelo"`) | `!readOnly` | `setEditingName`; commit em `setName` (mesmo `name` de S › Geral) | H, ao lado do título |
| 124 | Duplicar modelo | Builder, `duplicateMutation` (~L975); `editorHeaderModel.ts` (`duplicateBlockedReason`) | `itemCtrl.canDuplicate`; desabilitado se modelo novo, com alterações pendentes ou sem id | `POST /workout-plan-templates/{id}/duplicate`; ao sucesso, abre a cópia | Mais ações |
| 125 | Descartar alterações (+ modal de confirmação) | Builder, `discardChanges` (Builder:1035-1043) e Modal "Descartar alterações" (Builder:2288-2303) | `!readOnly`; desabilitado sem alterações (`dirty`) ou em modelo novo sem seed | rehidrata do último carregado ou salvo (`setInitialized(false)`); também limpa seleção, pendência do painel, par do Comparar, pedido de saída e redundância (§9) | Mais ações; modal próprio |

## 2. Metadados e configuração (Builder, Paper de campos)

Hoje no `Paper` de `Builder:1054-1142`, dentro de `<fieldset disabled={readOnly}>`. Na B1 o bloco `metadataGrid` é renderizado em S › Geral (Builder:2197-2200). Os campos abaixo vão para S › Geral, exceto onde indicado.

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
| 28 | Alerta "N itens a revisar por segurança" | Builder:1152 | `safetyItemCount > 0` | `safetyWarnings`; `countSlotSafetyWarnings` | H (selo com contagem, `desktopBadges`); S › Diagnósticos (alerta completo). O aviso por item continua em W, G e P |
| 29 | Alerta "Cobertura de volume (não bloqueante)" | Builder:1168 | `warnings.length > 0` | `warnings` (vem da API no save) | H (selo "Cobertura: N avisos"); S › Diagnósticos (alerta completo) |
| 30 | Alerta de erro de grupos musculares | Builder:1972 (Semana, faixa em `weekView`, acima de Lista e Grade) e Builder:1538 (dentro de G) | `muscleGroupsQuery.isError` | `muscleGroupsQuery` | Semana (Builder:1972). O alerta de G (Builder:1538) repete o mesmo aviso no modo Grade (§12) |

## 3. Grade e ciclo (Builder, Semana › Grade = G)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 31 | Select Linhas | `gridLayoutSelects`: Builder:1492 (G) e Builder:2264 (S/Grade) | desabilitado em `legacyOverflow` | `grid.rows`; `resizeGrid` (L561, bloqueia reduzir abaixo dos slots) | G (Builder:1492) e S/Grade (Builder:2264) |
| 32 | Select Colunas | idem (Builder:1492 e 2264) | idem | `grid.cols`; `resizeGrid` | G e S/Grade |
| 33 | Recolher todos (slots) | Builder:1498 | desabilitado sem slots | `setAllSlotsCollapsed(true)` (Builder:386) | G. A Lista não recolhe dias (ver #44/#45) |
| 34 | Expandir todos (slots) | Builder:1508 | desabilitado sem slots recolhidos | `setAllSlotsCollapsed(false)` | G |
| 35 | Adicionar slot (G, Builder:1516, Tooltip do motivo) e "Adicionar dia" (W, `WeekOverview.tsx:410-418`, Tooltip do motivo) | Builder:1513-1527; `WeekOverview.tsx:410-418` | desabilitado se `!slotAddAllowed` / `!canAddSlot` | `addSlot` (L554); `addSlotBlockedReason`; a Lista recebe `onAddSlot={addSlot}` (Builder:2019) | G e W (mesmo handler; o rótulo da Lista é "Adicionar dia") |
| 36 | Aviso de legado >8 slots | Builder:1531 (G), Builder:1985 (W, só Lista) e Builder:2257 (S/Grade) | `legacyOverflow` | `isLegacyOverflow` | G, W (faixa acima da lista) e S/Grade (o insumo pede só S/Grade; ver §12) |
| 37 | Células livres "Dia N (livre)" + Adicionar slot | Builder:1606-1616 (G) | desktop mostra todas as livres; mobile mostra 1 (`emptyCellCount`, Builder:599) | `emptyCellCount`; `addSlot` | G (inalterado). A Lista não mostra células livres |
| 38 | `DndContext`/`SortableContext`/sensores/`DragOverlay`/`SlotDragPreview` de slots | Builder:1544-1639 (dentro de G); `SlotEditor.tsx` | readOnly: fieldset desabilita | `handleDragStart/handleDragEnd` (L652); `activeDragSlotId`; `slotAwareCollision` | G (arraste de dia pela alça, #42). A Lista não arrasta dias: move pelo menu "•••" do dia (#46/#47). A Lista arrasta itens (#62) com o mesmo `handleDragEnd` (Builder:1998-2002) |
| 39 | Título "Slots do ciclo" e instrução de leitura da grade | Builder:1484-1488 | sempre | texto | G |
| 40 | Estado vazio "Nenhum slot configurado ainda. Use "Adicionar slot"..." | Builder:1641-1645 | `slots.length===0` | texto | G (texto original). A Lista tem estado vazio próprio: "Nenhum dia no ciclo ainda." (`WeekOverview.tsx:404-406`) |
| 41 | Dica "slots do tipo descanso só podem ter itens de cardio" (Tooltip "No máximo 3 itens por slot podem ser marcados como priorizados") | Builder:1647-1652 | sempre | texto | G, também no mobile. Não aparece na Lista (insumo). O texto do código é só o da regra de descanso; não há menção a Configurações › Grade |

## 4. Slot (`SlotEditor.tsx`, G) e dia na Lista (W)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 42 | Alça de arraste do dia | `SlotEditor.tsx:347` | readOnly desabilita | `slotHandle`; `useSortable` | G (alça do dia, insumo #42). W: sem alça de dia; "Mover para cima" e "Mover para baixo" no menu "•••" do dia (`WeekOverview.tsx:298-305`) |
| 43 | Badge "Dia N" | `SlotEditor.tsx:349` | só expandido | `slotIndex` | G (inalterado). W: cabeçalho do card com `D1` (`dayLabel`, `WeekOverview.tsx:256-258`). A Lista usa "D1", não "Dia N" (insumo conferido: texto diverge) |
| 44 | Recolher/expandir todos os cards do slot | `SlotEditor.tsx:358` | slot aberto com itens | `onSetItemsCollapsed`; `cardsCollapsed` | G (estado de exibição, insumo). W: não tem; os cards de itens ficam sempre abertos |
| 45 | Recolher/expandir slot | `SlotEditor.tsx:371` | sempre | `collapsedSlotIds`; `toggleSlotCollapsed` (L357) | G (estado de exibição, insumo). W: não tem |
| 46 | Mover para cima | `SlotEditor.tsx:382` | desabilitado no 1º | `moveSlot(-1)` (L578) | G. W: "Mover para cima" no menu "•••" do dia (`WeekOverview.tsx:298-301`), desabilitado no 1º |
| 47 | Mover para baixo | `SlotEditor.tsx:392` | desabilitado no último | `moveSlot(1)` | G. W: "Mover para baixo" no menu "•••" do dia (`WeekOverview.tsx:302-305`), desabilitado no último |
| 48 | Remover slot | `SlotEditor.tsx:402` | readOnly desabilita | `removeSlot` (L574) | G. W: "Remover dia" no menu "•••" (`WeekOverview.tsx:316-318`); com itens, pede confirmação no modal "Remover dia" (`removeWeekSlot`, Builder:1092-1096; modal Builder:2272-2287) |
| 49 | Nome do slot (`BlurCommitTextInput`) | `SlotEditor.tsx:418` | só expandido | `onChangeSlot({name})`; `updateSlot` (L586) | G. W: edição inline no card (`BlurCommitTextInput`, `WeekOverview.tsx:265-276`), com o mesmo `updateSlot` |
| 50 | Tipo do slot (Normal / Descanso) | `SlotEditor.tsx:432` | só expandido | `slot_type`; `SLOT_TYPE_OPTIONS` (`workout-plan-templates-types.ts:532-535`: Normal, Descanso) | G. W: SegmentedControl Normal/Descanso no cabeçalho do card (`WeekOverview.tsx:281-287`) |
| 51 | Dia da semana, informativo (Select limpável) | `SlotEditor.tsx:440` (`WeekdaySelect`, `SlotEditor.tsx:618-631`) | só expandido | `weekday` | G. W: dentro de "Detalhes do dia" (`SlotDayDetails`, `SlotEditor.tsx:659-682`, via `renderDayDetails`, Builder:2024-2033). Não vira dia fixo do calendário. Some em `readOnly` (§12) |
| 52 | Badge "N itens a revisar" do slot | `SlotEditor.tsx:443-449` | `safetyWarningCount>0` | `countSlotSafetyWarnings` | G (insumo: só na Grade). W: não há selo por dia; cada linha tem o seu selo de aviso (#83) |
| 53 | Alerta "Slot sem exercícios, é descanso?" + Marcar como descanso | `SlotEditor.tsx:451-458` (`MarkRestAlert`, `:634-653`) | `isNormalSlotWithoutItems` | `onChangeSlot({slot_type:'descanso'})` (#318) | G. W: dentro de "Detalhes do dia" (`SlotDayDetails`, `SlotEditor.tsx:675`), recolhido por padrão e fora de `readOnly` |
| 54 | `SlotBatchPctShortcut` (Min % lote, Max % lote, Aplicar) | `SlotBatchPctShortcut.tsx:46,56,66`; `SlotEditor.tsx:460` e `SlotDayDetails` (`SlotEditor.tsx:676`) | só `supportsBatchPct(volumeMode)` (`percent_budget`) | `applyBatchPctToSlot` (L699); rascunho do lote local, não salvo | G e W ("Detalhes do dia") |
| 55 | `SlotGoalShortcut` "Objetivo do dia" (Select + badges) | `SlotEditor.tsx:578-616` (função); uso em `SlotEditor.tsx:462-469` e `SlotDayDetails` (`:677-679`) | `trainingGoals`, slot não descanso e algum item aceita objetivo | `applySlotGoal` grava item a item | G e W ("Detalhes do dia"). Some em `readOnly` (§12) |
| 56 | `SlotTotalTime` (tempo total estimado, Tooltip com detalhe) | `SlotTotalTime.tsx:13`; `SlotEditor.tsx:473` | só `equipment_series` e com itens (`showsSlotTime`, `weekOverviewModel.ts:109`) | `estimateSlotTime` (cálculo local, ver 8.1) | G. W: no cabeçalho do card (`WeekOverview.tsx:289`) e na faixa de totais (#134) |
| 57 | `SlotCollapsedSummary` (nome, tipo, avisos, séries por grupo, tempo) | `SlotEditor.tsx:73` | slot recolhido (só G) | `groupSets` (useMemo), `collapsedTotalSeconds` | G. W: linha "N exercícios · M séries de trabalho prescritas" (`daySummary`/`daySummaryText`, `WeekOverview.tsx:323-327`) |
| 58 | Adicionar equipamento | `SlotEditor.tsx:560` | `equipment_series`; desabilitado em descanso | `addItem('equipment')` (L590) | G. W: item "Exercício" do menu "Exercício" do dia (`WeekOverview.tsx:371-372`); desabilitado em descanso |
| 59 | Adicionar grupo muscular | `SlotEditor.tsx:571` | `percent_budget`; desabilitado em descanso | `addItem('muscle_group')` | G. W: item "Grupo muscular" do menu "Exercício" (`WeekOverview.tsx:373-376`); desabilitado em descanso |
| 60 | Adicionar cardio | `SlotEditor.tsx:582` | ambos os modos | `addItem('cardio')` | G. W: item "Cardio" do menu "Exercício" (`WeekOverview.tsx:378`); habilitado em descanso |
| 61 | "Nenhum item neste slot ainda" | `SlotEditor.tsx:544` | slot sem itens | texto | G. W: "Dia sem exercícios." (`WeekOverview.tsx:346-348`), fora de dia de descanso |
| 62 | `SortableItem` (DnD de itens, alça) | `SlotEditor.tsx` (`SortableItem`); W: `sortable.tsx`, `WeekOverview.tsx:349-361` | readOnly desabilita | `handleDragEnd` (Builder:652) | G (reordenar itens, mesmo handler). W: alça da linha (`DragHandle`, `WeekOverview.tsx:144-148`) com o mesmo `handleDragEnd`; setas subir/descer da linha (#139) |
| 63 | `RedundancyWarning` (alerta "Exercício parecido neste dia" + Dispensar) | `RedundancyWarning.tsx:61,105`; `SlotEditor.tsx:525` | só `equipment_series` | `previewRedundancy` (API, debounce); dismiss local | G, inalterado (insumo #63). W: por dia, após a lista, só em `equipment_series` (`WeekOverview.tsx:413`, mesmo componente da Grade; fatia 2 da #499). O texto cita "exercício N", que a Lista não numera (§12) |

## 5. Item de equipamento (`EquipmentSeriesItemCard.tsx`, modo `equipment_series`)

Hoje o card tem estado recolhido (`ItemCollapsedSummary`) e expandido. No desktop novo, a linha recolhida é a de W (`ItemRow`) e o expandido vai para o painel P (entregue na B3). G mantém o card expandido.

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 64 | `ItemCollapsedSummary` (resumo, selos, faixa de fadiga, "+N opções") | `ItemCollapsedSummary.tsx:37`; `EquipmentSeriesItemCard.tsx:270` | item recolhido | `collapsedItemIds`; `otherOptionsBadgeText`; `cardioShortDescribe` | G (resumo do card recolhido; Aquecimento e Ajuste seguem o dono `prepBlockTargetSets`, §57.4 do mapa). W: linha do exercício (`ItemRow`, `WeekOverview.tsx:105-242`): título, selo "Opção N de M" com tooltip das alternativas (`rotationBadgeText`, `WeekOverview.tsx:183-198`), resumo (`prescriptionSummary`) |
| 65 | `ItemCollapseToggle` | `ItemCollapsedSummary.tsx:~66`; `EquipmentSeriesItemCard.tsx:318,380` | sempre | `onToggleItemCollapsed` | G. Some em W (linha sempre compacta); o estado persistido continua gravado |
| 66 | Alça de arraste do item | `EquipmentSeriesItemCard.tsx:347` | readOnly desabilita | `dragHandle` | G; W (alça da linha, `WeekOverview.tsx:144-148`) |
| 67 | Badge número do item | `EquipmentSeriesItemCard.tsx:349` | sempre | `itemIndex` | G. W: não mostrado na B2 (pendência, §12) |
| 68 | Miniatura/foto do equipamento (abre lightbox) | `EquipmentSeriesItemCard.tsx:351` | só com `equipment_id` | `lightbox`; `equipmentPhotoUrl` | W: miniatura da linha (`EquipmentPhoto`, `WeekOverview.tsx:169-172`), sem lightbox. P, cabeçalho do painel, com lightbox |
| 69 | Grupo muscular (Select; troca zera equipamento, exercício e alternativas) | `EquipmentSeriesItemCard.tsx:363` | sempre | `muscle_group_id` | P, à vista; G. W: nome do grupo no título quando o item só tem grupo (`WeekOverview.tsx:124`) |
| 70 | Equipamento — Exercício (Select; opção "O motor escolhe o exercício", M101b) | `EquipmentSeriesItemCard.tsx:386` | desabilitado sem grupo | `pairs` (`GET /equipment-exercises`); `pairSelectionPatch`; `FREE_EXERCISE_PATCH` | P, à vista; G. W: título com o exercício do par (`pairName`) ou, sem par, o grupo com o selo `ENGINE_PICKS_LABEL` (`WeekOverview.tsx:178-182`, #135) |
| 71 | Erro de carga de equipamentos | `EquipmentSeriesItemCard.tsx:554` | `equipmentOptionsQuery.isError` | alerta | P; G |
| 72 | `ItemAlternatives` (opções, mover esquerda/direita, remover, adicionar opção, sequência da rotação) | `ItemAlternatives.tsx:113,123,134,163` | só equipamento; opções do mesmo grupo | `onUpdate({alternatives})`; `MAX_ALTERNATIVE_OPTIONS`; `optionForWeek` | P, seção "Alternativas"; G. W: só o selo "Opção N de M" com tooltip das demais opções (`WeekOverview.tsx:183-198`) |
| 72a (#507) | Bloco recolhível "Parâmetros desta opção" das opções 2 e 3 (`OptionParams`): Séries, RPE (texto), Descanso (s), Medida (a lista inclui "Tempo" só quando a própria opção já é por tempo), Janela (s, opcional; só quando a medida efetiva é máximo de repetições). Cada campo tem `aria-label` "<campo> da opção N". Campo vazio herda do item (placeholder "herda do item: …"); botão "Herdar do item" (`inheritOptionPatch`); trocar a medida para algo que não seja máximo de repetições zera a janela da opção (`optionParamPatch`). Mover ou remover opção pelas setas ou pela lixeira (`moveOptionPatch`, `removeOptionPatch`, `applyOrWarn`) que mudaria a prescrição de outro exercício não é aplicado: aparece o aviso "Não dá para mover/remover esta opção sem mudar a prescrição de outro exercício…"; texto "O número de repetições vem da progressão." | `ItemAlternatives.tsx` (`OptionParams`, `optionParamPatch`, `inheritOptionPatch`) | P, seção "Alternativas", dentro de cada opção 2 e 3; G. W: sem editor de parâmetros (só o selo "Opção N de M"); séries e tempo do card do dia e do total da semana seguem a opção da semana (`WeekOverview.tsx` passa `rotationWeek` a `daySummary`, `weekTotals` e `SlotTotalTime`). Mobile: sem mudança (`ItemAlternatives` não é importado em `src/mobile`). Resumo de versão: `TemplateVersionSummary.tsx` (via `buildVersionSummary`, pelo `alternativesDetail` de `template-version-summary.ts`) lista cada alternativa com os parâmetros preenchidos entre colchetes; só os campos próprios aparecem, os herdados do item não |
| 73 | `OptionComparison` (Button abre Collapse com comparação de opções) | `OptionComparison.tsx:108,118` | há mais de uma opção | `previewRedundancy` por opção (API); `open` local | P, seção "Alternativas"; G |
| 74 | `ItemGoalSelect` (Objetivo do item) | `ItemGoalSelect.tsx:26`; `EquipmentSeriesItemCard.tsx:430` | `trainingGoals` carregado | `training_goal` (override do modelo) | P, à vista; G |
| 75 | Medida (Select reps/tempo/máx. reps) | `EquipmentSeriesItemCard.tsx:438` | sempre | `measure`; `measureChangePatch`; `normalizeMeasure` | P, à vista; G. W: medida no resumo (`itemMeasureSummary`, `prescriptionSummary`) |
| 76 | Séries de trabalho (NumberInput) | `EquipmentSeriesItemCard.tsx:448` | sempre | `sets_count` | P, à vista; G. W: "N × reps" no resumo (`prescriptionSummary`, `WeekOverview.tsx:128`) |
| 77 | Reps | `EquipmentSeriesItemCard.tsx:457` | `repBased` | `reps_target` (texto) | P, à vista; G |
| 78 | Tempo por série (s) | `EquipmentSeriesItemCard.tsx:466` | `measure==='duration'` | `duration_seconds_target` | P, à vista; G |
| 79 | Janela (s, opcional) | `EquipmentSeriesItemCard.tsx:478` | `measure==='max_reps'` | `time_window_seconds` | P, à vista; G |
| 80 | Descanso (s) | `EquipmentSeriesItemCard.tsx:492` | sempre | `rest_seconds` | P, à vista; G |
| 81 | `RpePerSetField` (RPE por série; modal com 1 NumberInput por série, Salvar/Limpar) | `RpePerSetField.tsx:56,61,72,84,108`; `EquipmentSeriesItemCard.tsx:500` | mostra texto gravado se sem lista | `rpe_targets_by_set`, `rpe_target:null`, `rpe_edited:true`; `MIN_SETS_COUNT` | P, bloco "Intensidade", inline (sem o passo "Definir por série"; `inline` em `ItemEditForm.tsx:401`, `:706`); G |
| 82 | Priorizado (Checkbox) | `EquipmentSeriesItemCard.tsx:512` | limite de 3 por slot validado no save | `prioritize` | P, à vista; G. W: selo laranja "Priorizado" na linha (`WeekOverview.tsx:247-251`, fatia 2 da #499) |
| 83 | Selo "aviso de segurança" (Tooltip) | `EquipmentSeriesItemCard.tsx:518` | `warnings>0` | `safetyWarnings` | W: selo "Aviso" ou "N avisos" da linha (`WeekOverview.tsx:204-214`); G; P |
| 84 | Botão "Configurações avançadas" (expande Collapse) | `EquipmentSeriesItemCard.tsx:525` | só `repBased` | `expandedItemIds`/`onToggleItemExpanded` (L378); em readOnly tudo expandido (`ALL_ITEMS_EXPANDED`, L157) | P: sem botão; #86-#91 ficam em "Aquecimento e técnicas" (`FormAccordion`, `ItemEditForm.tsx:420`, recolhível e aberta quando há aviso de técnica). G mantém o botão |
| 85 | Remover item | `EquipmentSeriesItemCard.tsx:538` | readOnly desabilita | `removeItem` (L685) | W (ação da linha, `WeekOverview.tsx:282-285`, via `removeWeekItem`, Builder:1143-1145; modal Mantine "Remover exercício" em Builder:2399; sem `window.confirm`); G (`removeItem`, sem confirmação, Builder:1624); P (rodapé: "Remover" abre modal Mantine e chama `removeSelectedItem`, Builder:1108) |
| 86 | Técnica avançada (Select do catálogo) | `EquipmentSeriesItemCard.tsx:567` | `repBased`; catálogo da API com fallback | `advanced_technique`; `getAdvancedTechniqueOptions` | P, seção "Aquecimento e técnicas"; G. W: rótulo da técnica como selo (`WeekOverview.tsx:199-203`) |
| 87 | Aviso "técnica bloqueada pelo objetivo" | `EquipmentSeriesItemCard.tsx:591` | `techniqueBlockedByGoal` | `data-testid=technique-blocked-by-goal` | P, mesma seção, junto ao campo; G |
| 88 | Nº de aplicações e Pausa (s) | `EquipmentSeriesItemCard.tsx:607,617` | desabilitados sem técnica; ocultos em técnica só-séries (FST-7/GVT, `setsOnlyTechnique`) | `advanced_technique_applications`, pausa | P, mesma seção; G |
| 89 | Aquecimento: Séries, Reps, Descanso | `EquipmentSeriesItemCard.tsx:635,643,651` | `repBased` | `warmup_sets_count`, `warmup_reps`, `warmup_rest_seconds` | P, seção "Aquecimento e técnicas"; G |
| 90 | Série de ajuste: Séries, Reps, Descanso | `EquipmentSeriesItemCard.tsx:668,676,684` | `repBased` | `feeler_set_*` | P, mesma seção; G |
| 91 | Pico de contração (Checkbox + Segundos) | `EquipmentSeriesItemCard.tsx:693,700` | `repBased` | `peak_contraction_seconds` (2 ao ligar) | P, mesma seção; G |
| 92 | `ItemSafetyWarnings` (Alert por aviso) | `ItemSafetyWarnings.tsx:16`; `EquipmentSeriesItemCard.tsx:336,559` | `safetyWarnings.length>0` | `safetyWarningsForItem(slotIndex,itemIndex)` | W: selo (#83); P: técnica dentro de "Aquecimento e técnicas" (aberta quando há aviso) e RPE logo abaixo de "Intensidade"; os demais no topo (`placeSafetyWarnings`, `itemEditFormModel.ts:284`); G (alerta no card) |
| 93 | `ItemActivationLine` (ativação do item, `item_budgets`, pendente) | `../ItemActivationLine.tsx`; `EquipmentSeriesItemCard.tsx:~211` | só com preview carregado | `itemActivationByKey` (preview da API) | P, "Demais opções"; G. W: selo de pendência não mostrado na B2 (§12) |
| 94 | `ItemDirectSetsLine` (séries diretas por bloco, nota de técnica) | `../ItemDirectSetsLine.tsx`; `EquipmentSeriesItemCard.tsx:200` | só `equipment_series` | `itemDirectShareByKey` (`item_shares` da API); `buildItemDirectSetsShareLines`; `formatItemPlannedSetsNote` | P, "Demais opções"; G |
| 95 | Faixa de fadiga prévia (`PriorFatigueStripe`) | `ItemCollapsedSummary.tsx`; `EquipmentSeriesItemCard.tsx:228,302` | com preview | `itemPriorFatigueByKey` | G e P ("Demais opções"). W: mesma faixa, via `priorFatigue(slotIndex, itemIndex)` do builder (`WeekOverview.tsx:147,195`; `Builder:2159`), fatia 2 da #499 |

## 6. Item de cardio (`CardioPrescriptionEditor.tsx`, `item_kind=cardio`, ambos os modos)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 96 | Tipo de cardio (SegmentedControl Normal/HIIT) | `CardioPrescriptionEditor.tsx:116,121` | sempre | `CARDIO_MODE_OPTIONS` | P, à vista; G. W: linha "Cardio" com o resumo `cardioShortDescribe` |
| 97 | Campos de prescrição (zona de FC por Select, ou NumberInput por campo) | `CardioPrescriptionEditor.tsx:83,97` | por modo e campo (`CARDIO_FIELD_LABELS`); zonas via `useTemplateHrZones` | `onUpdate({[field]})` | P, à vista; G |
| 98 | Total de cardio estimado | `CardioPrescriptionEditor.tsx:111` | sempre | `cardioTotalSeconds` (cálculo local, ver 8.1) | P, bloco de leitura; G |
| 99 | Priorizado, avisos, remover e arrastar do cardio | `EquipmentSeriesItemCard.tsx:319,328,336`; `PercentBudgetItemCard.tsx` equivalente | cardio | `prioritize`, `onRemove` | P: priorizado; W: alça e remover da linha (`ItemRow`); G |

## 7. Item de grupo muscular (`PercentBudgetItemCard.tsx`, modo `percent_budget`)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 100 | Resumo recolhido | `PercentBudgetItemCard.tsx:76` | `collapsed` | `collapsedItemIds` | G (resumo do card). W: linha com o grupo e a faixa de % ("N–M% da meta", `prescriptionSummary`) |
| 101 | Alça, número, remover, alternar recolher | `PercentBudgetItemCard.tsx:113-145` | readOnly desabilita | `onRemoveItem`, `onToggleCollapsed` | W: alça e remover da linha (`ItemRow`); número não mostrado na B2 (#67); o toggle some (ver #65); G |
| 102 | Tipo do item (Select) | `PercentBudgetItemCard.tsx:121` | sempre | `item_kind` | P, à vista; G |
| 103 | Grupo muscular (Select) | `PercentBudgetItemCard.tsx:154` | sempre | `muscle_group_id` | P, à vista; G. W: nome do grupo no título |
| 104 | Séries (NumberInput, ou "—" com Tooltip) | `PercentBudgetItemCard.tsx:178-192` | "—" quando o modelo tem meta de ativação (o motor v2 ignora o valor) | `sets_count` | P, à vista (mesma regra do "—"); G |
| 105 | Reps (texto) | `PercentBudgetItemCard.tsx:200` | sempre | `reps_target` | P, à vista; G |
| 106 | Priorizado | `PercentBudgetItemCard.tsx:219` | sempre | `prioritize` | P, à vista; G |
| 107 | % meta mín. / % meta máx. | `PercentBudgetItemCard.tsx:~230,248` | modo `percent_budget` | `pct_min`, `pct_max` | P, à vista; G. W: faixa de % no resumo da linha |
| 108 | `ItemGoalSelect`, `ItemSafetyWarnings`, `ItemActivationLine`, faixa de fadiga | `PercentBudgetItemCard.tsx` | idem #74, #92, #93, #95 | idem | P ("Demais opções" para ItemActivationLine e fadiga; ItemGoalSelect e avisos como #74 e #92) e G; W: selo de aviso (#83); selos de pendência e fadiga não mostrados na B2 (§12) |

## 8. Painéis analíticos, prévias e histórico (Builder)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 109 | `MethodologyVolumePanel` (Select Intenção declarada; MultiSelect Grupos-alvo; tabela) | `../MethodologyVolumePanel.tsx:77,91`; Builder:1395 (`methodologyPaper`, L1603) | todos os modos; erro e vazio tratados no painel | `methodologyIntent`, `methodologyTargetGroupIds`; `useMethodologyVolumeQuery` | A, painel "Metodologia de volume por grupo" (`panels`). Sai de S |
| 110 | `IntensityDensityTable` | `../IntensityDensityTable.tsx`; Builder:1415 (`intensityPaper`, L1623) | com preview | `intensityDensityRows` (cálculo local, ver 8.1) | A, painel "Intensidade × Densidade por grupo". Sai de S |
| 111 | Prévia de ativação semanal, grupos primários (`WeeklyActivationPreviewTable`, `primary_equivalent`) | `../WeeklyActivationPreviewTable.tsx`; Builder:1427 (`previewPrimaryPaper`, L1642) | sempre | `previewSlots`, `volumeMode`, `trainingTypeId` | A, painel de prévia (`panels`). Sai de S |
| 112 | Prévia de ativação semanal completa | Builder:1438 (`previewFullPaper`) | sempre | idem | A, painel de prévia (`panels`). Sai de S |
| 113 | Janela flutuante "Séries por grupo" (agora card fixo) | `../WeeklySetsFloatingPanel.tsx` (`WeeklySetsCard`); Builder:2164 | só `volumeMode === 'equipment_series'` | `methodologyVolumeQuery`; sem estado de janela | A, card "Séries por grupo" (`cards`). Não é mais flutuante; o botão Janelas (#5) foi eliminado |
| 114 | Janela flutuante "Ativação por participação" (agora card fixo) | `../RoleActivationFloatingPanel.tsx` (`RoleActivationCard`); Builder:2170 | sempre | `activationPreviewQuery` | A, card "Ativação por participação" |
| 115 | Janela flutuante "Intensidade × Densidade" (agora card fixo) | `../IntensityDensityFloatingPanel.tsx` (`IntensityDensityCard`); Builder:2175 | sempre | `intensityDensityRows` | A, card "Intensidade × Densidade" |
| 116 | `RedundancyDiagnosticPanel` (diagnóstico do modelo salvo; loading, erro, pares) | `RedundancyDiagnosticPanel.tsx:115`; Builder `redundancyPanel` (Builder:1287; no S › Diagnósticos, Builder:2237) | só `redundancyOpen && !isNew && numericId` | `fetchRedundancyDiagnostic` (API) | S › Diagnósticos, aberto pelo #7 (`toggleRedundancyInSettings`, Builder:1831-1842) |
| 117 | `TemplateVersionHistoryPanel`: Switch "Mostrar arquivadas", Ver, Reverter, Arquivar, Desarquivar | `TemplateVersionHistory.tsx:269,119,129,140,152`; Builder `versionHistory` (L1674) | só `!isNew && numericId`; ações exigem `canManage` (= `itemCtrl.canWrite`); aviso se há rascunho | `archiveMutation` (L220), `revertMutation` (L237) | S › Histórico de versões |
| 118 | Modais de reverter (confirmação, aviso de rascunho descartado) e de ver versão (`TemplateVersionSummary`) | `TemplateVersionHistory.tsx:303,323,337,343,352`; `TemplateVersionSummary.tsx` | confirmar/cancelar | `confirming`, `viewingId`; `onReverted` recarrega o builder (Builder:~1488: `forgetDraft`, `setInitialized(false)`) | S › Histórico de versões (modais inalterados); `onReverted` continua ligado ao Builder |
| 119 | Alerta "Reversão bloqueada" | `TemplateVersionHistory.tsx:173` | erro de reversão | `revertError` | S › Histórico de versões (inalterado) |
| 120 | `AssignTemplateModal` (MultiSelect Usuários, Atribuir, encerrar atribuição, "Seguindo hoje", "Já seguiram") | `../AssignTemplateModal.tsx:112-224`; Builder:1503 | só `!isNew && numericId`; `assignOpened` | `openAssign`/`closeAssign`; `onAssigned` invalida a query do modelo | H, aberto por Mais ações › Atribuir usuários (#8); modal inalterado |

### 8.1 Cálculos locais existentes (apontados, sem alterar)

O redesenho consome os valores já calculados e não duplica nenhum destes. Quem for tocar neles deve consultar antes `docs/motores/FONTES_DA_VERDADE.md`.

- `buildIntensityDensityByGroup` (`@/lib/intensity-density`, Builder:260): calcula a direção Intensidade/Densidade no cliente (`itemIntensity`, `densitySubindices`, `rpeIntensityPoints`, `parseRpeRamp`, `isFailureTechnique`). Os pesos vêm do preview da API, mas RPE, reps, descanso, pico e técnica são lidos de `previewSlots` e recalculados no cliente. Candidato a dono único no backend.
- `estimateSlotTime` / `collapsedSlotTotalSeconds` / `repsExecutionSeconds` / `parseRepsTarget` (`@/lib/template-time-estimate`, usados em `SlotTotalTime.tsx:13`, `SlotEditor.tsx` e `weekOverviewModel.ts:131`): estimativa de tempo do slot no cliente (descanso + execução; "repetições vazias contam como 10"; `EXEC_SECONDS_PER_REP`).
- `daySummary` e `weekTotals` (`weekOverviewModel.ts:123-145`, B2): consomem `estimateSlotTime` e `sets_count`, sem regra nova. `exercises` = `items.length` (cardio incluso); `prescribedSets` = soma de `sets_count ?? 0` dos itens que não são cardio; `totalSeconds` = `estimateSlotTime(items).totalSeconds` só quando `showsSlotTime` (mesma condição do `SlotTotalTime`, `weekOverviewModel.ts:109`), senão null. `weekTotals` soma os dias e fica com tempo null se nenhum dia o mostra. `daySummaryText` (`weekOverviewModel.ts:148`) só formata singular e plural.
- `cardioTotalSeconds` (`CardioPrescriptionEditor.tsx:111`) e `cardioShortDescribe` (resumo recolhido e linha de W; "espelho com paridade" do dono, segundo o comentário do arquivo).
- `formatItemPlannedSetsNote` / `techniqueCatalogFromItems` (`EquipmentSeriesItemCard.tsx:175-190`): somam o equivalente planejado da técnica às séries no card, com coeficientes do catálogo da API.
- `groupSets` do resumo do slot (`SlotEditor.tsx`, `SlotCollapsedSummary`): séries por grupo no resumo recolhido de G, derivadas no cliente.
- `slotsForRotationWeek`, `maxOptionsInSlots`, `optionForWeek` (`@/lib/alternative-rotation`): regra de rotação de alternativas (#356) espelhada no cliente. W (via `plannedOptionForWeek`, `weekOverviewModel.ts:35`) e C devem reusá-la, não reescrevê-la.
- `slotsToPayload`, `canAddSlot`, `gridCapacity`, `isLegacyOverflow` (`@/lib/workout-plan-template-form`): regras de grade e limite de slots (`MAX_TEMPLATE_SLOTS`) no cliente. `canAddSlot` também habilita "Duplicar dia" na Lista.
- `countSlotSafetyWarnings` / `safetyWarningsForItem`: só contam e casam avisos que vieram da API.

### 8.2 Controles da aba Comparar

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 126 | Modo do Comparar: Entre semanas / Entre dias (SegmentedControl) | `CompareDays.tsx:81-91` | sempre | `compareMode` (padrão `semanas` no builder, L906) | C, no topo da aba |
| 127 | Entre semanas: "Escolha o dia" (radio por dia) | `CompareWeeks.tsx:89-115` (`compare-weeks-day-select`) | modo Entre semanas | `compareWeeksDay` (localId; `setCompareWeeksDay`, Builder:2151) | C, coluna à esquerda. A tabela Posição × semanas é só leitura, sem "Editar este dia" |
| 128 | Entre dias: escolha de 2 dias (checkbox por dia) | `CompareDays.tsx:173-207` (`compare-days`) | modo Entre dias | `comparePair` (localIds, `changeComparePair`); `togglePair` | C, coluna à esquerda |
| 129 (B1 #494) | Chips A/B removíveis (Pill com botão remover) | `CompareDays.tsx:211-229` (`compare-chips`) | com 2 ou mais dias | `removeFromPair` (sem completar); `compareSelection` completa o par só se um dos dois dias sumiu do modelo | C, acima da comparação |
| 130 | Vista do Comparar: Por movimento / Por músculo (SegmentedControl) | `CompareDays.tsx:236-246` (`compare-view-toggle`) | modo Entre dias | `compareView` (padrão `movimento` no builder, L905). Ver §10 (ADR 0062) | C, à direita do título do par |
| 131 (B1 #494) | Linha explicativa dos toggles | `CompareDays.tsx:248-251` (`compare-view-help`) | modo Entre dias | texto fixo (cita as duas vistas) | C, abaixo da vista |
| 132 (B1 #494) | "Editar este dia" por coluna | `CompareDays.tsx:143-157` (`EditDayButton`) | modo Entre dias; `onEditDay` presente | `editDay` (Builder:1058-1064) → `guardedLeave` → `setDesktopTab('semana')`, `setWeekLayout('lista')` e foco no dia (`focusDaySeq`) | C, em cada coluna; leva à Semana, na vista Lista |

### 8.3 Controles novos da Semana (#494, B2)

| # | Controle | Arquivo:linha | Condição | Estado/handler | Destino |
|---|---|---|---|---|---|
| 133 | Toggle "Vista da semana": Lista / Grade (SegmentedControl) | Builder:1958-1970 (`weekView`) | desktop, aba Semana | `weekLayout` (`'lista'` padrão, Builder:935); troca passa por `guardedLeave` (Builder:1964) | Topo da Semana, ao lado do seletor de semana da prévia |
| 134 | Faixa "Total da semana" (exercícios, séries de trabalho prescritas e, se houver, tempo estimado) | `WeekOverview.tsx:387-397` (`WeekTotals`) e `:419` | só na Lista, com dias | `weekTotals(volumeMode, slots, rotationWeek)` (`weekOverviewModel.ts`; com a semana, séries e tempo da opção da semana, #507) | W, rodapé da lista |
| 135 | Selo "O motor escolhe o exercício na geração da ficha" | `WeekOverview.tsx:178-182`; `ENGINE_PICKS_LABEL` (`weekOverviewModel.ts:61`) | item `sheet_resolves` (grupo ou equipamento sem par fixo) | texto fixo | W, na linha do item; a linha mostra o grupo como título |
| 136 | "Duplicar dia" (menu "•••" do dia) | `WeekOverview.tsx:306-314`; handler `duplicateWeekSlot` (Builder:1102-1105) | desabilitado com `canAddSlot` falso; motivo em `addSlotBlockedReason` | `duplicateSlot`; limite `MAX_TEMPLATE_SLOTS` | W, menu do dia (#46-#48) |
| 137 | "Detalhes do dia" (botão expansível do card) | `WeekOverview.tsx:377-395` | `renderDayDetails` presente; sempre visível, `disabled` com `readOnly` | estado local `detailsOpen` no card (§9); conteúdo = `SlotDayDetails` (#51, #53, #54, #55), não renderizado em leitura | W, abaixo do resumo do dia |
| 138 | Modal "Remover dia" com confirmação | Builder:2272-2287; `removeWeekSlot` (Builder:1092-1100) | dia com itens (`count > 0`) | `removeSlotRequest` (no builder) | W, ao remover dia (#48) |
| 139 | Setas "Subir" e "Descer" do item (linha) | `WeekOverview.tsx:226-233`; `moveItem` (Builder:1108) | `!readOnly`; desabilitadas no 1º e no último | `onMoveItem` (mesma `setSlots` do arraste) | W, na linha do item (além da alça de #62) |

## 9. Estados que precisam sobreviver à troca de aba

Todos moram no `WorkoutPlanTemplateBuilderClient` (pai das abas). Nenhuma aba mantém estado próprio nem desmonta o pai com perda. As abas só trocam a vista.

- Rascunho em tela: `slots`, `name`, `description`, `isActive`, `visibility`, `trainingTypeId`, `volumeMode`, `countingMode`, `trainingGoal`, `grid`, `savedSlotCount`.
- Semana escolhida: `rotationWeekChoice` (derivada `rotationWeek` com `clampRotationWeek`), compartilhada por Semana, Comparar, Análises e a faixa "Prévia" (H não tem seletor).
- Vista da Semana (novo, B2): `weekLayout` (`'lista'` ou `'grade'`, padrão Lista), no builder (Builder:935). A hidratação não o zera; só `editDay` força `'lista'` (Builder:1061).
- Estado de rascunho de servidor e de salvamento: `draftUpdatedAt`, `itemIdsFromDraft`, `itemServerIds`, `savedSlotsSnapshot`, `initialized`, `warnings`, `safetyWarnings`, `periodizationSeed`.
- Seleção (novo): item selecionado em W/P, por `localId` de slot e de item (`itemKey`, `weekOverviewModel.ts:20`); sobrevive à troca de aba e à reordenação.
- Edições pendentes do painel P (B3, aplicação automática): ao sair do exercício, o painel grava o patch no rascunho em tela. O flush roda antes de trocar de exercício, de aba ou de Lista/Grade (`guardedLeave`, Builder:952), em Fechar (`ItemSidePanel.close`), em "Editar este dia" (`editDay`, Builder:1094), em Salvar/Publicar (`requestSave`, Builder:1002) e em Duplicar (`requestDuplicate`, Builder:1008; aplica e bloqueia com "Salve antes de duplicar"). Não há diálogo "Alterações não aplicadas" nem botão Aplicar. A pendência mora no estado do painel (`panelFlushRef`, Builder:935), fora de `slots`.
- Colapsos: `collapsedSlotIds` (só G), `collapsedItemIds` (persistidos em `localStorage` por modelo via `itemServerIds`; a Lista só tem o efeito de não recolher), `expandedItemIds` ("Configurações avançadas"), `redundancyOpen`; e, novos, o estado de cada seção recolhível de P.
- Estados locais de W (novo): `detailsOpen` em cada card de dia (`SlotBand`, `WeekOverview.tsx:245`). Fica no componente: trocar de aba desmonta o card e fecha "Detalhes do dia".
- Modal "Remover dia": `removeSlotRequest` no builder (Builder:1092-1100), com o id e a contagem do dia.
- Metodologia: `methodologyIntent`, `methodologyTargetGroupIds`.
- Comparar (novo): `comparePair` guarda os dois dias escolhidos como localIds (não como posição, para sobreviver à reordenação); `compareSelection` converte em posição. Com dois dias guardados, completa a escolha se um deles sumiu do modelo; com um chip removido (`removeFromPair`), a escolha fica parcial. Também `compareMode`, `compareView` e `compareWeeksDay`, todos no builder.
- Aba e Configurações (novo, no lugar do estado de janelas, que não existe mais no frontend): `desktopTab` (aba ativa, abre em Semana) e `settingsView` (sub-vista de S: geral, grade, diagnosticos, historico, Builder:925), ambos no builder para sobreviver à troca de aba. Os cards de Análises não guardam estado de janela.
- Estados efêmeros locais, hoje não persistidos (só podem ser perdidos na troca de aba se nada digitado ficar pendente): lote de % (`SlotBatchPctShortcut`), `open` de `OptionComparison`, dismiss de `RedundancyWarning`, `selectedUserIds` do `AssignTemplateModal`, `detailsOpen` de cada dia (W), modais abertos.
- Queries React Query ficam em cache pela mesma `queryKey`; nenhuma requisição nova por aba.
- Troca de modelo (`[id]` de A para B, de id para novo, de novo para id): o efeito de hidratação (Builder:1018-1030) limpa seleção, pendência do painel, par do Comparar, pedido de saída e fecha o diagnóstico de redundância, e depois `setInitialized(false)` rehidrata. Exceção: novo para id logo após publicar (`justPublishedRef`, ligado em Builder:872, só vale quando `hydratedIdRef.current == null`), que é o mesmo rascunho em tela e não rehidrata. Os colapsos em `localStorage` só são gravados para o modelo já hidratado (`hydratedIdRef`, Builder:555; checagens em Builder:562 e :570; escrita em :563 e :571).
- Descartar alterações (`discardChanges`, Builder:1035-1043): fecha o modal, limpa a seleção, a pendência do painel, o par do Comparar (`comparePair`), o pedido de saída (`leaveRequest`) e a redundância (`closeRedundancy`), e chama `setInitialized(false)` para rehidratar do último carregado ou salvo.

## 10. Lacunas de dados conhecidas

- Padrão de movimento: **texto superado.** A ADR 0062 (`docs/adr/0062-padrao-de-movimento-canonico.md`) padroniza `exercise_catalog.movement` em 20 rótulos canônicos, com dono em `api/app/domain/movement_patterns.py` (`export_for_frontend`, `UNCLASSIFIED_LABEL`). `GET /equipment-exercises` devolve `exercise_movement` (`api/app/equipment_exercises.py:532`); o builder lê esse campo em `movementByPair` (`WorkoutPlanTemplateBuilderClient.tsx:1104`) e `CompareDays.tsx` usa o valor pronto na vista "Por movimento" (§8.2, #130). Não há heurística por nome nem classificação no cliente. A ADR ainda está com status "Proposta" (2026-12-07); o estado da migração 136 em produção não foi conferido nesta revisão.
- Séries indiretas por slot: confirmado, `frontend/src/lib/methodology-volume-types.ts` não fornece. Por sessão (`MethodologySessionDirectWork`, L67-76) há só `direct_sets`, `direct_exercises` e `technique_equivalent`. Por item (`MethodologyItemGroupShare`, L115-125) há `direct_sets`, `weight`, `is_primary` e `slice_group_*`. No modo ponderado o secundário já entra em `direct_sets` multiplicado por `weight`; só `is_primary` distingue a origem. A aba "Por músculo" mostra o direto como a API entrega e marca o indireto como "indisponível" (nunca zero). Separar o indireto exige campo novo no motor de metodologia (backend), fora deste escopo.
- Não somar séries da metodologia com séries equivalentes da ativação (unidades diferentes; cada painel escreve a sua).
- Alternativas: só conta a opção planejada da posição na semana escolhida (`slotsForRotationWeek`); a prévia e a metodologia já recebem `previewSlots`.
- Item "motor escolhe o exercício" (`FREE_EXERCISE_VALUE`, M101b) não tem nome nem exercício canônico: W mostra o grupo com o selo `ENGINE_PICKS_LABEL`; C exibe "motor escolhe" com o grupo, sem inventar nome (texto da B1, não reconferido em C nesta fatia).

## 11. Checklist do revisor

- Os 139 controles acima têm destino; nenhum some (conferir por número e por arquivo). Pendências de implementação da B2 estão na seção 12; um destino listado com "pendente" não está entregue.
- Vista "Por movimento" (#130) consome só `exercise_movement` pronto da API; nenhuma classificação no cliente (§10, ADR 0062).
- Aviso bloqueante continua na ação afetada (Publicar/Salvar rascunho em H; avisos de segurança junto ao campo, em P).
- `readOnly`: fieldset desabilita editores; P e abas respeitam; botões de H seguem as mesmas condições (#9, #10, #12, #124, #125). Na Lista, os menus "•••", "Exercício", "Detalhes do dia" e as setas não aparecem em leitura (ver §12).
- Modelo novo: sem Salvar rascunho, sem Atribuir, sem Duplicar modelo, sem Diagnósticos, sem Histórico (`isNew`). "Duplicar dia" (#136) é do dia e não depende de `isNew`.
- Mobile (`!isDesktop`) renderiza o layout atual, sem os componentes novos.
- Nenhum cálculo novo (8.1); metodologia, prévia de ativação e `IntensityDensityTable` seguem as mesmas queries (sem requisição extra).

## 12. Pendências e decisões da B2 (não entregues ou a confirmar)

- #63 (alerta de redundância): entregue na Lista por dia (`WeekOverview.tsx:413`, fatia 2 da #499); G segue com `SlotEditor.tsx:525`. Pendência de texto: ver "exercício N" abaixo.
- #67 (número do item) e #93 (selo de pendência de ativação): não renderizados por `ItemRow`. Destino é W, mas falta implementar. #82 (priorizado) e #95 (faixa de fadiga) foram entregues na fatia 2.
- "Detalhes do dia" (#51, #53, #54, #55): entregue na fatia 2 como botão sempre visível e `disabled` em leitura (`WeekOverview.tsx:377-395`). Em leitura o conteúdo não é renderizado: dia da semana, alerta de descanso, lote de % e objetivo do dia só ficam em G. Decisão: manter assim ou mostrar o conteúdo em leitura (desabilitado).
- #53 (alerta "Slot sem exercícios, é descanso?") fica dentro de "Detalhes do dia", recolhido por padrão. Pelo insumo, está certo; a B1 o punha no slot vazio.
- Alerta de erro de grupos musculares: não há mais duplicata no modo Grade. Ele aparece uma vez dentro de `slotGridPaper` (Builder:1580, usado na Grade desktop em :2076 e no layout mobile em :1840) e uma vez na Lista, só com `weekLayout === 'lista'` (Builder:2068). A descrição anterior ("duas vezes", :1538 e :1972) não reproduz no código atual.
- Alerta de legado aparece em Lista (Builder:2081), em G (Builder:1573) e em S/Grade (Builder:2340). O insumo pede S/Grade; as outras duas vistas ficaram, por enquanto.
- Texto da dica (#41): o insumo descrevia um texto que diz que nome, tipo, dia, objetivo, % em lote e arraste ficam em Configurações › Grade. O código não tem esse texto; ele diz só que descanso aceita apenas cardio (Builder:1691-1692). A descrição anterior deste inventário foi corrigida.
- #43: a Lista mostra "D1" (`dayLabel`), não "Dia N" como no insumo.
- #40: o texto vazio da Lista é "Nenhum dia no ciclo ainda." (`WeekOverview.tsx:405`); o da grade é o original.
- B3 (painel P) conferida no worktree `painel-494`: `ItemSidePanel` montado na Semana › Lista (Builder:2159-2166). Seções de P na §5 a §7; Remover no rodapé com modal Mantine; avisos de técnica e RPE junto ao campo, os demais no topo.
- Desfazer da aplicação (notificação de 6 s, `undoPanelApply`, chamada em Builder:984, definição em :995): só age se o item ainda existe com o mesmo `localId`. Item removido ou rehidratado não recebe nada.
- `removeWeekItem` (Builder:1143-1145, remoção pela Lista) usa o modal Mantine "Remover exercício" (Builder:2399), sem `window.confirm` (retirado na fatia 2). O Remover do painel tem o seu próprio modal Mantine; unificar os dois textos fica como melhoria, sem bloqueio.
- A pendência do painel não marca o cabeçalho como alterado: `dirty` vem de `editorSnapshot` (Builder:1038-1047), que lê só `slots` e os campos do modelo, não o rascunho do painel.
- Fatia 2 da #499 (Lista e Edição avançada), conferida no worktree `avancado2-499`. Retiradas desta seção: Voltar e Diagnóstico de volume passam por `guardedLeave` (Voltar: `DesktopEditorHeader.tsx:90` e Builder:2229, :1835 (botão "Voltar" com aria-label), :1267 (tela de erro); Diagnóstico: Builder:1900); `window.confirm` removido (modal, ver acima); selos, resumo do bloco e Priorizado na Lista (`WeekOverview.tsx:139-146`, `:212-251`); "Detalhes do dia" desabilitado em leitura.
- Pendências que sobram da fatia 2:
  - (a) O Diagnóstico de volume (`openVolumeDiagnostic`, Builder:1900) abre `/diagnostico-volume/{id}`, que lê o modelo salvo. Uma edição do painel ainda não salva (aplicada pelo flush antes de abrir) não aparece nele até salvar. Só o texto da ação pode avisar isso.
  - (b) O alerta de redundância cita "exercício N" (`RedundancyWarning.tsx:68`), mas a Lista não numera os exercícios (`ItemRow` não mostra índice). O número é a posição no dia; ou a Lista numera, ou o texto muda.
  - (c) O selo Priorizado (`WeekOverview.tsx:247-251`) e o selo de aviso (`:253-260`) usam a mesma cor, `orange`. Trocar a cor de um deles é decisão de design.

Checagem feita: `floating-panel-geometry` não aparece no worktree; nada foi removido por isso. `useFloatingPanels` só aparece como menção histórica na §9 (não existe mais no código).

## 13. Edição avançada (#499, fatia 1)

Conferido no código do worktree `C:\muscle_fit-wt\avancado-499`, em `frontend/src/app/(app)/modelos-treino/[id]/`. Arquivos: `AdvancedItemEditor.tsx` (vista), `advancedEditorModel.ts` (lógica pura), `ItemSidePanel.tsx` (prop `advanced`) e `ItemEditForm.tsx` (campos exportados). Builder = `WorkoutPlanTemplateBuilderClient.tsx`.

- **Abertura:** "Edição avançada" no rodapé de P (`ItemSidePanel.tsx:168-172`). O Builder passa a ação só se `canOpenAdvanced` (`advancedEditorModel.ts`: equipamento em `equipment_series`), Builder:2162. A ação usa `guardedLeave` (Builder:2163), que aplica a edição pendente antes de abrir. Com `advancedMounted` (Builder:2039), a vista ocupa a Lista no lugar de Semana + painel (Builder:2087-2102).
- **Fechamento por elegibilidade:** o efeito em Builder:955-957 fecha a vista quando `panelMounted` ou `advancedEligible` deixa de valer (`advancedEligible` = item selecionado com `canOpenAdvanced`); dependências `[panelMounted, advancedEligible]`. Trocar para um item não elegível (cardio, por exemplo) fecha a vista sem clique em "Concluir".
- **Cabeçalho** (bloco de cabeçalho de `AdvancedItemEditor`, `Title` `advanced-editor-title`): "dia › exercício"; status (`data-testid="advanced-editor-pending"`): "somente leitura", "aplica ao trocar de exercício ou concluir" ou "✓ Aplicado". "Concluir exercício" (botão do cabeçalho) chama `onDone` = `guardedLeave(setAdvancedOpen(false))` (Builder:2098), que volta a Semana + painel no mesmo exercício.
- **Esquerda, "Exercícios do dia"** (`nav` de `AdvancedItemEditor`): resumo `exerciseSummary` e selos `exerciseBadges`, ambos de `advancedEditorModel.ts`. O N do resumo, dos selos e de `executionLines` é o alvo do aluno (`prepBlockTargetSets`); sem reps, não há trecho nem selo de bloco. Clique chama `onSelectItem` = `guardedLeave` + `setSelection` (Builder:2096-2097). Cardio fica com `disabled` e `title` "Cardio não tem edição avançada".
- **Bloco 1, Aquecimento** (`Block` n={1} de `AdvancedItemEditor`, com `WarmupFields` de `ItemEditForm.tsx`): liga/desliga, `warmup_sets_count`, `warmup_reps`, `warmup_rest_seconds`.
- **Bloco 2, Séries de ajuste** (`Block` n={2} de `AdvancedItemEditor`, com `FeelerFields` de `ItemEditForm.tsx`): liga/desliga e `feeler_set_*`.
- **Bloco 3, Séries válidas** (`Block` de `AdvancedItemEditor`, sem liga/desliga): `WorkPrescriptionFields` (séries, medida, reps, tempo só em duração, janela só em max_reps, descanso); `ItemRpeField` inline, com `ItemSafetyWarnings` do grupo rpe; `PrioritizeCheckbox`.
- **Bloco 4, Técnica** (`Block` de `AdvancedItemEditor`; `TechniqueFields` de `ItemEditForm.tsx`): liga/desliga, Select, avisos, aplicações e pausa. O pico de contração é `PeakField` e fica visível com o bloco desligado (prop `always` do `Block`).
- **Direita, "Como o aluno executa"** (coluna direita de `AdvancedItemEditor`): linhas de `executionLines` (`advancedEditorModel.ts`), tempo por bloco e total via `estimateSlotTime` (`exerciseTime`, `advancedEditorModel.ts`), nota de reps estimadas (no fim da coluna). Não há texto sobre volume.
- **Regras:** `blockTogglePatch` (`advancedEditorModel.ts`). Leitura: os blocos e campos ficam dentro de `<fieldset disabled>` (de `AdvancedItemEditor`); cabeçalho, Concluir e lista ficam fora, então seguem navegáveis.

Divergências entre o inventário do autor e o código:
1. **Ligar sem valor guardado não tem default (fatia 3).** `blockTogglePatch` devolve patch vazio, e a tela abre o bloco: `techOpen` para Técnica e `prepOpen` para aquecimento e ajuste (`AdvancedItemEditor.tsx`). Aquecimento e ajuste só valem para o aluno quando as reps forem preenchidas; até lá, o bloco fica aberto e incompleto, com aviso. Antes da fatia 3, a contagem ia ao mínimo do campo (`ITEM_INPUT_LIMITS.prepSets.min`).
2. **Desligar aquecimento ou ajuste (corrigido na fatia 2):** zera contagem, reps e descanso (`null`) e guarda os três para religar (`blockTogglePatch`, desligar). Antes, só a contagem era zerada: as reps ficavam, e o Modo Treino, que liga o bloco pelas reps, seguia dando aquecimento ao aluno. Religar restaura os três.
3. **Campo Séries com o bloco ligado (revisto na fatia 3):** limpar a contagem não desliga mais o bloco. O critério é o das reps: com reps preenchidas, o bloco segue ligado e o N do resumo vira o piso `MIN_SETS_COUNT`, igual ao Modo Treino. Limpar as **Reps** com o bloco ligado é que mantém o bloco aberto e incompleto (`clearsBlock`, que olha as reps), com o aviso, e sem perder contagem e descanso. Desligar um bloco aberto e incompleto (sem reps) zera os três campos e guarda os três quando algum estiver preenchido (`blockTogglePatch`), então religar restaura a contagem digitada. Corrigido na rodada 1 da fatia 3: antes, a guarda só valia se o bloco estivesse ligado, e a contagem digitada se perdia.
4. **Consumidor do tempo:** `AdvancedItemEditor.tsx` não importa `estimateSlotTime`; usa `exerciseTime` e `executionLines`, ambos de `advancedEditorModel.ts` (que chama `estimateSlotTime`).

**Fatia 2 (#499), conferida no worktree `avancado2-499`:**
- Grid da vista: `gridTemplateColumns` do `Box` de `AdvancedItemEditor`, `minmax(180px, 240px) minmax(0, 1fr) minmax(200px, 280px)` e `overflowX: auto`.
- Alerta de somente leitura: `Alert` de `AdvancedItemEditor` (com `readOnly`), com `READ_ONLY_ITEM_NOTICE` de `itemSidePanelState.ts:6`.
- Limpar a contagem com o bloco ligado: `updatePrep` (`AdvancedItemEditor.tsx`) usa `clearsBlock` (`advancedEditorModel.ts`). Revisto na fatia 3: `clearsBlock` olha as reps, não a contagem; limpar a contagem não desliga mais o bloco (ver divergência 3).
- Scroll da Lista: `weekScrollTopRef` é guardado antes de abrir a vista (`Builder:2189`) e restaurado quando ela fecha (efeito em `Builder:1107-1109`).
- Lista da Semana: resumo e selos do bloco só em exercício de equipamento (`WeekOverview.tsx:139-146`, `:212-216`), com `exerciseSummary` e `exerciseBadges` de `advancedEditorModel.ts`, a mesma lógica da lista de `AdvancedItemEditor`.
- Desfazer sem item: `Builder:1009-1013` (texto "Não foi possível desfazer: o exercício foi removido ou recarregado.").
- Edição avançada na semana da opção (#507, worktree `avancado-semana-507`): `WorkoutPlanTemplateBuilderClient` passa `week` ao `AdvancedItemEditor`. Na opção 2 ou 3 (`plannedOptionForWeek`), a vista mostra `advancedOptionView` e grava séries, RPE, descanso, medida e janela pelo `routeAdvancedPatch` na opção; reps, aquecimento, séries de ajuste, técnica, tempo por série, priorizado e pico seguem no item, com a nota "vale para todas as opções". Rótulo "Editando a opção N"; resumo e tempo (`exerciseSummary`, `exerciseTime`) pela semana. "Tempo" numa opção 2 ou 3 de item não por tempo mostra aviso e não aplica. Na opção 1 e em item sem alternativas, nada muda. Decisão em ADR 0069 (decisão 16).

**Correção 1 da revisão (2026-12-12), conferida no código do worktree `avancado2-499`:**
- `blockIncomplete` e `INCOMPLETE_BLOCK_NOTICE` (`advancedEditorModel.ts`): bloco aberto na tela e sem reps (o critério do aluno é `prepBlockTargetSets`). O aviso vai no campo Reps do bloco, pela prop `repsNotice` de `WarmupFields`/`FeelerFields` (`ItemEditForm.tsx`), montada por `prepNotice` em `AdvancedItemEditor.tsx`. Ele é um `description` com `role="status"`. "(sem reps)" saiu do resumo (`exerciseSummary`) e dos selos (`exerciseBadges`), que só mostram o bloco quando ele vale para o aluno. O critério e o dono único estão em `docs/motores/FONTES_DA_VERDADE.md` §57.4.
- Funções puras novas em `weekOverviewModel.ts`: `itemRowLabel` (`:156-158`, une as partes não vazias com vírgula; rótulo e aria-label da linha da Lista, `WeekOverview.tsx:158`); `priorFatigueAt` (`:161-163`, converte o índice base 0 do item na chave de ativação base 1 do slot; uso em `WorkoutPlanTemplateBuilderClient.tsx:2165`). `findUndoTarget` (`itemSidePanelState.ts:59`) devolve o item do Desfazer ou null (uso em Builder:1009).
- `leaveTo(path)` (Builder:970-975): aplica a edição pendente (`guardedLeave`), esconde a notificação de Desfazer (`lastApplyIdRef`) e faz `router.push`. Usado por Voltar (Builder:1267, :1835 e :2229) e pelo botão de Diagnóstico do topo (Builder:1313). Por isso a pendência "Desfazer após Voltar" saiu da §12.
- Diagnóstico de volume tem dois caminhos. O botão do topo (Builder:1313) usa `leaveTo`: aplica e sai. O item do menu e o botão de `:2326` (`openVolumeDiagnostic`, Builder:1900-1901, usados em `:1966` e `:2326`) usam `guardedLeave` com `window.open` em nova aba: aplica e não sai, então a notificação de Desfazer continua na tela.
- Somente leitura: o `RedundancyWarning` da Lista (`WeekOverview.tsx:413-414`) fica dentro de `<fieldset disabled={p.readOnly}>`.
- P3-1 (observação, sem ação): dados antigos com contagem nula e reps preenchidas não são limpos. No editor o bloco aparece ligado, com N igual ao piso `MIN_SETS_COUNT` (mesmo critério do Modo Treino, §57.4), e o tempo estimado conta 0 para ele (resíduo de §57.4). Medido pelo Tech Lead em 12/12/2026: 0 itens em produção e 0 no DEV (2.719 itens). Nas fichas salvas (`workout_plan_exercises`), também 0 nos dois casos (917 exercícios, 94 com `warmup_reps`). Sem migração; reabrir só com dado novo.

**Rodada de correção 1 da fatia 3 (#499), conferida no worktree `C:\muscle_fit-wt\bloco-499`:**
- Desligar bloco incompleto: `blockTogglePatch` (`advancedEditorModel.ts`) guarda os três campos quando algum estiver preenchido (divergência 3).
- Desfazer que zera os três campos fecha o bloco: o efeito de `AdvancedItemEditor` (que chama `shouldClosePrepOnExternalChange`, de `advancedEditorModel.ts`) fecha `prepOpen` quando a mudança não é do próprio editor; `markOwn` marca só as mudanças que alteram valor, e `toggle` e `updatePrep` a chamam.
- Placeholder `MIN_SETS_COUNT` no campo Séries: `WarmupFields` e `FeelerFields` de `ItemEditForm.tsx`, com a prop `advanced`. Aparece só com `advanced` (passada pelas duas chamadas em `AdvancedItemEditor`, ou seja, só no desktop) e com contagem nula e reps preenchidas. Antes da fatia 4, o gatilho era `repsNotice !== undefined`.
- Resíduos de consumidores que decidiam o bloco pela contagem (card recolhido da Grade e tabela de fichas): corrigidos na fatia 4, abaixo.

**Fatia 4 (#499), conferida no worktree `C:\muscle_fit-wt\resid-499`:**
- `shouldClosePrepOnExternalChange(prev, next, ownChange)` (`advancedEditorModel.ts`): função pura. Fecha o bloco aberto quando os três campos (contagem, reps, descanso) ficam nulos por mudança externa, como o Desfazer; mudança do próprio editor não fecha. Usada no efeito de `AdvancedItemEditor`, com `ownChange.current[block]`. Teste: `advancedEditorModel.test.ts`.
- Prop `advanced?: boolean` em `WarmupFields` e `FeelerFields` (`ItemEditForm.tsx`): liga o placeholder `MIN_SETS_COUNT` do campo Séries. Substitui `repsNotice !== undefined`. Passada só por `AdvancedItemEditor`.
- Card recolhido da Grade (`EquipmentSeriesItemCard`, `ItemCollapsedSummary`): Aquecimento e Ajuste seguem o dono `prepBlockTargetSets` (§57.4 do mapa). Teste: `ItemCollapsedSummary.test.ts`.
- Tabela de fichas (`advancedConfigBadges`, `planos-treino/ExercisesTable.tsx`): chips de aquecimento e ajuste pelo alvo de `prepBlockTargetSets`; o chip de aquecimento também acende pelo booleano legado `warmup` (exceção registrada no §57.4 do mapa). Teste: `ExercisesTable.test.ts`, matriz contagem × reps (`advancedConfigBadges: chips de aquecimento e ajuste seguem o alvo do dono (#499)`).
- Mobile (ListGroup "Configuração avançada" de `PlanExercisesEditor.tsx`): consome o mesmo `advancedConfigBadges` e segue o dono (§57.4 do mapa). Teste ajustado: `PlanExercisesEditor.test.ts`, bloco `PlanExercisesEditor: aquecimento e sugestão`, com `a linha não tem Switch de aquecimento; o warmup vem pela Config. avançada`. Caso novo: `aquecimento desligado com reps vazias não acende chip: lista "Nenhuma configurada"` (contagem 2, reps nulas: "Nenhuma configurada" e sem "Editar configuração avançada").

**Rodada de correção 1 da fatia 4 (#499), docs:** o tooltip do chip de aquecimento que acende só pelo booleano legado `warmup` diz "Aquecimento marcado, sem reps definidas" quando a contagem é maior que 0, e "Aquecimento ligado, sem séries definidas" quando não é (`advancedConfigBadges`). A medição de impacto em produção inclui as fichas salvas (§57.4 do mapa), além dos Modelos.
