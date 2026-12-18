'use client';

import { useId, useState, type ComponentProps, type ReactNode } from 'react';
import {
  Accordion,
  Alert,
  Box,
  Button,
  Checkbox,
  Collapse,
  Group,
  Input,
  Select,
  Stack,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { PhotoLightbox, usePhotoLightbox } from '@/app/(fullscreen)/modo-treino/PhotoLightbox';
import { EquipmentPhoto } from '@/components/EquipmentPhoto';
import {
  getAdvancedTechniqueDefaultSetsCount,
  getAdvancedTechniqueLabel,
  getAdvancedTechniqueOptions,
  isSetsOnlyTechnique,
} from '@/lib/advanced-techniques';
import { ApiError } from '@/lib/api';
import { MIN_SETS_COUNT } from '@/lib/prescription-defaults';
import { isRepBased, MEASURE_LIMITS, MEASURE_VALUES, normalizeMeasure } from '@/lib/set-measures';
import { effectiveItemGoal, goalAllowsTechnique, itemFieldPlaceholders } from '@/lib/training-goals';
import { useAdvancedTechniques } from '@/lib/use-advanced-techniques';
import { setsUnitOf } from '@/lib/volume-counting-mode';
import {
  isFreeExerciseItem,
  itemOptions,
  MEASURE_SELECT_DATA,
  measureChangePatch,
  storedRpeTextOnly,
  type ItemState,
} from '@/lib/workout-plan-template-form';
import { priorFatigueLabel } from '@/lib/prior-fatigue';
import { ITEM_KIND_OPTIONS, type PriorFatigue, type TemplateSafetyWarning } from '@/lib/workout-plan-templates-types';
import { ItemActivationLine } from '../ItemActivationLine';
import { ItemDirectSetsLine } from '../ItemDirectSetsLine';
import { BlurCommitNumberInput, BlurCommitTextInput } from './BlurCommitInputs';
import { CardioPrescriptionEditor } from './CardioPrescriptionEditor';
import type { EquipmentSeriesItemCard } from './EquipmentSeriesItemCard';
import { FIELD_GRID_STYLE } from './fieldGridStyle';
import { ItemAlternatives, optionLabel } from './ItemAlternatives';
import { ItemGoalSelect } from './ItemGoalSelect';
import { ItemSafetyWarnings } from './ItemSafetyWarnings';
import { OptionComparison } from './OptionComparison';
import type { PercentBudgetItemCard } from './PercentBudgetItemCard';
import { RpePerSetField } from './RpePerSetField';
import {
  formLayout,
  headerText,
  ITEM_INPUT_LIMITS,
  itemKindChangePatch,
  muscleGroupChangePatch,
  openSections,
  pairChoicePatch,
  pairSelectData,
  pairSelectValue,
  peakCommitValue,
  placeSafetyWarnings,
  peakToggleValue,
  prescriptionLine,
  techniqueChangePatch,
  type FormSection,
  type HeaderText,
  useEquipmentExercisesForGroup,
  useItemDirectSetsLines,
} from './itemEditFormModel';
import { StrengthSetPlanTable } from './StrengthSetPlanTable';
import { PriorFatigueStripe } from './ItemCollapsedSummary';

/** Contexto que os cards já recebem hoje do builder; o painel só repassa. */
export type EquipmentCardContext = Omit<
  ComponentProps<typeof EquipmentSeriesItemCard>,
  'item' | 'itemIndex' | 'dragHandle' | 'expanded' | 'onToggleExpanded' | 'collapsed' | 'onToggleCollapsed' | 'onUpdate' | 'onRemove'
> & {
  /** Modelo de motor de força (#508): séries, reps, RPE e descanso do item vêm do `set_plan`. */
  strength?: boolean;
};
export type PercentCardContext = Omit<
  ComponentProps<typeof PercentBudgetItemCard>,
  'item' | 'itemIndex' | 'dragHandle' | 'collapsed' | 'onToggleCollapsed' | 'onChangeItem' | 'onRemoveItem'
>;

type Props = {
  item: ItemState;
  itemIndex: number;
  volumeMode: 'equipment_series' | 'percent_budget';
  equipmentContext: EquipmentCardContext;
  percentContext: PercentCardContext;
  readOnly: boolean;
  onUpdate: (patch: Partial<ItemState>) => void;
};

type FieldProps = { item: ItemState; onUpdate: (patch: Partial<ItemState>) => void };
/** `repsNotice`: aviso junto ao campo Reps do bloco aberto sem reps; `advanced`: placeholder do piso de Séries. Só a Edição avançada passa. */
type PrepFieldProps = FieldProps & { repsNotice?: string | null; advanced?: boolean };
type FieldPlaceholders = ReturnType<typeof itemFieldPlaceholders>;
type ItemGoal = ReturnType<typeof effectiveItemGoal>;

const SECTION_LABELS: Record<FormSection, string> = {
  techniques: 'Aquecimento e técnicas',
  alternatives: 'Alternativas',
  more: 'Demais opções',
};

/** Formulário próprio do painel lateral; os cards da grade não mudam. Use `key` por seleção. */
export function ItemEditForm(props: Props) {
  const layout = formLayout(props.volumeMode, props.item);
  if (layout.kind === 'equipment') return <EquipmentForm {...props} sections={layout.sections} />;
  return <SimpleForm {...props} kind={layout.kind} sections={layout.sections} showKindSelect={layout.showKindSelect} />;
}

// ---------------------------------------------------------------------------
// Blocos comuns

function FormHeader({
  text,
  photo,
  swap,
}: {
  text: HeaderText;
  photo?: ReactNode;
  swap?: { open: boolean; controls: string; onToggle: () => void };
}) {
  return (
    <Group wrap="nowrap" gap="sm" align="center">
      {photo}
      <Box style={{ flex: 1, minWidth: 0 }}>
        <Text fw={700} size="md" c={text.muted ? 'var(--mf-ink-2)' : undefined} data-testid="item-edit-title" style={{ overflowWrap: 'anywhere' }}>
          {text.title}
        </Text>
        <Text size="xs" c="var(--mf-ink-2)" data-testid="item-edit-subtitle">
          {text.subtitle}
        </Text>
      </Box>
      {swap && (
        <Button size="xs" variant="light" aria-expanded={swap.open} aria-controls={swap.controls} onClick={swap.onToggle}>
          Trocar
        </Button>
      )}
    </Group>
  );
}

function SummaryLine({ item }: { item: ItemState }) {
  const line = prescriptionLine(item);
  return (
    <Text size="sm" fw={600} data-testid="item-edit-summary" c={line ? undefined : 'var(--mf-ink-2)'}>
      {line ?? 'Prescrição não definida'}
    </Text>
  );
}

function FormSectionBlock({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <Box role="group" aria-labelledby={id}>
      <Text component="h5" id={id} size="xs" fw={700} tt="uppercase" c="var(--mf-ink-2)" style={{ margin: 0, marginBottom: 4 }}>
        {title}
      </Text>
      {children}
    </Box>
  );
}

function FormAccordion({
  readOnly,
  sections,
  content,
  forceOpen = [],
}: {
  readOnly: boolean;
  sections: FormSection[];
  content: Partial<Record<FormSection, ReactNode>>;
  // Seções com aviso de segurança junto ao campo ficam abertas: o aviso nunca fica escondido.
  forceOpen?: FormSection[];
}) {
  const [open, setOpen] = useState<string[]>([]);
  const shown = sections.filter((s) => content[s] != null);
  if (shown.length === 0) return null;
  return (
    <Accordion multiple variant="separated" value={[...new Set([...openSections(readOnly, open, shown), ...forceOpen.filter((s) => shown.includes(s))])]} onChange={setOpen}>
      {shown.map((s) => (
        <Accordion.Item key={s} value={s}>
          <Accordion.Control>{SECTION_LABELS[s]}</Accordion.Control>
          <Accordion.Panel>{content[s]}</Accordion.Panel>
        </Accordion.Item>
      ))}
    </Accordion>
  );
}

/** Faixa de fadiga prévia do card (mesmo componente e dado do preview) com o rótulo por extenso. */
function PriorFatigueRow({ priorFatigue }: { priorFatigue?: PriorFatigue | null }) {
  if (!priorFatigue) return null;
  return (
    <Box pos="relative" pl={14} py={2} mb="xs" data-testid="item-edit-prior-fatigue">
      <PriorFatigueStripe priorFatigue={priorFatigue} />
      <Text size="xs">{priorFatigueLabel(priorFatigue)}</Text>
    </Box>
  );
}

export function PrioritizeCheckbox({ item, onUpdate }: { item: ItemState; onUpdate: Props['onUpdate'] }) {
  return (
    <Checkbox
      size="xs"
      label="Priorizado"
      checked={item.prioritize}
      onChange={(e) => onUpdate({ prioritize: e.currentTarget.checked })}
    />
  );
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

// ---------------------------------------------------------------------------
// Equipamento (modo equipment_series): mesmos campos, limites e query do EquipmentSeriesItemCard.

function EquipmentForm({
  item,
  itemIndex,
  equipmentContext: ctx,
  readOnly,
  onUpdate,
  sections,
}: Props & { sections: FormSection[] }) {
  const { trainingGoals, templateGoal = null, muscleGroupNameById, safetyWarnings } = ctx;
  const goal = effectiveItemGoal(trainingGoals, item.training_goal, templateGoal);
  const placeholders = itemFieldPlaceholders(goal);
  const groupName = item.muscle_group_id != null ? muscleGroupNameById.get(item.muscle_group_id) || null : null;

  const techniqueCatalog = useAdvancedTechniques();
  const { techniqueNote, directSetsLines } = useItemDirectSetsLines(
    item,
    techniqueCatalog.items,
    ctx.volumeMode,
    ctx.slotSequence,
    ctx.directShare,
    ctx.methodologyEvaluation,
  );
  const repBased = isRepBased(normalizeMeasure(item.measure));
  const equipmentOptionsQuery = useEquipmentExercisesForGroup(groupName);
  const pairs = equipmentOptionsQuery.data?.items || [];
  const freeExercise = isFreeExerciseItem(item);
  const selectedMapping =
    pairs.find((m) => m.equipment_id === item.equipment_id && m.exercise_id === item.mapping_id) ?? null;
  const photoUrl = selectedMapping?.photo_url ?? null;
  const photoAlt = selectedMapping?.equipment_name || 'Equipamento';
  const lightbox = usePhotoLightbox();
  const options = itemOptions(item);
  const optionNames = options.map((o) => optionLabel(o, pairs, equipmentOptionsQuery.isPending).text);
  const warningsAt = placeSafetyWarnings(safetyWarnings, { technique: repBased && sections.includes('techniques'), rpe: true });

  // Sem par escolhido a seleção já nasce aberta; com par, abre pelo "Trocar".
  const [picking, setPicking] = useState(item.muscle_group_id == null || (item.equipment_id == null && !freeExercise));
  const pickerId = useId();

  const text = headerText({
    kind: 'equipment',
    item,
    groupName,
    mapping: selectedMapping,
    freeExercise,
    pairsPending: !!groupName && equipmentOptionsQuery.isPending,
    slotSequence: ctx.slotSequence,
    itemIndex,
  });

  return (
    <Stack gap="sm" data-testid="item-edit-form">
      <FormHeader
        text={text}
        photo={
          item.equipment_id != null ? (
            <UnstyledButton
              onClick={() => photoUrl && lightbox.open({ src: photoUrl, alt: photoAlt })}
              disabled={!photoUrl}
              aria-label="Ampliar foto do equipamento"
              style={{ cursor: photoUrl ? 'pointer' : 'default', flexShrink: 0 }}
            >
              <EquipmentPhoto photoUrl={photoUrl} alt={photoAlt} size={56} />
            </UnstyledButton>
          ) : undefined
        }
        swap={{ open: picking, controls: pickerId, onToggle: () => setPicking((v) => !v) }}
      />
      <Collapse in={picking} id={pickerId}>
        <Stack gap="xs">
          <Select
            size="xs"
            label="Grupo muscular"
            placeholder="Selecione..."
            searchable
            data={ctx.muscleGroupOptions}
            value={item.muscle_group_id != null ? String(item.muscle_group_id) : null}
            onChange={(v) => onUpdate(muscleGroupChangePatch(v))}
          />
          <Select
            size="xs"
            label="Equipamento — Exercício"
            placeholder={groupName ? 'Selecione...' : 'Selecione o grupo primeiro'}
            searchable
            allowDeselect={false}
            disabled={!groupName}
            data={pairSelectData(pairs)}
            value={pairSelectValue(item, freeExercise)}
            onChange={(v) => onUpdate(pairChoicePatch(item, v, pairs))}
            nothingFoundMessage={
              groupName && equipmentOptionsQuery.isSuccess
                ? 'Nenhum equipamento associado a este grupo (ver /equipamentos-exercicios).'
                : undefined
            }
          />
        </Stack>
      </Collapse>
      {equipmentOptionsQuery.isError && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {errorMessage(equipmentOptionsQuery.error, 'Não foi possível carregar equipamentos para este grupo.')}
        </Alert>
      )}

      <SummaryLine item={item} />
      <ItemSafetyWarnings warnings={warningsAt.top} />

      {ctx.strength && (item.set_plan?.length ?? 0) > 0 ? (
        <FormSectionBlock title="Plano por série">
          <StrengthSetPlanTable rows={item.set_plan ?? []} onChange={() => {}} readOnly />
        </FormSectionBlock>
      ) : (
        <>
          <FormSectionBlock title="Prescrição">
            <WorkPrescriptionFields item={item} onUpdate={onUpdate} placeholders={placeholders} />
          </FormSectionBlock>

          <FormSectionBlock title="Intensidade">
            <ItemRpeField item={item} onUpdate={onUpdate} hint={placeholders?.rpe} />
            <ItemSafetyWarnings warnings={warningsAt.rpe} />
          </FormSectionBlock>
        </>
      )}

      <Group gap="sm" align="flex-end" wrap="wrap">
        <Box style={{ flex: 1, minWidth: 160 }}>
          <ItemGoalSelect
            trainingGoals={trainingGoals}
            templateGoal={templateGoal}
            value={item.training_goal}
            onChange={(training_goal) => onUpdate({ training_goal })}
          />
        </Box>
        <Box pb={6}>
          <PrioritizeCheckbox item={item} onUpdate={onUpdate} />
        </Box>
      </Group>

      <FormAccordion
        readOnly={readOnly}
        sections={sections}
        forceOpen={warningsAt.technique.length > 0 ? ['techniques'] : []}
        content={{
          techniques: repBased ? (
            <Stack gap="sm">
              <TechniqueFields item={item} onUpdate={onUpdate} warnings={warningsAt.technique} goal={goal} />
              <FormSectionBlock title="Aquecimento">
                <WarmupFields item={item} onUpdate={onUpdate} />
              </FormSectionBlock>
              <FormSectionBlock title="Série de ajuste">
                <FeelerFields item={item} onUpdate={onUpdate} />
              </FormSectionBlock>
              <PeakField item={item} onUpdate={onUpdate} />
            </Stack>
          ) : null,
          alternatives: (
            <Stack gap="xs">
              <ItemAlternatives item={item} pairs={pairs} pairsLoading={equipmentOptionsQuery.isPending} onUpdate={onUpdate} />
              <OptionComparison options={options} names={optionNames} muscleGroupNameById={muscleGroupNameById} />
            </Stack>
          ),
          more: (
            <Box>
              <PriorFatigueRow priorFatigue={ctx.priorFatigue} />
              <ItemActivationLine summary={ctx.activation} />
              <ItemDirectSetsLine
                lines={directSetsLines}
                techniqueNote={techniqueNote}
                unitLabel={setsUnitOf(ctx.methodologyEvaluation?.counting_mode).plural}
                pending={ctx.methodologyPending && ctx.volumeMode === 'equipment_series' && (ctx.activation?.primary.length ?? 0) > 0}
              />
              {!ctx.activation && directSetsLines.length === 0 && (
                <Text size="xs" c="var(--mf-ink-2)">
                  Sem ativação calculada para este exercício ainda.
                </Text>
              )}
            </Box>
          ),
        }}
      />
      <PhotoLightbox photo={lightbox.photo} onClose={lightbox.close} />
    </Stack>
  );
}

// ---------------------------------------------------------------------------
// Grupo muscular (percent_budget) e cardio (os dois modos): mesmos campos dos cards.

function SimpleForm({
  item,
  itemIndex,
  volumeMode,
  equipmentContext,
  percentContext,
  readOnly,
  onUpdate,
  kind,
  sections,
  showKindSelect,
}: Props & { kind: 'muscle_group' | 'cardio'; sections: FormSection[]; showKindSelect: boolean }) {
  const percent = volumeMode === 'percent_budget';
  const ctx = percent ? percentContext : equipmentContext;
  const { trainingGoals, templateGoal = null, muscleGroupNameById, safetyWarnings, activation } = ctx;
  const placeholders = itemFieldPlaceholders(effectiveItemGoal(trainingGoals, item.training_goal, templateGoal));
  const groupName = item.muscle_group_id != null ? muscleGroupNameById.get(item.muscle_group_id) || null : null;
  // Técnica não é editável neste formulário: aviso de técnica fica no topo.
  const warningsAt = placeSafetyWarnings(safetyWarnings, { technique: false, rpe: kind === 'muscle_group' });
  const text = headerText({
    kind,
    item,
    groupName,
    mapping: null,
    freeExercise: false,
    pairsPending: false,
    slotSequence: equipmentContext.slotSequence,
    itemIndex,
  });

  return (
    <Stack gap="sm" data-testid="item-edit-form">
      <FormHeader text={text} />
      <SummaryLine item={item} />
      <ItemSafetyWarnings warnings={warningsAt.top} />

      <FormSectionBlock title="Prescrição">
        <Stack gap="xs">
          {showKindSelect && (
            <Box style={FIELD_GRID_STYLE}>
              <Select
                size="xs"
                label="Tipo"
                data={ITEM_KIND_OPTIONS}
                value={item.item_kind}
                onChange={(v) => onUpdate(itemKindChangePatch(item, v))}
                disabled={percentContext.slotType === 'descanso'}
              />
              {kind === 'muscle_group' && (
                <Select
                  size="xs"
                  label="Grupo muscular"
                  placeholder="Selecione..."
                  searchable
                  data={percentContext.muscleGroupOptions}
                  value={item.muscle_group_id != null ? String(item.muscle_group_id) : null}
                  onChange={(v) => onUpdate({ muscle_group_id: v ? Number(v) : null })}
                />
              )}
            </Box>
          )}
          {kind === 'cardio' ? (
            <CardioPrescriptionEditor item={item} onUpdate={onUpdate} />
          ) : (
            <Box style={FIELD_GRID_STYLE}>
              {percentContext.trainingTypeId != null ? (
                <Input.Wrapper size="xs" label="Séries">
                  <Tooltip
                    label="O motor v2 ignora este valor quando o modelo tem Meta de Ativação associada — o volume vem do orçamento (% meta min-máx) da meta de ativação."
                    multiline
                    w={220}
                  >
                    <Text size="xs" c="var(--mf-ink-2)" style={{ cursor: 'help' }} py={6} tabIndex={0}>
                      —
                    </Text>
                  </Tooltip>
                </Input.Wrapper>
              ) : (
                <BlurCommitNumberInput
                  size="xs"
                  label="Séries"
                  value={item.sets_count ?? undefined}
                  onCommit={(v) => onUpdate({ sets_count: typeof v === 'number' ? v : null })}
                  {...ITEM_INPUT_LIMITS.percentSets}
                />
              )}
              <BlurCommitTextInput
                size="xs"
                label="Reps"
                placeholder={placeholders?.reps ?? 'ex.: 8-12'}
                value={item.reps_target ?? ''}
                onCommit={(v) => onUpdate({ reps_target: v || null })}
              />
              <BlurCommitNumberInput
                size="xs"
                label="% meta mín."
                description="Faixa % da meta semanal do grupo neste slot (motor v2, opcional)"
                placeholder="min"
                value={item.priority_min_pct ?? undefined}
                onCommit={(v) => onUpdate({ priority_min_pct: typeof v === 'number' ? v : null })}
                {...ITEM_INPUT_LIMITS.priorityPct}
              />
              <BlurCommitNumberInput
                size="xs"
                label="% meta máx."
                placeholder="máx"
                value={item.priority_max_pct ?? undefined}
                onCommit={(v) => onUpdate({ priority_max_pct: typeof v === 'number' ? v : null })}
                {...ITEM_INPUT_LIMITS.priorityPct}
              />
            </Box>
          )}
        </Stack>
      </FormSectionBlock>

      {kind === 'muscle_group' && (
        <FormSectionBlock title="Intensidade">
          <RpePerSetField
            targets={item.rpe_targets_by_set}
            storedText={storedRpeTextOnly(item)}
            hint={placeholders?.rpe}
            setsCount={item.sets_count}
            onCommit={(rpe_targets_by_set) => onUpdate({ rpe_targets_by_set, rpe_target: null, rpe_edited: true })}
            inline
          />
          <ItemSafetyWarnings warnings={warningsAt.rpe} />
        </FormSectionBlock>
      )}

      <Group gap="sm" align="flex-end" wrap="wrap">
        {kind === 'muscle_group' && (
          <Box style={{ flex: 1, minWidth: 160 }}>
            <ItemGoalSelect
              trainingGoals={trainingGoals}
              templateGoal={templateGoal}
              value={item.training_goal}
              onChange={(training_goal) => onUpdate({ training_goal })}
            />
          </Box>
        )}
        <Box pb={kind === 'muscle_group' ? 6 : 0}>
          <PrioritizeCheckbox item={item} onUpdate={onUpdate} />
        </Box>
      </Group>

      <FormAccordion
        readOnly={readOnly}
        sections={sections}
        content={{
          more:
            activation || ctx.priorFatigue ? (
              <Stack gap="xs">
                <PriorFatigueRow priorFatigue={ctx.priorFatigue} />
                {activation && <ItemActivationLine summary={activation} />}
              </Stack>
            ) : null,
        }}
      />
    </Stack>
  );
}

// ---------------------------------------------------------------------------
// Campos reaproveitados pela edição avançada (#499): mesmos rótulos, limites e patches do painel.

export function WorkPrescriptionFields({ item, onUpdate, placeholders }: FieldProps & { placeholders: FieldPlaceholders }) {
  const measure = normalizeMeasure(item.measure);
  const repBased = isRepBased(measure);
  return (
    <Box style={FIELD_GRID_STYLE}>
      <BlurCommitNumberInput
        size="xs"
        label="Séries de trabalho"
        placeholder={placeholders?.sets}
        value={item.sets_count ?? undefined}
        onCommit={(v) => onUpdate({ sets_count: typeof v === 'number' ? v : null })}
        {...ITEM_INPUT_LIMITS.workSets}
      />
      <Select
        size="xs"
        label="Medida"
        data={MEASURE_SELECT_DATA}
        value={measure}
        allowDeselect={false}
        onChange={(v) => {
          if (v && v !== measure) onUpdate(measureChangePatch(v));
        }}
      />
      {repBased && (
        <BlurCommitTextInput
          size="xs"
          label="Reps"
          placeholder={placeholders?.reps ?? 'ex.: 8-12'}
          value={item.reps_target ?? ''}
          onCommit={(v) => onUpdate({ reps_target: v || null })}
        />
      )}
      {measure === MEASURE_VALUES.duration && (
        <BlurCommitNumberInput
          size="xs"
          label="Tempo por série (s)"
          required
          value={item.duration_seconds_target ?? undefined}
          onCommit={(v) => onUpdate({ duration_seconds_target: typeof v === 'number' ? v : null })}
          min={MEASURE_LIMITS.durationSecondsMin}
          max={MEASURE_LIMITS.durationSecondsMax}
          allowDecimal={false}
        />
      )}
      {measure === MEASURE_VALUES.max_reps && (
        <BlurCommitNumberInput
          size="xs"
          label="Janela (s, opcional)"
          placeholder="livre"
          value={item.time_window_seconds ?? undefined}
          onCommit={(v) => onUpdate({ time_window_seconds: typeof v === 'number' ? v : null })}
          min={MEASURE_LIMITS.timeWindowSecondsMin}
          max={MEASURE_LIMITS.timeWindowSecondsMax}
          allowDecimal={false}
        />
      )}
      <BlurCommitNumberInput
        size="xs"
        label="Descanso (s)"
        placeholder={placeholders?.rest ?? 'da geração'}
        value={item.rest_seconds ?? undefined}
        onCommit={(v) => onUpdate({ rest_seconds: typeof v === 'number' ? v : null })}
        {...ITEM_INPUT_LIMITS.restSeconds}
      />
    </Box>
  );
}

export function TechniqueFields({ item, onUpdate, warnings, goal }: FieldProps & { warnings: TemplateSafetyWarning[]; goal: ItemGoal }) {
  const techniqueCatalog = useAdvancedTechniques();
  const techniqueOptions = getAdvancedTechniqueOptions(techniqueCatalog.items, item.advanced_technique);
  const setsOnlyTechnique = isSetsOnlyTechnique(item.advanced_technique);
  const techniqueBlockedByGoal = !goalAllowsTechnique(goal, item.advanced_technique);
  return (
    <Stack gap="xs">
      <Select
        size="xs"
        label="Técnica avançada"
        placeholder="Nenhuma"
        clearable
        data={techniqueOptions}
        value={item.advanced_technique}
        onChange={(v) => onUpdate(techniqueChangePatch(v))}
      />
      <ItemSafetyWarnings warnings={warnings} />
      {techniqueBlockedByGoal && goal && (
        <Alert color="yellow" variant="light" p="xs" data-testid="technique-blocked-by-goal">
          <Text size="xs">
            Objetivo {goal.label}: o motor não aplica {getAdvancedTechniqueLabel(item.advanced_technique)} neste
            item (a técnica sai da prescrição da ficha).
          </Text>
        </Alert>
      )}
      {setsOnlyTechnique ? (
        <Text size="xs" c="var(--mf-ink-2)" data-testid="sets-only-technique-hint">
          {getAdvancedTechniqueLabel(item.advanced_technique)} define só o número de séries (padrão{' '}
          {getAdvancedTechniqueDefaultSetsCount(item.advanced_technique)}); não há aplicações nem pausa.
        </Text>
      ) : (
        <Box style={FIELD_GRID_STYLE}>
          <BlurCommitNumberInput
            size="xs"
            label="Nº de aplicações"
            description="drops/mini-blocos/reps extras"
            value={item.advanced_technique_applications ?? undefined}
            onCommit={(v) => onUpdate({ advanced_technique_applications: typeof v === 'number' ? v : null })}
            {...ITEM_INPUT_LIMITS.techniqueApplications}
            disabled={!item.advanced_technique}
          />
          <BlurCommitNumberInput
            size="xs"
            label="Pausa (segundos)"
            value={item.advanced_technique_duration_seconds ?? undefined}
            onCommit={(v) => onUpdate({ advanced_technique_duration_seconds: typeof v === 'number' ? v : null })}
            {...ITEM_INPUT_LIMITS.techniquePauseSeconds}
            disabled={!item.advanced_technique}
          />
        </Box>
      )}
    </Stack>
  );
}

// O aviso abaixo de Reps alonga a célula: alinhar pelo topo mantém os três inputs na mesma linha.
const PREP_GRID_WITH_NOTICE = { ...FIELD_GRID_STYLE, alignItems: 'start' } as const;

export function WarmupFields({ item, onUpdate, repsNotice, advanced }: PrepFieldProps) {
  return (
    <Box style={repsNotice ? PREP_GRID_WITH_NOTICE : FIELD_GRID_STYLE}>
      <BlurCommitNumberInput
        size="xs"
        label="Séries"
        aria-label="Séries de aquecimento"
        value={item.warmup_sets_count ?? undefined}
        placeholder={advanced && item.warmup_sets_count == null && item.warmup_reps != null ? String(MIN_SETS_COUNT) : undefined}
        onCommit={(v) => onUpdate({ warmup_sets_count: typeof v === 'number' ? v : null })}
        {...ITEM_INPUT_LIMITS.prepSets}
      />
      <BlurCommitNumberInput
        size="xs"
        label="Reps"
        aria-label="Reps do aquecimento"
        value={item.warmup_reps ?? undefined}
        onCommit={(v) => onUpdate({ warmup_reps: typeof v === 'number' ? v : null })}
        inputWrapperOrder={['label', 'input', 'description', 'error']}
        description={
          repsNotice ? (
            <Text span size="xs" c="light-dark(var(--mantine-color-orange-text), var(--mantine-color-orange-4))" role="status" data-testid="advanced-block-notice">
              {repsNotice}
            </Text>
          ) : undefined
        }
        {...ITEM_INPUT_LIMITS.prepReps}
      />
      <BlurCommitNumberInput
        size="xs"
        label="Descanso (s)"
        aria-label="Descanso do aquecimento (s)"
        value={item.warmup_rest_seconds ?? undefined}
        onCommit={(v) => onUpdate({ warmup_rest_seconds: typeof v === 'number' ? v : null })}
        {...ITEM_INPUT_LIMITS.prepRestSeconds}
      />
    </Box>
  );
}

export function FeelerFields({ item, onUpdate, repsNotice, advanced }: PrepFieldProps) {
  return (
    <Box style={repsNotice ? PREP_GRID_WITH_NOTICE : FIELD_GRID_STYLE}>
      <BlurCommitNumberInput
        size="xs"
        label="Séries"
        aria-label="Séries de ajuste"
        value={item.feeler_set_sets_count ?? undefined}
        placeholder={advanced && item.feeler_set_sets_count == null && item.feeler_set_reps != null ? String(MIN_SETS_COUNT) : undefined}
        onCommit={(v) => onUpdate({ feeler_set_sets_count: typeof v === 'number' ? v : null })}
        {...ITEM_INPUT_LIMITS.prepSets}
      />
      <BlurCommitNumberInput
        size="xs"
        label="Reps"
        aria-label="Reps da série de ajuste"
        value={item.feeler_set_reps ?? undefined}
        onCommit={(v) => onUpdate({ feeler_set_reps: typeof v === 'number' ? v : null })}
        inputWrapperOrder={['label', 'input', 'description', 'error']}
        description={
          repsNotice ? (
            <Text span size="xs" c="light-dark(var(--mantine-color-orange-text), var(--mantine-color-orange-4))" role="status" data-testid="advanced-block-notice">
              {repsNotice}
            </Text>
          ) : undefined
        }
        {...ITEM_INPUT_LIMITS.prepReps}
      />
      <BlurCommitNumberInput
        size="xs"
        label="Descanso (s)"
        aria-label="Descanso da série de ajuste (s)"
        value={item.feeler_set_rest_seconds ?? undefined}
        onCommit={(v) => onUpdate({ feeler_set_rest_seconds: typeof v === 'number' ? v : null })}
        {...ITEM_INPUT_LIMITS.prepRestSeconds}
      />
    </Box>
  );
}

export function PeakField({ item, onUpdate }: FieldProps) {
  return (
    <Group align="flex-end" wrap="wrap" gap="xs">
      <Checkbox
        size="xs"
        label="Pico de contração"
        checked={item.peak_contraction_seconds != null}
        onChange={(e) => onUpdate({ peak_contraction_seconds: peakToggleValue(e.currentTarget.checked) })}
      />
      {item.peak_contraction_seconds != null && (
        <BlurCommitNumberInput
          size="xs"
          label="Segundos"
          aria-label="Segundos do pico de contração"
          value={item.peak_contraction_seconds ?? undefined}
          onCommit={(v) => onUpdate({ peak_contraction_seconds: peakCommitValue(v) })}
          {...ITEM_INPUT_LIMITS.peakSeconds}
          w={100}
        />
      )}
    </Group>
  );
}

/** RPE alvo por série (`RpePerSetField` inline) com a regra de gravação de sempre. */
export function ItemRpeField({ item, onUpdate, hint }: FieldProps & { hint?: string | null }) {
  return (
    <RpePerSetField
      targets={item.rpe_targets_by_set}
      storedText={storedRpeTextOnly(item)}
      hint={hint}
      setsCount={item.sets_count}
      onCommit={(rpe_targets_by_set) => onUpdate({ rpe_targets_by_set, rpe_target: null, rpe_edited: true })}
      inline
    />
  );
}
