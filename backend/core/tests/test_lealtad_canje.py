"""Pruebas del canje iniciado por el cliente."""

from datetime import timedelta

from django.test import TestCase, override_settings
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


class CanjeClienteTests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.other = crear_usuario()
        self.business = crear_negocio()
        self.reward = crear_recompensa(self.business, costo=10, titulo='Café')
        self.coupon = crear_cupon(self.consumer, self.business, self.reward)
        self.client = APIClient()

    def canjear(self, usuario=None, cupon=None, data=None):
        self.client.force_authenticate(usuario or self.consumer)
        url = f'/api/v1/cupones/{(cupon or self.coupon).uuid}/canjear/'
        if data is None:
            return self.client.post(url)
        return self.client.post(url, data, format='json')

    def test_canje_consume_cupon_y_devuelve_pantalla(self):
        response = self.canjear()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['cupon']['status'], 'canjeado')
        self.assertEqual(response.data['canje']['duracion_segundos'], 300)
        self.assertIsNotNone(response.data['canje']['token_validacion'])
        self.assertIsNotNone(response.data['canje']['servidor_ahora'])
        self.coupon.refresh_from_db()
        self.assertEqual(self.coupon.status, 'canjeado')
        canje = models.Canje.objects.get()
        self.assertEqual(canje.origen, 'cliente')
        self.assertEqual(canje.metodo, 'visual')
        self.assertIsNone(canje.sucursal)
        self.assertEqual(canje.negocio, self.business)

    def test_doble_canje_es_rechazado(self):
        self.assertEqual(self.canjear().status_code, 200)
        response = self.canjear()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'cupon_no_disponible')
        self.assertEqual(models.Canje.objects.count(), 1)

    def test_cupon_vencido_es_rechazado_y_persiste_vencido(self):
        vencido = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        response = self.canjear(cupon=vencido)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'cupon_no_disponible')
        vencido.refresh_from_db()
        self.assertEqual(vencido.status, 'vencido')
        self.assertEqual(models.Canje.objects.count(), 0)

    def test_cupon_ajeno_es_rechazado(self):
        response = self.canjear(usuario=self.other)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'cupon_ajeno')
        self.assertEqual(models.Canje.objects.count(), 0)

    def test_cupon_anulado_es_rechazado(self):
        self.coupon.status = 'anulado'
        self.coupon.save(update_fields=['status'])
        response = self.canjear()
        self.assertEqual(response.status_code, 409)

    @override_settings(CANJE_VALIDACION_SEGUNDOS=60)
    def test_duracion_configurable(self):
        response = self.canjear()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['canje']['duracion_segundos'], 60)
        expira = response.data['canje']['expira_en']
        ahora = response.data['canje']['servidor_ahora']
        self.assertGreaterEqual(
            (expira - ahora).total_seconds(), 55,
        )

    def test_sucursal_explicita_valida_se_persiste(self):
        sucursal = crear_sucursal(self.business, 'Centro')
        response = self.canjear(data={'sucursal': sucursal.pk})
        self.assertEqual(response.status_code, 200)
        canje = models.Canje.objects.get()
        self.assertEqual(canje.sucursal, sucursal)
        self.assertEqual(canje.negocio, self.business)
        self.assertEqual(canje.origen, 'cliente')
        self.assertEqual(canje.metodo, 'visual')
        self.assertIsNone(canje.validado_por)
        self.coupon.refresh_from_db()
        self.assertEqual(self.coupon.status, 'canjeado')

    def test_sucursal_inexistente_rechaza_sin_consumo(self):
        response = self.canjear(data={'sucursal': 999999})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data['codigo'], 'sucursal_no_encontrada')
        self.assertEqual(models.Canje.objects.count(), 0)
        self.coupon.refresh_from_db()
        self.assertEqual(self.coupon.status, 'disponible')

    def test_sucursal_inactiva_rechaza_sin_consumo(self):
        sucursal = crear_sucursal(self.business, 'Inactiva', status=False)
        response = self.canjear(data={'sucursal': sucursal.pk})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'sucursal_inactiva')
        self.assertEqual(models.Canje.objects.count(), 0)
        self.coupon.refresh_from_db()
        self.assertEqual(self.coupon.status, 'disponible')

    def test_sucursal_de_otro_negocio_rechaza_sin_consumo(self):
        otro_negocio = crear_negocio('Otro negocio')
        sucursal = crear_sucursal(otro_negocio, 'Ajena')
        response = self.canjear(data={'sucursal': sucursal.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data['codigo'], 'sucursal_no_encontrada')
        self.assertEqual(models.Canje.objects.count(), 0)
        self.coupon.refresh_from_db()
        self.assertEqual(self.coupon.status, 'disponible')

    def test_sucursal_mal_formada_es_400(self):
        for valor in ('no-es-id', 0, -3, 9223372036854775808):
            with self.subTest(valor=valor):
                response = self.canjear(data={'sucursal': valor})
                self.assertEqual(response.status_code, 400)
                self.assertIn('sucursal', response.data)
                self.assertEqual(models.Canje.objects.count(), 0)
                self.coupon.refresh_from_db()
                self.assertEqual(self.coupon.status, 'disponible')

    def test_autoasigna_unica_sucursal_activa_ignorando_inactivas(self):
        activa = crear_sucursal(self.business, 'Activa')
        crear_sucursal(self.business, 'Inactiva', status=False)
        response = self.canjear()
        self.assertEqual(response.status_code, 200)
        canje = models.Canje.objects.get()
        self.assertEqual(canje.sucursal, activa)

    def test_no_autoasigna_con_varias_sucursales_activas(self):
        crear_sucursal(self.business, 'Centro')
        crear_sucursal(self.business, 'Norte')
        response = self.canjear()
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(models.Canje.objects.get().sucursal)

    def test_no_autoasigna_sin_sucursales_activas(self):
        crear_sucursal(self.business, 'Inactiva', status=False)
        response = self.canjear()
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(models.Canje.objects.get().sucursal)

    def test_autoasignacion_no_infiere_por_visita_previa(self):
        primera = crear_sucursal(self.business, 'Centro')
        crear_sucursal(self.business, 'Norte')
        models.RegistroActividad.objects.create(
            usuario=self.consumer,
            negocio=self.business,
            sucursal=primera,
            tipo='visita',
            fecha_negocio=timezone.localdate(),
            es_valida=True,
        )
        response = self.canjear()
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(models.Canje.objects.get().sucursal)

    def test_cuerpo_vacio_y_objeto_vacio_siguen_funcionando(self):
        segundo = crear_cupon(self.consumer, self.business, self.reward)
        vacio = self.canjear()
        self.assertEqual(vacio.status_code, 200)
        objeto = self.canjear(cupon=segundo, data={})
        self.assertEqual(objeto.status_code, 200)
        self.assertEqual(models.Canje.objects.count(), 2)
        self.assertEqual(
            list(models.Canje.objects.values_list('sucursal_id', flat=True)),
            [None, None],
        )
        self.coupon.refresh_from_db()
        segundo.refresh_from_db()
        self.assertEqual(self.coupon.status, 'canjeado')
        self.assertEqual(segundo.status, 'canjeado')

    def test_expiracion_del_canje_no_altera_cupones_ajenos(self):
        vencido = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        response = self.canjear(usuario=self.other, cupon=vencido)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'cupon_ajeno')
        vencido.refresh_from_db()
        self.assertEqual(vencido.status, 'disponible')
        self.assertEqual(models.Canje.objects.count(), 0)
