"""Backfill F1: marca los beneficios de alianza existentes como ``legacy``.

Se ejecuta por lotes para no mantener una transacción larga. Es idempotente:
solo toca filas cuya modalidad aún es NULL. La reversa restaura los valores
anteriores solo en filas ``legacy``.
"""

from django.db import migrations


def backfill_recompensas(apps, schema_editor=None, batch_size=500):
    Recompensa = apps.get_model('core', 'Recompensa')
    queryset = Recompensa.objects.filter(
        alianza__isnull=False,
        modalidad_alianza__isnull=True,
    ).order_by('pk')
    while True:
        ids = list(queryset.values_list('pk', flat=True)[:batch_size])
        if not ids:
            break
        Recompensa.objects.filter(pk__in=ids).update(
            modalidad_alianza='legacy',
            frecuencia_obtencion='por_visita',
            ambito_canje='todas',
            aprobacion_fuente='no_requerida',
        )


def revertir_recompensas(apps, schema_editor=None):
    Recompensa = apps.get_model('core', 'Recompensa')
    Recompensa.objects.filter(
        alianza__isnull=False,
        modalidad_alianza='legacy',
    ).update(
        modalidad_alianza=None,
        frecuencia_obtencion='unica',
        ambito_canje='todas',
        aprobacion_fuente='no_requerida',
    )


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('core', '0025_alianza_ab_esquema'),
    ]

    operations = [
        migrations.RunPython(
            backfill_recompensas,
            revertir_recompensas,
        ),
    ]
