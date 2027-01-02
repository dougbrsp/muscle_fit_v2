import { expect, test, type Locator, type Page } from '@playwright/test';
import { installWorkoutApi, LEGACY_SESSION, MOCK_FST_TARGET_REPS, MOCK_TARGET_RPE, type MockWorkoutApi } from './mock-workout-api';

/**
 * Resiliencia do Modo Treino em 390x844 (API mockada com estado). Cada teste
 * parte de uma sessao ja em andamento (chave legada do localStorage, que
 * tambem exercita a migracao para o IndexedDB do usuario).
 */

async function seedLegacySession(page: Page) {
  await page.addInitScript((session) => {
    if (!window.localStorage.getItem('e2e-seeded')) {
      window.localStorage.setItem('musclefit.workout-mode-session', JSON.stringify(session));
      window.localStorage.setItem('e2e-seeded', '1');
    }
  }, LEGACY_SESSION);
}

async function openWorkout(page: Page) {
  await page.goto('/modo-treino/');
  const start = page.getByRole('button', { name: 'Iniciar exercício' });
  await expect(start.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 20_000 });
  if (await start.isVisible()) await start.click();
  await expect(page.getByTestId('set-save')).toBeVisible();
}

/**
 * Shell mobile: o "Sair" fica na folha da aba "Mais" da navegacao inferior. O Modo Treino (tela cheia)
 * nao tem essa navegacao e o export estatico sem NEXT_PUBLIC_MOBILE_UI abre o shell desktop; `?mobile=1`
 * (flag de QA, persistida) liga o shell mobile numa rota comum.
 */
async function openLogout(page: Page) {
  await page.goto('/dashboard/?mobile=1');
  const nav = page.getByRole('navigation', { name: 'Navegação principal' });
  await nav.getByRole('button', { name: 'Mais', exact: true }).click();
  await page.getByRole('dialog').getByText('Sair', { exact: true }).click();
}

/** Exercicio cujo grupo ainda nao foi ativado abre no aquecimento opcional; pula para a serie. */
async function skipWarmupIfShown(page: Page) {
  const skip = page.getByRole('button', { name: 'Pular aquecimento' });
  await expect(skip.or(page.getByTestId('set-save'))).toBeVisible();
  if (await skip.isVisible()) await skip.click();
  await expect(page.getByTestId('set-save')).toBeVisible();
}

const decimal = (value: number) => String(value).replace('.', ',');

async function logSet(page: Page, reps: number, weight: number, rpe = 8) {
  const inputs = page.locator('input[inputmode="numeric"], input[inputmode="decimal"]');
  await inputs.nth(0).fill(String(reps));
  await inputs.nth(1).fill(decimal(weight));
  await inputs.nth(2).fill(decimal(rpe));
  await page.getByTestId('set-save').click();
}

/** Chaves do banco `musclefit` (todas as stores) lidas direto do IndexedDB da pagina. */
async function idbKeys(page: Page): Promise<string[]> {
  return page.evaluate(
    () =>
      new Promise<string[]>((resolve, reject) => {
        const open = indexedDB.open('musclefit');
        open.onerror = () => reject(open.error);
        open.onsuccess = () => {
          const db = open.result;
          const names = Array.from(db.objectStoreNames);
          const keys: string[] = [];
          let pending = names.length;
          if (pending === 0) {
            resolve(keys);
            return;
          }
          for (const name of names) {
            const req = db.transaction(name, 'readonly').objectStore(name).getAllKeys();
            req.onsuccess = () => {
              keys.push(...req.result.map((k) => `${name}/${String(k)}`));
              pending -= 1;
              if (pending === 0) resolve(keys);
            };
            req.onerror = () => reject(req.error);
          }
        };
      }),
  );
}

let api: MockWorkoutApi;

test.beforeEach(async ({ page }) => {
  api = await installWorkoutApi(page);
  await seedLegacySession(page);
});

test('migra a sessao legada para o IndexedDB do usuario e remove a chave antiga', async ({ page }) => {
  await openWorkout(page);
  const keys = await idbKeys(page);
  expect(keys.some((k) => k.startsWith('workout_session/v1:1:session'))).toBe(true);
  expect(await page.evaluate(() => window.localStorage.getItem('musclefit.workout-mode-session'))).toBeNull();
});

test('marcar Aprimoramento de tecnica na apresentacao: o POST de criacao do exercicio leva form_practice true', async ({ page }) => {
  // O Supino ja existe no servidor falso (sem POST de criacao); o Crucifixo (item 7002) ainda nao.
  await seedCrucifixoOnly(page);
  await page.goto('/modo-treino/');
  const start = page.getByRole('button', { name: 'Iniciar exercício' });
  await expect(start).toBeVisible({ timeout: 20_000 });
  await page.getByTestId('briefing-form-practice').click();
  await expect(page.getByTestId('briefing-form-practice-on')).toBeVisible();
  await start.click();
  await skipWarmupIfShown(page);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  expect(api.exercisePosts).toHaveLength(1);
  expect(api.exercisePosts[0].form_practice).toBe(true);
  expect(api.setPosts.at(0)?.exercise_form_practice).toBe(true);
});

test('registra serie, descanso, vai ao segundo plano e volta com dados integros e cronometro correto', async ({ page }) => {
  await page.clock.install();
  await openWorkout(page);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  expect(api.serverSets()).toHaveLength(1);

  // Segundo plano: o relogio pula 25 s sem nenhum tick; ao voltar recalcula pelo timestamp absoluto.
  await page.clock.fastForward(25_000);
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  const text = await page.getByTestId('rest-clock').innerText();
  const [mm, ss] = text.split(':').map(Number);
  expect(mm * 60 + ss).toBeGreaterThan(0);
  expect(mm * 60 + ss).toBeLessThanOrEqual(36); // 60 s de descanso - ~25 s (tolerancia de execucao)
  expect(api.serverSets()).toHaveLength(1);

  // Passou do fim em segundo plano: o descanso encerra pelo relogio, sem timer zumbi nem serie duplicada.
  await page.clock.fastForward(60_000);
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(page.getByTestId('set-save')).toBeVisible();
  expect(api.serverSets()).toHaveLength(1);
});

test('serie offline fica salva no aparelho e, ao reconectar, vai ao servidor exatamente uma vez com a mesma client_key', async ({
  page,
  context,
}) => {
  await openWorkout(page);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  await page.getByRole('button', { name: /pular descanso/i }).click();
  await expect(page.getByTestId('set-save')).toBeVisible();

  api.setNetworkDown(true);
  await context.setOffline(true);
  await logSet(page, 9, 40);
  await expect(page.getByTestId('set-local-chip')).toContainText('salva no aparelho');
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');
  await expect(page.getByText('Série sincronizada')).toHaveCount(0);
  expect(api.serverSets()).toHaveLength(1);

  api.setNetworkDown(false);
  await context.setOffline(false);
  await expect.poll(() => api.serverSets().length, { timeout: 30_000 }).toBe(2);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0);

  const postsByKey = new Map<string, number>();
  for (const post of api.setPosts.filter((p) => p.status === 200)) {
    postsByKey.set(post.client_key, (postsByKey.get(post.client_key) ?? 0) + 1);
  }
  expect(Array.from(postsByKey.values()).every((count) => count === 1)).toBe(true);
  expect(postsByKey.size).toBe(2);
});

test('fechar e reabrir a pagina com serie pendente restaura e sincroniza depois', async ({ page, context }) => {
  await openWorkout(page);
  api.failNextSetPosts(1000, 503);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');
  expect(api.serverSets()).toHaveLength(0);

  await page.reload();
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');
  const keys = await idbKeys(page);
  expect(keys.filter((k) => k.startsWith('op_queue/v1:1:op:'))).toHaveLength(1);

  api.failNextSetPosts(0);
  await context.setOffline(true);
  await context.setOffline(false); // dispara o evento online
  await expect.poll(() => api.serverSets().length, { timeout: 30_000 }).toBe(1);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0);
});

test('API 500 mostra erro recuperavel e nunca sincronizado; tentar de novo grava uma unica vez', async ({ page }) => {
  await openWorkout(page);
  api.failNextSetPosts(1, 500);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('set-saved-chip')).toHaveCount(0);
  await expect(page.getByText('Série sincronizada')).toHaveCount(0);
  expect(api.serverSets()).toHaveLength(0);
  await expect(page.getByTestId('set-save')).toBeEnabled();

  await page.getByTestId('set-save').click();
  await expect.poll(() => api.serverSets().length).toBe(1);
  const keys = new Set(api.setPosts.map((p) => p.client_key));
  expect(keys.size).toBe(1); // a nova tentativa reaproveita a mesma client_key
});

test('360x660 (#715): o rotulo do botao da serie aparece inteiro, abaixo dos icones, e o foco segue a ordem visual', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 660 });
  await openWorkout(page);
  const save = page.getByTestId('set-save');
  const label = save.locator('.mantine-Button-label');
  await expect(label).toHaveText(/\S/);
  expect(await label.evaluate((el) => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight)).toBe(true);
  expect((await save.boundingBox())!.height).toBeGreaterThanOrEqual(52);

  const buttons = page.getByTestId('workout-action-bar').getByRole('button');
  const count = await buttons.count();
  await buttons.first().focus();
  const visited: Array<{ x: number; y: number; name: string }> = [];
  for (let index = 0; index < count; index += 1) {
    visited.push(
      await page.evaluate(() => {
        const el = document.activeElement as HTMLElement;
        const { x, y } = el.getBoundingClientRect();
        return { x, y, name: el.getAttribute('aria-label') ?? el.textContent ?? '' };
      }),
    );
    if (index < count - 1) await page.keyboard.press('Tab');
  }
  expect(new Set(visited.map((item) => item.name)).size).toBe(count);
  const readingOrder = [...visited].sort((a, b) => a.y - b.y || a.x - b.x);
  expect(visited).toEqual(readingOrder);
});

test('girar o aparelho nao reinicia a sessao nem duplica a serie', async ({ page }) => {
  await openWorkout(page);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  await page.setViewportSize({ width: 844, height: 390 });
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  expect(api.serverSets()).toHaveLength(1);
  expect(api.setPosts).toHaveLength(1);
  const keys = await idbKeys(page);
  expect(keys.filter((k) => k.startsWith('workout_session/v1:1:session'))).toHaveLength(1);
});

test('logout apaga os dados locais do usuario e outra conta nao ve a sessao anterior', async ({ page }) => {
  await openWorkout(page);
  expect((await idbKeys(page)).some((k) => k.includes('v1:1:'))).toBe(true);

  // Logout real pelo shell mobile (390px): aba "Mais" > "Sair".
  await openLogout(page);
  await expect(page).toHaveURL(/\/$/);
  await expect.poll(async () => (await idbKeys(page)).filter((k) => k.includes('v1:1:')).length).toBe(0);

  // Outra conta no mesmo aparelho: nada da anterior.
  api.loginAs('bia');
  await page.goto('/modo-treino/');
  await expect(page.getByText(/modo de treino/i).first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId('set-save')).toHaveCount(0);
  const keys = await idbKeys(page);
  expect(keys.filter((k) => k.includes('v1:1:'))).toEqual([]);
});

test('conta diferente nao herda a sessao legada do aparelho (404 de posse descarta a chave)', async ({ page }) => {
  api.loginAs('bia');
  await page.goto('/modo-treino/');
  await expect(page.getByText(/modo de treino/i).first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId('set-save')).toHaveCount(0);
  expect(await page.evaluate(() => window.localStorage.getItem('musclefit.workout-mode-session'))).toBeNull();
  expect((await idbKeys(page)).filter((k) => k.includes('session'))).toEqual([]);
});

/**
 * Sessao com so o item FST-7 (7003) ou so o rest-pause (7004) na fila. A semente vale so na 1a abertura
 * (como `seedEquipmentPicker`): o reload mantem o estado ja migrado para o IndexedDB.
 */
async function seedOnly(page: Page, itemId: 7003 | 7004) {
  const cancelled = [7001, 7002, 7003, 7004].filter((id) => id !== itemId);
  await page.addInitScript(
    ({ session, cancelledIds }) => {
      if (window.localStorage.getItem('e2e-seeded-only')) return;
      window.localStorage.setItem(
        'musclefit.workout-mode-session',
        JSON.stringify({ ...session, advanced_mode: true, cancelled_exercise_ids: cancelledIds }),
      );
      window.localStorage.setItem('e2e-seeded-only', '1');
    },
    { session: LEGACY_SESSION, cancelledIds: cancelled },
  );
}

/** Abre o bloco FST-7 na tela da serie 1 (briefing do exercicio e briefing da tecnica). */
async function openFstBlock(page: Page) {
  await seedOnly(page, 7003);
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await page.getByTestId('intensive-start').click();
  await expect(page.getByTestId('intensive-set-label')).toContainText('Série 1 de 7');
}

/** Valor atual de um DragNumberField (`role=spinbutton`, nome = rotulo). */
async function fieldValue(page: Page, label: string): Promise<number> {
  return Number(await page.getByRole('spinbutton', { name: label, exact: true }).getAttribute('aria-valuenow'));
}

/**
 * Toque humano numa tela do Modo Intensivo: a protecao contra toque fantasma ignora o clique que comeca logo
 * depois da troca de tela, entao o teste espera a janela passar (mais que `INTENSIVE_SCREEN_SWAP_GUARD_MS`).
 */
async function tap(target: Locator) {
  await target.page().waitForTimeout(700);
  await target.click();
}

/** Exige que `read()` valha `expected` por 12 leituras seguidas (250 ms): pega envio tardio que um `expect` imediato perderia. */
async function expectStableCount(read: () => number, expected: number) {
  let stable = 0;
  await expect
    .poll(
      async () => {
        stable = read() === expected ? stable + 1 : 0;
        await new Promise((resolve) => setTimeout(resolve, 250));
        return stable;
      },
      { timeout: 30_000, intervals: [0] },
    )
    .toBeGreaterThanOrEqual(12);
}

/** Toque em "Iniciar descanso": grava a serie com os valores iniciais e abre o descanso. */
async function startFstRest(page: Page) {
  await tap(page.getByTestId('intensive-start-rest'));
  await expect(page.getByTestId('rest-clock')).toBeVisible();
}

test('FST-7: iniciar o descanso grava a serie (reps e RPE iniciais), reducao de carga em um toque no descanso vale a partir da proxima', async ({ page }) => {
  await openFstBlock(page);

  for (let index = 1; index <= 7; index += 1) {
    await expect(page.getByTestId('intensive-set-label')).toContainText(`Série ${index} de 7`);
    // A serie e gravada ao iniciar o descanso, sem esperar o fim dele.
    if (index === 7) {
      await tap(page.getByTestId('intensive-start-rest')); // a ultima segue para a revisao, sem descanso
      await expect.poll(() => api.fstBodies.length, { timeout: 20_000 }).toBe(index);
      break;
    }
    await startFstRest(page);
    await expect.poll(() => api.fstBodies.length, { timeout: 20_000 }).toBe(index);
    // Descanso curto: reduz a carga das proximas series em um toque.
    if (index === 3) await tap(page.getByTestId('quick-adjust-minus_step'));
    await tap(page.getByTestId('rest-primary-cta'));
  }

  const weights = api.fstBodies.map((body) => Number(body.weight_kg));
  expect(weights.slice(0, 3)).toEqual([20, 20, 20]);
  expect(weights[3]).toBeLessThan(20); // a reducao vale a partir da 4a
  expect(weights.slice(3).every((w) => w === weights[3])).toBe(true);
  for (const body of api.fstBodies) {
    expect(Number(body.rpe)).toBe(MOCK_TARGET_RPE); // RPE inicial = alvo do protocolo (valor do servidor)
    expect(Number(body.reps)).toBe(MOCK_FST_TARGET_REPS); // reps iniciais vem do servidor, nao da constante de reserva
    expect(body.rpe_target_source).toBe('protocol'); // meta do protocolo vem do servidor, nao do cliente
  }
  expect(new Set(api.fstBodies.map((body) => body.client_key)).size).toBe(7);
  expect(api.setPosts.filter((p) => p.status === 200)).toHaveLength(7); // nenhuma serie gravada duas vezes
});

test('FST-7: editar reps e RPE durante o descanso vira PATCH ao exercicio real, sem regravar a serie', async ({ page }) => {
  await openFstBlock(page);
  await startFstRest(page);
  await expect.poll(() => api.fstBodies.length).toBe(1);

  const reps = await fieldValue(page, 'Repetições');
  const rpe = await fieldValue(page, 'RPE');
  await tap(page.getByRole('button', { name: 'Aumentar Repetições' }));
  await tap(page.getByRole('button', { name: 'Diminuir RPE' }));

  // Reps e RPE podem sair em 2 PATCHes: espera o ÚLTIMO já ter os dois valores editados.
  await expect
    .poll(
      () => {
        const last = api.patches[api.patches.length - 1];
        return last != null && Number(last.body.reps) === reps + 1 && Number(last.body.rpe) < rpe;
      },
      { timeout: 20_000 },
    )
    .toBe(true);
  await expect
    .poll(() => api.setsOf(503)[0]?.body.reps, { timeout: 20_000 })
    .toBe(reps + 1);
  const last = api.patches[api.patches.length - 1];
  expect(last).toMatchObject({ exerciseId: '503', setNumber: 1 });
  expect(Number(last.body.reps)).toBe(reps + 1);
  expect(Number(last.body.rpe)).toBeLessThan(rpe);
  expect(api.setPosts.filter((p) => p.status === 200)).toHaveLength(1); // so o POST original
  expect(api.setsOf(503)).toHaveLength(1);
});

test('FST-7: recarregar a pagina durante o descanso retoma o descanso e a edicao, sem duplicar a serie', async ({ page }) => {
  await openFstBlock(page);
  await startFstRest(page);
  await expect.poll(() => api.fstBodies.length).toBe(1);
  const reps = await fieldValue(page, 'Repetições');
  await tap(page.getByRole('button', { name: 'Aumentar Repetições' }));
  await expect.poll(() => api.setsOf(503)[0]?.body.reps, { timeout: 20_000 }).toBe(reps + 1);

  await page.reload();
  await expect(page.getByTestId('rest-clock')).toBeVisible({ timeout: 20_000 });
  expect(await fieldValue(page, 'Repetições')).toBe(reps + 1);
  expect(api.setsOf(503)).toHaveLength(1);
  expect(api.setPosts.filter((p) => p.status === 200)).toHaveLength(1);

  // O descanso retomado segue para a serie 2 normalmente.
  await tap(page.getByTestId('rest-primary-cta'));
  await expect(page.getByTestId('intensive-set-label')).toContainText('Série 2 de 7');
});

test('FST-7 offline: editar durante o descanso de uma serie ainda na fila envia o valor final uma unica vez', async ({ page, context }) => {
  await openFstBlock(page);
  await startFstRest(page);
  await expect.poll(() => api.fstBodies.length).toBe(1); // o exercicio ja existe no servidor
  await tap(page.getByTestId('rest-primary-cta'));

  api.setNetworkDown(true);
  await context.setOffline(true);
  await startFstRest(page);
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');
  const reps = await fieldValue(page, 'Repetições');
  await tap(page.getByRole('button', { name: 'Aumentar Repetições' }));
  expect(api.fstBodies).toHaveLength(1); // nada chegou ao servidor offline

  api.setNetworkDown(false);
  await context.setOffline(false);
  await expect.poll(() => api.setsOf(503).length, { timeout: 40_000 }).toBe(2);
  // Edicao aplicada na operacao pendente ou como PATCH depois: o servidor termina com o valor final.
  await expect.poll(() => api.setsOf(503).find((s) => s.set_number === 2)?.body.reps, { timeout: 40_000 }).toBe(reps + 1);
  const posts = new Map<string, number>();
  for (const post of api.setPosts.filter((p) => p.status === 200)) posts.set(post.client_key, (posts.get(post.client_key) ?? 0) + 1);
  expect(Array.from(posts.values()).every((count) => count === 1)).toBe(true);
  expect(posts.size).toBe(2);
  expect(api.setPosts.filter((p) => p.status === 409)).toHaveLength(0);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
});

/** Item 7004 (1 serie de trabalho + 2 etapas guiadas, #701) na tela da serie ancora. */
async function openStaged(page: Page, technique: 'rest_pause' | 'partial_reps' = 'rest_pause') {
  api.useRestPauseSeed(technique);
  await seedOnly(page, 7004);
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await skipWarmupIfShown(page);
  await expect(page.getByTestId('set-save')).toBeVisible();
}

/** O mesmo item com um exercicio depois dele (o Supino, pulado para o fim): ha descanso apos a tecnica. */
async function openStagedWithNext(page: Page) {
  api.useRestPauseSeed();
  await page.addInitScript((session) => {
    if (window.localStorage.getItem('e2e-seeded-only')) return;
    window.localStorage.setItem('musclefit.workout-mode-session', JSON.stringify(session));
    window.localStorage.setItem('e2e-seeded-only', '1');
  }, { ...LEGACY_SESSION, advanced_mode: true, cancelled_exercise_ids: [7002, 7003], skipped_exercise_ids: [7001] });
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await skipWarmupIfShown(page);
  await expect(page.getByTestId('set-save')).toBeVisible();
}

/** Lanca repeticoes e RPE na tela da etapa e conclui. */
async function completeStage(page: Page, reps: number, rpe: number) {
  const inputs = page.getByTestId('intensive-stage-entry').locator('input');
  await inputs.nth(0).fill(String(reps));
  await inputs.nth(1).fill(decimal(rpe));
  await tap(page.getByTestId('intensive-application-complete'));
}

/** O exercicio fecha na propria tela, sem recarga: sai do "Seguindo..." para o descanso de troca ou o fim da ficha. */
async function expectExerciseClosed(page: Page) {
  await expect(page.getByTestId('rest-clock').or(page.getByText('Ficha concluída!'))).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId('intensive-stages-done')).toHaveCount(0);
  await expect(page.getByTestId('intensive-stage-rest')).toHaveCount(0);
  await expect(page.getByTestId('technique-label')).toHaveCount(0);
}

/** Linhas gravadas nas etapas do item 7004 (sem a serie ancora). */
function stageBodies() {
  return api
    .setsOf(504)
    .sort((a, b) => a.set_number - b.set_number)
    .slice(1)
    .map((stored) => stored.body);
}

/** Um POST aceito por `client_key` e nenhum 409. */
function expectOnePostPerSet(count: number) {
  const accepted = api.setPosts.filter((p) => p.status === 200).map((p) => p.client_key);
  expect(accepted).toHaveLength(count);
  expect(new Set(accepted).size).toBe(count);
  expect(api.setPosts.filter((p) => p.status === 409)).toHaveLength(0);
}

test('rest-pause: aviso na ultima serie, pausa de 10 s que sobrevive a recarga e nao avanca sozinha', async ({ page }) => {
  await page.clock.install();
  await openStaged(page);
  await expect(page.getByTestId('technique-final-warning')).toContainText('rest-pause de 2 mini-blocos');
  await logSet(page, 10, 30, MOCK_TARGET_RPE);

  // Pausa inicial do motor (10 s), nao a da ficha (20 s) nem o descanso do item (60 s).
  const remaining = page.getByTestId('intensive-pause-remaining');
  await expect(remaining).toHaveText(/^0:(0\d|10)$/);
  // Recarrega com 5 s ja corridos: leitura unica (sem nova tentativa) pega uma pausa que recomecasse.
  await page.clock.fastForward(5_000);
  await page.reload();
  await expect(remaining).toBeVisible({ timeout: 20_000 });
  expect(await remaining.textContent()).toMatch(/^(Pronto|0:0[0-5])$/);

  await page.clock.fastForward(60_000);
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(remaining).toHaveText('Pronto');
  await page.waitForTimeout(1500);
  await expect(page.getByTestId('intensive-application')).toHaveCount(0);

  await page.reload();
  await expect(remaining).toHaveText('Pronto', { timeout: 20_000 });
  await page.waitForTimeout(1500);
  await expect(page.getByTestId('intensive-application')).toHaveCount(0);
  await expect(page.getByTestId('intensive-stage-confirm')).toContainText('Iniciar mini-bloco 1 de 2');
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect(page.getByTestId('intensive-application-label')).toContainText('Mini-bloco 1 de 2');
  expect(api.setsOf(504)).toHaveLength(1);
});

test('rest-pause: "Concluir" travado sem repeticoes, um POST por mini-bloco com o lancado e pular nao grava', async ({ page }) => {
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm')); // "Iniciar agora"

  await expect(page.getByTestId('intensive-prescribed-target')).toHaveText(`Alvo da etapa: RPE ${MOCK_TARGET_RPE}`);
  await expect(page.getByTestId('intensive-application-complete')).toBeDisabled();
  await expect(page.getByTestId('intensive-reps-hint')).toBeVisible();
  await completeStage(page, 4, 9);

  await expect.poll(() => api.setsOf(504).length).toBe(2);
  expect(stageBodies()[0]).toMatchObject({ reps: 4, rpe: 9, set_type: 'rest_pause', technique_code: 'rest_pause', anchor_set_number: 1 });
  // Entre mini-blocos vale a pausa da ficha (20 s).
  await expect(page.getByTestId('intensive-pause-remaining')).toHaveText(/^0:(1\d|20)$/);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect(page.getByTestId('intensive-application-label')).toContainText('Mini-bloco 2 de 2');
  await tap(page.getByTestId('intensive-skip-application'));
  await expect(page.getByTestId('intensive-application')).toHaveCount(0, { timeout: 20_000 });
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
  await expectStableCount(() => api.setsOf(504).length, 2);
  expectOnePostPerSet(2);
  expect(api.patches).toHaveLength(0); // o lancado ja vai no POST
});

test('rest-pause: "Mais um mini-bloco" grava o terceiro, sobrevive a recarga e "Concluir" fecha o exercicio', async ({ page }) => {
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await completeStage(page, 4, 9);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await completeStage(page, 3, 9);

  await expect(page.getByTestId('intensive-stage-confirm')).toContainText('Concluir');
  await tap(page.getByTestId('intensive-stage-add'));
  await expect(page.getByTestId('intensive-pause-remaining')).toHaveText(/^0:(1\d|20)$/);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect(page.getByTestId('intensive-application-label')).toContainText('Mini-bloco 3 de 3');
  await page.reload();
  await expect(page.getByTestId('intensive-application-label')).toContainText('Mini-bloco 3 de 3', { timeout: 20_000 });
  await completeStage(page, 2, 9.5);
  await expect.poll(() => api.setsOf(504).length).toBe(4);
  expect(stageBodies()[2]).toMatchObject({ reps: 2, rpe: 9.5, anchor_set_number: 1 });

  // Recarregar antes da resposta reenviaria (idempotente): espera a tela confirmar o registro.
  await expect(page.getByTestId('intensive-sync-saving')).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId('intensive-stage-add')).toBeVisible({ timeout: 20_000 });
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expectExerciseClosed(page);
  await page.reload();
  await expect(page.getByText('Ficha concluída!')).toBeVisible({ timeout: 20_000 });
  await expectStableCount(() => api.setsOf(504).length, 4);
  expectOnePostPerSet(4);
});

/** #753: abre a correcao na pausa e poe repeticoes, RPE e carga novos (carga: um passo pelo teclado do campo). */
async function correctStage(page: Page, reps: number, rpe: number) {
  await tap(page.getByTestId('intensive-record-correct'));
  const inputs = page.getByTestId('intensive-record-fields').locator('input');
  await inputs.nth(0).fill(String(reps));
  // RPE apagado tecla a tecla (o campo já saiu das repetições): nada intermediário é gravado.
  await inputs.nth(1).press('End');
  for (let left = (await inputs.nth(1).inputValue()).length; left > 0; left -= 1) await inputs.nth(1).press('Backspace');
  await inputs.nth(1).pressSequentially(String(rpe));
  const load = loadField(page);
  await load.fill('');
  await load.pressSequentially('60');
  await load.press('Enter');
}

const loadField = (page: Page) => page.getByTestId('intensive-planned-load').locator('input');

for (const when of ['depois de salvo', 'com o POST em voo', 'sem rede'] as const) {
  test(`rest-pause: correcao na pausa ${when} grava um registro so, com os valores corrigidos`, async ({ page, context }) => {
    await openStaged(page);
    await logSet(page, 10, 30, MOCK_TARGET_RPE);
    await tap(page.getByTestId('intensive-stage-confirm'));
    await expect.poll(() => api.setsOf(504).length).toBe(1);
    const release = when === 'com o POST em voo' ? api.holdSetPosts() : null;
    if (when === 'sem rede') {
      api.setNetworkDown(true);
      await context.setOffline(true);
    }
    await completeStage(page, 4, 9);
    if (when === 'depois de salvo') await expect.poll(() => api.setsOf(504).length).toBe(2);
    const summary = page.getByTestId('intensive-record-summary');
    await expect(summary).toContainText('4 reps · RPE 9 · ');
    await expect(page.getByTestId('intensive-record-fields')).toHaveCount(0);
    await correctStage(page, 6, 8);
    await expect(summary).toContainText('6 reps · RPE 8 · ');
    const corrected = (await summary.textContent()) ?? '';
    release?.();
    if (when === 'sem rede') {
      api.setNetworkDown(false);
      await context.setOffline(false);
    }
    await expect.poll(() => stageBodies()[0]?.reps, { timeout: 20_000 }).toBe(6);
    await expect.poll(() => stageBodies()[0]?.rpe).toBe(8);
    await expect(page.getByTestId('intensive-sync-saving')).toHaveCount(0);
    await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
    const saved = stageBodies()[0];
    expect(Number(saved.weight_kg)).toBe(60);
    expect(corrected).toContain(`${String(saved.weight_kg).replace('.', ',')} kg`);

    await page.reload();
    await expect(summary).toHaveText(corrected, { timeout: 20_000 });
    await expectStableCount(() => api.setsOf(504).length, 2);
    expectOnePostPerSet(2);
  });
}

test('rest-pause: correcao sem rede depois de salvo e enviada ao reconectar, sem registro novo', async ({ page, context }) => {
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await completeStage(page, 4, 9);
  await expect.poll(() => api.setsOf(504).length).toBe(2);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0);
  api.setNetworkDown(true);
  await context.setOffline(true);
  await correctStage(page, 6, 8);
  await expect(page.getByTestId('intensive-record-summary')).toContainText('6 reps · RPE 8 · ');
  expect(stageBodies()[0].reps).toBe(4);
  api.setNetworkDown(false);
  await context.setOffline(false);
  await expect.poll(() => stageBodies()[0]?.reps, { timeout: 20_000 }).toBe(6);
  await expect.poll(() => Number(stageBodies()[0]?.weight_kg)).toBe(60);
  await expectStableCount(() => api.setsOf(504).length, 2);
  expectOnePostPerSet(2);
});

test('rest-pause: correcao recusada pelo servidor aparece na pausa', async ({ page }) => {
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await completeStage(page, 4, 9);
  await expect.poll(() => api.setsOf(504).length).toBe(2);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0);
  api.failPatches(422);
  await correctStage(page, 6, 8);
  await expect.poll(() => api.patches.length, { timeout: 20_000 }).toBeGreaterThan(0);
  await expect(page.getByTestId('intensive-stage-rest')).toBeVisible();
  await expect(page.getByTestId('intensive-correction-error')).toBeVisible({ timeout: 20_000 });
  expect(stageBodies()[0].reps).toBe(4);
});

test('rest-pause: carga digitada vale ao tocar direto em "Concluir" e "Iniciar", com um PATCH so', async ({ page }) => {
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await page.getByTestId('intensive-stage-entry').locator('input').first().fill('4');
  // RPE de dois caracteres: apagar passa por "1", um valor válido que não pode ser gravado.
  await page.getByTestId('intensive-stage-entry').locator('input').nth(1).fill('10');
  await loadField(page).fill('');
  await loadField(page).pressSequentially('60');
  await tap(page.getByTestId('intensive-application-complete'));
  await expect.poll(() => Number(stageBodies()[0]?.weight_kg)).toBe(60);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0);
  await tap(page.getByTestId('intensive-record-correct'));
  const before = api.patches.length;
  // RPE apagado tecla a tecla e campo deixado vazio: fica o gravado, sem PATCH.
  const rpe = page.getByTestId('intensive-record-fields').locator('input').nth(1);
  await expect(rpe).toHaveValue('10');
  await rpe.press('End');
  for (let left = 2; left > 0; left -= 1) await rpe.press('Backspace');
  await rpe.blur();
  await expect(rpe).toHaveValue('10');
  await loadField(page).fill('');
  await expect(loadField(page)).toHaveAttribute('inputmode', 'decimal');
  await loadField(page).pressSequentially('55,5');
  await loadField(page).hover();
  await page.mouse.wheel(0, 200);
  expect(await loadField(page).inputValue()).toBe('55,5');
  expect(api.patches.length).toBe(before);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect.poll(() => Number(stageBodies()[0]?.weight_kg)).toBe(55.5);
  await expectStableCount(() => api.patches.length, before + 1);
  expect(stageBodies()[0].rpe).toBe(10);
  await expect(loadField(page)).toHaveValue('55,5');
});

test('series parciais: sem pausa antes da 1a, intervalo da ficha entre elas e o exercicio termina na 2a', async ({ page }) => {
  await openStaged(page, 'partial_reps');
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await expect(page.getByTestId('intensive-application-label')).toContainText('Série parcial 1 de 2');
  await expect(page.getByTestId('intensive-pause')).toHaveCount(0);
  await completeStage(page, 6, 9);
  await expect(page.getByTestId('intensive-pause-remaining')).toHaveText(/^0:(1\d|20)$/);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await completeStage(page, 5, 9);

  await expectExerciseClosed(page);
  await expect(page.getByTestId('intensive-stage-add')).toHaveCount(0);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
  await expectStableCount(() => api.setsOf(504).length, 3);
  expect(stageBodies().map((body) => body.reps)).toEqual([6, 5]);
  expectOnePostPerSet(3);
});

// #701: "Encerrar"/"Pular" com a etapa anterior ainda por salvar seguram o exercicio ate o registro sair.
for (const [name, leave] of [
  ['"Encerrar" na pausa', async (page: Page) => tap(page.getByTestId('intensive-application-end-technique'))],
  [
    '"Pular" a ultima etapa',
    async (page: Page) => {
      await tap(page.getByTestId('intensive-stage-confirm'));
      await tap(page.getByTestId('intensive-skip-application'));
    },
  ],
] as const) {
  test(`rest-pause: ${name} com o POST da etapa em voo so fecha (com resumo) depois de salvar`, async ({ page }) => {
    api.useAiSeed();
    await openStaged(page);
    await logSet(page, 10, 30, MOCK_TARGET_RPE);
    await tap(page.getByTestId('intensive-stage-confirm'));
    await expect.poll(() => api.setsOf(504).length).toBe(1);
    const release = api.holdSetPosts();
    await completeStage(page, 4, 9);
    await leave(page);
    await expect(page.getByTestId('intensive-stages-done')).toBeVisible();
    await page.waitForTimeout(1500);
    await expect(page.getByTestId('rest-clock')).toHaveCount(0);
    expect(api.summaries).toEqual([]);
    release();
    await expectExerciseClosed(page);
    await expect.poll(() => api.summaries).toEqual([2]);
    await expectStableCount(() => api.setsOf(504).length, 2);
    expectOnePostPerSet(2);
  });
}

test('rest-pause: POST da ultima etapa demorando, "Seguir sem esperar" faz a transicao sem perder nem duplicar', async ({ page }) => {
  api.useAiSeed();
  await openStagedWithNext(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await completeStage(page, 4, 9);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect.poll(() => api.setsOf(504).length).toBe(2);
  const release = api.holdSetPosts();
  await completeStage(page, 3, 9);
  await tap(page.getByTestId('intensive-stage-confirm')); // "Concluir"

  const skipWait = page.getByRole('button', { name: 'Seguir sem esperar' });
  await expect(page.getByTestId('intensive-stages-done')).toBeVisible();
  await expect(skipWait).toHaveCount(0);
  // Recarregada, o envio interrompido vira erro; "Tentar de novo" volta a esperar e a saida reaparece.
  await page.reload();
  await expect(page.getByTestId('intensive-sync-error')).toBeVisible({ timeout: 20_000 });
  await expect(skipWait).toHaveCount(0);
  await tap(page.getByTestId('workout-action-bar').getByRole('button', { name: 'Tentar de novo' }));
  await expect(skipWait).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId('intensive-application-skip-exercise')).toBeVisible();
  await expect(page.getByTestId('intensive-application-end-technique')).toHaveCount(0);
  await expect(page.getByTestId('intensive-application-swap')).toHaveCount(0);
  await skipWait.dblclick();
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  await expectExerciseClosed(page);
  await expect.poll(() => api.summaries.length).toBe(1);
  expect(api.setsOf(504)).toHaveLength(2);

  // Recarga com o registro ainda em voo: nada se perde e o fim nao roda de novo.
  await page.reload();
  release();
  await expect.poll(() => api.setsOf(504).length).toBe(3);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
  await expectStableCount(() => api.setsOf(504).length, 3);
  expect(api.summaries).toHaveLength(1);
  expect(api.setPosts.filter((p) => p.status === 409)).toHaveLength(0);
});

test('rest-pause: registro recusado segura o exercicio (tambem depois de recarregar) ate "Tentar de novo"', async ({ page }) => {
  api.useAiSeed();
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect.poll(() => api.setsOf(504).length).toBe(1);
  api.failNextSetPosts(99, 422);
  await completeStage(page, 4, 9);
  await expect(page.getByTestId('intensive-sync-error')).toBeVisible();
  await tap(page.getByTestId('intensive-application-end-technique'));
  await expect(page.getByTestId('intensive-stages-done')).toContainText('Falta salvar');
  expect(api.summaries).toEqual([]);

  const refused = () => api.setPosts.filter((p) => p.status === 422).length;
  const before = refused();
  await page.reload();
  await expect(page.getByTestId('intensive-stages-done')).toContainText('Falta salvar', { timeout: 20_000 });
  // O reenvio automatico da carga precisa ser recusado antes de liberar, senao ele salva sozinho.
  await expect.poll(refused, { timeout: 20_000 }).toBeGreaterThan(before);
  api.failNextSetPosts(0);
  await tap(page.getByTestId('workout-action-bar').getByRole('button', { name: 'Tentar de novo' }));
  await expectExerciseClosed(page);
  await expect.poll(() => api.summaries).toEqual([2]);
  await expectStableCount(() => api.setsOf(504).length, 2);
});

// Recusa que chega depois de "Seguir sem esperar": o fim ja rodou, o item reabre com o envio pendente.
const refusedAfterSkipWait = [
  {
    name: '"Concluir" no mini-bloco extra',
    stages: 3,
    status: 422,
    // Duas etapas salvas, "Mais um mini-bloco" e o POST da 3a preso.
    async leave(page: Page) {
      await completeStage(page, 4, 9);
      await tap(page.getByTestId('intensive-stage-confirm'));
      await completeStage(page, 3, 9);
      await expect.poll(() => api.setsOf(504).length).toBe(3);
      await tap(page.getByTestId('intensive-stage-add'));
      await tap(page.getByTestId('intensive-stage-confirm'));
      await expect(page.getByTestId('intensive-application-label')).toContainText('Mini-bloco 3 de 3');
      const release = api.holdSetPosts();
      await completeStage(page, 2, 9);
      await tap(page.getByTestId('intensive-stage-confirm'));
      return release;
    },
  },
  {
    name: '"Encerrar" com a 1a etapa em voo',
    stages: 1,
    status: 409,
    async leave(page: Page) {
      const release = api.holdSetPosts();
      await completeStage(page, 4, 9);
      await tap(page.getByTestId('intensive-application-end-technique'));
      return release;
    },
  },
] as const;

for (const { name, stages, status, leave } of refusedAfterSkipWait) {
  test(`rest-pause: ${name}, "Seguir sem esperar" e recusa: o item reabre, "Tentar de novo" salva e o treino encerra`, async ({ page }) => {
    api.useAiSeed();
    await openStaged(page);
    await logSet(page, 10, 30, MOCK_TARGET_RPE);
    await tap(page.getByTestId('intensive-stage-confirm'));
    const release = await leave(page);
    await page.getByRole('button', { name: 'Seguir sem esperar' }).dblclick({ timeout: 20_000 });
    await expectExerciseClosed(page);

    api.failNextSetPosts(99, status);
    release();
    await expect(page.getByTestId('intensive-stages-done')).toContainText('Falta salvar');
    await expect(page.getByTestId('intensive-sync-error')).toBeVisible();
    // Registro nao enviado: "Trocar" o deixaria sem reenvio.
    await expect(page.getByTestId('intensive-application-skip-exercise')).toBeVisible();
    await expect(page.getByTestId('intensive-application-swap')).toHaveCount(0);

    api.failNextSetPosts(0);
    await tap(page.getByTestId('workout-action-bar').getByRole('button', { name: 'Tentar de novo' }));
    await expectExerciseClosed(page);
    // O fim roda de novo, com o resumo completo.
    await expect.poll(() => api.summaries.at(-1)).toBe(stages + 1);
    await expectStableCount(() => api.setsOf(504).length, stages + 1);
    const accepted = api.setPosts.filter((p) => p.status === 200).map((p) => p.client_key);
    expect(accepted).toHaveLength(stages + 1);
    expect(new Set(accepted).size).toBe(stages + 1);

    await expect(page.getByText('Ficha concluída!')).toBeVisible({ timeout: 20_000 });
    await tap(page.getByRole('button', { name: 'Encerrar treino', exact: true }));
    await page.getByRole('button', { name: 'Confirmar encerramento' }).click();
    await expect.poll(() => api.finishCount()).toBe(1);
  });
}

/** Item reaberto pela recusa: "Tentar de novo" (do item ou do aviso da fila) salva a etapa (uma linha so) e o treino encerra. */
async function retryRefusedStageAndFinish(page: Page, from: 'workout-action-bar' | 'sync-indicator' = 'workout-action-bar') {
  await expect(page.getByTestId('intensive-stages-done')).toContainText('Falta salvar', { timeout: 40_000 });
  await expect(page.getByTestId('intensive-sync-error')).toBeVisible();
  api.failNextSetPosts(0);
  await tap(page.getByTestId(from).getByRole('button', { name: 'Tentar de novo' }));
  await expectExerciseClosed(page);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
  await expectStableCount(() => api.setsOf(504).length, 2);
  await expect(page.getByText('Ficha concluída!')).toBeVisible({ timeout: 20_000 });
  await tap(page.getByRole('button', { name: 'Encerrar treino', exact: true }));
  await page.getByRole('button', { name: 'Confirmar encerramento' }).click();
  await expect.poll(() => api.finishCount()).toBe(1);
}

test('rest-pause: "Seguir sem esperar", recarga com o POST em voo e recusa no reenvio: o item reabre e o treino encerra', async ({ page }) => {
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect.poll(() => api.setsOf(504).length).toBe(1);
  const release = api.holdSetPosts();
  await completeStage(page, 4, 9);
  await tap(page.getByTestId('intensive-application-end-technique'));
  await page.getByRole('button', { name: 'Seguir sem esperar' }).dblclick({ timeout: 20_000 });
  await expectExerciseClosed(page);

  await page.reload();
  await expect(page.getByText('Ficha concluída!').or(page.getByTestId('rest-clock'))).toBeVisible({ timeout: 20_000 });
  api.failNextSetPosts(99, 422);
  release();
  await retryRefusedStageAndFinish(page);
});

for (const from of ['workout-action-bar', 'sync-indicator'] as const) {
test(`rest-pause: "Encerrar" sem rede e recusa da fila ao voltar, reenvio por ${from}: o item reabre, salva e o treino encerra`, async ({ page, context }) => {
  await openStaged(page);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect.poll(() => api.setsOf(504).length).toBe(1);
  api.setNetworkDown(true);
  await context.setOffline(true);
  await completeStage(page, 4, 9);
  await tap(page.getByTestId('intensive-application-end-technique'));
  await expectExerciseClosed(page);
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');

  api.failNextSetPosts(99, 422);
  api.setNetworkDown(false);
  await context.setOffline(false);
  await retryRefusedStageAndFinish(page, from);
});
}

for (const where of ['na serie do proximo exercicio', 'no descanso de troca'] as const) {
  test(`rest-pause: recusa depois de "Seguir sem esperar", ${where}, nao troca a tela; o item volta depois`, async ({ page }) => {
    await openStagedWithNext(page);
    await logSet(page, 10, 30, MOCK_TARGET_RPE);
    await tap(page.getByTestId('intensive-stage-confirm'));
    const release = api.holdSetPosts();
    await completeStage(page, 4, 9);
    await tap(page.getByTestId('intensive-application-end-technique'));
    await page.getByRole('button', { name: 'Seguir sem esperar' }).dblclick({ timeout: 20_000 });
    await expect(page.getByTestId('rest-clock')).toBeVisible();

    const leaveRest = async () => {
      await page.getByRole('button', { name: /^(Continuar|Pular descanso)/ }).first().click();
      const briefing = page.getByTestId('briefing-start');
      await expect(briefing.or(page.getByTestId('set-save')).first()).toBeVisible();
      if (await briefing.isVisible()) await briefing.click();
      await skipWarmupIfShown(page);
      await expect(page.getByTestId('set-save')).toBeVisible();
    };
    const reps = page.locator('input[inputmode="numeric"]').first();
    // O "Pular descanso" ignora o toque colado no "Seguir sem esperar".
    await page.waitForTimeout(1000);
    if (where === 'na serie do proximo exercicio') {
      await leaveRest();
      await reps.fill('7');
    }

    api.failNextSetPosts(99, 422);
    const refused = () => api.setPosts.filter((p) => p.status === 422).length;
    release();
    await expect.poll(refused).toBeGreaterThan(0);
    await page.waitForTimeout(1500);
    if (where === 'no descanso de troca') {
      await expect(page.getByTestId('rest-clock')).toBeVisible();
      await leaveRest();
    } else {
      await expect(reps).toHaveValue('7');
    }
    await expect(page.getByTestId('intensive-stages-done')).toHaveCount(0);

    // Recarregada, continua no exercicio em que estava.
    api.failNextSetPosts(99, 422);
    await page.reload();
    await expect(page.getByTestId('set-save')).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId('intensive-stages-done')).toHaveCount(0);

    // Sair do exercicio atual ("Pular") traz o recusado, ainda pendente.
    await page.getByTestId('execution-skip').click();
    await page.getByRole('dialog').getByRole('button').filter({ hasNotText: /^$/ }).first().click();
    await expect(page.getByTestId('intensive-stages-done')).toContainText('Falta salvar', { timeout: 20_000 });
    await expect(page.getByTestId('intensive-sync-error')).toBeVisible();
    api.failNextSetPosts(0);
    await tap(page.getByTestId('workout-action-bar').getByRole('button', { name: 'Tentar de novo' }));
    await expectExerciseClosed(page);
    await expectStableCount(() => api.setsOf(504).length, 2);
  });
}

test('series parciais: recarregar com o ultimo registro em voo mantem o exercicio aberto e o fim roda uma vez', async ({ page }) => {
  api.useAiSeed();
  await openStaged(page, 'partial_reps');
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await completeStage(page, 6, 9);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await expect.poll(() => api.setsOf(504).length).toBe(2);
  const release = api.holdSetPosts();
  await completeStage(page, 5, 9);
  await expect(page.getByTestId('intensive-stages-done')).toBeVisible();

  await page.reload();
  await expect(page.getByTestId('intensive-stages-done')).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(1500);
  await expect(page.getByTestId('rest-clock')).toHaveCount(0);
  expect(api.summaries).toEqual([]);
  release();
  await expectExerciseClosed(page);
  await expect.poll(() => api.summaries).toEqual([3]);
  await expectStableCount(() => api.setsOf(504).length, 3);

  // Carregado com tudo salvo: o fim nao roda de novo.
  await page.reload();
  await expect(page.getByTestId('rest-clock').or(page.getByText('Ficha concluída!'))).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(1500);
  expect(api.summaries).toEqual([3]);
});

for (const [name, leave] of [
  ['"Encerrar"', ['intensive-application-end-technique']],
  ['"Pular" os dois mini-blocos', ['intensive-skip-application', 'intensive-skip-application']],
] as const) {
  test(`rest-pause: a analise da ultima serie, ainda em voo no ${name}, aparece no descanso seguinte`, async ({ page }) => {
    await page.addInitScript(() => window.localStorage.setItem('musclefit.workout-mode-per-set-ai-enabled', 'true'));
    api.useAiSeed();
    const release = api.holdEvaluations();
    await openStagedWithNext(page);
    await logSet(page, 10, 30, MOCK_TARGET_RPE);
    await tap(page.getByTestId('intensive-stage-confirm'));
    for (const button of leave) await tap(page.getByTestId(button));
    await expect(page.getByTestId('rest-clock')).toBeVisible({ timeout: 20_000 });
    release();
    await expect(page.getByLabel('Avaliação da IA')).toContainText('Analise mock da ultima serie.');
  });
}

test('series parciais sem rede: tudo na fila e, ao voltar, um POST por serie sem 409 nem perda', async ({ page, context }) => {
  await openStaged(page, 'partial_reps');
  api.setNetworkDown(true);
  await context.setOffline(true);
  await logSet(page, 10, 30, MOCK_TARGET_RPE);
  await completeStage(page, 6, 9);
  await tap(page.getByTestId('intensive-stage-confirm'));
  await completeStage(page, 5, 9);
  await expectExerciseClosed(page);
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');
  // Na fila do aparelho: criacao do exercicio + 3 series.
  await expect.poll(async () => (await idbKeys(page)).filter((k) => k.startsWith('op_queue/v1:1:op:')).length).toBe(4);

  api.setNetworkDown(false);
  await context.setOffline(false);
  await expect.poll(() => api.setsOf(504).length, { timeout: 40_000 }).toBe(3);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
  await expectStableCount(() => api.setsOf(504).length, 3);
  expect(api.setsOf(504).map((set) => set.set_number).sort()).toEqual([1, 2, 3]);
  expect(stageBodies()).toMatchObject([
    { reps: 6, rpe: 9, anchor_set_number: 1 },
    { reps: 5, rpe: 9, anchor_set_number: 1 },
  ]);
  expectOnePostPerSet(3);
});

test('troca de equipamento pelo nome na tela da serie do bloco intensivo (#244): abre o seletor e o nome passa a ser o novo', async ({ page }) => {
  api.useEquipmentPickerSeed();
  await openFstBlock(page);
  // O descanso do bloco nao tem o nome do equipamento tocavel: a troca fica na tela da serie.
  await startFstRest(page);
  await tap(page.getByTestId('rest-primary-cta'));
  await expect(page.getByTestId('intensive-set-label')).toContainText('Série 2 de 7');

  await tap(page.getByTestId('intensive-equipment-swap'));
  await page.getByText('Crucifixo na polia').first().click();
  // Total -> por lado: a troca de convencao de carga pede confirmacao.
  await page.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByTestId('intensive-equipment-swap')).toContainText('Polia');
});

test('descanso do FST-7 vencido em segundo plano: ao voltar, a proxima serie aparece sem duplicar a anterior', async ({ page }) => {
  await page.clock.install();
  await openFstBlock(page);
  await startFstRest(page);

  await page.clock.fastForward(50_000); // descanso de 30 s venceu ha ~20 s
  await page.evaluate(() => window.dispatchEvent(new Event('pageshow')));
  // Fluxo novo: o descanso vencido em segundo plano zera e o bloco segue sozinho para a serie 2, sem regravar a 1.
  await expect(page.getByTestId('intensive-set-label')).toContainText('Série 2 de 7');
  await expect(page.getByTestId('rest-clock')).toHaveCount(0);
  expect(api.fstBodies).toHaveLength(1);
  expect(api.setPosts.filter((p) => p.status === 200)).toHaveLength(1);
});

test('reabrir 100% offline restaura a tela do exercicio, aceita nova serie e sincroniza ao voltar a rede', async ({ page }) => {
  await openWorkout(page);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  expect(api.serverSets()).toHaveLength(1);

  api.setNetworkDown(true);
  await page.reload();
  await expect(page.getByTestId('offline-banner')).toContainText('Offline');
  // Retrato do ultimo estado do servidor (IndexedDB do usuario) + descanso restaurado.
  const skip = page.getByRole('button', { name: /pular descanso/i });
  await expect(skip.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 30_000 });
  if (await skip.isVisible().catch(() => false)) await skip.click();
  await expect(page.getByTestId('set-save')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/SÉRIE 2 DE 4/i)).toBeVisible();

  await logSet(page, 9, 40);
  await expect(page.getByTestId('set-local-chip')).toContainText('salva no aparelho');
  expect(api.serverSets()).toHaveLength(1);

  api.setNetworkDown(false);
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect.poll(() => api.serverSets().length, { timeout: 30_000 }).toBe(2);
  await expect(page.getByTestId('offline-banner')).toHaveCount(0, { timeout: 20_000 });
  const keys = new Map<string, number>();
  for (const p of api.setPosts.filter((x) => x.status === 200)) keys.set(p.client_key, (keys.get(p.client_key) ?? 0) + 1);
  expect(Array.from(keys.values()).every((n) => n === 1)).toBe(true);
});

async function seedCrucifixoOnly(page: Page) {
  // Fila do treino so com o Crucifixo (item 7002), cujo exercicio ainda NAO existe no servidor.
  await page.addInitScript((session) => {
    window.localStorage.setItem(
      'musclefit.workout-mode-session',
      JSON.stringify({ ...session, cancelled_exercise_ids: [7001, 7003] }),
    );
  }, LEGACY_SESSION);
}

test('exercicio novo offline: addExercise + series na fila, e ao reconectar 1 exercicio e N series sem duplicata', async ({
  page,
  context,
}) => {
  await seedCrucifixoOnly(page);
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await skipWarmupIfShown(page);

  api.setNetworkDown(true);
  await context.setOffline(true);
  await logSet(page, 12, 20);
  await expect(page.getByTestId('set-local-chip')).toContainText('salva no aparelho');
  await page.getByRole('button', { name: /pular descanso/i }).click();
  await expect(page.getByText(/SÉRIE 2 DE 3/i)).toBeVisible(); // a tela ja conta as series locais
  await logSet(page, 11, 20);
  await expect(page.getByTestId('set-local-chip')).toContainText('salva no aparelho');
  expect(api.exercisePosts).toHaveLength(0);
  const queued = (await idbKeys(page)).filter((k) => k.startsWith('op_queue/'));
  expect(queued).toHaveLength(3); // 1 addExercise + 2 addSet

  api.setNetworkDown(false);
  await context.setOffline(false);
  await expect.poll(() => api.crucifixoSets().length, { timeout: 40_000 }).toBe(2);
  expect(new Set(api.exercisePosts.map((p) => p.client_key)).size).toBe(1);
  expect(api.exercisePosts.filter((p) => !p.duplicate)).toHaveLength(1);
  const perKey = new Map<string, number>();
  for (const post of api.setPosts.filter((p) => p.status === 200)) perKey.set(post.client_key, (perKey.get(post.client_key) ?? 0) + 1);
  expect(Array.from(perKey.values()).every((n) => n === 1)).toBe(true);
  expect(perKey.size).toBe(2);
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0, { timeout: 20_000 });
});

test('troca de equipamento no meio do exercicio (#225): a continuacao e um exercicio proprio, com serie 1 no exercicio novo', async ({
  page,
}) => {
  await seedCrucifixoOnly(page);
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await skipWarmupIfShown(page);

  // Serie 1 no equipamento original: cria o exercicio (chave A).
  await logSet(page, 12, 20);
  await expect.poll(() => api.crucifixoSets().length).toBe(1);
  await page.getByRole('button', { name: /pular descanso/i }).click();

  // Encerra o exercicio trocando de equipamento pelas series restantes.
  await page.getByTestId('execution-finish-exercise').click();
  await page.getByRole('button', { name: /Trocar de equipamento \(séries restantes\)/ }).click();
  await page.getByText('Crucifixo na polia').first().click();
  const start = page.getByTestId('briefing-start');
  await expect(start.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 20_000 });
  if (await start.isVisible()) await start.click();
  await skipWarmupIfShown(page);

  // Serie na continuacao: exercicio novo (chave B), serie numero 1 nele.
  await logSet(page, 10, 15);
  await expect.poll(() => api.exercisePosts.length).toBe(2);
  const keys = api.exercisePosts.map((p) => p.client_key);
  expect(new Set(keys).size).toBe(2);
  expect(api.exercisePosts.every((p) => !p.duplicate)).toBe(true);
  expect(api.exercisePosts.every((p) => p.workout_plan_exercise_id === 7002)).toBe(true);
  const created = api.createdExerciseIds();
  const continuationId = created[created.length - 1];
  expect(continuationId).not.toBe(502);
  await expect.poll(() => api.setsOf(continuationId).map((s) => s.set_number)).toEqual([1]);
  expect(api.crucifixoSets().map((s) => s.set_number)).toEqual([1]);
  expect(api.setPosts.filter((p) => p.status === 409)).toHaveLength(0);
});

test('troca de equipamento pelo nome no DESCANSO (#244): vai direto ao seletor em modo continuacao, sem Encerrar exercicio', async ({
  page,
}) => {
  // O item do cenario so tem nome de equipamento com a semente do seletor (Cabo); sem nome nao ha botao.
  api.useEquipmentPickerSeed();
  await seedCrucifixoOnly(page);
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await skipWarmupIfShown(page);

  await logSet(page, 12, 20);
  await expect.poll(() => api.crucifixoSets().length).toBe(1);

  // Descanso entre series: o nome do equipamento atual e tocavel e abre o seletor.
  await expect(page.getByTestId('rest-clock')).toBeVisible();
  await page.getByTestId('rest-equipment-swap').click();
  await page.getByText('Crucifixo na polia').first().click();
  // Cabo (total) -> Polia (por lado): a troca de convencao de carga pede confirmacao.
  await page.getByRole('button', { name: 'Confirmar' }).click();
  // O descanso em curso continua na tela, ja apontando para a continuacao (serie 1 no equipamento novo).
  await expect(page.getByTestId('rest-equipment-swap')).toContainText('Polia');
  await page.getByRole('button', { name: /pular descanso/i }).click();
  const start = page.getByTestId('briefing-start');
  await expect(start.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 20_000 });
  if (await start.isVisible()) await start.click();
  await skipWarmupIfShown(page);

  // Mesmo resultado do #225: continuacao com exercicio proprio e serie 1 nele.
  await logSet(page, 10, 15);
  await expect.poll(() => api.exercisePosts.length).toBe(2);
  expect(new Set(api.exercisePosts.map((p) => p.client_key)).size).toBe(2);
  expect(api.exercisePosts.every((p) => !p.duplicate)).toBe(true);
  const created = api.createdExerciseIds();
  const continuationId = created[created.length - 1];
  expect(continuationId).not.toBe(502);
  await expect.poll(() => api.setsOf(continuationId).map((s) => s.set_number)).toEqual([1]);
  expect(api.crucifixoSets().map((s) => s.set_number)).toEqual([1]);
  expect(api.setPosts.filter((p) => p.status === 409)).toHaveLength(0);
});

test('troca de equipamento (#225) com a continuacao criada e registrada OFFLINE: series 1 e 2 no exercicio novo, sem 409', async ({
  page,
  context,
}) => {
  await seedCrucifixoOnly(page);
  await page.goto('/modo-treino/');
  await page.getByTestId('briefing-start').click();
  await skipWarmupIfShown(page);

  await logSet(page, 12, 20);
  await expect.poll(() => api.crucifixoSets().length).toBe(1);
  await page.getByRole('button', { name: /pular descanso/i }).click();

  // A troca (lista de equipamentos) ainda online; a CRIACAO da continuacao e as series, offline.
  await page.getByTestId('execution-finish-exercise').click();
  await page.getByRole('button', { name: /Trocar de equipamento \(séries restantes\)/ }).click();
  await page.getByText('Crucifixo na polia').first().click();
  const start = page.getByTestId('briefing-start');
  await expect(start.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 20_000 });
  if (await start.isVisible()) await start.click();
  await skipWarmupIfShown(page);

  api.setNetworkDown(true);
  await context.setOffline(true);
  await logSet(page, 10, 15);
  await expect(page.getByTestId('set-local-chip')).toContainText('salva no aparelho');
  await page.getByRole('button', { name: /pular descanso/i }).click();
  await expect(page.getByText(/SÉRIE 2 DE/i)).toBeVisible(); // a continuacao enxerga a serie local dela
  await logSet(page, 9, 15);
  expect(api.exercisePosts).toHaveLength(1); // so o original; a continuacao esta na fila

  api.setNetworkDown(false);
  await context.setOffline(false);
  await expect.poll(() => api.exercisePosts.filter((p) => !p.duplicate).length, { timeout: 40_000 }).toBe(2);
  const keys = api.exercisePosts.map((p) => p.client_key);
  expect(new Set(keys).size).toBe(2);
  const created = api.createdExerciseIds();
  const continuationId = created[created.length - 1];
  expect(continuationId).not.toBe(502);
  await expect.poll(() => api.setsOf(continuationId).map((s) => s.set_number), { timeout: 40_000 }).toEqual([1, 2]);
  expect(api.crucifixoSets().map((s) => s.set_number)).toEqual([1]);
  expect(api.setPosts.filter((p) => p.status === 409)).toHaveLength(0);
});

/** Cenario do seletor (#163): Crucifixo com equipamento atual `Cabo` (carga total); a semente vale so na 1a abertura, para o reload manter o que foi escolhido. */
async function seedEquipmentPicker(page: Page) {
  api.useEquipmentPickerSeed();
  await page.addInitScript((session) => {
    if (window.localStorage.getItem('e2e-seeded-equipment')) return;
    window.localStorage.setItem(
      'musclefit.workout-mode-session',
      JSON.stringify({ ...session, cancelled_exercise_ids: [7001, 7003] }),
    );
    window.localStorage.setItem('e2e-seeded-equipment', '1');
  }, LEGACY_SESSION);
}

/** Antes da 1a serie: toca no equipamento, busca "poli" e escolhe a Polia (carga por lado, diferente da atual), confirmando o aviso. */
async function pickPoliaBeforeFirstSet(page: Page) {
  await page.goto('/modo-treino/');
  await expect(page.getByTestId('briefing-start')).toBeVisible({ timeout: 20_000 });
  await page.getByTestId('title-equipment-swap').first().click();

  const search = page.getByLabel('Buscar equipamento');
  await expect(page.getByText('Voador')).toBeVisible();
  await search.fill('poli');
  await expect(page.getByText('Voador')).toHaveCount(0);
  await expect(page.getByText('Crucifixo na polia').first()).toBeVisible();

  await page.getByText('Crucifixo na polia').first().click();
  await expect(page.getByTestId('equipment-convention-warning')).toContainText('Neste equipamento a carga é registrada:');
  await page.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByTestId('title-equipment-swap').first()).toContainText('Polia');
}

test('seletor de equipamento (#163): buscar, aviso de convencao, confirmar, 1a serie com o equipment_id escolhido e escolha mantida ao recarregar', async ({
  page,
}) => {
  await seedEquipmentPicker(page);
  await pickPoliaBeforeFirstSet(page);

  // Recarregar antes da 1a serie mantem a escolha (guardada no aparelho).
  await page.reload();
  await expect(page.getByTestId('title-equipment-swap').first()).toContainText('Polia', { timeout: 20_000 });

  const start = page.getByTestId('briefing-start');
  await expect(start.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 20_000 });
  if (await start.isVisible()) await start.click();
  await skipWarmupIfShown(page);
  await logSet(page, 12, 20);
  await expect.poll(() => api.exercisePosts.length).toBe(1);
  expect(api.exercisePosts[0].equipment_id).toBe(901);
});

test('sem historico no equipamento escolhido: o card "Treino anterior" mostra "Sem historico neste equipamento" (#163)', async ({
  page,
}) => {
  await seedEquipmentPicker(page);
  api.useEmptyLastSessionSets();
  await pickPoliaBeforeFirstSet(page);

  const start = page.getByTestId('briefing-start');
  await expect(start.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 20_000 });
  if (await start.isVisible()) await start.click();
  await skipWarmupIfShown(page);
  await expect(page.getByTestId('previous-session-empty')).toContainText('Sem histórico neste equipamento');
  expect(api.lastSessionQueries).toContain('901');
});

async function openPickerWithCatalog(page: Page, permitted: boolean) {
  api.useCatalogAddSeed(permitted);
  await seedEquipmentPicker(page);
  await page.goto('/modo-treino/');
  await expect(page.getByTestId('briefing-start')).toBeVisible({ timeout: 20_000 });
  await page.getByTestId('title-equipment-swap').first().click();
  const section = page.getByTestId('equipment-section-catalog');
  await expect(section).toContainText('Crossover');
  // O par que a academia ja tem (Cabo) nao aparece no catalogo.
  await expect(section).not.toContainText('Cabo');
  return section;
}

test('seletor (#163b) COM permissao: acrescenta o equipamento do catalogo, o escolhe e a 1a serie usa o equipment_id novo', async ({ page }) => {
  const section = await openPickerWithCatalog(page, true);
  await expect(section.getByText('Outros equipamentos do catálogo')).toBeVisible();
  await page.getByRole('button', { name: 'Acrescentar Crossover à academia' }).click();
  const confirm = page.getByTestId('equipment-catalog-add-confirm');
  await expect(confirm).toContainText('Acrescentar Crossover à academia Academia Central?');
  await confirm.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByTestId('title-equipment-swap').first()).toContainText('Crossover', { timeout: 20_000 });
  expect(api.catalogAddPosts).toEqual([{ gym_id: 1, equipment_id: 33 }]);

  const start = page.getByTestId('briefing-start');
  await expect(start.or(page.getByTestId('set-save'))).toBeVisible({ timeout: 20_000 });
  if (await start.isVisible()) await start.click();
  await skipWarmupIfShown(page);
  await logSet(page, 12, 20);
  await expect.poll(() => api.exercisePosts.length).toBe(1);
  expect(api.exercisePosts[0].equipment_id).toBe(910);
});

test('seletor (#163b) SEM permissao: item do catalogo desabilitado com aviso e nenhum POST de acrescimo', async ({ page }) => {
  const section = await openPickerWithCatalog(page, false);
  const item = section.getByTestId('equipment-catalog-item').first();
  await expect(item).toHaveAttribute('aria-disabled', 'true');
  await expect(item).toContainText('Não cadastrado nesta academia');
  await expect(page.getByRole('button', { name: 'Acrescentar Crossover à academia' })).toHaveCount(0);
  await item.click({ force: true });
  await expect(page.getByTestId('equipment-catalog-add-confirm')).toHaveCount(0);
  expect(api.catalogAddPosts).toHaveLength(0);
});

test('seletor (#244): lista da academia com 500 mostra o erro e NAO monta o catalogo nem "Nenhum equipamento"', async ({ page }) => {
  api.useCatalogAddSeed(true);
  api.failGymEquipmentList();
  await seedEquipmentPicker(page);
  await page.goto('/modo-treino/');
  await expect(page.getByTestId('briefing-start')).toBeVisible({ timeout: 20_000 });
  await page.getByTestId('title-equipment-swap').first().click();
  // O react-query repete a consulta antes de marcar erro: espera folgada.
  await expect(page.getByText('Não foi possível carregar o catálogo de equipamentos.')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId('equipment-section-catalog')).toHaveCount(0);
  await expect(page.getByText('Nenhum outro equipamento cadastrado')).toHaveCount(0);
  await expect(page.getByText('Nenhum equipamento encontrado')).toHaveCount(0);
});

test('seletor (#246): o botao Confirmar do aviso de convencao recebe o foco ao aparecer', async ({ page }) => {
  await seedEquipmentPicker(page);
  await page.goto('/modo-treino/');
  await expect(page.getByTestId('briefing-start')).toBeVisible({ timeout: 20_000 });
  await page.getByTestId('title-equipment-swap').first().click();
  await page.getByLabel('Buscar equipamento').fill('poli');
  await page.getByText('Crucifixo na polia').first().click();
  const warning = page.getByTestId('equipment-convention-warning');
  await expect(warning).toBeVisible();
  await expect(warning.getByRole('button', { name: 'Confirmar' })).toBeFocused();
});

test('depois de aberto, 503 na revalidacao (/auth/me) ao voltar a rede NAO derruba o treino', async ({ page }) => {
  await openWorkout(page);
  api.setAuthMeStatus(503);
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await page.waitForTimeout(6000); // retries do GET + revalidacao
  await expect(page.getByTestId('set-save')).toBeVisible();
  await expect(page.getByText('Não foi possível abrir o treino')).toHaveCount(0);
  await logSet(page, 10, 40);
  await expect.poll(() => api.serverSets().length).toBe(1);
});

test('reabrir com /auth/me em 503 usa o usuario conhecido (recente) e mostra o aviso offline', async ({ page }) => {
  await openWorkout(page);
  api.setAuthMeStatus(503);
  await page.reload();
  await expect(page.getByTestId('offline-banner')).toContainText('Offline', { timeout: 30_000 });
  await expect(page.getByTestId('set-save').or(page.getByRole('button', { name: /iniciar exercício/i }))).toBeVisible({
    timeout: 30_000,
  });
});

test('401 em /auth/me nunca usa o fallback offline', async ({ page }) => {
  await openWorkout(page);
  api.setAuthMeStatus(401);
  await page.reload();
  await expect(page.getByTestId('offline-banner')).toHaveCount(0);
  await expect(page.getByTestId('set-save')).toHaveCount(0);
});

test('duas abas: a segunda avisa "treino aberto em outra aba" e assume ao fechar a primeira', async ({ page, context }) => {
  await openWorkout(page);
  const second = await context.newPage();
  const secondApi = await installWorkoutApi(second);
  void secondApi;
  await second.goto('/modo-treino/');
  await expect(second.getByTestId('tab-locked-notice')).toContainText('outra aba', { timeout: 20_000 });
  await expect(second.getByTestId('set-save')).toHaveCount(0);

  await page.close();
  await expect(second.getByTestId('tab-locked-notice')).toHaveCount(0, { timeout: 30_000 });
  await expect(second.getByTestId('set-save').or(second.getByRole('button', { name: /iniciar exercício/i }))).toBeVisible({
    timeout: 30_000,
  });
});

test('Modo Intensivo offline: fica "salvando" ate o 2xx; recusa do servidor vira erro e descartar nunca vira "salva"', async ({
  page,
  context,
}) => {
  await openFstBlock(page);
  // 1a serie ja cria o exercicio; o corte de rede vem so depois dele existir.
  await startFstRest(page);
  await expect.poll(() => api.fstBodies.length).toBe(1);
  await tap(page.getByTestId('rest-primary-cta'));

  api.setNetworkDown(true);
  await context.setOffline(true);
  await startFstRest(page);
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');
  expect(api.fstBodies).toHaveLength(1);

  api.setNetworkDown(false);
  api.failNextSetPosts(1000, 422);
  await context.setOffline(false);
  await expect(page.getByTestId('sync-indicator')).toContainText('Não foi possível enviar', { timeout: 40_000 });
  expect(api.fstBodies).toHaveLength(1); // nada foi gravado

  // Descartar (manter o do servidor) nao e sucesso: a serie segue sem estar salva.
  await page.getByRole('button', { name: 'Manter o do servidor' }).click();
  await expect(page.getByTestId('sync-indicator')).toHaveCount(0);
  expect(api.fstBodies).toHaveLength(1); // descartada: nunca virou serie salva no servidor
});

test('encerrar com correcao do bloco nao enviada: o treino NAO e encerrado e a mensagem aparece; liberado o PATCH, encerra', async ({ page }) => {
  await openFstBlock(page);
  await startFstRest(page);
  await expect.poll(() => api.fstBodies.length).toBe(1);

  // A correcao (reps) falha no servidor: a edicao fica sem envio.
  api.failPatches(500);
  const reps = await fieldValue(page, 'Repetições');
  await tap(page.getByRole('button', { name: 'Aumentar Repetições' }));
  await expect.poll(() => api.patches.length, { timeout: 20_000 }).toBeGreaterThan(0);

  // O descanso do bloco nao tem "Encerrar treino": encerra a tecnica, conclui a revisao e chega a transicao de exercicio.
  // A correcao sem envio nao se perde ao sair do bloco (o outbox vem do mapa salvo de todos os itens).
  await tap(page.getByTestId('intensive-end-technique'));
  await tap(page.getByTestId('intensive-finish'));

  // Encerrar: o PATCH e tentado de novo (prazo de espera de 15 s) e, ainda falhando, o treino segue aberto.
  await expect(page.getByRole('heading', { name: 'Ficha concluída!' })).toBeVisible();
  await tap(page.getByRole('button', { name: 'Encerrar treino', exact: true }));
  await page.getByRole('button', { name: 'Confirmar encerramento' }).click();
  const pendingMessage = 'Há séries ou correções que ainda não foram enviadas. Tente de novo quando a conexão voltar.';
  await expect(page.getByTestId('finish-confirm').getByRole('alert')).toHaveText(pendingMessage, { timeout: 30_000 });
  expect(api.finishCount()).toBe(0);

  // Liberado o PATCH, encerrar de novo envia a correcao e encerra.
  api.failPatches(null);
  const patchesBefore = api.patches.length;
  await page.getByRole('button', { name: 'Confirmar encerramento' }).click();
  await expect.poll(() => api.patches.length, { timeout: 20_000 }).toBeGreaterThan(patchesBefore);
  await expect.poll(() => api.finishCount(), { timeout: 30_000 }).toBe(1);
  await expect.poll(() => api.setsOf(503)[0]?.body.reps, { timeout: 20_000 }).toBe(reps + 1);
});

test('logout com serie pendente pede confirmacao; cancelar mantem a fila, confirmar apaga', async ({ page }) => {
  await openWorkout(page);
  api.failNextSetPosts(1000, 503);
  await logSet(page, 10, 40);
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');

  const messages: string[] = [];
  let accept = false;
  page.on('dialog', async (dialog) => {
    messages.push(dialog.message());
    if (accept) await dialog.accept();
    else await dialog.dismiss();
  });

  await openLogout(page);
  await expect.poll(() => messages.length).toBe(1);
  expect(messages[0]).toMatch(/1 série não sincronizada/);
  await expect(page).toHaveURL(/dashboard/); // cancelou: continua logado
  expect((await idbKeys(page)).filter((k) => k.startsWith('op_queue/v1:1:op:'))).toHaveLength(1);

  accept = true;
  await openLogout(page);
  await expect(page).toHaveURL(/\/$/);
  await expect.poll(async () => (await idbKeys(page)).filter((k) => k.includes('v1:1:')).length).toBe(0);
});

test('editar serie de exercicio criado offline: depois do sync o PATCH vai ao id REAL, nunca ao id local', async ({ page, context }) => {
  await openFstBlock(page);

  api.setNetworkDown(true);
  await context.setOffline(true);
  await startFstRest(page); // serie e exercicio ficam na fila
  await expect(page.getByTestId('sync-indicator')).toContainText('aguardando envio');
  expect(api.exercisePosts).toHaveLength(0);

  api.setNetworkDown(false);
  await context.setOffline(false);
  await expect.poll(() => api.fstBodies.length, { timeout: 40_000 }).toBe(1);
  expect(api.exercisePosts.filter((p) => !p.duplicate)).toHaveLength(1);

  // Edita as reps no descanso: PATCH ao exercicio real (503), nunca a um id local negativo.
  const reps = await fieldValue(page, 'Repetições');
  await tap(page.getByRole('button', { name: 'Aumentar Repetições' }));
  await expect.poll(() => api.patches.length, { timeout: 20_000 }).toBeGreaterThan(0);
  expect(api.patches.every((p) => p.exerciseId === '503')).toBe(true);
  expect(api.patches[api.patches.length - 1]).toMatchObject({ exerciseId: '503', body: { reps: reps + 1 } });
});

test('duas abas: "Tentar de novo" na segunda e fechar a primeira -> a segunda assume sozinha, uma vez so', async ({ page, context }) => {
  await openWorkout(page);
  const second = await context.newPage();
  await installWorkoutApi(second);
  await second.goto('/modo-treino/');
  await expect(second.getByTestId('tab-locked-notice')).toBeVisible({ timeout: 20_000 });
  await second.getByRole('button', { name: 'Tentar de novo' }).click();
  await expect(second.getByTestId('tab-locked-notice')).toBeVisible();

  await page.close();
  await expect(second.getByTestId('tab-locked-notice')).toHaveCount(0, { timeout: 30_000 });
  await expect(second.getByTestId('set-save').or(second.getByRole('button', { name: /iniciar exercício/i }))).toBeVisible({
    timeout: 30_000,
  });
});
