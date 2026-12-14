import motorConstants from './motor-constants.generated.json';
import { describe, expect, it } from 'vitest';
import {
  STRENGTH_ENGINE_CODE,
  WARMUP_TYPE_CODE,
  STRENGTH_LIMITS,
  STRENGTH_STRUCTURES,
  addSet,
  addWarmup,
  hasAnySetPlan,
  isStrengthEngine,
  loadMode,
  moveSet,
  removeSet,
  setPlanPayload,
  structureRows,
  toggleLoadMode,
  withoutSetPlans,
} from './strength-set-plan';

describe('strength-set-plan', () => {
  it('estrutura vira linhas copiadas do catálogo', () => {
    for (const s of STRENGTH_STRUCTURES) {
      const rows = structureRows(s.code);
      expect(rows).toEqual(s.sets);
      rows[0].reps_min = 99;
      expect(s.sets[0].reps_min).not.toBe(99);
    }
    expect(structureRows('inexistente')).toEqual([]);
  });

  it('só o motor de força é reconhecido', () => {
    expect(isStrengthEngine(STRENGTH_ENGINE_CODE)).toBe(true);
    expect(isStrengthEngine(null)).toBe(false);
    expect(isStrengthEngine('outro')).toBe(false);
  });

  it('adiciona, remove e reordena respeitando o teto', () => {
    let rows = structureRows(STRENGTH_STRUCTURES[0].code);
    const n = rows.length;
    expect(addSet(rows)).toHaveLength(n + 1);
    expect(removeSet(rows, 0)).toHaveLength(n - 1);
    expect(moveSet(rows, 0, -1)).toEqual(rows);
    const moved = moveSet(structureRows(STRENGTH_STRUCTURES[1].code), 0, 1);
    expect(moved[1].type).toBe(STRENGTH_STRUCTURES[1].sets[0].type);
    while (rows.length < STRENGTH_LIMITS.max_sets) rows = addSet(rows);
    expect(addSet(rows)).toHaveLength(STRENGTH_LIMITS.max_sets);
    expect(addWarmup(rows)).toHaveLength(STRENGTH_LIMITS.max_sets);
  });

  it('aquecimento e série nova vêm dos modelos do dono, sem copiar vizinhas', () => {
    const base = structureRows(STRENGTH_STRUCTURES[1].code);
    const w = addWarmup(base);
    expect(w[0].type).toBe(WARMUP_TYPE_CODE);
    expect(w[0]).toEqual(motorConstants.strength_editor.warmup_template);
    expect(w).toHaveLength(base.length + 1);
    expect(addSet(base)[base.length]).toEqual(motorConstants.strength_editor.new_set_template);
  });

  it('alterna % e kg sem nunca ter os dois', () => {
    const pct = structureRows(STRENGTH_STRUCTURES[0].code)[0];
    expect(loadMode(pct)).toBe('pct');
    const kg = toggleLoadMode(pct);
    expect(loadMode(kg)).toBe('kg');
    expect(kg.load_pct).toBeUndefined();
    expect(kg.load_basis).toBeUndefined();
    const back = toggleLoadMode({ ...kg, load_kg: 100 });
    expect(back.load_kg).toBeUndefined();
    expect(back.load_pct).not.toBeNull();
    expect(back.load_basis).toBeTruthy();
    const d = motorConstants.strength_editor.default_load_pct_by_basis as Record<string, number>;
    expect(back.load_pct).toBe(d[back.load_basis as string]);
  });

  it('payload limpa vazios, mantém uma só carga e vira null sem séries', () => {
    expect(setPlanPayload([])).toBeNull();
    expect(setPlanPayload(null)).toBeNull();
    const [row] = setPlanPayload([
      { type: 't', load_kg: 80, load_pct: 50, load_basis: 'x', reps_min: 3, reps_max: 5, rpe: null, tempo: ' ', note: ' n ' },
    ])!;
    expect(row).toEqual({ type: 't', load_kg: 80, reps_min: 3, reps_max: 5, note: 'n' });
  });

  it('troca de motor remove o set_plan de todos os itens', () => {
    const slots = [
      { name: 'a', items: [{ id: 1, set_plan: structureRows(STRENGTH_STRUCTURES[0].code) }, { id: 2, set_plan: null }] },
    ];
    expect(hasAnySetPlan(slots)).toBe(true);
    const out = withoutSetPlans(slots);
    expect(hasAnySetPlan(out)).toBe(false);
    expect(out[0].items[0].id).toBe(1);
    expect(slots[0].items[0].set_plan).not.toBeNull();
  });
});
