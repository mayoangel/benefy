"""Emisión automática de beneficios de alianza por visita (modalidad A)."""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q

from core import models
from core.services.lealtad.cupones import _calcular_expiracion
from core.services.lealtad.errores import ConfiguracionInvalida, ErrorLealtad
from core.utils.tiempo import ahora_utc, rango_utc_negocio, zona_del_negocio

logger = logging.getLogger(__name__)

FRECUENCIAS_SOPORTADAS = {'unica', 'por_visita', 'semanal', 'mensual'}


def _canje_snapshot(recompensa):
    """Congela el alcance de canje vigente al momento de emitir el cupón."""
    if recompensa.ambito_canje == 'seleccionadas':
        sucursales = [
            {'id': sucursal.pk, 'nombre': sucursal.nombre}
            for sucursal in recompensa.sucursales_autorizadas.order_by('pk')
        ]
        return {'ambito': 'seleccionadas', 'sucursales': sucursales}
    return {'ambito': 'todas'}


def _ventana_frecuencia(recompensa, ahora):
    """Límites UTC [inicio, fin) de la semana o mes local del negocio fuente."""
    negocio = recompensa.negocio_fuente
    if negocio is None:
        raise ConfiguracionInvalida(
            'El beneficio de alianza no tiene un negocio fuente configurado.'
        )
    local = ahora.astimezone(zona_del_negocio(negocio)).date()
    if recompensa.frecuencia_obtencion == 'semanal':
        desde = local - timedelta(days=local.weekday())
        hasta = desde + timedelta(days=6)
    else:
        desde = local.replace(day=1)
        hasta = (desde.replace(day=28) + timedelta(days=4)).replace(day=1)
        hasta -= timedelta(days=1)
    return rango_utc_negocio(negocio, desde=desde, hasta=hasta)


def _limite_alcanzado(usuario, recompensa, ahora):
    """Cuenta emisiones históricas, aunque sus cupones hayan vencido o se anulen."""
    if recompensa.frecuencia_obtencion not in FRECUENCIAS_SOPORTADAS:
        raise ConfiguracionInvalida(
            'La frecuencia de obtención del beneficio no es válida.'
        )
    emisiones = models.CuponUsuario.objects.filter(
        usuario=usuario,
        recompensa=recompensa,
    )
    if (
        recompensa.maximo_por_cliente is not None
        and emisiones.count() >= recompensa.maximo_por_cliente
    ):
        return True
    if recompensa.frecuencia_obtencion == 'unica':
        return emisiones.exists()
    if recompensa.frecuencia_obtencion in ('semanal', 'mensual'):
        desde, hasta = _ventana_frecuencia(recompensa, ahora)
        return emisiones.filter(
            fecha_emision__gte=desde,
            fecha_emision__lt=hasta,
        ).exists()
    return False


def _elegible(recompensa, visita, ahora):
    """Revalida la elegibilidad bajo el bloqueo de la recompensa."""
    alianza = recompensa.alianza
    if recompensa.negocio_fuente_id != visita.negocio_id:
        return False
    if recompensa.modalidad_alianza != 'visita' or not recompensa.status:
        return False
    if recompensa.negocio_id is None or not recompensa.negocio.status:
        return False
    if recompensa.aprobacion_fuente != 'no_requerida':
        return False
    if alianza is None or alianza.status != 'activa':
        return False
    if recompensa.negocio_id not in (alianza.negocio1_id, alianza.negocio2_id):
        return False
    fuente_id = recompensa.negocio_fuente_id
    if fuente_id not in (alianza.negocio1_id, alianza.negocio2_id):
        return False
    if fuente_id == recompensa.negocio_id:
        return False
    if not (alianza.fecha_inicio <= ahora <= alianza.fecha_fin):
        return False
    if recompensa.campana_inicio and recompensa.campana_inicio > ahora:
        return False
    if recompensa.campana_fin and recompensa.campana_fin < ahora:
        return False
    if (
        recompensa.cantidad_disponible is not None
        and recompensa.cantidad_disponible <= 0
    ):
        return False
    return True


def _recompensas_candidatas(visita, ahora):
    return list(
        models.Recompensa.objects.filter(
            modalidad_alianza='visita',
            status=True,
            negocio_fuente_id=visita.negocio_id,
            negocio__status=True,
            aprobacion_fuente='no_requerida',
            alianza__status='activa',
            alianza__fecha_inicio__lte=ahora,
            alianza__fecha_fin__gte=ahora,
        ).filter(
            Q(campana_inicio__isnull=True) | Q(campana_inicio__lte=ahora),
        ).filter(
            Q(campana_fin__isnull=True) | Q(campana_fin__gte=ahora),
        ).filter(
            Q(cantidad_disponible__isnull=True) | Q(cantidad_disponible__gt=0),
        ).order_by('pk').values_list('pk', flat=True),
    )


def emitir_beneficios_alianza(*, usuario, visita, ahora=None):
    """Emite los cupones A que correspondan a una visita válida.

    Un beneficio defectuoso no revierte la visita, los puntos, los sellos ni el
    resto de beneficios: cada emisión vive en su propio savepoint.
    """
    if not getattr(settings, 'BENEFY_ALIANZAS_AB', False):
        return []
    ahora = ahora or ahora_utc()
    if visita is None or visita.tipo != 'visita' or not visita.es_valida:
        return []
    if visita.usuario_id != usuario.pk:
        raise ValueError('La visita no pertenece al usuario indicado.')
    if visita.negocio_id is None:
        return []

    emitidos = []
    for recompensa_id in _recompensas_candidatas(visita, ahora):
        try:
            with transaction.atomic():
                recompensa = models.Recompensa.objects.select_for_update(
                    of=('self',),
                ).select_related(
                    'negocio', 'negocio_fuente', 'alianza',
                ).get(pk=recompensa_id)

                if not _elegible(recompensa, visita, ahora):
                    continue
                if _limite_alcanzado(usuario, recompensa, ahora):
                    continue

                expiracion = _calcular_expiracion(recompensa, ahora)
                if recompensa.cantidad_disponible is not None:
                    recompensa.cantidad_disponible -= 1
                    recompensa.save(update_fields=['cantidad_disponible'])

                cupon = models.CuponUsuario.objects.create(
                    usuario=usuario,
                    recompensa=recompensa,
                    negocio=recompensa.negocio,
                    origen='alianza_visita',
                    status='disponible',
                    fecha_expiracion=expiracion,
                    titulo_beneficio=recompensa.titulo,
                    descripcion_beneficio=recompensa.descripcion,
                    tipo_beneficio=recompensa.tipo,
                    descuento_beneficio=recompensa.descuento,
                    condiciones_beneficio=recompensa.terminos_condiciones,
                    costo_pagado=0,
                    visita_origen=visita,
                    negocio_puntos_origen=None,
                    canje_snapshot=_canje_snapshot(recompensa),
                )
                emitidos.append(cupon)
        except ErrorLealtad:
            logger.warning(
                'No se pudo emitir el beneficio de alianza %s para el usuario %s.',
                recompensa_id, usuario.pk, exc_info=True,
            )
        except models.Recompensa.DoesNotExist:
            # El beneficio pudo eliminarse entre la consulta de candidatos y el
            # bloqueo; no debe revertir la visita ni los demás beneficios.
            logger.info(
                'El beneficio de alianza %s dejó de existir antes de emitirse.',
                recompensa_id,
            )
        except IntegrityError:
            duplicado = models.CuponUsuario.objects.filter(
                recompensa_id=recompensa_id,
                visita_origen=visita,
            ).exists()
            if duplicado:
                logger.info(
                    'La visita %s ya tenía emitido el beneficio de alianza %s.',
                    visita.pk, recompensa_id,
                )
            else:
                logger.exception(
                    'Fallo de integridad al emitir el beneficio de alianza %s '
                    'para el usuario %s.',
                    recompensa_id, usuario.pk,
                )
    return emitidos
