import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it, vi } from 'vitest';

import { ApiError } from './api';
import type { QueryClient } from '@tanstack/react-query';
import {
  clearPlannedTraining,
  dismissCardioForecast,
  restoreCardioForecast,
  invalidateNutritionAfterActivityChange,
  isNoPublishedPlan,
  nutritionErrorCode,
  nutritionErrorInfo,
  setPlannedTraining,
} from './nutrition-api';

const api = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock('./api', async (original) => ({ ...(await original<typeof import('./api')>()), apiFetch: api.apiFetch }));

describe('nutrition-api: treino previsto de hoje (#385 L95a)', () => {
  it('POST marca e DELETE desfaz na rota do dia; user_id só quando informado', () => {
    setPlannedTraining('2026-11-30');
    expect(api.apiFetch).toHaveBeenLastCalledWith('/nutrition/days/2026-11-30/planned-training', { method: 'POST' });
    clearPlannedTraining('2026-11-30', 42);
    expect(api.apiFetch).toHaveBeenLastCalledWith('/nutrition/days/2026-11-30/planned-training?user_id=42', { method: 'DELETE' });
  });
});

describe('nutrition-api: previsão de cardio (#606)', () => {
  it('PUT dispensa e DELETE restaura na rota do dia', () => {
    dismissCardioForecast('2026-12-20');
    expect(api.apiFetch).toHaveBeenLastCalledWith('/nutrition/days/2026-12-20/cardio-forecast-dismissal', { method: 'PUT' });
    restoreCardioForecast('2026-12-20');
    expect(api.apiFetch).toHaveBeenLastCalledWith('/nutrition/days/2026-12-20/cardio-forecast-dismissal', { method: 'DELETE' });
    dismissCardioForecast('2026-12-20', 42);
    expect(api.apiFetch).toHaveBeenLastCalledWith('/nutrition/days/2026-12-20/cardio-forecast-dismissal?user_id=42', { method: 'PUT' });
    restoreCardioForecast('2026-12-20', 42);
    expect(api.apiFetch).toHaveBeenLastCalledWith('/nutrition/days/2026-12-20/cardio-forecast-dismissal?user_id=42', { method: 'DELETE' });
  });
});

describe('nutrition-api: erros das fontes externas (L3b) chegam com o texto da API', () => {
  it('429 do limite do OFF e 422 da importação: mensagem e itens rotulados pelo motor', () => {
    const limite = new ApiError('x', 429, { error: 'off_daily_limit', message: 'Limite do dia atingido.', limit: 30 });
    expect(nutritionErrorCode(limite)).toBe('off_daily_limit');
    expect(nutritionErrorInfo(limite, 'falhou')).toEqual({ message: 'Limite do dia atingido.', items: [] });
    const recusada = new ApiError('x', 422, {
      error: 'invalid_external_food',
      message: 'Cadastre manualmente.',
      errors: [{ code: 'missing_field:energy_kcal', label: 'Valor energético (kcal): obrigatório.' }],
    });
    expect(nutritionErrorInfo(recusada, 'falhou').items).toHaveLength(1);
    const semChave = new ApiError('x', 503, { error: 'usda_not_configured', message: 'USDA não configurado.' });
    expect(nutritionErrorInfo(semChave, 'falhou').message).toBe('USDA não configurado.');
  });
});

describe('nutrition-api: leitura dos erros estruturados da API de nutrição', () => {
  it('"sem plano" só quando a API diz no_published_plan; 404 de outra origem é erro', () => {
    const semPlano = new ApiError('x', 404, { error: 'no_published_plan', message: 'Sem plano.' });
    expect(isNoPublishedPlan(semPlano)).toBe(true);
    expect(isNoPublishedPlan(new ApiError('Not Found', 404))).toBe(false);
    expect(isNoPublishedPlan(new ApiError('x', 404, { error: 'plan_not_found', message: 'x' }))).toBe(false);
    expect(isNoPublishedPlan(new Error('rede'))).toBe(false);
  });

  it('código e itens do motor vêm do detail; sem detail, a mensagem do ApiError', () => {
    const conflito = new ApiError('x', 409, { error: 'publish_conflict', message: 'Recarregue.', current_id: 7 });
    expect(nutritionErrorCode(conflito)).toBe('publish_conflict');
    expect(nutritionErrorInfo(conflito, 'falhou')).toEqual({ message: 'Recarregue.', items: [] });
    const invalido = new ApiError('x', 400, {
      error: 'invalid_plan',
      message: 'Fora da faixa.',
      errors: [{ code: 'param_out_of_range:protein_g_per_kg', label: 'Proteína (g/kg): fora da faixa da fonte.' }],
    });
    expect(nutritionErrorInfo(invalido, 'falhou').items).toHaveLength(1);
    expect(nutritionErrorInfo(new ApiError('Erro HTTP 500', 500), 'falhou').message).toBe('Erro HTTP 500');
    expect(nutritionErrorInfo(new Error('x'), 'falhou').message).toBe('falhou');
  });
});

describe('nutrition-api: pontos que mudam atividade atualizam as leituras de nutrição', () => {
  // Teste de presença (shortcut: não prova que a chamada acontece no fluxo certo; trocar por teste de componente quando houver DOM para essas telas).
  const ARQUIVOS = [
    'src/app/(app)/registro-exercicios/[activityId]/WorkoutDetailClient.tsx',
    'src/app/(app)/registro-exercicios/page.tsx',
    'src/app/(fullscreen)/modo-treino/WorkoutModeClient.tsx',
    'src/mobile/screens/telas/HistoricoScreen.tsx',
    'src/mobile/screens/telas/TreinoDetalheScreen.tsx',
    'src/components/nutrition/ActivityDayList.tsx',
  ];
  it('o helper devolve uma promessa que só resolve depois das três invalidações', async () => {
    const liberar: Array<() => void> = [];
    const queryClient = {
      invalidateQueries: () => new Promise<void>((ok) => liberar.push(ok)),
    } as unknown as QueryClient;
    let resolvida = false;
    const promessa = invalidateNutritionAfterActivityChange(queryClient).then(() => {
      resolvida = true;
    });
    expect(liberar).toHaveLength(3);
    liberar.slice(0, 2).forEach((ok) => ok());
    await Promise.resolve();
    expect(resolvida).toBe(false);
    liberar[2]();
    await promessa;
    expect(resolvida).toBe(true);
  });

  it.each(ARQUIVOS)('%s chama invalidateNutritionAfterActivityChange(', (arquivo) => {
    const codigo = readFileSync(resolve(__dirname, '..', '..', arquivo), 'utf8')
      .split('\n')
      .filter((linha) => !/^\s*(\/\/|\*|\/\*)/.test(linha))
      .join('\n');
    expect(codigo).toMatch(/invalidateNutritionAfterActivityChange\(/);
  });
});
