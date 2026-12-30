import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { MantineProvider } from '@mantine/core';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { WorkoutActionBar } from './WorkoutActionBar';

const read = (file: string) => readFileSync(join(__dirname, '..', file), 'utf-8');

describe('WorkoutActionBar: CTA em linha própria quando não cabe (#715)', () => {
  it('no DOM, os ícones vêm antes do CTA (ordem do foco)', () => {
    const html = renderToStaticMarkup(
      createElement(
        MantineProvider,
        null,
        createElement(WorkoutActionBar, {
          primaryLabel: 'Concluir',
          primaryTestId: 'cta',
          onPrimary: () => {},
          iconActions: [{ key: 'skip', label: 'Pular exercício', caption: 'Pular', icon: null, onClick: () => {}, testId: 'icone' }],
        }),
      ),
    );
    expect(html.indexOf('data-testid="icone"')).toBeGreaterThan(-1);
    expect(html.indexOf('data-testid="icone"')).toBeLessThan(html.indexOf('data-testid="cta"'));
  });

  it('a quebra é por CSS, sem inverter a ordem', () => {
    expect(read('workout-mode.module.css')).toMatch(/\.actionRow \{[^}]*flex-wrap:\s*wrap/);
    expect(read('intensive.module.css')).not.toMatch(/(^|[\s;{])order:/);
    expect(read('workout-mode.module.css')).not.toMatch(/(primaryCta|iconAction)[^{}]*\{[^}]*[\s;{]order:/);
  });
});
