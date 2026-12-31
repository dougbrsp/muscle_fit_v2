// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { diaryKeys } from '@/lib/nutrition-api';
import type { BalanceRow, Meal, MealShareRow, MealTargetShareData, NutritionDay } from '@/lib/nutrition-types';
import { theme } from '@/theme';
import { MealEditor } from './MealEditor';
import { MealTargetShare } from './MealTargetShare';

const previewMeal = vi.hoisted(() => vi.fn());
const fetchNutritionDay = vi.hoisted(() => vi.fn());
vi.mock('@/lib/nutrition-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/nutrition-api')>()),
  previewMeal,
  fetchNutritionDay,
  fetchLastMealTime: vi.fn().mockResolvedValue({ time: null }),
}));
vi.mock('./FavoriteShortcuts', () => ({ FavoriteShortcuts: () => null }));
vi.mock('./FoodSearch', async () => {
  const { createElement: h } = await import('react');
  return {
    FoodSearch: ({ onSelect, onQuickEntry }: { onSelect: (item: unknown) => void; onQuickEntry: () => void }) =>
      h(
        'div',
        { 'data-testid': 'busca' },
        h('button', { type: 'button', onClick: () => onSelect({ id: 7, name: 'Aveia', basis: 'g', default_portion: { quantity: 30, unit: 'g' } }) }, 'Escolher Aveia'),
        h('button', { type: 'button', onClick: onQuickEntry }, 'Rápido'),
      ),
  };
});

// O esquema de cor do Mantine lê `matchMedia`, que o jsdom não tem.
window.matchMedia ||= ((query: string) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent: () => false,
})) as unknown as typeof window.matchMedia;

const linha = (extra: Partial<MealShareRow> = {}): MealShareRow => ({
  field: 'energy_kcal',
  target: 2400,
  before: 600,
  meal: 300,
  after: 900,
  meal_share: 0.125,
  after_share: 0.375,
  remaining: 1500,
  excess: 0,
  before_complete: true,
  meal_complete: true,
  ...extra,
});
const dados = (...rows: MealShareRow[]): MealTargetShareData => ({ rows, limitations: [] });

function html(share: MealTargetShareData | null | undefined) {
  const el = document.createElement('div');
  el.innerHTML = renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(MealTargetShare, { share })));
  el.querySelectorAll('style').forEach((s) => s.remove());
  return el;
}
const barra = (el: Element, qual: string) => (el.querySelector(`[data-bar="${qual}"]`) as HTMLElement).style.width;
const marca = (el: Element) => el.querySelector<HTMLElement>('[data-testid="medidor-marca-meta"]');
const rotulo = (el: Element) => el.querySelector('[role="img"]')!.getAttribute('aria-label');

describe('MealTargetShare', () => {
  it('dentro da meta: fração, textos, larguras sobre a meta e aria-label', () => {
    const el = html(dados(linha()));
    expect(el.textContent).toContain('Meta do dia com esta refeição');
    expect(el.textContent).toContain('Já consumido no dia');
    expect(el.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('13%');
    expect(el.textContent).toContain('Esta refeição: 300 kcal');
    expect(el.textContent).toContain('Faltam 1.500 kcal');
    expect(el.textContent).not.toContain('acima da meta');
    expect(barra(el, 'before')).toBe('25%');
    expect(barra(el, 'meal')).toBe('12.5%');
    expect(marca(el)).toBeNull();
    expect(rotulo(el)).toBe(
      'Valor energético: já consumido no dia 600 kcal, esta refeição 300 kcal (13% da meta), meta 2.400 kcal, faltam 1.500 kcal',
    );
  });

  it('acima da meta: escala passa a ser o total, com a marca no ponto da meta', () => {
    const el = html(dados(linha({ target: 1000, before: 800, meal: 450, after: 1250, meal_share: 0.45, remaining: 0, excess: 250 })));
    expect(barra(el, 'before')).toBe('64%');
    expect(barra(el, 'meal')).toBe('36%');
    expect(marca(el)!.style.left).toBe('80%');
    expect(el.textContent).toContain('250 kcal acima da meta');
    expect(el.textContent).not.toContain('Faltam');
    expect(rotulo(el)).toContain('250 kcal acima da meta');
  });

  it('incompleto: valores mínimos com ≥ e "faltam até"', () => {
    const el = html(dados(linha({ before_complete: false })));
    expect(el.textContent).toContain('Faltam até 1.500 kcal');
    expect(rotulo(el)).toContain('já consumido no dia ≥ 600 kcal');
    expect(el.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('13%'); // a refeição é completa
    const refeicao = html(dados(linha({ meal_complete: false, remaining: 0, excess: 100 })));
    expect(refeicao.textContent).toContain('Esta refeição: ≥ 300 kcal');
    expect(refeicao.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('≥ 13%');
    expect(rotulo(refeicao)).toContain('(≥ 13% da meta)');
    expect(refeicao.textContent).toContain('≥ 100 kcal acima da meta');
  });

  it('meta nula ou zero: sem fração e sem largura inválida', () => {
    const nula = html(dados(linha({ target: null, meal_share: null, after_share: null, remaining: null, excess: null })));
    expect(nula.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('—');
    expect(barra(nula, 'meal')).toBe('0%');
    expect(nula.textContent).not.toContain('Faltam');
    expect(rotulo(nula)).toContain('sem meta');
    const zero = html(dados(linha({ target: 0, before: 0, meal: 0, after: 0, meal_share: null, remaining: 0, excess: 0 })));
    expect(zero.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('—');
    expect(barra(zero, 'meal')).toBe('0%');
    expect(zero.innerHTML).not.toContain('NaN');
  });

  it('diferença que arredonda para zero vira "Meta atingida"', () => {
    for (const extra of [{ remaining: 0.3, excess: 0 }, { remaining: 0, excess: 0.4 }, { remaining: 0, excess: 0 }]) {
      const el = html(dados(linha(extra)));
      expect(el.textContent).toContain('Meta atingida');
      expect(el.textContent).not.toMatch(/Faltam|acima da meta/);
      expect(rotulo(el)).toContain('meta atingida');
    }
  });

  it('sem meta: só a linha da limitação; null ou ausente: nada', () => {
    const semMeta = html({ rows: [], limitations: [{ code: 'x', label: 'Dia sem meta.' }] });
    expect(semMeta.textContent).toBe('Dia sem meta.');
    expect(html(null).querySelector('[data-testid="meal-target-share"]')).toBeNull();
    expect(html(undefined).querySelector('[data-testid="meal-target-share"]')).toBeNull();
  });
});

describe('MealTargetShare no editor', () => {
  let root: Root | null = null;

  beforeAll(() => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    class RO {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    (globalThis as { ResizeObserver?: unknown }).ResizeObserver ||= RO;
  });

  afterEach(async () => {
    await act(async () => root?.unmount());
    root = null;
    document.body.innerHTML = '';
    previewMeal.mockReset();
    expect(fetchNutritionDay).not.toHaveBeenCalled(); // o editor só lê o cache
  });

  const passar = (ms: number) => act(async () => new Promise<void>((r) => setTimeout(r, ms)));
  /** Um `act` por volta: o React só aplica o que o atraso da prévia agendou quando o `act` termina. */
  const aguardar = async (cond: () => unknown) => {
    for (let i = 0; i < 160 && !cond(); i += 1) await passar(25);
    expect(cond()).toBeTruthy();
  };

  const bal = (field: string, extra: Partial<BalanceRow> = {}): BalanceRow => ({
    field,
    target: 2400,
    intake: 600,
    intake_complete: true,
    remaining: 1800,
    share: 0.25,
    within_target: 600,
    to_consume: 1800,
    excess: 0,
    ...extra,
  });
  const doDia = (rows = [bal('energy_kcal'), bal('fiber_g')], extra: Record<string, unknown> = {}) =>
    ({ totals: {}, balance: { rows, limitations: [] }, ...extra }) as unknown as NutritionDay;

  type Opcoes = { dia?: NutritionDay; buscando?: boolean; meal?: Meal; client?: QueryClient };

  // `staleTime` global de 60 s, como no app: a prévia precisa ignorá-lo.
  const novoCliente = () => new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 60_000 } } });
  const resposta = (share: MealTargetShareData | null) => ({ items: [], totals: { nutrients: {}, incomplete_fields: [], limitations: [] }, target_share: share });
  const barras = (host: Element) => host.querySelector<HTMLElement>('[data-testid="medidor-barras"]')!.style.opacity;
  const trocarDia = (host: Element, data: string) =>
    act(async () => {
      const campo = host.querySelector<HTMLInputElement>('input[type="date"]')!;
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(campo, data);
      campo.dispatchEvent(new Event('input', { bubbles: true }));
    });
  async function montar({ dia, buscando, meal, client = novoCliente() }: Opcoes = {}) {
    const host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    const queryKey = diaryKeys.day('2026-12-30');
    if (dia) client.setQueryData(queryKey, dia);
    // A busca é a da tela do Diário (outro observador), nunca a do editor.
    if (buscando) void client.prefetchQuery({ queryKey, queryFn: () => new Promise<never>(() => undefined) });
    await act(async () => {
      root!.render(
        createElement(
          QueryClientProvider,
          { client },
          createElement(
            MantineProvider,
            { env: 'test' },
            createElement(MealEditor, { date: '2026-12-30', meal: meal ?? null, onSaved: vi.fn(), onCancel: vi.fn() }),
          ),
        ),
      );
    });
    return host;
  }
  const clicar = async (host: Element, texto: string) => {
    await act(async () => {
      Array.from(host.querySelectorAll('button'))
        .find((b) => b.textContent === texto)!
        .click();
    });
  };
  const remover = (host: Element) => act(async () => (host.querySelector('[aria-label^="Remover"]') as HTMLElement).click());
  const bloco = (host: Element) => host.querySelector<HTMLElement>('[data-testid="meal-target-share"]');
  const titulo = (host: Element) => host.querySelector('[data-testid="medidores-titulo"]')?.textContent;
  const antesDe = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

  it('abre abaixo dos itens com o dia; a prévia entra; remover tudo volta ao dia', async () => {
    let responder!: (valor: unknown) => void;
    previewMeal.mockImplementation(() => new Promise((resolve) => (responder = resolve)));
    const host = await montar({ dia: doDia() });

    const vazio = () => {
      expect(titulo(host)).toBe('Meta do dia');
      expect(bloco(host)!.getAttribute('aria-busy')).toBe('false');
      expect(bloco(host)!.textContent).toContain('Consumido: 600 kcal');
      expect(bloco(host)!.textContent).toContain('Faltam 1.800 kcal');
      expect(host.querySelectorAll('[role="img"]')).toHaveLength(1); // sem a fibra
      expect(bloco(host)!.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('25%');
      expect(barra(host, 'before')).toBe('25%');
      expect(barra(host, 'meal')).toBe('0%');
      expect(rotulo(host)).toBe('Valor energético: consumido no dia 600 kcal (25% da meta), meta 2.400 kcal, faltam 1.800 kcal');
    };
    vazio();
    const anotacao = host.querySelector('textarea')!;
    const botoes = Array.from(host.querySelectorAll('button')).filter((b) => /^(Cancelar|Salvar)/.test(b.textContent ?? ''));
    expect(botoes.length).toBeGreaterThan(0);
    const posicao = () => {
      expect(antesDe(host.querySelector('[data-testid="busca"]')!, bloco(host)!)).toBe(true);
      expect(antesDe(bloco(host)!, anotacao)).toBe(true);
      botoes.forEach((b) => expect(antesDe(bloco(host)!, b)).toBe(true));
    };
    posicao();

    await clicar(host, 'Escolher Aveia');
    vazio(); // até a primeira prévia chegar
    posicao();
    expect(antesDe(host.querySelector('[aria-label^="Remover"]')!, bloco(host)!)).toBe(true); // depois do último item
    await aguardar(() => previewMeal.mock.calls.length === 1);
    await act(async () => responder({ items: [], totals: { nutrients: {}, incomplete_fields: [], limitations: [] }, target_share: dados(linha()) }));
    await aguardar(() => titulo(host) === 'Meta do dia com esta refeição');
    expect(bloco(host)!.textContent).toContain('Esta refeição: 300 kcal');
    expect(bloco(host)!.textContent).toContain('Faltam 1.500 kcal');

    await clicar(host, 'Rápido'); // item sem alimento nem macros: não há o que calcular
    await passar(600);
    expect(bloco(host)!.textContent).toContain('Faltam 1.500 kcal');
    expect(barras(host)).toBe('0.7');
    expect(bloco(host)!.style.opacity).toBe(''); // o texto não esmaece

    await remover(host);
    await remover(host);
    vazio();
    expect(barras(host)).toBe('');

    await clicar(host, 'Rápido'); // o placeholder ainda é o dos itens removidos
    await passar(600);
    vazio();
  }, 20_000);

  it('dia sem refeição: fração e completude vêm do motor', async () => {
    const nada = { intake: null, intake_complete: false, share: null, to_consume: 2400, consumed_share: 0, consumed_complete: true };
    const host = await montar({ dia: doDia([bal('energy_kcal', nada)], { totals: null }) });
    expect(bloco(host)!.textContent).toContain('Consumido: 0 kcal');
    expect(bloco(host)!.textContent).toContain('Faltam 2.400 kcal');
    expect(bloco(host)!.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('0%');
    expect(rotulo(host)).toContain('consumido no dia 0 kcal (0% da meta)');
  });

  it('API anterior (sem consumed_*): usa share e intake_complete, com ≥ no destaque', async () => {
    const host = await montar({ dia: doDia([bal('energy_kcal', { intake_complete: false })]) });
    expect(bloco(host)!.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('≥ 25%');
    expect(rotulo(host)).toContain('consumido no dia ≥ 600 kcal (≥ 25% da meta)');
  });

  it('dia com consumo incompleto: a fração segue o motor (nula)', async () => {
    const parcial = { intake_complete: false, share: null };
    const host = await montar({ dia: doDia([bal('energy_kcal', parcial)]) });
    expect(bloco(host)!.textContent).toContain('Consumido: ≥ 600 kcal');
    expect(bloco(host)!.querySelector('[data-testid="medidor-fracao"]')!.textContent).toBe('—');
  });

  it('dia sem meta: só o aviso da meta', async () => {
    const limitations = [
      { code: 'no_day_target', label: 'Dia sem meta.' },
      { code: 'no_intake_logged', label: 'Nada registrado.' },
    ];
    const host = await montar({ dia: doDia([], { balance: { rows: [bal('energy_kcal', { target: null })], limitations } }) });
    expect(bloco(host)!.textContent).toBe('Dia sem meta.');
  });

  it('sem cache e sem busca: nada; com o primeiro alimento, reserva a altura', async () => {
    previewMeal.mockImplementation(() => new Promise(() => undefined));
    const host = await montar();
    expect(bloco(host)).toBeNull();
    await clicar(host, 'Escolher Aveia');
    expect(bloco(host)!.style.visibility).toBe('hidden');
  });

  it('dia sendo buscado pela tela: reserva a altura', async () => {
    const host = await montar({ buscando: true });
    expect(bloco(host)!.style.visibility).toBe('hidden');
  });

  it('trocar o "Dia" usa o dia escolhido, se estiver em cache', async () => {
    const host = await montar({ dia: doDia() });
    await trocarDia(host, '2026-12-29');
    expect(bloco(host)).toBeNull();
    await trocarDia(host, '2026-12-30');
    expect(bloco(host)!.textContent).toContain('Consumido: 600 kcal');
  });

  it('dia invalidado sem busca (não é o da tela): o cache não vale', async () => {
    const client = novoCliente();
    client.setQueryData(diaryKeys.day('2026-12-29'), doDia());
    await client.invalidateQueries({ queryKey: diaryKeys.all });
    const host = await montar({ client });
    await trocarDia(host, '2026-12-29');
    expect(bloco(host)).toBeNull();
  });

  it('dia da tela invalidado e sendo refeito: reserva a altura até chegar', async () => {
    const client = novoCliente();
    client.setQueryData(diaryKeys.day('2026-12-30'), doDia());
    await client.invalidateQueries({ queryKey: diaryKeys.all });
    let chegar!: (dia: NutritionDay) => void;
    void client.fetchQuery({ queryKey: diaryKeys.day('2026-12-30'), queryFn: () => new Promise<NutritionDay>((r) => (chegar = r)) });
    const host = await montar({ client });
    expect(bloco(host)!.style.visibility).toBe('hidden');
    await act(async () => chegar(doDia([bal('energy_kcal', { intake: 1200 })])));
    await aguardar(() => bloco(host)!.textContent?.includes('Consumido: 1.200 kcal'));
  });

  it('a prévia não fica em cache e é refeita quando o diário é invalidado', async () => {
    previewMeal.mockResolvedValue(resposta(dados(linha())));
    const client = novoCliente();
    const abrir = async () => {
      const host = await montar({ client });
      await clicar(host, 'Escolher Aveia');
      await aguardar(() => titulo(host) === 'Meta do dia com esta refeição');
    };
    await abrir();
    expect(previewMeal).toHaveBeenCalledTimes(1);
    await act(async () => root!.unmount());
    document.body.innerHTML = '';
    await abrir();
    expect(previewMeal).toHaveBeenCalledTimes(2);
    expect(previewMeal.mock.calls[1]).toEqual(previewMeal.mock.calls[0]);
    await act(async () => client.invalidateQueries({ queryKey: diaryKeys.all }));
    expect(previewMeal).toHaveBeenCalledTimes(3);
  }, 20_000);

  it('trocar o "Dia" com itens: barras esmaecem na hora e a prévia do novo dia entra', async () => {
    previewMeal.mockResolvedValueOnce(resposta(dados(linha())));
    previewMeal.mockResolvedValueOnce(resposta(dados(linha({ meal: 500 }))));
    const host = await montar();
    await clicar(host, 'Escolher Aveia');
    await aguardar(() => titulo(host) === 'Meta do dia com esta refeição');
    expect(barras(host)).toBe('');
    await trocarDia(host, '2026-12-29');
    expect(barras(host)).toBe('0.7');
    await aguardar(() => bloco(host)!.textContent?.includes('Esta refeição: 500 kcal'));
    expect(previewMeal.mock.calls[1][0].local_date).toBe('2026-12-29');
    expect(barras(host)).toBe('');
  }, 20_000);

  it.each([
    ['erro da prévia', () => Promise.reject(new Error('falhou'))],
    ['target_share nulo (falha só no cálculo)', () => Promise.resolve(resposta(null))],
  ])('%s sem o dia: a reserva é liberada e o bloco some', async (_, desfecho) => {
    let soltar!: () => void;
    previewMeal.mockImplementation(() => new Promise<void>((r) => (soltar = r)).then(desfecho));
    const host = await montar();
    await clicar(host, 'Escolher Aveia');
    expect(bloco(host)!.style.visibility).toBe('hidden');
    await aguardar(() => previewMeal.mock.calls.length === 1);
    await act(async () => soltar());
    await aguardar(() => bloco(host) === null);
  }, 20_000);

  it('invalidação com o editor aberto, sem busca: o valor vencido sai', async () => {
    const client = novoCliente();
    client.setQueryData(diaryKeys.day('2026-12-29'), doDia());
    const host = await montar({ client });
    await trocarDia(host, '2026-12-29');
    expect(bloco(host)).not.toBeNull();
    await act(async () => client.invalidateQueries({ queryKey: diaryKeys.all }));
    await passar(50);
    expect(bloco(host)).toBeNull();
  });

  it('em edição nunca usa o dia: reserva até a prévia e some sem itens', async () => {
    let responder!: (valor: unknown) => void;
    previewMeal.mockImplementation(() => new Promise((resolve) => (responder = resolve)));
    const meal = {
      id: 5,
      local_date: '2026-12-30',
      meal_slot: 'lunch',
      eaten_at: null,
      notes: null,
      items: [{ id: 1, food_id: 7, label: 'Aveia', quantity: 30, unit: 'g', basis: 'g', portion_id: null, nutrients: {}, limitations: [] }],
    } as unknown as Meal;
    const host = await montar({ dia: doDia(), meal });
    expect(bloco(host)!.style.visibility).toBe('hidden');
    await act(async () => responder({ items: [], totals: { nutrients: {}, incomplete_fields: [], limitations: [] }, target_share: dados(linha()) }));
    await aguardar(() => bloco(host)!.textContent?.includes('Esta refeição: 300 kcal'));
    await remover(host);
    expect(bloco(host)).toBeNull();
  }, 20_000);
});
