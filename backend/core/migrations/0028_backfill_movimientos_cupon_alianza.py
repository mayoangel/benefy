"""Backfill F1 de trazabilidad de puntos y reporte de anomalías de alianza.

Correlaciona los movimientos de consumo históricos con su cupón usando el
usuario y la referencia ``adquisicion:{clave_idempotencia}``. Es idempotente.
Las recompensas con alianza y sin negocio se reportan, nunca se corrigen.
"""

from django.db import migrations


def backfill_movimientos(apps, schema_editor=None, batch_size=500):
    CuponUsuario = apps.get_model('core', 'CuponUsuario')
    MovimientoPuntos = apps.get_model('core', 'MovimientoPuntos')
    cupones = CuponUsuario.objects.filter(
        clave_idempotencia__isnull=False,
    ).order_by('pk')
    for cupon in cupones.iterator(chunk_size=batch_size):
        MovimientoPuntos.objects.filter(
            usuario_id=cupon.usuario_id,
            referencia=f'adquisicion:{cupon.clave_idempotencia}',
            tipo='consumido',
            cupon__isnull=True,
        ).update(cupon_id=cupon.pk)


def revertir_movimientos(apps, schema_editor=None, batch_size=500):
    CuponUsuario = apps.get_model('core', 'CuponUsuario')
    MovimientoPuntos = apps.get_model('core', 'MovimientoPuntos')
    cupones = CuponUsuario.objects.filter(
        clave_idempotencia__isnull=False,
    ).order_by('pk')
    for cupon in cupones.iterator(chunk_size=batch_size):
        MovimientoPuntos.objects.filter(
            usuario_id=cupon.usuario_id,
            referencia=f'adquisicion:{cupon.clave_idempotencia}',
            tipo='consumido',
            cupon_id=cupon.pk,
        ).update(cupon=None)


def detectar_anomalias_recompensas(apps):
    """Recompensas con alianza pero sin negocio: no se reparan en F1."""
    Recompensa = apps.get_model('core', 'Recompensa')
    return list(
        Recompensa.objects.filter(
            alianza__isnull=False,
            negocio__isnull=True,
        ).order_by('pk').values_list('pk', flat=True)
    )


def reportar_anomalias(apps):
    ids = detectar_anomalias_recompensas(apps)
    if ids:
        muestra = ', '.join(str(pk) for pk in ids[:50])
        print(
            '[alianzas F1] ALERTA: '
            f'{len(ids)} recompensa(s) con alianza y negocio NULL: {muestra}'
            + (' ...' if len(ids) > 50 else '')
        )
    else:
        print('[alianzas F1] Sin recompensas con alianza y negocio NULL.')
    return ids


def backfill_y_reportar(apps, schema_editor=None):
    backfill_movimientos(apps, schema_editor)
    reportar_anomalias(apps)


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('core', '0027_backfill_cupones_negocio_puntos_origen'),
    ]

    operations = [
        migrations.RunPython(
            backfill_y_reportar,
            revertir_movimientos,
        ),
    ]
