import type { Page, Route } from '@playwright/test';

/**
 * API mockada e COM ESTADO para os cenarios de resiliencia do Modo Treino.
 * Replica so o contrato de idempotencia do backend (`client_key` por exercicio e
 * por serie: a 2a chamada devolve `duplicate: true` sem gravar); nao replica regra
 * de negocio (valores arbitrarios). Chamadas nao mapeadas respondem 404 e ficam em
 * `unhandled` para inspecao.
 */
export const API = 'http://mock-api.test';

export const USERS = {
  ana: { id: 1, username: 'ana', full_name: 'Ana Teste' },
  bia: { id: 2, username: 'bia', full_name: 'Bia Teste' },
} as const;
export type UserKey = keyof typeof USERS;

export const SESSION_ID = 900;
export const PLAN_ID = 50;
export const EXERCISE_ID = 501; // Supino (ja existe no servidor ao abrir a sessao)
export const PLAN_ITEM_ID = 7001;
export const CRUCIFIXO_PLAN_ITEM_ID = 7002;
export const CRUCIFIXO_EXERCISE_ID = 502; // criado so quando o exercicio e lancado
export const FST_PLAN_ITEM_ID = 7003;
export const FST_EXERCISE_ID = 503;
export const REST_PAUSE_PLAN_ITEM_ID = 7004;
export const REST_PAUSE_EXERCISE_ID = 504;
/** RPE-alvo do protocolo (valor arbitrario do mock: o frontend so o consome da prescricao). */
export const MOCK_TARGET_RPE = 8;
/** Alvo de reps do protocolo FST-7 enviado pelo "servidor"; difere de SET_LOGGER_FALLBACK_REPS (10) para provar a origem. */
export const MOCK_FST_TARGET_REPS = 11;

type StoredSet = { set_number: number; client_key: string; body: Record<string, unknown> };

export type MockWorkoutApi = {
  /** Chamadas `POST .../sets` recebidas (inclui as recusadas por falha forcada). */
  setPosts: Array<{ client_key: string; status: number; exercise_form_practice?: unknown }>;
  /** Chamadas `POST .../exercises` recebidas (client_key, plan item). */
  exercisePosts: Array<{ client_key: string | null; workout_plan_exercise_id: unknown; duplicate: boolean; form_practice?: unknown; equipment_id?: unknown }>;
  /** Series efetivamente gravadas no "servidor" para o Supino (dedupe por client_key). */
  serverSets: () => StoredSet[];
  /** Series gravadas do Crucifixo (exercicio criado offline nos cenarios). */
  crucifixoSets: () => StoredSet[];
  /** Ids de exercicio existentes no "servidor" (inclui os criados por continuacao, #225). */
  createdExerciseIds: () => number[];
  /** Series gravadas de qualquer exercicio do "servidor". */
  setsOf: (exerciseId: number) => StoredSet[];
  unhandled: string[];
  /** Cenario do seletor de equipamento (#163): o Crucifixo vem com o equipamento 900 (convencao `total`) e o catalogo ganha opcoes. */
  useEquipmentPickerSeed: () => void;
  /** Catalogo global (#163b): `GET /equipment-exercises` traz o `Crossover` (equipamento 33), que a academia nao tem; `permitted` devolve `can_add_to_gym: true` em `GET /gym-equipment` (lista com `primary_group`) e libera o POST. */
  useCatalogAddSeed: (permitted: boolean) => void;
  /** `GET /gym-equipment?primary_group=...` (lista da academia no seletor) passa a responder 500. */
  failGymEquipmentList: () => void;
  /** Corpos recebidos em `POST /gym-equipment-catalog` (inclui os recusados com 403). */
  catalogAddPosts: Array<Record<string, unknown>>;
  /** `GET /exercises/last-session-sets` passa a responder sem historico (`item: null`); guarda o `equipment_id` de cada consulta. */
  useEmptyLastSessionSets: () => void;
  lastSessionQueries: Array<string | null>;
  /** PATCH de series recebidos (id do exercicio na URL, numero, corpo). */
  patches: Array<{ exerciseId: string; setNumber: number; body: Record<string, unknown> }>;
  /** Corpos das series FST-7 recebidas (para conferir a carga efetiva gravada). */
  fstBodies: Array<Record<string, unknown>>;
  /** Proximos N POST de serie (qualquer exercicio) respondem com `status` (padrao 500). */
  failNextSetPosts: (count: number, status?: number) => void;
  /** Todo PATCH de serie responde `status` (null = volta ao normal); o PATCH continua registrado em `patches`. */
  failPatches: (status: number | null) => void;
  /** Quantos `POST /workout-sessions/{id}/finish` chegaram. */
  finishCount: () => number;
  /** Rede fora: toda chamada a API falha na conexao (como sem sinal). */
  setNetworkDown: (down: boolean) => void;
  /** `GET /auth/me` passa a responder este status (null = normal). */
  setAuthMeStatus: (status: number | null) => void;
  /** Troca o usuario autenticado (cookie simulado). */
  loginAs: (user: UserKey) => void;
  /** A ficha ganha o 4o item (1 serie de trabalho + 2 etapas, pausa de 20 s na ficha), em rest-pause ou series parciais; so existe depois desta chamada. */
  useRestPauseSeed: (technique?: 'rest_pause' | 'partial_reps') => void;
  /** Os `POST .../sets` seguintes ficam em voo ate chamar a funcao devolvida. */
  holdSetPosts: () => () => void;
  /** Liga a IA (permissoes, avaliacao por serie e resumo do exercicio) no mock. */
  useAiSeed: () => void;
  /** A avaliacao por serie fica "rodando" ate chamar a funcao devolvida. */
  holdEvaluations: () => () => void;
  /** Series do item rest-pause no "servidor" a cada pedido de resumo do exercicio. */
  summaries: number[];
};

const JSON_HEADERS = { 'content-type': 'application/json' };

export async function installWorkoutApi(page: Page, initialUser: UserKey = 'ana'): Promise<MockWorkoutApi> {
  let user: UserKey = initialUser;
  let failures = 0;
  let failureStatus = 500;
  let networkDown = false;
  let authMeStatus: number | null = null;
  const unhandled: string[] = [];
  const fstBodies: Array<Record<string, unknown>> = [];
  const patches: MockWorkoutApi['patches'] = [];
  const setPosts: MockWorkoutApi['setPosts'] = [];
  const exercisePosts: MockWorkoutApi['exercisePosts'] = [];
  const sessionOwner = 1;
  let equipmentSeed = false;
  let emptyLastSession = false;
  let catalogSeed = false;
  let catalogPermitted = false;
  let crossoverInGym = false;
  let restPauseSeed: 'rest_pause' | 'partial_reps' | null = null;
  let patchFailStatus: number | null = null;
  let finishPosts = 0;
  let setGate: Promise<void> | null = null;
  let aiSeed = false;
  let evaluationsHeld = false;
  const summaries: number[] = [];
  let gymEquipmentListFails = false;
  const catalogAddPosts: Array<Record<string, unknown>> = [];
  const crossoverLink = { id: 910, gym_id: 1, gym_name: 'Academia Central', mapping_id: 12, mapping_exercise_name: 'Crucifixo', primary_group: 'Peito', equipment_id: 33, equipment_name: 'Crossover', is_active: true, load_convention: 'total' };
  const lastSessionQueries: Array<string | null> = [];

  // Series por exercicio do servidor: client_key -> serie.
  const setsByExercise = new Map<number, Map<string, StoredSet>>([
    [EXERCISE_ID, new Map()],
    [CRUCIFIXO_EXERCISE_ID, new Map()],
    [FST_EXERCISE_ID, new Map()],
    [REST_PAUSE_EXERCISE_ID, new Map()],
  ]);
  // Exercicios criados no servidor (por client_key) -> id.
  const exercisesByKey = new Map<string, number>();
  const createdExercises = new Set<number>([EXERCISE_ID]);
  // #196: marcação de técnica gravada na criação do exercício (ecoada no GET).
  const formPracticeOf = new Map<number, boolean>();
  // Exercicios extras (continuacao por troca de equipamento): ids novos a partir de 600.
  let nextExtraExerciseId = 600;
  const planItemOf: Record<number, { id: number; sequence: number; name: string; mapping: number }> = {
    [PLAN_ITEM_ID]: { id: EXERCISE_ID, sequence: 1, name: 'Supino reto', mapping: 11 },
    [CRUCIFIXO_PLAN_ITEM_ID]: { id: CRUCIFIXO_EXERCISE_ID, sequence: 2, name: 'Crucifixo', mapping: 12 },
    [FST_PLAN_ITEM_ID]: { id: FST_EXERCISE_ID, sequence: 3, name: 'Peck deck', mapping: 13 },
    [REST_PAUSE_PLAN_ITEM_ID]: { id: REST_PAUSE_EXERCISE_ID, sequence: 4, name: 'Rosca direta', mapping: 14 },
  };
  const wpeOfExercise: Record<number, number> = {
    [EXERCISE_ID]: PLAN_ITEM_ID,
    [CRUCIFIXO_EXERCISE_ID]: CRUCIFIXO_PLAN_ITEM_ID,
    [FST_EXERCISE_ID]: FST_PLAN_ITEM_ID,
    [REST_PAUSE_EXERCISE_ID]: REST_PAUSE_PLAN_ITEM_ID,
  };

  const rowsOf = (exerciseId: number) =>
    Array.from(setsByExercise.get(exerciseId)?.values() ?? [])
      .sort((a, b) => a.set_number - b.set_number)
      .map((stored) => ({ ...stored.body, set_number: stored.set_number, client_key: stored.client_key }));

  const activity = () => ({
    id: SESSION_ID,
    local_date: '2026-10-14',
    activity_type: 'strength',
    name: 'Treino A',
    gym_id: 1,
    session_status: 'in_progress',
    workout_plan_id: PLAN_ID,
    exercises: Array.from(createdExercises).map((exerciseId) => {
      const wpe = wpeOfExercise[exerciseId];
      const meta = planItemOf[wpe];
      return {
        id: exerciseId,
        activity_id: SESSION_ID,
        sequence: meta.sequence,
        original_name: meta.name,
        mapping_id: meta.mapping,
        workout_plan_exercise_id: wpe,
        form_practice: formPracticeOf.get(exerciseId) ?? false,
        sets: rowsOf(exerciseId),
      };
    }),
  });

  const plan = {
    id: PLAN_ID,
    name: 'Treino A',
    gym_id: 1,
    gym_name: 'Academia Central',
    exercises: [
      { workout_plan_exercise_id: PLAN_ITEM_ID, sequence: 1, exercise_name: 'Supino reto', mapping_id: 11, sets_count: 4, reps_target: '8-12', rest_seconds: 60 },
      { workout_plan_exercise_id: CRUCIFIXO_PLAN_ITEM_ID, sequence: 2, exercise_name: 'Crucifixo', muscle_primary: 'Peito', mapping_id: 12, sets_count: 3, reps_target: '10-15', rest_seconds: 60 },
      {
        workout_plan_exercise_id: FST_PLAN_ITEM_ID,
        sequence: 3,
        exercise_name: 'Peck deck',
        muscle_primary: 'Peito',
        mapping_id: 13,
        sets_count: 7,
        reps_target: '10-12',
        rest_seconds: 30,
        advanced_technique: 'fst7',
        prescription: { advanced_technique_parameters: { technique_code: 'fst7', target_rpe: MOCK_TARGET_RPE, target_reps: MOCK_FST_TARGET_REPS } },
      },
    ],
  };
  const restPauseItem = {
    workout_plan_exercise_id: REST_PAUSE_PLAN_ITEM_ID,
    sequence: 4,
    exercise_name: 'Rosca direta',
    muscle_primary: 'Bíceps',
    mapping_id: 14,
    sets_count: 1,
    reps_target: '8-12',
    rest_seconds: 60,
    advanced_technique: 'rest_pause',
    advanced_technique_applications: 2,
    advanced_technique_duration_seconds: 20,
    prescription: { advanced_technique_parameters: { technique_code: 'rest_pause', target_rpe: MOCK_TARGET_RPE, pause_seconds: 20 } },
  };

  await page.route(`${API}/**`, async (route: Route) => {
    const req = route.request();
    const origin = req.headers()['origin'] ?? '*';
    const cors = {
      'access-control-allow-origin': origin,
      'access-control-allow-credentials': 'true',
      'access-control-allow-headers': '*',
      'access-control-allow-methods': '*',
    };
    const send = (status: number, body: unknown) =>
      route.fulfill({ status, headers: { ...cors, ...JSON_HEADERS }, body: JSON.stringify(body) }).catch(() => undefined);

    if (networkDown) return route.abort('connectionfailed');
    if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });

    const url = new URL(req.url());
    const path = url.pathname;
    const key = `${req.method()} ${path}`;

    if (key === 'GET /auth/me') {
      if (authMeStatus != null) return send(authMeStatus, { detail: 'e2e: /auth/me forcado' });
      return send(200, {
        ...USERS[user],
        role: 'user',
        must_change_password: false,
        intervals_configured: false,
        timezone: 'America/Sao_Paulo',
        features: { exercise_cards: false },
        ...(aiSeed ? { permissions: { 'ia.modo_treino': { editar: 'proprios' }, 'ia.analise_treinos': { editar: 'proprios' } } } : {}),
      });
    }
    if (aiSeed && key === 'POST /exercises/evaluate-set') return send(202, { job_id: 'eval-1', status: 'pending' });
    if (aiSeed && /^POST \/exercises\/\d+\/summarize$/.test(key)) {
      summaries.push(setsByExercise.get(REST_PAUSE_EXERCISE_ID)?.size ?? 0);
      return send(202, { job_id: 'sum-1', status: 'pending' });
    }
    if (aiSeed && key === 'GET /jobs/eval-1') {
      return send(200, evaluationsHeld
        ? { job_id: 'eval-1', status: 'running' }
        : { job_id: 'eval-1', status: 'done', result: { model: 'mock', category: 'HOLD', note: 'Analise mock da ultima serie.', raw_text: '' } });
    }
    if (aiSeed && key === 'GET /jobs/sum-1') return send(200, { job_id: 'sum-1', status: 'failed', error: 'sem resumo no mock' });
    if (key === 'GET /equipment-exercises') {
      return send(200, {
        items: catalogSeed
          ? [
              { id: 1, equipment_id: 30, equipment_name: 'Cabo', has_photo: false, photo_url: null, exercise_id: 12, exercise_name: 'Crucifixo', primary_group: 'Peito', is_active: true, load_convention: 'total' },
              { id: 2, equipment_id: 33, equipment_name: 'Crossover', has_photo: false, photo_url: null, exercise_id: 12, exercise_name: 'Crucifixo', primary_group: 'Peito', is_active: true, load_convention: 'total' },
            ]
          : [],
      });
    }
    if (key === 'POST /gym-equipment-catalog') {
      const body = JSON.parse(req.postData() ?? '{}') as Record<string, unknown>;
      catalogAddPosts.push(body);
      if (!catalogPermitted) return send(403, { detail: 'Sem permissão.' });
      crossoverInGym = true;
      return send(200, { status: 'ok', item: { id: 5, gym_id: 1, equipment_id: 33 }, links: [{ id: crossoverLink.id, mapping_id: 12, equipment_id: 33 }] });
    }
    if (key === 'POST /auth/logout') return send(204, null);
    if (key === `POST /workout-sessions/${SESSION_ID}/finish`) {
      finishPosts += 1;
      return send(200, { status: 'ok' });
    }

    if (key === `GET /activities/${SESSION_ID}`) {
      // GET /activities/{id} e filtrado por usuario no backend real: 404 para outra conta.
      return USERS[user].id === sessionOwner ? send(200, activity()) : send(404, { detail: 'Atividade nao encontrada.' });
    }
    if (key === `GET /workout-plans/${PLAN_ID}`) {
      const stagedItem = restPauseSeed && {
        ...restPauseItem,
        advanced_technique: restPauseSeed,
        prescription: { advanced_technique_parameters: { ...restPauseItem.prescription.advanced_technique_parameters, technique_code: restPauseSeed } },
      };
      const base = stagedItem ? { ...plan, exercises: [...plan.exercises, stagedItem] } : plan;
      if (!equipmentSeed) return send(200, base);
      const exercises = base.exercises.map((item) =>
        item.workout_plan_exercise_id === CRUCIFIXO_PLAN_ITEM_ID || item.workout_plan_exercise_id === FST_PLAN_ITEM_ID ? { ...item, preferred_equipment_id: 900, equipment_name: 'Cabo' } : item,
      );
      return send(200, { ...base, exercises });
    }
    if (key === 'GET /exercises/last-session-sets' && emptyLastSession) {
      lastSessionQueries.push(url.searchParams.get('equipment_id'));
      return send(200, { item: null, current_group_fatigue: null });
    }
    if (key === 'GET /gym-equipment') {
      // Catalogo do modal de troca (`primary_group`): 1 equipamento alternativo para a continuacao (#225).
      if (url.searchParams.has('primary_group')) {
        if (gymEquipmentListFails) return send(500, { detail: 'falha forcada' });
        return send(200, {
          can_add_to_gym: catalogSeed && catalogPermitted,
          items: [
            ...(equipmentSeed
              ? [
                  { id: 900, gym_id: 1, gym_name: 'Academia Central', mapping_id: 12, mapping_exercise_name: 'Crucifixo', primary_group: 'Peito', equipment_id: 30, equipment_name: 'Cabo', is_active: true, load_convention: 'total' },
                  { id: 902, gym_id: 1, gym_name: 'Academia Central', mapping_id: 12, mapping_exercise_name: 'Crucifixo', primary_group: 'Peito', equipment_id: 32, equipment_name: 'Voador', is_active: true, load_convention: 'total' },
                ]
              : []),
            ...(crossoverInGym ? [crossoverLink] : []),
            { id: 901, gym_id: 1, gym_name: 'Academia Central', mapping_id: 22, mapping_exercise_name: 'Crucifixo na polia', primary_group: 'Peito', equipment_id: 31, equipment_name: 'Polia', is_active: true, load_convention: 'per_side' },
          ],
        });
      }
      return send(200, { items: [] });
    }
    if (key === 'GET /exercises/suggested-set-count-for-substitution') {
      return send(200, {
        suggested_sets_count: 3,
        reason: null,
        original_primary_muscle_group: 'Peito',
        original_stimulus_weight: 1,
        new_stimulus_weight: 1,
        original_sets_count: 3,
      });
    }
    if (key === 'GET /activities') return send(200, { items: [] });
    if (key === 'GET /gyms') return send(200, { items: [{ id: 1, name: 'Academia Central', is_active: true }] });

    if (key === `POST /workout-sessions/${SESSION_ID}/exercises`) {
      const body = JSON.parse(req.postData() ?? '{}') as Record<string, unknown>;
      const clientKey = typeof body.client_key === 'string' ? body.client_key : null;
      const meta = planItemOf[Number(body.workout_plan_exercise_id)];
      if (!meta) {
        unhandled.push(`${key} wpe=${String(body.workout_plan_exercise_id)}`);
        return send(404, { detail: 'e2e: item de ficha desconhecido' });
      }
      // Como o servidor real: mesma `client_key` devolve o mesmo exercicio (`duplicate`); chave nova cria OUTRO
      // (continuacao do mesmo item da ficha), nunca reaproveita o exercicio ja existente do item.
      const existing = clientKey ? exercisesByKey.get(clientKey) : undefined;
      exercisePosts.push({ client_key: clientKey, workout_plan_exercise_id: body.workout_plan_exercise_id, duplicate: existing != null, form_practice: body.form_practice, equipment_id: body.equipment_id });
      let exerciseId = existing ?? meta.id;
      if (existing == null) {
        if (createdExercises.has(meta.id)) {
          exerciseId = nextExtraExerciseId++;
          setsByExercise.set(exerciseId, new Map());
          wpeOfExercise[exerciseId] = Number(body.workout_plan_exercise_id);
        }
        if (clientKey) exercisesByKey.set(clientKey, exerciseId);
        formPracticeOf.set(exerciseId, body.form_practice === true);
      }
      createdExercises.add(exerciseId);
      return send(200, {
        status: 'ok',
        session_id: SESSION_ID,
        exercise_id: exerciseId,
        sequence: meta.sequence,
        mapping_id: meta.mapping,
        equipment_id: null,
        workout_plan_exercise_id: Number(body.workout_plan_exercise_id),
        client_key: clientKey,
        form_practice: formPracticeOf.get(exerciseId) ?? false,
        duplicate: existing != null,
      });
    }

    const patchMatch = new RegExp(`^/workout-sessions/${SESSION_ID}/exercises/(-?\\d+)/sets/(\\d+)$`).exec(path);
    if (req.method() === 'PATCH' && patchMatch) {
      const body = JSON.parse(req.postData() ?? '{}') as Record<string, unknown>;
      patches.push({ exerciseId: patchMatch[1], setNumber: Number(patchMatch[2]), body });
      if (patchFailStatus != null) return send(patchFailStatus, { detail: 'Erro interno.' });
      // Contrato de `SessionSetPatchIn` (api/app/workout_sessions.py): corpo nao vazio, reps >= 0, weight_kg >= 0, rpe em 0..10.
      const num = (value: unknown) => (value == null ? null : Number(value));
      const bad =
        Object.keys(body).length === 0 ||
        (num(body.reps) != null && !(Number(body.reps) >= 0)) ||
        (num(body.weight_kg) != null && !(Number(body.weight_kg) >= 0)) ||
        (num(body.rpe) != null && !(Number(body.rpe) >= 0 && Number(body.rpe) <= 10));
      if (bad) return send(422, { detail: 'e2e: corpo do PATCH fora do contrato SessionSetPatchIn' });
      const bucket = setsByExercise.get(Number(patchMatch[1]));
      const target = bucket ? Array.from(bucket.values()).find((stored) => stored.set_number === Number(patchMatch[2])) : undefined;
      if (!target) return send(404, { detail: 'Série não encontrada.' });
      Object.assign(target.body, body);
      return send(200, { status: 'ok' });
    }

    const setsMatch = new RegExp(`^/workout-sessions/${SESSION_ID}/exercises/(\\d+)/sets$`).exec(path);
    if (req.method() === 'POST' && setsMatch) {
      if (setGate) await setGate;
      const exerciseId = Number(setsMatch[1]);
      const bucket = setsByExercise.get(exerciseId);
      if (!bucket || !createdExercises.has(exerciseId)) return send(404, { detail: 'Exercício não encontrado nesta sessão.' });
      const body = JSON.parse(req.postData() ?? '{}') as Record<string, unknown>;
      const clientKey = String(body.client_key ?? '');
      if (failures > 0) {
        failures -= 1;
        setPosts.push({ client_key: clientKey, status: failureStatus });
        return send(failureStatus, { detail: 'Erro interno.' });
      }
      const existing = bucket.get(clientKey);
      if (existing) {
        setPosts.push({ client_key: clientKey, status: 200 });
        return send(200, { status: 'ok', set_number: existing.set_number, client_key: clientKey, duplicate: true });
      }
      const setNumber = Number(body.set_number ?? bucket.size + 1);
      // Unique (exercise_id, set_number) do banco: outra chave no mesmo numero = 409 `set_number_conflict`.
      if (Array.from(bucket.values()).some((stored) => stored.set_number === setNumber)) {
        setPosts.push({ client_key: clientKey, status: 409 });
        return send(409, { detail: { code: 'set_number_conflict', message: 'Já existe a série ' + setNumber + ' neste exercício.' } });
      }
      bucket.set(clientKey, { set_number: setNumber, client_key: clientKey, body });
      if (exerciseId === FST_EXERCISE_ID) fstBodies.push(body);
      setPosts.push({ client_key: clientKey, status: 200, exercise_form_practice: body.exercise_form_practice });
      return send(200, { status: 'ok', set_number: setNumber, client_key: clientKey, duplicate: false });
    }

    unhandled.push(key);
    return send(404, { detail: 'e2e: rota nao mockada' });
  });

  return {
    setPosts,
    exercisePosts,
    serverSets: () => Array.from(setsByExercise.get(EXERCISE_ID)?.values() ?? []),
    crucifixoSets: () => Array.from(setsByExercise.get(CRUCIFIXO_EXERCISE_ID)?.values() ?? []),
    createdExerciseIds: () => Array.from(createdExercises),
    setsOf: (exerciseId: number) => Array.from(setsByExercise.get(exerciseId)?.values() ?? []),
    unhandled,
    useEquipmentPickerSeed: () => {
      equipmentSeed = true;
    },
    useCatalogAddSeed: (permitted) => {
      catalogSeed = true;
      catalogPermitted = permitted;
    },
    failGymEquipmentList: () => {
      gymEquipmentListFails = true;
    },
    catalogAddPosts,
    useEmptyLastSessionSets: () => {
      emptyLastSession = true;
    },
    lastSessionQueries,
    fstBodies,
    patches,
    failNextSetPosts: (count, status = 500) => {
      failures = count;
      failureStatus = status;
    },
    failPatches: (status) => {
      patchFailStatus = status;
    },
    finishCount: () => finishPosts,
    setNetworkDown: (down) => {
      networkDown = down;
    },
    setAuthMeStatus: (status) => {
      authMeStatus = status;
    },
    loginAs: (next) => {
      user = next;
    },
    useRestPauseSeed: (technique = 'rest_pause') => {
      restPauseSeed = technique;
    },
    holdSetPosts: () => {
      let release = () => {};
      setGate = new Promise<void>((resolve) => {
        release = resolve;
      });
      return () => {
        setGate = null;
        release();
      };
    },
    useAiSeed: () => {
      aiSeed = true;
    },
    holdEvaluations: () => {
      evaluationsHeld = true;
      return () => {
        evaluationsHeld = false;
      };
    },
    summaries,
  };
}

/** Sessao local legada como o app gravava antes do IndexedDB (migrada na 1a abertura). */
export const LEGACY_SESSION = {
  session_id: SESSION_ID,
  source: 'plan',
  workout_plan_id: PLAN_ID,
  gym_id: 1,
};
