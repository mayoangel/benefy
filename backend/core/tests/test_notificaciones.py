"""Pruebas unitarias del productor seguro de notificaciones internas."""

from unittest.mock import patch

from django.test import TestCase

from core import models
from core.services import notificaciones
from core.tests.helpers import crear_usuario


class CrearNotificacionTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario()

    def test_crea_para_usuario_activo(self):
        notificacion = notificaciones.crear_notificacion(
            self.usuario, 'visita', 'Visita registrada', 'Cuerpo de prueba.',
        )

        self.assertIsNotNone(notificacion)
        self.assertEqual(notificacion.usuario, self.usuario)
        self.assertEqual(notificacion.tipo, 'visita')
        self.assertEqual(notificacion.titulo, 'Visita registrada')
        self.assertEqual(notificacion.cuerpo, 'Cuerpo de prueba.')
        self.assertFalse(notificacion.leida)

    def test_ignora_usuario_nulo(self):
        self.assertIsNone(notificaciones.crear_notificacion(
            None, 'visita', 'Título', 'Cuerpo',
        ))
        self.assertFalse(models.Notificacion.objects.exists())

    def test_ignora_usuario_inactivo(self):
        self.usuario.is_active = False
        self.usuario.save(update_fields=['is_active'])

        self.assertIsNone(notificaciones.crear_notificacion(
            self.usuario, 'visita', 'Título', 'Cuerpo',
        ))
        self.assertFalse(models.Notificacion.objects.exists())

    def test_ignora_tipo_desconocido(self):
        self.assertIsNone(notificaciones.crear_notificacion(
            self.usuario, 'tipo_inventado', 'Título', 'Cuerpo',
        ))
        self.assertFalse(models.Notificacion.objects.exists())

    def test_ignora_textos_vacios(self):
        self.assertIsNone(notificaciones.crear_notificacion(
            self.usuario, 'visita', '   ', 'Cuerpo',
        ))
        self.assertIsNone(notificaciones.crear_notificacion(
            self.usuario, 'visita', 'Título', '   ',
        ))
        self.assertFalse(models.Notificacion.objects.exists())

    def test_recorta_el_titulo_al_limite_del_modelo(self):
        maximo = models.Notificacion._meta.get_field('titulo').max_length
        notificacion = notificaciones.crear_notificacion(
            self.usuario, 'visita', 'T' * (maximo + 50), 'Cuerpo',
        )

        self.assertIsNotNone(notificacion)
        self.assertEqual(len(notificacion.titulo), maximo)

    def test_no_propaga_errores_de_escritura(self):
        with patch(
            'core.services.notificaciones.models.Notificacion.objects.create',
            side_effect=RuntimeError('fallo simulado'),
        ):
            self.assertIsNone(notificaciones.crear_notificacion(
                self.usuario, 'visita', 'Título', 'Cuerpo',
            ))

        self.assertFalse(models.Notificacion.objects.exists())

    @patch('core.services.push.enviar_notificacion')
    def test_programa_push_despues_del_commit(self, enviar_push):
        with self.captureOnCommitCallbacks(execute=True):
            notificacion = notificaciones.crear_notificacion(
                self.usuario, 'visita', 'Título', 'Cuerpo',
            )

        self.assertIsNotNone(notificacion)
        enviar_push.assert_called_once_with(notificacion)

    @patch(
        'core.services.push.enviar_notificacion',
        side_effect=RuntimeError('fallo simulado de push'),
    )
    def test_un_fallo_push_no_afecta_la_notificacion(self, _):
        with self.assertLogs('core.services.notificaciones', level='WARNING'):
            with self.captureOnCommitCallbacks(execute=True):
                notificacion = notificaciones.crear_notificacion(
                    self.usuario, 'visita', 'Título', 'Cuerpo',
                )

        self.assertIsNotNone(notificacion)
        self.assertTrue(models.Notificacion.objects.filter(
            pk=notificacion.pk,
        ).exists())


class ProgramarNotificacionTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario()

    def test_no_crea_antes_de_confirmar_la_transaccion(self):
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            notificaciones.programar_notificacion(
                self.usuario, 'visita', 'Título', 'Cuerpo',
            )

        self.assertEqual(len(callbacks), 1)
        self.assertFalse(models.Notificacion.objects.exists())

    def test_crea_cuando_la_transaccion_confirma(self):
        with self.captureOnCommitCallbacks(execute=True):
            notificaciones.programar_notificacion(
                self.usuario, 'visita', 'Título', 'Cuerpo',
            )

        self.assertEqual(models.Notificacion.objects.count(), 1)

    def test_un_fallo_diferido_no_propaga_errores(self):
        with patch(
            'core.services.notificaciones.models.Notificacion.objects.create',
            side_effect=RuntimeError('fallo simulado'),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                notificaciones.programar_notificacion(
                    self.usuario, 'visita', 'Título', 'Cuerpo',
                )

        self.assertFalse(models.Notificacion.objects.exists())
