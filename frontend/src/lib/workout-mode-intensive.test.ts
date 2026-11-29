// Modo Intensivo (#366): perfil e máquina do bloco FST-7/GVT com "Iniciar
// descanso" manual, registro editável no descanso e avanço automático ao zerar.
// Nº de séries do espelho/prescrição, reps iniciais do espelho e RPE-alvo do
// backend: nenhum número de regra é inventado aqui.
import { describe, expect, it } from 'vitest';

import { FALLBACK_ADVANCED_TECHNIQUES } from './advanced-techniques';
import motorConstants from './motor-constants.generated.json';
import { SET_LOGGER_FALLBACK_REPS } from './prescription-defaults';
import {
  INTENSIVE_SCREEN_SWAP_GUARD_MS,
  createIntensiveBlock,
  intensiveBlockLabel,
  intensiveItemDone,
  intensiveLoadConventionSuffix,
  intensiveOutbox,
  intensivePrescribedTarget,
  intensiveRecordPatchBody,
  intensiveRecordStatus,
  intensiveReducer,
  intensiveRestRecord,
  intensiveRestRemainingSeconds,
  intensiveSetPayload,
  intensiveStretchMessage,
  intensiveTapAllowed,
  nextIntensiveSetNumber,
  quickAdjustOptions,
  quickAdjustPlannedKg,
  resolveIntensiveProfile,
  techniquePauseSeconds,
  type IntensiveBlockState,
  type IntensiveEvent,
  type IntensiveProfile,
} from './workout-mode-intensive';

const T0 = Date.parse('2026-11-29T12:00:00Z');
const REST = 30;
const FST7_SETS = motorConstants.technique_accounting.sets_only_default_sets.fst7;

function fst7(targetRpe: number | null = 10, overrides: Partial<Parameters<typeof resolveIntensiveProfile>[0]> = {}): IntensiveProfile {
  const profile = resolveIntensiveProfile({
    techniqueCode: 'fst7',
    catalog: FALLBACK_ADVANCED_TECHNIQUES,
    parameters: { technique_code: 'fst7', target_rpe: targetRpe },
    itemRestSeconds: REST,
    repsTarget: '8-12',
    ...overrides,
  });
  if (!profile) throw new Error('perfil FST-7 esperado');
  return profile;
}

function run(state: IntensiveBlockState, ...events: IntensiveEvent[]): IntensiveBlockState {
  return events.reduce(intensiveReducer, state);
}

function startRest(index: number, now: number): IntensiveEvent {
  return { type: 'START_REST', clientKey: `k${index}`, setNumber: index, now, restSeconds: REST };
}

function started(profile: IntensiveProfile = fst7()): IntensiveBlockState {
  return run(createIntensiveBlock(profile, 40, T0), { type: 'START', now: T0 });
}

/** Percorre o bloco inteiro: inicia o descanso e o deixa zerar, série a série. */
function runWholeBlock(profile: IntensiveProfile): IntensiveBlockState {
  let state = started(profile);
  let now = T0;
  for (let i = 1; i <= profile.totalSets; i += 1) {
    expect(state.phase).toBe('SERIE_EM_EXECUCAO');
    expect(intensiveBlockLabel(state)).toBe(`Série ${i} de ${profile.totalSets}`);
    now += 20_000;
    state = run(state, startRest(i, now));
    if (i < profile.totalSets) {
      expect(state.phase).toBe('DESCANSO');
      now += REST * 1000;
      state = run(state, { type: 'REST_EXPIRED', now, restKey: `k${i}` });
    }
  }
  return state;
}

describe('perfil', () => {
  it('FST-7: séries do catálogo/espelho, descanso do item, reps iniciais do espelho, alvo separado', () => {
    const profile = fst7();
    expect(profile).toMatchObject({
      stageKind: 'working_block',
      totalSets: FST7_SETS,
      restBetween: { kind: 'item_rest', seconds: REST },
      targetRpe: 10,
      initialReps: SET_LOGGER_FALLBACK_REPS,
      repsTarget: '8-12',
    });
    expect(intensivePrescribedTarget(profile)).toEqual({ repsTarget: '8-12', rpe: 10 });
  });

  it('RPE inicial = target_rpe do servidor (10 libera falha, 9 com teto 9); sem o campo, null', () => {
    for (const rpe of [10, 9]) {
      const state = run(started(fst7(rpe)), startRest(1, T0 + 1));
      expect(state.records[0]).toMatchObject({ reps: SET_LOGGER_FALLBACK_REPS, rpe });
    }
    expect(fst7(null).targetRpe).toBeNull();
    expect(resolveIntensiveProfile({ techniqueCode: 'fst7', catalog: FALLBACK_ADVANCED_TECHNIQUES, parameters: { technique_code: 'gvt', target_rpe: 9 }, itemRestSeconds: REST })?.targetRpe).toBeNull();
  });

  it('reps iniciais: target_reps do protocolo quando o servidor manda', () => {
    const profile = resolveIntensiveProfile({
      techniqueCode: 'gvt',
      catalog: FALLBACK_ADVANCED_TECHNIQUES,
      parameters: { technique_code: 'gvt', target_reps: 7 },
      itemRestSeconds: REST,
    });
    expect(profile?.initialReps).toBe(7);
  });

  it('sem técnica, técnica sem tela ou sem nº de séries: fluxo normal', () => {
    expect(resolveIntensiveProfile({ techniqueCode: null, itemRestSeconds: REST })).toBeNull();
    expect(resolveIntensiveProfile({ techniqueCode: 'fst7', enabledTechniques: new Set(), itemRestSeconds: REST })).toBeNull();
    expect(resolveIntensiveProfile({ techniqueCode: 'bi_set', itemRestSeconds: REST })).toBeNull();
  });

  it('alongamento só no FST-7, com o músculo principal recebido', () => {
    expect(intensiveStretchMessage(fst7(), 'Peitoral')).toBe('Alongue o músculo Peitoral');
    expect(intensiveStretchMessage(fst7(), null)).toBeTruthy();
    const gvt = resolveIntensiveProfile({ techniqueCode: 'gvt', catalog: FALLBACK_ADVANCED_TECHNIQUES, itemRestSeconds: REST });
    expect(gvt && intensiveStretchMessage(gvt, 'Peitoral')).toBeNull();
  });
});

describe('bloco FST-7: série → descanso editável → próxima série', () => {
  it('sequência completa das séries da prescrição até a revisão', () => {
    let state = runWholeBlock(fst7());
    expect(state.records).toHaveLength(FST7_SETS);
    expect(state.records.map((r) => r.index)).toEqual(Array.from({ length: FST7_SETS }, (_, i) => i + 1));
    expect(state.phase).toBe('REGISTRO_PENDENTE');
    for (const r of state.records) state = run(state, { type: 'SAVE_OK', clientKey: r.clientKey, revision: r.revision });
    expect(state.phase).toBe('REVISAO_FINAL');
    state = run(state, { type: 'FINISH' });
    expect(state.phase).toBe('TECNICA_CONCLUIDA');
  });

  it('"Iniciar descanso" grava a série com os valores iniciais e abre a contagem do item', () => {
    const state = run(started(), startRest(1, T0 + 5000));
    expect(state.phase).toBe('DESCANSO');
    expect(state.currentSet).toBe(2);
    expect(state.rest).toEqual({ key: 'k1', startedAt: T0 + 5000, endsAt: T0 + 5000 + REST * 1000, totalSeconds: REST });
    expect(intensiveRestRecord(state)?.clientKey).toBe('k1');
    expect(intensiveRestRemainingSeconds(state, T0 + 5000 + 1)).toBe(REST);
    expect(intensiveOutbox(state)).toEqual([{ op: 'create', clientKey: 'k1', revision: 0 }]);
    expect(intensiveSetPayload(state.records[0], REST)).toMatchObject({ reps: SET_LOGGER_FALLBACK_REPS, rpe: 10, reps_pending: false, client_key: 'k1' });
  });

  it('"Iniciar descanso" duas vezes (mesma chave ou já no descanso) não gera série extra', () => {
    const once = run(started(), startRest(1, T0 + 1));
    expect(run(once, startRest(1, T0 + 2))).toBe(once);
    expect(run(once, { ...startRest(2, T0 + 2) })).toBe(once);
  });

  it('zerar duas vezes avança uma só; antes do fim ou com outro descanso não avança', () => {
    const rest = run(started(), startRest(1, T0));
    const end = rest.rest!.endsAt;
    expect(run(rest, { type: 'REST_EXPIRED', now: end - 1 })).toBe(rest);
    expect(run(rest, { type: 'REST_EXPIRED', now: end, restKey: 'outro' })).toBe(rest);
    const next = run(rest, { type: 'REST_EXPIRED', now: end, restKey: 'k1' });
    expect(next).toMatchObject({ phase: 'SERIE_EM_EXECUCAO', currentSet: 2, rest: null });
    expect(run(next, { type: 'REST_EXPIRED', now: end + 10, restKey: 'k1' })).toBe(next);
    expect(next.records).toHaveLength(1);
  });

  it('edição nos instantes finais fica na série que acabou (mesmo despachada após a troca)', () => {
    let state = run(started(), startRest(1, T0));
    const end = state.rest!.endsAt;
    state = run(state, { type: 'UPDATE_RECORD', clientKey: 'k1', reps: 8, rpe: 9 });
    state = run(state, { type: 'REST_EXPIRED', now: end });
    state = run(state, { type: 'UPDATE_RECORD', clientKey: 'k1', weightKg: 37.5 });
    expect(state.records[0]).toMatchObject({ reps: 8, rpe: 9, weightKg: 37.5, revision: 2, sentRevision: 0 });
    expect(state.phase).toBe('SERIE_EM_EXECUCAO');
    // A próxima série nasce com os valores iniciais, sem herdar a edição.
    state = run(state, startRest(2, end + 20_000));
    expect(state.records[1]).toMatchObject({ reps: SET_LOGGER_FALLBACK_REPS, rpe: 10, weightKg: 40 });
  });

  it('edição inválida ou igual não marca nada', () => {
    const state = run(started(), startRest(1, T0));
    for (const patch of [{ reps: 0 }, { reps: -2 }, { reps: SET_LOGGER_FALLBACK_REPS }, { weightKg: -1 }, { rpe: Number.NaN }]) {
      expect(run(state, { type: 'UPDATE_RECORD', clientKey: 'k1', ...patch })).toBe(state);
    }
  });

  it('RPE acima do teto da escala do motor é ignorado como valor inválido', () => {
    const state = run(started(), startRest(1, T0));
    const over = motorConstants.rpe_target_scale.max + 1;
    expect(run(state, { type: 'UPDATE_RECORD', clientKey: 'k1', rpe: over })).toBe(state);
  });

  it('outbox não lista update de registro cujo PATCH seria vazio', () => {
    const state = run(started(), startRest(1, T0));
    const empty = { ...state.records[0], sync: 'saved' as const, reps: null, rpe: null, weightKg: null, revision: 1, sentRevision: 0 };
    expect(intensiveOutbox({ records: [empty] })).toEqual([]);
    expect(intensiveOutbox({ records: [{ ...empty, reps: 8 }] })).toEqual([{ op: 'update', clientKey: 'k1', revision: 1 }]);
  });

  it('envio: POST confirma a revisão enviada; edição feita durante o envio continua pendente (PATCH)', () => {
    let state = run(started(), startRest(1, T0));
    state = run(state, { type: 'UPDATE_RECORD', clientKey: 'k1', reps: 9 });
    state = run(state, { type: 'SAVE_OK', clientKey: 'k1', revision: 0 });
    expect(intensiveOutbox(state)).toEqual([{ op: 'update', clientKey: 'k1', revision: 1 }]);
    expect(intensiveRecordPatchBody(state.records[0])).toEqual({ reps: 9, rpe: 10, weight_kg: 40 });
    expect(intensiveRecordPatchBody(state.records[0])).not.toHaveProperty('reps_pending');
    // Nulos não vão no corpo (o servidor apagaria o valor gravado).
    expect(intensiveRecordPatchBody({ ...state.records[0], reps: null, rpe: null })).toEqual({ weight_kg: 40 });
    state = run(state, { type: 'UPDATE_RECORD', clientKey: 'k1', rpe: 9 });
    state = run(state, { type: 'EDIT_SENT', clientKey: 'k1', revision: 1 });
    expect(intensiveOutbox(state)).toEqual([{ op: 'update', clientKey: 'k1', revision: 2 }]);
    state = run(state, { type: 'EDIT_SENT', clientKey: 'k1', revision: 2 });
    expect(intensiveOutbox(state)).toEqual([]);
  });

  it('erro de rede: a série fica com erro, segue na fila e a nova tentativa usa a mesma chave', () => {
    let state = run(started(), startRest(1, T0), { type: 'SAVE_FAILED', clientKey: 'k1', error: 'offline' });
    expect(intensiveRecordStatus(state.records[0])).toBe('error');
    expect(intensiveOutbox(state)[0]).toMatchObject({ op: 'create', clientKey: 'k1' });
    state = run(state, { type: 'RETRY', clientKey: 'k1' });
    expect(state.records[0].sync).toBe('saving');
  });

  it('a carga atual é ajustável na série e no descanso sem tocar no relógio; desfazer volta', () => {
    let state = run(started(), { type: 'ADJUST_LOAD', kg: 35, source: 'manual' });
    state = run(state, startRest(1, T0));
    expect(state.records[0]).toMatchObject({ weightKg: 35, loadAdjustSource: 'manual' });
    const rest = state.rest;
    state = run(state, { type: 'ADJUST_LOAD', kg: 30, source: 'fatigue' });
    expect(state.rest).toBe(rest);
    expect(state.planned).toEqual({ kg: 30, source: 'fatigue' });
    state = run(state, { type: 'UNDO_ADJUST' });
    expect(state.planned.kg).toBe(35);
  });

  it('pular o descanso avança na hora; pular série não grava; encerrar técnica abre a revisão', () => {
    let state = run(started(), startRest(1, T0), { type: 'SKIP_REST', now: T0 + 1000 });
    expect(state).toMatchObject({ phase: 'SERIE_EM_EXECUCAO', currentSet: 2 });
    state = run(state, { type: 'SKIP_SET', now: T0 + 2000 });
    expect(state).toMatchObject({ currentSet: 3, skipped: [2] });
    state = run(state, { type: 'SAVE_OK', clientKey: 'k1' }, { type: 'END_TECHNIQUE', now: T0 + 3000 });
    expect(state.phase).toBe('REVISAO_FINAL');
    expect(run(started(), { type: 'END_TECHNIQUE' }).phase).toBe('TECNICA_CONCLUIDA');
  });

  it('descanso zero: grava e já mostra a próxima série', () => {
    const state = run(started(), { ...startRest(1, T0), restSeconds: 0 } as IntensiveEvent);
    expect(state).toMatchObject({ phase: 'SERIE_EM_EXECUCAO', currentSet: 2, rest: null });
  });

  it('toque fantasma: só vale o pointerdown depois da troca de tela + janela de interação', () => {
    const rest = run(started(), startRest(1, T0));
    const next = run(rest, { type: 'REST_EXPIRED', now: rest.rest!.endsAt });
    expect(intensiveTapAllowed(next, next.phaseSince - 1)).toBe(false);
    expect(intensiveTapAllowed(next, next.phaseSince)).toBe(false);
    expect(intensiveTapAllowed(next, next.phaseSince + INTENSIVE_SCREEN_SWAP_GUARD_MS)).toBe(true);
  });

  it('próximo set_number físico considera as séries locais ainda não confirmadas', () => {
    const state = run(started(), startRest(5, T0));
    expect(nextIntensiveSetNumber(state, [{ set_number: 3 }])).toBe(6);
  });
});

describe('conclusão do exercício', () => {
  it('o bloco ativo segura o item; concluído libera; pendente sem snapshot reabre', () => {
    const rest = run(started(), startRest(1, T0));
    expect(intensiveItemDone({ stored: rest, countersDone: true, serverSets: [] })).toBe(false);
    expect(intensiveItemDone({ stored: { phase: 'TECNICA_CONCLUIDA' }, countersDone: false, serverSets: [] })).toBe(true);
    expect(intensiveItemDone({ stored: null, countersDone: true, serverSets: [{ set_number: 1, set_type: 'working', reps_pending: true }] })).toBe(false);
    expect(intensiveItemDone({ stored: null, countersDone: true, serverSets: [] })).toBe(true);
  });
});

describe('ajuste rápido na unidade exibida', () => {
  it('kg e lb passam pelo espelho e voltam em kg', () => {
    expect(quickAdjustPlannedKg({ plannedKg: 40, unit: 'kg', loadIncrementKg: 2.5, action: quickAdjustOptions('kg', 2.5)[0].action })).toBeLessThan(40);
    expect(quickAdjustPlannedKg({ plannedKg: 40, unit: 'lb', loadIncrementKg: 2.5, action: quickAdjustOptions('lb', 2.5)[0].action })).toBeLessThan(40);
  });

  it('rótulo da convenção só quando o número vale por unidade', () => {
    expect(intensiveLoadConventionSuffix('per_side')).toBe('por lado');
    expect(intensiveLoadConventionSuffix('total')).toBeNull();
    expect(intensiveLoadConventionSuffix(null)).toBeNull();
  });
});

describe('techniquePauseSeconds (fluxo normal e Intensivo)', () => {
  it('pausa da prescrição desta técnica, senão a da ficha; nenhuma = null', () => {
    expect(techniquePauseSeconds('rest_pause', { technique_code: 'rest_pause', pause_seconds: 15 }, 20)).toBe(15);
    expect(techniquePauseSeconds('rest_pause', { technique_code: 'drop_set', pause_seconds: 15 }, 20)).toBe(20);
    expect(techniquePauseSeconds('drop_set', null, null)).toBeNull();
  });
});
