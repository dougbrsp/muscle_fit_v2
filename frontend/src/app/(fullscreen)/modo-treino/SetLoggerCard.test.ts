// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { MantineProvider } from '@mantine/core';
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { showFormPracticeAction } from '@/lib/form-practice';
import { MEASURE_VALUES } from '@/lib/set-measures';
import { BRAND, MF_VARS_DARK, WORKOUT_MODE_TOKENS, theme } from '@/theme';
import { SetLoggerCard } from './SetLoggerCard';
import { WorkoutActionBar } from './ui/WorkoutActionBar';
import { WM_COLOR, WORKOUT_MODE_CSS_VARS } from './ui/workout-mode-css-vars';

type CardProps = Parameters<typeof SetLoggerCard>[0];

function render(props: Partial<CardProps>): string {
  return renderToStaticMarkup(
    createElement(
      MantineProvider,
      { theme },
      createElement(SetLoggerCard, {
        exerciseName: 'Prancha',
        setLabel: 'Série 1 de 3',
        defaultReps: 10,
        defaultWeight: 40,
        defaultRpe: 8,
        saving: false,
        onSave: () => {},
        showMuscleMap: false,
        ...props,
      }),
    ),
  );
}

describe('SetLoggerCard — medidas de série (Lote T5)', () => {
  it('reps (ausente): o card de sempre, sem cronômetro de execução', () => {
    const html = render({});
    expect(html).not.toContain('data-testid="execution-timer"');
    expect(html).not.toContain('data-testid="measured-set-fields"');
    expect(html).toContain('aria-label="Diminuir Reps"');
  });

  it('tempo: cronômetro regressivo, campo "Segundos", sem reps, carga opcional', () => {
    const html = render({
      measure: MEASURE_VALUES.duration,
      durationSecondsTarget: 60,
      defaultReps: null,
      defaultWeight: null,
      defaultDurationSeconds: 60,
    });
    expect(html).toContain('data-testid="execution-timer"');
    expect(html).toContain('Tempo restante');
    expect(html).toContain('01:00');
    expect(html).toContain('Iniciar');
    expect(html).toContain('aria-label="Diminuir Segundos"');
    expect(html).not.toContain('aria-label="Diminuir Reps"');
    expect(html).toContain('opcional');
    expect(html).toContain('Alvo: 60 s');
  });

  it('máximo de reps sem janela: cronômetro livre e reps obrigatórias', () => {
    const html = render({ measure: MEASURE_VALUES.max_reps, defaultReps: null, defaultWeight: null });
    expect(html).toContain('Cronômetro');
    expect(html).toContain('aria-label="Diminuir Reps"');
    expect(html).not.toContain('aria-label="Diminuir Segundos"');
    expect(html).toContain('Alvo: reps máx.');
  });
});

describe('SetLoggerCard — RPE esperado por série (#146)', () => {
  it('mostra "RPE esperado" à parte; sem valor, a linha não existe', () => {
    expect(render({ expectedRpe: 8.5 })).toContain('RPE esperado: 8.5');
    const sem = render({});
    expect(sem).not.toContain('set-expected-rpe');
    expect(sem).not.toContain('RPE esperado');
  });

  it('o RPE realizado não nasce com o alvo: nenhum campo recebe o esperado como valor', () => {
    const inputs = (html: string) => [...html.matchAll(/<input\b[^>]*>/g)].map((m) => m[0]);
    const semPrefill = inputs(render({ expectedRpe: 8.5, defaultRpe: null }));
    expect(semPrefill.length).toBeGreaterThan(0);
    expect(semPrefill.some((tag) => tag.includes('8.5'))).toBe(false);
    // o valor do campo vem só de defaultRpe, mesmo com alvo diferente
    expect(inputs(render({ expectedRpe: 8.5, defaultRpe: 7 })).some((tag) => tag.includes('value="7"'))).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// Novo visual — tela de Execução (PR2/3)
// ---------------------------------------------------------------------------

const PRE_FATIGUED = {
  muscle_group_id: 7,
  muscle_group_name: 'Antebraço',
  band: 'pre_fatigued',
  band_label: 'Pré-fatigado',
} as unknown as NonNullable<CardProps['currentGroupFatigue']>;

const EVALUATION = {
  model: 'test',
  category: 'HOLD',
  category_label: 'Manter',
  note: 'Mantenha os cotovelos próximos ao corpo.',
  raw_text: '',
} as NonNullable<CardProps['aiEvaluation']>;

function count(html: string, needle: string): number {
  return html.split(needle).length - 1;
}

describe('SetLoggerCard — execução (novo visual)', () => {
  it('mostra "SÉRIE X DE Y" e nenhum widget de progressão de séries', () => {
    const html = render({ setLabel: 'Série 2 de 4' });
    expect(html).toContain('data-testid="set-badge"');
    expect(html).toContain('SÉRIE 2 DE 4');
    expect(html).not.toContain('role="progressbar"');
    expect(html).not.toMatch(/stepper|set-progress|series-dots/i);
  });

  it('alvo só com os campos existentes (sem "-" no lugar da carga)', () => {
    const html = render({ repsTarget: '10-12', rpeTarget: '9' });
    expect(html).toContain('Alvo: 10-12 reps · RPE 9');
    expect(html).not.toContain('Alvo: 10-12 reps · -');
  });

  it('fadiga: um único chip no hero, com a faixa e o rótulo do backend', () => {
    const html = render({ currentGroupFatigue: PRE_FATIGUED });
    expect(count(html, 'data-testid="muscle-fatigue-chip"')).toBe(1);
    expect(html).toContain('Pré-fatigado');
    expect(html).toContain('aria-label="Fadiga atual do grupo Antebraço: Pré-fatigado"');
    // a linha textual antiga ("Fadiga atual do grupo: …") não volta
    expect(html).not.toContain('Fadiga atual do grupo: Pré-fatigado');
  });

  it('fadiga indisponível (null) vira "Fadiga indisponível"; carregando (undefined) esconde', () => {
    const unavailable = render({ currentGroupFatigue: null });
    expect(count(unavailable, 'data-testid="muscle-fatigue-chip"')).toBe(1);
    expect(unavailable).toContain('Fadiga indisponível');
    expect(unavailable).not.toContain('Descansado');
    expect(render({})).not.toContain('data-testid="muscle-fatigue-chip"');
  });

  it('a fadiga por série anterior continua no histórico, sem duplicar o chip', () => {
    const html = render({
      currentGroupFatigue: PRE_FATIGUED,
      previousSessionSets: [
        { set_number: 1, reps: 12, weight_kg: 15, rpe: 9, group_fatigue: { ...PRE_FATIGUED, band_label: 'Fatigado' } },
      ] as unknown as CardProps['previousSessionSets'],
    });
    expect(count(html, 'data-testid="muscle-fatigue-chip"')).toBe(1);
    expect(html).toContain('1ª série - 12 x 15kg@RPE9 - Fatigado');
  });

  it('"Dica da IA" só com o toggle ligado e feedback real', () => {
    expect(render({ perSetAiEnabled: true, aiEvaluation: EVALUATION })).toContain('data-testid="ai-tip"');
    expect(render({ perSetAiEnabled: false, aiEvaluation: EVALUATION })).not.toContain('data-testid="ai-tip"');
    expect(render({ perSetAiEnabled: true, aiEvaluation: null })).not.toContain('data-testid="ai-tip"');
    expect(render({ perSetAiEnabled: true, aiEvaluation: { ...EVALUATION, note: '  ' } })).not.toContain(
      'data-testid="ai-tip"',
    );
  });

  it('histórico vazio: "Ainda não há execução comparável"; null esconde o card', () => {
    const empty = render({ previousSessionSets: [] });
    expect(empty).toContain('Treino anterior');
    expect(empty).toContain('Ainda não há execução comparável');
    expect(render({ previousSessionSets: null })).not.toContain('data-testid="previous-session"');
  });

  it('Trocar e Pular presentes e visíveis no hero (com Encerrar)', () => {
    const html = render({ onSubstituteClick: () => {}, onSkipExercise: () => {}, onFinishExercise: () => {} });
    expect(html).toContain('data-testid="execution-swap"');
    expect(html).toContain('aria-label="Trocar equipamento/exercício"');
    expect(html).toContain('data-testid="execution-skip"');
    expect(html).toContain('aria-label="Pular exercício"');
    expect(html).toContain('>Trocar<');
    expect(html).toContain('>Pular<');
    expect(html).toContain('aria-label="Encerrar exercício"');
  });

  it('PR4: título compacto — nome completo no DOM/title, equipamento e fadiga numa linha', () => {
    const longName = 'Elevação de Joelhos na Estação Vertical com Pegada Pronada';
    const html = render({ exerciseName: longName, equipmentName: 'Barra W/EZ', currentGroupFatigue: PRE_FATIGUED });
    expect(html).toContain(`aria-label="Exercício: ${longName}"`);
    expect(html).toMatch(new RegExp(`<h2[^>]*title="${longName}"[^>]*>${longName}</h2>`));
    expect(html).toContain('Barra W/EZ');
    expect(count(html, 'data-testid="muscle-fatigue-chip"')).toBe(1);
  });

  it('PR4: Trocar / Pular / Encerrar ficam na linha do CTA, explícitos', () => {
    const html = render({ onSubstituteClick: () => {}, onSkipExercise: () => {}, onFinishExercise: () => {} });
    const bar = html.slice(html.indexOf('data-testid="workout-action-bar"'));
    expect(bar).toContain('data-testid="execution-swap"');
    expect(bar).toContain('data-testid="execution-skip"');
    expect(bar).toContain('data-testid="execution-finish-exercise"');
    expect(bar).toContain('data-testid="set-save"');
  });

  it('PR4: unidade kg/lb é um sufixo tocável do campo Carga (sem linha própria)', () => {
    const html = render({ weightUnit: 'kg', onWeightUnitChange: () => {} });
    expect(html).toContain('data-testid="weight-unit-toggle"');
    expect(html).toContain('aria-label="Unidade da carga: kg. Tocar para anotar em lb"');
    expect(html).toContain('aria-label="Diminuir Carga (kg)"');
    // Sem quem trate a troca, a unidade aparece só como texto.
    expect(render({ weightUnit: 'lb' })).not.toContain('weight-unit-toggle');
  });

  it('CTA no rodapé sticky com o rótulo de quem chama', () => {
    const html = render({ saveLabel: 'Finalizar série' });
    expect(html).toContain('data-testid="workout-action-bar"');
    expect(html).toContain('Finalizar série');
    expect(html).toContain('data-testid="set-save"');
  });

  it('erro ao salvar aparece junto do CTA', () => {
    const html = render({ saveError: 'Não foi possível salvar a série.' });
    expect(html).toContain('role="alert"');
    expect(html).toContain('Não foi possível salvar a série.');
  });

  it('variantes avançadas usam o mesmo invólucro (hero + card da série + rodapé)', () => {
    for (const variant of ['advancedWarmup', 'advancedFeeler', 'techniqueApplication'] as const) {
      const html = render({ variant, setLabel: 'Aquecimento 1/2', perSetAiEnabled: true, aiEvaluation: EVALUATION });
      expect(html).toContain('data-testid="execution-hero"');
      expect(html).toContain('data-testid="set-card"');
      expect(html).toContain('data-testid="workout-action-bar"');
      expect(html).toContain('Concluir');
      expect(html).toContain('AQUECIMENTO 1/2');
      expect(html).not.toContain('data-testid="ai-tip"');
    }
  });
});

describe('SetLoggerCard — teto de carga do equipamento (migração 110)', () => {
  const control = (overrides: Partial<NonNullable<CardProps['loadCeiling']>> = {}) => ({
    maxLoadKg: null,
    busy: false,
    onMark: () => {},
    onClear: () => {},
    ...overrides,
  });

  it('sem o controle: nenhuma ação nem badge (comportamento de antes)', () => {
    expect(render({})).not.toContain('data-testid="load-ceiling"');
  });

  it('sem teto: mostra a ação "Carga máxima do equipamento"', () => {
    const html = render({ loadCeiling: control() });
    expect(html).toContain('data-testid="load-ceiling-mark"');
    expect(html).toContain('Carga máxima do equipamento');
    expect(html).not.toContain('data-testid="load-ceiling-badge"');
    expect(html).not.toContain('data-testid="load-ceiling-undo"');
  });

  it('com teto: badge com o valor do servidor e botão de desfazer', () => {
    const html = render({ loadCeiling: control({ maxLoadKg: 100 }) });
    expect(html).toContain('data-testid="load-ceiling-badge"');
    expect(html).toContain('Carga máxima do equipamento: 100 kg');
    expect(html).toContain('data-testid="load-ceiling-undo"');
    expect(html).not.toContain('data-testid="load-ceiling-mark"');
  });

  it('só em série de trabalho: aquecimento, sensação, técnica e série não-trabalho ficam sem a ação', () => {
    for (const variant of ['advancedWarmup', 'advancedFeeler', 'techniqueApplication'] as const) {
      expect(render({ variant, loadCeiling: control() })).not.toContain('data-testid="load-ceiling"');
    }
    expect(render({ setType: 'warmup', loadCeiling: control() })).not.toContain('data-testid="load-ceiling"');
    expect(render({ variant: 'advancedWorking', loadCeiling: control() })).toContain('data-testid="load-ceiling-mark"');
    expect(render({ setType: 'working', loadCeiling: control() })).toContain('data-testid="load-ceiling-mark"');
  });

  it('com teto: o "+" da carga desabilita quando o próximo passo passa do limite do servidor', () => {
    // carga 40, passo 2,5, limite 40 => "+" desabilitado; "-" segue habilitado.
    const noTeto = render({ loadCeiling: control({ maxLoadKg: 40 }), defaultWeight: 40, loadIncrementKg: 2.5 });
    expect(noTeto).toMatch(/<button[^>]*aria-label="Aumentar Carga \(kg\)"[^>]*disabled/);
    const abaixo = render({ loadCeiling: control({ maxLoadKg: 100 }), defaultWeight: 40, loadIncrementKg: 2.5 });
    expect(abaixo).not.toMatch(/<button[^>]*aria-label="Aumentar Carga \(kg\)"[^>]*disabled/);
    const semTeto = render({ loadCeiling: control(), defaultWeight: 40, loadIncrementKg: 2.5 });
    expect(semTeto).not.toMatch(/<button[^>]*aria-label="Aumentar Carga \(kg\)"[^>]*disabled/);
  });

  it('o teto aparece na unidade escolhida (lb)', () => {
    const html = render({ loadCeiling: control({ maxLoadKg: 45.36 }), weightUnit: 'lb' });
    expect(html).toContain('Carga máxima do equipamento: 100 lb');
  });
});

// Monta o card, toca nos botões `taps` (prefixo do aria-label) e no CTA, e
// devolve o que foi para `onSave`.
async function save(props: Partial<CardProps>, taps: string[] = []) {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const onSave = vi.fn();
  const host = document.createElement('div');
  const root = createRoot(host);
  await act(async () => {
    root.render(
      createElement(
        MantineProvider,
        { theme },
        createElement(SetLoggerCard, {
          exerciseName: 'Remada serrote',
          setLabel: 'Série 1 de 3',
          defaultReps: 10,
          defaultWeight: 40,
          defaultRpe: 8,
          saving: false,
          onSave,
          showMuscleMap: false,
          ...props,
        }),
      ),
    );
  });
  for (const tap of taps) {
    await act(async () => host.querySelector<HTMLButtonElement>(`button[aria-label^="${tap}"]`)!.click());
  }
  await act(async () => host.querySelector<HTMLButtonElement>('[data-testid="set-save"]')!.click());
  await act(async () => root.unmount());
  vi.unstubAllGlobals();
  return onSave.mock.calls[0][0];
}

describe('M102: série unilateral (E/D)', () => {
  it('trabalho de exercício unilateral mostra reps e RPE por lado, carga única', () => {
    const html = render({ unilateral: true });
    expect(html).toContain('data-testid="unilateral-set-fields"');
    for (const label of ['Esquerdo', 'Direito', 'Repetições do lado esquerdo', 'Repetições do lado direito', 'RPE do lado esquerdo', 'RPE do lado direito', 'Carga']) expect(html).toContain(label);
  });

  // #692: ficha com aquecimento/ajuste/técnica desenha a série de trabalho como `advancedWorking`.
  it('#692: trabalho em advancedWorking mostra os dois lados e envia os quatro campos, sem reps/RPE', async () => {
    const marker = 'data-testid="unilateral-set-fields"';
    expect(render({ unilateral: true, variant: 'advancedWorking' })).toContain(marker);
    expect(render({ unilateral: true, variant: 'advancedWorking', setType: 'backoff' })).toContain(marker);
    expect(render({ unilateral: true, variant: 'advancedWorking', measure: MEASURE_VALUES.duration })).not.toContain(marker);
    const values = await save({ unilateral: true, variant: 'advancedWorking' });
    expect(values).toMatchObject({ reps: null, rpe: null, reps_left: 10, reps_right: 10, rpe_left: 8, rpe_right: 8 });
    expect(values).not.toHaveProperty('extra_reps');
  });

  it('#692: advancedWorking com reps extras mostra o campo e o envia junto dos lados', async () => {
    const props = { unilateral: true, variant: 'advancedWorking', extraRepsEnabled: true, upcomingTechnique: 'forced_reps' } as const;
    expect(render(props)).toContain('Reps extras');
    expect(await save(props)).toMatchObject({ reps: null, reps_left: 10, extra_reps: null });
  });

  it('#692: lado editado e reps extras preenchidas chegam ao onSave', async () => {
    const props = { unilateral: true, variant: 'advancedWorking', extraRepsEnabled: true, upcomingTechnique: 'forced_reps' } as const;
    const values = await save(props, ['Diminuir Repetições do lado esquerdo', 'Aumentar Reps extras', 'Aumentar Reps extras']);
    expect(values).toMatchObject({ reps: null, reps_left: 9, reps_right: 10, extra_reps: 2 });
  });

  it('#692: bilateral em advancedWorking segue com valor único', async () => {
    const values = await save({ variant: 'advancedWorking' });
    expect(values).toMatchObject({ reps: 10, rpe: 8 });
    expect(values).not.toHaveProperty('reps_left');
  });

  it('#692: aquecimento, ajuste e aplicação de técnica continuam com valor único', async () => {
    for (const variant of ['advancedWarmup', 'advancedFeeler', 'techniqueApplication'] as const) {
      const values = await save({ unilateral: true, variant });
      expect(values.reps, variant).toBe(10);
      expect(values, variant).not.toHaveProperty('reps_left');
    }
  });

  it('backoff também; aquecimento, técnica e exercício bilateral ficam com valor único', () => {
    const marker = 'data-testid="unilateral-set-fields"';
    expect(render({ unilateral: true, setType: 'backoff' })).toContain(marker);
    expect(render({ unilateral: true, setType: 'warmup' })).not.toContain(marker);
    expect(render({ unilateral: true, variant: 'techniqueApplication' })).not.toContain(marker);
    expect(render({})).not.toContain(marker);
  });
});

describe('SetLoggerCard — aprimoramento de técnica (#196)', () => {
  it('mostra o selo quando o exercício é de técnica', () => {
    const html = render({ formPractice: true });
    expect(html).toContain('data-testid="execution-form-practice"');
    expect(html).toContain('Aprimoramento de técnica');
  });

  it('sem a marcação, nenhum selo', () => {
    expect(render({})).not.toContain('execution-form-practice');
  });

  const toggleTag = (html: string) => html.match(/<button[^>]*data-testid="execution-form-practice-toggle"[^>]*>/)?.[0];

  it('#213: ação de marcar/desmarcar só com o callback; marcada e travada fica desabilitada mostrando o estado', () => {
    expect(render({})).not.toContain('execution-form-practice-toggle');
    const open = toggleTag(render({ onToggleFormPractice: () => {} }));
    expect(open).toContain('aria-pressed="false"');
    expect(open).not.toContain('disabled');
    const marked = toggleTag(render({ onToggleFormPractice: () => {}, formPractice: true }));
    expect(marked).toContain('aria-pressed="true"');
    expect(marked).not.toContain('disabled');
    const markedLocked = toggleTag(render({ onToggleFormPractice: () => {}, formPractice: true, formPracticeLocked: true }));
    expect(markedLocked).toContain('aria-pressed="true"');
    expect(markedLocked).toContain('disabled');
  });

  // #429: depois da 1ª série de trabalho (trava do servidor), exercício comum, de lados e de peso
  // corporal não ganham um botão Técnica desabilitado que parece pressionado.
  it.each([
    ['comum', {}],
    ['de lados (E/D)', { unilateral: true, setType: 'working' }],
    ['de peso corporal (carga 0)', { defaultWeight: 0 }],
  ] as const)('#429: exercício %s travado e desmarcado não mostra Técnica pressionada', (_name, extra) => {
    const before = toggleTag(render({ ...extra, onToggleFormPractice: () => {} }));
    expect(before).toContain('aria-pressed="false"');
    expect(showFormPracticeAction(false, true)).toBe(false);
    const after = render({ ...extra, onToggleFormPractice: () => {}, formPracticeLocked: true });
    expect(after).not.toContain('execution-form-practice-toggle');
    expect(after).not.toContain('data-testid="execution-form-practice"');
  });
});

describe('SetLoggerCard — encerrar treino entre séries (#213)', () => {
  it('mostra "Encerrar treino" só quando quem chama oferece a ação', () => {
    expect(render({})).not.toContain('execution-finish-workout');
    const html = render({ onFinishWorkout: () => {} });
    expect(html).toContain('data-testid="execution-finish-workout"');
    expect(html).toContain('Encerrar treino');
  });
});

describe('reserva da barra de ações (#404)', () => {
  const read = (file: string) => readFileSync(join(__dirname, file), 'utf-8');

  it('a reserva dos campos segue a altura medida da barra, não um número fixo', () => {
    expect(read('workout-mode.module.css')).toMatch(
      /\.setBody input,[\s\S]*?scroll-margin-bottom:\s*calc\(var\(--wm-action-bar-h,/,
    );
    expect(read('ui/WorkoutActionBar.tsx')).toContain("setProperty('--wm-action-bar-h'");
  });

  it('o CSS está íntegro: sem blocos repetidos e com as regras-base', () => {
    const css = read('workout-mode.module.css');
    expect(css.split(String.fromCharCode(10)).length).toBeLessThan(2000);
    for (const base of ['.actionBar {', '.root {', '.screen {', '.card {', '.loggerRoot {']) {
      expect(css.split(base).length - 1, base).toBe(1);
    }
    expect(css.split('scroll-margin-bottom').length - 1).toBe(1);
  });

  it('o ramo unilateral renderiza a Carga dentro do setBody coberto pela reserva', () => {
    const html = render({ unilateral: true });
    expect(html).toContain('data-testid="unilateral-set-fields"');
    expect(html.indexOf('Direito')).toBeLessThan(html.lastIndexOf('Carga'));
  });
});

describe('WorkoutActionBar publica --wm-action-bar-h no pai (#404)', () => {
  const VAR = '--wm-action-bar-h';
  let height = 100;
  let notify: () => void = () => {};

  class FakeResizeObserver {
    constructor(cb: () => void) {
      notify = cb;
    }
    observe() {}
    disconnect() {}
  }

  async function mountBar(parent: HTMLElement) {
    const root = createRoot(parent); // a barra fica filha direta de `parent`
    await act(async () => {
      root.render(
        createElement(
          MantineProvider,
          { theme },
          createElement(WorkoutActionBar, { primaryLabel: 'Salvar', onPrimary: () => {} }),
        ),
      );
    });
    const unmount = async () => {
      await act(async () => root.unmount());
    };
    return unmount;
  }

  function setup() {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    vi.stubGlobal('ResizeObserver', FakeResizeObserver);
    // Mantine (MantineProvider) le matchMedia, ausente no jsdom.
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(() => height);
    height = 100;
    return document.createElement('div');
  }

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('publica a altura medida, atualiza no observer e remove ao desmontar', async () => {
    const parent = setup();
    const unmount = await mountBar(parent);
    expect(parent.style.getPropertyValue(VAR)).toBe('100px');
    height = 148;
    await act(async () => notify());
    expect(parent.style.getPropertyValue(VAR)).toBe('148px');
    await unmount();
    expect(parent.style.getPropertyValue(VAR)).toBe('');
  });

  it('nao remove a propriedade quando o valor atual e de outra barra', async () => {
    const parent = setup();
    const unmount = await mountBar(parent);
    parent.style.setProperty(VAR, '77px');
    await unmount();
    expect(parent.style.getPropertyValue(VAR)).toBe('77px');
  });
});

// #559: as `--wm-*` passaram a apontar para `--mf-*`/`--wmx-*`; no escuro (chave
// desligada) cada uma tem de resolver exatamente para o token de antes.
describe('variáveis do Modo Treino no escuro (#559)', () => {
  const darkVars: Record<string, string> = MF_VARS_DARK;
  // Resolve `var(--x, fallback)` só com as `--mf-*` do escuro (as `--wmx-*` não existem lá).
  const resolveDark = (value: string): string => {
    const match = /^var\((--[\w-]+)(?:,\s*(.+))?\)$/.exec(value);
    if (!match) return value;
    const [, name, fallback] = match;
    if (name in darkVars) return resolveDark(darkVars[name]);
    expect(name.startsWith('--wmx-')).toBe(true);
    expect(fallback).toBeDefined();
    return resolveDark(fallback as string);
  };

  it('cada --wm-* resolve no escuro para o mesmo valor de BRAND/WORKOUT_MODE_TOKENS', () => {
    const before: Record<string, string> = {
      '--wm-bg': BRAND.bg,
      '--wm-surface': BRAND.bgElevated,
      '--wm-raised': WORKOUT_MODE_TOKENS.bgRaised,
      '--wm-border': BRAND.border,
      '--wm-orange': BRAND.orange,
      '--wm-orange-soft': WORKOUT_MODE_TOKENS.orangeSoft,
      '--wm-orange-border': `${BRAND.orange}99`,
      '--wm-orange-glow': `${BRAND.orange}66`,
      '--wm-orange-glow-inner': `${BRAND.orange}26`,
      '--wm-text': BRAND.textPrimary,
      '--wm-text-muted': BRAND.textMuted,
      '--wm-success': WORKOUT_MODE_TOKENS.success,
      '--wm-danger': WORKOUT_MODE_TOKENS.danger,
      '--wm-warning': WORKOUT_MODE_TOKENS.warning,
    };
    const now = WORKOUT_MODE_CSS_VARS as Record<string, string>;
    expect(Object.keys(now).sort()).toEqual(Object.keys(before).sort());
    for (const [name, value] of Object.entries(before)) expect([name, resolveDark(now[name])]).toEqual([name, value]);
  });

  it('WM_COLOR (estilo inline das telas) resolve no escuro para os tokens de antes', () => {
    const { orangeSoft, ...rest } = WM_COLOR;
    expect(orangeSoft).toBe('var(--wm-orange-soft)');
    expect(Object.fromEntries(Object.entries(rest).map(([k, v]) => [k, resolveDark(v)]))).toEqual({
      bg: BRAND.bg,
      surface: BRAND.bgElevated,
      surfaceAlt: BRAND.bgSurface,
      raised: WORKOUT_MODE_TOKENS.bgRaised,
      border: BRAND.border,
      orange: BRAND.orange,
      text: BRAND.textPrimary,
      textMuted: BRAND.textMuted,
      success: WORKOUT_MODE_TOKENS.success,
      danger: WORKOUT_MODE_TOKENS.danger,
      warning: WORKOUT_MODE_TOKENS.warning,
    });
  });

  it('as --wmx-* do claro e o fim do blur ficam escopados ao claro', () => {
    const css = readFileSync(join(__dirname, 'workout-mode.module.css'), 'utf-8');
    for (const cls of ['.root', '.wmScope', '.shellHeader', '.noBlurSheet.noBlurSheet.noBlurSheet']) {
      const start = css.indexOf(`\n${cls} {`);
      expect(start, cls).toBeGreaterThan(-1);
      expect(css.slice(start, css.indexOf('\n}', start))).toMatch(/@mixin light \{/);
    }
    // `--wmx-*` só dentro de `@mixin light` (lista de seletores não é escopada pelo mixin).
    expect(css).not.toMatch(/^\.root,\s*$/m);
  });
});

describe('SetLoggerCard — aviso das etapas depois da última série (#701)', () => {
  it.each([
    ['rest_pause', 2, 'Ao final: rest-pause, 2 mini-blocos', 'Última série: ao terminar, rest-pause de 2 mini-blocos'],
    ['rest_pause', 1, 'Ao final: rest-pause, 1 mini-bloco', 'Última série: ao terminar, rest-pause de 1 mini-bloco'],
    ['partial_reps', 2, 'Ao final: 2 séries parciais', 'Última série: ao terminar, 2 séries parciais'],
    ['partial_reps', 1, 'Ao final: 1 série parcial', 'Última série: ao terminar, 1 série parcial'],
  ] as const)('%s × %i: discreto antes, forte na última', (upcomingTechnique, count, before, last) => {
    const props = { upcomingTechnique, upcomingTechniqueApplications: count };
    const earlier = render(props);
    expect(earlier).toContain(before);
    expect(earlier).not.toContain('technique-final-warning');
    const final = render({ ...props, lastWorkingSet: true });
    expect(final.replace(/<!-- -->/g, '')).toContain(last);
    expect(final).toContain('data-testid="technique-final-warning"');
    expect(final).not.toContain('Ao final:');
  });

  it('sem etapas (contagem 0) não há aviso; drop set mantém o selo de sempre', () => {
    const none = render({ upcomingTechnique: 'forced_reps', upcomingTechniqueApplications: 0, lastWorkingSet: true });
    expect(none).not.toContain('technique-final-warning');
    expect(none).not.toContain('Ao final');
    const drop = render({ upcomingTechnique: 'drop_set', upcomingTechniqueApplications: 2, lastWorkingSet: true });
    expect(drop.replace(/<!-- -->/g, '')).toContain('Ao final: Drop-set (2 drops)');
    expect(drop).not.toContain('technique-final-warning');
  });
});
