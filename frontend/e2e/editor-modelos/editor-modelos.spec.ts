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
// Comparar abre em "Entre semanas"; os testes do Comparar antigo alternam para "Entre dias".
async function enterDias(page: Page) {
  await header(page).getByText('Comparar', { exact: true }).click();
  await page.getByTestId('compare-mode-toggle').getByText('Entre dias', { exact: true }).click();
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
  await enterDias(page);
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
const view = (page: Page, label: 'Por movimento' | 'Por músculo') => page.getByTestId('compare-view-toggle').getByText(label, { exact: true });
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

test('6. Comparar (Por musculo) Push x Upper e Legs x Lower: totais, selo e seletor de 2 dias', async ({ page }) => {
  await open(page);
  await enterDias(page);
  await view(page, 'Por músculo').click();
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

  // Legs x Lower
  await pick(page, /D3 Legs/, /D5 Lower/);
  expect(await nChecked()).toBe(2);
  ({ title, rows } = await compareRows(page));
  expect(title).toEqual(['D3 Legs', 'D5 Lower']);
  exp('Quadríceps', 4, 4, true);
  exp('Posterior de coxa', 3, 3, true);
  exp('Glúteos', 0, 3, false);
  expect(Object.keys(rows)).not.toContain('Peitoral');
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
  await enterDias(page);
  await view(page, 'Por músculo').click();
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
  await enterDias(page);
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
  await enterDias(page);
  await view(page, 'Por músculo').click();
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
  await enterDias(page);
  await view(page, 'Por músculo').click();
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
  await enterDias(page);
  await view(page, 'Por músculo').click();
  await expect(page.getByTestId('compare-days').getByText(/Indisponível/)).toBeVisible();
  await expect(lists(page)).toBeVisible();
  await expect(lists(page).getByRole('list')).toHaveCount(2);
  await expect(lists(page).getByRole('listitem').first()).toContainText('—');
});

// ---------------------------------------------------------------------------
// Vista "Por movimento" do Comparar (#460): padrao de movimento pronto da API, sem regra no front.
const mrow = (page: Page, key: string) => page.getByTestId(`compare-movement-row-${key}`);
const mtable = (page: Page) => page.getByTestId('compare-movement-table');
const cells = (page: Page, key: string) => mrow(page, key).locator('td');
const keys = async (page: Page) => (await mtable(page).locator('tbody tr').evaluateAll((trs) => trs.map((t) => t.getAttribute('data-testid')!.replace('compare-movement-row-', ''))));

async function openCompare(page: Page, opts?: EditorMockOptions) {
  await open(page, opts);
  await enterDias(page);
  await expect(page.getByTestId('compare-days')).toBeVisible();
}

test('14. Comparar Por movimento (padrao): Push x Upper alinha supinos e mostra remada so no Upper', async ({ page }, info) => {
  await openCompare(page);
  await pick(page, /D1 Push/, /D4 Upper/);
  await expect(page.getByRole('radio', { name: 'Por movimento' })).toBeChecked();
  await expect(mtable(page)).toHaveAttribute('aria-describedby', 'compare-movement-legend');
  await expect(mtable(page).locator('thead th')).toHaveText(['Padrão de movimento', 'D1 Push', 'D4 Upper']);
  await expect(page.getByTestId('compare-exercise-lists')).toHaveCount(0);

  const eh = mrow(page, 'empurrar_horizontal');
  await expect(eh).toHaveAttribute('data-both', 'true');
  await expect(eh).toContainText('Empurrar horizontal');
  await expect(eh).toContainText('nos dois dias');
  await expect(cells(page, 'empurrar_horizontal').nth(0)).toContainText('Barra — Supino reto');
  await expect(cells(page, 'empurrar_horizontal').nth(0)).toContainText('4 × 8-10');
  await expect(cells(page, 'empurrar_horizontal').nth(1)).toContainText('Halteres — Supino inclinado');
  await expect(cells(page, 'empurrar_horizontal').nth(1)).toContainText('3 × 10');

  const ph = mrow(page, 'puxar_horizontal');
  await expect(ph).toContainText('Puxar horizontal');
  await expect(ph).not.toHaveAttribute('data-both', /.*/);
  await expect(ph).not.toContainText('nos dois dias');
  await expect(cells(page, 'puxar_horizontal').nth(0)).toHaveText('—');
  await expect(cells(page, 'puxar_horizontal').nth(1)).toContainText('Polia — Remada baixa');

  expect(await keys(page)).toEqual(['empurrar_horizontal', 'empurrar_vertical', 'puxar_horizontal', 'extensao_cotovelo', 'elevacao_ombro']);
  await expect(page.getByTestId('compare-muscle-summary')).toContainText('Peitoral 4 | 3');
  if (info.project.name === 'chromium-1440') await page.screenshot({ path: `${SHOTS}/comparar-push-upper.png` });
});

test('15. Comparar Por movimento: Legs x Lower alinha agachar e mostra Sem classificacao', async ({ page }, info) => {
  await openCompare(page);
  await pick(page, /D3 Legs/, /D5 Lower/);
  await expect(mtable(page).locator('thead th')).toHaveText(['Padrão de movimento', 'D3 Legs', 'D5 Lower']);
  expect(await keys(page)).toEqual(['agachar', 'dobradica_quadril', 'flexao_joelho', 'none']);
  const ag = mrow(page, 'agachar');
  await expect(ag).toHaveAttribute('data-both', 'true');
  await expect(ag).toContainText('nos dois dias');
  await expect(cells(page, 'agachar').nth(0)).toContainText('Barra — Agachamento livre');
  await expect(cells(page, 'agachar').nth(1)).toContainText('Máquina — Leg press 45');
  await expect(cells(page, 'flexao_joelho').nth(0)).toContainText('Máquina — Mesa flexora');
  await expect(cells(page, 'flexao_joelho').nth(1)).toHaveText('—');
  await expect(cells(page, 'dobradica_quadril').nth(0)).toHaveText('—');
  await expect(cells(page, 'dobradica_quadril').nth(1)).toContainText('Barra — Stiff');
  // exercise_movement null: linha "Sem classificacao", nunca destacada como "nos dois dias".
  const none = mrow(page, 'none');
  await expect(none).toContainText('Sem classificação');
  await expect(none).not.toContainText('nos dois dias');
  await expect(cells(page, 'none').nth(0)).toHaveText('—');
  await expect(cells(page, 'none').nth(1)).toContainText('Barra — Elevação pélvica');
  if (info.project.name === 'chromium-1440') await page.screenshot({ path: `${SHOTS}/comparar-legs-lower.png` });
});

test('16. Comparar Por movimento: cardio e item nao resolvido ficam em linhas proprias, sem "nos dois dias"', async ({ page }) => {
  await openCompare(page, { unsetItem: true });
  await pick(page, /D5 Lower/, /D6 Cardio Z2/);
  expect(await keys(page)).toEqual(['agachar', 'dobradica_quadril', 'none', 'cardio', 'unresolved']);
  await expect(mrow(page, 'cardio')).toContainText('Cardio');
  await expect(cells(page, 'cardio').nth(0)).toHaveText('—');
  await expect(cells(page, 'cardio').nth(1)).toContainText('Cardio');
  const un = mrow(page, 'unresolved');
  await expect(un).toContainText('Ainda não resolvido');
  await expect(cells(page, 'unresolved').nth(0)).toContainText('Exercício não escolhido');
  await expect(cells(page, 'unresolved').nth(1)).toHaveText('—');
  for (const k of ['cardio', 'unresolved', 'none']) await expect(mrow(page, k)).not.toHaveAttribute('data-both', /.*/);
  await expect(mtable(page).getByText('nos dois dias')).toHaveCount(0);
});

test('17. Comparar: alternar para Por musculo mostra tabela e listas, e voltar preserva o par de dias', async ({ page }) => {
  await openCompare(page);
  await pick(page, /D3 Legs/, /D5 Lower/);
  await view(page, 'Por músculo').click();
  await expect(page.getByRole('radio', { name: 'Por músculo' })).toBeChecked();
  await expect(mtable(page)).toHaveCount(0);
  await expect(page.getByTestId('compare-muscle-summary')).toHaveCount(0);
  await expect(lists(page)).toBeVisible();
  await expect(lists(page).getByRole('list')).toHaveCount(2);
  await expect(page.getByTestId('compare-days').locator('thead th')).toHaveText(['Grupo muscular', 'D3 Legs', 'D5 Lower']);
  await expect(page.getByTestId('compare-days').getByRole('heading', { level: 4 })).toHaveText('D3 Legs × D5 Lower');
  await view(page, 'Por movimento').click();
  await expect(mtable(page)).toBeVisible();
  await expect(lists(page)).toHaveCount(0);
  await expect(page.getByTestId('compare-muscle-summary')).toBeVisible();
  await expect(page.getByTestId('compare-days').getByRole('heading', { level: 4 })).toHaveText('D3 Legs × D5 Lower');
  await expect(mtable(page).locator('thead th')).toHaveText(['Padrão de movimento', 'D3 Legs', 'D5 Lower']);
  await expect(check(page, /D3 Legs/)).toHaveAttribute('aria-checked', 'true');
  await expect(check(page, /D5 Lower/)).toHaveAttribute('aria-checked', 'true');
});

// ---------------------------------------------------------------------------
// Follow-up da #460: formulario novo do painel "Editar exercicio" e thumbnail da Semana.
const form = (page: Page) => panel(page).getByTestId('item-edit-form');
const summary = (page: Page) => panel(page).getByTestId('item-edit-summary');
const prescription = (page: Page) => panel(page).getByRole('group', { name: 'Prescrição' });
const section = (page: Page, name: string) => panel(page).getByRole('button', { name });
const apply = (page: Page) => panel(page).getByRole('button', { name: 'Aplicar', exact: true });
async function commit(input: ReturnType<Page['locator']>, value: string) {
  await input.fill(value);
  await input.blur();
}

test('14. formulario: cabecalho, secoes fixas, acordeoes fechados e resumo muda com series, reps e descanso', async ({ page }) => {
  await open(page);
  await row(page, /Barra — Supino reto/).click();
  await expect(form(page)).toBeVisible();
  await expect(panel(page).getByTestId('item-edit-title')).toHaveText('Barra — Supino reto');
  await expect(panel(page).getByTestId('item-edit-subtitle')).toHaveText(/^Peitoral · Dia D1 · posição 1$/);
  await expect(summary(page)).toHaveText('4 × 8-10 · descanso 1min 30s');
  await expect(prescription(page)).toBeVisible();
  await expect(panel(page).getByRole('group', { name: 'Intensidade' })).toBeVisible();
  for (const n of ['Aquecimento e técnicas', 'Alternativas', 'Demais opções']) {
    await expect(section(page, n)).toHaveAttribute('aria-expanded', 'false');
  }
  await commit(prescription(page).getByLabel('Séries de trabalho'), '5');
  await expect(summary(page)).toHaveText('5 × 8-10 · descanso 1min 30s');
  await commit(prescription(page).getByLabel('Reps', { exact: true }), '6-8');
  await expect(summary(page)).toHaveText('5 × 6-8 · descanso 1min 30s');
  await commit(prescription(page).getByLabel('Descanso (s)'), '120');
  await expect(summary(page)).toHaveText('5 × 6-8 · descanso 2min');
  await expect(row(page, /Barra — Supino reto.*4 × 8-10/)).toBeVisible(); // so o Aplicar altera a Semana
});

test('15. RPE por serie e "Repetir a 1a em todas" entram na linha-resumo', async ({ page }) => {
  await open(page);
  await row(page, /Barra — Supino reto/).click();
  const rpe = (n: number) => panel(page).getByLabel(`RPE esperado da série ${n}`);
  await expect(rpe(4)).toBeVisible();
  await expect(rpe(5)).toHaveCount(0); // uma caixa por serie (4)
  await commit(rpe(1), '8');
  await expect(summary(page)).toContainText('RPE');
  await panel(page).getByRole('button', { name: 'Repetir a 1ª em todas' }).click();
  for (const n of [1, 2, 3, 4]) await expect(rpe(n)).toHaveValue('8');
  await expect(summary(page)).toHaveText(/^4 × 8-10 · RPE 8 · descanso 1min 30s$/);
  await commit(rpe(2), '9');
  await expect(rpe(2)).toHaveValue('9');
  await expect(summary(page)).not.toHaveText(/^4 × 8-10 · RPE 8 ·/);
  await expect(page.getByTestId('item-side-panel-pending')).toHaveText('Alterações não aplicadas');
});

test('16. Aquecimento e tecnicas: abre, escolhe tecnica e Aplicar leva ao PUT do rascunho (aquecimento + tecnica)', async ({ page }) => {
  const mock = await open(page);
  await row(page, /Barra — Supino reto/).click();
  await section(page, 'Aquecimento e técnicas').click();
  await expect(section(page, 'Aquecimento e técnicas')).toHaveAttribute('aria-expanded', 'true');
  await expect(panel(page).getByLabel('Séries de aquecimento')).toBeVisible();
  await panel(page).getByRole('textbox', { name: 'Técnica avançada' }).click();
  await page.getByRole('option', { name: 'Rest-pause' }).click();
  await expect(panel(page).getByRole('textbox', { name: 'Técnica avançada' })).toHaveValue('Rest-pause');
  await commit(panel(page).getByLabel('Séries de aquecimento'), '2');
  await apply(page).click();
  await expect(page.getByTestId('item-side-panel-pending')).toHaveText('');
  await page.getByRole('button', { name: 'Salvar rascunho' }).click();
  await expect.poll(() => mock.requests.filter((r) => r.method === 'PUT').length).toBe(1);
  const body = mock.requests.find((r) => r.method === 'PUT')!.body as { slots: { items: Record<string, unknown>[] }[] };
  expect(body.slots[0].items[0].advanced_technique).toBe('rest_pause');
  expect(body.slots[0].items[0].warmup_sets_count).toBe(2);
  expect(body.slots[0].items[1].advanced_technique).toBeNull(); // o resto intacto
});

test('17. Alternativas: opcoes com a semana de cada uma e troca de equipamento pelo "Trocar"', async ({ page }) => {
  await open(page);
  await row(page, /Barra — Supino reto/).click();
  await section(page, 'Alternativas').click();
  const opts = panel(page).getByTestId('item-option');
  await expect(opts).toHaveCount(3);
  await expect(opts.nth(0)).toContainText('Barra — Supino reto');
  await expect(opts.nth(1)).toContainText('Halteres — Supino reto');
  await expect(opts.nth(2)).toContainText('Máquina — Crucifixo');
  await expect(panel(page).getByTestId('rotation-sequence')).toHaveText('Semana 1: Supino reto · Semana 2: Supino reto · Semana 3: Crucifixo');

  // "Trocar" abre os dois Selects; com par definido nasce fechado.
  const swap = panel(page).getByRole('button', { name: 'Trocar' });
  await expect(swap).toHaveAttribute('aria-expanded', 'false');
  await swap.click();
  await expect(swap).toHaveAttribute('aria-expanded', 'true');
  await expect(panel(page).getByRole('textbox', { name: 'Grupo muscular' })).toHaveValue('Peitoral');
  const pair = panel(page).getByRole('textbox', { name: 'Equipamento — Exercício' });
  await pair.click();
  await page.locator('[data-combobox-option]', { hasText: 'Halteres — Supino inclinado' }).click();
  await expect(panel(page).getByTestId('item-edit-title')).toHaveText('Halteres — Supino inclinado');
  await apply(page).click();
  await expect(page.getByRole('listbox', { name: /Exercícios de D1 Push/ }).getByRole('option').first()).toContainText('Halteres — Supino inclinado');
});

test('18. rodape: status de pendencia separado do alertdialog; Remover tira o item', async ({ page }) => {
  await open(page);
  await row(page, /Barra — Supino reto/).click();
  const status = page.getByTestId('item-side-panel-pending');
  await expect(status).toHaveAttribute('role', 'status');
  await expect(status).toHaveText('');
  await commit(prescription(page).getByLabel('Séries de trabalho'), '6');
  await expect(status).toHaveText('Alterações não aplicadas');
  await expect(page.getByRole('alertdialog')).toHaveCount(0); // status nao e o alertdialog
  await row(page, /Rosca direta/).click();
  await expect(page.getByRole('alertdialog', { name: 'Alterações não aplicadas' })).toBeVisible();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Aplicar' }).click();
  await expect(row(page, /Barra — Supino reto.*6 × 8-10/)).toBeVisible();
  await expect(row(page, /Rosca direta/)).toHaveAttribute('aria-selected', 'true');
  await expect(status).toHaveText('');
  page.once('dialog', (d) => void d.accept()); // window.confirm("Remover este exercício do dia?")
  await panel(page).getByRole('button', { name: 'Remover item' }).click();
  await expect(row(page, /Rosca direta/)).toHaveCount(0);
});

test('19. somente leitura: Trocar desabilitado, secoes abertas, campos e Remover desabilitados', async ({ page }) => {
  await open(page, { role: 'personal_trainer', createdBy: 99 });
  await row(page, /Barra — Supino reto/).click();
  await expect(form(page)).toBeVisible();
  await expect(panel(page).getByRole('button', { name: 'Trocar' })).toBeDisabled();
  for (const n of ['Aquecimento e técnicas', 'Alternativas', 'Demais opções']) {
    await expect(section(page, n)).toHaveAttribute('aria-expanded', 'true');
  }
  await expect(panel(page).getByTestId('item-option')).toHaveCount(3);
  await expect(prescription(page).getByLabel('Descanso (s)')).toBeDisabled();
  await expect(panel(page).getByLabel('RPE esperado da série 1')).toBeDisabled();
  await expect(panel(page).getByRole('button', { name: 'Remover item' })).toBeDisabled();
  await expect(apply(page)).toBeDisabled();
});

test('20. percent_budget: item por grupo mostra % da meta; cardio mostra duracao; sem Trocar nem Alternativas', async ({ page }) => {
  const mock = await open(page, { volumeMode: 'percent_budget', percentItems: true, skipReady: true });
  await expect(page.getByTestId('week-overview')).toBeVisible();
  await page.getByRole('option', { name: /Peitoral/ }).first().click();
  await expect(form(page)).toBeVisible();
  await expect(panel(page).getByTestId('item-edit-title')).toHaveText('Peitoral');
  await expect(panel(page).getByRole('button', { name: 'Trocar' })).toHaveCount(0);
  await expect(panel(page).getByRole('button', { name: 'Alternativas' })).toHaveCount(0);
  await expect(prescription(page).getByLabel('% meta mín.')).toHaveValue('10');
  await expect(prescription(page).getByLabel('% meta máx.')).toHaveValue('20');
  await commit(prescription(page).getByLabel('% meta máx.'), '25');
  await apply(page).click();
  await expect(page.getByTestId('item-side-panel-pending')).toHaveText('');

  await page.getByRole('option', { name: /Cardio/ }).first().click();
  await expect(panel(page).getByTestId('item-edit-title')).toHaveText('Cardio');
  await expect(panel(page).getByTestId('item-edit-subtitle')).toHaveText(/Dia D6 · posição 1/);
  await expect(prescription(page)).toBeVisible();
  await expect(panel(page).getByRole('group', { name: 'Intensidade' })).toHaveCount(0);
  await expect(summary(page)).toContainText('30');
  // A checagem de cardio e um POST de validacao, nao grava o modelo.
  expect(mock.requests.filter((r) => WRITES(r) && !r.path.endsWith('cardio-prescription-check'))).toEqual([]);
});

test('21. cardio no modo equipamento: formulario sem Trocar nem RPE', async ({ page }) => {
  await open(page);
  await page.getByRole('option', { name: /Cardio/ }).first().click();
  await expect(panel(page).getByTestId('item-edit-title')).toHaveText('Cardio');
  await expect(prescription(page)).toBeVisible();
  await expect(panel(page).getByRole('button', { name: 'Trocar' })).toHaveCount(0);
  await expect(panel(page).getByRole('group', { name: 'Intensidade' })).toHaveCount(0);
  await expect(summary(page)).toContainText('30');
});

test('22. Semana: thumbnail 40x40 em toda linha; foto so onde ha photo_url; sem foto cai no icone', async ({ page }) => {
  await open(page);
  const rows = page.getByTestId('week-item-row');
  await expect(rows).toHaveCount(14);
  for (const t of await page.getByTestId('week-item-thumb').all()) {
    const b = (await t.boundingBox())!;
    expect([Math.round(b.width), Math.round(b.height)]).toEqual([40, 40]);
  }
  await expect(page.getByTestId('week-item-thumb')).toHaveCount(14);
  // Com foto: Barra (equipamento 10). Mesmo equipamento "Barra" sem foto nos outros ids.
  const withPhoto = rows.filter({ hasText: 'Supino reto' }).first().getByTestId('week-item-thumb');
  const img = withPhoto.getByRole('img', { name: 'Foto do equipamento Barra' });
  await expect(img).toBeVisible();
  await expect(img).toHaveAttribute('width', '40');
  await expect(img).toHaveAttribute('height', '40');
  await expect(page.getByRole('img', { name: /^Foto do equipamento/ })).toHaveCount(1);
  // Sem foto: nenhuma <img>, ha o icone (svg) dentro do quadrado de 40 px.
  const noPhoto = rows.filter({ hasText: 'Rosca direta' }).getByTestId('week-item-thumb');
  await expect(noPhoto.locator('img')).toHaveCount(0);
  await expect(noPhoto.locator('svg')).toHaveCount(1);
});

test('23. Configuracoes: a grade segue com o card antigo (Recolher/Expandir card)', async ({ page }) => {
  await open(page);
  await header(page).getByText('Configurações', { exact: true }).click();
  await page.getByRole('radiogroup', { name: 'Vista das configurações' }).getByText('Grade', { exact: true }).click();
  const collapse = page.getByRole('button', { name: 'Recolher card' });
  await expect(collapse.first()).toBeVisible();
  const n = await collapse.count();
  expect(n).toBeGreaterThan(0);
  await collapse.first().click();
  await expect(page.getByTestId('item-collapsed-summary').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Expandir card' }).first()).toBeVisible();
  await expect(panel(page)).toHaveCount(0); // o painel e so da Semana
});

// Comparar "Entre semanas" (#460): perfil de resistencia pronto da API, sem regra no front.
const cell = (page: Page, pos: number, week: number) => page.getByTestId(`compare-weeks-cell-${pos}-${week}`);
async function openWeeks(page: Page, day: string, opts?: EditorMockOptions) {
  await open(page, opts);
  await header(page).getByText('Comparar', { exact: true }).click();
  await expect(page.getByTestId('compare-mode-toggle').getByRole('radio', { name: 'Entre semanas' })).toBeChecked();
  await page.getByTestId('compare-weeks-day-select').getByRole('radio', { name: new RegExp(day) }).click();
}

test('24. Comparar Entre semanas (Pull): perfis por semana, mesmo perfil, Sem perfil, sugerido e sem variacao', async ({ page }, info) => {
  await openWeeks(page, 'D2 Pull', { pullWeeks: 3 });
  const table = page.getByTestId('compare-weeks-table');
  await expect(table).toHaveAttribute('aria-describedby', 'compare-weeks-legend');
  await expect(table.locator('thead th')).toHaveText(['Posição', 'Semana 1', 'Semana 2', 'Semana 3']);
  await expect(table.locator('tbody tr')).toHaveCount(3);

  // Posicao 1: S1 e S3 repetem a assinatura; S2 difere.
  await expect(cell(page, 1, 1)).toContainText('Barra — Remada curvada');
  await expect(cell(page, 1, 1)).toContainText('4 × 10');
  await expect(cell(page, 1, 1)).toContainText('Constante');
  await expect(cell(page, 1, 1)).toHaveAttribute('data-same-profile', '3');
  await expect(cell(page, 1, 1)).toContainText('mesmo perfil = S3');
  await expect(cell(page, 1, 2)).toContainText('Polia — Remada baixa');
  await expect(cell(page, 1, 2)).toContainText('Pico no alongamento');
  await expect(cell(page, 1, 2)).not.toHaveAttribute('data-same-profile', /.*/);
  await expect(cell(page, 1, 2)).not.toContainText('mesmo perfil');
  await expect(cell(page, 1, 3)).toContainText('Polia — Puxada frontal');
  await expect(cell(page, 1, 3)).toContainText('Constante');
  await expect(cell(page, 1, 3)).toHaveAttribute('data-same-profile', '1');
  await expect(cell(page, 1, 3)).toContainText('mesmo perfil = S1');
  await expect(page.getByTestId('compare-weeks-row-1')).not.toHaveAttribute('data-no-variation', /.*/);

  // Posicao 2: mesmo exercicio nas 3 semanas.
  const r2 = page.getByTestId('compare-weeks-row-2');
  await expect(r2).toHaveAttribute('data-no-variation', 'true');
  await expect(r2).toContainText('sem variação');
  for (const w of [1, 2, 3]) {
    await expect(cell(page, 2, w)).toContainText('Barra — Rosca direta');
    await expect(cell(page, 2, w)).toContainText('Pico no meio');
    await expect(cell(page, 2, w)).not.toHaveAttribute('data-same-profile', /.*/);
  }

  // Posicao 3: Sem perfil, sugerido e perfil confiavel.
  await expect(cell(page, 3, 1)).toContainText('Halteres — Rosca martelo');
  await expect(cell(page, 3, 1)).toContainText('Sem perfil');
  await expect(cell(page, 3, 2)).toContainText('Máquina — Rosca scott');
  await expect(cell(page, 3, 2)).toContainText('Pico no encurtamento');
  await expect(cell(page, 3, 2)).toContainText('sugerido');
  await expect(cell(page, 3, 3)).toContainText('Pico no meio');
  await expect(cell(page, 3, 3)).not.toContainText('sugerido');
  await expect(page.getByTestId('compare-weeks-row-3')).not.toHaveAttribute('data-no-variation', /.*/);

  await expect(page.getByTestId('compare-weeks-legend')).toBeVisible();
  if (info.project.name === 'chromium-1440') await page.screenshot({ path: `${SHOTS}/comparar-semanas-pull.png` });
});

test('25. Comparar Entre semanas: item nao resolvido mostra o texto da Semana, sem perfil', async ({ page }) => {
  await openWeeks(page, 'D5 Lower', { unsetItem: true });
  await expect(page.getByTestId('compare-weeks-table').locator('tbody tr')).toHaveCount(4);
  for (const w of [1, 2, 3]) {
    await expect(cell(page, 4, w)).toContainText('Exercício não escolhido');
    await expect(cell(page, 4, w)).not.toContainText('Sem perfil');
    await expect(cell(page, 4, w)).not.toContainText('sugerido');
  }
  // Exercicio sem perfil cadastrado (Stiff) segue com "Sem perfil".
  await expect(cell(page, 2, 1)).toContainText('Barra — Stiff');
  await expect(cell(page, 2, 1)).toContainText('Sem perfil');
});

test('26. Comparar Entre semanas: tabela rolavel na horizontal com 6 semanas', async ({ page }) => {
  await openWeeks(page, 'D2 Pull', { pullWeeks: 6 });
  const table = page.getByTestId('compare-weeks-table');
  await expect(table.locator('thead th')).toHaveCount(7);
  const scroll = await table.evaluate((el) => {
    let n: HTMLElement | null = el.parentElement;
    while (n && !['auto', 'scroll'].includes(getComputedStyle(n).overflowX)) n = n.parentElement;
    return n ? { sw: n.scrollWidth, cw: n.clientWidth, overflowX: getComputedStyle(n).overflowX } : null;
  });
  expect(scroll).not.toBeNull();
  expect(scroll!.sw).toBeGreaterThan(scroll!.cw);
  expect(['auto', 'scroll']).toContain(scroll!.overflowX);
  // Rolar ate o fim revela a Semana 6; a coluna Posicao segue visivel (sticky).
  await table.locator('thead th').last().scrollIntoViewIfNeeded();
  await expect(table.locator('thead th').last()).toBeInViewport();
  await expect(table.locator('thead th').first()).toBeInViewport();
});

test('27. Comparar: alternar Entre semanas -> Entre dias mantem o Comparar antigo e volta', async ({ page }) => {
  await open(page);
  await header(page).getByText('Comparar', { exact: true }).click();
  const toggle = page.getByTestId('compare-mode-toggle');
  await expect(toggle.getByRole('radio', { name: 'Entre semanas' })).toBeChecked();
  await expect(page.getByTestId('compare-weeks')).toBeVisible();
  await expect(page.getByTestId('compare-days').getByRole('checkbox')).toHaveCount(0);
  await toggle.getByText('Entre dias', { exact: true }).click();
  await expect(page.getByTestId('compare-weeks-table')).toHaveCount(0);
  await expect(page.getByTestId('compare-days').getByRole('checkbox')).toHaveCount(7);
  await expect(view(page, 'Por movimento')).toBeVisible();
  await expect(view(page, 'Por músculo')).toBeVisible();
  await toggle.getByText('Entre semanas', { exact: true }).click();
  await expect(page.getByTestId('compare-weeks-table')).toBeVisible();
});
