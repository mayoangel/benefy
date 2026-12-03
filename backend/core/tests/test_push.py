"""Pruebas del registro de dispositivos y del envío push a Expo."""

import json
from unittest.mock import patch
from urllib.error import URLError

from django.core.cache import cache
from django.db import IntegrityError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core import models
from core.services import push
from core.tests.helpers import crear_usuario

TOKEN = 'ExponentPushToken[device-1]'
TOKEN_ALT = 'ExpoPushToken[device-2]'
DEVICE_URL = '/api/v1/notificaciones/dispositivo/'
TEST_URL = '/api/v1/mi/notificaciones/prueba/'


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps(self.payload).encode('utf-8')


class DispositivoPushAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = crear_usuario()
        self.other = crear_usuario()
        self.client.force_authenticate(self.user)

    def test_registra_token(self):
        response = self.client.post(
            DEVICE_URL,
            {'expo_push_token': TOKEN},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'registrado': True})
        self.assertTrue(models.DispositivoPush.objects.filter(
            usuario=self.user,
            expo_push_token=TOKEN,
        ).exists())

    def test_registro_es_idempotente(self):
        for _ in range(2):
            response = self.client.post(
                DEVICE_URL,
                {'expo_push_token': TOKEN},
                format='json',
            )
            self.assertEqual(response.status_code, 200)

        self.assertEqual(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN,
        ).count(), 1)

    def test_reasigna_un_token_existente_al_usuario_actual(self):
        models.DispositivoPush.objects.create(
            usuario=self.other,
            expo_push_token=TOKEN,
        )

        response = self.client.post(
            DEVICE_URL,
            {'expo_push_token': TOKEN},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            models.DispositivoPush.objects.get(expo_push_token=TOKEN).usuario,
            self.user,
        )

    @patch(
        'core.views.models.DispositivoPush.objects.update_or_create',
        side_effect=IntegrityError('carrera simulada'),
    )
    def test_resuelve_una_carrera_de_registro(self, _):
        models.DispositivoPush.objects.create(
            usuario=self.other,
            expo_push_token=TOKEN,
        )

        response = self.client.post(
            DEVICE_URL,
            {'expo_push_token': TOKEN},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            models.DispositivoPush.objects.get(expo_push_token=TOKEN).usuario,
            self.user,
        )

    def test_rechaza_token_invalido(self):
        response = self.client.post(
            DEVICE_URL,
            {'expo_push_token': 'token-invalido'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(models.DispositivoPush.objects.exists())

    def test_requiere_autenticacion(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            DEVICE_URL,
            {'expo_push_token': TOKEN},
            format='json',
        )

        self.assertEqual(response.status_code, 401)

    def test_elimina_solo_el_token_propio(self):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )
        models.DispositivoPush.objects.create(
            usuario=self.other,
            expo_push_token=TOKEN_ALT,
        )

        response = self.client.delete(
            DEVICE_URL,
            {'expo_push_token': TOKEN},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'eliminado': True})
        self.assertFalse(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN,
        ).exists())
        self.assertTrue(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN_ALT,
        ).exists())

    def test_no_elimina_el_token_de_otro_usuario(self):
        models.DispositivoPush.objects.create(
            usuario=self.other,
            expo_push_token=TOKEN_ALT,
        )

        response = self.client.delete(
            DEVICE_URL,
            {'expo_push_token': TOKEN_ALT},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'eliminado': False})
        self.assertTrue(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN_ALT,
        ).exists())

    def test_eliminar_un_token_inexistente_es_idempotente(self):
        response = self.client.delete(
            DEVICE_URL,
            {'expo_push_token': TOKEN},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'eliminado': False})


class NotificacionPruebaAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = crear_usuario()
        self.client.force_authenticate(self.user)

    @patch('core.services.push._enviar_lote')
    def test_crea_aviso_y_envia_push(self, enviar_lote):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(TEST_URL, {}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['titulo'], 'Notificación de prueba')
        self.assertEqual(response.data['tipo'], 'sistema')
        self.assertFalse(response.data['leida'])
        self.assertTrue(models.Notificacion.objects.filter(
            usuario=self.user,
        ).exists())
        enviar_lote.assert_called_once()
        mensajes = enviar_lote.call_args.args[0]
        self.assertEqual(len(mensajes), 1)
        self.assertEqual(mensajes[0]['to'], TOKEN)
        self.assertEqual(mensajes[0]['title'], 'Notificación de prueba')
        self.assertEqual(
            mensajes[0]['body'],
            'Este es un aviso de prueba de Benefy.',
        )
        self.assertEqual(mensajes[0]['channelId'], 'benefy-push')
        self.assertEqual(
            mensajes[0]['data']['notificacion_id'],
            response.data['id'],
        )

    @patch('core.services.push._enviar_lote')
    def test_crea_aviso_aunque_no_haya_dispositivos(self, enviar_lote):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(TEST_URL, {}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(models.Notificacion.objects.filter(
            usuario=self.user,
        ).exists())
        enviar_lote.assert_not_called()

    @patch('core.services.push._enviar_lote', side_effect=URLError('offline'))
    def test_un_fallo_de_push_no_afecta_la_respuesta(self, _):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )

        with self.assertLogs('core.services.push', level='WARNING'):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(TEST_URL, {}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(models.Notificacion.objects.filter(
            usuario=self.user,
        ).exists())

    def test_requiere_autenticacion(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(TEST_URL, {}, format='json')

        self.assertEqual(response.status_code, 401)

    def test_limita_las_pruebas_por_hora(self):
        for _ in range(5):
            response = self.client.post(TEST_URL, {}, format='json')
            self.assertEqual(response.status_code, 200)

        response = self.client.post(TEST_URL, {}, format='json')

        self.assertEqual(response.status_code, 429)


class PushServiceTests(TestCase):
    def setUp(self):
        self.user = crear_usuario()
        self.notificacion = models.Notificacion.objects.create(
            usuario=self.user,
            tipo='visita',
            titulo='Visita registrada',
            cuerpo='Ganaste 10 puntos.',
        )

    @patch('core.services.push._enviar_lote')
    def test_sin_dispositivos_no_llama_a_expo(self, enviar_lote):
        push.enviar_notificacion(self.notificacion)

        enviar_lote.assert_not_called()

    @patch('core.services.push._enviar_lote')
    def test_envia_a_todos_los_dispositivos(self, enviar_lote):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN_ALT,
        )

        push.enviar_notificacion(self.notificacion)

        enviar_lote.assert_called_once()
        mensajes = enviar_lote.call_args.args[0]
        self.assertEqual({mensaje['to'] for mensaje in mensajes}, {TOKEN, TOKEN_ALT})
        self.assertEqual(mensajes[0]['title'], 'Visita registrada')
        self.assertEqual(mensajes[0]['body'], 'Ganaste 10 puntos.')
        self.assertEqual(mensajes[0]['channelId'], 'benefy-push')
        self.assertEqual(mensajes[0]['data'], {
            'notificacion_id': self.notificacion.pk,
            'tipo': 'visita',
        })

    @patch('core.services.push.MAX_MENSAJES_POR_LOTE', 1)
    @patch('core.services.push._enviar_lote')
    def test_envia_en_lotes(self, enviar_lote):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN_ALT,
        )

        push.enviar_notificacion(self.notificacion)

        self.assertEqual(enviar_lote.call_count, 2)

    def test_elimina_los_tokens_no_registrados(self):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN_ALT,
        )

        push._procesar_respuesta(
            {
                'data': [
                    {'status': 'ok', 'id': 'ok'},
                    {
                        'status': 'error',
                        'details': {'error': 'DeviceNotRegistered'},
                    },
                ],
            },
            [{'to': TOKEN}, {'to': TOKEN_ALT}],
        )

        self.assertTrue(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN,
        ).exists())
        self.assertFalse(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN_ALT,
        ).exists())

    def test_registra_errores_de_expo_sin_borrar_el_token(self):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )

        with self.assertLogs('core.services.push', level='WARNING') as logs:
            push._procesar_respuesta(
                {
                    'data': [{
                        'status': 'error',
                        'message': 'MessageTooLong',
                        'details': {'error': 'MessageTooLong'},
                    }],
                },
                [{'to': TOKEN}],
            )

        self.assertTrue(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN,
        ).exists())
        self.assertIn('MessageTooLong', ' '.join(logs.output))

    @override_settings(EXPO_ACCESS_TOKEN='expo-secret')
    @patch('core.services.push.urlopen')
    def test_agrega_authorization_y_el_payload(self, urlopen):
        urlopen.return_value = FakeResponse({'data': [{'status': 'ok'}]})
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )

        push.enviar_notificacion(self.notificacion)

        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, push.EXPO_PUSH_URL)
        self.assertEqual(
            request.get_header('Authorization'),
            'Bearer expo-secret',
        )
        payload = json.loads(request.data.decode('utf-8'))
        self.assertEqual(payload, [{
            'to': TOKEN,
            'title': 'Visita registrada',
            'body': 'Ganaste 10 puntos.',
            'sound': 'default',
            'priority': 'high',
            'channelId': 'benefy-push',
            'data': {
                'notificacion_id': self.notificacion.pk,
                'tipo': 'visita',
            },
        }])

    @override_settings(EXPO_ACCESS_TOKEN='')
    @patch('core.services.push.urlopen')
    def test_no_agrega_authorization_sin_token(self, urlopen):
        urlopen.return_value = FakeResponse({'data': [{'status': 'ok'}]})
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )

        push.enviar_notificacion(self.notificacion)

        request = urlopen.call_args.args[0]
        self.assertIsNone(request.get_header('Authorization'))

    @patch('core.services.push._enviar_lote', side_effect=URLError('offline'))
    def test_un_error_de_red_no_propaga(self, _):
        models.DispositivoPush.objects.create(
            usuario=self.user,
            expo_push_token=TOKEN,
        )

        with self.assertLogs('core.services.push', level='WARNING'):
            push.enviar_notificacion(self.notificacion)

        self.assertTrue(models.DispositivoPush.objects.filter(
            expo_push_token=TOKEN,
        ).exists())
