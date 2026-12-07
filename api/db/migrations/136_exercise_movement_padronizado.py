"""136 - `exercise_catalog.movement` padronizado nos 20 rotulos do dono (#460, ADR 0062).

Sem DDL. O campo "Movimento" (texto livre) passa a guardar o ROTULO canonico de
`app/domain/movement_patterns.py` (ex.: "Empurrar horizontal"); a API valida
por ele a partir de agora. Este modulo e autocontido e nao importa o dono; o
teste desta migracao confere cada rotulo contra o dono.

Dados: 124 exercicios do catalogo de producao (proposta revisada pelo usuario,
2026-12-06), menos os 4 que ja tinham o rotulo, como (id, nome, valor antigo,
rotulo novo). Cada UPDATE so age com id E nome exatos e `movement` diferente do
novo (`NOT <=>`, seguro para NULL): o valor existente, mesmo editado pelo admin,
e SUBSTITUIDO pelo padrao (decisao do usuario); ambiente com ids/nomes
diferentes nao recebe nada.

Fluxo: `plan(db)` so LE (um SELECT) e devolve os statements; `up(db)` executa um
por chamada (Data API). Reexecucao = 0 statements.

Rollback: `plan_down`/`down` restauram o valor antigo onde (id, nome) batem e
`movement` ainda e o rotulo gravado aqui.
"""

from __future__ import annotations

TABLE = "exercise_catalog"

# (exercise_catalog.id, name em producao, movement antigo, rotulo novo do dono)
REWRITE: tuple[tuple[int, str, str | None, str], ...] = (
    (1, 'Supino reto na máquina', 'Levantar', 'Empurrar horizontal'),
    (2, 'Supino inclinado na máquina', 'Empurrar', 'Empurrar horizontal'),
    (3, 'Chest Press (legado #3)', 'Empurrar', 'Empurrar horizontal'),
    (4, 'Crucifixo na máquina', 'Fechar braços', 'Adução horizontal'),
    (5, 'Crucifixo com halteres', 'Abrir e fechar braços', 'Adução horizontal'),
    (6, 'Crucifixo inverso na máquina', 'Abrir braços', 'Elevação de ombro'),
    (7, 'Puxada alta com pegada aberta', 'Puxar', 'Puxar vertical'),
    (8, 'Remada horizontal na máquina', 'Puxar', 'Puxar horizontal'),
    (9, 'Remada alta na máquina', 'Puxar', 'Puxar horizontal'),
    (10, 'Remada baixa no cabo', 'Puxar', 'Puxar horizontal'),
    (11, 'Pullover na máquina', 'Puxar', 'Puxar vertical'),
    (12, 'Desenvolvimento de ombros na máquina', 'Empurrar', 'Empurrar vertical'),
    (13, 'Desenvolvimento de ombros com halteres', 'Empurrar', 'Empurrar vertical'),
    (14, 'Elevação lateral na máquina', 'Elevar braços', 'Elevação de ombro'),
    (15, 'Extensão de tríceps scott', 'Estender cotovelos', 'Extensão de cotovelo'),
    (16, 'Tríceps pulley com barra V', 'Empurrar', 'Extensão de cotovelo'),
    (17, 'Rosca Scott com barra', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (18, 'Rosca alternada com halteres', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (19, 'Rosca inclinada com halteres', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (20, 'Extensão de joelhos na máquina', 'Estender joelhos', 'Extensão de joelho'),
    (21, 'Flexão de joelhos sentada na máquina', 'Flexionar joelhos', 'Flexão de joelho'),
    (22, 'Leg press 45°', 'Empurrar', 'Agachar'),
    (23, 'Abdução de quadril sentada na máquina', 'Abrir pernas', 'Abdução/adução de quadril'),
    (24, 'Adução de quadril sentada na máquina', 'Fechar pernas', 'Abdução/adução de quadril'),
    (25, 'Elevação de panturrilhas sentada na máquina', 'Flexão plantar', 'Panturrilha'),
    (26, 'Elevação de panturrilhas no leg press', 'Flexão plantar', 'Panturrilha'),
    (27, 'Abdominal crunch na máquina', 'Flexionar tronco', 'Tronco / core'),
    (28, 'Extensão de tronco na máquina', 'Estender tronco', 'Tronco / core'),
    (29, 'Extensão de tronco no banco romano', 'Estender tronco', 'Tronco / core'),
    (30, 'Rosca inversa com barra W/EZ', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (31, 'Rosca inversa com barra reta', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (32, 'Rosca inversa com halteres', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (33, 'Rosca inversa na polia', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (34, 'Rosca inversa com controle de punho (variação Lalá)', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (35, 'Flexão de punho com barra reta', 'Flexionar punhos', 'Punho / antebraço'),
    (36, 'Flexão de punho com halteres', 'Flexionar punhos', 'Punho / antebraço'),
    (37, 'Flexão de punho na polia', 'Flexionar punhos', 'Punho / antebraço'),
    (38, 'Flexão de dedos e punho (variação Lalá 2 em 1)', 'Fechar mão e flexionar punhos', 'Punho / antebraço'),
    (39, 'Extensão de punho com barra', 'Estender punhos', 'Punho / antebraço'),
    (40, 'Extensão de punho com halteres', 'Estender punhos', 'Punho / antebraço'),
    (41, 'Face pull na polia com corda', 'Puxar', 'Puxar horizontal'),
    (42, 'Stiff no Smith', 'Levantar', 'Dobradiça de quadril'),
    (43, 'Extensão de tríceps na máquina', 'Estender cotovelos', 'Extensão de cotovelo'),
    (44, 'Tríceps pulley com corda', 'Estender cotovelos', 'Extensão de cotovelo'),
    (45, 'Flexão de joelhos deitada na máquina', 'Flexionar joelhos', 'Flexão de joelho'),
    (46, 'Supino inclinado com halteres', 'Empurrar', 'Empurrar horizontal'),
    (47, 'Elevação frontal com halteres', 'Elevar braços à frente', 'Elevação de ombro'),
    (50, 'Elevação de panturrilhas em pé', 'Flexão plantar', 'Panturrilha'),
    (51, 'Abdômen máquina (legado #51)', 'Flexionar tronco', 'Tronco / core'),
    (52, 'Supino declinado na máquina', 'Empurrar', 'Empurrar horizontal'),
    (53, 'Supino reto com barra', 'Levantar', 'Empurrar horizontal'),
    (54, 'Crucifixo com halteres (legado #54)', 'Adução horizontal dos ombros', 'Adução horizontal'),
    (57, 'Row Articulado (legado #57)', 'Puxar', 'Puxar horizontal'),
    (59, 'Rosca direta com barra', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (60, 'Hack squat', 'Empurrar', 'Agachar'),
    (61, 'Agachamento V-Squat', 'Levantar', 'Agachar'),
    (62, 'Rosca Scott na máquina', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (63, 'Rosca inclinada na máquina', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (64, 'Extensão de tríceps acima da cabeça na máquina', 'Estender os cotovelos', 'Extensão de cotovelo'),
    (65, 'Crucifixo em pé no cabo', 'Aduzir horizontalmente os braços', 'Adução horizontal'),
    (73, 'Remada baixa na máquina', 'Puxar os braços em direção ao tronco', 'Puxar horizontal'),
    (74, 'Abdução de quadril em pé na máquina', 'Abduzir o quadril', 'Abdução/adução de quadril'),
    (75, 'Adução de quadril em pé na máquina', 'Aduzir o quadril', 'Abdução/adução de quadril'),
    (76, 'Extensão de quadril em pé na máquina', 'Estender o quadril', 'Dobradiça de quadril'),
    (77, 'Flexão de quadril em pé na máquina', 'Flexionar o quadril', 'Flexão de quadril'),
    (78, 'Flexão de joelho em pé na máquina', 'Flexionar o joelho', 'Flexão de joelho'),
    (81, 'Extensão de punho na máquina', 'Estender e enrolar os punhos', 'Punho / antebraço'),
    (82, 'Remada serrote', 'Puxar o halter em direção ao tronco', 'Puxar horizontal'),
    (83, 'Remada orbital', 'Puxar', 'Puxar horizontal'),
    (84, 'Elevação tibial na máquina', 'Realizar dorsiflexão do tornozelo', 'Dorsiflexão'),
    (86, 'Crucifixo (HD Peitoral Inferior) (legado #86)', 'Fechar braços', 'Adução horizontal'),
    (87, 'Crucifixo (HumanSport Shoulder Chest) (legado #87)', 'Fechar braços', 'Adução horizontal'),
    (88, 'Chest Press (HumanSport Shoulder Chest) (legado #88)', 'Empurrar', 'Empurrar horizontal'),
    (89, 'Desenvolvimento de ombro na máquina (HumanSport Shoulder Chest) (legado #89)', 'Empurrar', 'Empurrar vertical'),
    (90, 'Elevação frontal na máquina', 'Elevar braços à frente', 'Elevação de ombro'),
    (91, 'Rosca de bíceps na máquina', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (92, 'Flexão de punho com barra W/EZ', 'Flexionar punhos', 'Punho / antebraço'),
    (93, 'Elevação lateral com halteres', 'Elevar braços', 'Elevação de ombro'),
    (94, 'Rotação externa do ombro na polia', 'Rotacionar externamente o ombro', 'Rotação de ombro'),
    (95, 'Rotação interna do ombro na polia', 'Rotacionar internamente o ombro', 'Rotação de ombro'),
    (96, 'Rosca martelo com halteres', 'Flexionar os cotovelos com pegada neutra', 'Flexão de cotovelo'),
    (97, 'Supino Inclinado Convergente (Plate) (legado #97)', 'Empurrar para frente e para cima', 'Empurrar horizontal'),
    (98, 'Supino Declinado Convergente (Stack) (legado #98)', 'Empurrar', 'Empurrar horizontal'),
    (99, 'Supino Inclinado Convergente (Stack) (legado #99)', 'Empurrar para frente e para cima', 'Empurrar horizontal'),
    (100, 'Remada orbital aberta', 'Puxar as alças em direção ao tronco com cotovelos abertos', 'Puxar horizontal'),
    (101, 'Extensão de tríceps acima da cabeça com halter', 'Estender os cotovelos acima da cabeça', 'Extensão de cotovelo'),
    (102, 'Elevação de panturrilhas no hack squat', 'Flexão plantar', 'Panturrilha'),
    (104, 'Super Horizontal Multi Press (legado #104)', 'Empurrar as alças para frente/acima realizando adução horizontal e flexão do ombro + extensão do cotovelo', 'Empurrar horizontal'),
    (105, 'Supino reto aberto na máquina', 'Adução horizontal do ombro + extensão do cotovelo', 'Empurrar horizontal'),
    (106, 'Desenvolvimento de Ombros Pro Hammer Heavy Strength (legado #106)', 'Press vertical acima da cabeça', 'Empurrar vertical'),
    (107, 'Flexão de Punho na Máquina (legado #107)', 'Estender e enrolar os punhos', 'Punho / antebraço'),
    (109, 'Tríceps na Roldana com Barra Reta', 'Estender os cotovelos para baixo', 'Extensão de cotovelo'),
    (110, 'Flexão de punho na máquina', 'Enrolar e estender os punhos', 'Punho / antebraço'),
    (111, 'Remada curvada no orbital row', 'Puxar', 'Puxar horizontal'),
    (112, 'Remada baixa na máquina com pegada neutra fechada', 'Puxar', 'Puxar horizontal'),
    (113, 'Remada baixa na máquina com pegada aberta', 'Puxar', 'Puxar horizontal'),
    (114, 'Elevação de Joelhos na Estação Vertical', 'Flexão de quadril com elevação dos joelhos e retroversão pélvica no final', 'Tronco / core'),
    (115, 'Elevação de Pernas na Estação Vertical', 'Flexão de quadril mantendo os joelhos estendidos, com elevação das pernas e retroversão pélvica no final', 'Tronco / core'),
    (117, 'Rosca direta no cabo', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (118, 'Rosca Direta com Corda', 'Flexionar cotovelos', 'Flexão de cotovelo'),
    (119, 'Abdominal no banco declinado', 'Flexão do tronco em direção às coxas', 'Tronco / core'),
    (120, 'Reverse V-Squat', 'Flexão de quadris e joelhos', 'Agachar'),
    (121, 'Elevação Lateral no HumanSport', 'Abdução do ombro elevando o braço lateralmente', 'Elevação de ombro'),
    (122, 'Puxada alta com pegada neutra fechada', 'Puxar', 'Puxar vertical'),
    (123, 'Supino inclinado com barra', 'Empurrar', 'Empurrar horizontal'),
    (124, 'Meio levantamento terra', 'Puxar', 'Dobradiça de quadril'),
    (125, 'Elevação pélvica articulada', 'Elevação', 'Dobradiça de quadril'),
    (126, 'Barra Fixa Assistida', 'Puxar', 'Puxar vertical'),
    (127, 'Mergulho assistido', 'Empurrar', 'Empurrar vertical'),
    (128, 'Levantamento terra', 'Elevar a barra do chão por extensão coordenada de joelhos e quadris até atingir a posição ereta', 'Dobradiça de quadril'),
    (129, 'Rosca zottman', 'Ascendente, descendente', 'Flexão de cotovelo'),
    (130, 'Extensão de quadril 3D', 'Extensão do quadril contra a alavanca articulada', 'Dobradiça de quadril'),
    (131, 'Supino reto com halteres', 'Empurrar', 'Empurrar horizontal'),
    (133, 'Leg press 90º', 'Empurrar', 'Agachar'),
    (134, 'Elevação frontal na polia', 'Levantar', 'Elevação de ombro'),
    (135, 'Elevação lateral na polia', 'Levantar', 'Elevação de ombro'),
    (136, 'Extensão de tríceps acima da cabeça no crossover', 'Puxar', 'Extensão de cotovelo'),
    (137, 'Prancha Isométrica', 'Manutenção isométrica do tronco em posição neutra', 'Tronco / core'),
    (138, 'Tríceps Francês na Polia', 'Extensão dos cotovelos com os braços elevados acima da cabeça', 'Extensão de cotovelo'),
    (139, 'Leg Press 180° Convergente', 'Empurrar flexionando os joelhos', 'Agachar'),
)

UPDATE_SQL = f"UPDATE {TABLE} SET movement = %s WHERE id = %s AND name = %s AND NOT (movement <=> %s)"
DOWN_SQL = f"UPDATE {TABLE} SET movement = %s WHERE id = %s AND name = %s AND movement = %s"


class ExerciseMovementMigrationError(Exception):
    """Estado incompativel; nenhum statement desta execucao foi aplicado."""


def _text(value) -> str | None:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8")
    return None if value is None else str(value)


def _table_exists(db) -> bool:
    return bool(
        db.query(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (TABLE,),
        )
    )


def _current(db) -> dict[int, tuple[str | None, str | None]]:
    ids = tuple(item[0] for item in REWRITE)
    marks = ", ".join(["%s"] * len(ids))
    rows = db.query(f"SELECT id, name, movement FROM {TABLE} WHERE id IN ({marks})", ids)
    return {int(row["id"]): (_text(row["name"]), _text(row["movement"])) for row in rows}


def _ensure_table(db) -> bool:
    if _table_exists(db):
        return True
    if getattr(db, "dry_run", False):
        return False
    raise ExerciseMovementMigrationError(f"136: tabela {TABLE} nao existe. Nenhum statement executado.")


def plan(db) -> list[tuple[str, tuple | None]]:
    """Somente leitura. Devolve [(sql, params)] a executar, na ordem."""
    if not _ensure_table(db):
        return []
    current = _current(db)
    return [
        (UPDATE_SQL, (new, exercise_id, name, new))
        for exercise_id, name, _old, new in REWRITE
        if exercise_id in current and current[exercise_id][0] == name and current[exercise_id][1] != new
    ]


def plan_down(db) -> list[tuple[str, tuple | None]]:
    if not _ensure_table(db):
        return []
    current = _current(db)
    return [
        (DOWN_SQL, (old, exercise_id, name, new))
        for exercise_id, name, old, new in REWRITE
        if current.get(exercise_id) == (name, new)
    ]


def up(db):
    for sql, params in plan(db):
        db.execute(sql, params)


def down(db):
    for sql, params in plan_down(db):
        db.execute(sql, params)
