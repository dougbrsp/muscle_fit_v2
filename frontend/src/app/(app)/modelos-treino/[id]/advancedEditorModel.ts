// Lógica pura da edição avançada do exercício (#499, Fase 2 da #494). Só lê e formata campos que já
// existem no item; o tempo vem do dono (`estimateSlotTime`). Nenhuma regra, limiar ou número de domínio novo.
import { OPTION_PARAM_FIELDS, effectiveItem, optionParams, type OptionParamField } from '@/lib/alternative-rotation';
import { MEASURE_VALUES, normalizeMeasure } from '@/lib/set-measures';
import { formatRpe } from '@/lib/workout-mode-previous-session';
import { fitRpeTargets } from '@/lib/workout-plan-template-form';
import { estimateSlotTime, formatRestSeconds, type SlotTimeEstimate } from '@/lib/template-time-estimate';
import { prepBlockTargetSets } from '@/lib/workout-mode-advanced-counters';
import type { ItemState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';
import { optionParamPatch } from './ItemAlternatives';
import { formLayout, prescriptionLine } from './itemEditFormModel';
import { plannedOptionForWeek, prescriptionSummary, resolutionState } from './weekOverviewModel';

type VolumeMode = 'equipment_series' | 'percent_budget';
type TechniqueLabel = (code: string) => string | null;

/** Blocos com liga/desliga. */
export type AdvancedBlock = 'warmup' | 'feeler' | 'technique';

/**
 * Só exercício de equipamento (modo `equipment_series`) abre a vista: cardio e `percent_budget` não têm
 * aquecimento, ajuste nem técnica no formulário de hoje.
 */
export function canOpenAdvanced(volumeMode: VolumeMode, item: Pick<ItemState, 'item_kind' | 'measure'>): boolean {
  return formLayout(volumeMode, item).kind === 'equipment';
}

/** Blocos 1, 2 e 4 só com medida por reps (mesma regra da seção "Aquecimento e técnicas" do painel). */
export function hasPrepAndTechnique(volumeMode: VolumeMode, item: Pick<ItemState, 'item_kind' | 'measure'>): boolean {
  return formLayout(volumeMode, item).sections.includes('techniques');
}

/** Aquecimento/ajuste: ligado se o alvo do aluno (dono: `prepBlockTargetSets`, Modo Treino) for maior que 0. */
export function blockOn(item: ItemState, block: AdvancedBlock): boolean {
  if (block === 'technique') return item.advanced_technique != null;
  return prepBlockTargetSets(item, block) > 0;
}

/**
 * Fecha o bloco aberto quando os campos (séries, reps, descanso) mudam por fora (ex.: Desfazer) e ficam todos
 * nulos; mudança do próprio editor (`ownChange`) ou sem alteração não fecha.
 */
export function shouldClosePrepOnExternalChange(
  prev: readonly (number | null | undefined)[],
  next: readonly (number | null | undefined)[],
  ownChange: boolean,
): boolean {
  const changed = next.some((v, i) => v !== prev[i]);
  return changed && !ownChange && next.every((v) => v == null);
}

/**
 * Bloco de aquecimento/ajuste aberto na tela (`open`, estado de UI) que ainda não vale para o aluno (sem reps).
 */
export function blockIncomplete(item: ItemState, block: 'warmup' | 'feeler', open = false): boolean {
  return open && !blockOn(item, block);
}

/**
 * Limpar as reps de um bloco ligado tira o bloco do aluno (o critério do dono são as reps): a tela mantém o
 * bloco aberto, incompleto. Patch sem as reps, ou bloco já desligado: false. Limpar a contagem só grava `null`.
 */
export function clearsBlock(item: ItemState, block: 'warmup' | 'feeler', patch: Partial<ItemState>): boolean {
  const key = block === 'warmup' ? 'warmup_reps' : 'feeler_set_reps';
  return key in patch && patch[key] == null && blockOn(item, block);
}

/** Valores guardados na sessão ao desligar um bloco, para religar com eles. */
export type BlockMemory = Partial<ItemState>;

/**
 * Liga/desliga. Desligar: aquecimento/ajuste zeram séries, reps e descanso (`null`) e a técnica
 * fica nula com aplicações e pausa; o valor anterior vai para `remember`. Ligar: restaura o guardado; sem nada
 * guardado devolve patch vazio (a tela só abre o bloco, que passa a valer quando as reps forem preenchidas).
 */
export function blockTogglePatch(
  item: ItemState,
  block: AdvancedBlock,
  on: boolean,
  remembered?: BlockMemory,
): { patch: Partial<ItemState>; remember?: BlockMemory } {
  if (block === 'technique') {
    if (on) return { patch: remembered ?? {} };
    return {
      patch: { advanced_technique: null, advanced_technique_applications: null, advanced_technique_duration_seconds: null },
      remember: item.advanced_technique
        ? {
            advanced_technique: item.advanced_technique,
            advanced_technique_applications: item.advanced_technique_applications,
            advanced_technique_duration_seconds: item.advanced_technique_duration_seconds,
          }
        : remembered,
    };
  }
  // O Modo Treino liga o bloco pelas reps: desligar zera contagem, reps e descanso; religar restaura os três.
  const keys = (block === 'warmup'
    ? ['warmup_sets_count', 'warmup_reps', 'warmup_rest_seconds']
    : ['feeler_set_sets_count', 'feeler_set_reps', 'feeler_set_rest_seconds']) as Array<keyof ItemState>;
  if (on) {
    return { patch: Object.fromEntries(keys.filter((k) => remembered?.[k] != null).map((k) => [k, remembered![k]])) };
  }
  return {
    patch: Object.fromEntries(keys.map((k) => [k, null])),
    // Bloco aberto e incompleto (sem reps) também guarda o que foi digitado.
    remember: keys.some((k) => item[k] != null) ? Object.fromEntries(keys.map((k) => [k, item[k]])) : remembered,
  };
}

/** Aviso ao lado do campo Reps de um bloco incompleto. */
export const INCOMPLETE_BLOCK_NOTICE: Record<'warmup' | 'feeler', string> = {
  warmup: 'Sem reps, o aquecimento não aparece no Modo Treino do aluno.',
  feeler: 'Sem reps, as séries de ajuste não aparecem no Modo Treino do aluno.',
};

/** "Aquec. 3 • Ajuste 2 • Válidas 4 • Drop set"; cardio e grupo muscular: o resumo da Semana. */
export function exerciseSummary(item: ItemState, techniqueLabel: TechniqueLabel, week?: number): string {
  if (week != null) item = plannedOptionForWeek(item, week).item; // #507: séries da opção da semana
  if (item.item_kind === 'cardio') return prescriptionSummary(item) ?? 'Prescrição não definida';
  const parts: string[] = [];
  if (blockOn(item, 'warmup')) parts.push(`Aquec. ${prepBlockTargetSets(item, 'warmup')}`);
  if (blockOn(item, 'feeler')) parts.push(`Ajuste ${prepBlockTargetSets(item, 'feeler')}`);
  parts.push(`Válidas ${item.sets_count ?? '—'}`);
  parts.push(item.advanced_technique ? (techniqueLabel(item.advanced_technique) ?? item.advanced_technique) : 'Sem técnica');
  return parts.join(' • ');
}

export type ExerciseBadge = { key: AdvancedBlock; label: string };

/** Selos AQUEC., AJUSTE e da técnica, na ordem dos blocos. */
export function exerciseBadges(item: ItemState, techniqueLabel: TechniqueLabel): ExerciseBadge[] {
  const out: ExerciseBadge[] = [];
  if (blockOn(item, 'warmup')) out.push({ key: 'warmup', label: 'Aquec.' });
  if (blockOn(item, 'feeler')) out.push({ key: 'feeler', label: 'Ajuste' });
  if (item.advanced_technique) {
    out.push({ key: 'technique', label: techniqueLabel(item.advanced_technique) ?? item.advanced_technique });
  }
  return out;
}

/** Tempo do exercício: o dono do tempo de treino com só este item. */
export function exerciseTime(item: ItemState, week?: number): SlotTimeEstimate {
  return estimateSlotTime([week == null ? item : plannedOptionForWeek(item, week).item]);
}

/** Título do exercício igual ao da Lista da Semana (opção planejada na semana de prévia). */
export function exerciseTitle(
  item: ItemState,
  week: number,
  exerciseName: (pair: SlotItemAlternative) => string | undefined,
  groupName: string | undefined,
): string {
  const state = resolutionState(item);
  const planned = plannedOptionForWeek(item, week);
  if (state === 'cardio') return 'Cardio';
  if (state === 'resolved' && planned.pair) return exerciseName(planned.pair) || `Exercício #${planned.pair.mapping_id}`;
  if (state === 'sheet_resolves') return groupName || 'Grupo não identificado';
  return 'Exercício não escolhido';
}

export type ExecutionLine = { key: 'warmup' | 'feeler' | 'work' | 'technique'; title: string; detail: string; seconds: number };

function prepDetail(sets: number, reps: number | null, rest: number | null): string {
  const parts = [`${sets} × ${reps ?? '—'} reps`];
  if (rest != null) parts.push(`descanso ${formatRestSeconds(rest)}`);
  return parts.join(' · ');
}

/** Resumo "como o aluno executa": valores prescritos por bloco, com o tempo de cada bloco do dono. */
export function executionLines(
  item: ItemState,
  withPrep: boolean,
  techniqueLabel: TechniqueLabel,
  time: SlotTimeEstimate = exerciseTime(item),
): ExecutionLine[] {
  const b = time.breakdown;
  const work: ExecutionLine = {
    key: 'work',
    title: 'Séries válidas',
    detail: prescriptionLine(item) ?? 'Prescrição não definida',
    seconds: b.work,
  };
  if (!withPrep) return [work];
  const technique: string[] = [];
  if (item.advanced_technique) {
    technique.push(techniqueLabel(item.advanced_technique) ?? item.advanced_technique);
    if (item.advanced_technique_applications != null) technique.push(`${item.advanced_technique_applications} aplicações`);
    if (item.advanced_technique_duration_seconds != null) {
      technique.push(`pausa ${formatRestSeconds(item.advanced_technique_duration_seconds)}`);
    }
  } else technique.push('Sem técnica');
  if (item.peak_contraction_seconds != null) technique.push(`pico de contração ${item.peak_contraction_seconds}s`);
  return [
    {
      key: 'warmup',
      title: 'Aquecimento',
      detail: blockOn(item, 'warmup')
        ? prepDetail(prepBlockTargetSets(item, 'warmup'), item.warmup_reps, item.warmup_rest_seconds)
        : 'Sem aquecimento',
      seconds: b.warmup,
    },
    {
      key: 'feeler',
      title: 'Séries de ajuste',
      detail: blockOn(item, 'feeler')
        ? prepDetail(prepBlockTargetSets(item, 'feeler'), item.feeler_set_reps, item.feeler_set_rest_seconds)
        : 'Sem séries de ajuste',
      seconds: b.feeler,
    },
    work,
    { key: 'technique', title: 'Técnica', detail: technique.join(' · '), seconds: b.technique },
  ];
}

/**
 * Item como a semana de uma opção 2 ou 3 o prescreve (#507): `effectiveItem` e, quando a opção tem RPE próprio
 * (texto), com a lista por série lida do texto, para o campo e o resumo mostrarem o RPE da opção.
 */
export function advancedOptionView(item: ItemState, option: number): ItemState {
  const view = effectiveItem(item, option - 1);
  const own = optionParams(item, option - 1).rpe_target;
  // Igual ao item só com texto (`storedRpeTextOnly`): texto literal, sem lista, para "9-10" não virar rampa.
  return own != null ? { ...view, rpe_target: own, rpe_targets_by_set: [], rpe_edited: false } : view;
}

/**
 * Roteia o patch de um campo da edição avançada (#507). Opção 1 (ou `option` < 2): o patch vale para o item.
 * Opção 2 ou 3 (1-based): séries, RPE, descanso, medida e janela vão para os parâmetros da opção (vazio volta a
 * herdar); o RPE por série vira o mesmo texto que o item grava (`rpe_target`). O resto (reps, blocos, técnica...)
 * segue para o item. Troca de medida só mexe na opção; "Tempo" não existe por opção, então é ignorada quando o
 * item não é por tempo (devolve `{}`).
 */
export function routeAdvancedPatch(item: ItemState, option: number, patch: Partial<ItemState>): Partial<ItemState> {
  if (option < 2) return patch;
  const own: Partial<Record<OptionParamField, number | string | null>> = {};
  const rest: Partial<ItemState> = { ...patch };
  if ('measure' in patch) {
    // Descarte das chaves irmãs é intencional: trocar a medida só mexe na medida e na janela da opção.
    const kind = normalizeMeasure(patch.measure);
    if (kind === MEASURE_VALUES.duration && normalizeMeasure(item.measure) !== MEASURE_VALUES.duration) return {};
    own.measure = kind;
    own.time_window_seconds = patch.time_window_seconds ?? null;
    return optionPatch(item, option, own);
  }
  for (const f of OPTION_PARAM_FIELDS) {
    if (f in patch) {
      own[f] = patch[f] as number | string | null;
      delete rest[f];
    }
  }
  if (patch.rpe_targets_by_set) {
    const sets = effectiveItem(item, option - 1).sets_count;
    const list = fitRpeTargets(patch.rpe_targets_by_set, sets)
      .map((v) => formatRpe(v))
      .filter((v): v is string => v != null);
    own.rpe_target = list.length === 0 ? null : list.every((v) => v === list[0]) ? list[0] : list.join(' / ');
    delete rest.rpe_targets_by_set;
    delete rest.rpe_edited;
  }
  return { ...rest, ...optionPatch(item, option, own) };
}

function optionPatch(
  item: ItemState,
  option: number,
  own: Partial<Record<OptionParamField, number | string | null>>,
): Pick<ItemState, 'alternatives'> | Record<string, never> {
  let cur: Pick<ItemState, 'alternatives' | 'measure'> = item;
  for (const [f, v] of Object.entries(own) as [OptionParamField, number | string | null][]) {
    cur = { ...cur, ...optionParamPatch(cur, option, f, v) };
  }
  return Object.keys(own).length > 0 ? { alternatives: cur.alternatives } : {};
}
