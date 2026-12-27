import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { MUSCLE_GROUP_BODY_MAP_QUERY_KEY } from '@/components/MuscleBodyMap';
import { muscleMapColors } from '@/lib/workout-mode-types';
import type { WorkoutPlanExercise } from '@/lib/workout-plans-types';
import { theme } from '@/theme';
import { PlanMuscleMap } from './PlanMuscleMap';

// `next/dynamic` com `ssr: false` só mostraria o Loader no render de servidor.
vi.mock('@/components/MuscleBodyMapLazy', async () => ({
  MuscleBodyMapLazy: (await import('@/components/MuscleBodyMap')).MuscleBodyMap,
}));

function render(exercises: Array<Partial<WorkoutPlanExercise>> | undefined): string {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(MUSCLE_GROUP_BODY_MAP_QUERY_KEY, { Peitoral: ['chest'], Tríceps: ['triceps'] });
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client },
      createElement(
        MantineProvider,
        { theme },
        createElement(PlanMuscleMap, { exercises: exercises as WorkoutPlanExercise[] | undefined }),
      ),
    ),
  );
}

describe('PlanMuscleMap', () => {
  it('desenha o mapa padrão do app com a legenda, sem o PNG', () => {
    const html = render([{ muscle_primary: 'Peitoral', muscle_secondary: 'Tríceps' }]);
    expect(html).toContain('data-bodymap-view="front"');
    expect(html).toContain('data-bodymap-view="back"');
    expect(html).toContain('Principal');
    expect(html).toContain('Secundário');
    // SSR usa o esquema claro.
    for (const color of muscleMapColors('light')) expect(html).toContain(`data-color="${color}"`);
    expect(html).not.toContain('<img');
    expect(html).not.toContain('muscle-map.png');
  });

  it('pinta o secundário vindo de secondary_muscles (#684)', () => {
    const html = render([{ muscle_primary: 'Peitoral', muscle_secondary: null, secondary_muscles: ['Tríceps'] }]);
    const [secondary] = muscleMapColors('light');
    expect(html).toMatch(new RegExp(`data-color="${secondary}" data-level="\\d+" data-slugs="triceps"`));
  });

  it('avisa quando a ficha não traz nenhum músculo', () => {
    for (const exercises of [undefined, [], [{ muscle_primary: null, muscle_secondary: null }]]) {
      const html = render(exercises);
      expect(html).toContain('Mapa muscular indisponível para esta ficha.');
      expect(html).not.toContain('data-bodymap-view');
    }
  });
});
