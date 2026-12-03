"""Notificaciones internas y su entrega push para eventos de lealtad.

La bandeja móvil consume estos registros mediante la API existente. Cuando el
usuario tiene dispositivos registrados, el mismo aviso se envía a Expo Push
Service después de confirmar la transacción. Un fallo de push nunca revierte la
operación que originó el aviso ni se propaga al cliente.
"""

import logging

from django.db import transaction

from core import models
from core.services import push

logger = logging.getLogger(__name__)

_MAX_TITULO = models.Notificacion._meta.get_field('titulo').max_length
_TIPOS_VALIDOS = {tipo for tipo, _etiqueta in models.TIPOS_NOTIFICACION}


def crear_notificacion(usuario, tipo, titulo, cuerpo):
    """Crea una notificación interna sin interrumpir el flujo que la origina.

    Ignora usuarios nulos o inactivos, tipos desconocidos y textos vacíos.
    Recorta el título al límite del modelo y nunca propaga errores de escritura.
    """
    try:
        if usuario is None or getattr(usuario, 'pk', None) is None:
            return None
        if not getattr(usuario, 'is_active', False):
            return None

        tipo = str(tipo or '').strip()
        if tipo not in _TIPOS_VALIDOS:
            logger.warning('Se omitió una notificación con un tipo no permitido.')
            return None

        titulo = str(titulo or '').strip()[:_MAX_TITULO]
        cuerpo = str(cuerpo or '').strip()
        if not titulo or not cuerpo:
            return None

        notificacion = models.Notificacion.objects.create(
            usuario=usuario,
            tipo=tipo,
            titulo=titulo,
            cuerpo=cuerpo,
        )
        try:
            transaction.on_commit(
                lambda: _enviar_push_despues_del_commit(notificacion),
            )
        except Exception:
            logger.warning(
                'No se pudo programar el envío de la notificación push.',
                exc_info=True,
            )
        return notificacion
    except Exception:
        # Una notificación es un efecto secundario: nunca debe tumbar la
        # operación de lealtad ni revertir su transacción.
        logger.warning(
            'No se pudo crear una notificación interna.',
            exc_info=True,
        )
        return None


def _crear_despues_del_commit(usuario, tipo, titulo, cuerpo):
    """Callback tolerante a fallos, incluso si se sustituye crear_notificacion."""
    try:
        crear_notificacion(usuario, tipo, titulo, cuerpo)
    except Exception:
        logger.warning(
            'No se pudo crear una notificación interna diferida.',
            exc_info=True,
        )


def _enviar_push_despues_del_commit(notificacion):
    """Callback tolerante a fallos de red o de Expo."""
    try:
        push.enviar_notificacion(notificacion)
    except Exception:
        logger.warning(
            'No se pudo enviar una notificación push.',
            exc_info=True,
        )


def programar_notificacion(usuario, tipo, titulo, cuerpo):
    """Crea la notificación solo si la transacción actual confirma.

    Bajo autocommit el callback se ejecuta de inmediato. Si la transacción se
    revierte, Django descarta el callback y no queda ningún aviso huérfano.
    """
    try:
        transaction.on_commit(
            lambda: _crear_despues_del_commit(usuario, tipo, titulo, cuerpo),
        )
    except Exception:
        logger.warning(
            'No se pudo programar una notificación interna.',
            exc_info=True,
        )


def notificar_visita(
    *, usuario, negocio, puntos_otorgados, tarjetas, cupones_alianza=(),
):
    """Resume una visita nueva con negocio, puntos, sellos y cupones aliados."""
    try:
        nombre_negocio = (getattr(negocio, 'nombre', '') or '').strip() or 'tu negocio'
        partes = [f'Registramos tu visita en {nombre_negocio}.']
        if puntos_otorgados:
            sufijo = 's' if puntos_otorgados != 1 else ''
            partes.append(f'Ganaste {puntos_otorgados} punto{sufijo}.')

        tarjetas = list(tarjetas or [])
        if tarjetas:
            # avanzar_tarjetas agrega un resultado únicamente cuando suma un
            # sello, por lo que cada fila representa un sello avanzado.
            cantidad = len(tarjetas)
            sufijo = 's' if cantidad != 1 else ''
            detalle = f'Sellos: +{cantidad} en {cantidad} tarjeta{sufijo}.'
            completadas = sum(1 for fila in tarjetas if fila.get('completado'))
            if completadas:
                sufijo_completadas = 's' if completadas != 1 else ''
                detalle += f' Completaste {completadas} tarjeta{sufijo_completadas}.'
            partes.append(detalle)

        cupones_alianza = list(cupones_alianza or [])
        if cupones_alianza:
            beneficios = []
            for cupon in cupones_alianza:
                titulo = (
                    getattr(cupon, 'titulo_beneficio', '')
                    or getattr(getattr(cupon, 'recompensa', None), 'titulo', '')
                    or 'tu beneficio'
                )
                emisor = getattr(getattr(cupon, 'negocio', None), 'nombre', '') or ''
                beneficios.append(
                    f'"{titulo}" en {emisor}' if emisor else f'"{titulo}"'
                )
            partes.append('Cupones de aliados: ' + '; '.join(beneficios) + '.')

        programar_notificacion(
            usuario,
            'visita',
            f'Visita registrada en {nombre_negocio}',
            ' '.join(partes),
        )
    except Exception:
        logger.warning(
            'No se pudo preparar la notificación de visita.',
            exc_info=True,
        )


def notificar_cupon(*, usuario, negocio, cupon):
    """Avisa de un cupón recién emitido sin exponer identificadores internos."""
    try:
        nombre_negocio = (getattr(negocio, 'nombre', '') or '').strip() or 'tu negocio'
        beneficio = (
            getattr(cupon, 'titulo_beneficio', '')
            or getattr(getattr(cupon, 'recompensa', None), 'titulo', '')
            or 'tu recompensa'
        )
        beneficio = str(beneficio).strip() or 'tu recompensa'

        if getattr(cupon, 'origen', '') == 'meta':
            titulo = f'Recompensa meta: {beneficio}'
            cuerpo = (
                f'Completaste una tarjeta de sellos en {nombre_negocio} y '
                f'obtuviste "{beneficio}". Ya está disponible en tu billetera.'
            )
        elif getattr(cupon, 'origen', '') == 'alianza_visita':
            titulo = f'Cupón de alianza: {beneficio}'
            cuerpo = (
                f'Obtuviste "{beneficio}" de {nombre_negocio} como beneficio '
                'de alianza. Ya está disponible en tu billetera.'
            )
        elif getattr(cupon, 'origen', '') == 'alianza_puntos':
            fuente = getattr(cupon, 'negocio_puntos_origen', None)
            nombre_fuente = (
                (getattr(fuente, 'nombre', '') or '').strip()
                or 'tu negocio aliado'
            )
            titulo = f'Cupón de alianza: {beneficio}'
            cuerpo = (
                f'Adquiriste "{beneficio}" en {nombre_negocio} con tus puntos '
                f'de {nombre_fuente}. Ya está disponible en tu billetera.'
            )
        else:
            titulo = f'Cupón disponible: {beneficio}'
            cuerpo = (
                f'Adquiriste "{beneficio}" en {nombre_negocio} con tus puntos. '
                'Ya está disponible en tu billetera.'
            )

        programar_notificacion(usuario, 'cupon', titulo, cuerpo)
    except Exception:
        logger.warning(
            'No se pudo preparar la notificación de cupón.',
            exc_info=True,
        )
