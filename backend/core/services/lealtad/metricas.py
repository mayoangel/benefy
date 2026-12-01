"""Métricas básicas del panel del negocio."""

from datetime import datetime, time, timedelta

from django.db.models import Count, Sum

from core import models
from core.utils.tiempo import zona_del_negocio


def _resumen_periodo(negocio, visitas_base, canjes_base, desde, hasta, incluir_totales):
    zona = zona_del_negocio(negocio)
    inicio = datetime.combine(desde, time.min, tzinfo=zona)
    fin = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=zona)
    visitas = visitas_base.filter(fecha_negocio__range=(desde, hasta))
    clientes_previos = visitas_base.filter(
        fecha_negocio__lt=desde,
    ).values('usuario')
    canjes = canjes_base.filter(fecha__gte=inicio, fecha__lt=fin)

    resumen = {
        'visitas_validas': visitas.count(),
        'clientes_unicos': visitas.values('usuario').distinct().count(),
        'clientes_recurrentes': visitas.filter(
            usuario__in=clientes_previos,
        ).values('usuario').distinct().count(),
        'cupones_canjeados': canjes.count(),
    }

    if incluir_totales:
        movimientos = models.MovimientoPuntos.objects.filter(
            negocio=negocio,
            fecha__gte=inicio,
            fecha__lt=fin,
        )
        cupones = models.CuponUsuario.objects.filter(
            negocio=negocio,
            fecha_emision__gte=inicio,
            fecha_emision__lt=fin,
        )
        ciclos = models.CicloTarjeta.objects.filter(
            negocio=negocio,
            estado='completado',
            fecha_fin__gte=inicio,
            fecha_fin__lt=fin,
        )
        resumen.update({
            'puntos_otorgados': movimientos.filter(tipo='otorgado').aggregate(
                total=Sum('cantidad'),
            )['total'] or 0,
            'puntos_consumidos': abs(movimientos.filter(
                tipo='consumido',
            ).aggregate(total=Sum('cantidad'))['total'] or 0),
            'cupones_emitidos': cupones.count(),
            'tarjetas_completadas': ciclos.count(),
        })
    else:
        resumen.update({
            'puntos_otorgados': None,
            'puntos_consumidos': None,
            'cupones_emitidos': None,
            'tarjetas_completadas': None,
        })

    return resumen


def metricas_negocio(negocio, desde, hasta, sucursales=None, incluir_totales=True):
    """Métricas del negocio o de una o varias sucursales.

    Los puntos, la emisión de cupones y los ciclos no tienen sucursal propia;
    para un alcance por sucursal se devuelven como ``None`` para no mezclar
    datos de todo el negocio.
    """
    visitas_base = models.RegistroActividad.objects.filter(
        negocio=negocio,
        tipo='visita',
        es_valida=True,
    )
    canjes_base = models.Canje.objects.filter(
        negocio=negocio,
        anulado=False,
    )
    if sucursales is not None:
        visitas_base = visitas_base.filter(sucursal__in=sucursales)
        canjes_base = canjes_base.filter(sucursal__in=sucursales)

    duracion = (hasta - desde).days + 1
    anterior_hasta = desde - timedelta(days=1)
    anterior_desde = anterior_hasta - timedelta(days=duracion - 1)

    resumen = _resumen_periodo(
        negocio, visitas_base, canjes_base, desde, hasta, incluir_totales,
    )
    resumen_anterior = _resumen_periodo(
        negocio, visitas_base, canjes_base,
        anterior_desde, anterior_hasta, incluir_totales,
    )

    zona = zona_del_negocio(negocio)
    inicio = datetime.combine(desde, time.min, tzinfo=zona)
    fin = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=zona)
    visitas = visitas_base.filter(fecha_negocio__range=(desde, hasta))
    canjes = canjes_base.filter(fecha__gte=inicio, fecha__lt=fin)
    top = canjes.values('cupon__titulo_beneficio').annotate(
        total=Count('id'),
    ).order_by('-total', 'cupon__titulo_beneficio')[:3] if incluir_totales else []

    return {
        'desde': desde.isoformat(),
        'hasta': hasta.isoformat(),
        'alcance': 'negocio' if incluir_totales else 'sucursal',
        'sucursales': [sucursal.pk for sucursal in sucursales] if sucursales is not None else [],
        **resumen,
        'visitas_por_dia': [
            {
                'fecha': fila['fecha_negocio'].isoformat(),
                'total': fila['total'],
            }
            for fila in visitas.values('fecha_negocio').annotate(
                total=Count('id'),
            ).order_by('fecha_negocio')
        ],
        'periodo_anterior': {
            'desde': anterior_desde.isoformat(),
            'hasta': anterior_hasta.isoformat(),
            **resumen_anterior,
        },
        'top_recompensas': [
            {'titulo': fila['cupon__titulo_beneficio'] or 'Sin título', 'total': fila['total']}
            for fila in top
        ],
    }
