// Lógica pura da edição avançada do exercício (#499, Fase 2 da #494). Só lê e formata campos que já
// existem no item; o tempo vem do dono (`estimateSlotTime`). Nenhuma regra, limiar ou número de domínio novo.
import { estimateSlotTime, formatRestSeconds, type SlotTimeEstimate } from '@/lib/template-time-estimate';
import type { ItemState } from '@/lib/workout-plan-template-form';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';
import { formLayout, ITEM_INPUT_LIMITS, prescriptionLine } from './itemEditFormModel';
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

export function blockOn(item: ItemState, block: AdvancedBlock): boolean {
  if (block === 'warmup') return (item.warmup_sets_count ?? 0) > 0;
  if (block === 'feeler') return (item.feeler_set_sets_count ?? 0) > 0;
  return item.advanced_technique != null;
}

/**
 * Bloco de aquecimento/ajuste ligado sem reps: o Modo Treino só o mostra com reps, então não vale para o aluno.
 */
export function blockIncomplete(item: ItemState, block: 'warmup' | 'feeler'): boolean {
  const reps = block === 'warmup' ? item.warmup_reps : item.feeler_set_reps;
  return blockOn(item, block) && reps == null;
}

/**
 * Limpar o campo de séries de aquecimento/ajuste com o bloco ligado equivale a desligar o bloco (a tela
 * chama `blockTogglePatch` e guarda o valor para religar). Patch sem o campo, ou bloco já desligado: false.
 */
export function clearsBlock(item: ItemState, block: 'warmup' | 'feeler', patch: Partial<ItemState>): boolean {
  const key = block === 'warmup' ? 'warmup_sets_count' : 'feeler_set_sets_count';
  return key in patch && patch[key] == null && blockOn(item, block);
}

/** Valores guardados na sessão ao desligar um bloco, para religar com eles. */
export type BlockMemory = Partial<ItemState>;

/**
 * Liga/desliga. Desligar: aquecimento/ajuste zeram séries, reps e descanso (`null`) e a técnica
 * fica nula com aplicações e pausa; o valor anterior vai para `remember`. Ligar: restaura o guardado ou,
 * sem nada guardado, 1 série (o mínimo do campo); técnica sem nada guardado devolve patch vazio (a tela só
 * abre a escolha).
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
  const countKey = keys[0];
  if (on) {
    const restored = Object.fromEntries(keys.filter((k) => remembered?.[k] != null).map((k) => [k, remembered![k]]));
    return { patch: { ...restored, [countKey]: remembered?.[countKey] ?? ITEM_INPUT_LIMITS.prepSets.min } };
  }
  return {
    patch: Object.fromEntries(keys.map((k) => [k, null])),
    remember: item[countKey] ? Object.fromEntries(keys.map((k) => [k, item[k]])) : remembered,
  };
}

/** Aviso ao lado do campo Reps de um bloco incompleto. */
export const INCOMPLETE_BLOCK_NOTICE: Record<'warmup' | 'feeler', string> = {
  warmup: 'Sem reps, o aquecimento não aparece no Modo Treino do aluno.',
  feeler: 'Sem reps, as séries de ajuste não aparecem no Modo Treino do aluno.',
};

/** "Aquec. 3 • Ajuste 2 • Válidas 4 • Drop set"; cardio e grupo muscular: o resumo da Semana. */
export function exerciseSummary(item: ItemState, techniqueLabel: TechniqueLabel): string {
  if (item.item_kind === 'cardio') return prescriptionSummary(item) ?? 'Prescrição não definida';
  const parts: string[] = [];
  if (blockOn(item, 'warmup')) parts.push(`Aquec. ${item.warmup_sets_count}${blockIncomplete(item, 'warmup') ? ' (sem reps)' : ''}`);
  if (blockOn(item, 'feeler')) parts.push(`Ajuste ${item.feeler_set_sets_count}${blockIncomplete(item, 'feeler') ? ' (sem reps)' : ''}`);
  parts.push(`Válidas ${item.sets_count ?? '—'}`);
  parts.push(item.advanced_technique ? (techniqueLabel(item.advanced_technique) ?? item.advanced_technique) : 'Sem técnica');
  return parts.join(' • ');
}

export type ExerciseBadge = { key: AdvancedBlock; label: string };

/** Selos AQUEC., AJUSTE e da técnica, na ordem dos blocos. */
export function exerciseBadges(item: ItemState, techniqueLabel: TechniqueLabel): ExerciseBadge[] {
  const out: ExerciseBadge[] = [];
  if (blockOn(item, 'warmup')) out.push({ key: 'warmup', label: blockIncomplete(item, 'warmup') ? 'Aquec. sem reps' : 'Aquec.' });
  if (blockOn(item, 'feeler')) out.push({ key: 'feeler', label: blockIncomplete(item, 'feeler') ? 'Ajuste sem reps' : 'Ajuste' });
  if (item.advanced_technique) {
    out.push({ key: 'technique', label: techniqueLabel(item.advanced_technique) ?? item.advanced_technique });
  }
  return out;
}

/** Tempo do exercício: o dono do tempo de treino com só este item. */
export function exerciseTime(item: ItemState): SlotTimeEstimate {
  return estimateSlotTime([item]);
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

function prepDetail(sets: number | null, reps: number | null, rest: number | null): string {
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
        ? prepDetail(item.warmup_sets_count, item.warmup_reps, item.warmup_rest_seconds)
        : 'Sem aquecimento',
      seconds: b.warmup,
    },
    {
      key: 'feeler',
      title: 'Séries de ajuste',
      detail: blockOn(item, 'feeler')
        ? prepDetail(item.feeler_set_sets_count, item.feeler_set_reps, item.feeler_set_rest_seconds)
        : 'Sem séries de ajuste',
      seconds: b.feeler,
    },
    work,
    { key: 'technique', title: 'Técnica', detail: technique.join(' · '), seconds: b.technique },
  ];
}
