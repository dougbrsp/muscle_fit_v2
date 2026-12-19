"""Modelos de entrada com `extra="forbid"` e tamanhos maximos (SEG-11).

Substituem os `Dict[str, Any] = Body(...)` das rotas de usuarios, academias,
bioimpedancia, sono e mapa corporal. Campo desconhecido ou texto acima do
teto responde 422 (antes era ignorado ou estourava no banco).

Limites: colunas do banco quando existem (users.email 160, users.full_name 160,
gyms.name 120...) e, para texto livre, 2000 caracteres. O maior valor lido em
producao em 2026-10-08 (users.full_name 16, email 22; sleep_metrics.notes 51;
manual_effort_metrics.notes 27) esta muito abaixo de todos os tetos.

Os modelos nao validam REGRA (e-mail, fuso, unidade): isso continua nos
handlers, com o mesmo 400 de antes.
"""
from __future__ import annotations

import unicodedata
from datetime import date, time
from typing import Annotated, Any, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, StringConstraints, field_validator, model_validator

from .generation.alternative_rotation import MAX_OPTIONS as _ROTATION_MAX_OPTIONS
from .domain.equipment_context import MANUFACTURER_MAX_LENGTH
from .domain.resistance_profile import SUGGEST_MAX_PAIRS_PER_REQUEST
from .domain.nutrition import activity_energy as _activity_energy
from .domain.nutrition import energy_expenditure as _energy_expenditure
from .domain.nutrition import neat as _neat
from .domain.nutrition.phases import DAYS_PER_WEEK as _DAYS_PER_WEEK
from .domain.nutrition.plan_suggestion import CURRENT_NUMBER_MAX
from .domain.nutrition.catalog import PER_100_FIELDS as _PER_100_FIELDS
from .domain.nutrition.recipe import RECIPE_FINAL_WEIGHT_MAX_G as _RECIPE_FINAL_WEIGHT_MAX_G
from .domain.nutrition.recipe import RECIPE_INGREDIENT_AMOUNT_MAX as _RECIPE_INGREDIENT_AMOUNT_MAX
from .domain.nutrition.recipe import RECIPE_NAME_MAX_CHARS as _RECIPE_NAME_MAX_CHARS
from .domain.nutrition.recipe import RECIPE_MAX_INGREDIENTS as _RECIPE_MAX_INGREDIENTS

NOTES_MAX = 2000
SHORT_TEXT_MAX = 160

Number = Union[int, float]


class _StrictIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UserCreateIn(_StrictIn):
    username: str = Field(max_length=80)
    password: str = Field(max_length=256)
    role: Optional[str] = Field(default=None, max_length=16)
    full_name: Optional[str] = Field(default=None, max_length=160)
    email: Optional[str] = Field(default=None, max_length=160)
    birth_date: Optional[str] = Field(default=None, max_length=32)
    sex: Optional[str] = Field(default=None, max_length=20)
    intervals_athlete_id: Optional[str] = Field(default=None, max_length=80)
    intervals_api_key: Optional[str] = Field(default=None, max_length=100)
    is_advanced_user: Optional[bool] = None


class UserProfileUpdateIn(_StrictIn):
    """PUT /users/me (nao altera role/username/is_active).

    Perfil antropometrico (nutricao L2a): `sex`, `height_cm` e `activity_level`
    sao validados no handler pelo motor (`domain/nutrition/anthropometrics`),
    com 400 `{"error": <codigo do motor>, "message": ...}`; o banco grava o
    codigo canonico."""

    full_name: Optional[str] = Field(default=None, max_length=160)
    email: Optional[str] = Field(default=None, max_length=160)
    birth_date: Optional[str] = Field(default=None, max_length=32)
    sex: Optional[str] = Field(default=None, max_length=20)
    height_cm: Optional[Number] = None
    activity_level: Optional[str] = Field(default=None, max_length=32)
    intervals_athlete_id: Optional[str] = Field(default=None, max_length=80)
    intervals_api_key: Optional[str] = Field(default=None, max_length=100)
    is_advanced_user: Optional[bool] = None
    # Any de proposito: valor invalido (inclusive nao-string) deve cair no 400 do handler
    # (`_validate_weight_unit`), contrato de produto anterior ao modelo.
    preferred_weight_unit: Optional[Any] = None
    timezone: Optional[str] = Field(default=None, max_length=64)
    # M98 C1 (migração 096): FCmáx manual em bpm. Any de proposito: a faixa e o
    # "inteiro" sao do dono (`hr_zones.validate_manual_max_hr`, 400 no handler);
    # `null` explicito limpa o campo (ver `users._max_hr_set`).
    max_hr_bpm_manual: Optional[Any] = None


class UserUpdateIn(UserProfileUpdateIn):
    """PUT /users/{id} (admin): perfil + role e is_active."""

    role: Optional[str] = Field(default=None, max_length=16)
    is_active: Optional[bool] = None


class GymCreateIn(_StrictIn):
    name: str = Field(max_length=120)
    usual_weekdays: Optional[List[int]] = Field(default=None, max_length=7)
    is_recurring: Optional[bool] = None
    notes: Optional[str] = Field(default=None, max_length=NOTES_MAX)


class GymEquipmentCatalogAddIn(_StrictIn):
    """POST /gym-equipment-catalog (#163b): ids inteiros positivos (sem coercao de texto)."""

    gym_id: StrictInt = Field(gt=0)
    equipment_id: StrictInt = Field(gt=0)


class GymEquipmentCreateIn(_StrictIn):
    """POST /gym-equipment (#246): ids inteiros positivos (sem coercao de texto)."""

    gym_id: StrictInt = Field(gt=0)
    mapping_id: StrictInt = Field(gt=0)
    equipment_id: StrictInt = Field(gt=0)


class GymEquipmentUpdateIn(_StrictIn):
    """PUT /gym-equipment/{link_id} (#246). Campo ausente/null nao altera (COALESCE no SQL).
    `is_active` aceita 0/1 e true/false (gravado como veio); texto e recusado."""

    equipment_id: Optional[StrictInt] = Field(default=None, gt=0)
    is_active: Optional[Union[StrictBool, Literal[0, 1]]] = None


class GymEquipmentManufacturerIn(_StrictIn):
    """PATCH /gym-equipment-catalog/{link_id} (#188). Campo ausente nao altera;
    string e gravada aparada; vazio (ou null) = NULL = volta ao padrao do catalogo."""

    manufacturer: Optional[str] = Field(default=None, max_length=MANUFACTURER_MAX_LENGTH)

    @field_validator("manufacturer")
    @classmethod
    def _sem_controle(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if any(ord(ch) < 32 or 127 <= ord(ch) < 160 for ch in value):
            raise ValueError("manufacturer nao aceita caracteres de controle")
        # formatacao invisivel (bidi U+202E, zero-width U+200B-D, U+2060, U+FEFF) engana quem le
        if any(unicodedata.category(ch) == "Cf" for ch in value):
            raise ValueError("manufacturer nao aceita caracteres de formatacao")
        return value.strip() or None


class BodyCompositionUpdateIn(_StrictIn):
    local_date: Optional[str] = Field(default=None, max_length=32)
    measured_at: Optional[str] = Field(default=None, max_length=40)
    weigh_context: Optional[str] = Field(default=None, max_length=32)
    weight_kg: Optional[Number] = None
    bmi: Optional[Number] = None
    body_fat_percent: Optional[Number] = None
    fat_mass_kg: Optional[Number] = None
    fat_free_mass_kg: Optional[Number] = None
    muscle_mass_kg: Optional[Number] = None
    skeletal_muscle_percent: Optional[Number] = None
    body_water_percent: Optional[Number] = None
    visceral_fat_rating: Optional[Number] = None
    bone_mass_kg: Optional[Number] = None
    bmr_kcal: Optional[Number] = None
    subcutaneous_fat_percent: Optional[Number] = None
    protein_percent: Optional[Number] = None
    metabolic_age: Optional[int] = None
    source: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=NOTES_MAX)


# Faixas do sono: entram na prontidao (recovery_signals_service); valor fora delas e erro de digitacao.
SLEEP_HOURS_MIN, SLEEP_HOURS_MAX = 0, 24
SLEEP_REGULARITY_MIN, SLEEP_REGULARITY_MAX = 0, 100
SLEEP_AWAKE_COUNT_MIN = 0
_SleepHours = Annotated[Number, Field(ge=SLEEP_HOURS_MIN, le=SLEEP_HOURS_MAX, allow_inf_nan=False)]


class SleepMetricsUpdateIn(_StrictIn):
    local_date: Optional[str] = Field(default=None, max_length=32)
    duration_hours: Optional[_SleepHours] = None
    regularity_percent: Optional[
        Annotated[Number, Field(ge=SLEEP_REGULARITY_MIN, le=SLEEP_REGULARITY_MAX, allow_inf_nan=False)]
    ] = None
    deep_sleep_hours: Optional[_SleepHours] = None
    rem_sleep_hours: Optional[_SleepHours] = None
    awake_count: Optional[int] = Field(default=None, ge=SLEEP_AWAKE_COUNT_MIN)
    awake_hours: Optional[_SleepHours] = None
    notes: Optional[str] = Field(default=None, max_length=NOTES_MAX)


class SleepMetricsIn(SleepMetricsUpdateIn):
    """POST /sleep-metrics (upsert por dia): as mesmas faixas, com a data obrigatoria."""

    local_date: str = Field(min_length=1, max_length=32)


class MuscleGroupBodyMapIn(_StrictIn):
    muscle_group: str = Field(max_length=120)
    slugs: List[str] = Field(max_length=64)


class NutritionPlanSettingsIn(_StrictIn):
    """PUT /nutrition/plans/{id} (só rascunho). Códigos e faixas NÃO são
    validados aqui: `domain/nutrition/plan.build_plan_settings` responde 400 com
    o código do motor (campo ausente = default da estratégia)."""

    strategy: str = Field(max_length=16)
    advanced: bool = False
    protein_g_per_kg: Optional[Number] = None
    fat_kcal_share: Optional[Number] = None
    weekly_rate_share: Optional[Number] = None
    surplus_share: Optional[Number] = None
    carb_min_g_per_kg: Optional[Number] = None
    bmr_formula: Optional[str] = Field(default=None, max_length=24)
    tdee_mode: Optional[str] = Field(default=None, max_length=24)
    activity_level: Optional[str] = Field(default=None, max_length=16)
    meals_per_day: Optional[Number] = None
    goal_body_fat_percent: Optional[Number] = None
    goal_weight_kg: Optional[Number] = None
    # N2: prioridade de macros, gramas manuais (D6) e dias alto/normal/baixo (D5). O motor valida.
    macro_priority: Optional[str] = Field(default=None, max_length=24)
    manual_targets: Optional[dict[str, Any]] = None
    # Gramas manuais com o treino (N2 rodada 4): `fixed` (padrão) ou `add_training`. O motor valida.
    manual_training_mode: Optional[str] = Field(default=None, max_length=24)
    cycle_days: Optional[dict[str, Any]] = None
    # #242: política do ciclo (`vary_kcal` | `fat_compensation`); o motor valida. Na criação ausente/null = padrão; na edição
    # ausente herda a gravada, null volta ao padrão (`nutrition_plans._validate_payload`).
    carb_cycle_policy: Optional[str] = Field(default=None, max_length=24)
    # #385 L93c2: padrão de fases (só no cutting): protocolo de diet break (`none` | `matador` | `icecap`) e dias da semana
    # de refeed (0 = segunda). O motor valida (`plan.build_plan_settings`); na edição, ausente herda o gravado, como a política.
    break_protocol: Optional[str] = Field(default=None, max_length=24)
    # Teto só do tamanho do payload (uma semana, do dono); a regra (dias válidos, repetidos, máximo) é de
    # `phases.parse_refeed_weekdays`, que devolve o código rotulado.
    refeed_weekdays: Optional[List[Any]] = Field(default=None, max_length=_DAYS_PER_WEEK)
    # N7: kcal/dia da manutencao (inteiro; faixa e regra do motor `strategy.MAINT_KCAL_ADJUST_RANGE`).
    maintenance_kcal_adjust: Optional[int] = None
    # #587: fator de atividade informado como número (None = escala do nível). Faixa e passo do dono
    # `energy_expenditure.activity_factor_input`; fora dela, 422 com a mensagem em português. Na edição, ausente herda.
    activity_factor: Optional[Number] = None

    @field_validator("activity_factor", mode="before")
    @classmethod
    def _activity_factor_in_range(cls, value: Any) -> Any:
        if value is None:
            return None
        fator = _energy_expenditure.activity_factor_input(value)
        if fator is None:
            raise ValueError(_energy_expenditure.ACTIVITY_FACTOR_INPUT_ERROR_MESSAGE)
        return fator

    # #591: kcal por passo do modo NEAT (None = padrão derivado de peso e altura). Faixa e passo do dono
    # `neat.kcal_per_step_input`; fora dela, 422 em português. Na edição, ausente herda enquanto o plano segue no NEAT.
    kcal_per_step: Optional[Number] = None
    # #598: equilíbrio semanal; ausente = rascunho novo liga, edição herda (nutrition_plans). Faixas validadas pelo dono
    # `weekly_balance` em `build_plan_settings` (422 em português).
    weekly_balance: Optional[bool] = None
    weekly_balance_floor_kcal: Optional[Number] = None
    weekly_balance_cap_kcal: Optional[Number] = None

    @field_validator("kcal_per_step", mode="before")
    @classmethod
    def _kcal_per_step_in_range(cls, value: Any) -> Any:
        if value is None:
            return None
        coef = _neat.kcal_per_step_input(value)
        if coef is None:
            raise ValueError(_neat.KCAL_PER_STEP_ERROR_MESSAGE)
        return coef

    # Lote C: parâmetros do modelo de gasto (hoje `{"watch_calorie_mode": "active" | "gross" | "unknown"}`, padrão `active` pela ADR 0016), só no modo
    # `adaptive_balance`. Chaves e valores são validados pelo motor (`plan.build_plan_settings`, 400 com o código).
    energy_params: Optional[dict[str, Any]] = None
    # Legado: os clientes antigos ainda mandam; ignorado (o ciclo vem de `cycle_days`).
    carb_cycling_enabled: bool = False
    notes: Optional[str] = Field(default=None, max_length=1000)


class NutritionPlanIn(NutritionPlanSettingsIn):
    """POST /nutrition/plans: rascunho para o aluno `user_id`; sem `user_id`, o próprio
    usuário (D2). Para outro usuário exige admin/PT."""

    user_id: Optional[int] = None


_FormNumber = Annotated[float, Field(ge=0, le=CURRENT_NUMBER_MAX)]


class PlanSuggestionCurrentIn(_StrictIn):
    """Estado do formulário do plano, para a sugestão por IA (N6): comparação, contexto e o que muda a conta (atividade,
    gasto do treino, fórmula). Faixas e códigos são do motor (`plan_suggestion.normalize_current`); o que aqui não for
    código conhecido é descartado lá. O limite dos números é só de sanidade (`CURRENT_NUMBER_MAX`)."""

    strategy: Optional[str] = Field(default=None, max_length=16)
    advanced: bool = False
    protein_g_per_kg: Optional[_FormNumber] = None
    fat_kcal_share: Optional[_FormNumber] = None
    weekly_rate_share: Optional[_FormNumber] = None
    surplus_share: Optional[_FormNumber] = None
    carb_min_g_per_kg: Optional[_FormNumber] = None
    macro_priority: Optional[str] = Field(default=None, max_length=24)
    meals_per_day: Optional[_FormNumber] = None
    goal_weight_kg: Optional[_FormNumber] = None
    goal_body_fat_percent: Optional[_FormNumber] = None
    activity_level: Optional[str] = Field(default=None, max_length=16)
    tdee_mode: Optional[str] = Field(default=None, max_length=24)
    bmr_formula: Optional[str] = Field(default=None, max_length=24)
    # #587: fator informado do formulário (normalizado pelo dono em `normalize_current`; inválido vira None).
    activity_factor: Optional[Number] = None
    # #591: kcal/passo do formulário (normalizado pelo dono; só vale no modo NEAT).
    kcal_per_step: Optional[Number] = None
    # As gramas manuais estão ligadas? Só o sinal: as gramas não vão para a IA.
    manual_targets: bool = False
    # Ajuste de kcal da manutenção do formulário (N7): a sugestão o preserva ou mostra que deixa de valer. Não vai para a IA.
    maintenance_kcal_adjust: Optional[Annotated[int, Field(ge=-CURRENT_NUMBER_MAX, le=CURRENT_NUMBER_MAX)]] = None


class PlanSuggestionIn(_StrictIn):
    """POST /nutrition/plan-suggestion (N6): sem `user_id`, o próprio usuário; outro exige admin/PT."""

    user_id: Optional[int] = None
    current: PlanSuggestionCurrentIn = Field(default_factory=PlanSuggestionCurrentIn)


class NutritionPlanPublishIn(_StrictIn):
    """POST /nutrition/plans/{id}/publish (admin/PT). Concorrência otimista: o
    id da vigente que a tela viu (ou null, se o aluno não tinha). Obrigatório
    (pode ser null): divergir da vigente travada responde 409 `publish_conflict`."""

    expected_current_id: Optional[int]
    # Versão do rascunho que a tela viu (`updated_at` do plano). Se mudou, 409 `draft_changed`; ausente = sem conferência
    # (cliente antigo).
    expected_updated_at: Optional[str] = Field(default=None, max_length=40)


class NutritionCheckinSettingsIn(_StrictIn):
    """PUT /nutrition/checkin/settings: dia da semana do check-in (0 = segunda ... 6 = domingo; a faixa é do motor
    `weekly_checkin.checkin_weekday_is_valid`). Sem `user_id`, o próprio usuário; outro exige admin/PT."""

    weekday: int
    user_id: Optional[int] = None


class NutritionTargetsRecomputeIn(_StrictIn):
    """POST /nutrition/targets/recompute: sem `user_id`, o próprio usuário; outro exige admin/PT."""

    user_id: Optional[int] = None
    date_from: date
    date_to: Optional[date] = None


class FoodItemIn(_StrictIn):
    """POST /nutrition/foods e PUT /nutrition/foods/{id} (nutrição L3a). Valores
    POR 100 g/ml, com os códigos da RDC 429 do motor (`catalog.PER_100_FIELDS`).
    Obrigatórios, faixas, base e avisos (Atwater, subtotal) NÃO são validados
    aqui: `domain/nutrition/catalog.validate_food_values` responde 400 com o
    código do motor; aqui só tipo e tamanho."""

    name: str = Field(min_length=1, max_length=255)
    brand: Optional[str] = Field(default=None, max_length=120)
    category: Optional[str] = Field(default=None, max_length=120)
    basis: Optional[str] = Field(default=None, max_length=8)
    # D1 (2026-11-04): os valores abaixo foram digitados POR esta quantidade (g ou ml, conforme `basis`); ausente =
    # por 100. Faixa (> 0) e conversão para o canônico por 100: `catalog.validate_food_values(table_base=...)`.
    table_base_amount: Optional[Number] = None
    energy_kcal: Optional[Number] = None
    carbohydrates_g: Optional[Number] = None
    total_sugars_g: Optional[Number] = None
    added_sugars_g: Optional[Number] = None
    protein_g: Optional[Number] = None
    total_fat_g: Optional[Number] = None
    saturated_fat_g: Optional[Number] = None
    trans_fat_g: Optional[Number] = None
    fiber_g: Optional[Number] = None
    sodium_mg: Optional[Number] = None
    serving_size: Optional[Number] = None
    household_measure: Optional[str] = Field(default=None, max_length=120)
    servings_per_package: Optional[Number] = None


class FoodItemCreateIn(FoodItemIn):
    """POST /nutrition/foods (nutrição L6): o cadastro de `FoodItemIn` + a fonte.
    `source` ausente = cadastro manual; `label_photo` = formulário pré-preenchido
    pela leitura da foto do rótulo, conferido pelo usuário. As fontes aceitas são
    do motor (`catalog.USER_ENTRY_SOURCES`; outra -> 400). O PUT segue com
    `FoodItemIn`: a fonte não muda depois de criada."""

    source: Optional[str] = Field(default=None, max_length=16)
    # N3: EAN/GTIN do produto (leitor de câmera ou digitado). Dígito verificador e forma
    # canônica: `external_sources.normalize_gtin`; aqui só tipo e tamanho.
    barcode: Optional[str] = Field(default=None, max_length=32)


class LabelPhotoUploadIn(_StrictIn):
    """POST /nutrition/foods/label-photo (nutrição L6): a foto JÁ REDUZIDA pela
    tela (JPEG do canvas) em base64, sem padding (o alfabeto do base64 não forma
    as assinaturas que o CRS do WAF bloqueia no corpo). Tamanho, alfabeto e tipo
    NÃO são validados aqui: `domain/nutrition/label_photo.decode_upload` e
    `upload_error` respondem 400/413/415 com o código do motor."""

    image_base64: str


class FoodPortionIn(_StrictIn):
    """POST /nutrition/foods/{id}/portions (nutrição L3a): quantidade NA BASE do
    alimento (g ou ml); a faixa é do motor (`catalog.validate_portion_amount`)."""

    label: str = Field(min_length=1, max_length=120)
    amount: Number


# Só nos modelos de receita: bool e string numérica viram 422 (o `Number` global segue lenient).
_RecipeNumber = Union[StrictInt, StrictFloat]


class RecipeIngredientIn(_StrictIn):
    """Ingrediente de uma receita (issue #286): alimento do catálogo, quantidade e unidade (códigos de
    `meal_math.Unit`) e porção opcional. Conversão e visibilidade NÃO são validadas aqui: `meal_math` e
    `nutrition_access` (a rota responde 422 com o código e o índice)."""

    food_id: StrictInt
    quantity: _RecipeNumber = Field(gt=0, allow_inf_nan=False, le=_RECIPE_INGREDIENT_AMOUNT_MAX)
    unit: str = Field(min_length=1, max_length=24)
    portion_id: Optional[StrictInt] = None


class RecipePreviewIn(_StrictIn):
    """POST /nutrition/recipes/preview e base do POST/PUT: ingredientes, peso final pronto, substituições
    manuais por campo (valor por 100 g) e porção padrão (g). Cálculo e limites finos: `domain/nutrition/recipe`."""

    name: Optional[str] = Field(default=None, max_length=_RECIPE_NAME_MAX_CHARS)
    ingredients: List[RecipeIngredientIn] = Field(max_length=_RECIPE_MAX_INGREDIENTS)
    # Opcional só na prévia (o motor usa o peso cru); o salvar redeclara obrigatório em `RecipeSaveIn`.
    final_weight_g: Optional[_RecipeNumber] = Field(default=None, gt=0, allow_inf_nan=False, le=_RECIPE_FINAL_WEIGHT_MAX_G)
    overrides: Optional[dict[Annotated[str, StringConstraints(max_length=64)], Optional[Annotated[_RecipeNumber, Field(allow_inf_nan=False)]]]] = Field(
        default=None, max_length=len(_PER_100_FIELDS))
    serving_size: Optional[_RecipeNumber] = Field(default=None, gt=0, allow_inf_nan=False, le=_RECIPE_FINAL_WEIGHT_MAX_G)


class RecipeSaveIn(RecipePreviewIn):
    """POST e PUT /nutrition/recipes: o nome é obrigatório; `instructions` é privado do dono."""

    name: str = Field(min_length=1, max_length=_RECIPE_NAME_MAX_CHARS)
    final_weight_g: _RecipeNumber = Field(gt=0, allow_inf_nan=False, le=_RECIPE_FINAL_WEIGHT_MAX_G)
    instructions: Optional[str] = Field(default=None, max_length=20000)
    # PUT: true = todos os ingredientes resolvem do catálogo atual; false = os iguais aos da versão atual
    # reaproveitam o snapshot gravado. Ignorado no POST.
    refresh_ingredients: bool = False


class FavoriteDefaultIn(_StrictIn):
    """Porção padrão de um alimento preferido (nutrição N3): quantidade e unidade
    (código de `meal_math.Unit`) juntas, ou nenhuma. `default_portion_id` escolhe
    uma porção cadastrada do alimento. Conversão e faixa NÃO são validadas aqui:
    `domain/nutrition/favorites.default_errors` (que usa o `meal_math`) responde 400."""

    default_quantity: Optional[Number] = None
    default_unit: Optional[str] = Field(default=None, max_length=24)
    default_portion_id: Optional[int] = None


class FavoriteCreateIn(FavoriteDefaultIn):
    """POST /nutrition/favorites: o alimento e a porção padrão opcional."""

    food_id: int


class FavoriteReorderIn(_StrictIn):
    """POST /nutrition/favorites/reorder: a lista inteira na nova ordem (permutação
    exata dos favoritos atuais, conferida por `favorites.order_errors`)."""

    food_ids: list[int]


class MealItemEstimateIn(_StrictIn):
    """Estimativa da IA por 100 g de um alimento fora do catálogo (nutrição L5b),
    devolvida pela tela como a leitura entregou (códigos de
    `meal_parse.ESTIMATE_FIELDS`). Obrigatórios e faixas: `meal_parse.validate_estimate`."""

    name: str = Field(min_length=1, max_length=255)
    energy_kcal: Optional[Number] = None
    protein_g: Optional[Number] = None
    carbohydrates_g: Optional[Number] = None
    total_fat_g: Optional[Number] = None
    fiber_g: Optional[Number] = None


class MealItemQuickEntryIn(_StrictIn):
    """Lançamento rápido (nutrição D2, 2026-11-04): item sem alimento do catálogo, com o NOME e os valores
    ABSOLUTOS (kcal, proteína, carboidrato e gordura), sem peso. `weight_g` segue aceito só por compatibilidade
    com clientes antigos. Obrigatoriedade e faixas não são
    validadas aqui: o motor (`diary.validate_quick_entry`) responde 400 com os códigos. Não é a `estimate` da IA."""

    name: str = Field(min_length=1, max_length=255)
    weight_g: Optional[Number] = None
    energy_kcal: Optional[Number] = None
    protein_g: Optional[Number] = None
    carbohydrates_g: Optional[Number] = None
    total_fat_g: Optional[Number] = None


class MealItemIn(_StrictIn):
    """Item de uma refeição do diário (nutrição L4): alimento do catálogo,
    quantidade e unidade (códigos de `meal_math.Unit`); `portion_id` escolhe
    uma porção cadastrada do alimento. `id` (só na edição) é o item já gravado
    da refeição: com o mesmo alimento, reusa os valores CONGELADOS (E4).
    Conversão, faixa e unidade NÃO são validadas aqui: o motor responde 400.

    L5b: o item estimado pela IA vem sem `food_id` e com `estimate` (ou, na
    edição, só com o `id` do item estimado gravado); exatamente um dos dois é
    regra do motor (`diary.item_source_errors`). `match_confidence` = nota do
    casamento que a leitura entregou (auditoria).

    D2: o lançamento rápido vem sem `food_id` e com `quick_entry` (valores absolutos, sem peso); `quantity` e `unit`
    são então dispensados. Lançamento rápido mantido na edição (`id`, sem `food_id`,
    `estimate` nem `quick_entry`) reusa o snapshot congelado. Origem do item: exatamente uma (`diary.item_source_errors`)."""

    id: Optional[int] = None
    food_id: Optional[int] = None
    estimate: Optional[MealItemEstimateIn] = None
    quick_entry: Optional[MealItemQuickEntryIn] = None
    # Dispensados só no lançamento rápido, novo ou mantido (o peso em g é a quantidade). Nos demais itens o motor
    # responde 400: `quantity` ausente -> `missing_quantity`; `unit` ausente -> `unit_without_conversion`.
    quantity: Optional[Number] = None
    unit: Optional[str] = Field(default=None, min_length=1, max_length=24)
    portion_id: Optional[int] = None
    match_confidence: Optional[Number] = None


class MealBodyIn(_StrictIn):
    """PUT /nutrition/meals/{id}: a refeição inteira (os itens substituem os
    gravados). Slot e quantidade de itens: regras de `domain/nutrition/diary`."""

    local_date: date
    meal_slot: str = Field(min_length=1, max_length=24)
    eaten_at: Optional[time] = None
    notes: Optional[str] = Field(default=None, max_length=1000)
    items: List[MealItemIn]


class MealIn(MealBodyIn):
    """POST /nutrition/meals: `user_id` = aluno (admin/PT); ausente = o próprio.
    L5b: `ai_job_id` (o job da leitura por IA, a origem vira `ai_text`) e
    `description_raw` (o texto descrito, só no nosso banco). L10: `ai_source` =
    `ai_photo` quando a leitura veio da foto do prato (`meal_parse.meal_source`)."""

    user_id: Optional[int] = None
    ai_job_id: Optional[str] = Field(default=None, max_length=64)
    ai_source: Optional[Literal["ai_photo"]] = None
    description_raw: Optional[str] = Field(default=None, max_length=NOTES_MAX)


class MealParseIn(_StrictIn):
    """POST /nutrition/meals/parse (nutrição L5b): o texto da refeição, o dia e
    a refeição (opcional; o prompt usa o rótulo). Texto vazio ou acima do teto
    do motor (`meal_parse.TEXT_MAX_CHARS`) e slot fora do vocabulário: 400 do
    motor; aqui só tipo e tamanho."""

    user_id: Optional[int] = None
    text: str = Field(max_length=NOTES_MAX)
    local_date: date
    meal_slot: Optional[str] = Field(default=None, max_length=24)


class MealPhotoUploadIn(_StrictIn):
    """POST /nutrition/meals/photo (nutrição L10): a foto do prato JÁ REDUZIDA pela
    tela (JPEG do canvas) em base64 sem padding, o dia e a refeição (opcional).
    Tamanho, alfabeto, tipo e slot NÃO são validados aqui: os códigos e os status
    são do motor (`meal_photo.decode_upload`, `upload_error`, `diary`).
    `description` e `total_grams` (#323): dicas opcionais da pessoa; teto e faixa
    são do motor (`meal_photo.user_hints_error`, 400 antes da cota). Ausentes =
    cliente antigo, mesmo fluxo.
    `images_base64` (#325): até `meal_photo.MEAL_PHOTO_IMAGES_PER_READING` fotos da mesma
    refeição; exatamente um dos dois campos de imagem. Quantidade e teto somado são do
    motor (`meal_photo.upload_texts`, `total_size_error`): sem `max_length` aqui, o 422
    do Pydantic ecoaria o base64."""

    user_id: Optional[int] = None
    image_base64: Optional[StrictStr] = None
    images_base64: Optional[list[StrictStr]] = None
    local_date: date
    meal_slot: Optional[str] = Field(default=None, max_length=24)
    # Sem `max_length` aqui: o 422 do Pydantic ecoa o `input`, e a descrição nunca vai
    # para erro; o teto é do motor (400 só com o código).
    description: Optional[StrictStr] = None
    total_grams: Optional[StrictInt] = None


class MealPreviewIn(MealIn):
    """POST /nutrition/meals/preview (sem gravar). `meal_id` = refeição em
    edição (os itens com `id` usam o snapshot congelado dela). `meal_slot`
    pode faltar: os macros do item não dependem da refeição, e a tela mostra o
    cálculo antes de a pessoa escolher (L10). Gravar continua exigindo."""

    meal_id: Optional[int] = None
    meal_slot: Optional[str] = Field(default=None, min_length=1, max_length=24)


class NutritionDayIn(_StrictIn):
    """PUT /nutrition/days/{date}: anotação do dia (substitui; ausente = sem nota).
    Água e fome saíram do produto: `water_ml`/`hunger` de cliente antigo (PWA em
    cache) são ACEITOS e ignorados, nunca 422; nada disso é gravado."""

    model_config = ConfigDict(extra="ignore")

    notes: Optional[str] = Field(default=None, max_length=1000)


class ActivityCorrectionIn(_StrictIn):
    """PUT /nutrition/activities/{id}/correction (Lote G): `exclude` (duplicata/erro) ou `reclassify` com o tipo da kcal.
    Os valores aceitos são do motor (`activity_energy.CORRECTION_ACTIONS`/`CORRECTION_ENERGY_KINDS`); aqui só se valida
    a forma (422). `energy_kind` em `exclude` é ignorado (vira `None`)."""

    action: str = Field(max_length=16)
    energy_kind: Optional[str] = Field(default=None, max_length=16)

    @model_validator(mode="after")
    def _forma(self) -> "ActivityCorrectionIn":
        if self.action not in _activity_energy.CORRECTION_ACTIONS:
            raise ValueError(f"action deve ser um de {list(_activity_energy.CORRECTION_ACTIONS)}")
        if self.action == _activity_energy.CORRECTION_ACTION_EXCLUDE:
            self.energy_kind = None
        elif self.energy_kind not in _activity_energy.CORRECTION_ENERGY_KINDS:
            raise ValueError(f"energy_kind deve ser um de {list(_activity_energy.CORRECTION_ENERGY_KINDS)} em reclassify")
        return self


class ResistanceProfileIn(_StrictIn):
    """PUT /resistance-profiles/{id} (admin). Codigos e regras sao validados pelo dono `domain/resistance_profile.py`;
    aqui so formato e tamanho. Substituicao completa: componentes ausentes viram `unknown`; `status` obrigatorio."""

    source: Optional[str] = Field(default=None, max_length=32)
    mechanism: Optional[str] = Field(default=None, max_length=32)
    trajectory: Optional[str] = Field(default=None, max_length=32)
    profile: Optional[str] = Field(default=None, max_length=32)
    line: Optional[str] = Field(default=None, max_length=32)
    direction_changes: Optional[str] = Field(default=None, max_length=32)
    flags: Optional[List[Annotated[str, Field(max_length=32)]]] = Field(default=None, max_length=16)
    confidence: Optional[str] = Field(default=None, max_length=16)
    status: str = Field(max_length=16)
    rationale: Optional[str] = Field(default=None, max_length=2000)
    evidence: Optional[str] = Field(default=None, max_length=4000)
    reason: Optional[str] = Field(default=None, max_length=500)


REDUNDANCY_PREVIEW_MAX_ITEMS = 30


class RedundancyPreviewItemIn(_StrictIn):
    mapping_id: StrictInt = Field(ge=1)
    equipment_id: Optional[StrictInt] = Field(default=None, ge=1)


class RedundancyPreviewIn(_StrictIn):
    """POST /workout-plan-templates/redundancy-preview. `target_index` (item novo/trocado) compara só o alvo com os
    demais; sem ele, todos os pares. `min_level` omite pares abaixo do nível (ordem do dono `exercise_redundancy`)."""

    items: List[RedundancyPreviewItemIn] = Field(min_length=1, max_length=REDUNDANCY_PREVIEW_MAX_ITEMS)
    target_index: Optional[StrictInt] = Field(default=None, ge=0)
    min_level: Optional[str] = Field(default=None, max_length=SHORT_TEXT_MAX)

    @model_validator(mode="after")
    def _target_in_range(self):
        if self.target_index is not None and self.target_index >= len(self.items):
            raise ValueError("target_index fora de items")
        return self


# O nº de ciclos é o maior nº de opções por posição: ambos vêm do dono da rotação.
REDUNDANCY_CYCLES_MAX_OPTIONS = _ROTATION_MAX_OPTIONS
REDUNDANCY_CYCLES_MAX_CYCLES = _ROTATION_MAX_OPTIONS


class RedundancyCyclesIn(_StrictIn):
    """POST /workout-plan-templates/redundancy-cycles: `items` = posições do dia, cada uma com as opções em ordem."""

    cycle_length: StrictInt = Field(ge=1, le=REDUNDANCY_CYCLES_MAX_CYCLES)
    items: List[List[RedundancyPreviewItemIn]] = Field(
        min_length=1, max_length=REDUNDANCY_PREVIEW_MAX_ITEMS
    )

    @model_validator(mode="after")
    def _options_bounded(self):
        if any(not 1 <= len(o) <= REDUNDANCY_CYCLES_MAX_OPTIONS for o in self.items):
            raise ValueError(f"cada item aceita de 1 a {REDUNDANCY_CYCLES_MAX_OPTIONS} opções")
        return self


class ResistanceSuggestIn(_StrictIn):
    """POST /resistance-profiles/suggest (admin). `equipment_exercise_ids` vence `limit`; sem ids, o job escolhe pares
    pendentes. Teto de pares por clique: `SUGGEST_MAX_PAIRS_PER_REQUEST` do dono (a rota divide em jobs)."""

    limit: StrictInt = Field(default=SUGGEST_MAX_PAIRS_PER_REQUEST, ge=1, le=SUGGEST_MAX_PAIRS_PER_REQUEST)
    equipment_exercise_ids: Optional[List[Annotated[StrictInt, Field(ge=1)]]] = Field(
        default=None, min_length=1, max_length=SUGGEST_MAX_PAIRS_PER_REQUEST
    )


__all__ = [
    "ActivityCorrectionIn",
    "BodyCompositionUpdateIn",
    "FoodItemIn",
    "FoodPortionIn",
    "GymCreateIn",
    "MealBodyIn",
    "MealIn",
    "MealItemEstimateIn",
    "MealItemIn",
    "MealItemQuickEntryIn",
    "MealParseIn",
    "MealPreviewIn",
    "MuscleGroupBodyMapIn",
    "NutritionDayIn",
    "NutritionPlanIn",
    "NutritionPlanPublishIn",
    "NutritionPlanSettingsIn",
    "PlanSuggestionCurrentIn",
    "PlanSuggestionIn",
    "ResistanceProfileIn",
    "ResistanceSuggestIn",
    "NutritionTargetsRecomputeIn",
    "SleepMetricsIn",
    "SleepMetricsUpdateIn",
    "UserCreateIn",
    "UserProfileUpdateIn",
    "UserUpdateIn",
]
