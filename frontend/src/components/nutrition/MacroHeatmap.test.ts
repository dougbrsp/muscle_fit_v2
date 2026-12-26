// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => vi.fn(async (_caminho: string): Promise<unknown> => ({})));
vi.mock('@/lib/api', async (original) => ({ ...(await original<object>()), apiFetch: api }));

import { CheckinClient } from '@/app/(app)/nutricao/checkin/CheckinClient';
import { checkinKeys, checkinReviewQuery, fetchCheckin, type MacroHeatmapData } from '@/lib/nutrition-checkin';
import { BRAND, LIGHT_TOKENS, MF_VARS_DARK, MF_VARS_LIGHT, theme } from '@/theme';
import { MacroHeatmap, TINT_PERCENT } from './MacroHeatmap';

const cell = (field: string, extra: Partial<MacroHeatmapData['days'][number]['cells'][number]> = {}) => ({
  field, share: 0.95, percent: 95, target: 100, intake: 95, status: 'on_target' as const, direction: null, state: 'logged' as const, state_label: null, ...extra,
});
const DATA: MacroHeatmapData = {
  date_from: '2026-12-21',
  date_to: '2026-12-27',
  nutrients: [
    { field: 'protein_g', label: 'Proteínas', short_label: 'Prot.', rule_text: 'Regra da proteína.', average: { share: 0.949, percent: 94.9, status: 'near', direction: 'below', days: 5 }, min: { share: 0.8199, percent: 81, local_date: '2026-12-21' }, max: { share: 2.4, percent: 241, local_date: '2026-12-22' }, excluded: [{ state: 'no_meal', days: 2, label: '2 dias sem refeição' }] },
    { field: 'fiber_g', label: 'Fibra alimentar', short_label: 'Fibra', rule_text: 'Regra da fibra.', average: { share: null, status: null, direction: null, days: 0 }, min: null, max: null, excluded: [{ state: 'incomplete', days: 7, label: '7 dias com total incompleto' }] },
  ],
  days: [
    { local_date: '2026-12-21', state: 'logged', state_label: null, cells: [cell('protein_g', { share: 0.82, percent: 82, status: 'near', direction: 'below' }), cell('fiber_g', { share: null, percent: null, status: null, state: 'incomplete', state_label: 'Total incompleto' })] },
    { local_date: '2026-12-22', state: 'logged', state_label: null, cells: [cell('protein_g', { share: 0.9499, percent: 94 }), cell('fiber_g', { share: 1.02, percent: 103, status: 'off', direction: 'above' })] },
    { local_date: '2026-12-23', state: 'no_meal', state_label: 'Sem refeição', cells: [] },
  ],
  legend: [{ status: 'on_target', label: 'No alvo' }, { status: 'near', label: 'Perto' }, { status: 'off', label: 'Longe' }],
};
const html = (heatmap: MacroHeatmapData | null | undefined) =>
  renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(MacroHeatmap, { heatmap })));

describe('MacroHeatmap', () => {
  it('percentuais, setas, texto acessível e período', () => {
    const h = html(DATA);
    expect(h).toContain('21/12 a 27/12');
    expect(h).toContain('82%');
    expect(h).toContain('▼');
    expect(h).toContain('Proteínas, 82% da meta, perto, abaixo');
    expect(h).toContain('Fibra alimentar, 103% da meta, longe, acima');
    expect(h).toContain('scope="col"');
    expect(h).toContain('scope="row"');
  });
  it('a faixa vem da API, sem recalcular pelo percentual', () => {
    expect(html(DATA)).toMatch(/<div style="[^"]*--mf-success[^"]*" class="" data-status="on_target"[^>]*><span aria-hidden="true">94%<\/span>/);
  });
  it('sem dado: célula com traço e motivo; dia inteiro mostra o motivo', () => {
    const h = html(DATA);
    expect(h).toContain('Fibra alimentar, Total incompleto');
    expect(h).toMatch(/colSpan="2"[^>]*><span aria-hidden="true">– <\/span>Sem refeição/i);
  });
  it('selo da média usa percent com vírgula, na faixa da API', () => {
    const h = html(DATA);
    expect(h).toMatch(/--mf-warning[^>]*data-status="near"[^>]*><span aria-hidden="true">94,9%/);
    expect(h).toContain('Média de Proteínas, 94,9% da meta, perto, abaixo');
    expect(h).not.toContain('95%</');
  });
  it('resumo: extremos, barra pelo share e regra', () => {
    const h = html(DATA);
    expect(h).toContain('Menor 81% (21/12)');
    expect(h).toContain('Maior 241% (22/12)');
    expect(h).toMatch(/width:63\.2\d*%[^>]*data-bar="protein_g"/);
    expect(h).not.toContain('data-bar="fiber_g"');
    expect(h).toContain('Regra da fibra.');
  });
  it('dias fora da média aparecem em texto visível, com e sem média', () => {
    const host = document.createElement('div');
    host.innerHTML = html(DATA);
    const texto = (field: string) => [...host.querySelectorAll(`[data-testid="macro-${field}"] p`)].map((p) => p.textContent);
    expect(texto('protein_g')).toContain('Menor 81% (21/12) · Maior 241% (22/12) · média de 5 dias · 2 dias sem refeição');
    expect(texto('fiber_g')).toContain('7 dias com total incompleto');
    for (const p of host.querySelectorAll('[data-testid^="macro-"] p')) expect(p.closest('[class*="VisuallyHidden"]')).toBeNull();
    expect(host.textContent).not.toContain('Sem dias com dado.');
  });
  it('sem percent (backend antigo): traço, nunca o share arredondado', () => {
    const semPercent = { ...DATA, days: [{ ...DATA.days[0], cells: [cell('protein_g', { percent: undefined })] }] };
    const h = html(semPercent);
    expect(h).toContain('<span aria-hidden="true">–</span>');
    expect(h).not.toContain('95%');
  });
  it('fibra mínima: "≥" na célula, na média e nos extremos, texto falado, texto da API e explicação', () => {
    const fibra: MacroHeatmapData['nutrients'][number] = {
      ...DATA.nutrients[1],
      average: { share: 0.4, percent: 40, status: 'off', direction: 'below', days: 2, intake_complete: false },
      min: { share: 0, percent: 0, local_date: '2026-12-21', intake_complete: false },
      max: { share: 1.02, percent: 103, local_date: '2026-12-22', intake_complete: false },
      incomplete_days: 1,
      incomplete_text: '1 dia com alimento sem fibra informada: o valor é o mínimo',
      excluded: [],
    };
    const minima = cell('fiber_g', { share: 0, percent: 0, status: 'off', direction: 'below', intake_complete: false });
    const h = html({ ...DATA, nutrients: [DATA.nutrients[0], fibra], days: [{ ...DATA.days[0], cells: [DATA.days[0].cells[0], minima] }] });
    expect(h).toContain('<span aria-hidden="true">≥0%<span');
    expect(h).toContain('Fibra alimentar, no mínimo 0% da meta, incompleto, longe, abaixo');
    expect(h).toContain('<span aria-hidden="true">≥ 40%<span');
    expect(h).toContain('Média de Fibra alimentar, no mínimo 40% da meta, incompleto, longe, abaixo');
    const dito = (rotulo: string) => `${rotulo} <span aria-hidden="true">≥ </span><span[^>]*VisuallyHidden[^>]*>no mínimo </span>`;
    expect(h).toMatch(new RegExp(`${dito('Menor')}0% \\(21/12\\) · ${dito('Maior')}103% \\(22/12\\)`));
    expect(h).toContain('1 dia com alimento sem fibra informada: o valor é o mínimo');
    expect(h).toContain('≥ valor mínimo: há alimento sem o dado');
    expect(h).toContain('Proteínas, 82% da meta');
  });
  it('tudo completo ou sem o campo (backend antigo): sem "≥" nem explicação', () => {
    const h = html(DATA);
    expect(h).not.toContain('≥');
    expect(h).not.toContain('no mínimo');
  });
  it('null ou ausente (backend antigo) não renderiza nada', () => {
    expect(html(null)).not.toContain('Macros da semana');
    expect(html(undefined)).not.toContain('Macros da semana');
  });
});

describe('quem pede o bloco', () => {
  it('a tela pede o parâmetro; o card da página inicial não; chaves distintas sob all', async () => {
    api.mockClear();
    await checkinReviewQuery.queryFn();
    await fetchCheckin();
    expect(api.mock.calls.map((c) => c[0])).toEqual(['/nutrition/checkin?include_macro_heatmap=true', '/nutrition/checkin']);
    expect(checkinReviewQuery.queryKey).not.toEqual(checkinKeys.current());
    expect(checkinReviewQuery.queryKey.slice(0, checkinKeys.all.length)).toEqual([...checkinKeys.all]);
  });
});

describe('tela do check-in', () => {
  it('pede o mapa e o mostra, mesmo com cache ainda fresco no padrão do app', async () => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    window.matchMedia ??= ((query: string) => ({
      matches: false, media: query, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
    })) as unknown as typeof window.matchMedia;
    const resposta = { checkin: null, none_items: [], settings: { weekday_label: 'segunda-feira' } };
    api.mockClear().mockImplementation(async (caminho) =>
      caminho === '/auth/me' ? { id: 2, username: 'aluno', permissions: {} } : { ...resposta, macro_heatmap: DATA },
    );
    // Mesmo `staleTime` de `providers.tsx`, com uma resposta anterior sem o mapa no cache.
    const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, retry: false } } });
    qc.setQueryData(checkinKeys.review(), resposta);
    const host = document.body.appendChild(document.createElement('div'));
    const root = createRoot(host);
    await act(async () => {
      root.render(
        createElement(QueryClientProvider, { client: qc }, createElement(MantineProvider, { theme, env: 'test' }, createElement(CheckinClient))),
      );
    });
    await vi.waitFor(() => expect(host.querySelector('[data-testid="macro-heatmap"]')).not.toBeNull(), { timeout: 5_000 });
    expect(api).toHaveBeenCalledWith('/nutrition/checkin?include_macro_heatmap=true');
    await act(async () => root.unmount());
    host.remove();
  });
});

describe('contraste das faixas (AA)', () => {
  const rgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const lum = (c: number[]) => {
    const [r, g, b] = c.map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a: number[], b: number[]) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  const lab = (c: number[]) => {
    const [r, g, b] = c.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    const f = (t: number) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
    const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047);
    const y = f(0.2126 * r + 0.7152 * g + 0.0722 * b);
    const z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883);
    return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
  };
  const deltaE = (a: number[], b: number[]) => Math.hypot(...lab(a).map((v, i) => v - lab(b)[i]));
  it.each([
    ['claro', MF_VARS_LIGHT, LIGHT_TOKENS.surface, LIGHT_TOKENS.surfaceSunken],
    ['escuro', MF_VARS_DARK, BRAND.bgSurface, BRAND.bgElevated],
  ] as const)('%s: texto >= 4,5 nas três faixas e no cinza, todas distintas', (_, vars, surface, gray) => {
    const fills = (['--mf-success', '--mf-warning', '--mf-error'] as const).map((token) =>
      rgb(vars[token]).map((v, i) => Math.round((v * TINT_PERCENT + rgb(surface)[i] * (100 - TINT_PERCENT)) / 100)),
    );
    for (const fill of fills) expect(ratio(rgb(vars['--mf-ink']), fill)).toBeGreaterThanOrEqual(4.5);
    expect(ratio(rgb(vars['--mf-ink-2']), rgb(gray))).toBeGreaterThanOrEqual(4.5);
    const todas = [...fills, rgb(gray)];
    todas.forEach((a, i) => todas.slice(i + 1).forEach((b) => expect(deltaE(a, b)).toBeGreaterThanOrEqual(12)));
  });
});
