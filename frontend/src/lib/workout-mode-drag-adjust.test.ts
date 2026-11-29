import { describe, expect, it } from 'vitest';
import {
  DRAG_DEAD_ZONE_PX as DZ,
  DRAG_PIXELS_PER_STEP as PX,
  dragAdjustValue,
  dragSteps,
  stepValue,
} from './workout-mode-drag-adjust';

// Limites e passos aqui são dados de teste, não regra de motor.
const base = { startValue: 10, step: 1, min: 0, max: 20 };

describe('dragAdjustValue', () => {
  it('zona morta: toque curto não muda o valor', () => {
    expect(dragAdjustValue({ ...base, deltaY: 0 })).toBe(10);
    expect(dragAdjustValue({ ...base, deltaY: DZ })).toBe(10);
    expect(dragAdjustValue({ ...base, deltaY: -DZ })).toBe(10);
  });

  it('subir incrementa e descer decrementa', () => {
    expect(dragAdjustValue({ ...base, deltaY: DZ + 1 })).toBe(11);
    expect(dragAdjustValue({ ...base, deltaY: DZ + PX })).toBe(12);
    expect(dragAdjustValue({ ...base, deltaY: -(DZ + 1) })).toBe(9);
    expect(dragAdjustValue({ ...base, deltaY: -(DZ + PX * 2) })).toBe(7);
  });

  it('deslocamento grande fica nos limites', () => {
    expect(dragAdjustValue({ ...base, deltaY: 100_000 })).toBe(20);
    expect(dragAdjustValue({ ...base, deltaY: -100_000 })).toBe(0);
  });

  it('passo decimal 0,5 e 2,5 sem erro de ponto flutuante', () => {
    const half = { startValue: 7.5, step: 0.5, min: 1, max: 10 };
    expect(dragAdjustValue({ ...half, deltaY: DZ + PX * 2 })).toBe(9);
    expect(dragAdjustValue({ ...half, deltaY: -(DZ + 1) })).toBe(7);
    const plate = { startValue: 0.1, step: 2.5 };
    expect(dragAdjustValue({ ...plate, deltaY: DZ + PX * 2 })).toBe(7.6);
    expect(stepValue(0.1, 1, { step: 0.2 })).toBe(0.3);
  });

  it('min/max ausentes não limitam', () => {
    expect(dragAdjustValue({ startValue: 0, step: 1, deltaY: -(DZ + PX * 4) })).toBe(-5);
    expect(dragAdjustValue({ startValue: 0, step: 1, min: null, max: null, deltaY: DZ + PX * 99 })).toBe(100);
  });

  it('sensibilidade sobrescrevível', () => {
    expect(dragSteps(10, 5, 0)).toBe(3);
    expect(dragAdjustValue({ ...base, deltaY: 3, deadZonePx: 0, pixelsPerStep: 100 })).toBe(11);
  });
});

describe('stepValue', () => {
  it('incrementa e decrementa um passo dentro dos limites', () => {
    expect(stepValue(10, 1, { step: 2.5, min: 0, max: 20 })).toBe(12.5);
    expect(stepValue(20, 1, { step: 2.5, min: 0, max: 20 })).toBe(20);
    expect(stepValue(0, -1, { step: 2.5, min: 0, max: 20 })).toBe(0);
    expect(stepValue(1, -1, { step: 2.5, min: 0 })).toBe(0);
  });
});
