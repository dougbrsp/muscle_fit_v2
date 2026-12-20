import { describe, expect, it } from 'vitest';
import {
  applyRestSetPatch,
  canEditRestSet,
  createSequenceGuard,
  restSetDraftFrom,
  restSetPatchBody,
  restSetResponseApplies,
  restSetSummary,
} from './workout-mode-rest-set-edit';
import { MEASURE_VALUES } from './set-measures';

const ORIGINAL = { reps: 10, weight_kg: 32.5, rpe: 8 };

describe('restSetSummary', () => {
  it('mostra reps, carga na unidade do usuário e RPE', () => {
    expect(restSetSummary(ORIGINAL, 'kg').text).toBe('10 reps · 32.5 kg · RPE 8');
    expect(restSetSummary(ORIGINAL, 'lb').loadText).toBe('71.7 lb');
  });

  it('partes ausentes somem', () => {
    expect(restSetSummary({ reps: 1, weight_kg: null, rpe: null }, 'kg').text).toBe('1 rep');
  });
});

describe('canEditRestSet', () => {
  it('série de trabalho simples de repetições é editável', () => {
    expect(canEditRestSet({ reps: 10 }, 7)).toBe(true);
    expect(canEditRestSet({ reps: 10, set_type: 'working', measure: MEASURE_VALUES.reps }, 7)).toBe(true);
  });

  it.each([
    ['lado sem reps', { reps: null, rpe_left: 8 }],
    ['técnica com lados', { reps: null, reps_left: 8, reps_right: 9, technique_code: 'drop_set' }],
    ['por tempo', { reps: null, measure: MEASURE_VALUES.duration }],
    ['reps extras', { reps: 10, extra_reps: 3 }],
    ['técnica', { reps: 10, technique_code: 'drop_set' }],
    ['âncora', { reps: 10, anchor_set_number: 2 }],
    ['aquecimento', { reps: 10, set_type: 'warmup' }],
  ])('sem botão: %s', (_name, candidate) => {
    expect(canEditRestSet(candidate, 7)).toBe(false);
  });

  it('exercício sem id: sem botão', () => {
    expect(canEditRestSet({ reps: 10 }, null)).toBe(false);
  });
});

describe('restSetPatchBody', () => {
  it('sem alteração: corpo vazio (fecha sem pedido)', () => {
    expect(restSetPatchBody(ORIGINAL, restSetDraftFrom(ORIGINAL, 'kg'), 'kg')).toEqual({});
    expect(restSetPatchBody(ORIGINAL, restSetDraftFrom(ORIGINAL, 'lb'), 'lb')).toEqual({});
  });

  it('envia só o campo alterado', () => {
    const draft = { ...restSetDraftFrom(ORIGINAL, 'kg'), reps: 12 };
    expect(restSetPatchBody(ORIGINAL, draft, 'kg')).toEqual({ reps: 12 });
    expect(restSetPatchBody(ORIGINAL, { ...draft, reps: 10, rpe: 9 }, 'kg')).toEqual({ rpe: 9 });
  });

  it('carga em lb vira kg no corpo', () => {
    const body = restSetPatchBody(ORIGINAL, { reps: 10, weight: 80, rpe: 8 }, 'lb');
    expect(body).toEqual({ weight_kg: 36.29 });
  });

  it('campo vazio não limpa o valor gravado', () => {
    expect(restSetPatchBody(ORIGINAL, { reps: null, weight: null, rpe: null }, 'kg')).toEqual({});
  });

  it('série sem carga gravada aceita carga nova', () => {
    expect(restSetPatchBody({ reps: 8, weight_kg: null, rpe: null }, { reps: 8, weight: 20, rpe: null }, 'kg')).toEqual({
      weight_kg: 20,
    });
  });
});

describe('applyRestSetPatch', () => {
  it('aplica o corpo sobre os valores gravados', () => {
    expect(applyRestSetPatch(ORIGINAL, { reps: 12, weight_kg: 35 })).toEqual({ reps: 12, weight_kg: 35, rpe: 8 });
    expect(applyRestSetPatch(ORIGINAL, {})).toEqual(ORIGINAL);
  });
});

describe('série comum de sessão em modo avançado (decisão do Tech Lead)', () => {
  it('a elegibilidade não depende do modo: só do tipo/técnica/âncora da série', () => {
    // `canEditRestSet` não recebe o modo da sessão: série de trabalho comum
    // gravada pelo salvamento de série é elegível também em sessão avançada;
    // etapa de técnica e linha ancorada seguem de fora.
    expect(canEditRestSet({ reps: 8, set_type: 'working' }, 3)).toBe(true);
    expect(canEditRestSet({ reps: 8, set_type: 'working', technique_code: 'drop_set' }, 3)).toBe(false);
    expect(canEditRestSet({ reps: 8, set_type: 'working', anchor_set_number: 2 }, 3)).toBe(false);
  });
});

describe('restSetResponseApplies', () => {
  it('aplica só quando o descanso vigente é o mesmo alvo', () => {
    expect(restSetResponseApplies({ token: 4 }, { token: 4 })).toBe(true);
  });

  it('descarta quando o descanso acabou ou outro começou', () => {
    expect(restSetResponseApplies(null, { token: 4 })).toBe(false);
    expect(restSetResponseApplies(undefined, { token: 4 })).toBe(false);
    expect(restSetResponseApplies({ token: 5 }, { token: 4 })).toBe(false);
  });
});

describe('createSequenceGuard', () => {
  it('só o último pedido vale', () => {
    const guard = createSequenceGuard();
    const first = guard.begin();
    const second = guard.begin();
    expect(guard.isCurrent(first)).toBe(false);
    expect(guard.isCurrent(second)).toBe(true);
  });

  it('invalidate descarta o pedido em voo', () => {
    const guard = createSequenceGuard();
    const seq = guard.begin();
    guard.invalidate();
    expect(guard.isCurrent(seq)).toBe(false);
    expect(guard.isCurrent(guard.begin())).toBe(true);
  });
});

describe('série unilateral (#612)', () => {
  const SIDES = {
    reps: 8,
    weight_kg: 30,
    rpe: 9,
    reps_left: 8,
    reps_right: 10,
    rpe_left: 9,
    rpe_right: 8.5,
    sides_text: 'reps E 8 · D 10; RPE E 9 · D 8,5',
  };

  it('canEditRestSet aceita lados, mesmo com reps oficial nulo', () => {
    expect(canEditRestSet({ reps: null, reps_left: 8, reps_right: 9 }, 7)).toBe(true);
    expect(canEditRestSet({ reps: null, reps_right: 9, set_type: 'working' }, 7)).toBe(true);
  });

  it('restSetPatchBody manda só os lados alterados, nunca reps/rpe oficiais', () => {
    const draft = { ...restSetDraftFrom(SIDES, 'kg'), reps_left: 9, rpe_right: 8, reps: 99, rpe: 1 };
    expect(restSetPatchBody(SIDES, draft, 'kg')).toEqual({ reps_left: 9, rpe_right: 8 });
    expect(restSetPatchBody(SIDES, restSetDraftFrom(SIDES, 'kg'), 'kg')).toEqual({});
    expect(restSetPatchBody(SIDES, { ...restSetDraftFrom(SIDES, 'kg'), weight: 32.5 }, 'kg')).toEqual({ weight_kg: 32.5 });
  });

  it('applyRestSetPatch com lado alterado zera oficiais e texto (o servidor refaz)', () => {
    expect(applyRestSetPatch(SIDES, { reps_left: 9 })).toEqual({
      reps: null,
      weight_kg: 30,
      rpe: null,
      reps_left: 9,
      reps_right: 10,
      rpe_left: 9,
      rpe_right: 8.5,
      sides_text: null,
    });
    expect(applyRestSetPatch(SIDES, { weight_kg: 32 })).toMatchObject({
      reps: 8,
      rpe: 9,
      weight_kg: 32,
      reps_left: 8,
      sides_text: SIDES.sides_text,
    });
  });

  it('restSetSummary mostra o oficial e o sides_text do servidor, como o histórico', () => {
    expect(restSetSummary(SIDES, 'kg').text).toBe('8 reps · 30 kg · RPE 9 (reps E 8 · D 10; RPE E 9 · D 8,5)');
    expect(restSetSummary({ reps: null, weight_kg: 30, rpe: null, reps_left: 8 }, 'kg').text).toBe('30 kg');
  });

  it('série bilateral não muda: draft e corpo sem chaves de lado', () => {
    expect(restSetDraftFrom(ORIGINAL, 'kg')).toEqual({ reps: 10, weight: 32.5, rpe: 8 });
    expect(restSetPatchBody(ORIGINAL, { reps: 12, weight: 32.5, rpe: 9 }, 'kg')).toEqual({ reps: 12, rpe: 9 });
    expect(applyRestSetPatch(ORIGINAL, { reps: 12 })).toEqual({ reps: 12, weight_kg: 32.5, rpe: 8 });
  });
});
