import { MantineProvider } from '@mantine/core';
import { createElement, type ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { FALLBACK_ADVANCED_TECHNIQUES } from '@/lib/advanced-techniques';
import { resolveIntensiveProfile, type IntensiveProfile } from '@/lib/workout-mode-intensive';
import { theme } from '@/theme';
import { IntensiveBriefing, intensiveHeadline } from './IntensiveBriefing';

function render(element: ReactElement): string {
  return renderToStaticMarkup(createElement(MantineProvider, { theme }, element)).replace(/<style[^>]*>[\s\S]*?<\/style>/g, '');
}

// Dados de teste: séries, descanso e RPE-alvo vêm do perfil (servidor/espelho).
function profile(targetRpe: number | null = 10): IntensiveProfile {
  const p = resolveIntensiveProfile({
    techniqueCode: 'fst7',
    catalog: FALLBACK_ADVANCED_TECHNIQUES,
    parameters: targetRpe != null ? { technique_code: 'fst7', target_rpe: targetRpe } : null,
    plannedSetsCount: 7,
    itemRestSeconds: 30,
  });
  if (!p) throw new Error('perfil');
  return p;
}

const noop = () => {};

/** Tag de abertura do elemento com `data-testid` (a ordem dos atributos não importa). */
function tagOf(html: string, testId: string): string {
  const match = html.match(new RegExp(`<[^>]*data-testid="${testId}"[^>]*>`));
  return match ? match[0] : '';
}

describe('IntensiveBriefing', () => {
  it('cabeçalho, carga inicial, RPE-alvo do backend e "Iniciar FST-7"', () => {
    const html = render(
      createElement(IntensiveBriefing, {
        profile: profile(),
        exerciseName: 'Crucifixo na máquina',
        equipmentName: 'Peck deck',
        plannedKg: 45,
        weightUnit: 'kg',
        loadSuffix: null,
        repsTarget: '8-12',
        onStart: noop,
      }),
    );
    expect(intensiveHeadline(profile())).toBe('FST-7 — 7 séries · 30s de descanso');
    expect(html).toContain('FST-7 — 7 séries · 30s de descanso');
    expect(html).toContain('Crucifixo na máquina');
    expect(html).toContain('Peck deck');
    expect(html).toContain('45 kg');
    expect(html).toContain('8-12');
    expect(html).toContain('RPE 10');
    expect(html).toMatch(/alongue/i);
    expect(html).toContain('Iniciar FST-7');
  });

  it('GVT com reps_target "10" da linha: o briefing mostra a meta 10 (#224)', () => {
    const html = render(
      createElement(IntensiveBriefing, {
        profile: profile(),
        exerciseName: 'Supino',
        equipmentName: null,
        plannedKg: 40,
        weightUnit: 'kg',
        repsTarget: '10',
        onStart: noop,
      }),
    );
    expect(html).toContain('>10<');
  });

  it('sem `target_rpe` no snapshot: não inventa número', () => {
    const html = render(
      createElement(IntensiveBriefing, {
        profile: profile(null),
        exerciseName: 'X',
        equipmentName: null,
        plannedKg: null,
        weightUnit: 'kg',
        repsTarget: null,
        onStart: noop,
      }),
    );
    expect(html).toContain('Definido pelo servidor');
    expect(html).not.toMatch(/RPE \d/);
  });

  it('#244: nome do equipamento tocável com handler; sem handler, só texto', () => {
    const props = {
      profile: profile(),
      exerciseName: 'Crucifixo',
      equipmentName: 'Peck deck',
      plannedKg: 40,
      weightUnit: 'kg' as const,
      repsTarget: null,
      onStart: noop,
    };
    const withHandler = render(createElement(IntensiveBriefing, { ...props, onEquipmentClick: noop }));
    expect(tagOf(withHandler, 'intensive-equipment-swap')).toContain('aria-label="Trocar equipamento: Peck deck"');
    const withoutHandler = render(createElement(IntensiveBriefing, props));
    expect(withoutHandler).not.toContain('intensive-equipment-swap');
    expect(withoutHandler).toContain('Peck deck');
  });
});
