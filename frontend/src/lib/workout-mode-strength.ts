// Plano por série do motor de força no Modo Treino (#508, entrega 4). Dono dos valores:
// `api/app/domain/strength` (a API entrega tipo, reps, RPE, descanso e carga prevista por
// série). Aqui NÃO há cálculo nem regra: só escolher qual série do plano é a atual, o que
// pré-preencher e como mapear para o payload da série. Rótulos vêm do espelho
// `strength_editor` (`strength-set-plan.ts`) e o vocabulário de tipos de `set-types.ts`.

import { SET_TYPE_OPTIONS, type SetRow, type StrengthCluster } from './strength-set-plan';
import { isPreparatorySetType } from './set-types';

/** Série do plano devolvida por `GET /workout-plans/{id}` (`exercises[i].series`). */
export type StrengthSeries = SetRow & {
  /** Vocabulário gravado em `exercise_sets.set_type`. */
  logged_set_type: string;
  /** Reps de pré-preenchimento, escolhidas pelo dono; ausente em fichas antigas (use `reps_max`). */
  reps_prefill?: number;
};

export type StrengthSetStatus = 'done' | 'current' | 'upcoming';

export type StrengthPrefill = {
  reps: number;
  /** `null` = o servidor não previu carga (sem e1RM): o usuário digita. */
  weightKg: number | null;
  rpe: number | null;
};

export function hasStrengthSeries(series: readonly StrengthSeries[] | null | undefined): series is StrengthSeries[] {
  return Array.isArray(series) && series.length > 0;
}

/** Rótulo do tipo da série (do espelho); sem rótulo cai no próprio código. */
export function strengthTypeLabel(type: string): string {
  return SET_TYPE_OPTIONS.find((option) => option.code === type)?.label ?? type;
}

/**
 * Série atual (0-based) = a posição PRONTA do servidor: `plan_index` do POST/PUT da série (mais
 * recente), senão `strength_current_index` do GET da sessão, senão 0 (nada registrado). `null` em
 * `planIndex` = plano concluído. Nenhuma contagem aqui. `skipped` = preparatórias puladas na tela
 * (não gravadas, então o servidor não as conta); `length` = plano concluído.
 */
export function strengthIndexFromServer(
  length: number,
  server: { planIndex?: number | null; currentIndex?: number | null },
  skipped = 0,
): number {
  const base = server.planIndex !== undefined ? (server.planIndex ?? length) : (server.currentIndex ?? 0);
  return Math.min(base + skipped, length);
}

/**
 * Posição pronta na resposta do POST/PUT da série: `strength_plan_index` (plano concluído) vira
 * `null` (= tamanho do plano); senão `next_set_load.plan_index`; `undefined` = a resposta não diz.
 */
export function strengthSavedPlanIndex(saved: {
  strength_plan_index?: number | null;
  next_set_load?: { plan_index?: number | null } | null;
}): number | null | undefined {
  return saved.strength_plan_index != null ? null : saved.next_set_load?.plan_index;
}

/**
 * Pulos locais de preparatória por exercício. Só zeram ao salvar série que NÃO é preparatória:
 * o servidor já alinha a posição ali; antes disso (inclusive base ainda carregando) o pulo vale.
 */
export function strengthSkipsAfterSave(
  skips: Readonly<Record<string, number>>,
  key: string,
  savedSetType?: string | null,
): Record<string, number> {
  if (isPreparatorySetType(savedSetType) || !(key in skips)) return skips as Record<string, number>;
  const { [key]: _dropped, ...rest } = skips;
  return rest;
}

/** Guia do cluster: "5 blocos de 1 rep, 20 s entre blocos" (só texto; os números vêm da série). */
export function strengthClusterGuide(cluster: StrengthCluster | null | undefined): string | null {
  if (!cluster) return null;
  const blocks = `${cluster.blocks} ${cluster.blocks === 1 ? 'bloco' : 'blocos'}`;
  const reps = `${cluster.reps_per_block} ${cluster.reps_per_block === 1 ? 'rep' : 'reps'}`;
  return `${blocks} de ${reps}, ${cluster.intra_rest_seconds} s entre blocos`;
}

export function strengthSetStatus(index: number, currentIndex: number): StrengthSetStatus {
  return index < currentIndex ? 'done' : index === currentIndex ? 'current' : 'upcoming';
}

/** "Série 2 de 4: Top set" (mesmo formato do `rule_text` do servidor). */
export function strengthSetLabel(series: readonly StrengthSeries[], index: number): string {
  return `Série ${index + 1} de ${series.length}: ${strengthTypeLabel(series[index].type)}`;
}

/** Carga a oferecer: a do servidor (`serverNextLoadKg`) > a prevista da série; senão `null`. */
export function strengthWeightKg(item: StrengthSeries, serverNextLoadKg?: number | null): number | null {
  return serverNextLoadKg ?? item.load_kg ?? null;
}

/**
 * Carga da série atual vinda do servidor: `next_set_load.load_kg` da série recém-salva >
 * `strength_next_load` do GET da sessão (após recarregar); `null` = usar a prevista do plano.
 */
export function strengthServerLoad(savedLoadKg?: number | null, sessionLoadKg?: number | null): number | null {
  return savedLoadKg ?? sessionLoadKg ?? null;
}

/** O plano de força vale salvo se o GET da sessão disser `false` (deload/sem plano); `undefined` = carregando. */
export function strengthPlanApplies(strengthPlanActive?: boolean | null): boolean {
  return strengthPlanActive !== false;
}

export function strengthPrefill(item: StrengthSeries, serverNextLoadKg?: number | null): StrengthPrefill {
  return { reps: item.reps_prefill ?? item.reps_max,weightKg: strengthWeightKg(item, serverNextLoadKg), rpe: item.rpe ?? null };
}

/** Campos extras do POST da série: tipo registrado do plano e a carga prevista pelo servidor. */
export function strengthSetPayload(
  item: StrengthSeries,
  serverNextLoadKg?: number | null,
): { set_type: string; planned_weight_kg?: number } {
  const planned = strengthWeightKg(item, serverNextLoadKg);
  return { set_type: item.logged_set_type, ...(planned != null ? { planned_weight_kg: planned } : {}) };
}
