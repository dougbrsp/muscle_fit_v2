// Rotação semanal das alternativas de uma posição (#356). Só LEITURA do espelho gerado
// (`alternative_rotation` em motor-constants.generated.json; dono: api/app/generation/alternative_rotation.py).
// Aqui não há regra: nada de módulo/ciclo, nem número de opções escrito à mão.
import motorConstants from '@/lib/motor-constants.generated.json';
import { normalizeMeasure } from '@/lib/set-measures';
import type {
  SlotItemAlternative,
  SlotItemOptionParams,
  WorkoutPlanTemplateSlotPayload,
} from '@/lib/workout-plan-templates-types';

type RotationMirror = {
  max_options: number;
  option_by_week: Record<string, number[]>;
  reason_labels: Record<string, string>;
};
const ROTATION: RotationMirror = motorConstants.alternative_rotation;

/** Máximo de opções por posição (a opção 1 mais as alternativas). */
export const MAX_ALTERNATIVE_OPTIONS: number = ROTATION.max_options;

/**
 * Opção (1-based) usada na semana `week` (1-based) por uma posição com `optionsCount` opções, lida da tabela do
 * espelho. Fora da tabela devolve 1: nunca se calcula a rotação aqui.
 */
export function optionForWeek(optionsCount: number, week: number): number {
  return ROTATION.option_by_week[String(optionsCount)]?.[week - 1] ?? 1;
}

type PayloadItem = WorkoutPlanTemplateSlotPayload['items'][number];

/** Nº de opções do item (1 + alternativas). */
export function itemOptionsCount(item: Pick<PayloadItem, 'alternatives'>): number {
  return 1 + (item.alternatives?.length ?? 0);
}

/** Maior nº de opções entre os itens: o seletor de semana vai de 1 até ele. */
export function maxOptionsInSlots(slots: readonly Pick<WorkoutPlanTemplateSlotPayload, 'items'>[]): number {
  return slots.reduce((max, slot) => slot.items.reduce((m, it) => Math.max(m, itemOptionsCount(it)), max), 1);
}

/**
 * Parâmetros que cada alternativa pode trazer além do par (#507). Espelho de `OPTION_PARAM_FIELDS` em
 * api/app/generation/alternative_rotation.py (dono); mesma lista e mesma ordem.
 */
export type OptionParamField = keyof SlotItemOptionParams;
export const OPTION_PARAM_FIELDS: readonly OptionParamField[] = motorConstants.alternative_rotation
  .option_param_fields as OptionParamField[];

type RotationItem = { mapping_id: number | null; equipment_id: number | null; alternatives?: SlotItemAlternative[] };

/** Parâmetros próprios preenchidos da opção `k` (0-based; a opção 1 é o item: `{}`). Espelho de `option_params`. */
export function optionParams(item: Pick<RotationItem, 'alternatives'>, k: number): SlotItemOptionParams {
  const entry = k >= 1 && k < MAX_ALTERNATIVE_OPTIONS ? item.alternatives?.[k - 1] : undefined;
  if (!entry) return {};
  return Object.fromEntries(OPTION_PARAM_FIELDS.flatMap((f) => (entry[f] != null ? [[f, entry[f]]] : [])));
}

/**
 * Item com o par e os parâmetros da opção `k` (0-based); a opção 1 é o próprio item. Espelho de `effective_item`
 * (dono: api/app/generation/alternative_rotation.py): troca de medida zera o alvo de duração e a janela herdados.
 * Mantém `alternatives` no resultado.
 */
export function effectiveItem<T extends RotationItem & { measure?: string | null }>(item: T, k: number): T {
  const entry = k >= 1 && k < MAX_ALTERNATIVE_OPTIONS ? item.alternatives?.[k - 1] : undefined;
  if (!entry) return item;
  const params = optionParams(item, k);
  const out: T & { duration_seconds_target?: number | null; time_window_seconds?: number | null } = {
    ...item,
    mapping_id: entry.mapping_id,
    equipment_id: entry.equipment_id,
    ...params,
  };
  if (params.measure != null && normalizeMeasure(params.measure) !== normalizeMeasure(item.measure)) {
    out.duration_seconds_target = null;
    out.time_window_seconds = params.time_window_seconds ?? null;
  }
  return out;
}

type ReorderItem = RotationItem & {
  measure?: string | null;
  duration_seconds_target?: number | null;
  time_window_seconds?: number | null;
} & SlotItemOptionParams;

/**
 * Reordena/remove opções preservando o item efetivo de cada exercício (#507). `order` = índices (0-based, na
 * numeração atual) das opções que ficam, na nova ordem. A nova opção 1 grava seus valores efetivos nas colunas do
 * item (campos de `OPTION_PARAM_FIELDS` e `duration_seconds_target`); cada outra opção recebe como parâmetros
 * próprios só o que difere do novo item (o resto herda). Sem parâmetros por opção, devolve só par e alternativas.
 * Devolve `null` quando o efetivo de algum exercício que permanece mudaria (valor nulo que a nova base preencheria,
 * duração por opção que não existe): a ação não é preservável e quem chama não a aplica.
 */
export function reorderOptionsPreservingEffective(
  item: ReorderItem,
  order: readonly number[],
): (Pick<ReorderItem, 'mapping_id' | 'equipment_id' | 'alternatives'> & Partial<ReorderItem>) | null {
  const eff = order.map((k) => effectiveItem(item, k));
  const [first, ...rest] = eff;
  const patch: Partial<ReorderItem> = { mapping_id: first.mapping_id, equipment_id: first.equipment_id };
  const anyParams = item.alternatives?.some((a) => OPTION_PARAM_FIELDS.some((f) => a[f] != null));
  if (anyParams) {
    for (const f of OPTION_PARAM_FIELDS) Object.assign(patch, { [f]: first[f] ?? null });
    patch.duration_seconds_target = first.duration_seconds_target ?? null;
  }
  const base = { ...first, ...patch };
  const alternatives = rest.map((e): SlotItemAlternative => {
    const alt: SlotItemAlternative = { mapping_id: e.mapping_id as number, equipment_id: e.equipment_id as number };
    if (!anyParams) return alt;
    const measureDiffers = normalizeMeasure(e.measure) !== normalizeMeasure(base.measure);
    for (const f of OPTION_PARAM_FIELDS) {
      const forced = f === 'time_window_seconds' && measureDiffers;
      if (f === 'measure' && measureDiffers) Object.assign(alt, { measure: normalizeMeasure(e.measure) });
      else if (e[f] != null && (forced || e[f] !== base[f])) Object.assign(alt, { [f]: e[f] });
    }
    return alt;
  });
  const result = { ...patch, mapping_id: first.mapping_id, equipment_id: first.equipment_id, alternatives };
  if (!anyParams) return result;
  const after = { ...item, ...result };
  const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
  const preserved = order.every((k, i) => {
    const before = effectiveItem(item, k);
    const now = effectiveItem(after, i);
    return [...OPTION_PARAM_FIELDS, 'duration_seconds_target' as const].every((f) =>
      f === 'measure' ? normalizeMeasure(before.measure) === normalizeMeasure(now.measure) : same(before[f], now[f]),
    );
  });
  return preserved ? result : null;
}

/** Alternativas com o parâmetro `field` da opção `k` (>= 1) trocado; `null`/`undefined` limpa (volta a herdar). */
export function setOptionParam<F extends OptionParamField>(
  alternatives: readonly SlotItemAlternative[] | undefined,
  k: number,
  field: F,
  value: SlotItemOptionParams[F],
): SlotItemAlternative[] {
  return (alternatives ?? []).map((alt, i) => {
    if (i !== k - 1) return alt;
    const next: SlotItemAlternative = { ...alt, [field]: value };
    if (value == null) delete next[field];
    return next;
  });
}

/**
 * Cópia do payload de `slotsToPayload` com o item de cada posição com alternativas trocado pela opção da semana
 * (par e parâmetros próprios, sem a chave `alternatives`). Itens sem alternativas ficam iguais. Só para PRÉVIAS;
 * o salvar usa o payload direto.
 */
export function slotsForRotationWeek(
  slots: readonly WorkoutPlanTemplateSlotPayload[],
  week: number,
): WorkoutPlanTemplateSlotPayload[] {
  return slots.map((slot) => ({
    ...slot,
    items: slot.items.map((item) => {
      if (!item.alternatives?.length) return item;
      const { alternatives, ...rest } = effectiveItem(item, optionForWeek(1 + item.alternatives.length, week) - 1);
      void alternatives;
      return rest;
    }),
  }));
}

/** Registro de `generation_audit.alternative_rotations[]` já lido para a tela. */
export type RotationAuditEntry = {
  chosenOption: number;
  optionsCount: number;
  rotationWeek: number | null;
  predictedOption: number | null;
  reason: string | null;
  /** Rótulo do espelho; motivo sem rótulo cai no próprio código. */
  reasonLabel: string | null;
  /** A opção escolhida difere da prevista pela rotação (a prevista não coube). */
  isFallback: boolean;
};

function asRecord(v: unknown): Record<string, unknown> | null {
  return v != null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}
const asInt = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) ? v : null);

/**
 * `mapping_id escolhido -> entrada`. Aceita o `generation_audit` na raiz, `{generation_audit}` ou
 * `{raw_payload:{generation_audit}}`. Tolera chave ausente e registro malformado (é ignorado). O casamento com a
 * linha da ficha é por `chosen.mapping_id`, não por `sequence`.
 */
export function rotationAuditByMapping(source: unknown): Map<number, RotationAuditEntry> {
  const out = new Map<number, RotationAuditEntry>();
  const root = asRecord(source);
  const audit = asRecord(asRecord(root?.raw_payload)?.generation_audit) ?? asRecord(root?.generation_audit) ?? root;
  const list = audit?.alternative_rotations;
  if (!Array.isArray(list)) return out;
  for (const raw of list) {
    const rec = asRecord(raw);
    const mappingId = asInt(asRecord(rec?.chosen)?.mapping_id);
    const chosenOption = asInt(rec?.chosen_option);
    const optionsCount = asInt(rec?.options_count);
    if (!rec || mappingId == null || chosenOption == null || optionsCount == null) continue;
    const predictedOption = asInt(rec.predicted_option);
    const reason = typeof rec.reason === 'string' ? rec.reason : null;
    out.set(mappingId, {
      chosenOption,
      optionsCount,
      rotationWeek: asInt(rec.rotation_week),
      predictedOption,
      reason,
      reasonLabel: reason == null ? null : (ROTATION.reason_labels[reason] ?? reason),
      isFallback: predictedOption != null && predictedOption !== chosenOption,
    });
  }
  return out;
}

/** Texto do selo ("Opção 2 de 3"), único para as telas. */
export function optionBadgeText(chosenOption: number, optionsCount: number): string {
  return `Opção ${chosenOption} de ${optionsCount}`;
}
