import { describe, expect, it } from 'vitest';
import motorConstants from './motor-constants.generated.json';
import { SET_TYPE_OPTIONS } from './strength-set-plan';
import {
  hasStrengthSeries,
  strengthClusterGuide,
  strengthPlanApplies,
  strengthPrefill,
  strengthSetLabel,
  strengthSetPayload,
  strengthIndexFromServer,
  strengthSetStatus,
  strengthSavedPlanIndex,
  strengthServerLoad,
  strengthSkipsAfterSave,
  type StrengthSeries,
} from './workout-mode-strength';

const [WARM, TOP, BACK] = SET_TYPE_OPTIONS.filter((o) => ['warmup', 'top_set', 'back_off'].includes(o.code));
const item = (type: string, logged: string, extra: Partial<StrengthSeries> = {}): StrengthSeries => ({
  type,
  logged_set_type: logged,
  reps_min: 3,
  reps_max: 5,
  rpe: 8,
  rest_seconds: 180,
  load_kg: 100,
  ...extra,
});
const SERIES = [item(WARM.code, 'warmup', { load_kg: 50 }), item(TOP.code, 'working'), item(BACK.code, 'backoff', { load_kg: null })];

describe('workout-mode-strength (#508 E4)', () => {
  it('detecta série vazia/ausente', () => {
    expect(hasStrengthSeries(null)).toBe(false);
    expect(hasStrengthSeries([])).toBe(false);
    expect(hasStrengthSeries(SERIES)).toBe(true);
  });

  it('posição vem pronta do servidor (plan_index > strength_current_index > 0)', () => {
    expect(strengthIndexFromServer(3, {})).toBe(0);
    expect(strengthIndexFromServer(3, { currentIndex: 2 })).toBe(2);
    expect(strengthIndexFromServer(3, { planIndex: 1, currentIndex: 2 })).toBe(1);
    expect(strengthIndexFromServer(3, { planIndex: null })).toBe(3);
    expect(strengthIndexFromServer(3, { currentIndex: 3 })).toBe(3);
  });

  it('preparatória pulada avança sem passar do fim', () => {
    expect(strengthIndexFromServer(3, { planIndex: 0 }, 1)).toBe(1);
    expect(strengthIndexFromServer(3, { planIndex: 2 }, 5)).toBe(3);
  });

  it('status por posição e rótulo do espelho', () => {
    expect([0, 1, 2].map((i) => strengthSetStatus(i, 1))).toEqual(['done', 'current', 'upcoming']);
    expect(strengthSetLabel(SERIES, 1)).toBe(`Série 2 de 3: ${TOP.label}`);
  });

  it('pré-preenche com a carga do servidor, senão a prevista, senão null', () => {
    expect(strengthPrefill(SERIES[1], 92.5)).toEqual({ reps: 5, weightKg: 92.5, rpe: 8 });
    expect(strengthPrefill(SERIES[1])).toEqual({ reps: 5, weightKg: 100, rpe: 8 });
    expect(strengthPrefill(SERIES[2]).weightKg).toBeNull();
  });

  it('reps pré-preenchidas: reps_prefill do dono, senão reps_max (ficha antiga)', () => {
    expect(strengthPrefill(item(TOP.code, 'working', { reps_prefill: 3 })).reps).toBe(3);
    expect(strengthPrefill(item(TOP.code, 'working')).reps).toBe(5);
  });

  it('plano de força vale salvo strength_plan_active === false (undefined = carregando)', () => {
    expect(strengthPlanApplies(undefined)).toBe(true);
    expect(strengthPlanApplies(null)).toBe(true);
    expect(strengthPlanApplies(true)).toBe(true);
    expect(strengthPlanApplies(false)).toBe(false);
  });

  it('payload leva o tipo registrado e a carga prevista; sem carga omite', () => {
    expect(strengthSetPayload(SERIES[1], 92.5)).toEqual({ set_type: 'working', planned_weight_kg: 92.5 });
    expect(strengthSetPayload(SERIES[2])).toEqual({ set_type: 'backoff' });
  });

  it('plano concluído (strength_plan_index) vira planIndex null = tamanho do plano', () => {
    const done = strengthSavedPlanIndex({ strength_plan_index: 3, next_set_load: null });
    expect(done).toBeNull();
    expect(strengthIndexFromServer(3, { planIndex: done })).toBe(3);
    expect(strengthSavedPlanIndex({ strength_plan_index: null, next_set_load: { plan_index: 1 } })).toBe(1);
    expect(strengthSavedPlanIndex({})).toBeUndefined();
  });

  it('carga: série recém-salva > GET da sessão > null (prevista do plano)', () => {
    expect(strengthServerLoad(92.5, 90)).toBe(92.5);
    expect(strengthServerLoad(null, 90)).toBe(90);
    expect(strengthServerLoad(undefined, undefined)).toBeNull();
    expect(strengthPrefill(SERIES[1], strengthServerLoad(null, 90)).weightKg).toBe(90);
  });

  it('pulo só zera ao salvar série que não é aquecimento', () => {
    const skips = { k: 1 };
    expect(strengthSkipsAfterSave(skips, 'k', 'warmup')).toEqual({ k: 1 });
    // pulou o aquecimento 1 e registrou o 2: o servidor devolve 1, o pulo segue (índice 2)
    expect(strengthIndexFromServer(4, { planIndex: 1 }, strengthSkipsAfterSave(skips, 'k', 'warmup').k)).toBe(2);
    expect(strengthSkipsAfterSave(skips, 'k', 'working')).toEqual({});
    expect(strengthSkipsAfterSave(skips, 'outro', 'working')).toEqual({ k: 1 });
    // base ainda carregando (null/undefined) não zera nada e o pulo vale
    expect(strengthIndexFromServer(4, { currentIndex: null }, skips.k)).toBe(1);
  });
});

describe('cluster no Modo Treino (#508 E6)', () => {
  const TEMPLATE = motorConstants.strength_editor.cluster_template;

  it('guia em texto com os números da série', () => {
    expect(strengthClusterGuide(TEMPLATE)).toBe(
      `${TEMPLATE.blocks} blocos de ${TEMPLATE.reps_per_block} rep, ${TEMPLATE.intra_rest_seconds} s entre blocos`,
    );
    expect(strengthClusterGuide({ blocks: 3, reps_per_block: 2, intra_rest_seconds: 15 })).toBe('3 blocos de 2 reps, 15 s entre blocos');
    expect(strengthClusterGuide(null)).toBeNull();
    expect(strengthClusterGuide(undefined)).toBeNull();
  });

  it('registro numa linha: pré-preenche o total que o backend devolve', () => {
    const item = { type: 'top_set', logged_set_type: 'working', reps_min: 5, reps_max: 5, reps_prefill: 5, load_kg: 100, cluster: TEMPLATE };
    expect(strengthPrefill(item).reps).toBe(5);
    expect(strengthSetPayload(item)).toEqual({ set_type: 'working', planned_weight_kg: 100 });
  });
});
