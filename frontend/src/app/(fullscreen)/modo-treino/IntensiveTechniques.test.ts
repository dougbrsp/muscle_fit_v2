// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { act, createElement, useReducer, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { FALLBACK_ADVANCED_TECHNIQUES } from '@/lib/advanced-techniques';
import {
  createIntensiveBlock,
  createIntensiveStages,
  INTENSIVE_SCREEN_SWAP_GUARD_MS,
  initialPauseKey,
  intensiveStagePlannedLoad,
  intensiveStagesHoldItem,
  intensiveStagesReducer,
  restoreIntensiveStages,
  quickAdjustOptions,
  quickAdjustPlannedKg,
  resolveIntensiveProfile,
  type IntensiveBlockState,
  type IntensiveProfile,
  type IntensiveSetRecord,
  type IntensiveStagesEvent,
  type IntensiveStagesState,
} from '@/lib/workout-mode-intensive';
import { theme } from '@/theme';
import {
  applicationLoadSourceText,
  IntensiveApplicationCard,
  STAGES_END_WAIT_MS,
  stagesEndReleased,
  stagesEndPending,
  stagesExitEvents,
  stagesRecordsLeft,
  type HeldStagesState,
} from './IntensiveApplicationCard';
import { IntensiveBlock } from './IntensiveBlock';
import { IntensivePrescribedTarget } from './IntensiveRest';
import { IntensiveReview } from './IntensiveReview';
import { IntensiveStageRest } from './IntensiveStageRest';
import { PendingRepsFinishPanel } from './PendingRepsFinishModal';
import { signalTimerFinished } from './timer-feedback';

vi.mock('./timer-feedback', () => ({ signalTimerFinished: vi.fn() }));

// Dados de teste: na tela, etapas, pausa e RPE-alvo vêm do perfil (servidor/espelho).
const T0 = Date.parse('2026-10-24T12:00:00Z');
const PAUSE_S = 15;
const noop = () => {};

function render(element: ReactElement): string {
  return renderToStaticMarkup(createElement(MantineProvider, { theme }, element)).replace(/<style[^>]*>[\s\S]*?<\/style>/g, '');
}

function profileOf(code: string, parameters: Record<string, unknown> = {}): IntensiveProfile {
  const p = resolveIntensiveProfile({
    techniqueCode: code,
    catalog: FALLBACK_ADVANCED_TECHNIQUES,
    parameters: { technique_code: code, target_rpe: 10, ...parameters },
    plannedSetsCount: 3,
    itemRestSeconds: 90,
  });
  if (!p) throw new Error(code);
  return p;
}

let root: Root | null = null;
let host: HTMLElement;
let events: IntensiveStagesEvent[];
let current: IntensiveStagesState;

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
  vi.mocked(signalTimerFinished).mockClear();
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host?.remove();
  vi.useRealTimers();
});

async function mountInto(element: () => ReactElement) {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(() => createElement(MantineProvider, { theme }, element())));
  });
}

async function mountStages(
  profile: IntensiveProfile,
  totalStages = 2,
  options: {
    initialPauseSeconds?: number;
    initialPauseStartedAt?: number;
    onSkipApplication?: (event: IntensiveStagesEvent) => void;
    pauseSignal?: { openedAt: number; done: Set<string> };
  } = {},
) {
  const initial = createIntensiveStages({
    profile,
    anchorSetNumber: 4,
    totalStages,
    now: T0,
    initialPauseSeconds: options.initialPauseSeconds,
    initialPauseStartedAt: options.initialPauseStartedAt,
  });
  function Harness() {
    const [state, raw] = useReducer(intensiveStagesReducer, initial);
    current = state;
    const stageKey = `x#${state.currentStage}`;
    return createElement(IntensiveApplicationCard, {
      state,
      profile,
      planned: intensiveStagePlannedLoad(state, { profile, protocolKg: 40, key: stageKey }),
      stageKey,
      nextSetNumber: 5 + state.records.length,
      weightUnit: 'kg',
      loadIncrementKg: 2.5,
      dispatch: (event: IntensiveStagesEvent) => {
        events.push(event);
        raw(event);
      },
      onRetry: noop,
      onSkipApplication: options.onSkipApplication,
      pauseSignal: options.pauseSignal,
    });
  }
  await mountInto(() => createElement(Harness));
}

const byTestId = (id: string) => host.querySelector<HTMLElement>(`[data-testid="${id}"]`);
// O CTA é achado pelo papel (botão com aquele rótulo), não pela posição: os ícones vêm antes no DOM.
const barButton = (name: string) =>
  Array.from(host.querySelectorAll<HTMLElement>('[data-testid="workout-action-bar"] button')).find(
    (button) => button.textContent === name,
  ) ?? null;
const typed = (type: IntensiveStagesEvent['type']) => events.filter((event) => event.type === type);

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

const confirmButton = () => byTestId('intensive-stage-confirm');
const completeButton = () => byTestId('intensive-application-complete') as HTMLButtonElement | null;
const label = () => byTestId('intensive-application-label')?.textContent;
const frameLabel = () => byTestId('technique-label')?.textContent;

/** Toque depois da janela anti-toque-fantasma da troca de tela. */
async function settleAndTap(el: () => HTMLElement | null) {
  await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
  await tap(el());
}

/** Lança `reps` pelo "+" e conclui a etapa. */
async function launch(reps: number) {
  await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
  for (let i = 0; i < reps; i += 1) await tap(host.querySelector('button[aria-label="Aumentar Repetições"]'));
  const done = completeButton();
  await tap(done);
  return done;
}

describe('IntensiveApplicationCard — rest-pause com pausa', () => {
  it('"Mini-bloco 1 de 2": reps vazias travam o "Concluir", um evento só com o lançado, e a pausa espera o toque', async () => {
    const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
    await mountStages(profile);
    expect(label()).toBe('Mini-bloco 1 de 2');
    expect(frameLabel()).toBe('Rest-pause · mini-bloco 1 de 2');
    expect(byTestId('technique-frame')?.getAttribute('aria-hidden')).toBe('true');
    expect(host.querySelector('[role="spinbutton"][aria-label="Carga do mini-bloco"]')?.getAttribute('aria-valuenow')).toBe('40');
    expect(byTestId('intensive-stretch')).toBeNull();
    // Nada inventado: campo vazio, RPE sugerido com o alvo, botão travado com o porquê.
    const inputs = [...byTestId('intensive-stage-entry')!.querySelectorAll('input')].map((input) => input.value);
    expect(inputs).toEqual(['', '10']);
    expect(completeButton()?.disabled).toBe(true);
    expect(byTestId('intensive-reps-hint')?.textContent).toContain('repetições');
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(completeButton());
    expect(typed('COMPLETE_STAGE')).toHaveLength(0);

    // Toque repetido no mesmo botão: um evento só.
    await tap(await launch(4));
    expect(typed('COMPLETE_STAGE')).toHaveLength(1);
    expect(typed('COMPLETE_STAGE')[0]).toMatchObject({ setNumber: 5, pauseSeconds: PAUSE_S, planned: { kg: 40 }, reps: 4, rpe: 10 });
    expect(current.records[0]).toMatchObject({ reps: 4, rpe: 10, weightKg: 40, revision: 0 });
    expect(byTestId('intensive-pause-remaining')?.textContent).toBe(`0:${PAUSE_S}`);
    expect(frameLabel()).toBe('Rest-pause · pausa · mini-bloco 2 de 2');
    expect(confirmButton()?.textContent).toContain('Iniciar agora');
    expect(host.textContent).not.toMatch(/alongue/i);
    // O registro segue corrigível durante a pausa.
    await settleAndTap(() => host.querySelector('button[aria-label="Aumentar Repetições"]'));
    expect(typed('UPDATE_RECORD')[0]).toMatchObject({ clientKey: current.records[0].clientKey, reps: 5 });
    await advance(PAUSE_S * 2000);
    expect(typed('PAUSE_EXPIRED')).toHaveLength(0);
    expect(signalTimerFinished).toHaveBeenCalledTimes(1);
    expect(byTestId('intensive-pause-remaining')?.textContent).toBe('Pronto');
    expect(confirmButton()?.textContent).toContain('Iniciar mini-bloco 2 de 2');
    await tap(confirmButton());
    expect(label()).toBe('Mini-bloco 2 de 2');
  });

  it('fim: "Concluir" ou "Mais um mini-bloco"; a pausa extra avisa uma vez e a etapa 3 abre no toque', async () => {
    const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
    await mountStages(profile, 1);
    await launch(3);
    expect(confirmButton()?.textContent).toBe('Concluir');
    expect(byTestId('intensive-pause')).toBeNull();
    expect(byTestId('intensive-record-fields')).not.toBeNull();
    await settleAndTap(() => byTestId('intensive-stage-add'));
    expect(typed('ADD_STAGE')[0]).toMatchObject({ pauseSeconds: PAUSE_S });
    expect(byTestId('intensive-stage-add')).toBeNull();
    expect(confirmButton()?.textContent).toContain('Iniciar agora');
    await advance(PAUSE_S * 1000);
    expect(signalTimerFinished).toHaveBeenCalledTimes(1);
    await tap(confirmButton());
    expect(label()).toBe('Mini-bloco 2 de 2');
    expect(intensiveStagesHoldItem(current, 1)).toBe(true);
    await launch(2);
    await settleAndTap(confirmButton);
    expect(current.phase).toBe('CONCLUIDA');
    expect(byTestId('technique-frame')).toBeNull();
    expect(current.records.map((record) => record.reps)).toEqual([3, 2]);
  });

  it('pausa extra pedida já vencida: abre pronta, sem sinal', async () => {
    await mountStages(profileOf('rest_pause', { pause_seconds: PAUSE_S }), 1, { pauseSignal: { openedAt: T0, done: new Set() } });
    await launch(1);
    await advance(PAUSE_S * 2000);
    await tap(byTestId('intensive-stage-add'));
    await advance(1000);
    expect(byTestId('intensive-pause-remaining')?.textContent).toBe('Pronto');
    expect(signalTimerFinished).not.toHaveBeenCalled();
  });
});

describe('IntensiveApplicationCard — pausa antes do 1º mini-bloco (PAUSA_INICIAL)', () => {
  it('aparece sem registro editável, avisa uma única vez ao zerar e espera o toque', async () => {
    const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
    await mountStages(profile, 2, { initialPauseSeconds: PAUSE_S });
    expect(current.phase).toBe('PAUSA_INICIAL');
    expect(byTestId('intensive-stage-rest')).not.toBeNull();
    expect(byTestId('intensive-record-fields')).toBeNull();
    expect(byTestId('intensive-pause-remaining')?.textContent).toBe(`0:${PAUSE_S}`);
    expect(byTestId('intensive-pause')?.textContent).toContain('Próximo: Mini-bloco 1 de 2');
    // Toque colado na troca de tela não pula a pausa.
    await tap(confirmButton());
    expect(typed('CONFIRM_STAGE')).toHaveLength(0);
    await advance(PAUSE_S * 3000);
    expect(signalTimerFinished).toHaveBeenCalledTimes(1);
    expect(typed('PAUSE_EXPIRED')).toHaveLength(0);
    expect(current.phase).toBe('PAUSA_INICIAL');
    await tap(confirmButton());
    expect(label()).toBe('Mini-bloco 1 de 2');
    expect(current.records).toHaveLength(0);
  });

  it('aberta com a pausa já vencida: "pronta", sem tocar o sinal de novo', async () => {
    await mountStages(profileOf('rest_pause', { pause_seconds: PAUSE_S }), 2, {
      initialPauseSeconds: PAUSE_S,
      initialPauseStartedAt: T0 - PAUSE_S * 2000,
    });
    await advance(2000);
    expect(byTestId('intensive-pause-remaining')?.textContent).toBe('Pronto');
    expect(confirmButton()?.textContent).toContain('Iniciar mini-bloco 1 de 2');
    expect(signalTimerFinished).not.toHaveBeenCalled();
  });

  it.each([
    ['iniciada nesta abertura (a série demorou a salvar): avisa uma vez', T0 - PAUSE_S * 3000, 1],
    ['anterior a esta abertura (tela recarregada): não avisa', T0, 0],
  ])('pausa já vencida e %s', async (_name, openedAt, calls) => {
    await mountStages(profileOf('rest_pause', { pause_seconds: PAUSE_S }), 2, {
      initialPauseSeconds: PAUSE_S,
      initialPauseStartedAt: T0 - PAUSE_S * 2000,
      pauseSignal: { openedAt, done: new Set() },
    });
    await advance(2000);
    expect(signalTimerFinished).toHaveBeenCalledTimes(calls);
    expect(byTestId('intensive-pause-remaining')?.getAttribute('aria-label')).toBe('Pausa concluída');
  });

  it('"Iniciar agora" segue sem esperar (CONFIRM_STAGE) e o sinal não toca depois', async () => {
    await mountStages(profileOf('rest_pause', { pause_seconds: PAUSE_S }), 2, { initialPauseSeconds: PAUSE_S });
    await settleAndTap(confirmButton);
    expect(typed('CONFIRM_STAGE')).toHaveLength(1);
    expect(current.phase).toBe('ETAPA');
    await advance(PAUSE_S * 1000);
    expect(signalTimerFinished).not.toHaveBeenCalled();
  });
});

describe('IntensiveApplicationCard — séries parciais', () => {
  it('a 1ª abre na hora, há pausa entre elas e a última conclui direto', async () => {
    const profile = profileOf('partial_reps', { pause_seconds: PAUSE_S });
    await mountStages(profile);
    expect(label()).toBe('Série parcial 1 de 2');
    expect(frameLabel()).toBe('Parciais · série 1 de 2');
    expect(host.querySelector('[role="spinbutton"][aria-label="Carga da série parcial"]')).not.toBeNull();
    await launch(5);
    await advance(PAUSE_S * 1000);
    expect(confirmButton()?.textContent).toContain('Iniciar série parcial 2 de 2');
    await tap(confirmButton());
    await launch(4);
    expect(current.phase).toBe('CONCLUIDA');
    expect(byTestId('intensive-stage-add')).toBeNull();
    expect(byTestId('intensive-stages-done')?.textContent).toContain('Seguindo');
  });

  it('último registro recusado: a tela diz o que falta e oferece "Tentar de novo"', async () => {
    const profile = profileOf('partial_reps');
    const failed: string[] = [];
    let state = createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 1, now: T0 });
    state = intensiveStagesReducer(state, {
      type: 'COMPLETE_STAGE', clientKey: 'e1', setNumber: 5, now: T0, planned: { kg: 40, source: null }, pauseSeconds: null, reps: 3,
    });
    state = intensiveStagesReducer(state, { type: 'SAVE_FAILED', clientKey: 'e1', error: 'recusado' });
    await mountInto(() =>
      createElement(IntensiveApplicationCard, {
        state,
        profile,
        planned: { kg: 40, source: null },
        stageKey: 'x#2',
        nextSetNumber: 6,
        weightUnit: 'kg',
        loadIncrementKg: 2.5,
        dispatch: noop,
        onRetry: (clientKey) => failed.push(clientKey),
      }),
    );
    expect(byTestId('intensive-stages-done')?.textContent).toContain('Falta salvar');
    await tap(barButton('Tentar de novo'));
    expect(failed).toEqual(['e1']);
  });
});

describe('IntensiveApplicationCard — espera longa pelo último registro', () => {
  it('só depois do tempo de tela oferece "Seguir sem esperar"', async () => {
    const profile = profileOf('partial_reps');
    let state = createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 1, now: T0 });
    state = intensiveStagesReducer(state, {
      type: 'COMPLETE_STAGE', clientKey: 'e1', setNumber: 5, now: T0, planned: { kg: 40, source: null }, pauseSeconds: null, reps: 3,
    });
    const onStopWaiting = vi.fn();
    await mountInto(() =>
      createElement(IntensiveApplicationCard, {
        state: { ...state, endPending: true } as HeldStagesState,
        profile,
        planned: { kg: 40, source: null },
        stageKey: 'x#2',
        nextSetNumber: 6,
        weightUnit: 'kg',
        loadIncrementKg: 2.5,
        dispatch: noop,
        onRetry: noop,
        onStopWaiting,
      }),
    );
    const primary = () => barButton('Seguir sem esperar');
    await advance(STAGES_END_WAIT_MS - 1);
    expect(host.querySelector('[data-testid="workout-action-bar"] button')).toBeNull();
    await advance(1);
    expect(byTestId('intensive-stages-done')?.textContent).toContain('ainda está sendo salvo');
    expect(primary()?.textContent).toContain('Seguir sem esperar');
    await tap(primary());
    expect(onStopWaiting).toHaveBeenCalledTimes(1);
  });
});

describe('IntensiveApplicationCard — RPE apagado na etapa guiada', () => {
  it('a pausa mostra o campo de RPE, que corrige o registro (etapa não tem revisão)', async () => {
    await mountStages(profileOf('rest_pause', { pause_seconds: PAUSE_S }));
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    const rpe = byTestId('intensive-stage-entry')!.querySelectorAll('input')[1];
    const type = async (input: HTMLInputElement, value: string) => {
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value);
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
    };
    await type(rpe, '');
    await launch(2);
    expect(current.records[0].rpe).toBeNull();
    expect(byTestId('intensive-rpe-empty')).toBeNull();
    const field = byTestId('intensive-record-fields')!.querySelector('input')!;
    await type(field, '8.5');
    expect(current.records[0].rpe).toBe(8.5);
    // O mesmo campo segue na tela depois de preenchido.
    expect(byTestId('intensive-record-fields')!.querySelector('input')).toBe(field);
  });
});

describe('alvo da etapa', () => {
  it('guiada: o RPE-alvo ou a falha, sem a faixa da série de trabalho; drop set, FST-7 e GVT seguem com o alvo prescrito', () => {
    const text = (code: string, targetRpe: number | null) =>
      render(createElement(IntensivePrescribedTarget, { profile: { ...profileOf(code), repsTarget: '8-12', targetRpe } }))
        .replace(/<[^>]+>/g, '');
    expect(text('rest_pause', 9)).toBe('Alvo da etapa: RPE 9');
    expect(text('partial_reps', null)).toBe('Alvo: até a falha');
    for (const code of ['drop_set', 'fst7', 'gvt']) expect(text(code, 9)).toBe('Alvo prescrito: 8-12 reps · RPE 9');
  });
});

describe('fim do exercício e saída além da ficha', () => {
  const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
  const run = (state: IntensiveStagesState, ...list: IntensiveStagesEvent[]) => list.reduce(intensiveStagesReducer, state);
  const complete = (key: string): IntensiveStagesEvent => ({
    type: 'COMPLETE_STAGE', clientKey: key, setNumber: 5, now: T0, planned: { kg: 40, source: null }, pauseSeconds: PAUSE_S, reps: 3,
  });
  const reload = (state: IntensiveStagesState) => restoreIntensiveStages(JSON.parse(JSON.stringify({ x: state }))).x;
  const sheetEnd = () => run(createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 1, now: T0 }), complete('e1'));
  const extraPause = () => run(sheetEnd(), { type: 'ADD_STAGE', now: T0, pauseSeconds: PAUSE_S });
  const extraRunning = () => run(extraPause(), { type: 'CONFIRM_STAGE', now: T0 });

  it('fim liberado sem esperar: conta como feito só concluída e sem registro recusado', () => {
    const done = run(sheetEnd(), { type: 'CONFIRM_STAGE', now: T0 });
    const released: HeldStagesState = { ...done, endReleased: true };
    expect(stagesEndReleased(released)).toBe(true);
    expect(stagesEndReleased(done)).toBe(false);
    expect(stagesEndReleased({ ...released, phase: 'ETAPA' } as HeldStagesState)).toBe(false);
    const refused = intensiveStagesReducer(released, { type: 'SAVE_FAILED', clientKey: 'e1', error: 'recusado' });
    expect(stagesEndReleased(refused)).toBe(false);
  });

  it('o resumo só depois de todo registro gravado ou na fila', () => {
    const { records } = sheetEnd();
    expect(stagesRecordsLeft(records, new Set())).toBe(false);
    expect(stagesRecordsLeft(records, new Set(['e1']))).toBe(true);
    expect(stagesRecordsLeft([{ clientKey: 'e1', sync: 'saved' }], new Set())).toBe(true);
    expect(stagesRecordsLeft([], new Set())).toBe(true);
  });

  const start = () => createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 3, now: T0, initialPauseSeconds: PAUSE_S });
  const firstStage = () => run(start(), { type: 'CONFIRM_STAGE', now: T0 });

  it.each([
    ['pausa inicial', start, 0],
    ['1ª etapa', firstStage, 0],
    ['pausa no meio', () => run(firstStage(), complete('e1')), 1],
    ['fim da ficha', sheetEnd, 1],
    ['pausa extra', extraPause, 1],
    ['etapa extra', extraRunning, 1],
    ['etapa extra recarregada', () => reload(extraRunning()), 1],
  ])('"Encerrar" na %s: conclui sem gravar etapa', (_name, make, records) => {
    const state = make();
    const done = run(state, ...stagesExitEvents(state, T0));
    expect(done.phase).toBe('CONCLUIDA');
    expect(done.records).toHaveLength(records);
    expect(intensiveStagesHoldItem(done, 3)).toBe(false);
  });

  it('o fim pendente vai salvo com as etapas: vale depois de recarregar', () => {
    const held: HeldStagesState = { ...sheetEnd(), endPending: true };
    expect(stagesEndPending(reload(held))).toBe(true);
    expect(stagesEndPending(reload(sheetEnd()))).toBe(false);
    expect(stagesEndPending(undefined)).toBe(false);
  });
});

describe('IntensiveApplicationCard — ajuste rápido por fadiga na etapa', () => {
  it('botões do espelho despacham ADJUST_STAGE_LOAD (fadiga) na chave da etapa; Desfazer volta', async () => {
    const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
    await mountStages(profile);
    const [first] = quickAdjustOptions('kg', 2.5);
    expect(byTestId('quick-load-adjustment')).not.toBeNull();
    expect(byTestId('quick-adjust-undo')?.hasAttribute('disabled')).toBe(true);
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId(`quick-adjust-${first.action}`));
    const expected = quickAdjustPlannedKg({ plannedKg: 40, unit: 'kg', loadIncrementKg: 2.5, action: first.action });
    expect(typed('ADJUST_STAGE_LOAD')).toEqual([expect.objectContaining({ key: 'x#1', kg: expected, source: 'fatigue' })]);
    expect(byTestId('intensive-application-source')?.textContent).toBe('redução extra por fadiga');
    expect(byTestId('quick-adjust-undo')?.hasAttribute('disabled')).toBe(false);
    await tap(byTestId('quick-adjust-undo'));
    expect(typed('UNDO_STAGE_LOAD')).toEqual([expect.objectContaining({ key: 'x#1' })]);
    expect(current.adjustment?.planned.kg).toBe(40);
  });
});

describe('IntensiveApplicationCard — drop set sem pausa', () => {
  it('"Drop 1 de 2", origem do protocolo, transição com registro e confirmação para o próximo drop', async () => {
    const profile = profileOf('drop_set');
    await mountStages(profile);
    expect(byTestId('intensive-application-label')?.textContent).toBe('Drop 1 de 2');
    expect(byTestId('intensive-application-source')?.textContent).toBe('redução prevista pelo protocolo');
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-application-complete'));
    expect(byTestId('intensive-pause')).toBeNull();
    expect(host.querySelector('[role="spinbutton"][aria-label="RPE"]')?.getAttribute('aria-valuenow')).toBe('10');
    expect(byTestId('intensive-stage-confirm')?.textContent).toContain('Confirmar e seguir');
    // Toque colado na troca não confirma.
    await tap(byTestId('intensive-stage-confirm'));
    expect(typed('CONFIRM_STAGE')).toHaveLength(0);
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-stage-confirm'));
    expect(byTestId('intensive-application-label')?.textContent).toBe('Drop 2 de 2');
    // Última etapa: confirma e conclui (CONCLUIDA não desenha nada; a tela dona segue).
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-application-complete'));
    expect(byTestId('intensive-stage-confirm')?.textContent).toContain('Confirmar e concluir');
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-stage-confirm'));
    expect(current.phase).toBe('CONCLUIDA');
    expect(byTestId('intensive-application')).toBeNull();
    // Sem tela em branco enquanto a dona não segue (ex.: offline).
    expect(byTestId('intensive-stages-done')?.textContent).toContain('Técnica concluída');
  });

  it('"Pular drop" despacha SKIP_STAGE com a fase e a etapa da tela, sem criar registro', async () => {
    await mountStages(profileOf('drop_set'));
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-skip-application'));
    expect(typed('SKIP_STAGE')).toEqual([expect.objectContaining({ phase: 'ETAPA', stage: 1 })]);
    expect(current.records).toHaveLength(0);
    expect(byTestId('intensive-application-label')?.textContent).toBe('Drop 2 de 2');
    // Evento repetido da tela antiga (etapa 1) é ignorado pelo reducer.
    const stale = typed('SKIP_STAGE')[0];
    expect(intensiveStagesReducer(current, stale)).toBe(current);
  });

  it('com onSkipApplication: o handler recebe o SKIP_STAGE pronto e o card não despacha sozinho', async () => {
    const received: IntensiveStagesEvent[] = [];
    await mountStages(profileOf('drop_set'), 2, { onSkipApplication: (event) => received.push(event) });
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-skip-application'));
    expect(received).toEqual([expect.objectContaining({ type: 'SKIP_STAGE', phase: 'ETAPA', stage: 1 })]);
    expect(typed('SKIP_STAGE')).toHaveLength(0);
  });

  it('rótulos da origem da carga', () => {
    expect(applicationLoadSourceText('fatigue')).toBe('redução extra por fadiga');
    expect(applicationLoadSourceText(null)).toBeNull();
  });
});

describe('IntensiveStageRest — concordância do título', () => {
  it.each([
    ['rest_pause', 'Mini-bloco 1 de 2 registrado'],
    ['drop_set', 'Drop 1 de 2 registrado'],
    ['partial_reps', 'Série parcial 1 de 2 registrada'],
    ['forced_reps', 'Repetição extra 1 de 2 registrada'],
  ])('%s: "%s"', (code, title) => {
    const profile = profileOf(code);
    const state = intensiveStagesReducer(createIntensiveStages({ profile, anchorSetNumber: 4, totalStages: 2, now: T0 }), {
      type: 'COMPLETE_STAGE', clientKey: 'e1', setNumber: 5, now: T0, planned: { kg: 40, source: null }, pauseSeconds: null, reps: 3,
    });
    expect(render(createElement(IntensiveStageRest, { state, profile, dispatch: noop }))).toContain(`${title}</h2>`);
  });
});

describe('família além da falha — reps extras', () => {
  it('a última série mostra o contador e o START_REST leva as extras', async () => {
    const profile = profileOf('forced_reps');
    const state: IntensiveBlockState = { ...createIntensiveBlock(profile, 40, T0), currentSet: 3 };
    expect(state.phase).toBe('SERIE_EM_EXECUCAO');
    const dispatched: unknown[] = [];
    await mountInto(() =>
      createElement(IntensiveBlock, {
        state,
        profile,
        exerciseName: 'Supino',
        equipmentName: null,
        repsTarget: null,
        musclePrimary: null,
        nextSetNumber: 7,
        weightUnit: 'kg',
        loadIncrementKg: 2.5,
        dispatch: (event) => dispatched.push(event),
        onRetry: noop,
        onCorrect: async () => {},
        onFinish: noop,
        onSkipExercise: noop,
      }),
    );
    expect(byTestId('intensive-extra-reps')).not.toBeNull();
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(byTestId('intensive-extra-reps-add'));
    await tap(byTestId('intensive-start-rest'));
    expect(dispatched[0]).toMatchObject({ type: 'START_REST', setNumber: 7, extraReps: 1 });
  });
});

describe('IntensiveReview — registros', () => {
  const record = (index: number, reps: number | null): IntensiveSetRecord => ({
    index,
    setNumber: index,
    clientKey: `k${index}`,
    reps,
    rpe: reps == null ? null : 10,
    weightKg: 40,
    plannedKg: 40,
    loadAdjustSource: null,
    completedAt: '2026-10-24T12:00:00Z',
    sync: 'saved',
    error: null,
    revision: 0,
    sentRevision: 0,
  });

  it('registro antigo com reps pendentes continua exibido como pendente', () => {
    const profile = profileOf('forced_reps');
    const state: IntensiveBlockState = {
      ...createIntensiveBlock(profile, 40, T0),
      phase: 'REVISAO_FINAL',
      records: [record(1, 12), record(2, null)],
    };
    const html = render(
      createElement(IntensiveReview, { state, profile, weightUnit: 'kg', onCorrect: async () => {}, onRetry: noop, onFinish: noop }),
    );
    expect(html).toContain('A série 2 está sem repetições');
    expect(html).toMatch(/data-testid="intensive-review-row-2"[^>]*>[\s\S]*Pendente/);
    expect(html).toContain('RPE 10');
    expect(html).toContain('com 1 pendente');
  });
});

describe('PendingRepsFinishPanel — confirmação antes de finalizar', () => {
  const items = [
    { exerciseId: 11, exerciseName: 'Crucifixo', setNumber: 4, setType: 'working', weightKg: 45, label: 'série 4' },
    { exerciseId: 11, exerciseName: 'Crucifixo', setNumber: 6, setType: 'rest_pause', weightKg: 35, label: 'série 2 · mini-bloco 2' },
  ];

  it('lista compacta com confirmação por série e "Finalizar mesmo assim"', () => {
    const html = render(
      createElement(PendingRepsFinishPanel, {
        items,
        weightUnit: 'kg',
        finishing: false,
        onConfirm: async () => {},
        onFinish: noop,
        onCancel: noop,
      }),
    );
    expect(html).toContain('2 séries com repetições pendentes');
    expect(html.match(/data-testid="pending-reps-row"/g)).toHaveLength(2);
    expect(html).toContain('Crucifixo · série 4 · 45 kg');
    expect(html).toContain('Crucifixo · série 2 · mini-bloco 2 · 35 kg');
    expect(html).toContain('aria-label="Repetições de Crucifixo, série 2 · mini-bloco 2"');
    expect(html).toContain('data-testid="pending-reps-confirm"');
    expect(html).toContain('Finalizar mesmo assim');
    expect(html).toContain('Voltar ao treino');
  });

  it('tudo confirmado: "Finalizar treino"; erro do fim visível na própria confirmação', () => {
    const html = render(
      createElement(PendingRepsFinishPanel, {
        items: [],
        weightUnit: 'kg',
        finishing: false,
        error: 'Não foi possível finalizar o treino.',
        onConfirm: async () => {},
        onFinish: noop,
        onCancel: noop,
      }),
    );
    expect(html).toContain('Repetições confirmadas');
    expect(html).toContain('data-testid="pending-reps-finish-now"');
    expect(html).toContain('Não foi possível finalizar o treino.');
  });
});
