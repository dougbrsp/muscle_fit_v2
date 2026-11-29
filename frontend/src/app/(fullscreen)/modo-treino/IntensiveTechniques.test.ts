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
  intensiveStagesReducer,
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
import { applicationLoadSourceText, IntensiveApplicationCard } from './IntensiveApplicationCard';
import { IntensiveBlock } from './IntensiveBlock';
import { IntensiveReview } from './IntensiveReview';
import { PendingRepsFinishPanel } from './PendingRepsFinishModal';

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
  options: { initialPauseSeconds?: number; onSkipApplication?: (event: IntensiveStagesEvent) => void } = {},
) {
  const initial = createIntensiveStages({ profile, anchorSetNumber: 4, totalStages, now: T0, initialPauseSeconds: options.initialPauseSeconds });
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
    });
  }
  await mountInto(() => createElement(Harness));
}

const byTestId = (id: string) => host.querySelector<HTMLElement>(`[data-testid="${id}"]`);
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

describe('IntensiveApplicationCard — rest-pause com pausa', () => {
  it('"Mini-bloco 1 de 2", carga com ajuste, concluir uma vez, pausa prescrita e próxima etapa sozinha', async () => {
    const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
    await mountStages(profile);
    expect(byTestId('intensive-application-label')?.textContent).toBe('Mini-bloco 1 de 2');
    expect(host.querySelector('[role="spinbutton"][aria-label="Carga do mini-bloco"]')?.getAttribute('aria-valuenow')).toBe('40');
    expect(byTestId('intensive-stretch')).toBeNull();
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    const done = byTestId('intensive-application-complete');
    await tap(done);
    await tap(done);
    expect(typed('COMPLETE_STAGE')).toHaveLength(1);
    expect(typed('COMPLETE_STAGE')[0]).toMatchObject({ setNumber: 5, pauseSeconds: PAUSE_S, planned: { kg: 40 } });
    expect(byTestId('intensive-pause-remaining')?.textContent).toBe(`0:${PAUSE_S}`);
    expect(host.textContent).not.toMatch(/alongue/i);
    // Edita reps na transição (o contador segue).
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    await tap(host.querySelector('button[aria-label="Aumentar Repetições"]'));
    expect(typed('UPDATE_RECORD')[0]).toMatchObject({ clientKey: current.records[0].clientKey, reps: current.initial.reps + 1 });
    await advance(PAUSE_S * 1000);
    expect(typed('PAUSE_EXPIRED')[0]).toMatchObject({ restKey: current.records[0].clientKey });
    expect(byTestId('intensive-application-label')?.textContent).toBe('Mini-bloco 2 de 2');
    expect(current.records[0].reps).toBe(current.initial.reps + 1);
  });
});

describe('IntensiveApplicationCard — pausa antes do 1º mini-bloco (PAUSA_INICIAL)', () => {
  it('aparece sem registro editável, zera uma única vez e abre o mini-bloco 1', async () => {
    const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
    await mountStages(profile, 2, { initialPauseSeconds: PAUSE_S });
    expect(current.phase).toBe('PAUSA_INICIAL');
    expect(byTestId('intensive-stage-rest')).not.toBeNull();
    expect(byTestId('intensive-record-fields')).toBeNull();
    expect(byTestId('intensive-pause-remaining')?.textContent).toBe(`0:${PAUSE_S}`);
    expect(byTestId('intensive-pause')?.textContent).toContain('Próximo: Mini-bloco 1 de 2');
    // Toque colado na troca de tela não pula a pausa.
    await tap(byTestId('intensive-stage-confirm'));
    expect(typed('CONFIRM_STAGE')).toHaveLength(0);
    await advance(PAUSE_S * 1000);
    expect(typed('PAUSE_EXPIRED')).toEqual([expect.objectContaining({ restKey: initialPauseKey(4) })]);
    expect(byTestId('intensive-application-label')?.textContent).toBe('Mini-bloco 1 de 2');
    await advance(PAUSE_S * 1000);
    expect(typed('PAUSE_EXPIRED')).toHaveLength(1);
    expect(current.records).toHaveLength(0);
  });

  it('"Pular pausa" segue sem esperar (CONFIRM_STAGE) e a contagem não dispara depois', async () => {
    const profile = profileOf('rest_pause', { pause_seconds: PAUSE_S });
    await mountStages(profile, 2, { initialPauseSeconds: PAUSE_S });
    await advance(INTENSIVE_SCREEN_SWAP_GUARD_MS);
    expect(byTestId('intensive-stage-confirm')?.textContent).toContain('Pular pausa');
    await tap(byTestId('intensive-stage-confirm'));
    expect(typed('CONFIRM_STAGE')).toHaveLength(1);
    expect(current.phase).toBe('ETAPA');
    await advance(PAUSE_S * 1000);
    expect(typed('PAUSE_EXPIRED')).toHaveLength(0);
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
