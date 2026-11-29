// Modo Intensivo (#366): retomada do bloco FST-7/GVT (snapshot local e
// servidor), compatibilidade com o snapshot do relógio contínuo (v1) e com
// registros antigos de "reps pendentes", e correção de série na fila offline.
import { describe, expect, it, vi } from 'vitest';

import { FALLBACK_ADVANCED_TECHNIQUES } from './advanced-techniques';
import { SET_LOGGER_FALLBACK_REPS } from './prescription-defaults';
import {
  INTENSIVE_BLOCK_VERSION,
  INTENSIVE_INTERRUPTED_SAVE,
  INTENSIVE_SET_IN_FLIGHT_ERROR,
  correctQueuedIntensiveRecord,
  createIntensiveBlock,
  intensiveOutbox,
  intensiveRecordStatus,
  intensiveReducer,
  intensiveRestRecord,
  migrateIntensiveBlock,
  pendingRepsRecords,
  reconcileIntensiveBlock,
  resolveIntensiveProfile,
  restoreIntensiveBlocks,
  type IntensiveBlockState,
  type IntensiveEvent,
  type IntensiveProfile,
  type IntensiveServerSet,
} from './workout-mode-intensive';

const T0 = Date.parse('2026-11-29T12:00:00Z');
const REST = 30;

const profile: IntensiveProfile = (() => {
  const p = resolveIntensiveProfile({
    techniqueCode: 'fst7',
    catalog: FALLBACK_ADVANCED_TECHNIQUES,
    parameters: { technique_code: 'fst7', target_rpe: 9 },
    plannedSetsCount: 3,
    itemRestSeconds: REST,
  });
  if (!p) throw new Error('perfil esperado');
  return p;
})();

function run(state: IntensiveBlockState, ...events: IntensiveEvent[]): IntensiveBlockState {
  return events.reduce(intensiveReducer, state);
}

function startRest(index: number, now: number): IntensiveEvent {
  return { type: 'START_REST', clientKey: `k${index}`, setNumber: index, now, restSeconds: REST };
}

function resume(stored: unknown, now: number, serverSets: IntensiveServerSet[] = []): IntensiveBlockState {
  const restored = restoreIntensiveBlocks({ 7: JSON.parse(JSON.stringify(stored)) })[7] ?? null;
  return reconcileIntensiveBlock({ stored: restored, profile, serverSets, initialPlannedKg: 40, now });
}

const started = () => run(createIntensiveBlock(profile, 40, T0), { type: 'START', now: T0 });

describe('retomada pelo snapshot local, em cada fase', () => {
  it('briefing e série em execução voltam iguais (nada é gravado sozinho)', () => {
    expect(resume(createIntensiveBlock(profile, 40, T0), T0 + 1).phase).toBe('BRIEFING');
    const serie = resume(started(), T0 + 60_000);
    expect(serie).toMatchObject({ phase: 'SERIE_EM_EXECUCAO', currentSet: 1, records: [] });
  });

  it('no meio do descanso: o tempo restante sai do instante salvo e o registro segue editável', () => {
    const rest = run(started(), startRest(1, T0));
    const back = resume(rest, T0 + 10_000);
    expect(back.phase).toBe('DESCANSO');
    expect(back.rest).toEqual(rest.rest);
    expect(intensiveRestRecord(back)?.clientKey).toBe('k1');
  });

  it('descanso vencido com o app fechado avança uma única vez (sem série extra nem pulada)', () => {
    const rest = run(started(), startRest(1, T0));
    const back = resume(rest, T0 + REST * 1000 * 10);
    expect(back).toMatchObject({ phase: 'SERIE_EM_EXECUCAO', currentSet: 2, rest: null });
    expect(back.records).toHaveLength(1);
    expect(run(back, { type: 'REST_EXPIRED', now: T0 + REST * 1000 * 11 })).toBe(back);
  });

  it('edição não enviada sobrevive a recarregar e volta na fila de envio', () => {
    let state = run(started(), startRest(1, T0), { type: 'SAVE_OK', clientKey: 'k1', revision: 0 });
    state = run(state, { type: 'UPDATE_RECORD', clientKey: 'k1', reps: 7, rpe: 8 });
    const back = resume(state, T0 + 5000, [{ set_number: 1, set_type: 'working', client_key: 'k1', reps: SET_LOGGER_FALLBACK_REPS, rpe: 9 }]);
    expect(back.records[0]).toMatchObject({ reps: 7, rpe: 8, sync: 'saved' });
    expect(intensiveOutbox(back)).toEqual([{ op: 'update', clientKey: 'k1', revision: 1 }]);
  });

  it('série "gravando" ao fechar vira erro visível, continua na fila e o servidor a confirma', () => {
    const state = run(started(), startRest(1, T0));
    expect(restoreIntensiveBlocks({ 7: state })[7].records[0]).toMatchObject({ sync: 'error', error: INTENSIVE_INTERRUPTED_SAVE });
    const back = resume(state, T0 + 1000, [{ set_number: 1, set_type: 'working', client_key: 'k1', reps: SET_LOGGER_FALLBACK_REPS }]);
    expect(back.records[0].sync).toBe('saved');
    expect(intensiveOutbox(back)).toEqual([]);
  });

  it('última série: a retomada cai na espera da gravação e depois na revisão', () => {
    let state = started();
    for (const i of [1, 2]) state = run(state, startRest(i, T0 + i * 1000), { type: 'SKIP_REST', now: T0 + i * 1000 + 1 });
    state = run(state, startRest(3, T0 + 5000));
    expect(resume(state, T0 + 6000).phase).toBe('REGISTRO_PENDENTE');
    const sets = [1, 2, 3].map((n) => ({ set_number: n, set_type: 'working', client_key: `k${n}`, reps: SET_LOGGER_FALLBACK_REPS }));
    expect(resume(state, T0 + 6000, sets).phase).toBe('REVISAO_FINAL');
  });

  it('snapshot inválido ou de outra técnica é ignorado', () => {
    for (const stored of [null, { version: 99 }, { ...started(), techniqueCode: 'gvt' }]) {
      expect(reconcileIntensiveBlock({ stored, profile, serverSets: [], initialPlannedKg: 40, now: T0 }).phase).toBe('BRIEFING');
    }
  });
});

describe('retomada só pelo servidor (outro aparelho)', () => {
  it('descanso ainda em curso pela última conclusão; vencido = próxima série', () => {
    const sets: IntensiveServerSet[] = [{ set_number: 1, set_type: 'working', client_key: 'k1', reps: 9, rpe: 9, completed_at: new Date(T0).toISOString() }];
    const inRest = reconcileIntensiveBlock({ stored: null, profile, serverSets: sets, initialPlannedKg: 40, now: T0 + 1000 });
    expect(inRest).toMatchObject({ phase: 'DESCANSO', currentSet: 2, rest: { key: 'k1', startedAt: T0 } });
    const late = reconcileIntensiveBlock({ stored: null, profile, serverSets: sets, initialPlannedKg: 40, now: T0 + REST * 1000 + 1 });
    expect(late).toMatchObject({ phase: 'SERIE_EM_EXECUCAO', currentSet: 2 });
  });

  it('registro antigo com reps pendentes continua lido como pendente', () => {
    const sets: IntensiveServerSet[] = [{ set_number: 1, set_type: 'working', reps: null, reps_pending: true, completed_at: null }];
    const state = reconcileIntensiveBlock({ stored: null, profile, serverSets: sets, initialPlannedKg: 40, now: T0 });
    expect(pendingRepsRecords(state)).toHaveLength(1);
    expect(intensiveRecordStatus(state.records[0])).toBe('pending_reps');
  });
});

describe('snapshot antigo (v1, relógio contínuo): migra para a mesma posição', () => {
  const v1Record = { index: 1, setNumber: 1, clientKey: 'k1', reps: 12, rpe: 10, weightKg: 40, plannedKg: 40, loadAdjustSource: null, completedAt: new Date(T0).toISOString(), sync: 'saved', error: null };
  const v1 = (extra: Record<string, unknown>) => ({
    version: 1,
    techniqueCode: 'fst7',
    totalSets: 3,
    currentSet: 2,
    planned: { kg: 35, source: null },
    undo: [],
    records: [v1Record],
    skipped: [],
    rest: null,
    continuous: { setSeconds: 40, repsTop: 12 },
    setClock: null,
    ...extra,
  });

  it('série com relógio próprio vira a série em execução da mesma posição, sem gravar nada', () => {
    const back = resume(v1({ phase: 'SERIE_EM_EXECUCAO', setClock: { key: 'x', endsAt: T0, totalSeconds: 40 } }), T0 + 999_999);
    expect(back).toMatchObject({ version: INTENSIVE_BLOCK_VERSION, phase: 'SERIE_EM_EXECUCAO', currentSet: 2, planned: { kg: 35 } });
    expect(back.records).toHaveLength(1);
    expect(back).not.toHaveProperty('setClock');
  });

  it('"próxima série pronta" vira série em execução; valores iniciais seguem o perfil atual', () => {
    const back = resume(v1({ phase: 'PROXIMA_SERIE_PRONTA' }), T0);
    expect(back.phase).toBe('SERIE_EM_EXECUCAO');
    expect(back.initial).toEqual({ reps: profile.initialReps, rpe: 9 });
    expect(back.records[0]).toMatchObject({ revision: 0, sentRevision: 0 });
  });

  it('descanso v1 em curso continua com o último registro editável; vencido avança uma vez', () => {
    const rest = { key: 'fst7#1@123', endsAt: T0 + REST * 1000, totalSeconds: REST };
    const inRest = resume(v1({ phase: 'DESCANSO', rest }), T0 + 1000);
    expect(inRest.rest).toEqual({ key: 'k1', startedAt: T0, endsAt: T0 + REST * 1000, totalSeconds: REST });
    expect(intensiveRestRecord(inRest)?.clientKey).toBe('k1');
    expect(resume(v1({ phase: 'DESCANSO', rest }), T0 + REST * 1000 * 5)).toMatchObject({ phase: 'SERIE_EM_EXECUCAO', currentSet: 2 });
  });

  it('v1 malformado é descartado (cai no início pelo servidor)', () => {
    expect(migrateIntensiveBlock(v1({ phase: 'QUALQUER' }))).toBeNull();
    expect(migrateIntensiveBlock(v1({ phase: 'DESCANSO', records: [{ foo: 1 }] }))).toBeNull();
  });
});

describe('correção de série ainda na fila offline', () => {
  it("'edited': envia o corpo à fila (reps, carga e RPE) e aplica a correção ao registro", async () => {
    const editPending = vi.fn(async () => 'edited' as const);
    const apply = vi.fn();
    await correctQueuedIntensiveRecord({ correction: { reps: 8, weightKg: 37.5, rpe: 9 }, editPending, apply });
    expect(editPending).toHaveBeenCalledWith({ reps: 8, weight_kg: 37.5, rpe: 9 });
    expect(apply).toHaveBeenCalledWith({ reps: 8, weightKg: 37.5, rpe: 9 });
  });

  it.each(['in_flight', 'none'] as const)("'%s': recusa com a mensagem de sempre e não altera o registro", async (outcome) => {
    const apply = vi.fn();
    await expect(
      correctQueuedIntensiveRecord({ correction: { reps: 8 }, editPending: async () => outcome, apply }),
    ).rejects.toThrow(INTENSIVE_SET_IN_FLIGHT_ERROR);
    expect(apply).not.toHaveBeenCalled();
  });
});
