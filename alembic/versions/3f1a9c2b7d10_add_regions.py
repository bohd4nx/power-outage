"""Додати довідкову таблицю областей

Revision ID: 3f1a9c2b7d10
Revises:
Create Date: 2026-11-11 21:30:00
"""

import sqlalchemy as sa

from alembic import op

revision = "3f1a9c2b7d10"
down_revision = None
branch_labels = None
depends_on = None

# Заморожена копія: міграція не повинна залежати від сьогоднішнього коду.
NAMES = {
    "avtonomna-respublika-krym": (
        "Автономна Республіка Крим",
        "Autonomous Republic of Crimea",
    ),
    "vinnytska-oblast": ("Вінницька область", "Vinnytsia Oblast"),
    "volynska-oblast": ("Волинська область", "Volyn Oblast"),
    "dnipropetrovska-oblast": ("Дніпропетровська область", "Dnipropetrovsk Oblast"),
    "donetska-oblast": ("Донецька область", "Donetsk Oblast"),
    "zhytomyrska-oblast": ("Житомирська область", "Zhytomyr Oblast"),
    "zakarpatska-oblast": ("Закарпатська область", "Zakarpattia Oblast"),
    "zaporizka-oblast": ("Запорізька область", "Zaporizhzhia Oblast"),
    "ivano-frankivska-oblast": ("Івано-Франківська область", "Ivano-Frankivsk Oblast"),
    "kyivska-oblast": ("Київська область", "Kyiv Oblast"),
    "kirovohradska-oblast": ("Кіровоградська область", "Kirovohrad Oblast"),
    "luhanska-oblast": ("Луганська область", "Luhansk Oblast"),
    "lvivska-oblast": ("Львівська область", "Lviv Oblast"),
    "mykolaivska-oblast": ("Миколаївська область", "Mykolaiv Oblast"),
    "odeska-oblast": ("Одеська область", "Odesa Oblast"),
    "poltavska-oblast": ("Полтавська область", "Poltava Oblast"),
    "rivnenska-oblast": ("Рівненська область", "Rivne Oblast"),
    "sumska-oblast": ("Сумська область", "Sumy Oblast"),
    "ternopilska-oblast": ("Тернопільська область", "Ternopil Oblast"),
    "kharkivska-oblast": ("Харківська область", "Kharkiv Oblast"),
    "khersonska-oblast": ("Херсонська область", "Kherson Oblast"),
    "khmelnytska-oblast": ("Хмельницька область", "Khmelnytskyi Oblast"),
    "cherkaska-oblast": ("Черкаська область", "Cherkasy Oblast"),
    "chernivetska-oblast": ("Чернівецька область", "Chernivtsi Oblast"),
    "chernihivska-oblast": ("Чернігівська область", "Chernihiv Oblast"),
    "kyiv": ("Київ", "Kyiv"),
}


def upgrade() -> None:
    regions = op.create_table(
        "regions",
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name_ua", sa.String(length=128), nullable=False),
        sa.Column("name_en", sa.String(length=128), nullable=False),
        sa.PrimaryKeyConstraint("slug", name=op.f("pk_regions")),
    )
    op.bulk_insert(
        regions,
        [
            {"slug": slug, "name_ua": name_ua, "name_en": name_en}
            for slug, (name_ua, name_en) in NAMES.items()
        ],
    )


def downgrade() -> None:
    op.drop_table("regions")
