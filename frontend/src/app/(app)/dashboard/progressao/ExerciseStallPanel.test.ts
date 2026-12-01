// @vitest-environment jsdom
// Issue #396: o painel só escolhe entre as listas prontas da API e rotula os textos.
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { ProgressionStallItem, ProgressionStallResponse } from '@/lib/dashboard-api';
import { theme } from '@/theme';
import {
  ExerciseStallPanel,
  stallChangeText,
  stallCoverageNotice,
  stallGroups,
} from './ExerciseStallPanel';

vi.mock('next/navigation', () => ({
  useRouter: () => ({}),
  usePathname: () => '/dashboard/progressao',
  useSearchParams: () => new URLSearchParams(''),
}));

const COVERAGE = { first_date: '2026-01-05', exposures_evaluated: 6, exposures_read: 6, limited: false };

function item(id: number, name: string, over: Partial<ProgressionStallItem> = {}): ProgressionStallItem {
  return {
    exercise_id: id,
    name,
    status: 'no_progression_in_history',
    reasons: [],
    context: { equipment_id: 3, gym_id: null, equipment_agnostic: false, load_convention: null, fatigue_context: null },
    last_progression_date: '2026-10-01',
    days_since_progression: 40,
    exposures_without_progress: 5,
    change: { kind: 'load', load: { previous: 60, current: 62.5 }, reps: { previous: null, current: null } },
    last_execution_date: '2026-11-20',
    days_since_last_execution: 11,
    coverage: COVERAGE,
    ...over,
  };
}

let response: ProgressionStallResponse;

function build(over: Partial<ProgressionStallResponse> = {}): ProgressionStallResponse {
  return {
    today: '2026-12-01',
    timezone: 'America/Sao_Paulo',
    items: [
      item(1, 'Supino'),
      item(2, 'Remada', { exposures_without_progress: 9, days_since_progression: 10 }),
      item(3, 'Rosca', {
        status: 'insufficient_data',
        last_progression_date: null,
        days_since_progression: null,
        exposures_without_progress: null,
        change: null,
      }),
    ],
    ranked_order: { exposures: [1, 2], days: [2, 1] },
    insufficient_order: [3],
    per_exercise_limit: 50,
    truncated: false,
    omitted: [],
    limitations: [],
    ...over,
  };
}

vi.mock('@/lib/dashboard-api', async (orig) => ({
  ...(await orig<typeof import('@/lib/dashboard-api')>()),
  fetchProgressionStall: async () => response,
}));

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= ((q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    onchange: null,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host?.remove();
});

async function mount() {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    root!.render(
      createElement(
        QueryClientProvider,
        { client },
        createElement(MantineProvider, { theme }, createElement(ExerciseStallPanel)),
      ),
    );
  });
  await act(async () => {
    await new Promise((r) => setTimeout(r, 50));
  });
}

const names = () =>
  Array.from(host.querySelectorAll('a'))
    .map((a) => a.textContent)
    .filter(Boolean);

describe('stallGroups / textos puros', () => {
  it('segue a lista escolhida e separa os dados insuficientes', () => {
    const r = build();
    expect(stallGroups(r, 'exposures').ranked.map((i) => i.exercise_id)).toEqual([1, 2]);
    expect(stallGroups(r, 'days').ranked.map((i) => i.exercise_id)).toEqual([2, 1]);
    expect(stallGroups(r, 'days').insufficient.map((i) => i.exercise_id)).toEqual([3]);
  });

  it('rotula o que mudou; "other" é genérico', () => {
    expect(stallChangeText(item(1, 'x').change)).toBe('carga 60 → 62,5 kg');
    expect(
      stallChangeText({ kind: 'both', load: { previous: 10, current: 12 }, reps: { previous: 8, current: 10 } }),
    ).toBe('carga 10 → 12 kg · reps 8 → 10');
    expect(
      stallChangeText({ kind: 'other', load: { previous: null, current: null }, reps: { previous: null, current: null } }),
    ).toBe('e1RM/esforço');
  });

  it('exibe só limitations e omitted da API, sem recalcular', () => {
    expect(stallCoverageNotice(build())).toBeNull();
    const limited = build({ items: [item(1, 'Supino', { coverage: { ...COVERAGE, limited: true } })] });
    expect(stallCoverageNotice(limited)).toBeNull();
    expect(stallCoverageNotice(build({ limitations: ['Só 50 exercícios.'] }))).toBe('Só 50 exercícios.');
    const omitted = build({ truncated: true, omitted: [{ exercise_id: 9, name: 'Agachamento' }, { exercise_id: 8, name: null }] });
    expect(stallCoverageNotice(omitted)).toBe('Não avaliados: Agachamento, Exercício 8.');
  });
});

describe('ExerciseStallPanel', () => {
  it('ordena por treinos, alterna para dias e mantém o grupo insuficiente à parte', async () => {
    response = build();
    await mount();
    expect(names()).toEqual(['Supino', 'Remada', 'Rosca']);
    expect(host.textContent).toContain('Dados insuficientes');
    expect(host.textContent).toContain('Sem progressão identificada no histórico');
    expect(host.textContent).toContain('5 treinos comparáveis sem avanço');
    expect(host.textContent).toContain('há 40 dias');
    expect(host.textContent).toContain('Não são dias sem treinar');
    expect(host.querySelector('a[href="/dashboard/exercicios/1"]')).not.toBeNull();

    const dias = Array.from(host.querySelectorAll('label')).find((l) => l.textContent === 'Dias sem progressão');
    await act(async () => {
      dias!.click();
    });
    expect(names()).toEqual(['Remada', 'Supino', 'Rosca']);
  });

  it('mostra limitations e os omitidos pelo nome', async () => {
    response = build({
      truncated: true,
      omitted: [{ exercise_id: 9, name: 'Agachamento' }],
      limitations: ['Histórico limitado.'],
    });
    await mount();
    expect(host.textContent).toContain('Histórico limitado.');
    expect(host.textContent).toContain('Não avaliados: Agachamento.');
  });
});
