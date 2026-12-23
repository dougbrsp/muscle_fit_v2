// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api';
import type { DayTraining } from '@/lib/nutrition-types';
import { TrainingKcalRow } from './TrainingKcalRow';

const api = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock('@/lib/api', async (original) => ({ ...(await original<typeof import('@/lib/api')>()), apiFetch: api.apiFetch }));

// As três formas da linha de gasto do dia (a tela só exibe o que o motor mandou):
// sem extra, treino + cardio e dia só com cardio (sem o rótulo "Treino").

let root: Root | null = null;
let host: HTMLElement;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ||= ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  root = null;
  host.remove();
  document.body.innerHTML = '';
});

async function montar(training: DayTraining) {
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(MantineProvider, { env: 'test' }, createElement(TrainingKcalRow, { training })));
  });
}

const BASE: DayTraining = { is_training_day: true, training_known: true, sessions: [], comparison: null };
const sessao = { id: 1, name: 'Treino A', calories_kcal: 428, calories_source: 'intervals', calories_source_label: 'Intervals', duration_seconds: 3600 };

describe('TrainingKcalRow: gasto do dia com cardio e caminhadas', () => {
  it('sem extra: como antes, sem linha de total', async () => {
    await montar({ ...BASE, sessions: [sessao], extra_activity: { kcal: 0, kcal_nature: null, items: [] }, activity_kcal: { training_kcal: 428, extra_kcal: 0, total_kcal: 428 } });
    expect(host.textContent).toContain('Treino do dia');
    expect(host.querySelector('[data-testid="gasto-atividade"]')).toBeNull();
  });

  it('resposta antiga sem os campos novos não quebra', async () => {
    await montar({ ...BASE, is_training_day: false });
    expect(host.textContent).toContain('Nenhum treino concluído neste dia.');
  });

  it('dia de fallback do modo automático: diz que o gasto foi estimado pelo fator, sem sugerir soma', async () => {
    await montar({
      ...BASE,
      sessions: [sessao],
      tdee_basis: 'auto_fallback',
      tdee_basis_note: 'Estimado pelo fator: Intervals sem sincronizar. O treino e o cardio deste dia não foram somados ao gasto.',
      extra_activity: { kcal: 0, kcal_nature: null, items: [] },
      activity_kcal: { training_kcal: 428, extra_kcal: 0, total_kcal: 428 },
    });
    expect(host.querySelector('[data-testid="gasto-fallback"]')?.textContent).toContain('Intervals sem sincronizar');
    expect(host.querySelector('[data-testid="gasto-atividade"]')).toBeNull();
  });

  it('dia de plano adaptativo (sem aviso de fallback): mostra treino e cardio como atividade, sem rótulo de modo legado', async () => {
    await montar({
      ...BASE,
      sessions: [sessao],
      tdee_basis: 'adaptive',
      tdee_basis_note: null,
      extra_activity: { kcal: 0, kcal_nature: null, items: [] },
      activity_kcal: { training_kcal: 428, extra_kcal: 0, total_kcal: 428 },
    });
    expect(host.querySelector('[data-testid="gasto-fallback"]')).toBeNull();
    expect(host.textContent).not.toMatch(/fator|embutido|somado à parte/i);
  });

  it.each([
    ['Rótulo da API', ' (Rótulo da API).'],
    [undefined, '.'],
  ])('dia misto: mostra o usado pelo motor e o partial_label da API (%s)', async (partial_label, fim) => {
    const valor = (kcal: number | null) => ({ kcal, kcal_nature: null, nature: null, quality: null, limitations: [] }) as never;
    await montar({
      ...BASE,
      sessions: [sessao],
      comparison: {
        reported: valor(848),
        estimated: valor(900),
        used: valor(880),
        sides: [],
        partial: true,
        partial_label,
      },
    });
    const texto = (host.querySelector('[data-testid="treino-parcial"]')?.textContent ?? '').replace(/ /g, ' ');
    expect(texto).toBe(`Usado pelo motor: 880 kcal${fim}`);
  });

  it('atividade tardia: mostra o rótulo do backend; sem a chave não aparece', async () => {
    const label = 'Atividade que não entrou na meta deste dia: +212 kcal';
    await montar({ ...BASE, late_activity: { kcal: 212, label } });
    expect(host.querySelector('[data-testid="atividade-tardia"]')?.textContent).toBe(label);
    await act(async () => root!.unmount());
    root = null;
    await montar(BASE);
    expect(host.querySelector('[data-testid="atividade-tardia"]')).toBeNull();
  });

  it('treino + cardio: mostra a separação e o total', async () => {
    await montar({
      ...BASE,
      sessions: [sessao],
      extra_activity: {
        kcal: 395,
        kcal_nature: 'reported',
        items: [
          { kind: 'cardio', calories_kcal: 51, label: 'Walk' },
          { kind: 'cardio', calories_kcal: 79, label: 'Walk' },
          { kind: 'cardio', calories_kcal: 265, label: 'VirtualRun' },
        ],
      },
      activity_kcal: { training_kcal: 428, extra_kcal: 395, total_kcal: 823 },
    });
    const linha = (host.querySelector('[data-testid="gasto-atividade"]')?.textContent ?? '').replace(/ /g, ' ');
    expect(linha).toBe('Treino 428 kcal + Atividades do Intervals 395 kcal = 823 kcal');
    expect(host.textContent).toContain('VirtualRun');
    expect(host.textContent).toContain('Treino do dia');
  });

  it('dia só com cardio: sem o rótulo "Treino" e sem "nenhum treino concluído"', async () => {
    await montar({
      is_training_day: false,
      training_known: true,
      sessions: [],
      comparison: null,
      extra_activity: { kcal: 427, kcal_nature: 'reported', items: [{ kind: 'cardio', calories_kcal: 427, label: 'VirtualRun' }] },
      activity_kcal: { training_kcal: null, extra_kcal: 427, total_kcal: 427 },
    });
    const texto = (host.textContent ?? '').replace(/ /g, ' ');
    expect(texto).toContain('Atividades do dia');
    expect(texto).toContain('Atividades do Intervals 427 kcal');
    expect(texto).not.toContain('Treino do dia');
    expect(texto).not.toContain('Nenhum treino');
    expect(texto).not.toMatch(/Treino \d/);
  });

  const REAL = { id: 'i7', name: 'Corrida', kind: 'cardio', start: '2026-12-05T07:30:00', duration_minutes: 40, kcal: 350 };

  it('atividade importada realizada aparece e some o "Nenhum treino concluído"', async () => {
    await montar({ ...BASE, is_training_day: false, realized_imported_activities: [REAL] });
    const texto = host.textContent ?? '';
    expect(texto).toContain('Corrida');
    expect(texto).toContain('07:30');
    expect(texto).toContain('Intervals');
    expect(texto).toContain('Atividades do dia');
    expect(texto).not.toContain('Nenhum treino');
  });

  it('sem atividade importada mantém "Nenhum treino concluído"', async () => {
    await montar({ ...BASE, is_training_day: false, realized_imported_activities: [] });
    expect(host.textContent).toContain('Nenhum treino');
    expect(host.querySelector('[data-testid="realizada-importada"]')).toBeNull();
  });

  it('atividade que já vem em extra_activity não é duplicada', async () => {
    await montar({
      ...BASE,
      is_training_day: false,
      realized_imported_activities: [REAL],
      extra_activity: { kcal: 350, kcal_nature: 'reported', items: [{ kind: 'cardio', calories_kcal: 350, label: 'Corrida', activity_id: 'i7' }] },
      activity_kcal: { training_kcal: null, extra_kcal: 350, total_kcal: 350 },
    });
    expect(host.querySelectorAll('[data-testid="realizada-importada"]').length).toBe(0);
    expect(host.querySelectorAll('[data-testid="extra-item"]').length).toBe(1);
  });

  it('item com correção manual mostra o selo Manual; sem correção não', async () => {
    await montar({
      ...BASE,
      extra_activity: {
        kcal: 150,
        kcal_nature: 'reported',
        items: [
          { kind: 'cardio', calories_kcal: 100, label: 'Walk', correction: { action: 'reclassify', energy_kind: 'active' } },
          { kind: 'cardio', calories_kcal: 50, label: 'Run' },
        ],
      },
      activity_kcal: { training_kcal: null, extra_kcal: 150, total_kcal: 150 },
    });
    const itens = Array.from(host.querySelectorAll('[data-testid="extra-item"]'));
    expect(itens[0].querySelector('[data-testid="extra-manual"]')?.textContent).toBe('Manual');
    expect(itens[1].querySelector('[data-testid="extra-manual"]')).toBeNull();
  });

  it('itens mostram o líquido, o desconto em texto secundário e a excluída riscada com o motivo', async () => {
    await montar({
      ...BASE,
      sessions: [sessao],
      labels: { activities_title: 'Atividades do Intervals', net_suffix: 'líquido do repouso da sessão', excluded_reasons: { duplicate: 'duplicada' } },
      comparison: {
        reported: { kcal: 428, kcal_nature: 'reported', nature: null, quality: null, limitations: [] },
        estimated: { kcal: 400, kcal_nature: 'met', nature: null, quality: null, limitations: [] },
        used: { kcal: 428, kcal_nature: 'reported', nature: null, quality: null, limitations: [] },
        used_net_kcal: 354,
        sides: [{ kcal_nature: 'reported', is_used: true, value: { kcal: 428, kcal_nature: 'reported', nature: null, quality: null, limitations: [] } }],
      },
      extra_activity: {
        kcal: 90,
        kcal_nature: 'reported',
        items: [
          { kind: 'cardio', calories_kcal: 100, label: 'Walk', gross_kcal: 100, resting_discount_kcal: 10, net_kcal: 90, excluded_reason: null },
          { kind: 'cardio', calories_kcal: 50, label: 'Run', gross_kcal: 50, resting_discount_kcal: 0, net_kcal: 0, excluded_reason: 'duplicate' },
        ],
      },
      activity_kcal: { training_kcal: 354, extra_kcal: 90, total_kcal: 444 },
    });
    const itens = Array.from(host.querySelectorAll('[data-testid="extra-item"]')).map((e) => (e.textContent ?? '').replace(/ /g, ' '));
    expect(itens[0]).toContain('Walk · 90 kcal');
    expect(itens[0]).toContain('bruto 100 kcal − repouso 10 kcal');
    expect(itens[1]).toContain('não somada: duplicada');
    const usado = (host.querySelector('[data-testid="treino-usado-liquido"]')?.textContent ?? '').replace(/ /g, ' ');
    expect(usado).toContain('354 kcal');
    expect(usado).toContain('líquido do repouso da sessão');
  });

  it('modelo de força (#643): mostra o rótulo da API na comparação e no item sem vínculo; sem o bloco, nada', async () => {
    const modelo = (label: string) => ({ model_version: 'v1', met: 3.6, density: 0.5, minutes: 90, duration_source: 'session', watch_kcal: 600, label });
    const valor = { kcal: 400, kcal_nature: 'met', nature: null, quality: null, limitations: [] };
    const dia = (comModelo: boolean): DayTraining => ({
      ...BASE,
      sessions: [sessao],
      training_block: { gross_kcal: 500, resting_discount_kcal: 100, kcal: 400 },
      comparison: { reported: valor, estimated: valor, used: valor, sides: [], ...(comModelo ? { strength_model: modelo('Rótulo da sessão') } : {}) },
      extra_activity: {
        kcal: 200,
        kcal_nature: 'met',
        items: [
          { kind: 'strength', calories_kcal: 200, label: 'Força avulsa', ...(comModelo ? { strength_model: modelo('Rótulo do item') } : {}) },
        ],
      },
    });
    const ler = (id: string) => host.querySelector(`[data-testid="${id}"]`)?.textContent;
    await montar(dia(true));
    expect(ler('treino-modelo-forca')).toBe('Rótulo da sessão');
    expect(host.querySelector('[data-testid="extra-item"] [data-testid="extra-modelo-forca"]')?.textContent).toBe('Rótulo do item');
    expect(ler('treino-desconto')).toContain('Treino: bruto');
    await act(async () => root!.unmount());
    root = null;
    await montar(dia(false));
    expect(ler('treino-modelo-forca')).toBeUndefined();
    expect(ler('extra-modelo-forca')).toBeUndefined();
    expect(ler('treino-desconto')).toContain('Treino: bruto');
  });

  it('NEAT: sessão com passos mostra líquido, crédito e extra com os rótulos da API (cadência real e estimada)', async () => {
    const rotulos = { activity_net: 'Gasto líquido', steps_credit: 'Crédito de passos', steps: 'Passos', steps_estimated: 'estimado', extra: 'Extra' };
    const sessaoPassos = (steps: number, estimated: boolean) => ({ activity_net_kcal: 300, steps_credit_kcal: 120, steps, steps_estimated: estimated, extra_kcal: 180 });
    await montar({
      ...BASE,
      labels: { activities_title: 'Atividades do Intervals', net_suffix: 'líquido', excluded_reasons: {}, step_session: rotulos },
      extra_activity: {
        kcal: 360,
        kcal_nature: 'reported',
        items: [
          { kind: 'cardio', calories_kcal: 300, label: 'Walk', net_kcal: 180, excluded_reason: null, step_session: sessaoPassos(3000, false) },
          { kind: 'cardio', calories_kcal: 300, label: 'Run', net_kcal: 180, excluded_reason: null, step_session: sessaoPassos(5100, true) },
          { kind: 'cardio', calories_kcal: 50, label: 'Ride', net_kcal: 50, excluded_reason: null },
        ],
      },
      activity_kcal: { training_kcal: null, extra_kcal: 410, total_kcal: 410 },
    });
    const linhas = Array.from(host.querySelectorAll('[data-testid="extra-item"]'));
    const t = (i: number) => (linhas[i].querySelector('[data-testid="extra-passos"]')?.textContent ?? '').replace(/ /g, ' ');
    expect(t(0)).toBe('Gasto líquido 300 kcal − Crédito de passos 120 kcal (Passos 3.000) = Extra 180 kcal');
    expect(t(1)).toContain('Passos 5.100 · estimado');
    expect(linhas[2].querySelector('[data-testid="extra-passos"]')).toBeNull();
  });
});

describe('TrainingKcalRow: treino previsto de hoje (#385 L95a)', () => {
  const HOJE = '2026-11-30';
  let qc: QueryClient;

  async function montarComData(training: DayTraining, cardioForecastDismissed?: boolean) {
    qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
    vi.spyOn(qc, 'invalidateQueries');
    root = createRoot(host);
    await act(async () => {
      root!.render(
        createElement(
          QueryClientProvider,
          { client: qc },
          createElement(MantineProvider, { env: 'test' }, createElement(TrainingKcalRow, { training, date: HOJE, cardioForecastDismissed })),
        ),
      );
    });
  }
  const botao = (texto: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.includes(texto));
  const texto = () => (host.textContent ?? '').replace(/ /g, ' ');
  const oferta = { available: true, slot: 'B', template_id: 7, minutes: 52.4 };

  beforeEach(() => {
    api.apiFetch.mockReset();
  });

  it('sem data (ou sem oferta/retrato) não mostra nada do previsto', async () => {
    await montar({ ...BASE, planned_training_offer: oferta });
    expect(host.querySelector('[data-testid="treino-previsto"]')).toBeNull();
  });

  it('com a oferta mostra o botão; o clique chama a rota e atualiza o dia', async () => {
    api.apiFetch.mockResolvedValue({});
    await montarComData({ ...BASE, is_training_day: false, planned_training_offer: oferta });
    const b = botao('Vou treinar hoje');
    expect(b?.textContent?.replace(/ /g, ' ')).toBe('Vou treinar hoje (Treino B, ~52 min)');
    await act(async () => b!.click());
    expect(api.apiFetch).toHaveBeenCalledWith(`/nutrition/days/${HOJE}/planned-training`, { method: 'POST' });
    expect(qc.invalidateQueries).toHaveBeenCalledWith({ queryKey: ['nutrition-diary'] });
  });

  it('previsto pelo botão: mostra slot, minutos, kcal, o selo e o Desfazer (DELETE)', async () => {
    api.apiFetch.mockResolvedValue({});
    await montarComData({
      ...BASE,
      is_training_day: false,
      planned_training: { slot: 'B', template_id: 7, minutes: 52.4, kcal: 310, source: 'button' },
    });
    expect(texto()).toContain('Treino B previsto: ~52 min, 310 kcal');
    expect(texto()).toContain('previsto');
    expect(botao('Vou treinar hoje')).toBeUndefined();
    await act(async () => botao('Desfazer')!.click());
    expect(api.apiFetch).toHaveBeenCalledWith(`/nutrition/days/${HOJE}/planned-training`, { method: 'DELETE' });
    expect(qc.invalidateQueries).toHaveBeenCalled();
  });

  it('previsto com kcal null (a meta não somou): mostra slot e minutos, sem kcal', async () => {
    await montarComData({
      ...BASE,
      is_training_day: false,
      planned_training: { slot: 'B', template_id: 7, minutes: 52.4, kcal: null, source: 'button' },
    });
    expect(texto()).toContain('Treino B previsto: ~52 min');
    expect(texto()).not.toContain('kcal');
    expect(botao('Desfazer')).toBeDefined();
  });

  it.each([
    ['B', 'Treino B'],
    ['Treino B', 'Treino B'],
    ['Treino', 'Treino'],
  ])('slot "%s" não duplica a palavra Treino (botão e previsto)', async (slot, rotulo) => {
    await montarComData({ ...BASE, is_training_day: false, planned_training_offer: { ...oferta, slot } });
    expect(botao('Vou treinar hoje')?.textContent?.replace(/ /g, ' ')).toBe(`Vou treinar hoje (${rotulo}, ~52 min)`);
    await act(async () => root!.unmount());
    root = null;
    await montarComData({
      ...BASE,
      is_training_day: false,
      planned_training: { slot, template_id: 7, minutes: 52.4, kcal: null, source: 'button' },
    });
    expect(texto()).toContain(`${rotulo} previsto: ~52 min`);
    expect(texto()).not.toContain('Treino Treino');
  });

  it('previsto pelo início da sessão: sem Desfazer, com "treino iniciado no app"', async () => {
    await montarComData({
      ...BASE,
      is_training_day: false,
      planned_training: { slot: 'A', template_id: 7, minutes: 60, kcal: 350, source: 'session_start' },
    });
    expect(botao('Desfazer')).toBeUndefined();
    expect(texto()).toContain('treino iniciado no app');
  });

  it('erro 422 mostra a mensagem do backend', async () => {
    api.apiFetch.mockRejectedValue(
      new ApiError('x', 422, { error: 'planned_training_not_today', message: 'O treino previsto só vale para hoje.' }),
    );
    await montarComData({ ...BASE, is_training_day: false, planned_training_offer: oferta });
    await act(async () => botao('Vou treinar hoje')!.click());
    await act(async () => new Promise((r) => setTimeout(r, 0)));
    expect(host.querySelector('[data-testid="treino-previsto-erro"]')?.textContent).toContain('O treino previsto só vale para hoje.');
  });

  it('oferta indisponível mostra o rótulo do motivo vindo do backend', async () => {
    await montarComData({
      ...BASE,
      is_training_day: false,
      planned_training_offer: { available: false, error: 'planned_training_no_template', message: 'Sem Modelo ativo.' },
    });
    expect(botao('Vou treinar hoje')).toBeUndefined();
    expect(host.querySelector('[data-testid="treino-previsto-indisponivel"]')?.textContent).toBe('Sem Modelo ativo.');
  });

  describe('previsão de cardio (#606)', () => {
  // Espera a mutação assíncrona terminar de renderizar (até ~1 s), em vez de um único tick.
  async function esperar(cond: () => boolean) {
    for (let i = 0; i < 50 && !cond(); i++) await act(async () => new Promise((r) => setTimeout(r, 20)));
  }
  it('campo ausente: a ação não aparece', async () => {
    await montarComData(BASE);
    expect(host.querySelector('[data-testid="previsao-cardio"]')).toBeNull();
  });

  it('false: "Dispensar" chama o PUT e atualiza as queries', async () => {
    api.apiFetch.mockResolvedValue({});
    await montarComData(BASE, false);
    await act(async () => botao('Dispensar previsão de cardio de hoje')!.click());
    await esperar(() => vi.mocked(qc.invalidateQueries).mock.calls.length > 0);
    expect(api.apiFetch).toHaveBeenCalledWith(`/nutrition/days/${HOJE}/cardio-forecast-dismissal`, { method: 'PUT' });
    expect(qc.invalidateQueries).toHaveBeenCalledWith({ queryKey: ['nutrition-diary'] });
  });

  it('true: "Restaurar" chama o DELETE; erro mostra a mensagem da API', async () => {
    api.apiFetch.mockRejectedValue(new ApiError('x', 422, { error: 'cardio_forecast_dismissal_not_today', message: 'Só vale para hoje.' }));
    await montarComData(BASE, true);
    expect(botao('Dispensar')).toBeUndefined();
    await act(async () => botao('Restaurar previsão')!.click());
    await esperar(() => host.querySelector('[data-testid="previsao-cardio-erro"]') !== null);
    expect(api.apiFetch).toHaveBeenCalledWith(`/nutrition/days/${HOJE}/cardio-forecast-dismissal`, { method: 'DELETE' });
    expect(host.querySelector('[data-testid="previsao-cardio-erro"]')?.textContent).toContain('Só vale para hoje.');
  });
  });
});
