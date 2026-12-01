"""Pruebas del contexto del portal y aislamiento por sucursal."""

from datetime import date, timedelta
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.tests.helpers import (

    crear_cupon,
    crear_negocio,
    crear_recompensa,
    crear_sucursal,
    crear_usuario,
)
from core.utils.tiempo import fecha_negocio


class PortalContextoTests(TestCase):
    def setUp(self):
        self.owner = crear_usuario()
        self.supervisor = crear_usuario()
        self.employee = crear_usuario()
        self.consumer = crear_usuario()
        self.admin = crear_usuario(rol='admin_sistema')
        self.business = crear_negocio()
        self.branch1 = crear_sucursal(self.business, 'Centro')
        self.branch2 = crear_sucursal(self.business, 'Norte')
        self.membership_owner = models.UsuarioNegocio.objects.create(
            usuario=self.owner, negocio=self.business,
            sucursal=None, rol_comercio='dueno',
        )
        self.membership_supervisor = models.UsuarioNegocio.objects.create(
            usuario=self.supervisor, negocio=self.business,
            sucursal=self.branch1, rol_comercio='supervisor',
        )
        self.membership_employee = models.UsuarioNegocio.objects.create(
            usuario=self.employee, negocio=self.business,
            sucursal=self.branch1, rol_comercio='empleado',
        )
        self.client = APIClient()

    def contexto(self, usuario):
        self.client.force_authenticate(usuario)
        return self.client.get('/api/v1/mi/contexto/')

    def test_contexto_dueno(self):
        response = self.contexto(self.owner)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['puede_portal'])
        self.assertFalse(response.data['es_admin_sistema'])
        self.assertEqual(len(response.data['membresias']), 1)
        self.assertEqual(response.data['membresias'][0]['rol_comercio'], 'dueno')
        self.assertEqual(len(response.data['negocios']), 1)
        self.assertEqual(len(response.data['sucursales']), 2)

    def test_contexto_supervisor_y_empleado(self):
        for usuario, rol in (
            (self.supervisor, 'supervisor'),
            (self.employee, 'empleado'),
        ):
            with self.subTest(rol=rol):
                response = self.contexto(usuario)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data['puede_portal'])
                self.assertEqual(response.data['membresias'][0]['rol_comercio'], rol)
                self.assertEqual(len(response.data['sucursales']), 1)
                self.assertEqual(
                    response.data['sucursales'][0]['id'], self.branch1.pk,
                )

    def test_contexto_consumidor_sin_membresia(self):
        response = self.contexto(self.consumer)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['puede_portal'])
        self.assertEqual(response.data['membresias'], [])
        self.assertEqual(response.data['negocios'], [])
        self.assertEqual(response.data['sucursales'], [])

    def test_contexto_admin(self):
        response = self.contexto(self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['es_admin_sistema'])
        self.assertTrue(response.data['puede_portal'])
        self.assertIn(self.business.pk, [n['id'] for n in response.data['negocios']])

    def test_desactivar_membresia_revoca_contexto_y_metricas(self):
        self.membership_supervisor.status = False
        self.membership_supervisor.save(update_fields=['status'])
        response = self.contexto(self.supervisor)
        self.assertFalse(response.data['puede_portal'])
        self.assertEqual(response.data['membresias'], [])

        self.client.force_authenticate(self.supervisor)
        metrics = self.client.get(f'/api/v1/negocios/{self.business.pk}/metricas/')
        self.assertEqual(metrics.status_code, 403)

    def test_negocio_inactivo_no_otorga_acceso(self):
        self.business.status = False
        self.business.save(update_fields=['status'])
        response = self.contexto(self.owner)
        self.assertFalse(response.data['puede_portal'])
        self.assertEqual(response.data['negocios'], [])

    def test_sucursal_inactiva_no_otorga_acceso(self):
        self.branch1.status = False
        self.branch1.save(update_fields=['status'])
        response = self.contexto(self.supervisor)
        self.assertFalse(response.data['puede_portal'])


class AislamientoSucursalTests(TestCase):
    def setUp(self):
        self.owner = crear_usuario()
        self.supervisor = crear_usuario()
        self.employee = crear_usuario()
        self.consumer1 = crear_usuario()
        self.consumer2 = crear_usuario()
        self.admin = crear_usuario(rol='admin_sistema')
        self.business = crear_negocio()
        self.branch1 = crear_sucursal(self.business, 'Centro')
        self.branch2 = crear_sucursal(self.business, 'Norte')
        models.UsuarioNegocio.objects.create(
            usuario=self.owner, negocio=self.business,
            sucursal=None, rol_comercio='dueno',
        )
        models.UsuarioNegocio.objects.create(
            usuario=self.supervisor, negocio=self.business,
            sucursal=self.branch1, rol_comercio='supervisor',
        )
        models.UsuarioNegocio.objects.create(
            usuario=self.employee, negocio=self.business,
            sucursal=self.branch1, rol_comercio='empleado',
        )
        self.reward = crear_recompensa(self.business, costo=10)
        self.coupon1 = crear_cupon(self.consumer1, self.business, self.reward)
        self.coupon2 = crear_cupon(self.consumer2, self.business, self.reward)
        today = fecha_negocio(self.business)
        self.visit1 = models.RegistroActividad.objects.create(
            usuario=self.consumer1, negocio=self.business,
            sucursal=self.branch1, tipo='visita',
            fecha_negocio=today, es_valida=True,
        )
        self.visit2 = models.RegistroActividad.objects.create(
            usuario=self.consumer2, negocio=self.business,
            sucursal=self.branch2, tipo='visita',
            fecha_negocio=today, es_valida=True,
        )
        self.canje1 = models.Canje.objects.create(
            cupon=self.coupon1, sucursal=self.branch1,
            negocio=self.business, origen='cliente', metodo='visual',
        )
        self.canje2 = models.Canje.objects.create(
            cupon=self.coupon2, sucursal=self.branch2,
            negocio=self.business, origen='cliente', metodo='visual',
        )
        self.client = APIClient()

    def get(self, usuario, path):
        self.client.force_authenticate(usuario)
        return self.client.get(path)

    def test_visitas_por_sucursal(self):
        for usuario, ids in (
            (self.owner, [self.visit1.pk, self.visit2.pk]),
            (self.supervisor, [self.visit1.pk]),
            (self.employee, [self.visit1.pk]),
        ):
            with self.subTest(usuario=usuario.correo):
                response = self.get(usuario, '/api/v1/registros-actividad/listar/')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    sorted(fila['id'] for fila in response.data),
                    sorted(ids),
                )

    def test_canjes_por_sucursal(self):
        for usuario, ids in (
            (self.owner, [self.canje1.pk, self.canje2.pk]),
            (self.supervisor, [self.canje1.pk]),
            (self.employee, [self.canje1.pk]),
        ):
            with self.subTest(usuario=usuario.correo):
                response = self.get(usuario, '/api/v1/canjes/listar/')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    sorted(fila['id'] for fila in response.data),
                    sorted(ids),
                )

    def test_canjes_sin_sucursal_solo_los_ve_el_dueno(self):
        cupon = crear_cupon(self.consumer1, self.business, self.reward)
        sin_sucursal = models.Canje.objects.create(
            cupon=cupon, sucursal=None, negocio=self.business,
            origen='cliente', metodo='visual',
        )
        owner = self.get(self.owner, '/api/v1/canjes/listar/')
        self.assertEqual(len(owner.data), 3)
        self.assertIn(
            sin_sucursal.pk,
            [fila['id'] for fila in owner.data],
        )
        for usuario in (self.supervisor, self.employee):
            with self.subTest(usuario=usuario.correo):
                response = self.get(usuario, '/api/v1/canjes/listar/')
                ids = [fila['id'] for fila in response.data]
                self.assertEqual(ids, [self.canje1.pk])
                self.assertNotIn(sin_sucursal.pk, ids)

    def test_cupones_solo_dueno_ve_negocio_completo(self):
        owner = self.get(self.owner, '/api/v1/cupones-usuario/listar/')
        supervisor = self.get(self.supervisor, '/api/v1/cupones-usuario/listar/')
        employee = self.get(self.employee, '/api/v1/cupones-usuario/listar/')
        self.assertEqual(len(owner.data), 2)
        self.assertEqual(supervisor.data, [])
        self.assertEqual(employee.data, [])

    def test_listado_propietario_normaliza_cupon_vencido(self):
        vencido = crear_cupon(
            self.consumer1, self.business, self.reward, dias=-1,
        )
        response = self.get(self.owner, '/api/v1/cupones-usuario/listar/')
        self.assertEqual(response.status_code, 200)
        fila = next(
            item for item in response.data
            if item['uuid'] == str(vencido.uuid)
        )
        self.assertEqual(fila['status'], 'vencido')
        vencido.refresh_from_db()
        self.assertEqual(vencido.status, 'vencido')

    def test_metricas_por_sucursal(self):
        crear_cupon(self.consumer1, self.business, self.reward)
        owner = self.get(
            self.owner, f'/api/v1/negocios/{self.business.pk}/metricas/',
        )
        supervisor = self.get(
            self.supervisor, f'/api/v1/negocios/{self.business.pk}/metricas/',
        )
        employee = self.get(
            self.employee, f'/api/v1/negocios/{self.business.pk}/metricas/',
        )
        admin = self.get(
            self.admin, f'/api/v1/negocios/{self.business.pk}/metricas/',
        )

        self.assertEqual(owner.data['alcance'], 'negocio')
        self.assertEqual(owner.data['visitas_validas'], 2)
        self.assertEqual(owner.data['visitas_por_dia'], [{
            'fecha': fecha_negocio(self.business).isoformat(),
            'total': 2,
        }])
        self.assertEqual(owner.data['cupones_canjeados'], 2)
        self.assertEqual(owner.data['top_recompensas'], [{
            'titulo': self.reward.titulo,
            'total': 2,
        }])
        self.assertIsNotNone(owner.data['puntos_otorgados'])

        for response in (supervisor, employee):
            self.assertEqual(response.data['alcance'], 'sucursal')
            self.assertEqual(response.data['visitas_validas'], 1)
            self.assertEqual(response.data['visitas_por_dia'], [{
                'fecha': fecha_negocio(self.business).isoformat(),
                'total': 1,
            }])
            self.assertEqual(response.data['cupones_canjeados'], 1)
            self.assertEqual(response.data['top_recompensas'], [])
            self.assertIsNone(response.data['puntos_otorgados'])
            self.assertEqual(response.data['sucursales'], [self.branch1.pk])
            self.assertIsNone(response.data['periodo_anterior']['puntos_otorgados'])
            self.assertIsNone(response.data['periodo_anterior']['cupones_emitidos'])

        self.assertEqual(admin.data['alcance'], 'negocio')
        self.assertEqual(admin.data['visitas_validas'], 2)

    def test_metricas_compara_periodos_y_cuenta_clientes_recurrentes(self):
        hoy = fecha_negocio(self.business)
        models.RegistroActividad.objects.create(
            usuario=self.consumer1,
            negocio=self.business,
            sucursal=self.branch1,
            tipo='visita',
            fecha_negocio=hoy - timedelta(days=1),
            es_valida=True,
        )

        response = self.get(
            self.owner,
            f'/api/v1/negocios/{self.business.pk}/metricas/'
            f'?desde={hoy.isoformat()}&hasta={hoy.isoformat()}',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['visitas_validas'], 2)
        self.assertEqual(response.data['clientes_unicos'], 2)
        self.assertEqual(response.data['clientes_recurrentes'], 1)
        anterior = response.data['periodo_anterior']
        self.assertEqual(anterior['desde'], (hoy - timedelta(days=1)).isoformat())
        self.assertEqual(anterior['hasta'], (hoy - timedelta(days=1)).isoformat())
        self.assertEqual(anterior['visitas_validas'], 1)
        self.assertEqual(anterior['clientes_unicos'], 1)
        self.assertEqual(anterior['clientes_recurrentes'], 0)
        self.assertEqual(anterior['cupones_canjeados'], 0)

    def test_metricas_default_cubre_exactamente_30_dias(self):
        response = self.get(
            self.owner,
            f'/api/v1/negocios/{self.business.pk}/metricas/',
        )
        self.assertEqual(response.status_code, 200)
        desde = date.fromisoformat(response.data['desde'])
        hasta = date.fromisoformat(response.data['hasta'])
        self.assertEqual((hasta - desde).days + 1, 30)
        anterior_desde = date.fromisoformat(response.data['periodo_anterior']['desde'])
        anterior_hasta = date.fromisoformat(response.data['periodo_anterior']['hasta'])
        self.assertEqual((anterior_hasta - anterior_desde).days + 1, 30)
        self.assertEqual(anterior_hasta, desde - timedelta(days=1))

    def test_metricas_no_cuenta_canjes_anulados(self):
        self.canje1.anulado = True
        self.canje1.save(update_fields=['anulado'])

        response = self.get(
            self.owner,
            f'/api/v1/negocios/{self.business.pk}/metricas/',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['cupones_canjeados'], 1)

    def test_supervisor_no_filtra_otra_sucursal(self):
        response = self.get(
            self.supervisor,
            f'/api/v1/negocios/{self.business.pk}/metricas/?sucursal={self.branch2.pk}',
        )
        self.assertEqual(response.status_code, 403)

    def test_dueno_filtra_sucursal(self):
        response = self.get(
            self.owner,
            f'/api/v1/negocios/{self.business.pk}/metricas/?sucursal={self.branch2.pk}',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['alcance'], 'sucursal')
        self.assertEqual(response.data['visitas_validas'], 1)
        self.assertEqual(response.data['visitas_por_dia'], [{
            'fecha': fecha_negocio(self.business).isoformat(),
            'total': 1,
        }])
        self.assertIsNone(response.data['puntos_otorgados'])

    def test_actividad_reciente_combina_eventos_y_restringe_alcance(self):
        models.MovimientoPuntos.objects.create(
            usuario=self.consumer1,
            negocio=self.business,
            tipo='otorgado',
            cantidad=25,
            descripcion='Puntos por visita',
        )
        self.canje2.token_validacion = uuid4()
        self.canje2.expira_en = timezone.now() + timedelta(minutes=5)
        self.canje2.save(update_fields=['token_validacion', 'expira_en'])
        url = f'/api/v1/negocios/{self.business.pk}/actividad/'

        owner = self.get(self.owner, url)
        supervisor = self.get(self.supervisor, url)
        filtrado = self.get(self.owner, f'{url}?sucursal={self.branch1.pk}')
        no_autorizado = self.get(self.consumer1, url)

        self.assertEqual(owner.status_code, 200)
        self.assertEqual(owner.data['count'], 5)
        self.assertEqual(len(owner.data['results']), 5)
        self.assertEqual(
            {evento['tipo'] for evento in owner.data['results']},
            {'visita', 'canje', 'puntos'},
        )
        self.assertEqual(
            next(
                evento['estado'] for evento in owner.data['results']
                if evento['id'] == f'canje-{self.canje2.pk}'
            ),
            'pendiente',
        )
        movimiento = next(
            evento for evento in owner.data['results']
            if evento['tipo'] == 'puntos'
        )
        self.assertEqual(
            movimiento['usuario_nombre'],
            f'{self.consumer1.nombre} {self.consumer1.apellido}',
        )
        self.assertEqual(movimiento['cantidad'], 25)
        self.assertIsNone(movimiento['sucursal_nombre'])

        self.assertEqual(supervisor.status_code, 200)
        self.assertEqual(supervisor.data['count'], 2)
        self.assertNotIn(
            'puntos', {evento['tipo'] for evento in supervisor.data['results']},
        )
        self.assertEqual(filtrado.data['count'], 2)
        self.assertEqual(
            {evento['sucursal_nombre'] for evento in filtrado.data['results']},
            {self.branch1.nombre},
        )
        self.assertEqual(no_autorizado.status_code, 403)

    def test_actividad_reciente_busca_cliente_sin_exponer_otros_registros(self):
        response = self.get(
            self.owner,
            f'/api/v1/negocios/{self.business.pk}/actividad/'
            f'?buscar={self.consumer1.correo}',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)
        self.assertEqual(
            {evento['usuario_correo'] for evento in response.data['results']},
            {self.consumer1.correo},
        )
