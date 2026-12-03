"""Cierra el esquema F1 validando el CHECK de modalidades A/B.

El CHECK se agregó NOT VALID para evitar un escaneo con lock exclusivo. Aquí
se valida sin bloquear escrituras. El índice único parcial de visitas ya
queda creado (CONCURRENTLY) en 0025 y PostgreSQL lo usa como UniqueConstraint
condicional; no se convierte en constraint porque PostgreSQL no permite
``UNIQUE USING INDEX`` sobre índices parciales.
"""

from django.db import migrations


VALIDAR_CHECK = """
SET LOCAL lock_timeout = '2s';
ALTER TABLE "core_recompensa"
VALIDATE CONSTRAINT "recompensa_alianza_ab_valida";
"""


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('core', '0028_backfill_movimientos_cupon_alianza'),
    ]

    operations = [
        migrations.RunSQL(
            VALIDAR_CHECK,
            migrations.RunSQL.noop,
        ),
    ]
