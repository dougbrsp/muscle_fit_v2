import { describe, expect, it } from 'vitest';
import { newItem, type ItemState } from '@/lib/workout-plan-template-form';
import { buildItemPatch, canApply, hasPendingChanges, leaveNeedsConfirm, resolveLeave } from './itemSidePanelState';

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

  it('Aplicar desabilitado sem pendência ou em readOnly', () => {
    const o = base();
    const d = { ...o, sets_count: 4 };
    expect(canApply(o, o, false)).toBe(false);
    expect(canApply(o, d, true)).toBe(false);
    expect(canApply(o, d, false)).toBe(true);
  });

  it('decisão de troca: confirma só com pendência; Aplicar/Descartar seguem, Voltar mantém', () => {
    expect(leaveNeedsConfirm(false)).toBe(false);
    expect(leaveNeedsConfirm(true)).toBe(true);
    expect(resolveLeave('apply')).toEqual({ apply: true, proceed: true });
    expect(resolveLeave('discard')).toEqual({ apply: false, proceed: true });
    expect(resolveLeave('back')).toEqual({ apply: false, proceed: false });
  });
});
