// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { createElement, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import type { AdaptiveEnergy, AdaptiveEnergyState } from '@/lib/nutrition-dashboard';
import { adaptiveLabel, ADAPTIVE_CODES } from '@/lib/nutrition-dashboard';
import motorConstants from '@/lib/motor-constants.generated.json';
import { AdaptiveEnergyCard } from './AdaptiveEnergyCard';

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

async function montar(energy: AdaptiveEnergy | null | undefined) {
  root = createRoot(host);
  await act(async () => {
    root!.render(createElement(MantineProvider, { env: 'test' }, createElement(AdaptiveEnergyCard, { energy })));
  });
}

const texto = () => (host.textContent ?? '').replace(/ /g, ' ');

const ESTADO: AdaptiveEnergyState = {
  base_tdee: 2500,
  activity_calories_today: 300,
  average_activity_calories: 250,
  activity_adjustment: 50,
  estimated_tdee_today: 2550,
  confidence_level: 'medium',
  valid_days: 12,
  window_days: 21,
  last_update_date: '2026-11-04',
  trend_weight_kg: 80.4,
  weight_slope_kg_per_week: -0.35,
  suspension_reasons: [],
  data_quality_flags: [],
};

const ATIVIDADE = {
  id: 1,
  start: '2026-11-04T07:00:00',
  duration_minutes: 45,
  name: 'Corrida leve',
  reported_kcal: 500,
  calorie_mode: 'active',
  source: 'intervals_icu',
  active_kcal: 420,
  counts_in_total: true,
  flags: [],
  possible_duplicate_of: [],
};

describe('AdaptiveEnergyCard', () => {
  it('códigos de estado do mapa de cores existem no espelho e são distintos', () => {
    const { stateProvisional, stateConfirmed, stateNoData } = ADAPTIVE_CODES;
    const codigos = [stateProvisional, stateConfirmed, stateNoData];
    expect(codigos.every((c) => typeof c === 'string' && c.length > 0) && new Set(codigos).size === 3).toBe(true);
  });

  it('bloco ausente: não aparece', async () => {
    await montar(undefined);
    expect(host.querySelector('[data-testid="adaptativo-cartao"], [data-testid="adaptativo-indisponivel"]')).toBeNull();
    expect(host.textContent).not.toContain('Gasto adaptativo');
  });

  it('indisponível: só o aviso curto e o selo de sombra', async () => {
    await montar({ available: false, applied: false, unavailable_reason: 'no_data', unavailable_reason_label: 'Ainda sem dados.', state: null, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-indisponivel"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-selo"]')?.textContent).toContain('ainda não altera suas metas');
    expect(host.querySelector('[data-testid="adaptativo-cartao"]')).toBeNull();
  });

  it('completo: valores prontos do payload, confiança com dias válidos', async () => {
    await montar({ available: true, applied: false, state: ESTADO, days: [{ day: '2026-11-04', confirmed: true, activities: [ATIVIDADE] }] });
    const t = texto();
    expect(t).toContain('2.500 kcal');
    expect(t).toContain('2.550 kcal');
    expect(host.querySelector('[data-testid="adaptativo-confianca"]')?.textContent).toBe('Média (12 de 21 dias válidos)');
    expect(t).toContain('-0,35 kg/semana');
    expect(host.querySelector('[data-testid="adaptativo-falta"]')).toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-atividade"]')).toBeNull();
    const botao = host.querySelector('[data-testid="adaptativo-atividades-toggle"]') as HTMLElement;
    expect(botao.getAttribute('aria-expanded')).toBe('false');
    expect(document.getElementById(botao.getAttribute('aria-controls') ?? '')?.hasAttribute('hidden')).toBe(true);
    await act(async () => {
      botao.click();
    });
    expect(botao.getAttribute('aria-expanded')).toBe('true');
    expect(document.getElementById(botao.getAttribute('aria-controls') ?? '')?.hasAttribute('hidden')).toBe(false);
    const a = texto();
    expect(a).toContain('Corrida leve');
    expect(a).toContain('45 min');
    expect(a).toContain('Informada: 500 kcal');
    expect(a).toContain('Ativa normalizada: 420 kcal');
    expect(a).toContain(adaptiveLabel('day_sync_status', 'confirmed'));
  });

  it('com pendências: lista o que falta com have/need', async () => {
    await montar({
      available: true,
      applied: false,
      state: { ...ESTADO, suspension_reasons: [
          { code: 'weighins_below_min', have: 3, need: 7 },
          { code: 'weight_slope_implausible', have: null, need: null },
        ], data_quality_flags: ['bmr_missing'] },
      days: [],
    });
    const falta = host.querySelector('[data-testid="adaptativo-falta"]')?.textContent ?? '';
    expect(falta).toContain('Poucas pesagens por semana. (3 de 7)');
    // Sem `have`/`need` numéricos: só o rótulo, sem "(- de -)".
    expect(falta).toContain('A variação de peso na janela é grande demais para ser confiável.');
    expect(falta).not.toContain('(- de -)');
    expect(falta).not.toMatch(/confiável\. \(/);
    expect(falta).toContain('Sem taxa metabólica basal calculável.');
  });

  it('flag de treino sem peso nem calorias mostra o rótulo do motor', async () => {
    await montar({ available: true, applied: false, state: { ...ESTADO, data_quality_flags: ['app_session_without_load'] }, days: [] });
    expect(host.textContent ?? '').toContain(adaptiveLabel('data_quality_flag', 'app_session_without_load'));
    expect(adaptiveLabel('data_quality_flag', 'app_session_without_load')).toBe('Treino sem peso nem calorias não entra no ajuste de hoje.');
  });

  it('possível duplicata e fora do total, com dia pendente de sincronização', async () => {
    await montar({
      available: true,
      applied: false,
      state: ESTADO,
      days: [
        { day: '2026-11-04', confirmed: false, activities: [{ ...ATIVIDADE, possible_duplicate_of: [2], counts_in_total: false }] },
      ],
    });
    await act(async () => {
      (host.querySelector('[data-testid="adaptativo-atividades-toggle"]') as HTMLElement).click();
    });
    expect(host.querySelector('[data-testid="adaptativo-duplicata"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-fora-total"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-dia-pendente"]')?.textContent).toContain(adaptiveLabel('day_sync_status', 'pending'));
  });

  it('em uso no plano (applied=true): título e selo coerentes, sem "em sombra"', async () => {
    await montar({ available: true, applied: true, state: ESTADO, days: [] });
    const titulo = host.querySelector('h4')?.textContent ?? '';
    const selo = host.querySelector('[data-testid="adaptativo-selo"]')?.textContent ?? '';
    expect(titulo).toBe('Gasto adaptativo');
    expect(selo).toBe('Em uso no seu plano');
    expect(titulo).not.toContain('sombra');
    expect(selo).not.toContain('sombra');
  });

  it('provisório: selo do espelho, atividade computada com origens e "Atividade hoje" some', async () => {
    const state = { ...ESTADO, activity_calories_today: null, activity_adjustment_state: 'provisional', provisional_activity_calories: 700, provisional_imported_calories: 500, provisional_app_only_calories: 200 };
    await montar({ available: true, applied: true, adjustment_usage: 'live', adjustment_usage_label: 'Em uso no plano vigente', state, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-estado-ajuste"]')?.textContent).toBe(adaptiveLabel('adjustment_state', 'provisional'));
    expect(host.querySelector('[data-testid="adaptativo-provisorio"]')?.textContent).toContain('700 kcal');
    expect(host.textContent).toContain(adaptiveLabel('provisional_text', 'title'));
    const origens = host.querySelector('[data-testid="adaptativo-provisorio-origens"]')?.textContent ?? '';
    expect(origens).toContain('500 kcal');
    expect(origens).toContain('200 kcal');
    expect(texto()).not.toContain('Atividade hoje');
    expect(host.querySelector('[data-testid="adaptativo-uso"]')?.textContent).toBe('Em uso no plano vigente');
  });

  it('confirmado e sem dados: só o selo; sem origens quando só há uma', async () => {
    await montar({ available: true, applied: true, state: { ...ESTADO, activity_adjustment_state: 'confirmed' }, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-estado-ajuste"]')?.textContent).toBe(adaptiveLabel('adjustment_state', 'confirmed'));
    expect(host.querySelector('[data-testid="adaptativo-provisorio"]')).toBeNull();
    expect(texto()).toContain('Atividade hoje');
    await act(async () => root?.unmount());
    host.innerHTML = '';
    await montar({ available: true, applied: true, state: { ...ESTADO, activity_adjustment_state: 'no_data', provisional_activity_calories: 90, provisional_imported_calories: 90, provisional_app_only_calories: 0 }, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-estado-ajuste"]')?.textContent).toBe(adaptiveLabel('adjustment_state', 'no_data'));
    expect(host.querySelector('[data-testid="adaptativo-provisorio-origens"]')).toBeNull();
  });

  it('resposta antiga sem campos novos: sem selo de estado nem de uso', async () => {
    await montar({ available: true, applied: false, state: ESTADO, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-estado-ajuste"]')).toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-uso"]')).toBeNull();
    expect(texto()).toContain('Atividade hoje300 kcal');
  });

  it('simulação (preview): o texto de uso vem da API', async () => {
    await montar({ available: true, applied: false, adjustment_usage: 'preview', adjustment_usage_label: 'Simulação (prévia do plano)', state: ESTADO, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-uso"]')?.textContent).toBe('Simulação (prévia do plano)');
  });

  it('um único selo de uso: o da API; o antigo só sem o campo da API', async () => {
    await montar({ available: true, applied: false, adjustment_usage: 'preview', adjustment_usage_label: 'Simulação (prévia do plano)', state: ESTADO, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-uso"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-selo"]')).toBeNull();
    await act(async () => root?.unmount());
    host.innerHTML = '';
    await montar({ available: true, applied: false, state: ESTADO, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-uso"]')).toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-selo"]')).not.toBeNull();
  });

  it('no_data com atividade do dia: mostra a atividade e a natureza das calorias da parcela do app', async () => {
    const base = { ...ESTADO, activity_calories_today: null, activity_adjustment_state: 'no_data', provisional_activity_calories: 700, provisional_imported_calories: 500, provisional_app_only_calories: 200 };
    const natureza = () => host.querySelector('[data-testid="adaptativo-provisorio-natureza"]')?.textContent ?? '';
    const est = adaptiveLabel('provisional_kcal_nature', 'estimated');
    const inf = adaptiveLabel('provisional_kcal_nature', 'reported');
    await montar({ available: true, applied: true, state: { ...base, provisional_app_only_sessions: 2, provisional_app_only_estimated_sessions: 2 }, days: [] });
    expect(host.querySelector('[data-testid="adaptativo-provisorio"]')?.textContent).toContain('700 kcal');
    expect(host.querySelector('[data-testid="adaptativo-estado-ajuste"]')?.textContent).toBe(adaptiveLabel('adjustment_state', 'no_data'));
    expect(natureza()).toContain(est);
    expect(natureza()).not.toContain(inf);
    for (const [sessoes, estimadas, esperado] of [[2, 0, [inf]], [2, 1, ['2 sessões: 1', est, inf]]] as const) {
      await act(async () => root?.unmount());
      host.innerHTML = '';
      await montar({ available: true, applied: true, state: { ...base, provisional_app_only_sessions: sessoes, provisional_app_only_estimated_sessions: estimadas }, days: [] });
      for (const t of esperado) expect(natureza()).toContain(t);
    }
    await act(async () => root?.unmount());
    host.innerHTML = '';
    await montar({ available: true, applied: true, state: base, days: [] });
    expect(natureza()).toBe('');
  });

  it('em sombra (applied=false): título e selo coerentes, ambos dizem sombra', async () => {
    await montar({ available: true, applied: false, state: ESTADO, days: [] });
    const titulo = host.querySelector('h4')?.textContent ?? '';
    const selo = host.querySelector('[data-testid="adaptativo-selo"]')?.textContent ?? '';
    expect(titulo).toBe('Gasto adaptativo (em sombra)');
    expect(selo).toBe('Em sombra: ainda não altera suas metas');
  });

  it('rótulos conhecidos vêm do JSON gerado, nunca do código cru', () => {
    expect(adaptiveLabel('confidence_level', 'high')).not.toBe('high');
    expect(adaptiveLabel('suspension_reason', 'complete_days_below_min')).not.toBe('complete_days_below_min');
    expect(adaptiveLabel('unavailable_reason', 'no_data')).not.toBe('no_data');
    // Todo código do JSON resolve para o texto do próprio JSON.
    const blocos = (motorConstants.nutrition as unknown as { adaptive_energy_labels: Record<string, Record<string, string>> }).adaptive_energy_labels;
    expect(Object.keys(blocos).sort()).toEqual(
      [
        'activity_correction_action',
        'activity_correction_energy_kind',
        'activity_flag',
        'activity_kcal_classification',
        'activity_source',
        'adjustment_state',
        'adjustment_usage',
        'calorie_mode',
        'completeness_source',
        'confidence_level',
        'data_quality_flag',
        'day_confirmation_source',
        'day_sync_status',
        'plan_event_kind',
        'provisional_kcal_nature',
        'provisional_origin',
        'provisional_text',
        'quality_component',
        'report_adaptive_basis',
        'suspension_reason',
        'unavailable_reason',
        'window_selection_reason',
      ],
    );
    for (const [grupo, codigos] of Object.entries(blocos)) {
      for (const [codigo, texto] of Object.entries(codigos)) {
        expect(texto.length).toBeGreaterThan(0);
        expect(adaptiveLabel(grupo, codigo)).toBe(texto);
        expect(texto).not.toBe(codigo);
      }
    }
  });
});

describe('AdaptiveEnergyCard: selo único', () => {
  const titulo = () => host.querySelector('h4')?.textContent ?? '';
  const disponivel = (extra: Partial<AdaptiveEnergy>, estado: Partial<AdaptiveEnergyState> = {}): AdaptiveEnergy => ({
    available: true,
    applied: true,
    state: { ...ESTADO, ...estado },
    days: [],
    ...extra,
  });

  it('com o uso da API: título sem "em sombra" e um único selo (o da API), mesmo com applied false', async () => {
    await montar(disponivel({ applied: false, adjustment_usage: 'live', adjustment_usage_label: 'Em uso no seu plano vigente' }));
    expect(titulo()).toBe('Gasto adaptativo');
    expect(host.querySelector('[data-testid="adaptativo-uso"]')?.textContent).toBe('Em uso no seu plano vigente');
    expect(host.querySelector('[data-testid="adaptativo-selo"]')).toBeNull();
    expect(texto()).not.toContain('em sombra');
  });

  it('sem o uso da API: comportamento antigo (título e selo seguem applied)', async () => {
    await montar(disponivel({ applied: false }));
    expect(titulo()).toBe('Gasto adaptativo (em sombra)');
    expect(host.querySelector('[data-testid="adaptativo-uso"]')).toBeNull();
    expect(host.querySelector('[data-testid="adaptativo-selo"]')?.textContent).toContain('ainda não altera suas metas');
  });
});
