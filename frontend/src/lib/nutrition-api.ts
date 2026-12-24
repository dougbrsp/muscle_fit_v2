// Chamadas do plano nutricional (Lote L2b), do catálogo de alimentos (L3a), das fontes externas (L3b:
// código de barras e USDA), do diário (L4) e da leitura da refeição por IA (L5b). A API calcula tudo; aqui só há
// transporte, chaves do React Query e a leitura do `detail` estruturado dos
// erros 400/422 (códigos e textos do motor de nutrição).

import { apiFetch, ApiError } from './api';
import { ASYNC_JOB_POLL_TIMEOUT_MS, dispatchAndPollJob, pollAsyncJob } from './async-job-poll';
import type { QueryClient } from '@tanstack/react-query';
import { blobToBase64 } from './base64';
import { resizeImageForUpload } from './image-resize';
import { checkinKeys } from './nutrition-checkin';
import { dashboardKeys } from './nutrition-dashboard';
import { LABEL_PHOTO, MEAL_PHOTO } from './nutrition-constants';
import type {
  AiQuota,
  DayLogPayload,
  DayLogResponse,
  BarcodeLookupResponse,
  ExpenditureCheckResponse,
  ExternalFoodResponse,
  FavoriteCreatePayload,
  FavoriteDefaultPayload,
  FavoriteItem,
  FavoritesResponse,
  FoodDetail,
  FoodItem,
  FoodItemCreatePayload,
  FoodItemPayload,
  FoodPortion,
  FoodPortionPayload,
  FoodSaveResponse,
  FoodSearchResponse,
  FoodSearchScope,
  LabelPhotoDispatch,
  LabelPhotoReading,
  LabelPhotoUploadPayload,
  Meal,
  MealCreatePayload,
  MealParsePayload,
  MealPhotoDispatch,
  MealPhotoPayload,
  MealPhotoResult,
  MealParseResult,
  MealPayload,
  MealPreview,
  MealPreviewPayload,
  NutritionDay,
  NutritionLimitation,
  NutritionMyPlan,
  NutritionCycleFromTemplate,
  NutritionPlan,
  NutritionPlanListResponse,
  NutritionPlanPayload,
  NutritionPlanComparison,
  NutritionPlanPreview,
  NutritionPlanPublishPayload,
  NutritionPlanSaved,
  NutritionPlanSettingsPayload,
  NutritionPublishResponse,
  NutritionRecomputePayload,
  NutritionRecomputeResponse,
  NutritionWeek,
  RecipeDetail,
  RecipeListResponse,
  RecipeScope,
  RecipePreview,
  RecipePreviewPayload,
  RecipeSavePayload,
  RecipeVersionSummary,
  UsdaSearchResponse,
  FatSecretSearchResponse,
} from './nutrition-types';

export const nutritionKeys = {
  plans: (userId: number | null) => ['nutrition-plans', userId] as const,
  /** Lista com/sem arquivados: começa pelo prefixo `plans`, então invalidar `plans(userId)` atualiza as duas. */
  plansList: (userId: number | null, includeArchived: boolean) =>
    ['nutrition-plans', userId, { includeArchived }] as const,
  preview: (planId: number) => ['nutrition-plan-preview', planId] as const,
  myPlan: ['nutrition-my-plan'] as const,
  /** Prefixo próprio: a rota é lenta e não pode segurar quem faz `await` das invalidações de metas, diário ou painel. */
  expenditureCheckAll: ['nutrition-expenditure-check'] as const,
  expenditureCheck: (userId: number | null) => [...nutritionKeys.expenditureCheckAll, userId ?? 'me'] as const,
};

/** Gasto estimado × balança (#643); sem `userId`, o do próprio usuário. Rota lenta: query própria. */
export function fetchExpenditureCheck(userId: number | null): Promise<ExpenditureCheckResponse> {
  const query = userId == null ? '' : `?user_id=${encodeURIComponent(String(userId))}`;
  return apiFetch<ExpenditureCheckResponse>(`/nutrition/expenditure-check${query}`);
}

/** Refeições e fechamento do dia mudam em outras telas: refaz a cada montagem, com o cache na tela. */
export function expenditureCheckQuery(userId: number | null) {
  return {
    queryKey: nutritionKeys.expenditureCheck(userId),
    queryFn: () => fetchExpenditureCheck(userId),
    retry: false as const,
    refetchOnMount: 'always' as const,
  };
}

/**
 * Refaz o quadro sem ninguém esperar. Cancela antes: na primeira busca (sem dado) o `invalidate` sozinho
 * reaproveitaria o pedido em andamento, anterior à mudança.
 */
export function refreshExpenditureCheck(queryClient: QueryClient): void {
  const queryKey = nutritionKeys.expenditureCheckAll;
  void queryClient.cancelQueries({ queryKey }).then(() => queryClient.invalidateQueries({ queryKey }));
}

/** Planos do aluno; sem `userId`, os do próprio usuário (D2: cada um opera o seu plano). */
export function fetchNutritionPlans(
  userId?: number | null,
  includeArchived = false,
): Promise<NutritionPlanListResponse> {
  const params: string[] = [];
  if (userId != null) params.push(`user_id=${encodeURIComponent(String(userId))}`);
  if (includeArchived) params.push('include_archived=true');
  const query = params.length > 0 ? `?${params.join('&')}` : '';
  return apiFetch<NutritionPlanListResponse>(`/nutrition/plans${query}`);
}

/** Arquivar (oculta da lista) ou desarquivar um plano SUBSTITUÍDO; quem decide se pode é o backend. */
export function archiveNutritionPlan(planId: number, archive: boolean): Promise<NutritionPlan> {
  return apiFetch<NutritionPlan>(`/nutrition/plans/${planId}/${archive ? 'archive' : 'unarchive'}`, {
    method: 'POST',
  });
}

export function createNutritionPlan(payload: NutritionPlanPayload): Promise<NutritionPlanSaved> {
  return apiFetch<NutritionPlanSaved>('/nutrition/plans', { method: 'POST', body: JSON.stringify(payload) });
}

export function updateNutritionPlan(planId: number, payload: NutritionPlanSettingsPayload): Promise<NutritionPlanSaved> {
  return apiFetch<NutritionPlanSaved>(`/nutrition/plans/${planId}`, { method: 'PUT', body: JSON.stringify(payload) });
}

/** "Puxar do Modelo" (D5): proposta de dias alto/normal/baixo; o usuário ajusta antes de salvar. */
export function fetchCycleDaysFromTemplate(userId?: number | null): Promise<NutritionCycleFromTemplate> {
  const query = userId == null ? '' : `?user_id=${encodeURIComponent(String(userId))}`;
  return apiFetch<NutritionCycleFromTemplate>(`/nutrition/cycle-days/from-template${query}`);
}

export function deleteNutritionPlan(planId: number): Promise<{ status: string; id: number }> {
  return apiFetch(`/nutrition/plans/${planId}`, { method: 'DELETE' });
}

export function previewNutritionPlan(planId: number): Promise<NutritionPlanPreview> {
  return apiFetch<NutritionPlanPreview>(`/nutrition/plans/${planId}/preview`, { method: 'POST' });
}

/** Consulta da prévia do plano exibido; o card Plano e a prévia compartilham a mesma queryKey (um só POST, mesmo cache). */
export function planPreviewQuery(plan: { id: number; updated_at: string | null; state: string }) {
  return {
    queryKey: [...nutritionKeys.preview(plan.id), plan.updated_at, plan.state] as const,
    queryFn: () => previewNutritionPlan(plan.id),
    retry: false as const,
  };
}

export function comparePlanWithCurrent(planId: number): Promise<NutritionPlanComparison> {
  return apiFetch<NutritionPlanComparison>(`/nutrition/plans/${planId}/comparison`, { method: 'POST' });
}

/**
 * Comparação rascunho × vigente (#344). A chave começa pela da prévia (salvar o rascunho, que invalida
 * `preview(id)`, refaz as duas) e leva a versão do rascunho e a do vigente (mudar o vigente refaz).
 */
export function planComparisonQuery(
  plan: { id: number; updated_at: string | null },
  current: { id: number; updated_at: string | null } | null,
  enabled = true,
) {
  return {
    enabled,
    queryKey: [...nutritionKeys.preview(plan.id), 'comparison', plan.updated_at, current?.id ?? null, current?.updated_at ?? null] as const,
    queryFn: () => comparePlanWithCurrent(plan.id),
    retry: false as const,
  };
}

/**
 * Publica o rascunho. `expectedCurrentId` é o id da vigente que a tela mostrou
 * (ou `null`): se outra publicação mudou a vigente no meio, a API responde 409
 * `publish_conflict` (concorrência otimista) e a tela pede para recarregar.
 */
export function publishNutritionPlan(
  planId: number,
  expectedCurrentId: number | null,
  expectedUpdatedAt?: string | null,
): Promise<NutritionPublishResponse> {
  // `expected_updated_at` = a versão do rascunho que a tela mostrou: se mudou, a API responde 409 `draft_changed`.
  const payload: NutritionPlanPublishPayload = {
    expected_current_id: expectedCurrentId,
    expected_updated_at: expectedUpdatedAt ?? null,
  };
  return apiFetch<NutritionPublishResponse>(`/nutrition/plans/${planId}/publish`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function recomputeNutritionTargets(payload: NutritionRecomputePayload): Promise<NutritionRecomputeResponse> {
  return apiFetch<NutritionRecomputeResponse>('/nutrition/targets/recompute', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchMyNutritionPlan(): Promise<NutritionMyPlan> {
  return apiFetch<NutritionMyPlan>('/nutrition/me/plan');
}

// ---------------------------------------------------------------------------
// Catálogo de alimentos (Lote L3a). A busca, a ordem (nota do motor), as
// permissões e as regras de entrada são da API; aqui só transporte.
// ---------------------------------------------------------------------------

export const foodKeys = {
  search: (q: string, scope: FoodSearchScope, source: string | null, excludeRecipes = false) =>
    (excludeRecipes
      ? ['nutrition-foods-search', q, scope, source, 'sem-receitas']
      : ['nutrition-foods-search', q, scope, source]) as readonly unknown[],
  detail: (foodId: number) => ['nutrition-food', foodId] as const,
  searchAll: ['nutrition-foods-search'] as const,
  byLetter: ['nutrition-foods-by-letter'] as const,
  // Sem letra = primeira carga (a API escolhe o balde); chave própria para não colidir com uma letra.
  byLetterKey: (letter?: string) => [...foodKeys.byLetter, letter ?? null] as const,
};

export function searchFoods(
  q: string,
  options: { scope?: FoodSearchScope; source?: string | null; limit?: number; excludeRecipes?: boolean } = {},
): Promise<FoodSearchResponse> {
  const params = new URLSearchParams({ q });
  if (options.scope && options.scope !== 'visible') params.set('scope', options.scope);
  if (options.source) params.set('source', options.source);
  if (options.limit) params.set('limit', String(options.limit));
  if (options.excludeRecipes) params.set('exclude_recipes', 'true');
  return apiFetch<FoodSearchResponse>(`/nutrition/foods/search?${params.toString()}`);
}

/** Lista do cadastro por letra (#195). `letters` (abas, na ordem) e o balde de não-letras vêm da API. */
export type FoodsByLetterResponse = {
  letter: string;
  letters: string[];
  /** Rótulo de cada aba por código; ausente em servidor antigo (fallback: o código). */
  letter_labels?: Record<string, string>;
  items: (FoodItem & { is_favorite?: boolean })[];
  limit: number;
  offset: number;
  has_more: boolean;
};

export function listFoodsByLetter(letter: string | undefined, offset = 0): Promise<FoodsByLetterResponse> {
  const params = new URLSearchParams();
  if (letter) params.set('letter', letter);
  if (offset > 0) params.set('offset', String(offset));
  return apiFetch<FoodsByLetterResponse>(`/nutrition/foods?${params.toString()}`);
}

export function fetchFood(foodId: number): Promise<FoodDetail> {
  return apiFetch<FoodDetail>(`/nutrition/foods/${foodId}`);
}

export function createFood(payload: FoodItemCreatePayload): Promise<FoodSaveResponse> {
  return apiFetch<FoodSaveResponse>('/nutrition/foods', { method: 'POST', body: JSON.stringify(payload) });
}

/** Exclusão lógica (a API decide a permissão: 404 `food_not_found`, 409 `food_source_read_only`, 403 `food_forbidden`). */
export function deleteFood(foodId: number): Promise<{ status: string; id: number }> {
  return apiFetch(`/nutrition/foods/${foodId}`, { method: 'DELETE' });
}

// ---------------------------------------------------------------------------
// Receitas (#286, fatia 1): alimento composto. Cálculo, limites e permissões são da API; arquivar = `deleteFood`.
// ---------------------------------------------------------------------------

/** Prefixo das chaves do rascunho de receita no aparelho (apagadas no logout). */
export { RECIPE_DRAFT_PREFIX } from './recipe-draft-storage';

export const recipeKeys = {
  all: ['nutrition-recipes'] as const,
  list: (scope: RecipeScope = 'mine') => [...recipeKeys.all, 'list', scope] as const,
  detail: (foodId: number) => [...recipeKeys.all, 'detail', foodId] as const,
  versions: (foodId: number) => [...recipeKeys.all, 'versions', foodId] as const,
};

export function previewRecipe(payload: RecipePreviewPayload): Promise<RecipePreview> {
  return apiFetch<RecipePreview>('/nutrition/recipes/preview', { method: 'POST', body: JSON.stringify(payload) });
}

export function createRecipe(payload: RecipeSavePayload): Promise<RecipeDetail> {
  return apiFetch<RecipeDetail>('/nutrition/recipes', { method: 'POST', body: JSON.stringify(payload) });
}

export function fetchRecipes(scope: RecipeScope = 'mine'): Promise<RecipeListResponse> {
  return apiFetch<RecipeListResponse>(scope === 'mine' ? '/nutrition/recipes' : `/nutrition/recipes?scope=${scope}`);
}

export function fetchRecipe(foodId: number): Promise<RecipeDetail> {
  return apiFetch<RecipeDetail>(`/nutrition/recipes/${foodId}`);
}

export function updateRecipe(foodId: number, payload: RecipeSavePayload): Promise<RecipeDetail> {
  return apiFetch<RecipeDetail>(`/nutrition/recipes/${foodId}`, { method: 'PUT', body: JSON.stringify(payload) });
}

export function fetchRecipeVersions(foodId: number): Promise<{ items: RecipeVersionSummary[] }> {
  return apiFetch<{ items: RecipeVersionSummary[] }>(`/nutrition/recipes/${foodId}/versions`);
}

export function duplicateRecipe(foodId: number): Promise<RecipeDetail> {
  return apiFetch<RecipeDetail>(`/nutrition/recipes/${foodId}/duplicate`, { method: 'POST' });
}

// ---------------------------------------------------------------------------
// Alimentos preferidos (Lote N3). A lista é pessoal (a API usa a sessão); teto,
// porção padrão e ordem são do motor.
// ---------------------------------------------------------------------------

export const favoriteKeys = {
  all: ['nutrition-favorites'] as const,
};

export function fetchFavorites(): Promise<FavoritesResponse> {
  return apiFetch<FavoritesResponse>('/nutrition/favorites');
}

export function addFavorite(payload: FavoriteCreatePayload): Promise<FavoriteItem> {
  return apiFetch<FavoriteItem>('/nutrition/favorites', { method: 'POST', body: JSON.stringify(payload) });
}

export function updateFavoriteDefault(foodId: number, payload: FavoriteDefaultPayload): Promise<FavoriteItem> {
  return apiFetch<FavoriteItem>(`/nutrition/favorites/${foodId}`, { method: 'PUT', body: JSON.stringify(payload) });
}

export function removeFavorite(foodId: number): Promise<{ status: string; food_id: number }> {
  return apiFetch(`/nutrition/favorites/${foodId}`, { method: 'DELETE' });
}

export function reorderFavorites(foodIds: number[]): Promise<FavoritesResponse> {
  return apiFetch<FavoritesResponse>('/nutrition/favorites/reorder', {
    method: 'POST',
    body: JSON.stringify({ food_ids: foodIds }),
  });
}

export function updateFood(foodId: number, payload: FoodItemPayload): Promise<FoodSaveResponse> {
  return apiFetch<FoodSaveResponse>(`/nutrition/foods/${foodId}`, { method: 'PUT', body: JSON.stringify(payload) });
}

export function addFoodPortion(foodId: number, payload: FoodPortionPayload): Promise<FoodPortion> {
  return apiFetch<FoodPortion>(`/nutrition/foods/${foodId}/portions`, { method: 'POST', body: JSON.stringify(payload) });
}

/** Admin: alimento privado de um usuário vira público (com as porções do dono). */
export function promoteFood(foodId: number): Promise<FoodItem> {
  return apiFetch<FoodItem>(`/nutrition/foods/${foodId}/promote`, { method: 'POST' });
}

// ---------------------------------------------------------------------------
// Fontes externas (Lote L3b). O código de barras é validado, mapeado e limitado
// pela API (motor `external_sources`); aqui só transporte.
// ---------------------------------------------------------------------------

export const externalFoodKeys = {
  usdaSearch: (q: string) => ['nutrition-usda-search', q] as const,
  fatsecretSearch: (q: string) => ['nutrition-fatsecret-search', q] as const,
};

/** Busca por nome na FatSecret (edição Basic, dados em inglês). `unavailable` não é erro. */
export function searchFatSecretFoods(q: string): Promise<FatSecretSearchResponse> {
  return apiFetch<FatSecretSearchResponse>(`/nutrition/foods/fatsecret/search?${new URLSearchParams({ q }).toString()}`);
}

/** Importa um item da FatSecret para o catálogo. 503 indisponível; 404; 422 `fatsecret_no_metric_serving`. */
export function importFatSecretFood(foodId: string): Promise<ExternalFoodResponse> {
  return apiFetch<ExternalFoodResponse>(`/nutrition/foods/fatsecret/${encodeURIComponent(foodId)}/import`, { method: 'POST' });
}

/** Código de barras: catálogo (cache) ou Open Food Facts. 404 = produto desconhecido; 429 = limite do dia. */
export function lookupBarcode(ean: string): Promise<BarcodeLookupResponse> {
  return apiFetch<BarcodeLookupResponse>(`/nutrition/foods/barcode/${encodeURIComponent(ean)}`);
}

/** Confirma a prévia do OFF (já revisada pela pessoa): grava o alimento com o EAN fixo (201; 409 `barcode_already_registered`). */
export function confirmBarcodeFood(ean: string, payload: FoodItemPayload): Promise<FoodSaveResponse> {
  return apiFetch<FoodSaveResponse>(`/nutrition/foods/barcode/${encodeURIComponent(ean)}`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

/** Busca no USDA FoodData Central (em inglês; só Foundation e SR Legacy). 503 sem chave configurada. */
export function searchUsdaFoods(q: string): Promise<UsdaSearchResponse> {
  return apiFetch<UsdaSearchResponse>(`/nutrition/foods/usda/search?${new URLSearchParams({ q }).toString()}`);
}

/** Importa um item do USDA para o catálogo (idempotente: o mesmo FDC ID devolve a mesma linha). */
export function importUsdaFood(usdaFoodId: number): Promise<ExternalFoodResponse> {
  return apiFetch<ExternalFoodResponse>(`/nutrition/foods/usda/${usdaFoodId}/import`, { method: 'POST' });
}

// ---------------------------------------------------------------------------
// Foto do rótulo (Lote L6). A tela reduz a foto (canvas, parâmetros do dono pelo
// JSON gerado), envia, e acompanha o job; leitura, revisão e cota são da API.
// ---------------------------------------------------------------------------

export const labelPhotoKeys = {
  usage: ['nutrition-label-photo-usage'] as const,
};

const MS_PER_SECOND = 1000;

/** Cota de leituras de rótulo do dia (a tela mostra "x de N hoje"; N vem da API). */
export function fetchLabelPhotoUsage(): Promise<AiQuota> {
  return apiFetch<AiQuota>('/nutrition/foods/label-photo/usage');
}

/**
 * Envia a foto JÁ REDUZIDA como base64 sem padding num JSON (`LabelPhotoUploadIn`):
 * o alfabeto do base64 não forma as assinaturas que o WAF bloqueia no corpo, e
 * bytes crus de JPEG poderiam formar. 413/415 = fora do limite/tipo do motor;
 * 429 = cota do dia.
 */
export async function uploadLabelPhoto(photo: Blob): Promise<LabelPhotoDispatch> {
  const payload: LabelPhotoUploadPayload = { image_base64: await blobToBase64(photo, { padding: false }) };
  return apiFetch<LabelPhotoDispatch>('/nutrition/foods/label-photo', { method: 'POST', body: JSON.stringify(payload) });
}

export type LabelPhotoStage = 'resizing' | 'uploading' | 'reading';

/**
 * Foto escolhida -> redução por canvas (sempre: tira EXIF/XMP do corpo; se o
 * navegador não conseguir reduzir, NADA é enviado) -> upload -> polling do job
 * até o prazo que a API devolveu. Resolve com o formulário pré-preenchido.
 */
export async function readLabelPhoto(file: Blob, onStage?: (stage: LabelPhotoStage) => void): Promise<LabelPhotoReading> {
  onStage?.('resizing');
  const reduzida = await resizeImageForUpload(file, {
    maxEdge: LABEL_PHOTO.resize_max_edge_px,
    quality: LABEL_PHOTO.resize_quality,
    contentType: LABEL_PHOTO.content_type,
  });
  onStage?.('uploading');
  const despacho = await uploadLabelPhoto(reduzida);
  onStage?.('reading');
  const prazo = despacho.poll_timeout_seconds;
  return pollAsyncJob<LabelPhotoReading>(despacho.job_id, {
    timeoutMs: prazo ? prazo * MS_PER_SECOND : ASYNC_JOB_POLL_TIMEOUT_MS,
    failedFallbackMessage: 'Não foi possível ler o rótulo. Tente de novo.',
    timeoutMessage: 'A leitura do rótulo demorou demais. Tente de novo em instantes.',
  });
}

// ---------------------------------------------------------------------------
// Diário de refeições (Lote L4). Macros, totais, meta do dia, semana e kcal do
// treino vêm prontos da API (motor); o preview da refeição é uma chamada (E9).
// ---------------------------------------------------------------------------

export const diaryKeys = {
  all: ['nutrition-diary'] as const,
  day: (date: string) => ['nutrition-diary', 'day', date] as const,
  week: (start: string | null) => ['nutrition-diary', 'week', start ?? 'today'] as const,
};

// Diário, semana e anotação são SEMPRE do usuário logado: nenhuma chamada daqui leva parametro de aluno
// (a escolha de aluno existe só na montagem do plano).
export function fetchNutritionDay(date: string): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(`/nutrition/days/${encodeURIComponent(date)}`);
}

/** A semana (segunda a domingo) que contém `start`; sem `start`, a de hoje do aluno. */
export function fetchNutritionWeek(start: string | null): Promise<NutritionWeek> {
  return apiFetch<NutritionWeek>(start ? `/nutrition/weeks?start=${encodeURIComponent(start)}` : '/nutrition/weeks');
}

export function saveNutritionDayLog(date: string, payload: DayLogPayload): Promise<DayLogResponse> {
  return apiFetch<DayLogResponse>(`/nutrition/days/${encodeURIComponent(date)}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function previewMeal(payload: MealPreviewPayload): Promise<MealPreview> {
  return apiFetch<MealPreview>('/nutrition/meals/preview', { method: 'POST', body: JSON.stringify(payload) });
}

export function createMeal(payload: MealCreatePayload): Promise<Meal> {
  return apiFetch<Meal>('/nutrition/meals', { method: 'POST', body: JSON.stringify(payload) });
}

export const lastMealTimeKey = ['nutrition-last-meal-time'] as const;

/** Hora (`HH:MM`) da última refeição gravada com hora, do usuário logado; `null` sem histórico. */
export function fetchLastMealTime(): Promise<{ time: string | null }> {
  return apiFetch<{ time: string | null }>('/nutrition/meals/last-time');
}

export function updateMeal(mealId: number, payload: MealPayload): Promise<Meal> {
  return apiFetch<Meal>(`/nutrition/meals/${mealId}`, { method: 'PUT', body: JSON.stringify(payload) });
}

/** "Fechei o dia": o backend valida (data futura = 422) e devolve o dia atualizado. */
export function closeNutritionDay(date: string): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(`/nutrition/days/${encodeURIComponent(date)}/close`, { method: 'PUT' });
}

export function reopenNutritionDay(date: string): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(`/nutrition/days/${encodeURIComponent(date)}/close`, { method: 'DELETE' });
}

function plannedTrainingPath(date: string, userId?: number): string {
  const query = userId != null ? `?user_id=${encodeURIComponent(String(userId))}` : '';
  return `/nutrition/days/${encodeURIComponent(date)}/planned-training${query}`;
}

/** "Vou treinar hoje" (#385 L95a): o backend resolve slot e minutos; a kcal exibida é a parcela que a meta somou (vem no bloco `training` do dia). Devolve o dia recalculado (422 fora de hoje). */
export function setPlannedTraining(date: string, userId?: number): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(plannedTrainingPath(date, userId), { method: 'POST' });
}

export function clearPlannedTraining(date: string, userId?: number): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(plannedTrainingPath(date, userId), { method: 'DELETE' });
}

function cardioForecastDismissalPath(date: string, userId?: number): string {
  const query = userId != null ? `?user_id=${encodeURIComponent(String(userId))}` : '';
  return `/nutrition/days/${encodeURIComponent(date)}/cardio-forecast-dismissal${query}`;
}

/** Dispensa a previsão de cardio de hoje (#606); devolve o dia recalculado (422 fora de hoje, 503 sem a migração). */
export function dismissCardioForecast(date: string, userId?: number): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(cardioForecastDismissalPath(date, userId), { method: 'PUT' });
}

export function restoreCardioForecast(date: string, userId?: number): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(cardioForecastDismissalPath(date, userId), { method: 'DELETE' });
}

export type ActivityCorrectionPayload = { action: string; energy_kind?: string };

/** Corrige uma atividade importada (excluir/reclassificar); devolve o dia da atividade atualizado. */
export function putActivityCorrection(activityId: string | number, payload: ActivityCorrectionPayload): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(`/nutrition/activities/${encodeURIComponent(String(activityId))}/correction`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function deleteActivityCorrection(activityId: string | number): Promise<NutritionDay> {
  return apiFetch<NutritionDay>(`/nutrition/activities/${encodeURIComponent(String(activityId))}/correction`, { method: 'DELETE' });
}

export function deleteMeal(mealId: number): Promise<{ status: string; id: number }> {
  return apiFetch(`/nutrition/meals/${mealId}`, { method: 'DELETE' });
}

// ---------------------------------------------------------------------------
// Leitura da refeição por IA (Lote L5b): 202 + polling (`dispatchAndPollJob`).
// ---------------------------------------------------------------------------

export const mealParseKeys = {
  quota: ['nutrition-meal-reading', 'quota'] as const,
};

/** Cota de hoje de quem pede (a do admin/PT quando lê para um aluno). */
export function fetchMealParseQuota(): Promise<AiQuota> {
  return apiFetch<AiQuota>('/nutrition/meals/parse/quota');
}

/** Dispara a leitura e espera o resultado do job (itens com a decisão do motor). */
export function parseMealText(payload: MealParsePayload): Promise<MealParseResult> {
  return dispatchAndPollJob<MealParseResult>(
    '/nutrition/meals/parse',
    { body: JSON.stringify(payload) },
    {
      failedFallbackMessage: 'Não foi possível ler a refeição. Tente novamente.',
      timeoutMessage: 'A leitura da refeição demorou demais. Tente novamente em instantes.',
    },
  );
}

// ---------------------------------------------------------------------------
// Foto do prato (Lote L10): mesmo caminho da foto do rótulo; itens, casamento, cota e
// mensagens são da API. A tela reduz, envia e acompanha o job.
// ---------------------------------------------------------------------------

export const mealPhotoKeys = {
  usage: ['nutrition-meal-photo-usage'] as const,
};

/** Cota de análises de foto do prato de hoje, de quem pede (N vem da API). */
export function fetchMealPhotoUsage(): Promise<AiQuota> {
  return apiFetch<AiQuota>('/nutrition/meals/photo/usage');
}

export type MealPhotoContext = Omit<MealPhotoPayload, 'images_base64'>;

/** Envia as fotos JÁ REDUZIDAS (1 a `MEAL_PHOTO.images_per_reading`) como base64 sem padding (motivo em `uploadLabelPhoto`). */
export async function uploadMealPhoto(photos: Blob[], context: MealPhotoContext): Promise<MealPhotoDispatch> {
  const images_base64 = await Promise.all(photos.map((p) => blobToBase64(p, { padding: false })));
  const payload: MealPhotoPayload = { ...context, images_base64 };
  return apiFetch<MealPhotoDispatch>('/nutrition/meals/photo', { method: 'POST', body: JSON.stringify(payload) });
}

/**
 * Fotos escolhidas -> redução por canvas de cada uma (sempre; se o navegador não conseguir,
 * NADA é enviado) -> soma acima de `MEAL_PHOTO.total_max_bytes` não envia -> upload -> polling
 * do job até o prazo que a API devolveu. Resolve com os itens lidos; lista vazia = foto sem
 * comida ou não identificada, com o motivo em `limitations`.
 */
export async function readMealPhoto(
  files: Blob[],
  context: MealPhotoContext,
  onStage?: (stage: LabelPhotoStage) => void,
): Promise<{ result: MealPhotoResult; photos: Blob[] }> {
  onStage?.('resizing');
  const reduzidas: Blob[] = [];
  for (const file of files) {
    reduzidas.push(
      await resizeImageForUpload(file, {
        maxEdge: MEAL_PHOTO.resize_max_edge_px,
        quality: MEAL_PHOTO.resize_quality,
        contentType: MEAL_PHOTO.content_type,
      }),
    );
  }
  if (reduzidas.reduce((soma, r) => soma + r.size, 0) > MEAL_PHOTO.total_max_bytes) {
    throw new Error(MEAL_PHOTO.total_too_large_label);
  }
  onStage?.('uploading');
  const despacho = await uploadMealPhoto(reduzidas, context);
  onStage?.('reading');
  const prazo = despacho.poll_timeout_seconds;
  const result = await pollAsyncJob<MealPhotoResult>(despacho.job_id, {
    timeoutMs: prazo ? prazo * MS_PER_SECOND : ASYNC_JOB_POLL_TIMEOUT_MS,
    failedFallbackMessage: 'Não foi possível analisar a foto. Tente de novo.',
    timeoutMessage: 'A análise da foto demorou demais. Tente de novo em instantes.',
  });
  // As versões reduzidas (as que o servidor recebeu) é que o rascunho guarda; os originais não.
  return { result, photos: reduzidas };
}

type StructuredDetail = {
  error?: string;
  message?: string;
  errors?: NutritionLimitation[];
  missing?: NutritionLimitation[];
};

function structuredDetail(error: unknown): StructuredDetail | null {
  if (!(error instanceof ApiError) || typeof error.detail !== 'object' || error.detail === null) return null;
  return error.detail as StructuredDetail;
}

/** Código do erro estruturado da API (`invalid_plan`, `plan_not_draft`...). */
export function nutritionErrorCode(error: unknown): string | null {
  return structuredDetail(error)?.error ?? null;
}

const VALIDATION_FIELD_LABEL: Record<string, string> = {
  name: 'Nome da receita',
  final_weight_g: 'Peso final pronto',
  overrides: 'Ajuste por 100 g',
};
const VALIDATION_INGREDIENT_PROBLEM: Record<string, string> = {
  quantity: 'quantidade inválida',
  unit: 'unidade inválida',
  portion_id: 'porção inválida',
  food_id: 'alimento inválido',
};
const VALIDATION_MAX_ITEMS = 3;

/** 422 do Pydantic (`detail` em lista): "Peso final pronto: valor inválido", "Ingrediente 2: quantidade inválida". */
function validationMessage(detail: unknown[]): string {
  return detail
    .slice(0, VALIDATION_MAX_ITEMS)
    .map((d) => {
      const loc = ((d as { loc?: unknown[] } | null)?.loc ?? []).filter((p) => p !== 'body');
      const i = loc.indexOf('ingredients');
      if (i >= 0 && typeof loc[i + 1] === 'number') {
        return `Ingrediente ${(loc[i + 1] as number) + 1}: ${VALIDATION_INGREDIENT_PROBLEM[String(loc[i + 2])] ?? 'valor inválido'}`;
      }
      return `${VALIDATION_FIELD_LABEL[String(loc[0])] ?? 'Receita'}: valor inválido`;
    })
    .join('; ');
}

/** Mensagem + itens (códigos do motor já rotulados) de um erro da API de nutrição. */
export function nutritionErrorInfo(
  error: unknown,
  fallback: string,
): { message: string; items: NutritionLimitation[] } {
  if (error instanceof ApiError && Array.isArray(error.detail)) {
    return { message: validationMessage(error.detail) || fallback, items: [] };
  }
  const detail = structuredDetail(error);
  if (detail) {
    return { message: detail.message || fallback, items: detail.errors ?? detail.missing ?? [] };
  }
  return { message: error instanceof ApiError ? error.message : fallback, items: [] };
}

/** Conflito de EAN no cadastro manual (409): o alimento que já tem o código, para a tela oferecê-lo. */
export function barcodeConflict(error: unknown): { foodId: number; foodName: string | null } | null {
  if (!(error instanceof ApiError) || nutritionErrorCode(error) !== 'barcode_already_registered') return null;
  const detail = error.detail as { existing_food_id?: unknown; existing_food_name?: unknown };
  const foodId = Number(detail.existing_food_id);
  if (!Number.isInteger(foodId) || foodId <= 0) return null;
  return { foodId, foodName: typeof detail.existing_food_name === 'string' ? detail.existing_food_name : null };
}

/**
 * `true` só quando a API disse "sem plano publicado" (`no_published_plan`). Um
 * 404 de outra origem (rota ausente num backend antigo, caminho errado) NÃO é
 * "sem plano": cai no erro genérico da tela.
 */
export function isNoPublishedPlan(error: unknown): boolean {
  return nutritionErrorCode(error) === 'no_published_plan';
}

/**
 * Chegada, edição, exclusão ou vínculo de atividade muda a meta de hoje (gasto adaptativo): invalida o diário
 * (inclui `/nutrition/today`), o painel e o check-in. Devolve a promessa das invalidações (quem ignora o retorno não espera; a mutação que a devolve só sai de pendente depois). Mesmas chaves de `targetsChangedKeys`
 * (nutrition-plan-form, que importa este módulo: por isso a lista não é reaproveitada daqui) sem `myPlan`, que não muda.
 */
export function invalidateNutritionAfterActivityChange(queryClient: QueryClient): Promise<void> {
  return Promise.all(
    [diaryKeys.all, dashboardKeys.all, checkinKeys.all].map((queryKey) => queryClient.invalidateQueries({ queryKey })),
  ).then(() => undefined);
}
