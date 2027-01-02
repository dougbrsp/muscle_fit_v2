import { expect, test, type Page } from '@playwright/test';
import { API, installWorkoutApi, LEGACY_SESSION, PLAN_ID, type MockWorkoutApi } from './mock-workout-api';

/**
 * #754: o exercício que entra na troca usa a medida dele (`item_measure`, decidida
 * pelo servidor). No mock, o "Crucifixo na polia" (mapping 22) é por tempo.
 */
const ITEM = { workout_plan_exercise_id: 7002, sequence: 2, exercise_name: 'Crucifixo', muscle_primary: 'Peito', mapping_id: 12, sets_count: 3, reps_target: '10-15', rest_seconds: 60 };

let api: MockWorkoutApi;
let suggestionDown = false;
let offline = false;
let planItem: Record<string, unknown> = ITEM;
let timedLoad: number | null = null;

function cors(origin: string | undefined) {
  return { 'access-control-allow-origin': origin ?? '*', 'access-control-allow-credentials': 'true' };
}

test.beforeEach(async ({ page }) => {
  suggestionDown = false;
  offline = false;
  planItem = ITEM;
  timedLoad = null;
  api = await installWorkoutApi(page);
  api.useEquipmentPickerSeed();
  await page.route(`${API}/workout-plans/${PLAN_ID}*`, (route) =>
    route.fulfill({
      headers: cors(route.request().headers()['origin']),
      json: { id: PLAN_ID, name: 'Treino A', gym_id: 1, exercises: [{ ...planItem, preferred_equipment_id: 900, equipment_name: 'Cabo' }] },
    }),
  );
  await page.route(`${API}/exercises/suggested-progression*`, (route) => {
    if (offline) return route.abort('connectionfailed');
    // `suggestionDown`: o servidor responde, mas não soube dizer a medida (chave ausente).
    const timed = new URL(route.request().url()).searchParams.get('mapping_id') === '22';
    // Como o servidor: num item por tempo, só o aparelho (mapping 12) também traz a carga por tempo.
    const suggestedLoad = timed || planItem.measure === 'duration' ? timedLoad : null;
    return route.fulfill({
      headers: cors(route.request().headers()['origin']),
      json: {
        reps_target: '10-12',
        load_target: '',
        rpe_target: '8',
        progression_note: null,
        has_history: false,
        suggested_load_kg: suggestedLoad,
        load_source: suggestedLoad != null ? 'keep_timed' : null,
        ...(!timed
          ? { item_measure: null }
          : suggestionDown
            ? {}
            : { item_measure: { measure: 'duration', duration_seconds_target: 45, time_window_seconds: null } }),
      },
    });
  });
  await page.addInitScript((session) => {
    if (!window.localStorage.getItem('e2e-seeded')) {
      window.localStorage.setItem('musclefit.workout-mode-session', JSON.stringify(session));
      window.localStorage.setItem('e2e-seeded', '1');
    }
  }, LEGACY_SESSION);
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await skipWarmupIfShown(page);
});

async function skipWarmupIfShown(page: Page) {
  const skip = page.getByRole('button', { name: 'Pular aquecimento' });
  await expect(skip.or(page.getByTestId('set-save'))).toBeVisible();
  if (await skip.isVisible()) await skip.click();
  await expect(page.getByTestId('set-save')).toBeVisible();
}

async function pick(page: Page, name: string) {
  await page.getByText(name).first().click();
  // Troca entre convenções de carga pede confirmação.
  const confirm = page.getByRole('button', { name: /^(Confirmar|Trocar mesmo assim|Entendi)/ });
  const next = page.getByTestId('briefing-start').or(page.getByTestId('set-save'));
  await expect(confirm.or(next).first()).toBeVisible({ timeout: 20_000 });
  if (await confirm.isVisible()) await confirm.click();
  await expect(next.first()).toBeVisible({ timeout: 20_000 });
  const start = page.getByTestId('briefing-start');
  if (await start.isVisible()) await start.click();
  await skipWarmupIfShown(page);
}

const seconds = (page: Page) => page.getByRole('textbox', { name: 'Segundos', exact: true });

async function logRepSet(page: Page) {
  const inputs = page.locator('input[inputmode="numeric"], input[inputmode="decimal"]');
  await inputs.nth(0).fill('12');
  await inputs.nth(1).fill('20');
  await inputs.nth(2).fill('8');
  await page.getByTestId('set-save').click();
}

test('troca antes da 1a serie: grava em segundos, e a medida sobrevive a recarga sem a sugestao', async ({ page }) => {
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  await expect(seconds(page)).toHaveValue('45');

  offline = true;
  await page.reload();
  await expect(seconds(page)).toHaveValue('45', { timeout: 20_000 });
  await expect(page.getByTestId('measure-unconfirmed')).toHaveCount(0);

  await page.getByTestId('set-save').click();
  await expect.poll(() => api.crucifixoSets().map((s) => [s.body.measure, s.body.duration_seconds])).toEqual([['duration', 45]]);
});

test('sem resposta sobre a medida: avisa, nao trava o registro e corrige ao tentar de novo', async ({ page }) => {
  suggestionDown = true;
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  const warning = page.getByTestId('measure-unconfirmed');
  await expect(warning).toContainText('Não deu para saber', { timeout: 30_000 });
  await expect(page.getByTestId('set-save')).toBeEnabled();

  suggestionDown = false;
  await warning.getByRole('button', { name: 'Tentar de novo' }).click();
  await expect(seconds(page)).toHaveValue('45');
  await expect(warning).toHaveCount(0);
});

test('troca no meio do exercicio e de volta: segundos na continuacao, repeticoes no exercicio da ficha', async ({ page }) => {
  await logRepSet(page);
  await expect.poll(() => api.crucifixoSets().length).toBe(1);
  await page.getByRole('button', { name: /pular descanso/i }).click();

  const swapRemaining = async (name: string) => {
    await page.getByTestId('execution-finish-exercise').click();
    await page.getByRole('button', { name: /Trocar de equipamento \(séries restantes\)/ }).click();
    await pick(page, name);
  };
  const lastSets = () => api.setsOf(api.createdExerciseIds().at(-1) as number);

  await swapRemaining('Crucifixo na polia');
  await expect(seconds(page)).toHaveValue('45');
  await page.getByTestId('set-save').click();
  await expect.poll(() => lastSets().map((s) => [s.body.measure, s.body.duration_seconds])).toEqual([['duration', 45]]);
  await page.getByRole('button', { name: /pular descanso/i }).click();

  await swapRemaining('Voador');
  await expect(seconds(page)).toHaveCount(0);
  await logRepSet(page);
  await expect.poll(() => api.createdExerciseIds().length).toBe(4);
  await expect.poll(() => lastSets().map((s) => [s.body.measure, s.body.reps])).toEqual([[undefined, 12]]);
});

for (const logged of ['repetições', 'tempo'] as const) {
  test(`troca sobre uma continuacao sem serie (de ${logged})`, async ({ page }) => {
    await logRepSet(page);
    await expect.poll(() => api.crucifixoSets().length).toBe(1);
    await page.getByRole('button', { name: /pular descanso/i }).click();
    await page.getByTestId('execution-finish-exercise').click();
    await page.getByRole('button', { name: /Trocar de equipamento \(séries restantes\)/ }).click();
    await pick(page, logged === 'tempo' ? 'Crucifixo na polia' : 'Voador');

    await page.getByTestId('execution-swap').click();
    if (logged === 'tempo') {
      await pick(page, 'Voador');
      await expect(seconds(page)).toHaveCount(0);
    } else {
      await pick(page, 'Crucifixo na polia');
      await expect(seconds(page)).toHaveValue('45');
    }
  });
}

test('continuacao sem a chave item_measure: avisa e "Tentar de novo" resolve', async ({ page }) => {
  await logRepSet(page);
  await expect.poll(() => api.crucifixoSets().length).toBe(1);
  await page.getByRole('button', { name: /pular descanso/i }).click();
  suggestionDown = true;
  await page.getByTestId('execution-finish-exercise').click();
  await page.getByRole('button', { name: /Trocar de equipamento \(séries restantes\)/ }).click();
  await pick(page, 'Crucifixo na polia');
  const warning = page.getByTestId('measure-unconfirmed');
  await expect(warning).toContainText('Não deu para saber', { timeout: 30_000 });

  suggestionDown = false;
  await warning.getByRole('button', { name: 'Tentar de novo' }).click();
  await expect(seconds(page)).toHaveValue('45');
  await expect(warning).toHaveCount(0);
});

test('sem sessao salva: a medida respondida vale na tela', async ({ page }) => {
  await page.evaluate(() => {
    const read = Storage.prototype.getItem;
    Storage.prototype.getItem = function (key: string) {
      return key === 'musclefit.workout-mode-session' ? null : read.call(this, key);
    };
  });
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  await expect(seconds(page)).toHaveValue('45');
});

const load = (page: Page) => page.getByRole('textbox', { name: /^Carga/ });

test('troca antes da 1a serie para tempo: a carga por tempo da sugestao vem no campo', async ({ page }) => {
  timedLoad = 12.5;
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  await expect(seconds(page)).toHaveValue('45');
  await expect(load(page)).toHaveValue(/^12[.,]5$/);
});

test('troca no meio do exercicio para tempo: a continuacao guarda a carga por tempo', async ({ page }) => {
  timedLoad = 12.5;
  await logRepSet(page);
  await expect.poll(() => api.crucifixoSets().length).toBe(1);
  await page.getByRole('button', { name: /pular descanso/i }).click();
  await page.getByTestId('execution-finish-exercise').click();
  await page.getByRole('button', { name: /Trocar de equipamento \(séries restantes\)/ }).click();
  await pick(page, 'Crucifixo na polia');
  await expect(load(page)).toHaveValue(/^12[.,]5$/);
  offline = true;
  await page.reload();
  await expect(load(page)).toHaveValue(/^12[.,]5$/, { timeout: 20_000 });
});

test('troca para tempo sem carga por tempo: o campo fica vazio', async ({ page }) => {
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  await expect(seconds(page)).toHaveValue('45');
  await expect(load(page)).toHaveValue('');
});

for (const [caso, kg, field] of [['com carga por tempo: preenche', 12.5, /^12[.,]5$/], ['sem carga por tempo: fica vazio', null, /^$/]] as const) {
  test(`troca so de aparelho num item por tempo ${caso}`, async ({ page }) => {
    planItem = { ...ITEM, measure: 'duration', duration_seconds_target: 60, reps_target: null };
    timedLoad = kg;
    await page.reload();
    await skipWarmupIfShown(page);
    await expect(seconds(page)).toHaveValue('60');
    const answered = page.waitForResponse((response) => response.url().includes('/exercises/suggested-progression'));
    await page.getByTestId('execution-swap').click();
    await pick(page, 'Voador');
    await answered;
    await expect(seconds(page)).toHaveValue('60');
    await expect(load(page)).toHaveValue(field);
  });
}

test('modal de troca depois de ir para tempo: segue exigindo a tecnica do item da ficha', async ({ page }) => {
  planItem = { ...ITEM, advanced_technique: 'rest_pause' };
  await page.reload();
  await skipWarmupIfShown(page);
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  await expect(seconds(page)).toHaveValue('45');

  const recommend = page.waitForRequest((request) => request.url().includes('/gym-equipment/recommend'));
  await page.getByTestId('execution-swap').click();
  await page.getByRole('button', { name: 'Sugerir substituto' }).click();
  expect(new URL((await recommend).url()).searchParams.get('required_technique')).toBe('rest_pause');
});

// O Modo Intensivo ignora o toque que comeca logo depois da troca de tela.
async function tap(page: Page, testId: string) {
  await page.waitForTimeout(700);
  await page.getByTestId(testId).click();
}

const savedMeasure = (page: Page) =>
  page.evaluate(() => {
    const session = JSON.parse(window.localStorage.getItem('musclefit.workout-mode-session') ?? '{}');
    return session.equipment_overrides?.['7002']?.item_measure?.measure ?? null;
  });

test('serie ja gravada em repeticoes: a resposta tardia passa a proxima a tempo e nao mexe na gravada', async ({ page }) => {
  suggestionDown = true;
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  const warning = page.getByTestId('measure-unconfirmed');
  await expect(warning).toContainText('Não deu para saber', { timeout: 30_000 });
  await logRepSet(page);
  const sets = () => api.setsOf(api.createdExerciseIds().at(-1) as number);
  await expect.poll(() => sets().length).toBe(1);
  const logged = { ...sets()[0].body };

  suggestionDown = false;
  await warning.getByRole('button', { name: 'Tentar de novo' }).click();
  await expect(warning).toHaveCount(0);
  await page.getByRole('button', { name: /pular descanso/i }).click();
  await expect(seconds(page)).toHaveValue('45');
  await page.getByTestId('set-save').click();
  await expect.poll(() => sets().map((s) => [s.body.measure, s.body.reps, s.body.duration_seconds])).toEqual([
    [undefined, 12, undefined],
    ['duration', null, 45],
  ]);
  expect(sets()[0].body).toEqual(logged);
});

test('resposta com a tecnica em andamento: a medida espera a etapa e nenhum registro se perde', async ({ page }) => {
  api.useRestPauseSeed();
  planItem = {
    ...ITEM,
    sets_count: 1,
    advanced_technique: 'rest_pause',
    advanced_technique_applications: 2,
    advanced_technique_duration_seconds: 20,
    prescription: { advanced_technique_parameters: { technique_code: 'rest_pause', target_rpe: 8, pause_seconds: 20 } },
  };
  await page.evaluate(
    (session) => window.localStorage.setItem('musclefit.workout-mode-session', JSON.stringify(session)),
    { ...LEGACY_SESSION, advanced_mode: true },
  );
  await page.reload();
  await skipWarmupIfShown(page);
  suggestionDown = true;
  await page.getByTestId('execution-swap').click();
  await pick(page, 'Crucifixo na polia');
  const warning = page.getByTestId('measure-unconfirmed');
  await expect(warning).toContainText('Não deu para saber', { timeout: 30_000 });
  // A troca compensa o equipamento com 3 series; a tecnica vem na ultima.
  for (let set = 1; set <= 3; set += 1) {
    await logRepSet(page);
    if (set < 3) await page.getByRole('button', { name: /pular descanso/i }).click();
  }
  await tap(page, 'intensive-stage-confirm'); // "Iniciar agora"
  await expect(page.getByTestId('intensive-application-label')).toContainText('Mini-bloco 1 de 2');

  suggestionDown = false;
  await warning.getByRole('button', { name: 'Tentar de novo' }).click();
  await expect(warning).toHaveCount(0);
  await expect(page.getByTestId('intensive-application-label')).toContainText('Mini-bloco 1 de 2');
  await expect(seconds(page)).toHaveCount(0);
  expect(await savedMeasure(page)).toBeNull();

  const stage = async () => {
    const inputs = page.getByTestId('intensive-stage-entry').locator('input');
    await inputs.nth(0).fill('4');
    await inputs.nth(1).fill('9');
    await tap(page, 'intensive-application-complete');
  };
  await stage();
  expect(await savedMeasure(page)).toBeNull();
  await tap(page, 'intensive-stage-confirm');
  await stage();
  const sets = () => api.setsOf(api.createdExerciseIds().at(-1) as number);
  await expect.poll(() => sets().length).toBe(5);
  await tap(page, 'intensive-stage-confirm'); // "Concluir"
  // A tecnica encerra o item: a medida atrasada nao reescreve o que ja foi feito.
  await expect(page.getByText('Ficha concluída!')).toBeVisible({ timeout: 20_000 });
  expect(await savedMeasure(page)).toBeNull();
  expect(sets().map((s) => [s.body.set_type, s.body.reps, s.body.measure])).toEqual([
    ...[1, 2, 3].map(() => [undefined, 12, undefined]),
    ['rest_pause', 4, undefined],
    ['rest_pause', 4, undefined],
  ]);
});
