"""Envío de notificaciones push mediante Expo Push Service.

El envío es un efecto secundario: los errores de red o de Expo nunca deben
afectar la operación que originó el aviso. Los tokens que Expo declara como no
registrados se eliminan para no reintentar dispositivos desinstalados.
"""

import json
import logging
from urllib.request import Request, urlopen

from django.conf import settings

from core import models

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = 'https://exp.host/--/api/v2/push/send'
MAX_MENSAJES_POR_LOTE = 100
TIMEOUT_SECONDS = 10


def _mensaje(dispositivo, notificacion):
    return {
        'to': dispositivo.expo_push_token,
        'title': notificacion.titulo,
        'body': notificacion.cuerpo,
        'sound': 'default',
        'priority': 'high',
        'channelId': 'benefy-push',
        'data': {
            'notificacion_id': notificacion.pk,
            'tipo': notificacion.tipo,
        },
    }


def _cabeceras():
    cabeceras = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    token = getattr(settings, 'EXPO_ACCESS_TOKEN', '').strip()
    if token:
        cabeceras['Authorization'] = f'Bearer {token}'
    return cabeceras


def _procesar_respuesta(respuesta, mensajes):
    """Elimina los tokens que Expo reporta como no registrados."""
    if not isinstance(respuesta, dict):
        logger.warning('Expo Push Service devolvió una respuesta inesperada.')
        return
    resultados = respuesta.get('data')
    if not isinstance(resultados, list):
        logger.warning('Expo Push Service no devolvió la lista de resultados.')
        return
    if len(resultados) != len(mensajes):
        logger.warning('Expo Push Service devolvió un número de resultados distinto al lote.')

    invalidos = []
    for resultado, mensaje in zip(resultados, mensajes):
        if not isinstance(resultado, dict):
            continue
        detalles = resultado.get('details')
        error = detalles.get('error') if isinstance(detalles, dict) else None
        if resultado.get('status') == 'error':
            detalle_error = resultado.get('message') or error or 'sin detalle'
            logger.warning(
                'Expo rechazó una notificación push: %s',
                detalle_error,
            )
            if error == 'DeviceNotRegistered':
                token = mensaje.get('to')
                if isinstance(token, str) and token:
                    invalidos.append(token)
    if invalidos:
        models.DispositivoPush.objects.filter(
            expo_push_token__in=invalidos,
        ).delete()


def _enviar_lote(mensajes):
    request = Request(
        EXPO_PUSH_URL,
        data=json.dumps(mensajes).encode('utf-8'),
        headers=_cabeceras(),
        method='POST',
    )
    with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        try:
            payload = json.loads(response.read().decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning('Expo Push Service devolvió JSON inválido.')
            return
    _procesar_respuesta(payload, mensajes)


def enviar_notificacion(notificacion):
    """Envía una notificación interna a todos los dispositivos del usuario."""
    if notificacion is None or notificacion.usuario_id is None:
        return
    dispositivos = list(
        models.DispositivoPush.objects.filter(usuario_id=notificacion.usuario_id),
    )
    if not dispositivos:
        return

    for inicio in range(0, len(dispositivos), MAX_MENSAJES_POR_LOTE):
        lote = dispositivos[inicio:inicio + MAX_MENSAJES_POR_LOTE]
        mensajes = [_mensaje(dispositivo, notificacion) for dispositivo in lote]
        try:
            _enviar_lote(mensajes)
        except Exception:
            # La notificación interna ya existe; un fallo de push no debe
            # propagarse al flujo de lealtad ni al endpoint de prueba.
            logger.warning(
                'No se pudo enviar un lote de notificaciones push.',
                exc_info=True,
            )
