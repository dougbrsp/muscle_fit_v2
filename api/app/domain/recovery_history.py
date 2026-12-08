"""Contrato do retrato de recuperacao em data passada (#473).

Dono: `intelligence/muscle_recovery_service.py`, que reexporta estas
constantes. Ficam num modulo leve (sem servico nem banco) para o
`mcp_server` interpolar os numeros na descricao da ferramenta sem carregar
`app.intelligence`."""

from __future__ import annotations

# Quantos dias para tras o retrato pode ser reconstruido (hoje ate D-7,
# inclusive, no fuso do usuario).
RECOVERY_HISTORY_MAX_DAYS_BACK = 7
# Unidade/escala dos campos expostos no retrato resumido (`snapshot_group`).
RECOVERY_PCT_SCALE = "0-100 %"
READINESS_STATUS_SCALE = "READY|REDUCED_DOSE|NO_DIRECT_WORK"
# Filtro `muscle_group_ids` (ids separados por virgula): teto de ids e de digitos por id.
RECOVERY_MUSCLE_GROUP_IDS_MAX = 50
RECOVERY_MUSCLE_GROUP_ID_MAX_DIGITS = 9
RECOVERY_MUSCLE_GROUP_IDS_PATTERN = (
    rf"^\d{{1,{RECOVERY_MUSCLE_GROUP_ID_MAX_DIGITS}}}"
    rf"(,\d{{1,{RECOVERY_MUSCLE_GROUP_ID_MAX_DIGITS}}}){{0,{RECOVERY_MUSCLE_GROUP_IDS_MAX - 1}}}$"
)
# Maior texto que o padrao aceita (50 ids de 9 digitos + 49 virgulas = 499).
RECOVERY_MUSCLE_GROUP_IDS_MAX_LENGTH = (
    RECOVERY_MUSCLE_GROUP_IDS_MAX * (RECOVERY_MUSCLE_GROUP_ID_MAX_DIGITS + 1) - 1
)
