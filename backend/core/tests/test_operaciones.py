"""Pruebas de operaciones del portal: visitas, cupones, canjes, clientes y tarjetas."""

from datetime import datetime, timedelta, timezone as dt_timezone

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.tests.helpers import (
    asegurar_planes,
    crear_cupon,
    crear_negocio,
    crear_recompensa,
    crear_sucursal,
    crear_tarjeta,
    crear_usuario,
)


class OperacionesBaseTests(TestCase):
    def setUp(self):
        asegurar_planes()
        self.owner = crear_usuario()
        self.supervisor = crear_usuario()
        self.employee = crear_usuario()
        self.other = crear_usuario()
        self.client_user = crear_usuario()
        self.client_user2 = crear_usuario()
        self.business = crear_negocio('Operaciones')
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
        self.coupon1 = crear_cupon(self.client_user, self.business, self.reward)
        self.coupon2 = crear_cupon(self.client_user2, self.business, self.reward)
        hoy = timezone.localdate()
        self.visit1 = models.RegistroActividad.objects.create(
            usuario=self.client_user, negocio=self.business,
            sucursal=self.branch1, tipo='visita',
            fecha_negocio=hoy, es_valida=True,
        )
        self.visit2 = models.RegistroActividad.objects.create(
            usuario=self.client_user2, negocio=self.business,
            sucursal=self.branch2, tipo='visita',
            fecha_negocio=hoy, es_valida=True,
        )
        self.canje1 = models.Canje.objects.create(
            cupon=self.coupon1, sucursal=self.branch1,
            negocio=self.business, origen='cliente', metodo='visual',
        )
        self.canje2 = models.Canje.objects.create(
            cupon=self.coupon2, sucursal=self.branch2,
            negocio=self.business, origen='cliente', metodo='visual',
        )
        models.SaldoPuntos.objects.create(
            usuario=self.client_user, negocio=self.business, saldo_actual=12,
        )
        self.client = APIClient()

    def auth(self, user):
        self.client.force_authenticate(user=user)

    def get(self, path, user=None):
        self.auth(user or self.owner)
        return self.client.get(path)

    def post(self, path, data, user=None):
        self.auth(user or self.owner)
        return self.client.post(path, data, format='json')


class SucursalesPortalTests(OperacionesBaseTests):
    def test_detalle_del_negocio_incluye_qr_uuid(self):
        response = self.get(f'/api/v1/negocio/detalle/{self.business.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['qr_uuid'], str(self.business.qr_uuid))

    def test_sucursales_incluyen_qr_uuid_solo_en_el_alcance(self):
        response = self.get('/api/v1/sucursales/listar/')
        self.assertEqual(response.status_code, 200)
        fila = next(item for item in response.data if item['id'] == self.branch1.pk)
        self.assertEqual(fila['qr_uuid'], str(self.branch1.qr_uuid))

        ajeno = self.get('/api/v1/sucursales/listar/', self.other)
        self.assertEqual(ajeno.status_code, 200)
        self.assertEqual(ajeno.data, [])


class VisitasPortalTests(OperacionesBaseTests):
    def test_dueno_ve_todas_y_supervisor_su_sucursal(self):
        owner = self.get(f'/api/v1/negocios/{self.business.pk}/visitas/')
        self.assertEqual(owner.status_code, 200)
        self.assertEqual(owner.data['count'], 2)
        supervisor = self.get(
            f'/api/v1/negocios/{self.business.pk}/visitas/', self.supervisor,
        )
        self.assertEqual(supervisor.data['count'], 1)
        self.assertEqual(
            supervisor.data['results'][0]['sucursal'], self.branch1.pk,
        )
        ajeno = self.get(
            f'/api/v1/negocios/{self.business.pk}/visitas/', self.other,
        )
        self.assertEqual(ajeno.status_code, 403)

    def test_filtros_y_paginacion(self):
        response = self.get(
            f'/api/v1/negocios/{self.business.pk}/visitas/?'
            f'sucursal={self.branch2.pk}&estado=validas&page_size=1',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], self.visit2.pk)
        invalidas = self.get(
            f'/api/v1/negocios/{self.business.pk}/visitas/?estado=anuladas',
        )
        self.assertEqual(invalidas.data['count'], 0)

    def test_fechas_invalidas(self):
        response = self.get(
            f'/api/v1/negocios/{self.business.pk}/visitas/?desde=2026-13-01',
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['codigo'], 'fechas_invalidas')

    def test_supervisor_no_filtra_otra_sucursal(self):
        response = self.get(
            f'/api/v1/negocios/{self.business.pk}/visitas/?'
            f'sucursal={self.branch2.pk}',
            self.supervisor,
        )
        self.assertEqual(response.status_code, 403)


class CuponesCanjesPortalTests(OperacionesBaseTests):
    def test_cupones_solo_dueno(self):
        owner = self.get(f'/api/v1/negocios/{self.business.pk}/cupones/')
        self.assertEqual(owner.status_code, 200)
        self.assertEqual(owner.data['count'], 2)
        supervisor = self.get(
            f'/api/v1/negocios/{self.business.pk}/cupones/', self.supervisor,
        )
        self.assertEqual(supervisor.status_code, 403)
        filtrado = self.get(
            f'/api/v1/negocios/{self.business.pk}/cupones/?'
            f'estado=disponible&buscar={self.client_user.correo}',
        )
        self.assertEqual(filtrado.data['count'], 1)

    def test_canjes_por_sucursal(self):
        owner = self.get(f'/api/v1/negocios/{self.business.pk}/canjes/')
        self.assertEqual(owner.data['count'], 2)
        for usuario in (self.supervisor, self.employee):
            with self.subTest(usuario=usuario.correo):
                response = self.get(
                    f'/api/v1/negocios/{self.business.pk}/canjes/', usuario,
                )
                self.assertEqual(response.data['count'], 1)
                self.assertEqual(
                    response.data['results'][0]['usuario_correo'],
                    self.client_user.correo,
                )
        filtrado = self.get(
            f'/api/v1/negocios/{self.business.pk}/canjes/?'
            f'sucursal={self.branch2.pk}',
        )
        self.assertEqual(filtrado.data['count'], 1)

    def test_canjes_sin_sucursal_no_se_muestran_a_sucursales(self):
        cupon = crear_cupon(self.client_user, self.business, self.reward)
        sin_sucursal = models.Canje.objects.create(
            cupon=cupon, sucursal=None, negocio=self.business,
            origen='cliente', metodo='visual',
        )
        owner = self.get(f'/api/v1/negocios/{self.business.pk}/canjes/')
        self.assertEqual(owner.data['count'], 3)
        self.assertIn(
            sin_sucursal.pk,
            [fila['id'] for fila in owner.data['results']],
        )
        for usuario in (self.supervisor, self.employee):
            with self.subTest(usuario=usuario.correo):
                response = self.get(
                    f'/api/v1/negocios/{self.business.pk}/canjes/', usuario,
                )
                ids = [fila['id'] for fila in response.data['results']]
                self.assertEqual(ids, [self.canje1.pk])
                self.assertNotIn(sin_sucursal.pk, ids)

    def test_supervisor_no_filtra_canjes_de_otra_sucursal(self):
        for usuario in (self.supervisor, self.employee):
            with self.subTest(usuario=usuario.correo):
                response = self.get(
                    f'/api/v1/negocios/{self.business.pk}/canjes/?'
                    f'sucursal={self.branch2.pk}',
                    usuario,
                )
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.data['codigo'], 'sin_permiso')

    def test_clientes_agregados_y_protegidos(self):
        response = self.get(f'/api/v1/negocios/{self.business.pk}/clientes/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)
        fila = next(
            item for item in response.data['results']
            if item['id'] == self.client_user.pk
        )
        self.assertEqual(fila['visitas'], 1)
        self.assertEqual(fila['puntos'], 12)
        self.assertEqual(fila['cupones'], 1)
        supervisor = self.get(
            f'/api/v1/negocios/{self.business.pk}/clientes/', self.supervisor,
        )
        self.assertEqual(supervisor.status_code, 403)
        busqueda = self.get(
            f'/api/v1/negocios/{self.business.pk}/clientes/'
            f'?buscar={self.client_user2.correo}',
        )
        self.assertEqual(busqueda.data['count'], 1)


class TarjetasPortalTests(OperacionesBaseTests):
    def datos_tarjeta(self, nombre='Tarjeta Nueva', **extra):
        datos = {
            'nombre': nombre,
            'meta': 3,
            'es_repetible': False,
            'fecha_inicio': timezone.now().isoformat(),
            'recompensa': {
                'titulo': f'Premio {nombre}',
                'descripcion': 'Premio de prueba',
                'tipo': 'gratis',
                'terminos_condiciones': 'Válido.',
                'vigencia_dias': 30,
            },
        }
        datos.update(extra)
        return datos

    def test_crea_tarjeta_y_recompensa_meta(self):
        response = self.post(
            f'/api/v1/negocios/{self.business.pk}/tarjetas/',
            self.datos_tarjeta(),
        )
        self.assertEqual(response.status_code, 201)
        tarjeta = models.Dinamica.objects.get(pk=response.data['tarjeta']['id'])
        recompensa = models.Recompensa.objects.get(
            pk=response.data['recompensa']['id'],
        )
        self.assertEqual(tarjeta.tipo, 'sellos')
        self.assertEqual(tarjeta.meta, 3)
        self.assertEqual(recompensa.dinamica_id, tarjeta.pk)
        self.assertTrue(recompensa.es_meta)
        self.assertEqual(recompensa.negocio_id, self.business.pk)

    def test_limite_free_de_tarjetas(self):
        self.assertEqual(self.post(
            f'/api/v1/negocios/{self.business.pk}/tarjetas/',
            self.datos_tarjeta('Uno'),
        ).status_code, 201)
        self.assertEqual(self.post(
            f'/api/v1/negocios/{self.business.pk}/tarjetas/',
            self.datos_tarjeta('Dos'),
        ).status_code, 201)
        response = self.post(
            f'/api/v1/negocios/{self.business.pk}/tarjetas/',
            self.datos_tarjeta('Tres'),
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'limite_plan')
        self.assertEqual(models.Dinamica.objects.filter(
            negocio=self.business, tipo='sellos',
        ).count(), 2)

    def test_error_de_recompensa_revierte_la_tarjeta(self):
        datos = self.datos_tarjeta('Inválida')
        datos['recompensa']['tipo'] = 'descuento'
        response = self.post(
            f'/api/v1/negocios/{self.business.pk}/tarjetas/', datos,
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(models.Dinamica.objects.filter(
            negocio=self.business, nombre='Inválida',
        ).exists())

    def test_supervisor_no_crea_tarjetas(self):
        response = self.post(
            f'/api/v1/negocios/{self.business.pk}/tarjetas/',
            self.datos_tarjeta(),
            self.supervisor,
        )
        self.assertEqual(response.status_code, 403)

    def test_desactivar_tarjeta_conserva_ciclo(self):
        response = self.post(
            f'/api/v1/negocios/{self.business.pk}/tarjetas/',
            self.datos_tarjeta('Con ciclo'),
        )
        tarjeta = models.Dinamica.objects.get(pk=response.data['tarjeta']['id'])
        ciclo = models.CicloTarjeta.objects.create(
            usuario=self.client_user, dinamica=tarjeta,
            negocio=self.business, meta=tarjeta.meta,
            sellos_actuales=1, fecha_inicio=timezone.now(),
            estado='en_curso',
        )
        self.auth(self.owner)
        actualizada = self.client.patch(
            f'/api/v1/dinamica/actualizar/{tarjeta.pk}/',
            {'status': False}, format='json',
        )
        self.assertEqual(actualizada.status_code, 200)
        ciclo.refresh_from_db()
        self.assertEqual(ciclo.estado, 'en_curso')
        self.assertTrue(ciclo.sellos_actuales == 1)

    def test_desactivar_recompensa_conserva_cupon(self):
        cupon = crear_cupon(self.client_user, self.business, self.reward)
        self.auth(self.owner)
        response = self.client.patch(
            f'/api/v1/recompensa/actualizar/{self.reward.pk}/',
            {'status': False}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'disponible')


class FiltrosFechaZonaHorariaTests(TestCase):
    def setUp(self):
        self.owner = crear_usuario()
        self.consumer = crear_usuario()
        self.business = crear_negocio(
            'Zona Horaria', zona_horaria='America/Tijuana',
        )
        models.UsuarioNegocio.objects.create(
            usuario=self.owner, negocio=self.business,
            sucursal=None, rol_comercio='dueno',
        )
        self.reward = crear_recompensa(self.business, costo=10)
        self.client = APIClient()

    def get(self, path):
        self.client.force_authenticate(self.owner)
        return self.client.get(path)

    def url_canjes(self, desde=None, hasta=None):
        params = '&'.join(
            f'{nombre}={valor}'
            for nombre, valor in (('desde', desde), ('hasta', hasta))
            if valor is not None
        )
        base = f'/api/v1/negocios/{self.business.pk}/canjes/'
        return f'{base}?{params}' if params else base

    def url_cupones(self, desde=None, hasta=None):
        params = '&'.join(
            f'{nombre}={valor}'
            for nombre, valor in (('desde', desde), ('hasta', hasta))
            if valor is not None
        )
        base = f'/api/v1/negocios/{self.business.pk}/cupones/'
        return f'{base}?{params}' if params else base

    def crear_canje(self, fecha):
        cupon = crear_cupon(self.consumer, self.business, self.reward)
        canje = models.Canje.objects.create(
            cupon=cupon, negocio=self.business,
            origen='cliente', metodo='visual',
        )
        models.Canje.objects.filter(pk=canje.pk).update(fecha=fecha)
        return canje

    def crear_emision(self, fecha):
        cupon = crear_cupon(self.consumer, self.business, self.reward)
        models.CuponUsuario.objects.filter(pk=cupon.pk).update(
            fecha_emision=fecha,
        )
        return cupon

    def test_canje_cerca_de_medianoche_en_invierno(self):
        canje = self.crear_canje(
            datetime(2026, 1, 15, 7, 30, tzinfo=dt_timezone.utc),
        )
        response = self.get(self.url_canjes(
            desde='2026-01-14', hasta='2026-01-14',
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], canje.pk)

        response = self.get(self.url_canjes(
            desde='2026-01-15', hasta='2026-01-15',
        ))
        self.assertEqual(response.data['count'], 0)

    def test_canje_cerca_de_medianoche_en_verano(self):
        canje = self.crear_canje(
            datetime(2026, 7, 15, 6, 30, tzinfo=dt_timezone.utc),
        )
        response = self.get(self.url_canjes(
            desde='2026-07-14', hasta='2026-07-14',
        ))
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], canje.pk)

        response = self.get(self.url_canjes(
            desde='2026-07-15', hasta='2026-07-15',
        ))
        self.assertEqual(response.data['count'], 0)

    def test_canje_usa_zona_del_negocio_distinta(self):
        self.business.zona_horaria = 'America/Mexico_City'
        self.business.save(update_fields=['zona_horaria'])
        canje = self.crear_canje(
            datetime(2026, 1, 15, 5, 30, tzinfo=dt_timezone.utc),
        )
        response = self.get(self.url_canjes(
            desde='2026-01-14', hasta='2026-01-14',
        ))
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], canje.pk)

        response = self.get(self.url_canjes(
            desde='2026-01-15', hasta='2026-01-15',
        ))
        self.assertEqual(response.data['count'], 0)

    def test_canjes_en_el_dia_del_cambio_de_horario(self):
        canjes = [
            self.crear_canje(datetime(
                2026, 3, 8, 9, 30, tzinfo=dt_timezone.utc,
            )),
            self.crear_canje(datetime(
                2026, 3, 8, 10, 30, tzinfo=dt_timezone.utc,
            )),
            self.crear_canje(datetime(
                2026, 3, 9, 6, 30, tzinfo=dt_timezone.utc,
            )),
        ]
        response = self.get(self.url_canjes(
            desde='2026-03-08', hasta='2026-03-08',
        ))
        self.assertEqual(response.data['count'], 3)
        self.assertEqual(
            sorted(fila['id'] for fila in response.data['results']),
            sorted(canje.pk for canje in canjes),
        )

        response = self.get(self.url_canjes(
            desde='2026-03-09', hasta='2026-03-09',
        ))
        self.assertEqual(response.data['count'], 0)

    def test_limites_parciales_de_fechas_en_canjes(self):
        primero = self.crear_canje(
            datetime(2026, 1, 14, 20, 0, tzinfo=dt_timezone.utc),
        )
        segundo = self.crear_canje(
            datetime(2026, 1, 15, 20, 0, tzinfo=dt_timezone.utc),
        )
        tercero = self.crear_canje(
            datetime(2026, 1, 16, 20, 0, tzinfo=dt_timezone.utc),
        )

        self.assertEqual(
            self.get(self.url_canjes(desde='2026-01-15')).data['count'], 2,
        )
        self.assertEqual(
            self.get(self.url_canjes(hasta='2026-01-15')).data['count'], 2,
        )
        response = self.get(self.url_canjes(
            desde='2026-01-15', hasta='2026-01-15',
        ))
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], segundo.pk)
        self.assertEqual(self.get(self.url_canjes()).data['count'], 3)
        self.assertIn(
            primero.pk,
            [fila['id'] for fila in self.get(self.url_canjes()).data['results']],
        )
        self.assertIn(
            tercero.pk,
            [fila['id'] for fila in self.get(self.url_canjes()).data['results']],
        )

    def test_fechas_invalidas_y_rango_invertido(self):
        rutas = (
            self.url_canjes(desde='2026-13-01'),
            self.url_canjes(desde='2026-01-15', hasta='2026-01-14'),
            self.url_cupones(desde='2026-13-01'),
            self.url_cupones(desde='2026-01-15', hasta='2026-01-14'),
        )
        for ruta in rutas:
            with self.subTest(ruta=ruta):
                response = self.get(ruta)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data['codigo'], 'fechas_invalidas')

    def test_cupones_cerca_de_medianoche_en_invierno(self):
        cupon = self.crear_emision(
            datetime(2026, 1, 15, 7, 30, tzinfo=dt_timezone.utc),
        )
        response = self.get(self.url_cupones(
            desde='2026-01-14', hasta='2026-01-14',
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], cupon.pk)

        response = self.get(self.url_cupones(
            desde='2026-01-15', hasta='2026-01-15',
        ))
        self.assertEqual(response.data['count'], 0)

    def test_cupones_cerca_de_medianoche_en_verano(self):
        cupon = self.crear_emision(
            datetime(2026, 7, 15, 6, 30, tzinfo=dt_timezone.utc),
        )
        response = self.get(self.url_cupones(
            desde='2026-07-14', hasta='2026-07-14',
        ))
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], cupon.pk)

        response = self.get(self.url_cupones(
            desde='2026-07-15', hasta='2026-07-15',
        ))
        self.assertEqual(response.data['count'], 0)

    def test_limites_parciales_de_fechas_en_cupones(self):
        self.crear_emision(datetime(2026, 1, 14, 20, 0, tzinfo=dt_timezone.utc))
        segundo = self.crear_emision(
            datetime(2026, 1, 15, 20, 0, tzinfo=dt_timezone.utc),
        )
        self.crear_emision(datetime(2026, 1, 16, 20, 0, tzinfo=dt_timezone.utc))

        self.assertEqual(
            self.get(self.url_cupones(desde='2026-01-15')).data['count'], 2,
        )
        self.assertEqual(
            self.get(self.url_cupones(hasta='2026-01-15')).data['count'], 2,
        )
        response = self.get(self.url_cupones(
            desde='2026-01-15', hasta='2026-01-15',
        ))
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], segundo.pk)
        self.assertEqual(self.get(self.url_cupones()).data['count'], 3)

    def test_filtro_estado_normaliza_cupones_vencidos(self):
        vencido = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        disponible = crear_cupon(
            self.consumer, self.business, self.reward, dias=30,
        )
        canjeado = crear_cupon(
            self.consumer, self.business, self.reward,
            dias=30, status='canjeado',
        )
        anulado = crear_cupon(
            self.consumer, self.business, self.reward,
            dias=30, status='anulado',
        )

        response = self.get(self.url_cupones())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 4)
        vencido.refresh_from_db()
        self.assertEqual(vencido.status, 'vencido')

        vencidos = self.get(f'{self.url_cupones()}?estado=vencido')
        self.assertEqual(vencidos.data['count'], 1)
        self.assertEqual(vencidos.data['results'][0]['id'], vencido.pk)

        disponibles = self.get(f'{self.url_cupones()}?estado=disponible')
        self.assertEqual(
            [fila['id'] for fila in disponibles.data['results']],
            [disponible.pk],
        )
        self.assertEqual(
            self.get(f'{self.url_cupones()}?estado=canjeado').data['count'], 1,
        )
        self.assertEqual(
            self.get(f'{self.url_cupones()}?estado=anulado').data['count'], 1,
        )
