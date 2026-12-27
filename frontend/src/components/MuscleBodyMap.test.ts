import { MantineProvider } from '@mantine/core';
import { onlineManager, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { RECOVERY_BODY_MAP_COLORS } from '@/lib/dashboard-recovery';
import { statusLegend } from '@/lib/dashboard-status';
import {
  buildMuscleMapItems,
  MUSCLE_MAP_COLORS,
  MUSCLE_MAP_LEGEND,
  muscleMapColors,
  muscleMapLegend,
} from '@/lib/workout-mode-types';
import { theme } from '@/theme';
import { BODYMAP_BASE_IMAGES, BODYMAP_LIGHT, parseHexColor, tintMatrixValues } from './bodymap/bodymap';
import { BODYMAP_COMPOSITOR } from './bodymap/regions.v1';
import { MUSCLE_GROUP_BODY_MAP_QUERY_KEY, MuscleBodyMap, type MuscleMapEntry } from './MuscleBodyMap';

/**
 * Mapa corporal v1 renderizado no servidor (sem jsdom), com o
 * `GET /analytics/muscle-group-body-map` já no cache — os mesmos props que o
 * Modo Treino e o recovery passam.
 */

const GROUP_TO_SLUGS: Record<string, string[]> = {
  Peitoral: ['chest'],
  'Peitoral superior': ['chest'],
  Tríceps: ['triceps'],
  'Costas médio': ['upper-back'],
  'Glúteos/Quadril': ['gluteal', 'abductors'],
  Quadríceps: ['quadriceps'],
  Joelho: ['knees'],
  Inventado: ['slug-que-nao-existe'],
};

type Props = {
  items: MuscleMapEntry[];
  colors: string[];
  legend: Array<{ color: string; label: string }>;
  bodyColor?: string;
};

function render(
  props: Props,
  groupToSlugs: Record<string, string[]> | null = GROUP_TO_SLUGS,
  scheme: 'dark' | 'light' = 'dark',
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): string {
  if (groupToSlugs) client.setQueryData(MUSCLE_GROUP_BODY_MAP_QUERY_KEY, groupToSlugs);
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client },
      createElement(
        MantineProvider,
        { theme, defaultColorScheme: scheme },
        createElement(MuscleBodyMap, props),
      ),
    ),
  );
}

/** Trecho do SVG de uma vista. */
function view(html: string, name: 'front' | 'back'): string {
  const start = html.indexOf(`data-bodymap-view="${name}"`);
  expect(start, `vista ${name}`).toBeGreaterThan(-1);
  return html.slice(start, html.indexOf('</svg>', start));
}

/** Camadas tingidas de uma vista: cor -> slugs. */
function layers(svg: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const match of svg.matchAll(/data-bodymap-layer="" data-color="([^"]+)" data-level="\d+" data-slugs="([^"]*)"/g)) {
    out[match[1]] = match[2];
  }
  return out;
}

function buttons(svg: string): string[] {
  return [...svg.matchAll(/role="button" tabindex="0" aria-label="([^"]+)" data-slug="([^"]+)"/g)].map(
    (m) => `${m[2]}|${m[1]}`,
  );
}

describe('MuscleBodyMap (Modo Treino: principal + secundário)', () => {
  const html = render({
    items: buildMuscleMapItems('Peitoral', 'Tríceps'),
    colors: MUSCLE_MAP_COLORS,
    legend: MUSCLE_MAP_LEGEND,
  });

  it('pinta o principal com colors[1] e o secundário com colors[0]', () => {
    expect(layers(view(html, 'front'))).toEqual({ '#2563EB': 'triceps', '#40C057': 'chest' });
    // O peitoral não aparece de costas; o tríceps aparece nas duas vistas.
    expect(layers(view(html, 'back'))).toEqual({ '#2563EB': 'triceps' });
  });

  it('pinta todos os secundários da lista (#684)', () => {
    const many = render({
      items: buildMuscleMapItems('Peitoral', null, ['Tríceps', 'Quadríceps']),
      colors: MUSCLE_MAP_COLORS,
      legend: MUSCLE_MAP_LEGEND,
    });
    const front = layers(view(many, 'front'));
    expect(front['#40C057']).toBe('chest');
    expect(front['#2563EB'].split(/[ ,]+/).sort()).toEqual(['quadriceps', 'triceps']);
  });

  it('tinge com a matriz do compositor, em sRGB, sobre a arte base', () => {
    const front = view(html, 'front');
    expect(front).toContain(`values="${tintMatrixValues(parseHexColor('#40C057')!)}"`);
    expect(front).toContain(`values="${tintMatrixValues(parseHexColor('#2563EB')!)}"`);
    expect(front).toContain('color-interpolation-filters="sRGB"');
    expect(front).toContain('clip-rule="evenodd"');
    expect(front).toContain(`href="${BODYMAP_BASE_IMAGES.high.href}"`);
    // Recorte de cada figura (caixas do manifest).
    expect(html).toContain('viewBox="211 26 453 921"');
    expect(html).toContain('viewBox="831 26 483 920"');
  });

  it('cada região destacada é um botão acessível com o tooltip do item', () => {
    expect(buttons(view(html, 'front'))).toEqual([
      'chest|Peitoral (principal), frente',
      'triceps|Tríceps (secundário), frente',
    ]);
    expect(buttons(view(html, 'back'))).toEqual(['triceps|Tríceps (secundário), costas']);
    expect(html).toContain('aria-label="Mapa corporal: frente"');
    expect(html).toContain('aria-label="Mapa corporal: costas"');
    expect(html).toContain('<title>Peitoral (principal)</title>');
    expect(html).toContain('aria-live="polite"');
  });

  it('mostra a legenda', () => {
    expect(html).toContain('Principal');
    expect(html).toContain('Secundário');
    expect(html).toContain('Frente');
    expect(html).toContain('Costas');
  });
});

describe('MuscleBodyMap (recovery: escala de prontidão)', () => {
  // Igual a DashboardRecoveryClient: intensidade 1 = pronto ... 3 = evitar.
  const colors = RECOVERY_BODY_MAP_COLORS;
  const MAP_HEX = { READY: '#2f9e44', REDUCED_DOSE: '#facc15', NO_DIRECT_WORK: '#dc2626' } as const;
  const hex = (code: keyof typeof MAP_HEX) => MAP_HEX[code];
  const items: MuscleMapEntry[] = [
    { muscle_group: 'Peitoral', intensity: 3, tooltip: 'Peitoral: Evitar trabalho direto (20%)' },
    { muscle_group: 'Costas médio', intensity: 2, tooltip: 'Costas médio: Dose reduzida (60%)' },
    { muscle_group: 'Quadríceps', intensity: 1, tooltip: 'Quadríceps: Pronto (100%)' },
    { muscle_group: 'Glúteos/Quadril', intensity: 1, tooltip: 'Glúteos/Quadril: Pronto (95%)' },
  ];
  const html = render({ items, colors, legend: statusLegend('readiness') });

  it('três cores diferentes, uma por estado', () => {
    expect(new Set(colors).size).toBe(3);
    expect(layers(view(html, 'front'))).toEqual({
      [hex('READY')]: 'adductor quadriceps',
      [hex('NO_DIRECT_WORK')]: 'chest',
    });
    expect(layers(view(html, 'back'))).toEqual({
      [hex('READY')]: 'adductor gluteal',
      [hex('REDUCED_DOSE')]: 'upper-back',
    });
  });

  it('alias abductors desenha a região do adutor', () => {
    expect(buttons(view(html, 'back'))).toContain('adductor|Glúteos/Quadril: Pronto (95%), costas');
  });

  it('legenda do domínio de prontidão', () => {
    for (const entry of statusLegend('readiness')) expect(html).toContain(entry.label);
  });
});

describe('cores do mapa do Modo Treino por esquema', () => {
  const lum = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a: string, b: string) => {
    const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };

  it('escuro: secundário azul e principal verde', () => {
    expect(muscleMapColors()).toEqual(['#2563EB', '#40C057']);
    expect(muscleMapColors('dark')).toEqual(MUSCLE_MAP_COLORS);
    expect(muscleMapLegend('dark')).toEqual(MUSCLE_MAP_LEGEND);
    expect(MUSCLE_MAP_LEGEND).toEqual([
      { color: '#40C057', label: 'Principal' },
      { color: '#2563EB', label: 'Secundário' },
    ]);
    for (const color of MUSCLE_MAP_COLORS) {
      expect(contrast(color, '#1a1b1e'), `${color} sobre #1a1b1e`).toBeGreaterThanOrEqual(3);
    }
    expect(contrast(MUSCLE_MAP_COLORS[0], MUSCLE_MAP_COLORS[1]), 'secundário x principal').toBeGreaterThanOrEqual(1.8);
  });

  it('claro: cada nível tem >= 3:1 sobre as superfícies claras e a legenda usa as mesmas cores', () => {
    const colors = muscleMapColors('light');
    for (const color of colors) {
      for (const surface of ['#FFFFFF', '#F2F3F5']) {
        expect(contrast(color, surface), `${color} sobre ${surface}`).toBeGreaterThanOrEqual(3);
      }
    }
    expect(contrast(colors[0], colors[1]), 'secundário x principal').toBeGreaterThanOrEqual(1.8);
    expect(muscleMapLegend('light').map((e) => e.color).sort()).toEqual([...colors].sort());
    // rótulos iguais aos do escuro e cada rótulo com a cor do seu nível (principal = [1], secundário = [0])
    expect(muscleMapLegend('light')).toEqual([
      { color: colors[1], label: 'Principal' },
      { color: colors[0], label: 'Secundário' },
    ]);
  });
});

describe('MuscleBodyMap (casos de borda)', () => {
  const legend = MUSCLE_MAP_LEGEND;

  it('primeiro render (export estático) é o escuro: filtro dim e sem intercepto', () => {
    const html = render({ items: [], colors: MUSCLE_MAP_COLORS, legend });
    expect(html).toContain('slope="0.82"');
    expect(html).not.toContain('intercept=');
  });

  it('tema claro: base clareada (slope/intercept claros) e tinta com k0/k1 claros', () => {
    const items = [{ muscle_group: 'Peitoral', intensity: 1, tooltip: 'x' }];
    const html = render({ items, colors: ['#ef4444'], legend }, GROUP_TO_SLUGS, 'light');
    expect(html).toContain('slope="0.76"');
    expect(html).toContain('intercept="0.32"');
    expect(html).toContain(
      `values="${tintMatrixValues([239, 68, 68], { ...BODYMAP_COMPOSITOR, k0: BODYMAP_LIGHT.k0, k1: BODYMAP_LIGHT.k1 })}"`,
    );
  });

  it('slug sem região, slug desconhecido e grupo fora do mapa são ignorados sem erro', () => {
    const html = render({
      items: [
        { muscle_group: 'Joelho', intensity: 2, tooltip: 'Joelho' },
        { muscle_group: 'Inventado', intensity: 2, tooltip: 'Inventado' },
        { muscle_group: 'Grupo sem mapa', intensity: 2, tooltip: 'Grupo sem mapa' },
      ],
      colors: MUSCLE_MAP_COLORS,
      legend,
    });
    expect(html).not.toContain('data-bodymap-layer');
    expect(html).not.toContain('role="button"');
    // A arte base aparece mesmo sem destaque.
    expect(html).toContain(BODYMAP_BASE_IMAGES.high.href);
  });

  it('dois grupos no mesmo slug: um botão, com os dois tooltips', () => {
    const html = render({
      items: [
        { muscle_group: 'Peitoral', intensity: 1, tooltip: 'Peitoral (secundário)' },
        { muscle_group: 'Peitoral superior', intensity: 2, tooltip: 'Peitoral superior (principal)' },
      ],
      colors: MUSCLE_MAP_COLORS,
      legend,
    });
    expect(layers(view(html, 'front'))).toEqual({ '#40C057': 'chest' });
    expect(buttons(view(html, 'front'))).toEqual([
      'chest|Peitoral superior (principal); Peitoral (secundário), frente',
    ]);
  });

  it('bodyColor é aceito e não muda nada (a arte já tem cor)', () => {
    const props = { items: buildMuscleMapItems('Peitoral', null), colors: MUSCLE_MAP_COLORS, legend };
    expect(render({ ...props, bodyColor: '#123456' })).toBe(render(props));
  });

  it('cor que não é hex vira preenchimento chapado, sem quebrar', () => {
    const html = render({
      items: buildMuscleMapItems('Peitoral', null),
      colors: ['var(--x)', 'var(--y)'],
      legend,
    });
    expect(layers(view(html, 'front'))).toEqual({ 'var(--y)': 'chest' });
    expect(view(html, 'front')).toContain('fill="var(--y)"');
  });

  it('enquanto o mapa grupo -> slugs carrega, mostra o loader', () => {
    const html = render({ items: buildMuscleMapItems('Peitoral', null), colors: MUSCLE_MAP_COLORS, legend }, null);
    expect(html).not.toContain('data-bodymap-view');
    expect(html).toContain('mantine-Loader-root');
  });
});

describe('MuscleBodyMap (falha no GET grupo -> slugs)', () => {
  const props = { items: buildMuscleMapItems('Peitoral', null), colors: MUSCLE_MAP_COLORS, legend: MUSCLE_MAP_LEGEND };

  async function renderAfterError(cached: Record<string, string[]> | null): Promise<string> {
    // retryOnMount: false mantém o estado de erro no render estático (no navegador ele tentaria de novo).
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, retryOnMount: false } } });
    if (cached) client.setQueryData(MUSCLE_GROUP_BODY_MAP_QUERY_KEY, cached);
    await client.prefetchQuery({
      queryKey: MUSCLE_GROUP_BODY_MAP_QUERY_KEY,
      queryFn: () => Promise.reject(new Error('403')),
      staleTime: 0,
    });
    expect(client.getQueryState(MUSCLE_GROUP_BODY_MAP_QUERY_KEY)?.status).toBe('error');
    return render(props, null, 'dark', client);
  }

  it('sem cache: aviso com papel de status, sem figura nem legenda', async () => {
    const html = await renderAfterError(null);
    expect(html).toContain('role="status"');
    expect(html).toContain('Mapa muscular indisponível.');
    expect(html).not.toContain('data-bodymap-view');
    expect(html).not.toContain('Principal');
  });

  it('sem rede e sem cache (consulta pausada): mostra o aviso', () => {
    onlineManager.setOnline(false);
    try {
      const html = render(props, null);
      expect(html).toContain('Mapa muscular indisponível.');
      expect(html).not.toContain('data-bodymap-view');
      expect(html).not.toContain('Principal');
    } finally {
      onlineManager.setOnline(true);
    }
  });

  it('com cache e refetch falho: o mapa continua', async () => {
    const html = await renderAfterError(GROUP_TO_SLUGS);
    expect(layers(view(html, 'front'))).toEqual({ '#40C057': 'chest' });
    expect(html).toContain('Principal');
    expect(html).not.toContain('Mapa muscular indisponível.');
  });
});
