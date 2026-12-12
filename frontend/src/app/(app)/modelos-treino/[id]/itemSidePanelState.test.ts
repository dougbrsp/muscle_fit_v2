import { describe, expect, it } from 'vitest';
import { newItem, type ItemState } from '@/lib/workout-plan-template-form';
import type { TemplateSafetyWarning } from '@/lib/workout-plan-templates-types';
import { placeSafetyWarnings } from './itemEditFormModel';
import { buildItemPatch, buildUndoPatch, findUndoTarget, hasPendingChanges } from './itemSidePanelState';

const base = (): ItemState => ({ ...newItem('equipment'), muscle_group_id: 1, mapping_id: 10, equipment_id: 20, sets_count: 3 });

describe('itemSidePanelState', () => {
  it('cópia igual ao original não tem pendência nem patch', () => {
    const o = base();
    expect(hasPendingChanges(o, { ...o })).toBe(false);
    expect(buildItemPatch(o, { ...o })).toEqual({});
    expect(hasPendingChanges(null, o)).toBe(false);
  });

  it('patch traz só o que mudou', () => {
    const o = base();
    expect(buildItemPatch(o, { ...o, sets_count: 4 })).toEqual({ sets_count: 4 });
  });

  it('preserva RPE por série, técnica e alternativas no patch', () => {
    const o = base();
    const d: ItemState = {
      ...o,
      rpe_targets_by_set: [8, 9, 9],
      rpe_edited: true,
      rpe_target: null,
      advanced_technique: 'drop_set' as ItemState['advanced_technique'],
      advanced_technique_applications: 2,
      alternatives: [{ mapping_id: 11, equipment_id: 21 }],
    };
    expect(buildItemPatch(o, d)).toEqual({
      rpe_targets_by_set: [8, 9, 9],
      rpe_edited: true,
      advanced_technique: 'drop_set',
      advanced_technique_applications: 2,
      alternatives: [{ mapping_id: 11, equipment_id: 21 }],
    });
  });

  it('alterar e voltar ao valor original zera a pendência', () => {
    const o = base();
    expect(hasPendingChanges(o, { ...o, sets_count: 5 })).toBe(true);
    expect(hasPendingChanges(o, { ...o, sets_count: 3 })).toBe(false);
  });
});

const apply = (item: ItemState, patch: Partial<ItemState>): ItemState => ({ ...item, ...patch });

describe('buildUndoPatch', () => {
  it('aplicar e desfazer devolve o item before, listas incluídas', () => {
    const before: ItemState = { ...base(), rpe_targets_by_set: [8, 8, 8], alternatives: [{ mapping_id: 11, equipment_id: 21 }] };
    const draft: ItemState = {
      ...before,
      sets_count: 5,
      rpe_targets_by_set: [7, 8, 9],
      alternatives: [{ mapping_id: 12, equipment_id: 22 }],
    };
    const patch = buildItemPatch(before, draft);
    const applied = apply(before, patch);
    expect(applied).toEqual(draft);
    expect(apply(applied, buildUndoPatch(before, patch, applied))).toEqual(before);
    expect(apply(applied, buildUndoPatch(before, patch))).toEqual(before);
  });

  it('campo ausente em before volta como null', () => {
    const before = base();
    delete (before as Partial<ItemState>).rpe_target;
    const undo = buildUndoPatch(before, { rpe_target: '9' });
    expect(undo).toEqual({ rpe_target: null });
  });

  it('localId nunca entra no undo', () => {
    const before = base();
    expect(buildUndoPatch(before, { localId: 'x', sets_count: 4 } as Partial<ItemState>)).toEqual({ sets_count: 3 });
  });

  it('com current, campo editado depois é preservado', () => {
    const before = base();
    const patch = { sets_count: 4, rest_seconds: 90 } as Partial<ItemState>;
    const current = { ...apply(before, patch), sets_count: 6 };
    expect(buildUndoPatch(before, patch, current)).toEqual({ rest_seconds: before.rest_seconds ?? null });
  });

  // A trinca de RPE (rpe_targets_by_set, rpe_target, rpe_edited) é atômica: reeditada em parte, fica fora do undo.
  describe('trinca de RPE', () => {
    const before: ItemState = { ...base(), rpe_targets_by_set: [], rpe_target: '8', rpe_edited: false };
    const patch = { rpe_targets_by_set: [7, 8, 9], rpe_target: null, rpe_edited: true } as Partial<ItemState>;
    const noRpe = (u: Partial<ItemState>) => {
      expect(u).not.toHaveProperty('rpe_targets_by_set');
      expect(u).not.toHaveProperty('rpe_target');
      expect(u).not.toHaveProperty('rpe_edited');
    };

    it('sem edição posterior desfaz a trinca inteira', () => {
      const applied = apply(before, patch);
      expect(apply(applied, buildUndoPatch(before, patch, applied))).toEqual(before);
    });

    it('só rpe_target reeditado depois: nenhuma chave da trinca no undo', () => {
      const current = { ...apply(before, patch), rpe_target: '9' };
      const undo = buildUndoPatch(before, patch, current);
      noRpe(undo);
      expect(undo).toEqual({});
      expect(apply(current, undo)).toEqual(current);
    });

    it('lista reeditada depois: nenhuma chave da trinca no undo', () => {
      const current = { ...apply(before, patch), rpe_targets_by_set: [9, 9, 9] };
      const undo = buildUndoPatch(before, patch, current);
      noRpe(undo);
      expect(apply(current, undo)).toEqual(current);
    });

    it('campo fora do grupo ainda é desfeito quando o RPE diverge', () => {
      const p = { ...patch, sets_count: 5 } as Partial<ItemState>;
      const current = { ...apply(before, p), rpe_targets_by_set: [9, 9, 9] };
      const undo = buildUndoPatch(before, p, current);
      noRpe(undo);
      expect(undo).toEqual({ sets_count: 3 });
      expect(apply(current, undo)).toMatchObject({ sets_count: 3, rpe_targets_by_set: [9, 9, 9], rpe_edited: true });
    });
  });
});

describe('placeSafetyWarnings', () => {
  const w = (code: string, option_index?: number): TemplateSafetyWarning =>
    ({ slot_sequence: 1, slot_name: 'A', item_order: 1, muscle_group_id: 1, mapping_id: 1, equipment_id: 1, option_index, code, message: code }) as TemplateSafetyWarning;
  const all = [w('MODEL_TECHNIQUE_INVALID'), w('RPE_ABOVE_SAFE_CEILING'), w('OUTRO'), w('MODEL_TECHNIQUE_INVALID', 2), w('RPE_ABOVE_SAFE_CEILING', 3)];
  const total = (r: ReturnType<typeof placeSafetyWarnings>) => [...r.top, ...r.technique, ...r.rpe];

  it.each([
    [{ technique: true, rpe: true }],
    [{ technique: true, rpe: false }],
    [{ technique: false, rpe: true }],
    [{ technique: false, rpe: false }],
  ])('invariante: todos os avisos, sem repetir (%j)', (visible) => {
    const r = placeSafetyWarnings(all, visible);
    expect(total(r)).toHaveLength(all.length);
    expect(new Set(total(r)).size).toBe(all.length);
    for (const x of all) expect(total(r)).toContain(x);
  });

  it('sai do topo só sem option_index e com campo visível', () => {
    const r = placeSafetyWarnings(all, { technique: true, rpe: true });
    expect(r.technique).toEqual([all[0]]);
    expect(r.rpe).toEqual([all[1]]);
    expect(r.top).toEqual([all[2], all[3], all[4]]);
    const hidden = placeSafetyWarnings(all, { technique: false, rpe: false });
    expect(hidden.top).toEqual(all);
  });

  it('lista vazia', () => {
    expect(placeSafetyWarnings([], { technique: true, rpe: true })).toEqual({ top: [], technique: [], rpe: [] });
  });
});

describe('findUndoTarget', () => {
  it('devolve o item; null se slot ou item não existe', () => {
    const it1 = { ...base(), localId: 'i1' };
    const slots = [{ localId: 's1', items: [it1] }];
    expect(findUndoTarget(slots, 's1', 'i1')).toBe(it1);
    expect(findUndoTarget(slots, 's1', 'x')).toBeNull();
    expect(findUndoTarget(slots, 'x', 'i1')).toBeNull();
    expect(findUndoTarget([], 's1', 'i1')).toBeNull();
  });
});
