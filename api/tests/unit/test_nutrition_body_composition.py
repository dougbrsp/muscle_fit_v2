"""Composição corporal (dono `app/domain/nutrition/body_composition.py`): Marinha
dos EUA, MLG, FFMI normalizado, cintura/altura, peso-alvo e escolha do %G."""

from __future__ import annotations

import json

import pytest

from app.domain.nutrition import body_composition as bc
from app.domain.nutrition.anthropometrics import Sex, Subject

# Forma métrica em cm (decisão do usuário de 18/12/2026), esperado calculado à mão:
# homem 177,8 / pescoço 38,1 / abdômen 86,36 -> 17,435 %;
# mulher 165,1 / pescoço 33,02 / cintura 76,2 / quadril 96,52 -> 28,257 %.
H = 177.8
M = 165.1


@pytest.mark.parametrize(
    ("sexo", "altura", "pescoco", "cintura", "quadril", "esperado"),
    [
        (Sex.MALE, H, 38.1, 86.36, None, pytest.approx(17.435, abs=1e-3)),
        (Sex.MALE, "180", "40", "85", None, pytest.approx(14.531, abs=1e-3)),
        (Sex.FEMALE, M, 33.02, 76.2, 96.52, pytest.approx(28.257, abs=1e-3)),
        (Sex.FEMALE, M, 33.02, 76.2, None, None),  # mulher exige quadril
        (Sex.OTHER, H, 38.1, 86.36, None, None),
        (None, H, 38.1, 86.36, None, None),
        (Sex.MALE, H, None, 86.36, None, None),  # exige `neck`
        (Sex.MALE, H, 90.0, 86.36, None, None),  # abdômen <= pescoço: log impossível
        (Sex.MALE, 90.0, 38.1, 86.36, None, None),  # altura fora da faixa
        (Sex.MALE, H, 0, 86.36, None, None),  # pescoço não positivo
    ],
)
def test_navy_body_fat(sexo, altura, pescoco, cintura, quadril, esperado):
    assert bc.navy_body_fat(sexo, altura, pescoco, cintura, quadril) == esperado


def test_constantes_da_marinha():
    assert bc.NAVY_MALE == (1.0324, 0.19077, 0.15456)
    assert bc.NAVY_FEMALE == (1.29579, 0.35004, 0.22100)
    assert (bc.NAVY_SIRI_NUMERATOR, bc.NAVY_SIRI_OFFSET) == (495.0, 450.0)
    assert (bc.NAVY_TYPICAL_ERROR_PP_MIN, bc.NAVY_TYPICAL_ERROR_PP_MAX) == (3, 4)
    assert not hasattr(bc, "CM_PER_INCH")


@pytest.mark.parametrize(
    ("peso", "bf", "mlg", "mg"),
    [(80, 15, 68.0, 12.0), (60, 25, 45.0, 15.0), (80, 70, None, None), (80, 2, None, None), (None, 15, None, None)],
)
def test_ffm_e_fat_mass(peso, bf, mlg, mg):
    assert bc.ffm_kg(peso, bf) == (pytest.approx(mlg) if mlg is not None else None)
    assert bc.fat_mass_kg(peso, bf) == (pytest.approx(mg) if mg is not None else None)


def test_resolved_ffm_prefere_a_informada_e_deriva_do_percentual():
    informada = Subject(sex=Sex.MALE, age_years=35, height_cm=180.0, weight_kg=80.0, body_fat_percent=15.0, fat_free_mass_kg=66.0)
    assert bc.resolved_ffm_kg(informada) == 66.0
    assert bc.resolved_fat_mass_kg(informada) == pytest.approx(12.0)  # por %G
    derivada = Subject(sex=Sex.MALE, age_years=35, height_cm=180.0, weight_kg=80.0, body_fat_percent=15.0)
    assert bc.resolved_ffm_kg(derivada) == pytest.approx(68.0)
    so_mlg = Subject(sex=Sex.MALE, age_years=35, height_cm=180.0, weight_kg=80.0, fat_free_mass_kg=66.0)
    assert bc.resolved_fat_mass_kg(so_mlg) == pytest.approx(14.0)  # peso − MLG
    nada = Subject(sex=Sex.MALE, age_years=35, height_cm=180.0, weight_kg=80.0)
    assert bc.resolved_ffm_kg(nada) is None and bc.resolved_fat_mass_kg(nada) is None


def test_ffmi_e_normalizacao_de_kouri():
    assert bc.ffmi(68, 180) == pytest.approx(68 / 1.8**2)
    assert bc.ffmi_normalized(68, 180) == pytest.approx(bc.ffmi(68, 180))  # 1,80 m: sem ajuste
    assert bc.ffmi_normalized(68, 170) == pytest.approx(68 / 1.7**2 + 6.1 * (1.8 - 1.7))
    assert bc.ffmi_normalized(68, 190) < bc.ffmi(68, 190)
    assert bc.ffmi(None, 180) is None and bc.ffmi_normalized(68, 90) is None
    assert bc.FFMI_NATURAL_REFERENCE_MAX == 25.0


def test_cintura_altura():
    assert bc.waist_to_height(85, 180) == pytest.approx(85 / 180)
    assert bc.waist_to_height_is_healthy(bc.waist_to_height(85, 180)) is True
    assert bc.waist_to_height_is_healthy(bc.waist_to_height(95, 180)) is False
    assert bc.waist_to_height(85, None) is None and bc.waist_to_height_is_healthy(None) is None
    assert bc.WHTR_HEALTHY_MAX == 0.5


def test_peso_alvo_para_percentual_de_gordura():
    assert bc.target_weight_for_body_fat(68, 10) == pytest.approx(68 / 0.9)
    assert bc.target_weight_for_body_fat(68, 70) is None
    assert bc.target_weight_for_body_fat(None, 10) is None


def test_resolve_body_fat_segue_a_prioridade_e_valida_a_faixa():
    assert bc.BODY_FAT_METHOD_PRIORITY == (bc.BodyFatMethod.BIOIMPEDANCE, bc.BodyFatMethod.NAVY)
    bio = bc.resolve_body_fat(bioimpedance_percent=18, navy_percent=20)
    assert (bio.percent, bio.method) == (18.0, bc.BodyFatMethod.BIOIMPEDANCE)
    navy = bc.resolve_body_fat(bioimpedance_percent=None, navy_percent=20)
    assert (navy.percent, navy.method) == (20.0, bc.BodyFatMethod.NAVY)
    invalida = bc.resolve_body_fat(bioimpedance_percent=70, navy_percent=20)
    assert invalida.method == bc.BodyFatMethod.NAVY
    assert invalida.limitations == (f"{bc.LIMIT_BODY_FAT_OUT_OF_RANGE}:bioimpedance",)
    nada = bc.resolve_body_fat()
    assert nada.percent is None and nada.method is None and bc.LIMIT_BODY_FAT_MISSING in nada.limitations
    json.dumps(nada.to_dict())
    assert bc.BODY_FAT_RANGE_VALID == (3.0, 60.0)
