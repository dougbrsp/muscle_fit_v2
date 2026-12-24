// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider, QueryObserver } from '@tanstack/react-query';
import { act, createElement, type ComponentType, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { CheckinClient } from '@/app/(app)/nutricao/checkin/CheckinClient';
import { PlanoClient } from '@/app/(app)/nutricao/plano/PlanoClient';
import { diaryKeys, expenditureCheckQuery, nutritionKeys, refreshExpenditureCheck } from '@/lib/nutrition-api';
import { checkinKeys } from '@/lib/nutrition-checkin';
import { dashboardKeys } from '@/lib/nutrition-dashboard';
import { phasePeriodKeys } from '@/lib/nutrition-phase-periods';
import { targetsChangedKeys } from '@/lib/nutrition-plan-form';
import type { ExpenditureCheckResponse, ExpenditureCheckWindow } from '@/lib/nutrition-types';
import { theme } from '@/theme';
import { ExpenditureCheckState } from './ExpenditureCheckCard';

const api = vi.hoisted(() => vi.fn());
vi.mock('@/lib/api', async (original) => ({ ...(await original<object>()), apiFetch: api }));
// Das telas só interessa o gatilho de cada mutação: os vizinhos viram um botão (ou nada).
const dubles = vi.hoisted(() => {
  const botao = (rotulo: string, acao: () => void) => createElement('button', { onClick: acao }, rotulo);
  const plano = { id: 7, user_id: 2, state: 'draft', warnings: [] };
  return { botao, plano, nada: () => null };
});
vi.mock('@/components/nutrition/CheckinReview', () => ({
  CheckinReview: ({ onAccept }: { onAccept: () => void }) => dubles.botao('aceitar', onAccept),
}));
vi.mock('@/components/nutrition/CheckinDayField', () => ({ CheckinDayField: dubles.nada }));
vi.mock('@/components/nutrition/PhasePeriodsCard', () => ({ PhasePeriodsCard: dubles.nada }));
vi.mock('@/components/nutrition/MyPlanView', () => ({ MyPlanView: dubles.nada }));
vi.mock('@/components/nutrition/PlanSummary', () => ({ PlanSummary: dubles.nada }));
vi.mock('@/components/nutrition/PlanForm', () => ({
  PlanForm: ({ onSaved }: { onSaved: (p: object) => void }) => dubles.botao('salvar', () => onSaved(dubles.plano)),
}));
vi.mock('@/components/nutrition/PlanHistory', () => ({
  PlanHistory: ({ onSelect }: { onSelect: (p: object) => void }) => dubles.botao('abrir', () => onSelect(dubles.plano)),
}));
vi.mock('@/components/nutrition/PlanPreview', () => ({
  PlanPreview: ({ onPublished }: { onPublished: (r: object) => void }) =>
    dubles.botao('publicar', () => onPublished({ plan: dubles.plano, targets: [] })),
}));

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= ((query: string) => ({
    matches: false, media: query, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

const desmontar: Array<() => Promise<void>> = [];
afterEach(async () => {
  for (const fim of desmontar.splice(0)) await fim();
});

const html = (el: ReactElement) => renderToStaticMarkup(createElement(MantineProvider, { theme }, el));
const estado = (data?: ExpenditureCheckResponse, isError = false) =>
  html(createElement(ExpenditureCheckState, { data, isError }));

const COM_DADOS: ExpenditureCheckWindow = {
  window_days: 14,
  title: 'Últimos 14 dias',
  status: 'estimate_above',
  estimated_kcal: 2500,
  implied_kcal: 2000,
  divergence_kcal: 500,
  margin_kcal: 300,
  imprecise: true,
  limitations: [],
  status_label: 'Selo de exemplo',
  sentence: 'Frase de quatorze dias.',
  imprecise_label: 'Aviso de imprecisão.',
};
const SEM_DADOS: ExpenditureCheckWindow = {
  ...COM_DADOS,
  window_days: 28,
  title: 'Últimos 28 dias',
  status: 'insufficient_data',
  estimated_kcal: null,
  implied_kcal: null,
  divergence_kcal: null,
  margin_kcal: null,
  imprecise: false,
  status_label: 'Sem dados',
  sentence: 'Sem dados para calibrar.',
  imprecise_label: null,
};

function resposta(extra: Partial<ExpenditureCheckResponse> = {}): ExpenditureCheckResponse {
  return {
    user: { id: 2, username: 'aluno', full_name: null },
    today: '2026-11-02',
    applicable: true,
    unavailable_label: null,
    check: {
      windows: [COM_DADOS, SEM_DADOS],
      shadow_base: {
        kcal: 2300,
        confidence_level: null,
        last_update_day: null,
        algorithm_version: null,
        confidence_level_label: null,
        sentence: 'Frase da base em sombra.',
      },
    },
    ...extra,
  };
}

describe('ExpenditureCheckState', () => {
  it('primeira busca e não se aplica: nenhum rastro', () => {
    for (const saida of [estado(), estado(resposta({ applicable: false, check: null }))]) {
      expect(saida).not.toContain('gasto-balanca');
      expect(saida).not.toContain('role="status"');
    }
  });

  it('erro só sem dado: falha na atualização mantém o que estava na tela', () => {
    expect(estado(undefined, true)).toContain('Não foi possível carregar a comparação');
    expect(estado(resposta(), true)).toContain('Frase de quatorze dias.');
    expect(estado(resposta({ applicable: false, check: null }), true)).not.toContain('gasto-balanca');
  });

  it('indisponível: só o texto da API', () => {
    const saida = estado(resposta({ check: null, unavailable_label: 'Indisponível agora.' }));
    expect(saida).toContain('Indisponível agora.');
    expect(saida).not.toContain('Últimos');
  });

  it('cabeçalho: mostra o título recebido, sem recalcular pelos dias', () => {
    const saida = estado(resposta({ check: { ...resposta().check!, windows: [{ ...SEM_DADOS, used_days: 9, title: 'Título de exemplo' }] } }));
    expect(saida).toContain('Título de exemplo');
    expect(saida).not.toContain('Últimos');
  });

  it('janelas: números, selo, frases; sem dados não mostra número', () => {
    const saida = estado(resposta());
    expect(saida).toContain('Gasto estimado');
    const [curta, longa] = saida.split('Últimos ').slice(1);
    for (const texto of ['Selo de exemplo', '2.500 kcal', '2.000 kcal ± 300 kcal', '+500 kcal', 'Frase de quatorze dias.', 'Aviso de imprecisão.']) {
      expect(curta).toContain(texto);
    }
    expect(longa).toContain('Sem dados para calibrar.');
    expect(longa).not.toContain('Estimado');
    expect(longa).not.toContain('Diferença');
    expect(longa).toContain('Frase da base em sombra.');
  });
});

describe('query do quadro (rota lenta)', () => {
  // Mesmo `staleTime` de `providers.tsx`: com o padrão 0 a remontagem refaria a busca de qualquer jeito.
  const cliente = () => new QueryClient({ defaultOptions: { queries: { staleTime: 60_000 } } });
  const pendente = () => new Promise<ExpenditureCheckResponse>(() => {});
  const montar = (qc: QueryClient, queryFn: () => Promise<ExpenditureCheckResponse>) =>
    new QueryObserver(qc, { ...expenditureCheckQuery(2), queryFn }).subscribe(() => {});

  it('chave fora dos prefixos que as mutações esperam', () => {
    const chave: readonly unknown[] = nutritionKeys.expenditureCheck(2);
    const esperados: (readonly unknown[])[] = [
      ...targetsChangedKeys(),
      diaryKeys.all,
      dashboardKeys.all,
      checkinKeys.all,
      phasePeriodKeys.all,
      nutritionKeys.plans(2),
      nutritionKeys.preview(2),
    ];
    for (const prefixo of esperados) expect(prefixo.every((parte, i) => chave[i] === parte)).toBe(false);
    expect(chave).not.toEqual(nutritionKeys.expenditureCheck(3));
  });

  it('a espera das mutações e o refresh não aguardam a rota pendente', async () => {
    const qc = cliente();
    const busca = vi.fn(pendente);
    const sair = montar(qc, busca);
    await Promise.all([...targetsChangedKeys(), checkinKeys.all].map((queryKey) => qc.invalidateQueries({ queryKey })));
    expect(busca).toHaveBeenCalledTimes(1);
    expect(refreshExpenditureCheck(qc)).toBeUndefined();
    // Primeira busca ainda sem dado: o pedido anterior à mudança é descartado e sai outro.
    await vi.waitFor(() => expect(busca).toHaveBeenCalledTimes(2));
    expect(qc.getQueryState(nutritionKeys.expenditureCheck(2))?.status).toBe('pending');
    sair();
  });

  it('remontar refaz a busca com o cache na tela', () => {
    const qc = cliente();
    qc.setQueryData(nutritionKeys.expenditureCheck(2), resposta());
    const busca = vi.fn(pendente);
    const sair = montar(qc, busca);
    expect(busca).toHaveBeenCalledTimes(1);
    expect(qc.getQueryData(nutritionKeys.expenditureCheck(2))).toEqual(resposta());
    sair();
  });
});

/** Monta a tela com a API de mentira; a rota do quadro nunca responde. */
async function montarTela(Tela: ComponentType, permissions: Record<string, Record<string, string>>, cache?: ExpenditureCheckResponse) {
  api.mockReset().mockImplementation((caminho: string) => {
    if (caminho === '/auth/me') return Promise.resolve({ id: 2, username: 'aluno', permissions });
    // A prévia do plano também fica pendente: a tela não precisa dela aqui.
    if (caminho.startsWith('/nutrition/expenditure-check') || caminho.includes('/preview')) return new Promise(() => {});
    if (caminho.startsWith('/nutrition/checkin')) return Promise.resolve({ checkin: { id: 1 }, items: [] });
    return Promise.resolve({ items: [dubles.plano], user: { id: 2, username: 'aluno' } });
  });
  const host = document.body.appendChild(document.createElement('div'));
  const root = createRoot(host);
  const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, retry: false } } });
  // Cada tela usa a sua chave: o próprio usuário no check-in, o id no plano.
  if (cache) for (const id of [null, 2]) qc.setQueryData(nutritionKeys.expenditureCheck(id), cache);
  desmontar.push(async () => {
    await act(async () => root.unmount());
    host.remove();
  });
  await act(async () => {
    root.render(
      createElement(QueryClientProvider, { client: qc }, createElement(MantineProvider, { theme, env: 'test' }, createElement(Tela))),
    );
  });
  const botao = (rotulo: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.includes(rotulo));
  return {
    botao,
    clicar: async (rotulo: string) => {
      await vi.waitFor(() => expect(botao(rotulo)).toBeDefined(), ESPERA);
      await act(async () => botao(rotulo)!.click());
    },
    buscas: () => api.mock.calls.filter(([c]) => String(c).startsWith('/nutrition/expenditure-check')).length,
  };
}

const ESPERA = { timeout: 5_000 };
const COM_PLANO = { 'nutricao.plano': { ver: 'proprios' } };
const SEM_PLANO = { 'nutricao.checkin': { ver: 'proprios' } };

describe('quadro nas telas', () => {
  it('check-in: a resposta dispara nova busca, mesmo com a anterior pendente', async () => {
    const tela = await montarTela(CheckinClient, COM_PLANO);
    await vi.waitFor(() => expect(tela.buscas()).toBe(1), ESPERA);
    await tela.clicar('aceitar');
    await vi.waitFor(() => expect(tela.buscas()).toBe(2), ESPERA);
  });

  it('plano: salvar o rascunho e publicar disparam nova busca', async () => {
    const tela = await montarTela(PlanoClient, COM_PLANO);
    await vi.waitFor(() => expect(tela.buscas()).toBe(1), ESPERA);
    await tela.clicar('Novo rascunho');
    await tela.clicar('salvar');
    await vi.waitFor(() => expect(tela.buscas()).toBe(2), ESPERA);
    await tela.clicar('abrir');
    await tela.clicar('publicar');
    await vi.waitFor(() => expect(tela.buscas()).toBe(3), ESPERA);
  }, 30_000);

  it('sem nutricao.plano:ver: nenhuma das duas telas busca nem mostra o quadro, nem com cache', async () => {
    const quadro = () => document.querySelector('[data-testid="gasto-balanca"]');
    for (const [Tela, pronta] of [[CheckinClient, 'aceitar'], [PlanoClient, 'Novo rascunho']] as const) {
      for (const permissions of [COM_PLANO, SEM_PLANO]) {
        const tela = await montarTela(Tela, permissions, resposta());
        await vi.waitFor(() => expect(tela.botao(pronta)).toBeDefined(), ESPERA);
        if (permissions === COM_PLANO) await vi.waitFor(() => expect(quadro()).not.toBeNull(), ESPERA);
        else {
          expect(quadro()).toBeNull();
          expect(tela.buscas()).toBe(0);
        }
        for (const fim of desmontar.splice(0)) await fim();
      }
    }
  }, 30_000);
});
