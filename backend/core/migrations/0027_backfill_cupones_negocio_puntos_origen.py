"""Backfill F1: registra el negocio emisor de puntos de los cupones históricos.

Solo aplica a cupones de recompensas de alianza adquiridos con puntos y con
costo mayor que cero, donde el descuento efectivamente ocurrió en el negocio
del cupón. Meta, admin y cupones sin costo conservan el campo en NULL.
"""

from django.db import migrations
from django.db.models import F


def backfill_cupones(apps, schema_editor=None, batch_size=500):
    CuponUsuario = apps.get_model('core', 'CuponUsuario')
    queryset = CuponUsuario.objects.filter(
        recompensa__alianza__isnull=False,
        origen='puntos',
        costo_pagado__gt=0,
        negocio__isnull=False,
        negocio_puntos_origen__isnull=True,
    ).order_by('pk')
    while True:
        ids = list(queryset.values_list('pk', flat=True)[:batch_size])
        if not ids:
            break
        CuponUsuario.objects.filter(pk__in=ids).update(
            negocio_puntos_origen_id=F('negocio_id'),
        )


def revertir_cupones(apps, schema_editor=None):
    CuponUsuario = apps.get_model('core', 'CuponUsuario')
    CuponUsuario.objects.filter(
        recompensa__alianza__isnull=False,
        origen='puntos',
        costo_pagado__gt=0,
        negocio_puntos_origen_id=F('negocio_id'),
    ).update(negocio_puntos_origen=None)


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('core', '0026_backfill_recompensas_alianza_legacy'),
    ]

    operations = [
        migrations.RunPython(
            backfill_cupones,
            revertir_cupones,
        ),
    ]
