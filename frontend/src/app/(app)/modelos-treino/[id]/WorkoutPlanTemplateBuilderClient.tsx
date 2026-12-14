'use client';

import {
  ActionIcon,
  Alert,
  Badge,
  Box,
  Button,
  Grid,
  Group,
  Loader,
  Menu,
  Modal,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Title,
  Tooltip,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type CollisionDetection,
  type DragEndEvent,
  type DragStartEvent,
} from '@dnd-kit/core';
import { SortableContext, arrayMove, rectSortingStrategy, sortableKeyboardCoordinates } from '@dnd-kit/sortable';
import {
  IconAlertTriangle,
  IconArrowBackUp,
  IconArrowLeft,
  IconChartBar,
  IconCopy,
  IconDots,
  IconExternalLink,
  IconChevronsDown,
  IconChevronsUp,
  IconInfoCircle,
  IconPlus,
  IconTrash,
  IconUsers,
} from '@tabler/icons-react';
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { useDisclosure, useElementSize, useIsomorphicEffect, useMediaQuery } from '@mantine/hooks';
import { useParams, useRouter } from 'next/navigation';
import { useEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { apiFetch, ApiError } from '@/lib/api';
import { templateSaveError } from '@/lib/template-save-error';
import { useDynamicRouteParam } from '@/lib/use-dynamic-route-param';
import type { ApiListResponse as TrainingTypesApiListResponse, MuscleGroupOption, TrainingTypeListItem } from '@/lib/training-types-types';
import { clearPeriodizationSeed, hasPeriodizationOriginFlag, readPeriodizationSeed } from '@/lib/periodization';
import type { PeriodizationSeed } from '@/lib/periodization-types';
import {
  hydrateCollapsedItems,
  readCollapsedItemIds,
  serializeCollapsedItems,
  setItemsCollapsed,
  toggleCollapsedItem,
  writeCollapsedItemIds,
} from '@/lib/item-collapse';
import { applyBatchPctToItems, type BatchPctDraft } from '@/lib/slot-batch-pct';
import {
  GRID_MAX_COLS,
  GRID_MAX_ROWS,
  MAX_TEMPLATE_SLOTS,
  canAddSlot,
  canResizeGrid,
  defaultGrid,
  gridCapacity,
  gridPayload,
  hydrateCollapsed,
  isLegacyOverflow,
  readCollapsedPositions,
  reorderSlots,
  resolveGrid,
  serializeCollapsed,
  writeCollapsedPositions,
  type SlotGrid,
} from '@/lib/slot-grid';
import {
  VOLUME_COVERAGE_STATUS_COLOR,
  VOLUME_COVERAGE_STATUS_LABEL,
  VOLUME_MODE_DESCRIPTION,
  VOLUME_MODE_OPTIONS,
  type ApiListResponse,
  type TemplateSafetyWarning,
  type TemplateVisibility,
  type VolumeCoverageWarning,
  type VolumeMode,
  type WorkoutPlanTemplateDetail,
  type WorkoutPlanTemplateDraft,
  type WorkoutPlanTemplateItemKind,
  type WorkoutPlanTemplatePayload,
} from '@/lib/workout-plan-templates-types';
import {
  countSlotSafetyWarnings,
  hydrateSlots,
  duplicateSlot,
  hydrateSlotsWithItemIds,
  mapSavedItemServerIds,
  newItem,
  newSlot,
  safetyWarningsForItem,
  slotsToPayload,
  validateSlots,
  type ItemState,
  type SlotState,
} from '@/lib/workout-plan-template-form';
import { BRAND } from '@/theme';
import { AssignTemplateModal } from '../AssignTemplateModal';
import { IntensityDensityCard } from '../IntensityDensityFloatingPanel';
import { IntensityDensityTable } from '../IntensityDensityTable';
import { RoleActivationCard } from '../RoleActivationFloatingPanel';
import { MethodologyVolumePanel } from '../MethodologyVolumePanel';
import { useActivationPreviewQuery } from '../useActivationPreviewQuery';
import { useMethodologyVolumeQuery } from '../useMethodologyVolumeQuery';
import { WeeklySetsCard } from '../WeeklySetsFloatingPanel';
import { WeeklyActivationPreviewTable } from '../WeeklyActivationPreviewTable';
import { buildIntensityDensityByGroup } from '@/lib/intensity-density';
import { buildItemActivationLookup } from '@/lib/item-activation-summary';
import { buildItemDirectShareLookup } from '@/lib/methodology-card-share';
import {
  COUNTING_MODE_SELECT_DATA,
  countingModeOption,
  DEFAULT_COUNTING_MODE,
  normalizeCountingMode,
} from '@/lib/volume-counting-mode';
import { buildItemPriorFatigueLookup } from '@/lib/prior-fatigue';
import { useAdvancedTechniques } from '@/lib/use-advanced-techniques';
import type { MethodologyIntentKind } from '@/lib/methodology-volume-types';
import type { SessionUser } from '@/lib/auth';
import { modeloTreinoDefaultVisibility, modeloTreinoItemControls } from '@/lib/screen-permissions';
import { versionLabel } from '@/lib/template-versions';
import {
  goalOption,
  goalSelectData,
  goalValue,
  trainingGoalDescription,
  useTrainingGoals,
} from '@/lib/training-goals';
import {
  DISCARD_DRAFT_LABEL,
  PUBLISH_LABEL,
  SAVE_DRAFT_LABEL,
  draftBannerText,
  draftSavedMessage,
  publishNotice,
} from '@/lib/template-drafts';
import { BlurCommitTextInput, BlurCommitTextarea } from './BlurCommitInputs';
import { DiscardTemplateDraftModal, TemplateDraftBanner } from './TemplateDraftBanner';
import { TemplateVersionHistoryPanel } from './TemplateVersionHistory';
import { RedundancyDiagnosticPanel } from './RedundancyDiagnosticPanel';
import { PeriodizationDraftPanel } from './PeriodizationDraftPanel';
import { SlotDayDetails, SlotDragPreview, SlotEditor } from './SlotEditor';
import { RotationWeekSelector, clampRotationWeek } from './RotationWeekSelector';
import { maxOptionsInSlots, slotsForRotationWeek } from '@/lib/alternative-rotation';
import type { SortableData } from './sortable';
import { itemActivationKey } from '@/lib/item-activation-summary';
import { getAdvancedTechniqueLabel } from '@/lib/advanced-techniques';
import type { EquipmentExerciseLink } from '@/lib/equipment-exercises-types';
import type { ApiListResponse as EquipmentApiListResponse } from '@/lib/equipment-exercise-mappings-types';
import { DesktopEditorHeader, type DesktopEditorTab } from './DesktopEditorHeader';
import { TemplateSettingsView, type TemplateSettingsSubview } from './TemplateSettingsView';
import { TrainingEngineSelect } from './TrainingEngineSelect';
import { hasAnySetPlan, isStrengthEngine, withoutSetPlans } from '@/lib/strength-set-plan';
import { WeekOverview, type WeekOverviewSelection } from './WeekOverview';
import { itemKey, priorFatigueAt } from './weekOverviewModel';
import { ItemSidePanel, type PanelFlush } from './ItemSidePanel';
import type { AdvancedViewProps } from './AdvancedItemEditor';
import { canOpenAdvanced, exerciseTitle, type BlockMemory } from './advancedEditorModel';
import { buildUndoPatch, findUndoTarget } from './itemSidePanelState';
import { CompareDays, type CompareMode, type CompareView } from './CompareDays';
import type { ResistanceInfo } from './compareWeeksModel';
import { compareSelection } from './compareDaysModel';
import { AnalysesView } from './AnalysesView';
import { duplicateBlockedReason, editorSnapshotOf, editorStatus } from './editorHeaderModel';

// Em leitura todos os cards ficam expandidos (sem tocar no estado persistido).
const NO_COLLAPSED_ITEMS: Set<string> = new Set();
// Leitura: o SlotEditor só consulta `.has(id)`; expande tudo para mostrar técnica/aquecimento/ajuste.
const ALL_ITEMS_EXPANDED = { has: () => true } as unknown as Set<string>;

function errorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) return fallback;
  // `detail` objeto ({error, message, ...}): ApiError.message fica no texto padrão de HTTP.
  const d = error.detail as { message?: unknown } | null | undefined;
  return typeof d?.message === 'string' && d.message ? d.message : error.message;
}

const GRID_ROW_OPTIONS = Array.from({ length: GRID_MAX_ROWS }, (_, i) => String(i + 1));
const GRID_COL_OPTIONS = Array.from({ length: GRID_MAX_COLS }, (_, i) => String(i + 1));

function sortableData(data: { current?: unknown } | null | undefined): SortableData | undefined {
  return data?.current as SortableData | undefined;
}

// Colisão filtrada pelo tipo do que está sendo arrastado: slot só enxerga
// slot; item só enxerga itens do MESMO slot (soltar em outro slot é ignorado
// — mover entre slots não é escopo).
const slotAwareCollision: CollisionDetection = (args) => {
  const active = sortableData(args.active.data);
  const droppableContainers = args.droppableContainers.filter((container) => {
    const data = sortableData(container.data);
    if (!active || !data) return false;
    if (active.type === 'slot') return data.type === 'slot';
    return data.type === 'item' && data.slotLocalId === active.slotLocalId;
  });
  return closestCenter({ ...args, droppableContainers });
};

/**
 * Builder de "Modelo de treino" (Fase 4, Etapa 15) — CRUD de slots cíclicos
 * (grupo muscular/cardio, sem exercício específico — `item_kind='exercise'`
 * foi removido do contrato atual), preview de ativação semanal e atribuição
 * a usuários. Mesmo padrão estrutural de TrainingTypeBuilderClient.tsx
 * (Etapa 14): `useParams()` resolve "novo" vs. id numérico em runtime
 * (compatível com `output: 'export'`).
 */
export function WorkoutPlanTemplateBuilderClient() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  // Em `output: 'export'` o `useParams()` devolve o slug do build
  // ("placeholder"), não o id da barra de endereços — ver
  // `useDynamicRouteParam`. `routeId` é `null` só no primeiro render.
  const routeId = useDynamicRouteParam(params.id);
  const isNew = routeId === 'novo';
  const numericId = routeId && !isNew ? Number(routeId) : null;

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [trainingTypeId, setTrainingTypeId] = useState<string | null>(null);
  const [volumeMode, setVolumeMode] = useState<VolumeMode>('percent_budget');
  // Modo de contagem do volume (073, Lote 3): valor de `VolumeCountingMode`
  // do motor; hidratado do Modelo/rascunho e enviado no PUT/POST, no
  // rascunho e no corpo do preview da metodologia.
  const [countingMode, setCountingMode] = useState<string>(DEFAULT_COUNTING_MODE);
  // M97 F3: objetivo do Modelo (valor de `GET /training-goals`). null = ainda
  // não informado: o PUT sem o campo preserva o gravado e a criação usa o default.
  const [trainingGoal, setTrainingGoal] = useState<string | null>(null);
  // #508: motor do Modelo (seletor nas configurações); ausente = a API preserva.
  const [trainingEngine, setTrainingEngine] = useState<string | null>(null);
  const trainingGoalsQuery = useTrainingGoals();
  const trainingGoals = trainingGoalsQuery.data;
  const [isActive, setIsActive] = useState(true);
  // Padrão do backend ao criar: público.
  // Modelo novo: null = o usuário ainda não escolheu (o POST omite o campo e o backend aplica o padrão).
  const [visibility, setVisibility] = useState<TemplateVisibility | null>(isNew ? null : 'publico');
  const [slots, setSlots] = useState<SlotState[]>([]);
  // M10: payload dos previews memoizado por identidade de `slots` (antes era
  // recalculado a cada render, 2x). Como os campos de texto/número só promovem
  // o valor ao estado no blur, `slots` não muda a cada tecla.
  // #356: as prévias mostram o cenário de UMA semana da rotação (a posição segue valendo um exercício); o que é
  // salvo continua `slotsToPayload(slots)` puro.
  const [rotationWeekChoice, setRotationWeek] = useState(1);
  const payloadSlots = useMemo(() => slotsToPayload(slots), [slots]);
  const maxRotationOptions = useMemo(() => maxOptionsInSlots(payloadSlots), [payloadSlots]);
  const rotationWeek = clampRotationWeek(rotationWeekChoice, maxRotationOptions);
  const previewSlots = useMemo(() => slotsForRotationWeek(payloadSlots, rotationWeek), [payloadSlots, rotationWeek]);
  // M11: linha de ativação por item. MESMA query/queryKey das tabelas de
  // preview (o React Query deduplica — nenhuma requisição extra por linha nem
  // por slot); o cliente só casa `items[]` da resposta com as linhas.
  // Modo 'percent_budget': o tipo de treino entra no preview (orçamento
  // projetado dos itens de grupo + `item_budgets` do resumo recolhido).
  const previewTrainingTypeId = trainingTypeId ? Number(trainingTypeId) : null;
  const { query: activationPreviewQuery, hasAnyFilledSlot: activationHasAnyFilledSlot } = useActivationPreviewQuery(
    previewSlots,
    volumeMode,
    previewTrainingTypeId,
  );
  const itemActivationByKey = useMemo(
    () => buildItemActivationLookup(previewSlots, activationPreviewQuery.data),
    [previewSlots, activationPreviewQuery.data],
  );
  // Fadiga prévia por item (faixa de cor do card): MESMA query; reordenar ou
  // editar séries muda o corpo e o preview devolve a fadiga já recalculada.
  const itemPriorFatigueByKey = useMemo(
    () => buildItemPriorFatigueLookup(previewSlots, activationPreviewQuery.data),
    [previewSlots, activationPreviewQuery.data],
  );
  // "Intensidade × Densidade": UM cálculo só, lido pela janela flutuante e pela
  // tabela. Pesos vêm da MESMA query do preview; RPE/reps/descanso/pico/técnica
  // vêm de `previewSlots` (não vão no corpo do preview — editá-los recalcula
  // aqui sem nova requisição).
  const { items: techniqueCatalog } = useAdvancedTechniques();
  const intensityDensityRows = useMemo(
    () => buildIntensityDensityByGroup(previewSlots, activationPreviewQuery.data, techniqueCatalog),
    [previewSlots, activationPreviewQuery.data, techniqueCatalog],
  );
  // M43: a MESMA query do painel "Metodologia de volume por grupo" alimenta a
  // linha de séries diretas de cada card do Modo B. A intenção declarada (que
  // entra no corpo/queryKey) mora aqui para painel e cards lerem a mesma
  // avaliação — nenhuma requisição extra por card. Falha do preview só some
  // com a linha; o builder segue.
  const [methodologyIntent, setMethodologyIntent] = useState<MethodologyIntentKind>('standard');
  const [methodologyTargetGroupIds, setMethodologyTargetGroupIds] = useState<string[]>([]);
  const methodologyNumericTargets = useMemo(
    () => methodologyTargetGroupIds.map(Number).filter((id) => Number.isFinite(id)),
    [methodologyTargetGroupIds],
  );
  const { query: methodologyVolumeQuery, hasAnyFilledSlot: methodologyHasAnyFilledSlot } = useMethodologyVolumeQuery(
    previewSlots,
    volumeMode,
    methodologyIntent,
    methodologyNumericTargets,
    countingMode,
  );
  // Lote 3: fatia de cada card por bloco, pronta do backend (`item_shares`).
  const itemDirectShareByKey = useMemo(
    () => buildItemDirectShareLookup(previewSlots, methodologyVolumeQuery.data),
    [previewSlots, methodologyVolumeQuery.data],
  );
  const isDesktop = useMediaQuery('(min-width: 62em)');
  // Sempre `false`: no primeiro render `routeId` ainda é `null`. Quem liga o
  // flag no caso "novo" é o efeito de hidratação abaixo.
  const [initialized, setInitialized] = useState(false);
  const [warnings, setWarnings] = useState<VolumeCoverageWarning[]>([]);
  // Avisos de segurança por item (PR-12) — vêm do GET do modelo e são
  // atualizados a cada save bem-sucedido. Não bloqueiam a edição.
  const [safetyWarnings, setSafetyWarnings] = useState<TemplateSafetyWarning[]>([]);
  // Mesma contagem dos cards (item com aviso na opção 1 ou nas alternativas conta 1), não o nº de avisos.
  const safetyItemCount = useMemo(
    () => slots.reduce((n, slot, i) => n + countSlotSafetyWarnings(safetyWarnings, i, slot), 0),
    [slots, safetyWarnings],
  );
  // Rascunho gerado pelo Motor de Periodização (PR-17). Preenchido só quando a
  // tela foi aberta pelo modal de geração; `null` em qualquer outro caso —
  // inclusive num "Novo modelo" comum. Enquanto ele existe, NADA foi gravado:
  // o modelo só passa a existir no "Salvar", que leva o `generation_log_id`
  // junto para o backend marcar `origin='periodization'`.
  const [periodizationSeed, setPeriodizationSeed] = useState<PeriodizationSeed | null>(null);
  // Cards de item_kind='equipment' expandidos (seção "Configurações
  // avançadas" — técnica/aquecimento/ajuste/pico de contração), por localId.
  const [expandedItemIds, setExpandedItemIds] = useState<Set<string>>(new Set());
  // Grade de slots (linhas x colunas, lida linha por linha = ordem do ciclo).
  // Vem do Modelo (migração 062) e é sempre enviada no save. Um "Novo modelo"
  // comum começa com uma linha de 4 (a grade padrão de 4 slots), para não
  // obrigar a mexer na grade antes do 2º slot.
  const [grid, setGrid] = useState<SlotGrid>(() => defaultGrid(GRID_MAX_COLS));
  // Teto de slots aceito no save: 8, ou a quantidade já gravada num Modelo
  // legado acima disso (o PUT do backend aceita até ela).
  const [savedSlotCount, setSavedSlotCount] = useState(0);
  // Slots recolhidos, por `localId`. Só no navegador: persistido como lista de
  // posições em `localStorage` por Modelo (nunca no modelo novo, sem id).
  // Independente de `expandedItemIds` (configurações avançadas do card).
  const [collapsedSlotIds, setCollapsedSlotIds] = useState<Set<string>>(new Set());
  // Cards de item recolhidos, por `localId` (o id do `SortableItem`, que
  // sobrevive à reordenação). Começam abertos. Persistidos em `localStorage`
  // por Modelo pelo `id` do item no servidor (`itemServerIds`), porque o
  // `localId` muda a cada carregamento e a posição muda ao arrastar.
  const [collapsedItemIds, setCollapsedItemIds] = useState<Set<string>>(new Set());
  // `localId` -> `id` do item salvo: da hidratação e refeito a cada save (a
  // versão nova grava itens com ids novos). Item ainda não salvo não está aqui.
  const [itemServerIds, setItemServerIds] = useState<Map<string, number>>(new Map());
  // Foto dos slots enviados no último save, para casar com os ids da resposta.
  const savedSlotsSnapshot = useRef<SlotState[] | null>(null);
  // #494: foto do último carregado/salvo (`baseline`) e a do save em andamento; o ponto do cabeçalho compara.
  const [baseline, setBaseline] = useState<string | null>(null);
  const savingSnapshot = useRef<string | null>(null);
  // Rascunho do Modelo (migração 067): `updated_at` do rascunho que está no
  // editor, ou `null` quando o editor mostra a versão publicada.
  const [draftUpdatedAt, setDraftUpdatedAt] = useState<string | null>(null);
  // Itens vindos do rascunho não têm `id` no servidor: enquanto o editor
  // mostra o rascunho, a lista de cards recolhidos (por id) não é regravada,
  // para não apagar a da versão publicada.
  const [itemIdsFromDraft, setItemIdsFromDraft] = useState(false);
  const [activeDragSlotId, setActiveDragSlotId] = useState<string | null>(null);
  const dndSensors = useSensors(
    // Distância mínima: clique na alça e foco nos campos não viram arraste.
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  function toggleSlotCollapsed(slotLocalId: string) {
    setCollapsedSlotIds((prev) => {
      const next = new Set(prev);
      if (next.has(slotLocalId)) next.delete(slotLocalId);
      else next.add(slotLocalId);
      return next;
    });
  }

  function setAllSlotsCollapsed(collapsed: boolean) {
    setCollapsedSlotIds(collapsed ? new Set(slots.map((s) => s.localId)) : new Set());
  }

  function toggleItemCollapsed(itemLocalId: string) {
    setCollapsedItemIds((prev) => toggleCollapsedItem(prev, itemLocalId));
  }

  function setSlotItemsCollapsed(itemLocalIds: string[], collapsed: boolean) {
    setCollapsedItemIds((prev) => setItemsCollapsed(prev, itemLocalIds, collapsed));
  }

  function toggleItemExpanded(itemLocalId: string) {
    setExpandedItemIds((prev) => {
      const next = new Set(prev);
      if (next.has(itemLocalId)) next.delete(itemLocalId);
      else next.add(itemLocalId);
      return next;
    });
  }

  const [assignOpened, { open: openAssign, close: closeAssign }] = useDisclosure(false);
  const [redundancyOpen, { toggle: toggleRedundancy, close: closeRedundancy }] = useDisclosure(false);

  const templateQuery = useQuery({
    queryKey: ['workout-plan-template', numericId],
    queryFn: () => apiFetch<WorkoutPlanTemplateDetail>(`/workout-plan-templates/${numericId}`),
    enabled: !isNew && !!numericId,
    retry: false,
  });

  // Rascunho (067): só quando o GET do Modelo diz que existe. Ao abrir, o
  // editor carrega o RASCUNHO, não a vigente.
  const hasDraft = Boolean(templateQuery.data?.has_draft);

  // Mesma query key do AppShellLayout/lista de Modelos — o React Query dedupa.
  // Só admin/PT veem as ações do histórico (reverter).
  const currentUserQuery = useQuery({
    queryKey: ['current-user'],
    queryFn: () => apiFetch<SessionUser>('/auth/me'),
    staleTime: 60_000,
    retry: false,
  });
  // Reverter versão: POST /workout-plan-templates/{id}/versions/{v}/revert = modelos.treino/editar
  // com dono ou escopo todos (decisão por Modelo, espelho de `template_access_decision`).
  const currentUserId = currentUserQuery.data?.id;
  const itemCtrl = modeloTreinoItemControls(
    currentUserQuery.data?.permissions,
    currentUserId,
    isNew ? { created_by_user_id: currentUserId } : { created_by_user_id: templateQuery.data?.created_by_user_id },
  );
  const canManageVersions = itemCtrl.canWrite;
  // Modelo salvo que o usuário só pode ver (público alheio): editor em somente leitura.
  // Fail-closed: até saber que `canWrite` é verdadeiro (inclui /auth/me carregando ou falho), fica em leitura.
  // Modelo novo: `canWrite` = "pode criar" (o dono é o próprio usuário).
  const readOnly = !itemCtrl.canWrite;
  // O aviso só aparece quando usuário e Modelo já carregaram e de fato não há permissão.
  const showReadOnlyNotice = readOnly && currentUserQuery.isSuccess && (isNew || !!templateQuery.data);

  // O rascunho não publicado é do dono: leitor nunca o busca (o GET /draft o aceitaria).
  const draftQuery = useQuery({
    queryKey: ['workout-plan-template-draft', numericId],
    queryFn: () => apiFetch<WorkoutPlanTemplateDraft>(`/workout-plan-templates/${numericId}/draft`),
    enabled: !isNew && !!numericId && hasDraft && itemCtrl.canWrite,
    retry: false,
  });

  const muscleGroupsQuery = useQuery({
    queryKey: ['muscle-groups-catalog'],
    queryFn: () => apiFetch<ApiListResponse<MuscleGroupOption>>('/muscle-groups'),
  });

  const trainingTypesQuery = useQuery({
    queryKey: ['training-types-for-templates'],
    queryFn: () => apiFetch<TrainingTypesApiListResponse<TrainingTypeListItem>>('/training-types'),
  });

  // Hidrata o estado do builder a partir do detalhe salvo (só uma vez) ou, em
  // `/modelos-treino/novo?origem=periodizacao`, do rascunho que o
  // `PeriodizationModal` deixou na sessão (PR-17).
  useEffect(() => {
    if (initialized) return;
    if (isNew) {
      // Id -> "novo" na mesma instância (#494): volta aos valores iniciais antes de semear.
      setName('');
      setDescription('');
      setTrainingTypeId(null);
      setVolumeMode('percent_budget');
      setCountingMode(DEFAULT_COUNTING_MODE);
      setTrainingGoal(null);
      setIsActive(true);
      setVisibility(null);
      setSlots([]);
      setGrid(defaultGrid(GRID_MAX_COLS));
      setSavedSlotCount(0);
      setItemServerIds(new Map());
      setItemIdsFromDraft(false);
      setCollapsedSlotIds(new Set());
      setCollapsedItemIds(new Set());
      setExpandedItemIds(new Set());
      setWarnings([]);
      setSafetyWarnings([]);
      setDraftUpdatedAt(null);
      setPeriodizationSeed(null);
      // A marca na URL é obrigatória: sem ela um "Novo modelo" comum jamais
      // herda um rascunho que tenha sobrado da sessão.
      const fromPeriodization =
        typeof window !== 'undefined' && hasPeriodizationOriginFlag(window.location.search);
      const seed = fromPeriodization ? readPeriodizationSeed() : null;
      if (seed) {
        const seedSlots = hydrateSlots(seed.slots);
        setName(seed.header.name);
        setDescription(seed.header.description);
        setTrainingTypeId(seed.header.trainingTypeId);
        setVolumeMode(seed.header.volumeMode);
        setCountingMode(normalizeCountingMode(seed.header.countingMode));
        // M97 F5: objetivo do Modelo pedido na geração (os overrides por dia já
        // vêm nos itens do rascunho).
        setTrainingGoal(seed.header.trainingGoal ?? null);
        setIsActive(seed.header.isActive);
        setSlots(seedSlots);
        setGrid(resolveGrid(seed.grid?.rows, seed.grid?.cols, seedSlots.length));
        setPeriodizationSeed(seed);
      }
      setInitialized(true);
      return;
    }
    if (!templateQuery.data) return;
    // `canWrite` só é conhecido após /auth/me: hidratar antes ignoraria o rascunho do dono.
    if (currentUserQuery.isPending) return;

    const detail = templateQuery.data;
    // Com rascunho (só para quem escreve), espera a leitura dele; se ela falhar
    // (ex.: descartado em outra aba), cai na vigente.
    const useDraft = detail.has_draft && itemCtrl.canWrite;
    if (useDraft && draftQuery.isPending) return;
    const draft = useDraft && draftQuery.data ? draftQuery.data : null;
    const source = draft ? draft.payload : detail;
    setName(source.name ?? '');
    setDescription(source.description || '');
    setTrainingTypeId(source.training_type_id != null ? String(source.training_type_id) : null);
    setVolumeMode(source.volume_mode || 'percent_budget');
    setCountingMode(normalizeCountingMode(source.volume_counting_mode));
    setTrainingGoal(source.training_goal ?? null);
    // O motor vem do GET do Modelo (fonte da verdade); rascunho antigo sem o campo não o zera.
    setTrainingEngine(source.training_engine ?? detail.training_engine ?? null);
    setIsActive(source.is_active ?? true);
    setVisibility(source.visibility ?? detail.visibility ?? 'publico');
    const { slots: hydratedSlots, itemServerIds: hydratedItemServerIds } = hydrateSlotsWithItemIds(
      source.slots ?? [],
    );
    setSlots(hydratedSlots);
    setItemServerIds(hydratedItemServerIds);
    setItemIdsFromDraft(Boolean(draft));
    setCollapsedItemIds(
      hydrateCollapsedItems(hydratedSlots, hydratedItemServerIds, readCollapsedItemIds(detail.id)),
    );
    setGrid(resolveGrid(source.grid_rows, source.grid_cols, hydratedSlots.length));
    // Teto de slots do legado: o que a versão PUBLICADA tem.
    setSavedSlotCount((detail.slots || []).length);
    setCollapsedSlotIds(hydrateCollapsed(hydratedSlots, readCollapsedPositions(detail.id)));
    // Avisos são da versão publicada e casam itens por posição: com o
    // rascunho no editor eles apontariam para os itens errados. A publicação
    // recalcula tudo.
    setWarnings(draft ? [] : detail.volume_coverage_warnings || []);
    setSafetyWarnings(draft ? [] : detail.safety_warnings || []);
    setDraftUpdatedAt(draft ? draft.updated_at : null);
    setInitialized(true);
  }, [isNew, initialized, templateQuery.data, draftQuery.isPending, draftQuery.data, currentUserQuery.isPending, itemCtrl.canWrite]);

  // Id já hidratado: no render da troca A -> B os efeitos de persistência não gravam os colapsos de A em B.
  const hydratedIdRef = useRef(numericId);
  // "Novo" -> id logo após publicar o modelo novo (POST): é o mesmo rascunho em tela, não rehidrata.
  // Guarda o id criado (`data.id`): só esse id, e não qualquer navegação seguinte, pula a rehidratação.
  const justPublishedRef = useRef<number | null>(null);
  // Persiste os slots recolhidos por POSIÇÃO (o `localId` muda a cada
  // carregamento). Reordenar slots move a posição junto. Modelo novo não grava.
  useEffect(() => {
    if (!initialized || !numericId) return;
    if (hydratedIdRef.current !== numericId && (numericId == null || justPublishedRef.current !== numericId)) return;
    writeCollapsedPositions(numericId, serializeCollapsed(slots, collapsedSlotIds));
  }, [initialized, numericId, slots, collapsedSlotIds]);

  // Persiste os cards recolhidos pelo `id` do item no servidor. Ids de itens
  // removidos somem da lista; item ainda não salvo só entra após o save.
  useEffect(() => {
    if (!initialized || !numericId || itemIdsFromDraft) return;
    if (hydratedIdRef.current !== numericId && (numericId == null || justPublishedRef.current !== numericId)) return;
    writeCollapsedItemIds(numericId, serializeCollapsedItems(slots, collapsedItemIds, itemServerIds));
  }, [initialized, numericId, slots, collapsedItemIds, itemServerIds, itemIdsFromDraft]);

  const muscleGroupOptions = (muscleGroupsQuery.data?.items || []).map((g) => ({ value: String(g.id), label: g.name }));
  const muscleGroupNameById = useMemo(() => {
    const map = new Map<number, string>();
    for (const g of muscleGroupsQuery.data?.items || []) map.set(g.id, g.name);
    return map;
  }, [muscleGroupsQuery.data]);
  // Agregação da metodologia: o resumo do slot recolhido soma subgrupos no
  // grupo principal (raiz da cadeia `methodology_parent_group_id`).
  const muscleGroupParentById = useMemo(() => {
    const map = new Map<number, number | null>();
    for (const g of muscleGroupsQuery.data?.items || []) map.set(g.id, g.methodology_parent_group_id ?? null);
    return map;
  }, [muscleGroupsQuery.data]);
  const trainingTypeOptions = (trainingTypesQuery.data?.items || []).map((t) => ({ value: String(t.id), label: t.name }));

  // Legado com mais de 8 slots: exibido inteiro numa grade de 4 colunas que
  // cresce além de 2 linhas, sem permitir adicionar (só proteção).
  const legacyOverflow = isLegacyOverflow(slots.length);
  const slotAddAllowed = canAddSlot(grid, slots.length);
  const addSlotBlockedReason =
    slots.length >= MAX_TEMPLATE_SLOTS
      ? `Um modelo pode ter no máximo ${MAX_TEMPLATE_SLOTS} slots.`
      : `A grade ${grid.rows}x${grid.cols} está cheia — aumente as linhas ou colunas para adicionar um slot.`;
  // No celular (1 coluna) basta uma célula livre; no desktop, todas as da grade.
  const freeCells = legacyOverflow ? 0 : Math.max(gridCapacity(grid) - slots.length, 0);
  const emptyCellCount = isDesktop ? freeCells : Math.min(freeCells, 1);

  function addSlot() {
    if (!canAddSlot(grid, slots.length)) return;
    setSlots((prev) => [...prev, newSlot(prev.length + 1)]);
  }

  // Reduzir a grade abaixo da quantidade de slots é bloqueado — nunca apaga
  // slot sozinho.
  function resizeGrid(patch: Partial<SlotGrid>) {
    const next = { ...grid, ...patch };
    if (!canResizeGrid(next, slots.length)) {
      notifications.show({
        color: 'yellow',
        title: 'Grade pequena demais',
        message: `A grade ${next.rows}x${next.cols} comporta ${gridCapacity(next)} slots, mas o modelo tem ${slots.length}. Remova slots antes de reduzir a grade.`,
      });
      return;
    }
    setGrid(next);
  }

  function removeSlot(localId: string) {
    setSlots((prev) => prev.filter((s) => s.localId !== localId));
  }

  function moveSlot(localId: string, direction: -1 | 1) {
    setSlots((prev) => {
      const index = prev.findIndex((s) => s.localId === localId);
      if (index < 0) return prev;
      return reorderSlots(prev, index, index + direction);
    });
  }

  function updateSlot(localId: string, patch: Partial<SlotState>) {
    setSlots((prev) => prev.map((s) => (s.localId === localId ? { ...s, ...patch } : s)));
  }

  function addItem(slotLocalId: string, kind: WorkoutPlanTemplateItemKind) {
    setSlots((prev) =>
      prev.map((s) => (s.localId === slotLocalId ? { ...s, items: [...s.items, newItem(kind)] } : s)),
    );
  }

  // Muda o modo do template — decisão única por template (não por slot).
  // Itens incompatíveis com o novo modo ('muscle_group' ao ir para
  // 'equipment_series', ou 'equipment' ao voltar para 'percent_budget') são
  // removidos, com aviso, para não deixar o payload num estado que o backend
  // rejeitaria (_validate_template_payload).
  function handleVolumeModeChange(next: VolumeMode) {
    if (next === volumeMode) return;
    const incompatibleKind: WorkoutPlanTemplateItemKind = next === 'equipment_series' ? 'muscle_group' : 'equipment';
    let removedCount = 0;
    setSlots((prev) =>
      prev.map((s) => {
        const kept = s.items.filter((it) => it.item_kind !== incompatibleKind);
        removedCount += s.items.length - kept.length;
        return { ...s, items: kept };
      }),
    );
    if (removedCount > 0) {
      notifications.show({
        color: 'yellow',
        title: 'Itens removidos',
        message: `${removedCount} item(ns) incompatível(is) com o novo modo foram removidos dos slots.`,
      });
    }
    setVolumeMode(next);
    // Motor 'equipment_series' ignora training_type_id (só o motor v2 de
    // 'percent_budget' usa a meta semanal da meta de ativação). Ao trocar
    // para 'equipment_series' o campo é ocultado e zerado; ao voltar para
    // 'percent_budget' o Select reaparece vazio — não restaura o valor
    // anterior automaticamente.
    if (next === 'equipment_series') {
      setTrainingTypeId(null);
    }
  }

  function updateItem(slotLocalId: string, itemLocalId: string, patch: Partial<ItemState>) {
    setSlots((prev) =>
      prev.map((s) =>
        s.localId === slotLocalId
          ? { ...s, items: s.items.map((it) => (it.localId === itemLocalId ? { ...it, ...patch } : it)) }
          : s,
      ),
    );
  }

  function handleDragStart(event: DragStartEvent) {
    const data = sortableData(event.active.data);
    setActiveDragSlotId(data?.type === 'slot' ? String(event.active.id) : null);
  }

  // Um só `DndContext` para slots e itens (dnd-kit), distinguidos pelo `data`
  // do `useSortable`:
  //   - slot sobre slot: reordena o ciclo (a posição na grade É o `sequence`);
  //   - item sobre item do MESMO slot (M9): reordena só o array em memória —
  //     `item_order` é recalculado como `itemIndex + 1` no save. Item sobre
  //     outro slot é ignorado (mover entre slots não é escopo).
  // Os ids são sempre `localId` (chaves estáveis, nunca o índice).
  function handleDragEnd(event: DragEndEvent) {
    setActiveDragSlotId(null);
    if (readOnly) return;
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const activeData = sortableData(active.data);
    const overData = sortableData(over.data);
    if (!activeData || !overData) return;
    const activeId = String(active.id);
    const overId = String(over.id);

    if (activeData.type === 'slot') {
      if (overData.type !== 'slot') return;
      setSlots((prev) => {
        const from = prev.findIndex((s) => s.localId === activeId);
        const to = prev.findIndex((s) => s.localId === overId);
        return reorderSlots(prev, from, to);
      });
      return;
    }

    if (overData.type !== 'item' || overData.slotLocalId !== activeData.slotLocalId) return;
    setSlots((prev) =>
      prev.map((s) => {
        if (s.localId !== activeData.slotLocalId) return s;
        const from = s.items.findIndex((it) => it.localId === activeId);
        const to = s.items.findIndex((it) => it.localId === overId);
        if (from < 0 || to < 0) return s;
        return { ...s, items: arrayMove(s.items, from, to) };
      }),
    );
  }

  function removeItem(slotLocalId: string, itemLocalId: string) {
    setSlots((prev) =>
      prev.map((s) =>
        s.localId === slotLocalId ? { ...s, items: s.items.filter((it) => it.localId !== itemLocalId) } : s,
      ),
    );
  }

  // Atalho de UI (não persistido, não enviado ao backend): copia o valor de
  // Min %/Max % informado no header do slot para priority_min_pct/
  // priority_max_pct de TODOS os itens item_kind='muscle_group' desse slot
  // especificamente, sobrescrevendo qualquer valor já preenchido item a
  // item. Não altera outros slots nem trava a edição individual depois — o
  // usuário continua podendo sobrescrever item a item após aplicar o lote.
  function applyBatchPctToSlot(slotLocalId: string, draft: BatchPctDraft) {
    setSlots((prev) =>
      prev.map((s) => (s.localId === slotLocalId ? { ...s, items: applyBatchPctToItems(s.items, draft) } : s)),
    );
  }

  // Corpo do PUT do Modelo — o MESMO para publicar e para o rascunho (067).
  function buildPayload(): WorkoutPlanTemplatePayload {
    return {
      name,
      description: description || null,
      training_type_id: trainingTypeId ? Number(trainingTypeId) : null,
      volume_mode: volumeMode,
      volume_counting_mode: countingMode,
      ...(trainingGoal != null ? { training_goal: trainingGoal } : {}),
      ...(trainingEngine != null ? { training_engine: trainingEngine } : {}),
      is_active: isActive,
      ...(visibility != null ? { visibility } : {}),
      // Só num rascunho de periodização ainda não salvo. É isto que marca
      // `origin='periodization'` no backend e fecha a auditoria da geração;
      // sem enviar, o modelo nasceria `manual` e o log ficaria órfão.
      ...(isNew && periodizationSeed?.generationLogId != null
        ? { generation_log_id: periodizationSeed.generationLogId }
        : {}),
      // Sempre os dois campos (só o legado com mais de 8 slots vai sem grade).
      ...gridPayload(grid, slots.length),
      slots: slotsToPayload(slots),
    };
  }

  // "Salvar rascunho" (067): grava o estado do editor sem criar versão, tolerando
  // modelo incompleto, mas o servidor ainda valida o RPE (fora da escala = 422,
  // mostrado com o item apontado). Só para Modelo já publicado.
  const saveDraftMutation = useMutation({
    mutationFn: () => {
      const payload = buildPayload();
      savingSnapshot.current = editorSnapshotOf(payload);
      return apiFetch<WorkoutPlanTemplateDraft>(`/workout-plan-templates/${numericId}/draft`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
    },
    onSuccess: async (draft) => {
      setBaseline(savingSnapshot.current);
      setDraftUpdatedAt(draft.updated_at);
      qc.setQueryData(['workout-plan-template-draft', numericId], draft);
      qc.setQueryData<WorkoutPlanTemplateDetail>(['workout-plan-template', numericId], (old) =>
        old ? { ...old, has_draft: true, draft_updated_at: draft.updated_at } : old,
      );
      await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
      notifications.show({ color: 'green', message: draftSavedMessage(draft.updated_at) });
    },
    onError: (error: unknown) => {
      const info = templateSaveError(error, 'Não foi possível salvar o rascunho.', 'Erro ao salvar rascunho');
      notifications.show({
        color: 'red',
        title: info.titulo,
        message: info.mensagem,
        autoClose: info.seguranca ? false : undefined,
        withCloseButton: true,
      });
    },
  });

  // "Descartar rascunho": apaga no servidor e recarrega a versão publicada.
  const discardDraftMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ status: string }>(`/workout-plan-templates/${numericId}/draft`, { method: 'DELETE' }),
    onSettled: async (_data, error) => {
      // 404 = já não havia rascunho (descartado em outra aba): mesmo efeito.
      if (error && !(error instanceof ApiError && error.status === 404)) {
        notifications.show({
          color: 'red',
          message: errorMessage(error, 'Não foi possível descartar o rascunho.'),
        });
        return;
      }
      forgetDraft();
      setInitialized(false);
      await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
      notifications.show({ color: 'gray', message: 'Rascunho descartado. O editor voltou para a versão publicada.' });
    },
  });

  // O rascunho deixou de existir no servidor (publicado, revertido ou
  // descartado): o cache e o aviso do topo acompanham.
  function forgetDraft() {
    setDraftUpdatedAt(null);
    setItemIdsFromDraft(false);
    qc.removeQueries({ queryKey: ['workout-plan-template-draft', numericId] });
    qc.setQueryData<WorkoutPlanTemplateDetail>(['workout-plan-template', numericId], (old) =>
      old ? { ...old, has_draft: false, draft_updated_at: null } : old,
    );
  }

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      savingSnapshot.current = editorSnapshotOf(payload);
      savedSlotsSnapshot.current = slots;
      const path = isNew ? '/workout-plan-templates' : `/workout-plan-templates/${numericId}`;
      const method = isNew ? 'POST' : 'PUT';
      return apiFetch<WorkoutPlanTemplateDetail>(path, { method, body: JSON.stringify(payload) });
    },
    onSuccess: async (data) => {
      setBaseline(savingSnapshot.current);
      await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
      setWarnings(data.volume_coverage_warnings || []);
      setSafetyWarnings(data.safety_warnings || []);
      // Versão nova = itens com ids novos: refaz o mapa para os cards
      // recolhidos continuarem lembrados depois de recarregar.
      if (savedSlotsSnapshot.current && Array.isArray(data.slots)) {
        setItemServerIds(mapSavedItemServerIds(savedSlotsSnapshot.current, data.slots));
      }
      savedSlotsSnapshot.current = null;
      // PR4 + 067: o PUT diz se gerou versão nova ("Publicado como vN") ou
      // não ("Modelo atualizado (sem nova versão)"). Criação = v1.
      notifications.show({
        color: 'green',
        message: isNew ? publishNotice({ version_created: true, current_version: data.current_version }) : publishNotice(data),
      });
      if (!isNew) forgetDraft();
      if (isNew) {
        // O rascunho virou modelo: não deve sobrar nada na sessão para
        // reabrir depois.
        clearPeriodizationSeed();
        setPeriodizationSeed(null);
        justPublishedRef.current = data.id;
        router.replace(`/modelos-treino/${data.id}`);
      } else {
        await qc.invalidateQueries({ queryKey: ['workout-plan-template', numericId] });
        await qc.invalidateQueries({ queryKey: ['workout-plan-template-versions', numericId] });
      }
    },
    onError: (error: unknown) => {
      // 422 de segurança (PR-12/D14) fica aberto até o usuário ler; validação
      // (Pydantic/regra do modelo) ganha título próprio e o item apontado.
      const info = templateSaveError(error, 'Erro ao salvar modelo de treino.');
      notifications.show({
        color: 'red',
        title: info.titulo,
        message: info.mensagem,
        autoClose: info.seguranca ? false : undefined,
        withCloseButton: true,
      });
    },
  });

  function handleSave() {
    if (!name.trim()) {
      notifications.show({ color: 'red', message: 'Informe um nome para o modelo de treino.' });
      return;
    }
    const payloadGrid = gridPayload(grid, slots.length);
    const validationError = validateSlots(slots, volumeMode, trainingTypeId, {
      grid: payloadGrid.grid_rows != null && payloadGrid.grid_cols != null ? grid : null,
      maxSlots: Math.max(MAX_TEMPLATE_SLOTS, savedSlotCount),
    });
    if (validationError) {
      notifications.show({ color: 'red', title: 'Modelo inválido', message: validationError });
      return;
    }
    saveMutation.mutate();
  }

  /**
   * Descarta o rascunho gerado. Não há nada a apagar em banco (nenhum INSERT
   * aconteceu): basta limpar a sessão e voltar para a listagem — o `DELETE` de
   * modelo não é nem chamado, porque não existe modelo.
   */
  function discardDraft() {
    clearPeriodizationSeed();
    setPeriodizationSeed(null);
    notifications.show({ color: 'gray', message: 'Rascunho descartado. Nenhum modelo foi criado.' });
    router.push('/modelos-treino');
  }

  // Editor desktop (#460): aba, seleção, par de Comparar e pedido de saída do painel moram aqui, no pai
  // das abas, para sobreviver à troca de aba. Só valem quando `isDesktop`; o mobile não os usa.
  const [desktopTab, setDesktopTab] = useState<DesktopEditorTab>('semana');
  const [settingsView, setSettingsView] = useState<TemplateSettingsSubview>('geral');
  const [selection, setSelection] = useState<{ slotLocalId: string; itemLocalId: string } | null>(null);
  // Por localId: reordenar os dias não troca os dias escolhidos.
  const [comparePair, setComparePair] = useState<string[] | null>(null);
  const [compareView, setCompareView] = useState<CompareView>('movimento');
  const [compareMode, setCompareMode] = useState<CompareMode>('semanas');
  const [compareWeeksDay, setCompareWeeksDay] = useState<string | null>(null);
  // Aplicação automática do painel (#494): o painel registra aqui o flush da edição pendente.
  const panelFlushRef = useRef<PanelFlush | null>(null);
  // #494: Semana em Lista (cards) ou Grade (a grade de `SlotEditor` de sempre).
  const [weekLayout, setWeekLayout] = useState<'lista' | 'grade'>('lista');
  const { ref: desktopHeaderRef, height: desktopHeaderHeight } = useElementSize<HTMLDivElement>();

  // Derivada de `slots` a cada render: rehidratação (reverter, descartar) e troca de modo trocam os
  // localIds, e o item não encontrado vira "sem seleção".
  const selectedSlotIndex = selection ? slots.findIndex((s) => s.localId === selection.slotLocalId) : -1;
  const selectedSlot = selectedSlotIndex >= 0 ? slots[selectedSlotIndex] : null;
  const selectedItemIndex = selectedSlot
    ? selectedSlot.items.findIndex((it) => it.localId === selection?.itemLocalId)
    : -1;
  const selectedItem = selectedSlot && selectedItemIndex >= 0 ? selectedSlot.items[selectedItemIndex] : null;
  const panelMounted = isDesktop && desktopTab === 'semana' && weekLayout === 'lista' && selectedItem != null;
  // #499: "Edição avançada" ocupa o lugar da Semana + painel; é o mesmo painel (mesmo flush) em largura total.
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const advancedMemoryRef = useRef(new Map<string, BlockMemory>());
  const advancedEligible = selectedItem != null && canOpenAdvanced(volumeMode, selectedItem);
  useEffect(() => {
    if (!panelMounted || !advancedEligible) setAdvancedOpen(false);
  }, [panelMounted, advancedEligible]);
  const advancedMounted = panelMounted && advancedOpen && advancedEligible;
  // Slots atuais para o Desfazer da notificação (o closure do botão é de um render antigo).
  const slotsRef = useRef(slots);
  slotsRef.current = slots;

  // Trocar de seleção, de aba, de Lista/Grade ou fechar aplica antes a edição pendente do painel ao rascunho
  // em tela (com notificação e Desfazer). Sem painel montado o ref é null e não há pendência a perder.
  function guardedLeave(proceed: () => void) {
    panelFlushRef.current?.();
    proceed();
  }
  // Sair da tela: o Desfazer da última aplicação não tem mais efeito, então a notificação some.
  function leaveTo(path: string) {
    guardedLeave(() => {
      if (lastApplyIdRef.current) notifications.hide(lastApplyIdRef.current);
      router.push(path);
    });
  }

  // Aplicação do painel: grava no rascunho em tela e oferece Desfazer numa notificação discreta.
  const applySeqRef = useRef(0);
  const lastApplyIdRef = useRef<string | null>(null);
  function applyPanelPatch(slotLocalId: string, itemLocalId: string, patch: Partial<ItemState>, before: ItemState) {
    updateItem(slotLocalId, itemLocalId, patch);
    const id = `item-panel-apply-${++applySeqRef.current}`;
    lastApplyIdRef.current = id;
    notifications.show({
      id,
      color: 'gray',
      autoClose: 6000,
      withCloseButton: true,
      message: (
        <Group gap="xs" justify="space-between" wrap="nowrap">
          <Text size="sm">Alterações do exercício aplicadas ao rascunho.</Text>
          <Button
            size="compact-xs"
            variant="subtle"
            onClick={() => {
              notifications.hide(id);
              undoPanelApply(slotLocalId, itemLocalId, patch, before);
            }}
          >
            Desfazer
          </Button>
        </Group>
      ),
    });
  }
  // Desfazer: só age se o item ainda existe (mesmo localId); removido ou rehidratado, avisa e não faz nada.
  // Campo editado de novo depois da aplicação mantém o valor novo (`buildUndoPatch` com o item atual).
  function undoPanelApply(slotLocalId: string, itemLocalId: string, patch: Partial<ItemState>, before: ItemState) {
    if (!findUndoTarget(slotsRef.current, slotLocalId, itemLocalId)) {
      notifications.show({
        color: 'yellow',
        message: 'Não foi possível desfazer: o exercício foi removido ou recarregado.',
      });
      return;
    }
    setSlots((prev) =>
      prev.map((s) =>
        s.localId === slotLocalId
          ? {
              ...s,
              items: s.items.map((it) => (it.localId === itemLocalId ? { ...it, ...buildUndoPatch(before, patch, it) } : it)),
            }
          : s,
      ),
    );
  }

  // Salvar/Publicar gravam o que está no painel. Com aplicação, a gravação roda num efeito DEPOIS do commit
  // do estado, para o payload sair com os `slots` já com o patch (nunca o closure defasado).
  const [saveAfterCommit, setSaveAfterCommit] = useState<'draft' | 'publish' | null>(null);
  function requestSave(kind: 'draft' | 'publish') {
    if (panelFlushRef.current?.()) setSaveAfterCommit(kind);
    else if (kind === 'draft') saveDraftMutation.mutate();
    else handleSave();
  }
  // Duplicar copia a versão salva: se o painel aplicou algo agora, o modelo passa a ter alteração não salva.
  function requestDuplicate() {
    if (panelFlushRef.current?.()) {
      notifications.show({ color: 'yellow', message: 'O exercício aberto foi aplicado ao rascunho. Salve antes de duplicar.' });
      return;
    }
    duplicateMutation.mutate();
  }
  // Fica DEPOIS dos useMutation (saveDraftMutation/handleSave): o efeito os chama.
  useEffect(() => {
    if (!saveAfterCommit) return;
    setSaveAfterCommit(null);
    if (saveAfterCommit === 'draft') saveDraftMutation.mutate();
    else handleSave();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saveAfterCommit]);

  function changeDesktopTab(tab: DesktopEditorTab) {
    if (tab !== desktopTab) guardedLeave(() => setDesktopTab(tab));
  }

  // #494: estado do cabeçalho. `baseline` nasce na hidratação (e volta a nascer a cada rehidratação).
  const editorSnapshot = useMemo(
    () => (initialized ? editorSnapshotOf(buildPayload()) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [initialized, name, description, trainingTypeId, volumeMode, countingMode, trainingGoal, isActive, visibility, grid, slots],
  );
  useEffect(() => {
    if (!initialized) setBaseline(null);
    else if (baseline == null) setBaseline(editorSnapshot);
  }, [initialized, baseline, editorSnapshot]);
  const dirty = baseline != null && editorSnapshot !== baseline;

  // #494 Duplicar modelo: mesmo endpoint e permissão (`canDuplicate`) da lista; o servidor copia o que está salvo.
  const duplicateMutation = useMutation({
    mutationFn: () =>
      apiFetch<WorkoutPlanTemplateDetail>(`/workout-plan-templates/${numericId}/duplicate`, { method: 'POST' }),
    onSuccess: async (data) => {
      notifications.show({
        color: 'green',
        message: 'Cópia criada como privada e sua. Ela já está aberta para editar.',
      });
      await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
      router.push(`/modelos-treino/${data.id}`);
    },
    onError: (error) => {
      notifications.show({ color: 'red', message: errorMessage(error, 'Não foi possível duplicar o modelo.') });
    },
  });
  // A instância segue montada entre ids (`useDynamicRouteParam`): id -> id, id -> "novo" e "novo" -> id
  // rehidratam. Exceção: "novo" -> id logo após publicar o modelo novo, que é o mesmo rascunho em tela.
  useEffect(() => {
    const published = numericId != null && justPublishedRef.current === numericId && hydratedIdRef.current == null;
    justPublishedRef.current = null;
    if (numericId !== hydratedIdRef.current && !published) {
      setSelection(null);
      setComparePair(null);
      closeRedundancy();
      setInitialized(false);
    }
    hydratedIdRef.current = numericId;
  }, [numericId, closeRedundancy]);

  // #494 Descartar alterações: rehidrata do último carregado/salvo (rascunho do servidor, vigente ou seed).
  const [discardChangesOpened, { open: openDiscardChanges, close: closeDiscardChanges }] = useDisclosure(false);
  const [discardDraftOpened, { open: openDiscardDraft, close: closeDiscardDraft }] = useDisclosure(false);
  function discardChanges() {
    closeDiscardChanges();
    setSelection(null);
    setComparePair(null);
    closeRedundancy();
    setInitialized(false);
  }

  // #494 "Editar este dia" (Comparar): volta à Semana e leva o foco até o dia, depois do commit da aba.
  const [focusDaySeq, setFocusDaySeq] = useState<number | null>(null);
  const weekColumnRef = useRef<HTMLDivElement>(null);
  const weekScrollTopRef = useRef(0);
  useIsomorphicEffect(() => {
    if (!advancedMounted && weekColumnRef.current) weekColumnRef.current.scrollTop = weekScrollTopRef.current;
  }, [advancedMounted]);
  useEffect(() => {
    if (focusDaySeq == null || desktopTab !== 'semana') return;
    const day = weekColumnRef.current?.querySelectorAll<HTMLElement>('[data-testid="week-slot"]')[focusDaySeq - 1];
    day?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    // Alvo habilitado; sem nenhum (somente leitura), o próprio card (`tabIndex={-1}`).
    (day?.querySelector<HTMLElement>('input:not([disabled]), button:not([disabled])') ?? day)?.focus({
      preventScroll: true,
    });
    setFocusDaySeq(null);
  }, [focusDaySeq, desktopTab]);
  function editDay(sequence: number) {
    guardedLeave(() => {
      setDesktopTab('semana');
      setWeekLayout('lista');
      setFocusDaySeq(sequence);
    });
  }

  function selectWeekItem(next: WeekOverviewSelection) {
    if (selectedItem && selectedSlot && itemKey(selectedSlot.localId, selectedItem.localId) === next.key) return;
    guardedLeave(() => setSelection({ slotLocalId: next.slotLocalId, itemLocalId: next.itemLocalId }));
  }

  // Remoção pelo painel (já confirmada no modal do painel): remove e limpa a seleção.
  function removeSelectedItem() {
    if (!selectedSlot || !selectedItem) return;
    removeItem(selectedSlot.localId, selectedItem.localId);
    setSelection(null);
  }

  // Remoção pela lista da Semana: confirma no modal e, se era o item aberto no painel, limpa a seleção.
  const [removeItemRequest, setRemoveItemRequest] = useState<{ slotLocalId: string; itemLocalId: string } | null>(null);
  function removeWeekItem(slotLocalId: string, itemLocalId: string) {
    setRemoveItemRequest({ slotLocalId, itemLocalId });
  }
  function confirmRemoveWeekItem() {
    if (!removeItemRequest) return;
    const { slotLocalId, itemLocalId } = removeItemRequest;
    setRemoveItemRequest(null);
    removeItem(slotLocalId, itemLocalId);
    if (selection?.slotLocalId === slotLocalId && selection.itemLocalId === itemLocalId) {
      setSelection(null);
    }
  }

  // Na Semana, dia com exercícios só sai com confirmação (na grade segue como hoje).
  const [removeSlotRequest, setRemoveSlotRequest] = useState<{ localId: string; count: number } | null>(null);
  function removeWeekSlot(localId: string) {
    const count = slots.find((s) => s.localId === localId)?.items.length ?? 0;
    if (count > 0) setRemoveSlotRequest({ localId, count });
    else removeSlot(localId);
  }
  function confirmRemoveWeekSlot() {
    if (removeSlotRequest) removeSlot(removeSlotRequest.localId);
    setRemoveSlotRequest(null);
  }

  function duplicateWeekSlot(localId: string) {
    if (!canAddSlot(grid, slots.length)) return;
    setSlots((prev) => duplicateSlot(prev, localId));
  }

  // Setas da Semana: reordena dentro do slot, no mesmo `setSlots` do arraste da grade.
  function moveItem(slotLocalId: string, itemLocalId: string, direction: -1 | 1) {
    setSlots((prev) =>
      prev.map((s) => {
        if (s.localId !== slotLocalId) return s;
        const from = s.items.findIndex((it) => it.localId === itemLocalId);
        const to = from + direction;
        if (from < 0 || to < 0 || to >= s.items.length) return s;
        return { ...s, items: arrayMove(s.items, from, to) };
      }),
    );
  }

  // Nome do exercício na Semana: MESMA query (chave, URL e condição) do Select do card, compartilhada
  // pelo React Query; só no desktop, para o mobile manter as requisições de hoje.
  const weekExerciseGroups = useMemo(() => {
    if (!isDesktop) return [];
    const names = new Set<string>();
    for (const s of slots) {
      for (const it of s.items) {
        if (it.item_kind !== 'equipment' || it.muscle_group_id == null) continue;
        const groupName = muscleGroupNameById.get(it.muscle_group_id);
        if (groupName) names.add(groupName);
      }
    }
    return [...names];
  }, [isDesktop, slots, muscleGroupNameById]);
  const weekExerciseQueries = useQueries({
    queries: weekExerciseGroups.map((groupName) => ({
      queryKey: ['equipment-exercises-for-group', groupName],
      queryFn: () =>
        apiFetch<EquipmentApiListResponse<EquipmentExerciseLink>>(
          `/equipment-exercises?active_only=true&primary_group=${encodeURIComponent(groupName || '')}`,
        ),
    })),
  });
  const exerciseLabelByPair = new Map<string, string>();
  const equipmentInfoByPair = new Map<string, { photo_url: string | null; equipment_name: string }>();
  const movementByPair = new Map<string, string | null>();
  const resistanceByPair = new Map<string, ResistanceInfo>();
  for (const q of weekExerciseQueries) {
    for (const m of q.data?.items ?? []) {
      equipmentInfoByPair.set(`${m.equipment_id}:${m.exercise_id}`, m);
      movementByPair.set(`${m.equipment_id}:${m.exercise_id}`, m.exercise_movement ?? null);
      resistanceByPair.set(`${m.equipment_id}:${m.exercise_id}`, m);
      // Mesmo rótulo do Select do card.
      exerciseLabelByPair.set(
        `${m.equipment_id}:${m.exercise_id}`,
        `${m.equipment_name} — ${m.exercise_name || m.exercise_amazfit_name || `#${m.exercise_id}`}`,
      );
    }
  }

  // Comparar: dias da MESMA semana das prévias; o par guardado por localId vira `sequence` (posição + 1).
  const compareSlots = useMemo(
    () => previewSlots.map((s) => ({ sequence: s.sequence, name: s.name, hasItems: s.items.length > 0 })),
    [previewSlots],
  );
  const compareGroupNames = useMemo(() => Object.fromEntries(muscleGroupNameById), [muscleGroupNameById]);
  // 0 = dia que não existe mais: `compareSelection` completa o par; menos de 2 guardados = chip removido.
  const compareSelectedPair = compareSelection(
    comparePair?.map((id) => slots.findIndex((s) => s.localId === id) + 1) ?? null,
    compareSlots,
  );
  function changeComparePair(pair: number[]) {
    setComparePair(pair.map((seq) => slots[seq - 1]?.localId).filter((id): id is string => !!id));
  }

  const forbidden = templateQuery.error instanceof ApiError && templateQuery.error.status === 403;

  if (!isNew && templateQuery.isError) {
    return (
      <Stack gap="md">
        <Title order={1} c={BRAND.textPrimary}>
          Modelo de treino
        </Title>
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {forbidden
            ? 'Acesso restrito a quem tem permissão para gerir modelos de treino.'
            : errorMessage(
                templateQuery.error,
                'Não foi possível carregar este modelo de treino (talvez não exista mais).',
              )}
        </Alert>
        <Button
          variant="light"
          color="brand"
          leftSection={<IconArrowLeft size={16} />}
          onClick={() => leaveTo('/modelos-treino')}
        >
          Voltar para modelos de treino
        </Button>
      </Stack>
    );
  }

  if (!initialized) {
    return (
      <Group justify="center" py="xl">
        <Loader color="brand" />
      </Group>
    );
  }

  // Blocos do editor, montados uma vez e usados pelos dois layouts: o mobile os compõe exatamente
  // como antes; o desktop (#460) os redistribui entre cabeçalho e abas.
  const titleText = periodizationSeed
    ? 'Rascunho gerado (não salvo)'
    : isNew
      ? 'Novo modelo de treino'
      : `Editando: ${name}`;
  const titleContent = (
    <>
    {titleText}
    {!isNew && versionLabel(templateQuery.data?.current_version?.number) && (
      <Badge ml="sm" variant="outline" color="gray" size="lg" style={{ verticalAlign: 'middle' }}>
        {versionLabel(templateQuery.data?.current_version?.number)}
      </Badge>
    )}
    </>
  );
  const actionsMobile = (
    <Group>
      {periodizationSeed && (
        <Button variant="light" color="red" leftSection={<IconTrash size={16} />} onClick={discardDraft}>
          Descartar rascunho
        </Button>
      )}
      {/* Fase 4 (PR G): rota DE TOPO própria — nunca /modelos-treino/<id>/…, que a
          CloudFront Function reescreveria para este mesmo builder. Só Modelo salvo. */}
      <Button
        variant="light"
        color="brand"
        leftSection={<IconChartBar size={16} />}
        onClick={() => numericId && leaveTo(`/diagnostico-volume/${numericId}`)}
        disabled={isNew || !numericId}
      >
        Diagnóstico de volume
      </Button>
      <Button
        variant="light"
        color="brand"
        onClick={toggleRedundancy}
        disabled={isNew || !numericId}
        aria-expanded={redundancyOpen}
      >
        Diagnóstico de redundância
      </Button>
      <Button
        variant="light"
        color="brand"
        leftSection={<IconUsers size={16} />}
        onClick={openAssign}
        disabled={isNew || !itemCtrl.canAssign}
      >
        Atribuir usuários
      </Button>
      {/* Modelo novo: só "Publicar modelo" (cria a v1) — nunca existe Modelo sem versão vigente. */}
      {!isNew && !readOnly && (
        <Button
          variant="default"
          onClick={() => requestSave('draft')}
          loading={saveDraftMutation.isPending}
          disabled={saveMutation.isPending}
        >
          {SAVE_DRAFT_LABEL}
        </Button>
      )}
      {!readOnly && (
        <Button
          color="brand"
          onClick={() => requestSave('publish')}
          loading={saveMutation.isPending}
          disabled={saveDraftMutation.isPending}
        >
          {PUBLISH_LABEL}
        </Button>
      )}
    </Group>
  );
  const redundancyPanel = redundancyOpen && !isNew && numericId && <RedundancyDiagnosticPanel templateId={numericId} />;
  const readOnlyNotice = showReadOnlyNotice && (
    <Alert color="blue" icon={<IconInfoCircle size={16} />}>
      {isNew
        ? 'Você não tem permissão para criar modelos de treino.'
        : 'Você pode ver este modelo, mas só o dono ou um administrador pode alterá-lo. Duplique-o para ter uma cópia própria.'}
    </Alert>
  );
  const draftBanner = !isNew && draftUpdatedAt && (
    // fieldset disabled: `onDiscard` é obrigatório no banner; em leitura o botão "Descartar" fica travado.
    <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <TemplateDraftBanner
        updatedAt={draftUpdatedAt}
        currentVersionNumber={templateQuery.data?.current_version?.number}
        discarding={discardDraftMutation.isPending}
        onDiscard={() => discardDraftMutation.mutate()}
      />
    </fieldset>
  );
  const periodizationAlert = periodizationSeed && (
    <Alert color="violet" icon={<IconInfoCircle size={16} />} title="Rascunho ainda não salvo">
      <Text size="sm" c={BRAND.textPrimary}>
        Este modelo foi gerado automaticamente e <b>não existe no banco de dados</b>. Revise e edite o que quiser:
        ele só é criado quando você clicar em &quot;Publicar modelo&quot;. &quot;Descartar rascunho&quot; não deixa
        resíduo — não há o que apagar.
      </Text>
    </Alert>
  );
  const publishFirstHint = isNew && !periodizationSeed && (
    <Text size="xs" c={BRAND.textMuted}>
      Publique o modelo primeiro para poder atribuí-lo a usuários.
    </Text>
  );
  const metadataGrid = (
    <Grid gutter="xl" align="stretch">
    <Grid.Col span={{ base: 12, md: periodizationSeed ? 7 : 12 }}>
    <Paper
      withBorder
      radius="lg"
      p="lg"
      h="100%"
      style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}
    >
      <Group grow align="flex-start">
        <BlurCommitTextInput label="Nome" value={name} onCommit={(v) => setName(v)} required />
        <Switch
          color="brand"
          label={isActive ? 'Ativo' : 'Inativo'}
          checked={isActive}
          onChange={(e) => setIsActive(e.currentTarget.checked)}
          mt={28}
        />
      </Group>
      <Select
        label="Visibilidade"
        description={
          'Público: todos os personal trainers veem o modelo. Privado: só você e os administradores.' +
          (!isNew && (templateQuery.data?.assignments?.length ?? 0) > 0
            ? ' Para tornar privado, encerre antes as atribuições dos alunos.'
            : '')
        }
        mt="sm"
        data={[
          { value: 'publico', label: 'Público' },
          { value: 'privado', label: 'Privado' },
        ]}
        value={visibility ?? modeloTreinoDefaultVisibility(currentUserQuery.data?.permissions)}
        onChange={(v) => v && setVisibility(v as TemplateVisibility)}
        allowDeselect={false}
      />
      <TrainingEngineSelect
        value={trainingEngine}
        hasSetPlans={hasAnySetPlan(slots)}
        disabled={readOnly}
        onChange={(engine) => {
          // Sair do motor de força apaga os planos por série antes do envio.
          if (!isStrengthEngine(engine)) setSlots((prev) => withoutSetPlans(prev));
          setTrainingEngine(engine);
        }}
      />
      <BlurCommitTextarea
        label="Descrição"
        mt="sm"
        value={description}
        onCommit={(v) => setDescription(v)}
        autosize
        minRows={1}
      />
      {volumeMode === 'percent_budget' && (
        <Select
          label="Meta de ativação associada"
          description="Meta semanal de volume por grupo muscular usada pelo motor de ficha v2 para avaliar a cobertura dos slots."
          mt="sm"
          placeholder="Nenhuma"
          clearable
          searchable
          data={trainingTypeOptions}
          value={trainingTypeId}
          onChange={setTrainingTypeId}
          disabled={trainingTypesQuery.isLoading}
        />
      )}
      <Select
        label="Modo de volume"
        description={VOLUME_MODE_DESCRIPTION[volumeMode]}
        mt="sm"
        data={VOLUME_MODE_OPTIONS}
        value={volumeMode}
        onChange={(v) => handleVolumeModeChange((v as VolumeMode) || 'percent_budget')}
        allowDeselect={false}
      />
      {volumeMode === 'equipment_series' && (
        <Select
          label="Contagem do volume"
          description={countingModeOption(countingMode).description}
          mt="sm"
          data={COUNTING_MODE_SELECT_DATA as { value: string; label: string }[]}
          value={countingMode}
          onChange={(v) => setCountingMode(normalizeCountingMode(v))}
          allowDeselect={false}
          data-testid="volume-counting-mode-select"
        />
      )}
      {/* M97 F3: objetivo do Modelo; cada item pode sobrepor (card) e o slot
          tem o atalho "Objetivo do dia". Rótulos e defaults vêm da API. */}
      <Select
        label="Objetivo"
        description={trainingGoalDescription(goalOption(trainingGoals, trainingGoal))}
        mt="sm"
        data={goalSelectData(trainingGoals)}
        value={goalValue(trainingGoals, trainingGoal)}
        onChange={(v) => v && setTrainingGoal(v)}
        allowDeselect={false}
        disabled={!trainingGoals}
        placeholder={trainingGoalsQuery.isError ? 'Não foi possível carregar os objetivos' : undefined}
        data-testid="training-goal-select"
      />
    </Paper>
    </Grid.Col>
    {periodizationSeed && (
      <Grid.Col span={{ base: 12, md: 5 }}>
        <PeriodizationDraftPanel seed={periodizationSeed} />
      </Grid.Col>
    )}
    </Grid>
  );
  const safetyAlert = safetyItemCount > 0 && (
    <Alert
      color="red"
      icon={<IconAlertTriangle size={16} />}
      title={`Este modelo tem ${safetyItemCount} ${
        safetyItemCount === 1 ? 'item a revisar' : 'itens a revisar'
      } por segurança`}
    >
      <Text size="sm" c={BRAND.textPrimary}>
        Os avisos aparecem no card de cada item. A edição continua liberada: itens antigos que você não alterar
        seguem sendo salvos normalmente — mas um item novo ou alterado com técnica/RPE incompatível será recusado
        ao salvar.
      </Text>
    </Alert>
  );
  const coverageAlert = warnings.length > 0 && (
    <Alert color="yellow" icon={<IconAlertTriangle size={16} />} title="Cobertura de volume (não bloqueante)">
      <Stack gap={4}>
        {warnings.map((w) => (
          <Group key={w.muscle_group_id} gap="xs">
            <Badge color={VOLUME_COVERAGE_STATUS_COLOR[w.status]} variant="light">
              {VOLUME_COVERAGE_STATUS_LABEL[w.status]}
            </Badge>
            <Text size="sm" c={BRAND.textPrimary}>
              {w.muscle_group_name}: {w.sum_pct_min}%–{w.sum_pct_max}% da meta semanal cobertos pelos slots.
            </Text>
          </Group>
        ))}
      </Stack>
    </Alert>
  );
  // Linhas/Colunas: na grade (celular e Semana › Grade) e sozinhas em Configurações › Grade (#494).
  const gridLayoutSelects = (
    <>
    <Select
      size="xs"
      label="Linhas"
      data={GRID_ROW_OPTIONS}
      value={String(grid.rows)}
      onChange={(v) => v && resizeGrid({ rows: Number(v) })}
      allowDeselect={false}
      disabled={legacyOverflow}
      w={80}
    />
    <Select
      size="xs"
      label="Colunas"
      data={GRID_COL_OPTIONS}
      value={String(grid.cols)}
      onChange={(v) => v && resizeGrid({ cols: Number(v) })}
      allowDeselect={false}
      disabled={legacyOverflow}
      w={80}
    />
    </>
  );
  const slotGridPaper = (
    <Paper withBorder radius="lg" p="lg" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Group justify="space-between" mb="sm" align="flex-end" wrap="wrap">
        <div>
          <Title order={3} c={BRAND.textPrimary}>
            Slots do ciclo
          </Title>
          <Text size="xs" c={BRAND.textMuted}>
            A grade é lida linha por linha: a 1ª posição é o Dia 1 do ciclo. Arraste um slot pela alça para mudar a
            ordem.
          </Text>
        </div>
        <Group gap="xs" align="flex-end" wrap="wrap">
          {gridLayoutSelects}
          <Button
            size="xs"
            variant="subtle"
            color="brand"
            leftSection={<IconChevronsUp size={14} />}
            onClick={() => setAllSlotsCollapsed(true)}
            disabled={slots.length === 0}
          >
            Recolher todos
          </Button>
          <Button
            size="xs"
            variant="subtle"
            color="brand"
            leftSection={<IconChevronsDown size={14} />}
            onClick={() => setAllSlotsCollapsed(false)}
            disabled={collapsedSlotIds.size === 0}
          >
            Expandir todos
          </Button>
          <Tooltip label={addSlotBlockedReason} disabled={slotAddAllowed} multiline w={260}>
            {/* span: Tooltip precisa de um alvo que receba eventos com o botão desabilitado. */}
            <span>
              <Button
                size="xs"
                variant="light"
                color="brand"
                leftSection={<IconPlus size={14} />}
                onClick={addSlot}
                disabled={!slotAddAllowed}
              >
                Adicionar slot
              </Button>
            </span>
          </Tooltip>
        </Group>
      </Group>

      {legacyOverflow && (
        <Alert color="yellow" icon={<IconAlertTriangle size={16} />} mb="sm">
          Este modelo tem {slots.length} slots, acima do máximo de {MAX_TEMPLATE_SLOTS}. Ele continua editável, mas não
          é possível adicionar slots nem mudar a grade.
        </Alert>
      )}

      {muscleGroupsQuery.isError && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />} mb="sm">
          {errorMessage(muscleGroupsQuery.error, 'Não foi possível carregar os grupos musculares.')}
        </Alert>
      )}

      <DndContext
        sensors={dndSensors}
        collisionDetection={slotAwareCollision}
        onDragStart={handleDragStart}
        onDragEnd={handleDragEnd}
        onDragCancel={() => setActiveDragSlotId(null)}
      >
        <SortableContext items={slots.map((s) => s.localId)} strategy={rectSortingStrategy}>
          {/* Em 1 coluna (celular) a ordem de leitura é a mesma da grade. */}
          <SimpleGrid
            cols={isDesktop ? (legacyOverflow ? GRID_MAX_COLS : grid.cols) : 1}
            spacing="md"
            verticalSpacing="md"
            style={{ alignItems: 'start' }}
          >
            {slots.map((slot, slotIndex) => (
              <SlotEditor
                key={slot.localId}
                slot={slot}
                slotIndex={slotIndex}
                slotCount={slots.length}
                volumeMode={volumeMode}
                trainingTypeId={trainingTypeId}
                trainingGoals={trainingGoals}
                templateGoal={trainingGoal}
                safetyWarnings={safetyWarnings}
                itemActivationByKey={itemActivationByKey}
                itemPriorFatigueByKey={itemPriorFatigueByKey}
                itemDirectShareByKey={itemDirectShareByKey}
                itemBudgets={activationPreviewQuery.data?.item_budgets}
                methodologyEvaluation={methodologyVolumeQuery.data}
                methodologyPending={methodologyHasAnyFilledSlot && methodologyVolumeQuery.isPending}
                muscleGroupOptions={muscleGroupOptions}
                muscleGroupNameById={muscleGroupNameById}
                muscleGroupParentById={muscleGroupParentById}
                expandedItemIds={readOnly ? ALL_ITEMS_EXPANDED : expandedItemIds}
                collapsed={!readOnly && collapsedSlotIds.has(slot.localId)}
                onToggleCollapsed={() => toggleSlotCollapsed(slot.localId)}
                onToggleItemExpanded={toggleItemExpanded}
                collapsedItemIds={readOnly ? NO_COLLAPSED_ITEMS : collapsedItemIds}
                onToggleItemCollapsed={toggleItemCollapsed}
                onSetItemsCollapsed={setSlotItemsCollapsed}
                onChangeSlot={(patch) => updateSlot(slot.localId, patch)}
                onMoveSlot={(direction) => moveSlot(slot.localId, direction)}
                onRemoveSlot={() => removeSlot(slot.localId)}
                onAddItem={(kind) => addItem(slot.localId, kind)}
                onChangeItem={(itemLocalId, patch) => updateItem(slot.localId, itemLocalId, patch)}
                onRemoveItem={(itemLocalId) => removeItem(slot.localId, itemLocalId)}
                onApplyBatchPct={(draft) => applyBatchPctToSlot(slot.localId, draft)}
              />
            ))}

            {/* Células livres só no fim da grade (nunca no meio). */}
            {Array.from({ length: emptyCellCount }, (_, i) => (
              <Paper
                key={`empty-${i}`}
                radius="md"
                p="md"
                style={{ border: `1px dashed ${BRAND.border}`, background: 'transparent' }}
              >
                <Stack gap={4} align="center">
                  <Text size="xs" c={BRAND.textMuted}>
                    Dia {slots.length + i + 1} (livre)
                  </Text>
                  <Button
                    size="xs"
                    variant="subtle"
                    color="brand"
                    leftSection={<IconPlus size={12} />}
                    onClick={addSlot}
                    disabled={!slotAddAllowed}
                  >
                    Adicionar slot
                  </Button>
                </Stack>
              </Paper>
            ))}
          </SimpleGrid>
        </SortableContext>

        <DragOverlay>
          {activeDragSlotId
            ? (() => {
                const index = slots.findIndex((s) => s.localId === activeDragSlotId);
                const dragged = slots[index];
                return dragged ? (
                  <SlotDragPreview
                    slot={dragged}
                    slotIndex={index}
                    safetyWarningCount={countSlotSafetyWarnings(safetyWarnings, index, dragged)}
                  />
                ) : null;
              })()
            : null}
        </DragOverlay>
      </DndContext>

      {slots.length === 0 && (
        <Text c={BRAND.textMuted} ta="center" py="md">
          Nenhum slot configurado ainda. Use &quot;Adicionar slot&quot; para começar o ciclo.
        </Text>
      )}

      <Tooltip label="No máximo 3 itens por slot podem ser marcados como priorizados" position="top-start">
        <Text size="xs" c={BRAND.textMuted} mt="sm">
          <IconInfoCircle size={12} style={{ verticalAlign: 'middle' }} /> Dica: slots do tipo &quot;descanso&quot;
          só podem ter itens de cardio.
        </Text>
      </Tooltip>
    </Paper>
  );
  const methodologyPaper = (
    <Paper withBorder radius="lg" p="lg" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Title order={3} c={BRAND.textPrimary}>
        Metodologia de volume por grupo
      </Title>
      <Text size="sm" c={BRAND.textMuted} mb="sm">
        Unidade: séries diretas e exercícios por sessão (metodologia) — outra unidade, não compare com a
        ativação ponderada abaixo.
      </Text>
      <MethodologyVolumePanel
        query={methodologyVolumeQuery}
        hasAnyFilledSlot={methodologyHasAnyFilledSlot}
        intent={methodologyIntent}
        onIntentChange={setMethodologyIntent}
        targetGroupIds={methodologyTargetGroupIds}
        onTargetGroupIdsChange={setMethodologyTargetGroupIds}
        muscleGroupOptions={muscleGroupOptions}
      />
    </Paper>
  );
  const intensityPaper = (
    <Paper withBorder radius="lg" p="lg" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Title order={3} c={BRAND.textPrimary}>
        Intensidade × Densidade por grupo
      </Title>
      <Text size="sm" c={BRAND.textMuted} mb="sm">
        Direção de 0% (Densidade/Volume, vermelho) a 100% (Intensidade, verde), ponderada pelas séries
        equivalentes do grupo (principal + secundário) na janela de 7 dias. Intensidade: RPE 9–10 e técnica
        de falha; Densidade/Volume: reps, pico de contração, descanso curto e séries.
      </Text>
      <IntensityDensityTable
        rows={intensityDensityRows}
        hasAnyFilledSlot={activationHasAnyFilledSlot}
        isPending={activationPreviewQuery.isPending}
        isError={activationPreviewQuery.isError}
        error={activationPreviewQuery.error}
      />
    </Paper>
  );
  const previewPrimaryPaper = (
    <Paper withBorder radius="lg" p="lg" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Title order={3} c={BRAND.textPrimary}>
        Preview de ativação semanal (grupos primários)
      </Title>
      <Text size="sm" c={BRAND.textMuted} mb="sm">
        Unidade: séries equivalentes ponderadas (meta do tipo de treino).
      </Text>
      <WeeklyActivationPreviewTable
        slots={previewSlots}
        volumeMode={volumeMode}
        trainingTypeId={previewTrainingTypeId}
        metric="primary_equivalent"
        totalColumnPrefix="Total primário"
      />
    </Paper>
  );
  const previewFullPaper = (
    <Paper withBorder radius="lg" p="lg" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Title order={3} c={BRAND.textPrimary}>
        Preview de ativação semanal
      </Title>
      <Text size="sm" c={BRAND.textMuted} mb="sm">
        Unidade: séries equivalentes ponderadas (meta do tipo de treino), primário + secundário + estabilizador.
      </Text>
      <WeeklyActivationPreviewTable
        slots={previewSlots}
        volumeMode={volumeMode}
        trainingTypeId={previewTrainingTypeId}
      />
    </Paper>
  );
  const versionHistory = !isNew && numericId && (
    <TemplateVersionHistoryPanel
      templateId={numericId}
      canManage={canManageVersions}
      hasDraft={draftUpdatedAt != null}
      onReverted={async (detail) => {
        // O Modelo voltou ao conteúdo da versão escolhida: recarrega o
        // builder a partir do detalhe novo (a hidratação roda de novo).
        // Reverter também descartou o rascunho no servidor (067).
        forgetDraft();
        qc.setQueryData(['workout-plan-template', numericId], detail);
        setInitialized(false);
        await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
        notifications.show({
          color: 'green',
          message: `Modelo revertido. Versão vigente: ${versionLabel(detail.current_version?.number) ?? '—'}.`,
        });
      }}
    />
  );
  const assignModal = !isNew && numericId && (
    <AssignTemplateModal
      templateId={numericId}
      opened={assignOpened}
      onClose={closeAssign}
      onAssigned={() => qc.invalidateQueries({ queryKey: ['workout-plan-template', numericId] })}
    />
  );

  if (!isDesktop) {
    return (
      <Stack gap="xl">
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <Group gap="sm">
            <ActionIcon
              variant="light"
              color="brand"
              onClick={() => leaveTo('/modelos-treino')}
              aria-label="Voltar"
            >
              <IconArrowLeft size={18} />
            </ActionIcon>
            <div>
              <Title order={1} c={BRAND.textPrimary}>
                {titleContent}
              </Title>
              <Text c={BRAND.textMuted} size="md">
                Monte os slots cíclicos (grupo muscular/cardio) que o motor de geração de ficha usará para este modelo.
              </Text>
            </div>
          </Group>
          {actionsMobile}
        </Group>

        {redundancyPanel}

        {readOnlyNotice}

        {draftBanner}

        {periodizationAlert}

        {publishFirstHint}

        {/* Somente leitura: o fieldset desabilita todos os campos e botões nativos do editor. */}
        <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
          {metadataGrid}

          {safetyAlert}

          {coverageAlert}

          {slotGridPaper}
        </fieldset>

        {/* Fase 4 (PR F): duas leituras do MESMO Modelo em unidades DIFERENTES —
            cada cabeçalho escreve a sua. Fase 7: uma embaixo da outra, em
            largura total. Primeiro a metodologia (séries diretas e exercícios
            por sessão, faixa por macro-grupo × frequência); abaixo, a ativação
            ponderada (séries equivalentes, meta do tipo de treino). Nunca
            comparar um número de um painel com o outro. */}
        <Stack gap="md">
          <RotationWeekSelector maxOptions={maxRotationOptions} week={rotationWeek} onChange={setRotationWeek} />
          {methodologyPaper}

          {intensityPaper}

          {previewPrimaryPaper}
        </Stack>

        {previewFullPaper}

        {versionHistory}

        {assignModal}
      </Stack>
    );
  }

  // ---- Desktop (#460/#494): cabeçalho persistente + abas Semana | Comparar | Análises | Configurações. ----
  // Fase 4 (PR G): rota DE TOPO própria para o diagnóstico de volume — nunca /modelos-treino/<id>/….
  // #494: abre em nova aba (carga direta no CloudFront: `trailingSlash` do next.config).
  function openVolumeDiagnostic() {
    if (numericId) guardedLeave(() => window.open(`/diagnostico-volume/${numericId}/`, '_blank', 'noopener'));
  }
  function toggleRedundancyInSettings() {
    // O painel aparece em Configurações › Diagnósticos; abrir leva até lá (respeitando edição pendente).
    if (redundancyOpen) {
      toggleRedundancy();
      return;
    }
    guardedLeave(() => {
      setDesktopTab('config');
      setSettingsView('diagnosticos');
      toggleRedundancy();
    });
  }
  const redundancyLabel = redundancyOpen ? 'Ocultar diagnóstico de redundância' : 'Diagnóstico de redundância';
  const duplicateBlocked = duplicateBlockedReason({ isNew, dirty });
  const desktopActions = (
    <>
      {/* Modelo novo: só "Publicar modelo" (cria a v1) — nunca existe Modelo sem versão vigente. */}
      {!isNew && !readOnly && (
        <Button
          variant="default"
          onClick={() => requestSave('draft')}
          loading={saveDraftMutation.isPending}
          disabled={saveMutation.isPending}
        >
          {SAVE_DRAFT_LABEL}
        </Button>
      )}
      {!readOnly && (
        <Button color="brand" onClick={() => requestSave('publish')} loading={saveMutation.isPending} disabled={saveDraftMutation.isPending}>
          {PUBLISH_LABEL}
        </Button>
      )}
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <Button variant="light" color="brand" leftSection={<IconDots size={16} />}>
            Mais ações
          </Button>
        </Menu.Target>
        <Menu.Dropdown>
          {/* Item desabilitado não recebe foco nem hover: o motivo fica visível no próprio item. */}
          <Menu.Item leftSection={<IconUsers size={14} />} onClick={openAssign} disabled={isNew || !itemCtrl.canAssign}>
            Atribuir usuários
            {isNew && !periodizationSeed && (
              <Text size="xs" c="dimmed">
                Publique o modelo primeiro para poder atribuí-lo a usuários.
              </Text>
            )}
          </Menu.Item>
          {itemCtrl.canDuplicate && (
            <Menu.Item
              leftSection={<IconCopy size={14} />}
              onClick={requestDuplicate}
              disabled={duplicateBlocked != null || !numericId || duplicateMutation.isPending}
            >
              Duplicar modelo
              {duplicateBlocked && (
                <Text size="xs" c="dimmed">
                  {duplicateBlocked}
                </Text>
              )}
            </Menu.Item>
          )}
          <Menu.Divider />
          <Menu.Item leftSection={<IconExternalLink size={14} />} onClick={openVolumeDiagnostic} disabled={isNew || !numericId}>
            Diagnóstico de volume
          </Menu.Item>
          <Menu.Item leftSection={<IconChartBar size={14} />} onClick={toggleRedundancyInSettings} disabled={isNew || !numericId}>
            {redundancyLabel}
          </Menu.Item>
          {!readOnly && (
            <>
              <Menu.Divider />
              <Menu.Item
                leftSection={<IconArrowBackUp size={14} />}
                onClick={openDiscardChanges}
                disabled={!dirty || (isNew && !periodizationSeed)}
              >
                Descartar alterações
              </Menu.Item>
              {periodizationSeed ? (
                <Menu.Item color="red" leftSection={<IconTrash size={14} />} onClick={discardDraft}>
                  {DISCARD_DRAFT_LABEL}
                </Menu.Item>
              ) : (
                <Menu.Item
                  color="red"
                  leftSection={<IconTrash size={14} />}
                  onClick={openDiscardDraft}
                  disabled={draftUpdatedAt == null || discardDraftMutation.isPending}
                >
                  {DISCARD_DRAFT_LABEL}
                </Menu.Item>
              )}
            </>
          )}
        </Menu.Dropdown>
      </Menu>
    </>
  );

  const desktopBadges = (
    <>
      {safetyItemCount > 0 && (
        <Badge color="red" variant="light" leftSection={<IconAlertTriangle size={12} />}>
          {safetyItemCount} {safetyItemCount === 1 ? 'item a revisar' : 'itens a revisar'}
        </Badge>
      )}
      {warnings.length > 0 && (
        <Badge color="yellow" variant="light" leftSection={<IconAlertTriangle size={12} />}>
          Cobertura: {warnings.length} {warnings.length === 1 ? 'aviso' : 'avisos'}
        </Badge>
      )}
    </>
  );

  // Altura da viewport abaixo do cabeçalho do app e do cabeçalho persistente: as colunas rolam sozinhas.
  const desktopColumnHeight = `calc(100dvh - var(--app-shell-header-offset, 0rem) - ${desktopHeaderHeight}px - 2.5rem)`;

  // #494: faixa "Prévia: Semana N" (mesmo `rotationWeek`) na Semana, no Comparar e nas Análises.
  const compactWeekSelector = (
    <RotationWeekSelector compact maxOptions={maxRotationOptions} week={rotationWeek} onChange={setRotationWeek} />
  );
  // Painel do exercício selecionado: lateral (Semana) ou em largura total (Edição avançada, #499).
  function renderItemPanel(extra?: { advanced?: AdvancedViewProps; onOpenAdvanced?: () => void }) {
    if (!selectedSlot || !selectedItem) return null;
    return (
      <ItemSidePanel
        selectionKey={itemKey(selectedSlot.localId, selectedItem.localId)}
        slotLocalId={selectedSlot.localId}
        item={selectedItem}
        itemIndex={selectedItemIndex}
        volumeMode={volumeMode}
        readOnly={readOnly}
        equipmentContext={{
          safetyWarnings: safetyWarningsForItem(safetyWarnings, selectedSlotIndex, selectedItemIndex, selectedItem),
          activation: itemActivationByKey.get(itemActivationKey(selectedSlotIndex + 1, selectedItemIndex)),
          priorFatigue: itemPriorFatigueByKey.get(itemActivationKey(selectedSlotIndex + 1, selectedItemIndex)),
          directShare: itemDirectShareByKey.get(itemActivationKey(selectedSlotIndex + 1, selectedItemIndex)),
          volumeMode,
          strength: isStrengthEngine(trainingEngine),
          trainingGoals,
          templateGoal: trainingGoal ?? null,
          slotSequence: selectedSlotIndex + 1,
          methodologyEvaluation: methodologyVolumeQuery.data,
          methodologyPending: methodologyHasAnyFilledSlot && methodologyVolumeQuery.isPending,
          muscleGroupOptions,
          muscleGroupNameById,
        }}
        percentContext={{
          slotType: selectedSlot.slot_type,
          trainingTypeId,
          trainingGoals,
          templateGoal: trainingGoal ?? null,
          muscleGroupOptions,
          activation: itemActivationByKey.get(itemActivationKey(selectedSlotIndex + 1, selectedItemIndex)),
          priorFatigue: itemPriorFatigueByKey.get(itemActivationKey(selectedSlotIndex + 1, selectedItemIndex)),
          safetyWarnings: safetyWarningsForItem(safetyWarnings, selectedSlotIndex, selectedItemIndex, selectedItem),
          muscleGroupNameById,
        }}
        onApply={applyPanelPatch}
        onRemove={removeSelectedItem}
        flushRef={panelFlushRef}
        onClose={() => setSelection(null)}
        {...extra}
      />
    );
  }
  const advancedItemTitle = (it: ItemState) =>
    exerciseTitle(
      it,
      rotationWeek,
      (pair) => exerciseLabelByPair.get(`${pair.equipment_id}:${pair.mapping_id}`),
      it.muscle_group_id != null ? muscleGroupNameById.get(it.muscle_group_id) : undefined,
    );

  const weekView = (
    <Stack gap="xs">
      <Group justify="space-between" align="center" wrap="wrap" gap="xs">
        {compactWeekSelector}
        {/* Troca de vista desmonta o painel do item: passa pelo mesmo pedido de saída. */}
        <SegmentedControl
          size="xs"
          aria-label="Vista da semana"
          value={weekLayout}
          onChange={(v) => {
            const next = v as 'lista' | 'grade';
            if (next !== weekLayout) guardedLeave(() => setWeekLayout(next));
          }}
          data={[
            { value: 'lista', label: 'Lista' },
            { value: 'grade', label: 'Grade' },
          ]}
        />
      </Group>
      {/* Na Grade o alerta já vem dentro de `slotGridPaper`: aqui só na Lista. */}
      {muscleGroupsQuery.isError && weekLayout === 'lista' && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {errorMessage(muscleGroupsQuery.error, 'Não foi possível carregar os grupos musculares.')}
        </Alert>
      )}
      {weekLayout === 'grade' && (
        // A grade de sempre (mesmos `SlotEditor` e handlers); nenhum dado do dia é editável só aqui.
        <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
          {slotGridPaper}
        </fieldset>
      )}
      {weekLayout === 'lista' && (
        <>
          {legacyOverflow && (
            <Alert color="yellow" icon={<IconAlertTriangle size={16} />}>
              Este modelo tem {slots.length} slots, acima do máximo de {MAX_TEMPLATE_SLOTS}. Ele continua editável, mas não
              é possível adicionar slots nem mudar a grade.
            </Alert>
          )}
          {advancedMounted && selectedSlot && (
            <Box style={{ height: desktopColumnHeight, minHeight: 480 }}>
              {renderItemPanel({
                advanced: {
                  slot: selectedSlot,
                  slotIndex: selectedSlotIndex,
                  itemTitle: advancedItemTitle,
                  week: rotationWeek,
                  techniqueLabel: getAdvancedTechniqueLabel,
                  memory: advancedMemoryRef,
                  onSelectItem: (itemLocalId) =>
                    guardedLeave(() => setSelection({ slotLocalId: selectedSlot.localId, itemLocalId })),
                  onDone: () => guardedLeave(() => setAdvancedOpen(false)),
                },
              })}
            </Box>
          )}
          <Box
            style={{
              display: advancedMounted ? 'none' : 'flex',
              gap: 'var(--mantine-spacing-md)',
              height: desktopColumnHeight,
              minHeight: 360,
            }}
          >
            {/* Mesmo nó com e sem seleção: o scroll da lista se mantém ao selecionar. */}
            <Box
              ref={weekColumnRef}
              data-testid="desktop-week-column"
              style={{ flex: '1 1 65%', minWidth: 0, overflowY: 'auto', paddingRight: 4 }}
            >
              <DndContext
                sensors={dndSensors}
                collisionDetection={slotAwareCollision}
                onDragStart={handleDragStart}
                onDragEnd={handleDragEnd}
                onDragCancel={() => setActiveDragSlotId(null)}
              >
                <WeekOverview
                  slots={slots}
                  rotationWeek={rotationWeek}
                  readOnly={readOnly}
                  volumeMode={volumeMode}
                  strength={isStrengthEngine(trainingEngine)}
                  selectedItemKey={selectedSlot && selectedItem ? itemKey(selectedSlot.localId, selectedItem.localId) : null}
                  onSelectItem={selectWeekItem}
                  exerciseName={(pair) => exerciseLabelByPair.get(`${pair.equipment_id}:${pair.mapping_id}`)}
                  equipmentInfo={(pair) => equipmentInfoByPair.get(`${pair.equipment_id}:${pair.mapping_id}`)}
                  muscleGroupNameById={muscleGroupNameById}
                  techniqueLabel={getAdvancedTechniqueLabel}
                  safetyWarnings={safetyWarnings}
                  priorFatigue={(si, ii) => priorFatigueAt(itemPriorFatigueByKey, si, ii)}
                  canAddSlot={slotAddAllowed}
                  addSlotBlockedReason={addSlotBlockedReason}
                  onAddSlot={addSlot}
                  onRemoveSlot={removeWeekSlot}
                  onMoveSlot={moveSlot}
                  onDuplicateSlot={duplicateWeekSlot}
                  onChangeSlot={updateSlot}
                  renderDayDetails={(slot) => (
                    <SlotDayDetails
                      slot={slot}
                      volumeMode={volumeMode}
                      trainingGoals={trainingGoals}
                      templateGoal={trainingGoal}
                      onChangeSlot={(patch) => updateSlot(slot.localId, patch)}
                      onApplyBatchPct={(draft) => applyBatchPctToSlot(slot.localId, draft)}
                    />
                  )}
                  onAddItem={addItem}
                  onRemoveItem={removeWeekItem}
                  onMoveItem={moveItem}
                />
              </DndContext>
            </Box>
            {panelMounted && !advancedMounted && selectedSlot && selectedItem && (
              <Box style={{ flex: '0 0 35%', minWidth: 340, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
                {renderItemPanel({
                  onOpenAdvanced: canOpenAdvanced(volumeMode, selectedItem)
                    ? () =>
                        guardedLeave(() => {
                          weekScrollTopRef.current = weekColumnRef.current?.scrollTop ?? 0;
                          setAdvancedOpen(true);
                        })
                    : undefined,
                })}
              </Box>
            )}
          </Box>
        </>
      )}
    </Stack>
  );

  return (
    <Stack gap="md">
      <DesktopEditorHeader
        // `useElementSize` tipa o ref como `RefObject<T | null>`; o cabeçalho quer `Ref<T>`.
        ref={desktopHeaderRef as RefObject<HTMLDivElement>}
        name={name}
        onNameCommit={setName}
        readOnly={readOnly}
        namePlaceholder={periodizationSeed ? 'Rascunho gerado (não salvo)' : 'Novo modelo de treino'}
        versionBadge={
          !isNew &&
          versionLabel(templateQuery.data?.current_version?.number) && (
            <Badge variant="outline" color="gray" size="lg" style={{ flexShrink: 0 }}>
              {versionLabel(templateQuery.data?.current_version?.number)}
            </Badge>
          )
        }
        status={editorStatus({ readOnly: showReadOnlyNotice, isNew, dirty, hasServerDraft: draftUpdatedAt != null })}
        statusDetail={
          draftUpdatedAt ? draftBannerText(draftUpdatedAt, templateQuery.data?.current_version?.number) : undefined
        }
        onBack={() => leaveTo('/modelos-treino')}
        tab={desktopTab}
        onTabChange={changeDesktopTab}
        badges={desktopBadges}
        actions={desktopActions}
      />

      {/* #494: o ponto de estado do cabeçalho substitui o banner do rascunho; "Descartar rascunho" está em Mais ações. */}
      {readOnlyNotice}

      {periodizationAlert}

      {desktopTab === 'semana' && weekView}

      {desktopTab === 'comparar' && (
        <Paper withBorder radius="lg" p="lg" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
          <Box mb="md">{compactWeekSelector}</Box>
          <CompareDays
            evaluation={methodologyVolumeQuery.data}
            isLoading={methodologyHasAnyFilledSlot && methodologyVolumeQuery.isPending}
            isError={methodologyVolumeQuery.isError}
            volumeMode={volumeMode}
            slots={compareSlots}
            groupNames={compareGroupNames}
            draftSlots={slots}
            rotationWeek={rotationWeek}
            exerciseName={(pair) => exerciseLabelByPair.get(`${pair.equipment_id}:${pair.mapping_id}`)}
            muscleGroupNameById={muscleGroupNameById}
            selectedPair={compareSelectedPair}
            onSelectedPairChange={changeComparePair}
            onEditDay={editDay}
            movement={(pair) => movementByPair.get(`${pair.equipment_id}:${pair.mapping_id}`)}
            movementLoading={weekExerciseQueries.some((q) => q.isPending)}
            movementError={weekExerciseQueries.some((q) => q.isError)}
            view={compareView}
            onViewChange={setCompareView}
            rotationWeeks={maxRotationOptions}
            mode={compareMode}
            onModeChange={setCompareMode}
            weeksDay={compareWeeksDay}
            onWeeksDayChange={setCompareWeeksDay}
            resistance={(pair) => resistanceByPair.get(`${pair.equipment_id}:${pair.mapping_id}`)}
          />
        </Paper>
      )}

      {desktopTab === 'analises' && (
        <AnalysesView
          weekSelector={compactWeekSelector}
          cards={
            <>
              {volumeMode === 'equipment_series' && (
                <WeeklySetsCard
                  evaluation={methodologyVolumeQuery.data}
                  isPending={methodologyHasAnyFilledSlot && methodologyVolumeQuery.isPending}
                  isError={methodologyVolumeQuery.isError}
                />
              )}
              <RoleActivationCard
                response={activationPreviewQuery.data}
                isPending={activationPreviewQuery.isFetching && !activationPreviewQuery.data}
                isError={activationPreviewQuery.isError}
              />
              <IntensityDensityCard
                rows={intensityDensityRows}
                isPending={activationPreviewQuery.isFetching && !activationPreviewQuery.data}
                isError={activationPreviewQuery.isError}
              />
            </>
          }
          panels={
            <Stack gap="md">
              {methodologyPaper}
              {intensityPaper}
              {previewPrimaryPaper}
              {previewFullPaper}
            </Stack>
          }
        />
      )}

      {desktopTab === 'config' && (
        <TemplateSettingsView
          view={settingsView}
          onViewChange={setSettingsView}
          metadata={
            <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
              {metadataGrid}
            </fieldset>
          }
          diagnostics={
            <Stack gap="sm">
              <Group gap="xs" wrap="wrap">
                <Button
                  variant="light"
                  color="brand"
                  leftSection={<IconExternalLink size={16} />}
                  onClick={openVolumeDiagnostic}
                  disabled={isNew || !numericId}
                >
                  Diagnóstico de volume
                </Button>
                <Button
                  variant="light"
                  color="brand"
                  leftSection={<IconChartBar size={16} />}
                  onClick={toggleRedundancy}
                  disabled={isNew || !numericId}
                  aria-expanded={redundancyOpen}
                >
                  {redundancyLabel}
                </Button>
              </Group>
              <Text size="xs" c={BRAND.textMuted}>
                {isNew
                  ? 'Os diagnósticos ficam disponíveis depois de publicar o modelo.'
                  : 'O diagnóstico de volume abre numa nova aba e lê o modelo salvo no servidor, não as alterações em tela.'}
              </Text>
              {safetyAlert}
              {coverageAlert}
              {!safetyAlert && !coverageAlert && (
                <Text size="sm" c={BRAND.textMuted}>
                  Nenhum alerta de segurança ou de cobertura de volume.
                </Text>
              )}
              {redundancyPanel}
            </Stack>
          }
          history={
            versionHistory || (
              <Text size="sm" c={BRAND.textMuted}>
                O histórico de versões aparece depois de publicar o modelo.
              </Text>
            )
          }
          grid={
            // Só o layout (#494): os dados de cada dia ficam na Semana (Lista ou Grade).
            <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
              <Paper withBorder radius="lg" p="lg" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
                <Title order={3} c={BRAND.textPrimary}>
                  Grade do ciclo
                </Title>
                <Text size="xs" c={BRAND.textMuted} mb="sm">
                  Linhas e colunas da Semana › Grade, lida linha por linha: a 1ª posição é o Dia 1 do ciclo.
                </Text>
                {legacyOverflow && (
                  <Alert color="yellow" icon={<IconAlertTriangle size={16} />} mb="sm">
                    Este modelo tem {slots.length} slots, acima do máximo de {MAX_TEMPLATE_SLOTS}. Não é possível mudar
                    a grade.
                  </Alert>
                )}
                <Group gap="xs" align="flex-end" wrap="wrap">
                  {gridLayoutSelects}
                </Group>
              </Paper>
            </fieldset>
          }
        />
      )}

      <Modal opened={removeSlotRequest != null} onClose={() => setRemoveSlotRequest(null)} title="Remover dia">
        <Stack gap="sm">
          <Text size="sm">
            Remover este dia e{' '}
            {removeSlotRequest?.count === 1 ? 'o exercício dele' : `os ${removeSlotRequest?.count ?? 0} exercícios dele`}?
          </Text>
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setRemoveSlotRequest(null)}>
              Cancelar
            </Button>
            <Button color="red" onClick={confirmRemoveWeekSlot}>
              Remover dia
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={removeItemRequest != null} onClose={() => setRemoveItemRequest(null)} title="Remover exercício">
        <Stack gap="sm">
          <Text size="sm">Remover este exercício do dia?</Text>
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setRemoveItemRequest(null)}>
              Cancelar
            </Button>
            <Button color="red" onClick={confirmRemoveWeekItem}>
              Remover exercício
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={discardChangesOpened} onClose={closeDiscardChanges} title="Descartar alterações">
        <Stack gap="sm">
          <Text size="sm">
            As alterações feitas desde o último carregamento ou salvamento serão perdidas e o editor voltará para{' '}
            {periodizationSeed ? 'o rascunho gerado' : draftUpdatedAt ? 'o rascunho salvo' : 'a versão publicada'}.
          </Text>
          <Group justify="flex-end" gap="xs" wrap="wrap">
            <Button variant="default" onClick={closeDiscardChanges}>
              Cancelar
            </Button>
            <Button color="red" onClick={discardChanges}>
              Descartar alterações
            </Button>
          </Group>
        </Stack>
      </Modal>

      <DiscardTemplateDraftModal
        opened={discardDraftOpened}
        onClose={closeDiscardDraft}
        discarding={discardDraftMutation.isPending}
        onDiscard={() => discardDraftMutation.mutate()}
      />

      {assignModal}
    </Stack>
  );
}
