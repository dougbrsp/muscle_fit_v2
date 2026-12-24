// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { act, createElement, useReducer, useState, type Dispatch } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { FALLBACK_ADVANCED_TECHNIQUES } from '@/lib/advanced-techniques';
import {
  createIntensiveBlock,
  INTENSIVE_SCREEN_SWAP_GUARD_MS,
  intensiveReducer,
  resolveIntensiveProfile,
  type IntensiveBlockState,
  type IntensiveEvent,
  type IntensiveProfile,
} from '@/lib/workout-mode-intensive';
import { theme } from '@/theme';
import { RPE_TARGET_SCALE } from '@/lib/workout-plan-template-form';
import type { LastSessionSetsResponse } from '@/lib/workout-mode-types';
import { IntensiveBlock, type IntensiveBlockProps } from './IntensiveBlock';
import { MIN_REPS_INPUT } from './IntensiveRest';

// Dados de teste: na tela, séries, descanso e RPE-alvo vêm do perfil (servidor/espelho).
const T0 = Date.parse('2026-10-24T12:00:00Z');
const REST_S = 30;

function profileOf(code: 'fst7' | 'gvt', sets = 7): IntensiveProfile {
  const p = resolveIntensiveProfile({
    techniqueCode: code,
    catalog: FALLBACK_ADVANCED_TECHNIQUES,
    parameters: { technique_code: code, target_rpe: 10, target_reps: 12 },
    plannedSetsCount: sets,
    itemRestSeconds: REST_S,
    repsTarget: '8-12',
  });
  if (!p) throw new Error(code);
  return p;
}

let root: Root | null = null;
let host: HTMLElement;
let events: IntensiveEvent[];
let api: {
  state: IntensiveBlockState;
  dispatch: Dispatch<IntensiveEvent>;
  setHistory: (value: LastSessionSetsResponse) => void;
};

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as typeof window.matchMedia;
});

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] });
  vi.setSystemTime(T0);
  events = [];
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host?.remove();
  vi.useRealTimers();
});

async function mount(profile: IntensiveProfile, extra: Partial<IntensiveBlockProps> = {}) {
  const initial = intensiveReducer(createIntensiveBlock(profile, 45, T0), { type: 'START', now: T0 });
  function Harness() {
    const [state, raw] = useReducer(intensiveReducer, initial);
    const dispatch = (event: IntensiveEvent) => {
      events.push(event);
      raw(event);
    };
    const [previousSession, setHistory] = useState<LastSessionSetsResponse | null>(extra.previousSession ?? null);
    api = { state, dispatch, setHistory };
    return createElement(
      MantineProvider,
      { theme },
      createElement(IntensiveBlock, {
        state,
        profile,
        exerciseName: 'Crucifixo',
        equipmentName: null,
        repsTarget: profile.repsTarget,
        musclePrimary: 'Peitoral',
        nextSetNumber: state.records.length + 1,
        weightUnit: 'kg',
        loadIncrementKg: 2.5,
        dispatch,
        onRetry: () => {},
        onCorrect: async () => {},
        onFinish: () => {},
        onSkipExercise: () => {},
        ...extra,
        previousSession,
      }),
    );
  }
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(Harness));
  });
}

const $ = (selector: string) => host.querySelector<HTMLElement>(selector);
const byTestId = (id: string) => $(`[data-testid="${id}"]`);

/** Toque real: `pointerdown` e clique com ponteiro (`detail` 1). */
async function tap(el: HTMLElement | null) {
  if (!el) throw new Error('elemento ausente');
  await act(async () => {
    el.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    el.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }));
  });
}

async function advance(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms);
  });
}

const typed = (type: IntensiveEvent['type']) => events.filter((event) => event.type === type);

describe('IntensiveBlock — tela da série (#366)', () => {
  it('"Série 1 de 7" grande, carga com ajuste e "Iniciar descanso"', async () => {
    await mount(profileOf('fst7'));
    expect(byTestId('intensive-set-label')?.textContent).toBe('Série 1 de 7');
    expect(byTestId('intensive-set-label')?.tagName).toBe('H2');
    expect(document.activeElement).toBe(byTestId('intensive-set-label'));
    const load = $('[role="spinbutton"][aria-label="Carga"]');
    expect(load?.getAttribute('aria-valuenow')).toBe('45');
    expect(byTestId('intensive-start-rest')?.textContent).toContain('Iniciar descanso');
    expect(byTestId('intensive-prescribed-target')?.textContent).toContain('8-12');
  });

  it('ajustar a carga despacha ADJUST_LOAD manual com o passo do equipamento', async () => {
    await mount(profileOf('fst7'));
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap($('button[aria-label="Diminuir Carga"]'));
    expect(typed('ADJUST_LOAD')).toEqual([{ type: 'ADJUST_LOAD', kg: 42.5, source: 'manual' }]);
  });

  it('toque repetido em "Iniciar descanso" grava uma única série', async () => {
    await mount(profileOf('fst7'));
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    const button = byTestId('intensive-start-rest');
    await tap(button);
    await tap(button);
    expect(typed('START_REST')).toHaveLength(1);
    expect(typed('START_REST')[0]).toMatchObject({ setNumber: 1, restSeconds: REST_S });
    expect(api.state.records).toHaveLength(1);
    expect(api.state.phase).toBe('DESCANSO');
  });

  it('toque que começou antes da troca de tela não aciona o botão novo', async () => {
    await mount(profileOf('fst7'));
    await tap(byTestId('intensive-start-rest'));
    expect(typed('START_REST')).toHaveLength(0);
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-start-rest'));
    expect(typed('START_REST')).toHaveLength(1);
  });
});

describe('IntensiveBlock — descanso (#366)', () => {
  async function toRest(code: 'fst7' | 'gvt' = 'fst7', sets = 7) {
    await mount(profileOf(code, sets));
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-start-rest'));
  }

  it('contador do intervalo, "Alongue o músculo" (FST-7), campos com os valores iniciais e alvo à parte', async () => {
    await toRest();
    expect(byTestId('rest-clock')?.textContent).toMatch(/0?0:30/);
    expect(byTestId('intensive-stretch')?.textContent).toMatch(/Alongue o músculo Peitoral/i);
    const reps = $('[role="spinbutton"][aria-label="Repetições"]');
    const rpe = $('[role="spinbutton"][aria-label="RPE"]');
    expect(reps?.getAttribute('aria-valuenow')).toBe(String(api.state.initial.reps));
    expect(rpe?.getAttribute('aria-valuenow')).toBe('10');
    expect(byTestId('intensive-prescribed-target')?.textContent).toMatch(/8-12 reps.*RPE 10/);
    expect(document.activeElement?.id).toBe('intensive-rest-title');
    expect(document.activeElement?.textContent).toBe('Série 1 de 7 registrada');
  });

  it('GVT: mesmo fluxo, sem mensagem de alongamento', async () => {
    await toRest('gvt', 10);
    expect(byTestId('rest-clock')).not.toBeNull();
    expect(byTestId('intensive-stretch')).toBeNull();
    expect($('[role="spinbutton"][aria-label="Repetições"]')?.getAttribute('aria-valuenow')).toBe('12');
  });

  it('editar reps e RPE despacha UPDATE_RECORD do registro certo, sem parar o contador', async () => {
    await toRest();
    const key = api.state.rest!.key;
    await advance(REST_S * 1000 - 1500);
    await tap($('button[aria-label="Aumentar Repetições"]'));
    await tap($('button[aria-label="Diminuir RPE"]'));
    expect(typed('UPDATE_RECORD')).toEqual([
      { type: 'UPDATE_RECORD', clientKey: key, reps: api.state.initial.reps + 1 },
      { type: 'UPDATE_RECORD', clientKey: key, rpe: 9.5 },
    ]);
    expect(api.state.phase).toBe('DESCANSO');
    expect(byTestId('rest-clock')?.textContent).toMatch(/0?0:0[12]/);
  });

  it('ao zerar: REST_EXPIRED do descanso atual e a próxima série aparece sozinha, com a edição preservada', async () => {
    await toRest();
    const key = api.state.rest!.key;
    await advance(REST_S * 1000 - 1000);
    const plus = $('button[aria-label="Aumentar Repetições"]');
    await tap(plus);
    // Dedo encosta na tela do descanso nos segundos finais e só solta depois da troca.
    await act(async () => {
      plus!.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    });
    await advance(1500);
    expect(typed('REST_EXPIRED').length).toBeGreaterThanOrEqual(1);
    expect(typed('REST_EXPIRED')[0]).toMatchObject({ restKey: key });
    expect(api.state.phase).toBe('SERIE_EM_EXECUCAO');
    expect(byTestId('intensive-set-label')?.textContent).toBe('Série 2 de 7');
    expect(api.state.records[0].reps).toBe(api.state.initial.reps + 1);
    expect(document.activeElement).toBe(byTestId('intensive-set-label'));
    // O clique desse toque cai no botão novo: não grava a série 2.
    await act(async () => {
      byTestId('intensive-start-rest')!.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }));
    });
    expect(typed('START_REST')).toHaveLength(1);
    // Teclado (clique sem ponteiro) continua valendo.
    await act(async () => {
      byTestId('intensive-start-rest')!.click();
    });
    expect(typed('START_REST')).toHaveLength(2);
  });

  it('"Pular descanso" despacha SKIP_REST', async () => {
    await toRest();
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('rest-primary-cta'));
    expect(typed('SKIP_REST')).toHaveLength(1);
    expect(byTestId('intensive-set-label')?.textContent).toBe('Série 2 de 7');
  });

  it('última série: "Iniciar descanso" leva à gravação pendente e, gravado, à revisão', async () => {
    await toRest('fst7', 2);
    await advance(REST_S * 1000 + 1000);
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-start-rest'));
    expect(api.state.phase).toBe('REGISTRO_PENDENTE');
    expect(byTestId('intensive-registering')).not.toBeNull();
    await act(async () => {
      for (const record of api.state.records) api.dispatch({ type: 'SAVE_OK', clientKey: record.clientKey, revision: record.revision });
    });
    expect(byTestId('intensive-review')).not.toBeNull();
    expect(byTestId('intensive-review-row-2')?.textContent).toContain('RPE 10');
  });
});

describe('IntensiveBlock — sessão anterior no descanso (#661)', () => {
  const history = (count: number): LastSessionSetsResponse => ({
    item: {
      activity_id: 1,
      local_date: '2026-10-17',
      sets: Array.from({ length: count }, (_, i) => ({ set_number: i + 1, reps: 10, weight_kg: 40, rpe: 9 })),
    },
  });
  async function toRest(code: 'fst7' | 'gvt', previousSession: LastSessionSetsResponse | null) {
    // nextSetNumber físico deslocado (aquecimentos): o destaque não pode segui-lo.
    await mount(profileOf(code, 10), { previousSession, nextSetNumber: 4 });
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-start-rest'));
  }
  const panel = () => byTestId('intensive-previous-session');

  it('GVT: data, total, séries na ordem e a próxima a executar destacada', async () => {
    await toRest('gvt', history(10));
    expect(panel()?.querySelector('h3')?.textContent).toBe('Treino anterior · 17/10/2026 · 100 reps');
    expect(panel()?.querySelectorAll('li')).toHaveLength(10);
    const current = panel()?.querySelectorAll('[aria-current="true"]');
    expect(current).toHaveLength(1);
    expect(current?.[0].textContent).toBe('2ª 10 x 40kg@RPE9');
  });

  it('GVT: a lista fica dentro do card, depois de Repetições e RPE', async () => {
    await toRest('gvt', history(10));
    const fields = byTestId('intensive-record-fields')!;
    expect(byTestId('intensive-rest-panel')?.contains(panel())).toBe(true);
    expect(fields.compareDocumentPosition(panel()!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('GVT: sessão anterior com menos séries não destaca nenhuma', async () => {
    await toRest('gvt', history(1));
    expect(panel()).not.toBeNull();
    expect(panel()?.querySelector('[aria-current]')).toBeNull();
  });

  it('sem histórico não renderiza nada; FST-7 também não', async () => {
    await toRest('gvt', null);
    expect(panel()).toBeNull();
    await act(async () => api.setHistory({ item: null }));
    expect(panel()).toBeNull();
    await act(async () => root?.unmount());
    host.remove();
    await toRest('fst7', history(10));
    expect(panel()).toBeNull();
  });

  it('histórico chegando no meio do descanso não mexe no cronômetro, no foco nem na edição', async () => {
    await toRest('gvt', null);
    await advance(10_000);
    const reps = $('[role="spinbutton"][aria-label="Repetições"]')!;
    await act(async () => {
      reps.focus();
      reps.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
    });
    const edited = reps.getAttribute('aria-valuenow');
    expect(edited).toBe('13');
    expect(byTestId('rest-clock')?.textContent).toMatch(/0?0:20/);
    const eventCount = events.length;
    await act(async () => api.setHistory(history(10)));
    expect(panel()).not.toBeNull();
    expect($('[role="spinbutton"][aria-label="Repetições"]')).toBe(reps);
    expect(document.activeElement).toBe(reps);
    expect(reps.getAttribute('aria-valuenow')).toBe(edited);
    expect(byTestId('rest-clock')?.textContent).toMatch(/0?0:20/);
    expect(events).toHaveLength(eventCount);
    await advance(5_000);
    expect(byTestId('rest-clock')?.textContent).toMatch(/0?0:15/);
  });
});

describe('IntensiveBlock — limites de entrada e toque duplo (#366)', () => {
  it('reps no mínimo: o "−" fica desabilitado (não emite 0 calado)', async () => {
    await mount(profileOf('fst7'));
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-start-rest'));
    const key = api.state.rest!.key;
    await act(async () => {
      api.dispatch({ type: 'UPDATE_RECORD', clientKey: key, reps: MIN_REPS_INPUT });
    });
    const minus = $('button[aria-label="Diminuir Repetições"]') as HTMLButtonElement;
    expect(minus.disabled).toBe(true);
    expect(($('button[aria-label="Aumentar Repetições"]') as HTMLButtonElement).disabled).toBe(false);
  });

  it('revisão: RPE fora da escala não é enviado e a pessoa vê o motivo', async () => {
    const onCorrect = vi.fn(async () => {});
    await mount(profileOf('fst7', 2), { onCorrect });
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-start-rest'));
    await advance(REST_S * 1000 + 1000);
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-start-rest'));
    await act(async () => {
      for (const record of api.state.records) api.dispatch({ type: 'SAVE_OK', clientKey: record.clientKey, revision: record.revision });
    });
    await tap($('button[aria-label="Corrigir série 1"]'));
    const input = $('input[aria-label="RPE da série 1"]') as HTMLInputElement;
    expect(input.max).toBe(String(RPE_TARGET_SCALE.max));
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
      setter.call(input, String(RPE_TARGET_SCALE.max + 1));
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await tap($('[data-testid="intensive-review-editor"] button'));
    expect(onCorrect).not.toHaveBeenCalled();
    expect(byTestId('intensive-review-editor')?.querySelector('[role="alert"]')).not.toBeNull();
  });

  it('toque duplo em "Pular série" pula uma série só', async () => {
    await mount(profileOf('fst7'));
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    const skip = byTestId('intensive-skip-set');
    await tap(skip);
    await tap(skip);
    expect(typed('SKIP_SET')).toHaveLength(1);
    expect(api.state.skipped).toEqual([1]);
    expect(byTestId('intensive-set-label')?.textContent).toBe('Série 2 de 7');
  });
});

describe('IntensiveBlock — técnica concluída (#366)', () => {
  it('TECNICA_CONCLUIDA com a atividade ainda sem atualizar (offline): aviso de conclusão, não tela em branco', async () => {
    await mount(profileOf('fst7'));
    await act(async () => {
      api.dispatch({ type: 'END_TECHNIQUE', now: T0 + 1000 });
    });
    expect(api.state.phase).toBe('TECNICA_CONCLUIDA');
    const done = byTestId('intensive-technique-done');
    expect(done?.getAttribute('role')).toBe('status');
    expect(done?.textContent).toContain('Técnica concluída');
  });
});
