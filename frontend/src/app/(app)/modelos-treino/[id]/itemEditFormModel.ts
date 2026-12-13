// Fonte única, no front, do que o formulário "Editar exercício" (follow-up #460) e os cards
// (EquipmentSeriesItemCard/PercentBudgetItemCard) compartilham: patches de edição, rótulos do par, limites
// dos inputs, a query de pares do grupo e a cadeia técnica -> séries diretas. Sem regra nova: só formata e
// monta patches; defaults e catálogos vêm dos helpers de `@/lib`.
import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { getAdvancedTechniqueDefaultSetsCount, getAdvancedTechniqueLabel } from '@/lib/advanced-techniques';
import { apiFetch } from '@/lib/api';
import { newCardioPrescription } from '@/lib/cardio-prescription';
import type { ApiListResponse as EquipmentApiListResponse } from '@/lib/equipment-exercise-mappings-types';
import type { EquipmentExerciseLink } from '@/lib/equipment-exercises-types';
import { buildItemDirectSetsShareLines, formatItemPlannedSetsNote } from '@/lib/methodology-card-share';
import type { MethodologyItemDirectShare, MethodologyVolumeEvaluation } from '@/lib/methodology-volume-types';
import { techniqueCatalogFromItems } from '@/lib/technique-accounting';
import { isRepBased, MEASURE_VALUES, normalizeMeasure } from '@/lib/set-measures';
import { formatRestSeconds } from '@/lib/template-time-estimate';
import { formatRpe } from '@/lib/workout-mode-previous-session';
import { reorderOptionsPreservingEffective } from '@/lib/alternative-rotation';
import {
  FREE_EXERCISE_PATCH,
  fitRpeTargets,
  pairSelectionPatch,
  storedRpeTextOnly,
  type ItemState,
} from '@/lib/workout-plan-template-form';
import type {
  AdvancedTechnique,
  TemplateSafetyWarning,
  VolumeMode,
  WorkoutPlanTemplateItemKind,
} from '@/lib/workout-plan-templates-types';
import { dayLabel, prescriptionSummary } from './weekOverviewModel';

// M101b: opção do Select de par para "O motor escolhe o exercício" (o item
// grava só o grupo, `mapping_id` e `equipment_id` NULL; a geração escolhe o
// exercício e o equipamento vem junto).
export const FREE_EXERCISE_VALUE = 'free';
export const FREE_EXERCISE_LABEL = 'O motor escolhe o exercício';
export const FREE_EXERCISE_SUMMARY = 'Exercício livre — o motor escolhe';

/**
 * Limites de UI dos inputs numéricos do item (os mesmos nos cards e no formulário; o servidor valida).
 * Espalhe no input: `{...ITEM_INPUT_LIMITS.restSeconds}`.
 */
export const ITEM_INPUT_LIMITS = {
  workSets: { min: 1 },
  percentSets: { min: 0 },
  restSeconds: { min: 1, max: 600 },
  techniqueApplications: { min: 1, max: 20 },
  techniquePauseSeconds: { min: 1, max: 600 },
  prepSets: { min: 1, max: 10 },
  prepReps: { min: 1, max: 100 },
  prepRestSeconds: { min: 1, max: 600 },
  peakSeconds: { min: 1, max: 60 },
  priorityPct: { min: 0, max: 100 },
} as const;

/**
 * Pares equipamento+exercício do grupo (GET /equipment-exercises?primary_group=<nome>, endpoint canônico).
 * Mesma chave em todo lugar: o cache do TanStack é compartilhado entre card e formulário.
 */
export function useEquipmentExercisesForGroup(groupName: string | null, enabled = true) {
  return useQuery({
    queryKey: ['equipment-exercises-for-group', groupName],
    queryFn: () =>
      apiFetch<EquipmentApiListResponse<EquipmentExerciseLink>>(
        `/equipment-exercises?active_only=true&primary_group=${encodeURIComponent(groupName || '')}`,
      ),
    enabled: enabled && !!groupName,
  });
}

/**
 * Fase 5 (PR 5) + M43/Lote 3: equivalente PLANEJADO da técnica somado às séries e a fatia do item por bloco
 * (pronta do backend, no modo de contagem do Modelo); aqui só se formata.
 */
export function useItemDirectSetsLines(
  item: Pick<ItemState, 'advanced_technique' | 'advanced_technique_applications' | 'sets_count'>,
  techniqueItems: Parameters<typeof techniqueCatalogFromItems>[0],
  volumeMode: VolumeMode,
  slotSequence: number,
  directShare: MethodologyItemDirectShare | undefined,
  methodologyEvaluation: MethodologyVolumeEvaluation | undefined,
) {
  const techniqueCoefficients = useMemo(() => techniqueCatalogFromItems(techniqueItems), [techniqueItems]);
  const itemTechnique = useMemo(
    () =>
      item.advanced_technique
        ? {
            code: item.advanced_technique,
            applications: item.advanced_technique_applications,
            catalog: techniqueCoefficients,
            label: getAdvancedTechniqueLabel(item.advanced_technique),
          }
        : null,
    [item.advanced_technique, item.advanced_technique_applications, techniqueCoefficients],
  );
  const techniqueNote = formatItemPlannedSetsNote(item.sets_count, itemTechnique);
  const directSetsLines = useMemo(
    () =>
      buildItemDirectSetsShareLines({
        volumeMode,
        slotSequence,
        share: directShare,
        evaluation: methodologyEvaluation,
        techniqueNote,
      }),
    [volumeMode, slotSequence, directShare, methodologyEvaluation, techniqueNote],
  );
  return { itemTechnique, techniqueNote, directSetsLines };
}

export type FormKind = 'equipment' | 'muscle_group' | 'cardio';
export type FormSection = 'techniques' | 'alternatives' | 'more';

export type FormLayout = {
  kind: FormKind;
  /** Select "Tipo" (só no modo percent_budget, como o PercentBudgetItemCard). */
  showKindSelect: boolean;
  /** Seções recolhíveis disponíveis, na ordem de exibição. */
  sections: FormSection[];
};

/** Mesma escolha de card/ramo que o painel e os cards fazem hoje. */
export function formLayout(
  volumeMode: 'equipment_series' | 'percent_budget',
  item: Pick<ItemState, 'item_kind' | 'measure'>,
): FormLayout {
  if (volumeMode === 'percent_budget') {
    // PercentBudgetItemCard: `isMuscleGroup` decide; o resto é cardio. A linha de ativação vale para os dois.
    const kind: FormKind = item.item_kind === 'muscle_group' ? 'muscle_group' : 'cardio';
    return { kind, showKindSelect: true, sections: ['more'] };
  }
  if (item.item_kind === 'cardio') return { kind: 'cardio', showKindSelect: false, sections: [] };
  // Bloco avançado só com medida por reps (EquipmentSeriesItemCard: `Collapse in={expanded && repBased}`).
  const repBased = isRepBased(normalizeMeasure(item.measure));
  return {
    kind: 'equipment',
    showKindSelect: false,
    sections: repBased ? ['techniques', 'alternatives', 'more'] : ['alternatives', 'more'],
  };
}

/** Em leitura os botões das seções ficam desabilitados pelo fieldset: tudo aberto (como ALL_ITEMS_EXPANDED). */
export function openSections(readOnly: boolean, open: string[], available: FormSection[]): string[] {
  return readOnly ? [...available] : open.filter((s) => (available as string[]).includes(s));
}

// Mesma lista que o RpePerSetField mostra (`fitRpeTargets`) e o mesmo texto gravado (`storedRpeTextOnly`).
function rpeText(item: Pick<ItemState, 'rpe_targets_by_set' | 'rpe_target' | 'rpe_edited' | 'sets_count'>): string | null {
  const list = fitRpeTargets(item.rpe_targets_by_set, item.sets_count)
    .map((v) => formatRpe(v))
    .filter((v): v is string => v != null);
  if (list.length > 0) return list.every((v) => v === list[0]) ? list[0] : list.join(' / ');
  return storedRpeTextOnly(item);
}

/** "4 × 8-10 · RPE 8 · descanso 1min 30s"; só formata o que está gravado no item. */
export function prescriptionLine(item: ItemState): string | null {
  const parts: (string | null)[] = [prescriptionSummary(item)];
  if (item.item_kind !== 'cardio') {
    const rpe = rpeText(item);
    if (rpe) parts.push(`RPE ${rpe}`);
    if (item.rest_seconds != null) parts.push(`descanso ${formatRestSeconds(item.rest_seconds)}`);
  }
  const shown = parts.filter((p): p is string => !!p);
  return shown.length > 0 ? shown.join(' · ') : null;
}

/** Rótulo do par no Select (card e formulário). */
export function pairLabel(m: Pick<EquipmentExerciseLink, 'equipment_name' | 'exercise_name' | 'exercise_amazfit_name' | 'exercise_id'>): string {
  return `${m.equipment_name} — ${m.exercise_name || m.exercise_amazfit_name || `#${m.exercise_id}`}`;
}

export function pairSelectData(pairs: EquipmentExerciseLink[]): { value: string; label: string }[] {
  return [
    { value: FREE_EXERCISE_VALUE, label: FREE_EXERCISE_LABEL },
    ...pairs.map((m) => ({ value: `${m.equipment_id}:${m.exercise_id}`, label: pairLabel(m) })),
  ];
}

export function pairSelectValue(item: Pick<ItemState, 'equipment_id' | 'mapping_id'>, freeExercise: boolean): string | null {
  return item.equipment_id != null && item.mapping_id != null
    ? `${item.equipment_id}:${item.mapping_id}`
    : freeExercise
      ? FREE_EXERCISE_VALUE
      : null;
}

/**
 * Troca do par. O backend recusa par repetido na posição: se o par escolhido já é alternativa,
 * ela assume o par que era a opção 1 (as duas opções trocam de lugar).
 */
export function pairChoicePatch(item: ItemState, value: string | null, pairs: EquipmentExerciseLink[]): Partial<ItemState> {
  if (!value || value === FREE_EXERCISE_VALUE) return FREE_EXERCISE_PATCH;
  const [equipmentIdRaw, mappingIdRaw] = value.split(':');
  const equipmentId = Number(equipmentIdRaw);
  const mappingId = Number(mappingIdRaw);
  const pair = pairs.find((m) => m.equipment_id === equipmentId && m.exercise_id === mappingId);
  const altIndex = (item.alternatives ?? []).findIndex((a) => a.equipment_id === equipmentId && a.mapping_id === mappingId);
  if (altIndex >= 0 && item.equipment_id != null && item.mapping_id != null) {
    // Troca de lugar com a opção 1: cada exercício leva a própria prescrição efetiva (#507).
    const order = [0, ...(item.alternatives ?? []).map((_, i) => i + 1)];
    [order[0], order[altIndex + 1]] = [order[altIndex + 1], order[0]];
    const reordered = reorderOptionsPreservingEffective(item, order);
    if (reordered) return { ...pairSelectionPatch(item, equipmentId, mappingId, pair?.default_measure), ...reordered };
    // shortcut: sem como preservar o efetivo, só os pares trocam e cada posição mantém os próprios parâmetros; refinar se a UI avisar aqui.
    const patch = pairSelectionPatch(item, equipmentId, mappingId, pair?.default_measure);
    const finalMeasure = normalizeMeasure(patch.measure ?? item.measure);
    const alternatives = (item.alternatives ?? []).map((alt, i) => {
      const next = i === altIndex ? { ...alt, equipment_id: item.equipment_id as number, mapping_id: item.mapping_id as number } : { ...alt };
      // Duração só vale com a medida final em duração; senão a alternativa herda a do item.
      if (finalMeasure !== MEASURE_VALUES.duration && next.measure != null && normalizeMeasure(next.measure) === MEASURE_VALUES.duration) delete next.measure;
      return next;
    });
    return { ...patch, alternatives };
  }
  return pairSelectionPatch(item, equipmentId, mappingId, pair?.default_measure);
}

/** Grupo mudou: equipamento/exercício antigo pode não valer mais para o novo grupo — força nova escolha. */
export function muscleGroupChangePatch(value: string | null): Partial<ItemState> {
  return { muscle_group_id: value ? Number(value) : null, equipment_id: null, mapping_id: null, alternatives: [] };
}

/**
 * FST-7/GVT: preenche as séries com o padrão do catálogo (continua editável) e zera aplicações/pausa,
 * que não existem nelas.
 */
export function techniqueChangePatch(value: string | null): Partial<ItemState> {
  const code = (value as AdvancedTechnique) || null;
  const defaultSets = getAdvancedTechniqueDefaultSetsCount(code);
  return defaultSets != null
    ? {
        advanced_technique: code,
        sets_count: defaultSets,
        advanced_technique_applications: null,
        advanced_technique_duration_seconds: null,
      }
    : { advanced_technique: code };
}

/** M98 C1: virou cardio agora -> a prescrição padrão do dono. */
export function itemKindChangePatch(item: Pick<ItemState, 'item_kind'>, value: string | null): Partial<ItemState> {
  const kind = (value as WorkoutPlanTemplateItemKind) || 'muscle_group';
  return { item_kind: kind, ...(kind === 'cardio' && item.item_kind !== 'cardio' ? newCardioPrescription() : {}) };
}

/** Pico de contração: liga com 2 s; valor vazio volta a 2 s. */
export function peakToggleValue(checked: boolean): number | null {
  return checked ? 2 : null;
}
export function peakCommitValue(v: number | string): number {
  return typeof v === 'number' ? v : 2;
}

export type HeaderText = { title: string; muted: boolean; subtitle: string };

/** Título do cabeçalho sem inventar nome: os mesmos estados do resumo recolhido do EquipmentSeriesItemCard. */
export function headerText(params: {
  kind: FormKind;
  item: Pick<ItemState, 'equipment_id'>;
  groupName: string | null;
  mapping: Pick<EquipmentExerciseLink, 'equipment_name' | 'exercise_name' | 'exercise_amazfit_name' | 'exercise_id'> | null;
  freeExercise: boolean;
  pairsPending: boolean;
  slotSequence: number;
  itemIndex: number;
}): HeaderText {
  const { kind, item, groupName, mapping, freeExercise, pairsPending, slotSequence, itemIndex } = params;
  const where = `Dia ${dayLabel(slotSequence - 1)} · posição ${itemIndex + 1}`;
  if (kind === 'cardio') return { title: 'Cardio', muted: false, subtitle: where };
  if (kind === 'muscle_group') {
    return { title: groupName || 'Grupo muscular não escolhido', muted: !groupName, subtitle: where };
  }
  const subtitle = `${groupName || 'Grupo muscular não escolhido'} · ${where}`;
  if (mapping) return { title: pairLabel(mapping), muted: false, subtitle };
  if (freeExercise) return { title: FREE_EXERCISE_SUMMARY, muted: false, subtitle };
  if (item.equipment_id == null) return { title: 'Equipamento não escolhido', muted: true, subtitle };
  return { title: pairsPending ? 'Carregando equipamento…' : 'Equipamento', muted: true, subtitle };
}

/** Onde cada aviso de segurança aparece no painel (#494). */
export type SafetyWarningPlacement = {
  top: TemplateSafetyWarning[];
  technique: TemplateSafetyWarning[];
  rpe: TemplateSafetyWarning[];
};

/**
 * Reparte os avisos da API pelo campo que o `code` identifica, só quando esse campo está à vista no
 * formulário (`visible`); aviso de alternativa (`option_index`), sem campo ou com campo oculto fica no topo.
 * Invariante: top + technique + rpe = todos os avisos, sem perda nem repetição. Não filtra nem reclassifica.
 */
export function placeSafetyWarnings(
  warnings: readonly TemplateSafetyWarning[],
  visible: { technique: boolean; rpe: boolean },
): SafetyWarningPlacement {
  const out: SafetyWarningPlacement = { top: [], technique: [], rpe: [] };
  for (const w of warnings) {
    if (w.option_index == null && w.code === 'MODEL_TECHNIQUE_INVALID' && visible.technique) out.technique.push(w);
    else if (w.option_index == null && w.code === 'RPE_ABOVE_SAFE_CEILING' && visible.rpe) out.rpe.push(w);
    else out.top.push(w);
  }
  return out;
}
