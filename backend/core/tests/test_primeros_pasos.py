"""Pruebas del progreso de primeros pasos del portal."""

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.services import planes
from core.tests.helpers import (
    LIMITES_FREE,
    asegurar_planes,
    crear_dinamica_puntos,
    crear_negocio,
    crear_recompensa,
    crear_sucursal,
    crear_tarjeta,
    crear_usuario,
)


class PrimerosPasosTests(TestCase):
    def setUp(self):
        asegurar_planes()
        self.client = APIClient()
        self.owner = crear_usuario()
        self.negocio = crear_negocio('Primeros pasos')
        self.negocio.direccion = ''
        self.negocio.telefono = None
        self.negocio.save(update_fields=['direccion', 'telefono'])
        models.UsuarioNegocio.objects.create(
            usuario=self.owner,
            negocio=self.negocio,
            sucursal=None,
            rol_comercio='dueno',
        )

    def consultar(self, negocio=None):
        self.client.force_authenticate(user=self.owner)
        return self.client.get(
            f'/api/v1/negocios/{(negocio or self.negocio).pk}/primeros-pasos/',
        )

    def test_negocio_nuevo_no_tiene_tareas_completadas(self):
        response = self.consultar()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['completadas'], 0)
        self.assertEqual(response.data['total'], 5)
        self.assertEqual(response.data['porcentaje'], 0)
        tareas = {tarea['clave']: tarea for tarea in response.data['tareas']}
        self.assertEqual(set(tareas), {'informacion', 'sucursal', 'programa', 'recompensa', 'visita'})
        self.assertFalse(any(tarea['completada'] for tarea in tareas.values()))

    def test_las_tareas_reflejan_datos_reales(self):
        self.negocio.direccion = 'Av. Revolución 1200'
        self.negocio.telefono = '6641234567'
        self.negocio.save(update_fields=['direccion', 'telefono'])
        sucursal = crear_sucursal(self.negocio)
        crear_dinamica_puntos(self.negocio)
        crear_recompensa(self.negocio)
        cliente = crear_usuario()
        models.RegistroActividad.objects.create(
            usuario=cliente,
            negocio=self.negocio,
            sucursal=sucursal,
            metodo_validacion='qr',
            tipo='visita',
            fecha_negocio=timezone.localdate(),
            es_valida=True,
        )

        response = self.consultar()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['completadas'], 5)
        self.assertEqual(response.data['porcentaje'], 100)
        self.assertTrue(all(tarea['completada'] for tarea in response.data['tareas']))

    def test_crear_sucursal_no_completa_la_primera_visita(self):
        crear_sucursal(self.negocio)
        response = self.consultar()
        tareas = {tarea['clave']: tarea for tarea in response.data['tareas']}
        self.assertTrue(tareas['sucursal']['completada'])
        self.assertFalse(tareas['visita']['completada'])

    def test_tarjeta_de_sellos_completa_programa_y_recompensa(self):
        crear_tarjeta(self.negocio)
        response = self.consultar()
        tareas = {tarea['clave']: tarea for tarea in response.data['tareas']}
        self.assertTrue(tareas['programa']['completada'])
        self.assertTrue(tareas['recompensa']['completada'])

    def test_programa_de_puntos_solo_no_completa_la_recompensa(self):
        crear_dinamica_puntos(self.negocio)
        response = self.consultar()
        tareas = {tarea['clave']: tarea for tarea in response.data['tareas']}
        self.assertTrue(tareas['programa']['completada'])
        self.assertFalse(tareas['recompensa']['completada'])

    def test_visita_invalida_no_activa_la_tarea(self):
        sucursal = crear_sucursal(self.negocio)
        cliente = crear_usuario()
        models.RegistroActividad.objects.create(
            usuario=cliente,
            negocio=self.negocio,
            sucursal=sucursal,
            metodo_validacion='qr',
            tipo='visita',
            fecha_negocio=timezone.localdate(),
            es_valida=False,
        )
        response = self.consultar()
        tareas = {tarea['clave']: tarea for tarea in response.data['tareas']}
        self.assertFalse(tareas['visita']['completada'])

    def test_solo_el_propietario_puede_consultar(self):
        empleado = crear_usuario()
        sucursal = crear_sucursal(self.negocio)
        models.UsuarioNegocio.objects.create(
            usuario=empleado,
            negocio=self.negocio,
            sucursal=sucursal,
            rol_comercio='empleado',
        )
        self.client.force_authenticate(user=empleado)
        response = self.client.get(
            f'/api/v1/negocios/{self.negocio.pk}/primeros-pasos/',
        )
        self.assertEqual(response.status_code, 403)

    def test_supervisor_no_puede_consultar(self):
        supervisor = crear_usuario()
        sucursal = crear_sucursal(self.negocio)
        models.UsuarioNegocio.objects.create(
            usuario=supervisor,
            negocio=self.negocio,
            sucursal=sucursal,
            rol_comercio='supervisor',
        )
        self.client.force_authenticate(user=supervisor)
        response = self.client.get(
            f'/api/v1/negocios/{self.negocio.pk}/primeros-pasos/',
        )
        self.assertEqual(response.status_code, 403)

    def test_propietario_ajeno_no_puede_consultar(self):
        otro = crear_usuario()
        models.UsuarioNegocio.objects.create(
            usuario=otro,
            negocio=crear_negocio('Ajeno'),
            sucursal=None,
            rol_comercio='dueno',
        )
        self.client.force_authenticate(user=otro)
        response = self.client.get(
            f'/api/v1/negocios/{self.negocio.pk}/primeros-pasos/',
        )
        self.assertEqual(response.status_code, 403)

    def test_plan_sin_recursos_marca_tareas_no_disponibles(self):
        limites = dict(LIMITES_FREE)
        for recurso in ('sucursales', 'programas_puntos', 'tarjetas_sellos', 'recompensas'):
            limites[recurso] = 0
        plan = models.PlanSuscripcion.objects.create(
            codigo='sin-recursos',
            nombre='Sin recursos',
            descripcion='Plan de prueba.',
            orden=99,
            limites=limites,
            caracteristicas={
                'metricas_avanzadas': False,
                'exportacion_reportes': False,
                'personalizacion_avanzada': False,
                'alianzas': False,
                'alianzas_proponer': False,
            },
            status=True,
        )
        planes.cambiar_plan(
            negocio=self.negocio,
            plan=plan,
            actor=self.owner,
            motivo='Prueba de disponibilidad.',
        )

        response = self.consultar()
        tareas = {tarea['clave']: tarea for tarea in response.data['tareas']}
        self.assertFalse(tareas['sucursal']['disponible'])
        self.assertFalse(tareas['programa']['disponible'])
        self.assertFalse(tareas['recompensa']['disponible'])
        self.assertEqual(response.data['disponibles'], 2)
        self.assertEqual(response.data['total'], 5)
