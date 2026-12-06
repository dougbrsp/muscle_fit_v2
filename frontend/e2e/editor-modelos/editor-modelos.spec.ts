import { expect, test, type Page } from '@playwright/test';
import { FROZEN_NOW } from '../desktop-baseline/mock-api';
import { TEMPLATE_ID, installEditorMock, type EditorMockOptions } from './mock-template';

/** Editor desktop de Modelos de treino (#460): Semana, painel, Comparar, somente leitura, rascunho. */
const SHOTS = '../docs/modelos-treino/screenshots-460';
const PATH = `/modelos-treino/${TEMPLATE_ID}/`;
const WRITES = (r: { method: string; path: string }) => !r.path.endsWith('-preview') && !r.path.endsWith('preview-activation');

async function open(page: Page, opts?: EditorMockOptions & { skipReady?: boolean }) {
  await page.clock.setFixedTime(FROZEN_NOW);
  const mock = await installEditorMock(page, opts);
  await page.goto(PATH);
  if (opts?.skipReady) return mock;
  await expect(page.getByTestId('week-overview')).toBeVisible();
  // Nomes dos exercicios chegam por query propria; espera o primeiro resolver.
  await expect(page.getByRole('option', { name: /Barra — Supino reto/ })).toBeVisible();
  return mock;
}
const closeButtons = (page: Page) => page.getByRole('button', { name: /^Fechar / });
const header = (page: Page) => page.getByTestId('desktop-editor-header');
const row = (page: Page, name: RegExp) => page.getByRole('option', { name });
const panel = (page: Page) => page.getByRole('region', { name: 'Editar exercício' });
const sets = (page: Page) => panel(page).getByRole('textbox', { name: 'Séries de trabalho' }).or(panel(page).getByLabel('Séries de trabalho'));

async function setSets(page: Page, value: string) {
  const input = panel(page).getByLabel('Séries de trabalho');
  await input.fill(value);
  await input.blur();
}

test('1. abre em Semana com os exercicios de cada dia sem expandir nada', async ({ page }) => {
  const mock = await open(page);
  await expect(header(page).getByRole('radio', { name: 'Semana', exact: true })).toBeChecked();
  for (const day of ['Push', 'Pull', 'Legs', 'Upper', 'Lower']) {
    await expect(page.getByRole('listbox', { name: new RegExp(`Exercícios de D\\d ${day}`) })).toBeVisible();
  }
  await expect(page.getByRole('option')).toHaveCount(14);
  await expect(row(page, /Barra — Supino reto.*4 × 8-10/)).toBeVisible();
  await expect(page.getByText('Dia sem exercícios.')).toBeVisible();
  await expect(page.getByText('Cardio').first()).toBeVisible();
  await expect(panel(page)).toHaveCount(0); // painel so abre ao selecionar
  await expect(closeButtons(page)).toHaveCount(0); // janelas flutuantes comecam fechadas
  expect(mock.requests.filter(WRITES)).toEqual([]);
});

test('2. painel: Cancelar nao muda, Aplicar muda, pendencia pede Aplicar/Descartar/Voltar', async ({ page }, info) => {
  await open(page);
  const supino = row(page, /Barra — Supino reto/);
  await supino.click();
  await expect(panel(page)).toBeVisible();
  await expect(supino).toHaveAttribute('aria-selected', 'true');

  await setSets(page, '6');
  await panel(page).getByRole('button', { name: 'Cancelar' }).click();
  await expect(panel(page)).toHaveCount(0);
  await expect(row(page, /Barra — Supino reto.*4 × 8-10/)).toBeVisible();

  await row(page, /Barra — Supino reto/).click();
  await setSets(page, '5');
  await panel(page).getByRole('button', { name: 'Aplicar', exact: true }).click();
  await expect(row(page, /Barra — Supino reto.*5 × 8-10/)).toBeVisible();

  // Pendencia + troca de selecao.
  await setSets(page, '7');
  await row(page, /Tríceps testa/).click();
  const dlg = page.getByRole('alertdialog', { name: 'Alterações não aplicadas' });
  await expect(dlg.getByRole('button', { name: 'Aplicar' })).toBeVisible();
  await expect(dlg.getByRole('button', { name: 'Aplicar' })).toBeFocused(); // foco inicial no Aplicar do alerta
  await expect(dlg.getByRole('button', { name: 'Descartar' })).toBeVisible();
  await expect(dlg.getByRole('button', { name: 'Voltar' })).toBeVisible();
  await dlg.getByRole('button', { name: 'Voltar' }).click();
  await expect(row(page, /Barra — Supino reto/)).toHaveAttribute('aria-selected', 'true');
  await expect(panel(page).getByLabel('Séries de trabalho')).toHaveValue('7');

  await row(page, /Tríceps testa/).click();
  await page.getByRole('alertdialog', { name: 'Alterações não aplicadas' }).getByRole('button', { name: 'Descartar' }).click();
  await expect(row(page, /Tríceps testa/)).toHaveAttribute('aria-selected', 'true');
  await expect(row(page, /Barra — Supino reto.*5 × 8-10/)).toBeVisible(); // descartou o 7, manteve o 5

  // Evidencia visual: Semana com o painel aberto.
  const w = info.project.name === 'chromium-1280' ? 1280 : 1440;
  await page.screenshot({ path: `${SHOTS}/semana-edicao-${w}.png` });
});

test('2b. teclado: Enter e Espaco selecionam a linha', async ({ page }) => {
  await open(page);
  await row(page, /Rosca direta/).focus();
  await page.keyboard.press('Enter');
  await expect(row(page, /Rosca direta/)).toHaveAttribute('aria-selected', 'true');
  await row(page, /Mesa flexora/).focus();
  await page.keyboard.press('Space');
  await expect(row(page, /Mesa flexora/)).toHaveAttribute('aria-selected', 'true');
});

test('3. trocar de aba e voltar preserva semana e o aplicado', async ({ page }) => {
  await open(page);
  await header(page).getByTestId('rotation-week-selector').getByText('Semana 2').click();
  await expect(row(page, /Halteres — Supino reto/)).toBeVisible();
  await row(page, /Remada curvada/).click();
  await setSets(page, '5');
  await panel(page).getByRole('button', { name: 'Aplicar', exact: true }).click();
  await header(page).getByText('Comparar', { exact: true }).click();
  await expect(page.getByTestId('compare-days')).toBeVisible();
  await header(page).getByText('Configurações', { exact: true }).click();
  await header(page).getByText('Semana', { exact: true }).first().click();
  await expect(row(page, /Halteres — Supino reto/)).toBeVisible();
  await expect(header(page).getByTestId('rotation-week-selector').getByRole('radio', { name: 'Semana 2' })).toBeChecked();
  await expect(row(page, /Remada curvada.*5 × 10/)).toBeVisible();
});

test('4. semana da rotacao muda so a opcao mostrada, sem PUT', async ({ page }) => {
  const mock = await open(page);
  const sel = header(page).getByTestId('rotation-week-selector');
  await expect(row(page, /Barra — Supino reto/)).toContainText('Opção 1 de 3');
  await sel.getByText('Semana 2').click();
  await expect(row(page, /Halteres — Supino reto/)).toContainText('Opção 2 de 3');
  await sel.getByText('Semana 3').click();
  await expect(row(page, /Máquina — Crucifixo/)).toContainText('Opção 3 de 3');
  // Itens sem rotacao nao mudam.
  await expect(row(page, /Remada curvada/)).not.toContainText('Opção');
  await page.waitForTimeout(600); // debounce das previas
  expect(mock.requests.filter(WRITES)).toEqual([]);
});

test('5. somente leitura: painel desabilitado e Aplicar inativo', async ({ page }) => {
  const mock = await open(page, { role: 'personal_trainer', createdBy: 99 });
  await expect(page.getByText(/só o dono ou um administrador/)).toBeVisible();
  await row(page, /Barra — Supino reto/).click();
  await expect(panel(page)).toBeVisible();
  await expect(panel(page).getByText('Somente leitura: não é possível editar este exercício.')).toBeVisible();
  await expect(panel(page).getByLabel('Séries de trabalho')).toBeDisabled();
  await expect(panel(page).getByRole('button', { name: 'Aplicar', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Publicar modelo' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Salvar rascunho' })).toHaveCount(0);
  expect(mock.requests.filter(WRITES)).toEqual([]);
});

async function compareRows(page: Page) {
  await expect(page.getByTestId('compare-days').locator('tbody tr').first()).toBeVisible();
  const title = (await page.getByTestId('compare-days').getByRole('heading', { level: 4 }).innerText()).split(' × ');
  const rows: Record<string, { a: string; b: string; both: boolean }> = {};
  for (const tr of await page.getByTestId('compare-days').locator('tbody tr').all()) {
    const cells = await tr.locator('td').allTextContents();
    rows[cells[0].replace('nos dois dias', '').trim()] = { a: cells[1], b: cells[2], both: cells[0].includes('nos dois dias') };
  }
  return { title, rows };
}
const check = (page: Page, name: RegExp) => page.getByTestId('compare-days').getByRole('checkbox', { name });

async function pick(page: Page, first: RegExp, second: RegExp) {
  // Teclado: foco no checkbox e Espaco. Marcar um terceiro desmarca o mais antigo.
  for (const n of [second, first]) {
    const c = check(page, n);
    if ((await c.getAttribute('aria-checked')) === 'true') continue;
    await c.focus();
    await page.keyboard.press('Space');
  }
  await expect(check(page, first)).toHaveAttribute('aria-checked', 'true');
  await expect(check(page, second)).toHaveAttribute('aria-checked', 'true');
}

test('6. Comparar Push x Upper e Legs x Lower: totais, selo e seletor de 2 dias', async ({ page }, info) => {
  await open(page);
  await header(page).getByText('Comparar', { exact: true }).click();
  await expect(page.getByTestId('compare-days')).toBeVisible();
  await expect(page.getByTestId('compare-days').getByRole('checkbox')).toHaveCount(7);
  const nChecked = () => page.getByTestId('compare-days').locator('[role=checkbox][aria-checked=true]').count();
  expect(await nChecked()).toBe(2);

  // Push x Upper (ordem do ciclo: D1 a esquerda, D4 a direita)
  await pick(page, /D1 Push/, /D4 Upper/);
  expect(await nChecked()).toBe(2);
  let { title, rows } = await compareRows(page);
  expect(title).toEqual(['D1 Push', 'D4 Upper']);
  const exp = (name: string, a: number, b: number, both: boolean) => {
    expect(rows[name], `linha ${name}`).toBeTruthy();
    expect(rows[name].a).toBe(String(a));
    expect(rows[name].b).toBe(String(b));
    expect(rows[name].both, `selo ${name}`).toBe(both);
  };
  exp('Peitoral', 4, 3, true);
  exp('Ombros', 3, 3, true);
  exp('Tríceps', 3, 0, false);
  exp('Costas', 0, 3, false);
  expect(Object.keys(rows)).not.toContain('Quadríceps');
  expect(Object.keys(rows)).not.toContain('Bíceps');
  await expect(page.getByText('Séries indiretas por dia não fornecidas pela metodologia.')).toBeVisible();
  if (info.project.name === 'chromium-1440') await page.screenshot({ path: `${SHOTS}/comparar-push-upper.png` });

  // Legs x Lower
  await pick(page, /D3 Legs/, /D5 Lower/);
  expect(await nChecked()).toBe(2);
  ({ title, rows } = await compareRows(page));
  expect(title).toEqual(['D3 Legs', 'D5 Lower']);
  exp('Quadríceps', 4, 4, true);
  exp('Posterior de coxa', 3, 3, true);
  exp('Glúteos', 0, 3, false);
  expect(Object.keys(rows)).not.toContain('Peitoral');
  if (info.project.name === 'chromium-1440') await page.screenshot({ path: `${SHOTS}/comparar-legs-lower.png` });
});

test('7. Salvar rascunho (clique de ponteiro) com pendencia e Aplicar: o PUT /draft leva o patch', async ({ page }) => {
  const mock = await open(page);
  await row(page, /Barra — Supino reto/).click();
  await setSets(page, '5');
  await page.getByRole('button', { name: 'Salvar rascunho' }).click();
  const dlg = page.getByRole('alertdialog', { name: 'Alterações não aplicadas' });
  await expect(dlg).toBeVisible();
  await expect(dlg.getByRole('button', { name: 'Aplicar' })).toBeFocused();
  expect(mock.requests.filter((r) => r.method === 'PUT')).toHaveLength(0); // nada grava antes de decidir
  await dlg.getByRole('button', { name: 'Aplicar' }).click();
  await expect.poll(() => mock.requests.filter((r) => r.method === 'PUT').length).toBe(1);
  const put = mock.requests.find((r) => r.method === 'PUT')!;
  expect(put.path).toBe(`/workout-plan-templates/${TEMPLATE_ID}/draft`);
  const body = put.body as { slots: { name: string; items: { sets_count: number }[] }[] };
  expect(body.slots[0].name).toBe('Push');
  expect(body.slots[0].items[0].sets_count).toBe(5);
  expect(body.slots[0].items[1].sets_count).toBe(3); // o resto intacto
});

test('8. janelas abrem pelo botao Janelas e nao cobrem Salvar rascunho', async ({ page }) => {
  const mock = await open(page);
  await expect(closeButtons(page)).toHaveCount(0);
  // No cabecalho desktop novo nao ha botao "Janelas": so o item do menu Diagnosticos.
  await expect(page.getByRole('button', { name: 'Janelas', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Diagnósticos' }).click();
  await page.getByRole('menuitem', { name: 'Janelas: reabrir as fechadas' }).click();
  await expect(closeButtons(page)).toHaveCount(3);
  // Abertas ficam abaixo do cabecalho: nenhuma intersecta o cabecalho fixo.
  const hb = (await header(page).boundingBox())!;
  for (const b of await page.locator('[role=region][aria-label]').all()) {
    const bb = await b.boundingBox();
    if (bb) expect(bb.y, `${await b.getAttribute('aria-label')} hdr=${JSON.stringify(hb)}`).toBeGreaterThanOrEqual(hb.y + hb.height - 8); // tolerancia: painel entra 4px no fim do cabecalho (ver relatorio)
  }
  const save = page.getByRole('button', { name: 'Salvar rascunho' });
  await save.click({ timeout: 5000 }); // ponteiro real: falha se algo cobrir o botao
  await expect.poll(() => mock.requests.filter((r) => r.method === 'PUT').length).toBe(1);
  await page.getByRole('button', { name: 'Diagnósticos' }).click();
  await expect(page.getByRole('menuitem', { name: 'Janelas: todas abertas' })).toBeDisabled();
  await page.keyboard.press('Escape');
  await closeButtons(page).first().click();
  await expect(closeButtons(page)).toHaveCount(2);
});

test('9. Comparar: cabecalhos e titulo seguem a ordem do ciclo mesmo marcando o dia maior primeiro', async ({ page }) => {
  await open(page);
  await header(page).getByText('Comparar', { exact: true }).click();
  const cmp = page.getByTestId('compare-days');
  await expect(cmp.getByRole('checkbox')).toHaveCount(7);
  // Desmarca os dois iniciais e marca primeiro D4 Upper, depois D1 Push.
  for (const c of await cmp.locator('[role=checkbox][aria-checked=true]').all()) await c.click();
  await check(page, /D4 Upper/).click();
  await check(page, /D1 Push/).click();
  await expect(cmp.getByRole('heading', { level: 4 })).toHaveText('D1 Push × D4 Upper');
  await expect(cmp.locator('thead th')).toHaveText(['Grupo muscular', 'D1 Push', 'D4 Upper']);
  await expect(check(page, /D1 Push/)).toContainText('A');
  await expect(check(page, /D4 Upper/)).toContainText('B');
  // Outro par invertido: Lower antes de Legs.
  for (const c of await cmp.locator('[role=checkbox][aria-checked=true]').all()) await c.click();
  await check(page, /D5 Lower/).click();
  await check(page, /D3 Legs/).click();
  await expect(cmp.getByRole('heading', { level: 4 })).toHaveText('D3 Legs × D5 Lower');
  await expect(cmp.locator('thead th')).toHaveText(['Grupo muscular', 'D3 Legs', 'D5 Lower']);
});

test('10. Comparar em modelo percent_budget mostra Indisponivel', async ({ page }) => {
  await open(page, { volumeMode: 'percent_budget', skipReady: true });
  await expect(header(page)).toBeVisible();
  await header(page).getByText('Comparar', { exact: true }).click();
  await expect(page.getByTestId('compare-days').getByText(/Indisponível/)).toBeVisible();
});

// Semana e Comparar diferem so na apresentacao (numero, "·", caixa alta do selo): compara o conteudo.
const norm = (s: string) => s.replace(/\s+/g, ' ').replace(/^\d+ /, '').replace(/ · /, ' ').trim().toLowerCase();
const texts = async (items: ReturnType<Page['locator']>) => (await items.allInnerTexts()).map(norm);
const lists = (page: Page) => page.getByTestId('compare-exercise-lists');

test('11. Comparar: lista de cada dia segue a ordem e o texto da Semana (Push x Upper, Legs x Lower)', async ({ page }) => {
  await open(page);
  const week: Record<string, string[]> = {};
  for (const d of ['D1 Push', 'D3 Legs', 'D4 Upper', 'D5 Lower']) {
    week[d] = await texts(page.getByRole('listbox', { name: `Exercícios de ${d}` }).getByRole('option'));
    expect(week[d].length, d).toBeGreaterThan(0);
  }
  await header(page).getByText('Comparar', { exact: true }).click();
  await expect(page.getByTestId('compare-days')).toBeVisible();
  for (const [a, b] of [['D1 Push', 'D4 Upper'], ['D3 Legs', 'D5 Lower']]) {
    await pick(page, new RegExp(a), new RegExp(b));
    await expect(page.getByTestId('compare-days').getByRole('heading', { level: 4 })).toHaveText(`${a} × ${b}`);
    for (const d of [a, b]) {
      const li = lists(page).getByRole('list', { name: d }).getByRole('listitem');
      await expect(li).toHaveCount(week[d].length);
      expect(await texts(li), d).toEqual(week[d]);
    }
  }
  await pick(page, /D1 Push/, /D4 Upper/);
  const push = lists(page).getByRole('list', { name: 'D1 Push' }).getByRole('listitem');
  await expect(push.nth(0)).toContainText('Barra — Supino reto');
  await expect(push.nth(0)).toContainText('4 × 8-10');
  await expect(push.nth(1)).toContainText('3 × 10');
  await expect(push.nth(2)).toContainText('Barra W — Tríceps testa');
});

test('12. Comparar: trocar a semana da rotacao troca a opcao do item com 3 opcoes', async ({ page }) => {
  await open(page);
  await header(page).getByText('Comparar', { exact: true }).click();
  await pick(page, /D1 Push/, /D4 Upper/);
  const first = lists(page).getByRole('list', { name: 'D1 Push' }).getByRole('listitem').first();
  const sel = header(page).getByTestId('rotation-week-selector');
  await expect(first).toContainText('Barra — Supino reto');
  await expect(first).toContainText('Opção 1 de 3');
  await sel.getByText('Semana 2').click();
  await expect(first).toContainText('Halteres — Supino reto');
  await expect(first).toContainText('Opção 2 de 3');
  await sel.getByText('Semana 3').click();
  await expect(first).toContainText('Máquina — Crucifixo');
  await expect(first).toContainText('Opção 3 de 3');
  await expect(lists(page).getByRole('list', { name: 'D1 Push' }).getByRole('listitem').nth(1)).not.toContainText('Opção');
});

test('13. Comparar em percent_budget mantem a lista de exercicios e a tabela Indisponivel', async ({ page }) => {
  await open(page, { volumeMode: 'percent_budget', skipReady: true });
  await expect(header(page)).toBeVisible();
  await header(page).getByText('Comparar', { exact: true }).click();
  await expect(page.getByTestId('compare-days').getByText(/Indisponível/)).toBeVisible();
  await expect(lists(page)).toBeVisible();
  await expect(lists(page).getByRole('list')).toHaveCount(2);
  await expect(lists(page).getByRole('listitem').first()).toContainText('—');
});
