import { describe, expect, it } from 'vitest';

import {
  EDITOR_STATUS_COLOR,
  EDITOR_STATUS_LABEL,
  duplicateBlockedReason,
  editorSnapshotOf,
  editorStatus,
  type EditorStatus,
} from './editorHeaderModel';

const bools = [false, true];

describe('editorStatus', () => {
  it('estado limpo é saved', () => {
    expect(editorStatus({ readOnly: false, isNew: false, dirty: false, hasServerDraft: false })).toBe('saved');
  });

  it('rascunho no servidor sem edição é draft', () => {
    expect(editorStatus({ readOnly: false, isNew: false, dirty: false, hasServerDraft: true })).toBe('draft');
  });

  it('modelo novo é unsaved, com ou sem rascunho', () => {
    for (const hasServerDraft of bools) {
      expect(editorStatus({ readOnly: false, isNew: true, dirty: false, hasServerDraft })).toBe('unsaved');
    }
  });

  it('sujo vence rascunho no servidor', () => {
    expect(editorStatus({ readOnly: false, isNew: false, dirty: true, hasServerDraft: true })).toBe('unsaved');
    expect(editorStatus({ readOnly: false, isNew: false, dirty: true, hasServerDraft: false })).toBe('unsaved');
  });

  it('somente leitura vence todas as combinações', () => {
    for (const isNew of bools)
      for (const dirty of bools)
        for (const hasServerDraft of bools)
          expect(editorStatus({ readOnly: true, isNew, dirty, hasServerDraft })).toBe('readonly');
  });

  it('tabela completa de precedência', () => {
    for (const readOnly of bools)
      for (const isNew of bools)
        for (const dirty of bools)
          for (const hasServerDraft of bools) {
            const esperado: EditorStatus = readOnly
              ? 'readonly'
              : isNew || dirty
                ? 'unsaved'
                : hasServerDraft
                  ? 'draft'
                  : 'saved';
            expect(editorStatus({ readOnly, isNew, dirty, hasServerDraft })).toBe(esperado);
          }
  });
});

describe('rótulos e cores', () => {
  const estados: EditorStatus[] = ['readonly', 'unsaved', 'draft', 'saved'];

  it('têm entrada para os 4 estados', () => {
    expect(Object.keys(EDITOR_STATUS_LABEL).sort()).toEqual([...estados].sort());
    expect(Object.keys(EDITOR_STATUS_COLOR).sort()).toEqual([...estados].sort());
    for (const e of estados) {
      expect(EDITOR_STATUS_LABEL[e]).toBeTruthy();
      expect(EDITOR_STATUS_COLOR[e]).toBeTruthy();
    }
  });

  it('rótulos esperados', () => {
    expect(EDITOR_STATUS_LABEL).toEqual({
      saved: 'Salvo',
      unsaved: 'Alterações não salvas',
      draft: 'Rascunho não publicado',
      readonly: 'Somente leitura',
    });
  });

  it('cores distintas por estado', () => {
    expect(new Set(estados.map((e) => EDITOR_STATUS_COLOR[e])).size).toBe(4);
  });
});

describe('duplicateBlockedReason', () => {
  it('null só quando não é novo e não está sujo', () => {
    expect(duplicateBlockedReason({ isNew: false, dirty: false })).toBeNull();
  });

  it('sujo devolve o motivo', () => {
    expect(duplicateBlockedReason({ isNew: false, dirty: true })).toBe('Salve antes de duplicar.');
  });

  it('novo devolve motivo não vazio, com ou sem sujo', () => {
    expect(duplicateBlockedReason({ isNew: true, dirty: false })).toBeTruthy();
    expect(duplicateBlockedReason({ isNew: true, dirty: true })).toBe('Salve antes de duplicar.');
  });
});

describe('editorSnapshotOf', () => {
  const base = { name: 'A', slots: [{ day: 1, items: [{ exercise_id: 7, sets: 3 }] }] };

  it('ignora generation_log_id (ausente, null, número)', () => {
    const ref = editorSnapshotOf(base);
    expect(editorSnapshotOf({ ...base, generation_log_id: null })).toBe(ref);
    expect(editorSnapshotOf({ ...base, generation_log_id: 5 })).toBe(ref);
    expect(editorSnapshotOf({ ...base, generation_log_id: 99 })).toBe(ref);
    expect(ref).not.toContain('generation_log_id');
  });

  it('mudança em nome, slot ou item muda a foto', () => {
    const ref = editorSnapshotOf(base);
    expect(editorSnapshotOf({ ...base, name: 'B' })).not.toBe(ref);
    expect(editorSnapshotOf({ ...base, slots: [{ day: 2, items: base.slots[0].items }] })).not.toBe(ref);
    expect(editorSnapshotOf({ ...base, slots: [{ day: 1, items: [{ exercise_id: 7, sets: 4 }] }] })).not.toBe(ref);
  });

  it('é estável e não muta o payload', () => {
    const p = { ...base, generation_log_id: 3 };
    const copy = JSON.parse(JSON.stringify(p));
    expect(editorSnapshotOf(p)).toBe(editorSnapshotOf(p));
    expect(p).toEqual(copy);
    expect(p.generation_log_id).toBe(3);
  });

  it('é sensível à ordem das chaves (comportamento de JSON.stringify)', () => {
    expect(editorSnapshotOf({ a: 1, b: 2 })).not.toBe(editorSnapshotOf({ b: 2, a: 1 }));
    expect(editorSnapshotOf({ a: 1, b: 2 })).toBe('{"a":1,"b":2}');
  });
});
