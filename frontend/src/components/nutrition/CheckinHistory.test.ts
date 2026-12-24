import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { checkinKeys, expenditureHistoryLine, type Checkin } from '@/lib/nutrition-checkin';
import type { ExpenditureCheckSnapshot, ExpenditureCheckWindow } from '@/lib/nutrition-types';
import { Checkins } from '@/mobile/screens/evolucao/NutricaoScreen';
import { theme } from '@/theme';
import { CheckinHistoryTable } from './CheckinHistory';

const janela = (window_days: number, imprecise: boolean, sentence: string) =>
  ({ window_days, imprecise, sentence }) as ExpenditureCheckWindow;
const BLOCO = {
  windows: [janela(14, true, 'Frase curta.'), janela(28, false, 'Frase longa.')],
  recorded_label: 'Valores registrados em 02/11/2026.',
} as ExpenditureCheckSnapshot;
const item = (expenditure_check?: ExpenditureCheckSnapshot | null) =>
  ({ id: 1, week_start: '2026-10-26', week_end: '2026-11-01', verdict: 'slow', verdict_label: 'V', status_label: 'S', adjustment_kcal: null, expenditure_check }) as Checkin;
const html = (c: Checkin) =>
  renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(CheckinHistoryTable, { items: [c] })));

describe('histórico: gasto estimado × balança', () => {
  it('com bloco: frase da janela longa e a data do registro', () => {
    const saida = html(item(BLOCO));
    expect(saida).toContain('Frase longa. Valores registrados em 02/11/2026.');
    expect(saida).not.toContain('Frase curta.');
  });

  it('corte no patamar do peso: a janela de mais dias vale mesmo marcada como imprecisa', () => {
    const cortado = { ...BLOCO, windows: [janela(28, true, 'Frase longa com 9 dias.'), janela(14, true, 'Frase curta.')] };
    expect(expenditureHistoryLine(item(cortado))?.sentence).toBe('Frase longa com 9 dias.');
  });

  it('sem bloco (null ou ausente): nada muda', () => {
    expect(expenditureHistoryLine(item(null))).toBeNull();
    expect(expenditureHistoryLine(item(undefined))).toBeNull();
    expect(html(item(null))).toBe(html(item(undefined)));
    expect(html(item(null))).not.toContain('colSpan');
    expect(html(item(BLOCO))).toContain('colSpan');
  });

  const semDados = (window_days: number) => ({ ...janela(window_days, false, 'Sem dados para calibrar.'), status: 'insufficient_data' as const });

  it('janela longa sem dados: vale a maior entre as que têm dados, com o aviso de imprecisão', () => {
    const curta = { ...janela(14, true, 'Frase curta.'), imprecise_label: 'Aviso de imprecisão.' };
    const bloco = { ...BLOCO, windows: [curta, semDados(28)] };
    expect(expenditureHistoryLine(item(bloco))?.sentence).toBe('Frase curta. Aviso de imprecisão.');
    expect(html(item(bloco))).toContain('Frase curta. Aviso de imprecisão. Valores registrados em 02/11/2026.');
  });

  it('nenhuma janela com dados: nenhuma linha', () => {
    const vazio = { ...BLOCO, windows: [semDados(14), semDados(28)] };
    expect(expenditureHistoryLine(item(vazio))).toBeNull();
    expect(html(item(vazio))).toBe(html(item(null)));
  });
});

describe('histórico mobile', () => {
  const mobile = (c: Checkin) => {
    const qc = new QueryClient();
    qc.setQueryData(checkinKeys.history(), { items: [c] });
    return renderToStaticMarkup(
      createElement(QueryClientProvider, { client: qc }, createElement(MantineProvider, { theme }, createElement(Checkins))),
    );
  };

  it('com bloco mostra a linha; sem bloco fica só o resumo', () => {
    const com = mobile(item(BLOCO));
    expect(com).toContain('sem mudança · S<span');
    expect(com).toContain('Frase longa. Valores registrados em 02/11/2026.');
    const sem = mobile(item(null));
    expect(sem).toContain('sem mudança · S');
    expect(sem).not.toContain('Valores registrados');
  });
});
