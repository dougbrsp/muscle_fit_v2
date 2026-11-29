'use client';

import { useRef, type KeyboardEvent, type PointerEvent } from 'react';
import {
  clampToBounds,
  dragAdjustValue,
  stepValue,
  DRAG_DEAD_ZONE_PX,
  DRAG_PIXELS_PER_STEP,
} from '@/lib/workout-mode-drag-adjust';
import styles from './DragNumberField.module.css';

export interface DragNumberFieldProps {
  value: number;
  onChange: (value: number) => void;
  /** Limites e passo vêm de quem chama (servidor/espelho); o campo não os conhece. */
  step: number;
  min?: number | null;
  max?: number | null;
  /** Rótulo visível e base dos nomes acessíveis (ex.: "Repetições"). */
  label: string;
  unit?: string;
  format?: (value: number) => string;
  disabled?: boolean;
  size?: 'md' | 'lg';
  pixelsPerStep?: number;
  deadZonePx?: number;
}

function defaultFormat(value: number): string {
  return value.toLocaleString('pt-BR', { maximumFractionDigits: 3, useGrouping: false });
}

interface DragState {
  pointerId: number | undefined;
  startY: number;
  startValue: number;
  last: number;
}

/**
 * Número grande ajustável por arrasto vertical, botões e teclado.
 * `role="spinbutton"`: valor numérico com incremento/decremento e limites opcionais (slider exige faixa).
 */
export function DragNumberField({
  value,
  onChange,
  step,
  min,
  max,
  label,
  unit,
  format = defaultFormat,
  disabled = false,
  size = 'lg',
  pixelsPerStep = DRAG_PIXELS_PER_STEP,
  deadZonePx = DRAG_DEAD_ZONE_PX,
}: DragNumberFieldProps) {
  const drag = useRef<DragState | null>(null);
  const bounds = { step, min, max };
  const text = format(value);
  const valueText = unit ? `${text} ${unit}` : text;

  const emit = (next: number) => {
    if (next !== value) onChange(next);
  };

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (disabled || (e.button != null && e.button > 0)) return;
    drag.current = { pointerId: e.pointerId, startY: e.clientY, startValue: value, last: value };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || disabled || d.pointerId !== e.pointerId) return;
    const next = dragAdjustValue({
      startValue: d.startValue,
      deltaY: d.startY - e.clientY,
      ...bounds,
      pixelsPerStep,
      deadZonePx,
    });
    if (next !== d.last) {
      d.last = next;
      onChange(next);
    }
  };

  const endDrag = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.pointerId !== e.pointerId) return;
    drag.current = null;
    if (e.currentTarget.hasPointerCapture?.(e.pointerId)) e.currentTarget.releasePointerCapture?.(e.pointerId);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    let next: number | null = null;
    if (e.key === 'ArrowUp') next = stepValue(value, 1, bounds);
    else if (e.key === 'ArrowDown') next = stepValue(value, -1, bounds);
    else if (e.key === 'Home' && min != null) next = min;
    else if (e.key === 'End' && max != null) next = max;
    if (next == null) return;
    e.preventDefault();
    emit(next);
  };

  const atMin = min != null && clampToBounds(value, min, max) <= min;
  const atMax = max != null && clampToBounds(value, min, max) >= max;

  return (
    <div className={`${styles.field} ${size === 'md' ? styles.md : styles.lg}`} data-disabled={disabled || undefined}>
      <button
        type="button"
        className={styles.stepButton}
        aria-label={`Diminuir ${label}`}
        disabled={disabled || atMin}
        onClick={() => emit(stepValue(value, -1, bounds))}
      >
        −
      </button>
      <div
        className={styles.drag}
        role="spinbutton"
        tabIndex={disabled ? -1 : 0}
        aria-label={label}
        aria-valuenow={value}
        aria-valuemin={min ?? undefined}
        aria-valuemax={max ?? undefined}
        aria-valuetext={valueText}
        aria-disabled={disabled || undefined}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onKeyDown={onKeyDown}
      >
        <span className={styles.label}>{label}</span>
        <span className={styles.value}>
          {text}
          {unit ? <span className={styles.unit}> {unit}</span> : null}
        </span>
      </div>
      <button
        type="button"
        className={styles.stepButton}
        aria-label={`Aumentar ${label}`}
        disabled={disabled || atMax}
        onClick={() => emit(stepValue(value, 1, bounds))}
      >
        +
      </button>
    </div>
  );
}
