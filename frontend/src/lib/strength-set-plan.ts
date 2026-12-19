// Editor do plano por série do motor de força (#508, entrega 3). Dono do formato:
// `api/app/domain/strength/set_plan.py`; vocabulário, limites e estruturas vêm do bloco
// `strength_editor` de `motor-constants.generated.json` (gerado do backend). Aqui só há
// edição de linhas: nenhum número, tipo ou código de motor é escrito à mão.

import motorConstants from './motor-constants.generated.json';
import type { WorkoutPlanTemplateSetPlanEntry } from './workout-plan-templates-types';

const BLOCK = motorConstants.strength_editor;

/** Cluster da série (#508 E6): blocos com descanso curto entre eles. O total de reps é do dono. */
export type StrengthCluster = { blocks: number; reps_per_block: number; intra_rest_seconds: number };
/** Série do plano com o cluster opcional; `reps_min`/`reps_max` chegam do backend com o total. */
export type SetRow = WorkoutPlanTemplateSetPlanEntry & { cluster?: StrengthCluster | null };

export type Option = { code: string; label: string };
export const ENGINE_OPTIONS: readonly Option[] = BLOCK.engines;
export const SET_TYPE_OPTIONS: readonly Option[] = BLOCK.set_types;
export const LOAD_BASIS_OPTIONS: readonly Option[] = BLOCK.load_bases;
export const STRENGTH_LIMITS = BLOCK.limits;
export const STRENGTH_STRUCTURES: readonly (Option & { sets: readonly SetRow[] })[] = BLOCK.structures;

export const STRENGTH_ENGINE_CODE: string = BLOCK.strength_engine;
export const WARMUP_TYPE_CODE: string = BLOCK.warmup_type;

export function isStrengthEngine(engine: string | null | undefined): boolean {
  return engine === STRENGTH_ENGINE_CODE;
}

const clone = (row: SetRow): SetRow => ({ ...row });

/** Linhas de uma estrutura do catálogo (cópia; a tabela pode editar sem tocar o catálogo). */
export function structureRows(code: string): SetRow[] {
  return (STRENGTH_STRUCTURES.find((s) => s.code === code)?.sets ?? []).map(clone);
}

/** Acrescenta uma série nova (modelo do dono) até o teto; no teto devolve as mesmas linhas. */
export function addSet(rows: readonly SetRow[]): SetRow[] {
  if (rows.length >= STRENGTH_LIMITS.max_sets) return [...rows];
  return [...rows, clone(BLOCK.new_set_template)];
}

/** Acrescenta um aquecimento no início (modelo do dono). */
export function addWarmup(rows: readonly SetRow[]): SetRow[] {
  if (rows.length >= STRENGTH_LIMITS.max_sets) return [...rows];
  return [clone(BLOCK.warmup_template), ...rows];
}

export function removeSet(rows: readonly SetRow[], index: number): SetRow[] {
  return rows.filter((_, i) => i !== index);
}

/** Move a série `index` uma posição (-1 sobe, +1 desce); fora do intervalo não muda. */
export function moveSet(rows: readonly SetRow[], index: number, delta: -1 | 1): SetRow[] {
  const to = index + delta;
  if (to < 0 || to >= rows.length) return [...rows];
  const next = [...rows];
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}

/** Carga em kg (absoluta) ou em % com base. Linha sem carga nenhuma conta como kg ainda vazio. */
export function loadMode(row: SetRow): 'kg' | 'pct' {
  return row.load_kg != null || (row.load_pct == null && row.load_basis == null) ? 'kg' : 'pct';
}

/** Alterna % ↔ kg: nunca os dois; o valor novo nasce vazio (kg) ou da estrutura semente (%). */
export function toggleLoadMode(row: SetRow): SetRow {
  const { load_kg: _kg, load_pct: _pct, load_basis: _basis, ...rest } = row;
  if (loadMode(row) === 'pct') return { ...rest, load_kg: null };
  const basis = BLOCK.new_set_template.load_basis;
  return { ...rest, load_pct: (BLOCK.default_load_pct_by_basis as Record<string, number>)[basis], load_basis: basis };
}

/** Série pronta para o envio: sem campos vazios e com uma só forma de carga. */
export function cleanRow(row: SetRow): SetRow {
  const out: SetRow = { type: row.type, reps_min: row.reps_min, reps_max: row.reps_max };
  if (row.load_kg != null) out.load_kg = row.load_kg;
  else {
    if (row.load_pct != null) out.load_pct = row.load_pct;
    if (row.load_basis) out.load_basis = row.load_basis;
  }
  if (row.rpe != null) out.rpe = row.rpe;
  if (row.rest_seconds != null) out.rest_seconds = row.rest_seconds;
  if (row.tempo?.trim()) out.tempo = row.tempo.trim();
  if (row.note?.trim()) out.note = row.note.trim();
  if (row.cluster) {
    // Com cluster as reps são o total que o dono calcula: o cliente omite as reps.
    const { blocks, reps_per_block, intra_rest_seconds } = row.cluster;
    const { reps_min: _min, reps_max: _max, ...rest } = out;
    return { ...rest, cluster: { blocks, reps_per_block, intra_rest_seconds } } as SetRow;
  }
  return out;
}

/** Liga o cluster com o modelo do dono, ou desliga (a chave sai). */
export function toggleCluster(row: SetRow): SetRow {
  const { cluster, ...rest } = row;
  return cluster ? rest : { ...rest, cluster: { ...BLOCK.cluster_template } };
}

/** Texto "blocos × reps" do cluster, sem calcular o total (o total vem do backend). */
export function clusterShape(cluster: StrengthCluster): string {
  return `${cluster.blocks ?? '—'} × ${cluster.reps_per_block ?? '—'}`;
}

/** Plano para o payload: null quando vazio (a chave não vai). */
export function setPlanPayload(rows: readonly SetRow[] | null | undefined): SetRow[] | null {
  return rows && rows.length > 0 ? rows.map(cleanRow) : null;
}

/** Troca de Força para Padrão: tira o `set_plan` de todos os itens (preserva o resto). */
export function withoutSetPlans<T extends { items: { set_plan: SetRow[] | null }[] }>(slots: readonly T[]): T[] {
  return slots.map((s) => ({ ...s, items: s.items.map((it) => ({ ...it, set_plan: null })) }));
}

export function hasAnySetPlan(slots: readonly { items: { set_plan: SetRow[] | null }[] }[]): boolean {
  return slots.some((s) => s.items.some((it) => (it.set_plan?.length ?? 0) > 0));
}
