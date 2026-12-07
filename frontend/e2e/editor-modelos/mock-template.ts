import type { Page, Route } from '@playwright/test';
import { MOCK_API_ORIGIN, installMockApi } from '../desktop-baseline/mock-api';
import { installSession } from '../mobile-layout/telas-fixtures';

/** Modelo realista do editor desktop (#460). Valores arbitrarios e deterministicos; a API e 100% mock. */
export const TEMPLATE_ID = 7;

export const GROUPS = [
  { id: 1, name: 'Peitoral' },
  { id: 2, name: 'Costas' },
  { id: 3, name: 'Ombros' },
  { id: 4, name: 'Bíceps' },
  { id: 5, name: 'Tríceps' },
  { id: 6, name: 'Quadríceps' },
  { id: 7, name: 'Posterior de coxa' },
  { id: 8, name: 'Glúteos' },
];
const groupName = (id: number) => GROUPS.find((g) => g.id === id)!.name;

// [grupo, equipment_id, exercise_id (mapping_id), nome do exercicio, nome do equipamento]
const LONG = 'Desenvolvimento militar sentado com halteres e pegada neutra variação ampliada';
export const EXERCISES: [number, number, number, string, string][] = [
  [1, 10, 100, 'Supino reto', 'Barra'],
  [1, 11, 101, 'Supino reto', 'Halteres'],
  [1, 12, 102, 'Crucifixo', 'Máquina'],
  [3, 13, 103, LONG, 'Halteres'],
  [5, 14, 104, 'Tríceps testa', 'Barra W'],
  [2, 15, 105, 'Remada curvada', 'Barra'],
  [4, 16, 106, 'Rosca direta', 'Barra'],
  [6, 17, 107, 'Agachamento livre', 'Barra'],
  [7, 18, 108, 'Mesa flexora', 'Máquina'],
  [1, 19, 109, 'Supino inclinado', 'Halteres'],
  [2, 20, 110, 'Remada baixa', 'Polia'],
  [3, 21, 111, 'Elevação lateral', 'Halteres'],
  [6, 22, 112, 'Leg press 45', 'Máquina'],
  [7, 23, 113, 'Stiff', 'Barra'],
  [8, 24, 114, 'Elevação pélvica', 'Barra'],
  [2, 25, 115, 'Puxada frontal', 'Polia'],
  [4, 26, 116, 'Rosca martelo', 'Halteres'],
  [4, 27, 117, 'Rosca scott', 'Máquina'],
];

// Movimento (rotulo canonico) pronto (dono: backend) por exercise_id; 114 fica sem classificacao (null).
export const MOVEMENT: Record<number, string | null> = {
  100: 'Empurrar horizontal', 101: 'Empurrar horizontal', 102: 'Adução horizontal', 103: 'Empurrar vertical',
  104: 'Extensão de cotovelo', 105: 'Puxar horizontal', 106: 'Flexão de cotovelo', 107: 'Agachar', 108: 'Flexão de joelho',
  109: 'Empurrar horizontal', 110: 'Puxar horizontal', 111: 'Elevação de ombro', 112: 'Agachar', 113: 'Dobradiça de quadril', 114: null, 115: 'Puxar vertical', 116: 'Flexão de cotovelo', 117: 'Flexão de cotovelo',
};

// Perfil de resistencia pronto (dono: backend) por exercise_id: [assinatura, rotulo, confiavel]. Ausente = sem perfil.
export const RESISTANCE: Record<number, [string, string, boolean]> = {
  105: ['sig-a', 'Constante', true], 110: ['sig-b', 'Pico no alongamento', true], 115: ['sig-a', 'Constante', true],
  106: ['sig-c', 'Pico no meio', true], 117: ['sig-d', 'Pico no encurtamento', false],
};

const BLANK_ITEM = {
  slot_id: 0, mapping_id: null, equipment_id: null, sets_count: null, reps_target: null, rpe_target: null,
  prioritize: false, cardio_duration_minutes: null, priority_min_pct: null, priority_max_pct: null,
  advanced_technique: null, advanced_technique_applications: null, advanced_technique_duration_seconds: null,
  warmup_sets_count: null, warmup_reps: null, warmup_rest_seconds: null, feeler_set_sets_count: null,
  feeler_set_reps: null, feeler_set_rest_seconds: null, peak_contraction_seconds: null, rest_seconds: null,
  muscle_group_id: null, alternatives: [] as { mapping_id: number; equipment_id: number }[],
};
let itemId = 1000;
function eq(order: number, mapping: number, sets: number, reps: string, alts: number[] = []) {
  const [g, e, m] = EXERCISES.find((x) => x[2] === mapping)!;
  return {
    ...BLANK_ITEM, id: ++itemId, item_order: order, item_kind: 'equipment', muscle_group_id: g, mapping_id: m,
    equipment_id: e, sets_count: sets, reps_target: reps, rest_seconds: 90,
    alternatives: alts.map((a) => ({ mapping_id: a, equipment_id: EXERCISES.find((x) => x[2] === a)![1] })),
  };
}
const slot = (sequence: number, name: string, items: unknown[], slot_type = 'normal') => ({
  id: 500 + sequence, template_id: TEMPLATE_ID, sequence, name, weekday: null, slot_type,
  priority_min_pct: null, priority_max_pct: null, items,
});

export function buildSlots(unsetItem = false, pullWeeks = 0) {
  itemId = 1000;
  return [
    slot(1, 'Push', [eq(1, 100, 4, '8-10', [101, 102]), eq(2, 103, 3, '10'), eq(3, 104, 3, '12')]),
    slot(2, 'Pull', pullWeeks
      ? [eq(1, 105, 4, '10', [110, 115]), eq(2, 106, 3, '12'), eq(3, 116, 3, '12', pullWeeks === 6 ? [117, 106, 116, 117, 106] : [117, 106])]
      : [eq(1, 105, 4, '10'), eq(2, 106, 3, '12')]),
    slot(3, 'Legs', [eq(1, 107, 4, '8'), eq(2, 108, 3, '12')]),
    slot(4, 'Upper', [eq(1, 109, 3, '10'), eq(2, 110, 3, '12'), eq(3, 111, 3, '15')]),
    slot(5, 'Lower', [eq(1, 112, 4, '12'), eq(2, 113, 3, '10'), eq(3, 114, 3, '10'),
      ...(unsetItem ? [{ ...BLANK_ITEM, id: ++itemId, item_order: 4, item_kind: 'equipment' }] : [])]),
    slot(6, 'Cardio Z2', [{ ...BLANK_ITEM, id: ++itemId, item_order: 1, item_kind: 'cardio', cardio_duration_minutes: 30 }]),
    slot(7, 'Dia livre com nome muito longo para testar a quebra de linha no cabeçalho do dia', []),
  ];
}

// Foto so do equipamento 10 (Barra, Supino reto); os demais ficam sem foto.
export const PHOTO_URL = 'data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2240%22 height=%2240%22><rect width=%2240%22 height=%2240%22 fill=%22%23c60%22/></svg>';
export const PHOTO_EQUIPMENT_ID = 10;

export const SIMPLE_NAME = 'Modelo PPL Upper Lower com nome bem longo para testar quebra de linha no cabeçalho fixo';

// percent_budget realista: itens por grupo muscular (sem equipamento) com faixa % da meta; cardio fica como esta.
function percentSlots() {
  return buildSlots().map((sl) => ({
    ...sl,
    items: sl.items.map((it) => ((it as { item_kind: string }).item_kind === 'cardio' ? it : {
      ...(it as object), item_kind: 'muscle_group', mapping_id: null, equipment_id: null, alternatives: [], priority_min_pct: 10, priority_max_pct: 20,
    })),
  }));
}

function detail(createdBy: number, volumeMode = 'equipment_series', percentItems = false, unsetItem = false, pullWeeks = 0) {
  return {
    id: TEMPLATE_ID, name: SIMPLE_NAME, description: 'Modelo de teste', template_type: 'custom',
    training_type_id: null, volume_mode: volumeMode, volume_counting_mode: 'primary_only',
    training_goal: 'hypertrophy', is_active: true, created_by_user_id: createdBy, visibility: 'publico',
    created_at: '2026-10-01T12:00:00Z', updated_at: '2026-10-10T12:00:00Z', grid_rows: 2, grid_cols: 4,
    slots: percentItems ? percentSlots() : buildSlots(unsetItem, pullWeeks), assignments: [], volume_coverage_warnings: [], safety_warnings: [],
    current_version: { id: 31, number: 3, effective_from: '2026-10-10T12:00:00Z', is_current: true },
    has_draft: true, draft_updated_at: '2026-10-12T12:00:00Z',
  };
}

// groups[].sessions[].direct_sets: Push x Upper (Peitoral e Ombros nos dois) e Legs x Lower.
// [grupo, {slot_sequence: series}]
export const VOLUME: [number, Record<number, number>][] = [
  [1, { 1: 4, 4: 3 }],
  [2, { 2: 4, 4: 3 }],
  [3, { 1: 3, 4: 3 }],
  [4, { 2: 3 }],
  [5, { 1: 3 }],
  [6, { 3: 4, 5: 4 }],
  [7, { 3: 3, 5: 3 }],
  [8, { 5: 3 }],
];
const SLOT_NAMES: Record<number, string> = { 1: 'Push', 2: 'Pull', 3: 'Legs', 4: 'Upper', 5: 'Lower' };
const axis = { status: 'WITHIN_RANGE', reason: null, severity: null, value_per_session: 3, value_weekly: 6, range_min: 2, range_max: 8, range_source: null, range_evidence: null };
function volumeResponse() {
  return {
    metric: 'methodology_volume', metric_version: 'e2e', volume_mode: 'equipment_series',
    intent: { kind: 'standard', target_group_ids: [] }, cycle_days: 7, training_sessions: 5, weekly_factor: 1,
    frequency_is_normalized: false, window_days: 7, window_start_sequence: 1, counting_mode: 'primary_only',
    data_quality: { items_without_primary_contribution: 0, items_without_canonical: 0, items_without_mapping: 0, items_without_sets_count: 0, groups_with_unknown_parent: 0 },
    item_shares: [],
    groups: VOLUME.map(([id, per]) => ({
      muscle_group_id: id, muscle_group_name: groupName(id), volume_class_id: null, volume_class_name: null,
      member_group_ids: [id], frequency_raw: Object.keys(per).length, weekly_frequency: Object.keys(per).length,
      frequency_is_normalized: false, frequency_bucket: null,
      direct_sets_cycle_total: Object.values(per).reduce((a, b) => a + b, 0), direct_exercises_cycle_total: 2,
      direct_sets_per_session: 3, direct_exercises_per_session: 1, direct_exercises_axis: axis, direct_sets_axis: axis,
      weekly_sets_axis: axis, status: 'WITHIN_RANGE', severity: null, status_conflict: false, status_reason: null,
      is_intent_target: false,
      sessions: Object.entries(per).map(([seq, n]) => ({ slot_sequence: Number(seq), slot_name: SLOT_NAMES[Number(seq)], direct_sets: n, direct_exercises: 1 })),
    })),
  };
}

export type EditorMockOptions = { role?: 'admin' | 'personal_trainer'; createdBy?: number; volumeMode?: 'equipment_series' | 'percent_budget'; percentItems?: boolean; unsetItem?: boolean; pullWeeks?: 3 | 6 };
export type Recorded = { method: string; path: string; body: unknown };

/** Instala API mock + sessao. `requests` guarda toda escrita (PUT/POST/DELETE) para os asserts. */
export async function installEditorMock(page: Page, opts: EditorMockOptions = {}) {
  const role = opts.role ?? 'admin';
  const requests: Recorded[] = [];
  const base = await installMockApi(page);
  await installSession(page, role);
  const json = (body: unknown) => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  await page.route(`${MOCK_API_ORIGIN}/**`, async (route: Route) => {
    const req = route.request();
    if (req.method() === 'OPTIONS') return route.fallback();
    const url = new URL(req.url());
    const p = url.pathname;
    const m = req.method();
    const cors = { 'access-control-allow-origin': req.headers()['origin'] ?? '*', 'access-control-allow-credentials': 'true', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
    const ok = (body: unknown) => route.fulfill({ ...json(body), headers: cors });
    if (m !== 'GET') {
      let body: unknown = null;
      try { body = req.postDataJSON(); } catch { body = req.postData(); }
      requests.push({ method: m, path: p, body });
    }
    const t = `/workout-plan-templates/${TEMPLATE_ID}`;
    // Admin e dono: escreve. Gestor `personal_trainer` com `createdBy` alheio: somente leitura.
    if (m === 'GET' && p === t) return ok(detail(opts.createdBy ?? 1, opts.volumeMode, opts.percentItems, opts.unsetItem, opts.pullWeeks));
    if (m === 'GET' && p === `${t}/draft`) {
      const d = detail(opts.createdBy ?? 1, opts.volumeMode, opts.percentItems, opts.unsetItem, opts.pullWeeks);
      return ok({ template_id: TEMPLATE_ID, payload: d, updated_at: '2026-10-12T12:00:00Z', updated_by: { id: 1, name: 'Ana Teste' } });
    }
    if (m === 'PUT' && p === `${t}/draft`) return ok({ template_id: TEMPLATE_ID, payload: {}, updated_at: '2026-10-14T15:00:00Z', updated_by: { id: 1, name: 'Ana Teste' } });
    if (m === 'GET' && p === `${t}/versions`) return ok({ items: [] });
    if (m === 'GET' && p === '/muscle-groups') return ok({ items: GROUPS });
    if (m === 'GET' && p === '/training-types') return ok({ items: [] });
    if (m === 'GET' && p === '/advanced-techniques') return ok({ items: [] });
    if (m === 'GET' && p === '/training-goals') {
      const defaults = { training_goal: 'hypertrophy', reps_target: '8-12', rpe_target: '8', min_rest_seconds: 60, max_rest_seconds: 120, rest_seconds: 90, sets_count: 3, rest_seconds_sanity_min: 15, rest_seconds_sanity_max: 600 };
      return ok({ default: 'hypertrophy', items: [{ value: 'hypertrophy', label: 'Hipertrofia', is_default: true, defaults, rest_follows_generation_interval: false, target_rpe: 8, rpe_ceiling: null, disallowed_techniques: [] }] });
    }
    if (m === 'GET' && p === '/equipment-exercises') {
      const g = url.searchParams.get('primary_group');
      return ok({ items: EXERCISES.filter((x) => groupName(x[0]) === g).map(([gid, e, ex, name, eqn]) => ({
        id: ex, equipment_id: e, equipment_name: eqn, has_photo: e === PHOTO_EQUIPMENT_ID, photo_url: e === PHOTO_EQUIPMENT_ID ? PHOTO_URL : null, exercise_id: ex,
        exercise_name: name, exercise_movement: MOVEMENT[ex] ?? null,
        resistance_signature: RESISTANCE[ex]?.[0] ?? null, resistance_label: RESISTANCE[ex]?.[1] ?? null,
        resistance_status: RESISTANCE[ex] ? 'ok' : null, resistance_reliable: RESISTANCE[ex]?.[2] ?? null, exercise_amazfit_name: null, primary_group: groupName(gid), secondary_group: null,
        is_preferred: false, is_active: true, notes: null, load_convention: null, created_at: '', updated_at: '',
      })) });
    }
    if (m === 'POST' && p === '/workout-plan-templates/preview-activation') return ok({ cycle_length: 7, days: [], window_days: 7, items: [], group_totals: [], item_prior_fatigue: [] });
    if (m === 'POST' && p === '/workout-plan-templates/methodology-volume-preview') return ok(volumeResponse());
    if (m === 'GET' && p === `${t}/methodology-intent`) return ok({ template_id: TEMPLATE_ID, intent: 'standard', target_group_ids: [] });
    return route.fallback();
  });
  return { requests, unhandled: base.unhandled };
}
