import { describe, expect, it } from 'vitest';
import { BRAND, MF_VARS_DARK, WORKOUT_MODE_TOKENS } from '@/theme';
import { FATIGUE_TONE_COLOR, FATIGUE_UNAVAILABLE_LABEL, fatigueChipView } from './workout-mode-fatigue-view';
import type { GroupFatigueBand, GroupFatigueReading } from './workout-mode-types';

const reading = (band: GroupFatigueBand | string, band_label: string): GroupFatigueReading => ({
  muscle_group_id: 3,
  muscle_group_name: 'Peito',
  prior_sets: 0,
  level: 0,
  band: band as GroupFatigueBand,
  band_label,
});

describe('fatigueChipView (mapa de faixas de fadiga)', () => {
  it('cobre as quatro faixas do backend com cor e ícone próprios e o rótulo do backend', () => {
    const cases: [GroupFatigueBand, string, string, string][] = [
      ['rested', 'Descansado', 'var(--mf-success)', 'battery-4'],
      ['pre_fatigued', 'Pré-fatigado', `var(--wm-orange-soft, ${WORKOUT_MODE_TOKENS.orangeSoft})`, 'battery-3'],
      ['fatigued', 'Fatigado', 'var(--mf-accent)', 'battery-2'],
      ['heavily_fatigued', 'Muito fatigado', 'var(--mf-error)', 'battery-1'],
    ];
    for (const [band, label, color, icon] of cases) {
      const view = fatigueChipView(reading(band, label));
      expect(view.available).toBe(true);
      expect(view.band).toBe(band);
      expect(view.label).toBe(label);
      expect(view.color).toBe(color);
      expect(view.icon).toBe(icon);
      expect(view.ariaLabel).toBe(`Fadiga atual do grupo Peito: ${label}`);
    }
  });

  it('#559: no escuro cada variável vale o token de antes', () => {
    expect(MF_VARS_DARK['--mf-success']).toBe(WORKOUT_MODE_TOKENS.success);
    expect(MF_VARS_DARK['--mf-accent']).toBe(BRAND.orange);
    expect(MF_VARS_DARK['--mf-error']).toBe(WORKOUT_MODE_TOKENS.danger);
    expect(MF_VARS_DARK['--mf-ink-2']).toBe(BRAND.textMuted);
    expect(FATIGUE_TONE_COLOR.neutral).toBe('var(--mf-ink-2)');
  });

  it('nunca reescreve o rótulo do backend', () => {
    expect(fatigueChipView(reading('pre_fatigued', 'Pré-fatigado (2 séries)')).label).toBe('Pré-fatigado (2 séries)');
  });

  it('sem leitura: "Fadiga indisponível", nunca "Descansado"', () => {
    for (const value of [null, undefined, reading('rested', ''), reading('rested', '   ')]) {
      const view = fatigueChipView(value);
      expect(view.available).toBe(false);
      expect(view.label).toBe(FATIGUE_UNAVAILABLE_LABEL);
      expect(view.label).not.toMatch(/descansad|recuperad/i);
      expect(view.tone).toBe('neutral');
      expect(view.icon).toBe('battery-off');
    }
  });

  it('faixa desconhecida com rótulo: mostra o rótulo em tom neutro', () => {
    const view = fatigueChipView(reading('nova_faixa', 'Nova faixa'));
    expect(view.available).toBe(true);
    expect(view.band).toBeNull();
    expect(view.label).toBe('Nova faixa');
    expect(view.tone).toBe('neutral');
  });
});
