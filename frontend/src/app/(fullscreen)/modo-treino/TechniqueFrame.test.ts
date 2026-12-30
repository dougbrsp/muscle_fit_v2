import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { techniqueFrameLabel } from './TechniqueFrame';

const css = readFileSync(join(__dirname, 'intensive.module.css'), 'utf8').replace(/\r\n/g, '\n');
const state = (techniqueCode: string, phase: 'ETAPA' | 'TRANSICAO' | 'PAUSA_INICIAL', currentStage: number) => ({
  techniqueCode,
  phase,
  currentStage,
  totalStages: 2,
});

describe('TechniqueFrame', () => {
  it('rótulo: técnica, "pausa" quando é pausa e a posição', () => {
    const restPause = { techniqueName: 'Rest-pause' };
    expect(techniqueFrameLabel(state('rest_pause', 'PAUSA_INICIAL', 1), restPause)).toBe('Rest-pause · pausa · mini-bloco 1 de 2');
    expect(techniqueFrameLabel(state('rest_pause', 'ETAPA', 2), restPause)).toBe('Rest-pause · mini-bloco 2 de 2');
    // Fim (depois da última): não é pausa e a posição não passa do total.
    expect(techniqueFrameLabel(state('rest_pause', 'TRANSICAO', 3), restPause)).toBe('Rest-pause · mini-bloco 2 de 2');
    expect(techniqueFrameLabel(state('partial_reps', 'TRANSICAO', 2), { techniqueName: 'Parciais' })).toBe('Parciais · pausa · série 2 de 2');
  });

  it('borda: não intercepta toque, abaixo dos modais (200) e parada com movimento reduzido', () => {
    const frame = /\.techniqueFrame \{[^}]*\}/.exec(css)![0];
    expect(frame).toContain('pointer-events: none');
    expect(Number(/z-index: (\d+)/.exec(frame)![1])).toBeLessThan(200);
    expect(css).toMatch(/prefers-reduced-motion: reduce\) \{\n\s*\.techniqueFrame \{\n\s*animation: none;/);
    expect(/@keyframes techniquePulse \{[\s\S]*?\n\}/.exec(css)![0]).not.toMatch(/transform|width|color/);
  });
});
