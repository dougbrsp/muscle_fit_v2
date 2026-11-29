/**
 * Ajuste numérico por gesto vertical (Modo Treino, issue #366).
 *
 * Lógica pura de INTERAÇÃO: não conhece limites de RPE, reps nem passos de
 * carga. `min`, `max` e `step` vêm de quem chama (servidor ou espelho).
 */

/** Pixels de arrasto vertical que valem um passo. */
export const DRAG_PIXELS_PER_STEP = 24;
/** Deslocamento inicial ignorado, para um toque não virar ajuste. */
export const DRAG_DEAD_ZONE_PX = 8;

export interface StepBounds {
  step: number;
  min?: number | null;
  max?: number | null;
}

export interface DragAdjustInput extends StepBounds {
  /** Valor no início do gesto. */
  startValue: number;
  /** Deslocamento vertical acumulado; para cima = positivo. */
  deltaY: number;
  pixelsPerStep?: number;
  deadZonePx?: number;
}

function decimals(n: number): number {
  const s = String(n);
  const e = s.indexOf('e-');
  if (e >= 0) return Number(s.slice(e + 2));
  const dot = s.indexOf('.');
  return dot < 0 ? 0 : s.length - dot - 1;
}

export function clampToBounds(value: number, min?: number | null, max?: number | null): number {
  let v = value;
  if (min != null && v < min) v = min;
  if (max != null && v > max) v = max;
  return v;
}

/** `start + steps * step`, sem erro de ponto flutuante, limitado a [min, max]. */
export function offsetBySteps(start: number, steps: number, bounds: StepBounds): number {
  const places = Math.max(decimals(start), decimals(bounds.step));
  const raw = Number((start + steps * bounds.step).toFixed(places));
  return clampToBounds(raw, bounds.min, bounds.max);
}

/** Quantos passos inteiros um deslocamento representa, já descontada a zona morta. */
export function dragSteps(deltaY: number, pixelsPerStep = DRAG_PIXELS_PER_STEP, deadZonePx = DRAG_DEAD_ZONE_PX): number {
  const abs = Math.abs(deltaY);
  if (abs <= deadZonePx || pixelsPerStep <= 0) return 0;
  return Math.sign(deltaY) * Math.floor((abs - deadZonePx) / pixelsPerStep + 1);
}

/** Valor atual durante o gesto. */
export function dragAdjustValue(input: DragAdjustInput): number {
  const steps = dragSteps(input.deltaY, input.pixelsPerStep, input.deadZonePx);
  return offsetBySteps(input.startValue, steps, input);
}

/** Um passo para cima (+1) ou para baixo (-1), para os botões e o teclado. */
export function stepValue(value: number, direction: 1 | -1, bounds: StepBounds): number {
  return offsetBySteps(value, direction, bounds);
}
