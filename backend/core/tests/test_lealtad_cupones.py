"""Pruebas de catálogo, adquisición, stock e idempotencia de cupones."""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.services.lealtad import cupones, puntos
from core.services.lealtad.errores import ConflictoIdempotencia
from core.tests.helpers import (
    crear_cupon,
    crear_dinamica_puntos,
    crear_negocio,
    crear_recompensa,
    crear_tarjeta,
    crear_usuario,
)


class AdquisicionCuponesTests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.admin = crear_usuario(rol='admin_sistema')
        self.business = crear_negocio()
        self.reward = crear_recompensa(
            self.business, costo=50, titulo='Café gratis', cantidad_disponible=2,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.consumer)
        puntos.otorgar_puntos(
            usuario=self.consumer, negocio=self.business, cantidad=100,
            origen='ajuste', referencia='saldo-inicial',
        )

    def adquirir(self, reward=None, clave=None):
        return self.client.post('/api/v1/cupones/adquirir/', {
            'recompensa': (reward or self.reward).pk,
            'clave_idempotencia': str(clave or uuid4()),
        }, format='json')

    def test_adquisicion_descuenta_puntos_y_emite_cupon(self):
        response = self.adquirir()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['saldo_restante'], 50)
        cupon = models.CuponUsuario.objects.get()
        self.assertEqual(cupon.status, 'disponible')
        self.assertEqual(cupon.costo_pagado, 50)
        self.assertEqual(cupon.titulo_beneficio, self.reward.titulo)
        self.reward.refresh_from_db()
        self.assertEqual(self.reward.cantidad_disponible, 1)
        self.assertEqual(
            models.MovimientoPuntos.objects.get(tipo='consumido').cantidad, -50,
        )

    def test_idempotencia_devuelve_el_mismo_cupon(self):
        clave = uuid4()
        primera = self.adquirir(clave=clave)
        segunda = self.adquirir(clave=clave)
        self.assertEqual(primera.status_code, 201)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(primera.data['cupon']['uuid'], segunda.data['cupon']['uuid'])
        self.assertEqual(models.CuponUsuario.objects.count(), 1)
        self.assertEqual(models.SaldoPuntos.objects.get().saldo_actual, 50)

    def test_adquisicion_genera_una_notificacion_de_cupon(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.adquirir()
        self.assertEqual(response.status_code, 201)

        notificacion = models.Notificacion.objects.get()
        self.assertEqual(notificacion.usuario, self.consumer)
        self.assertEqual(notificacion.tipo, 'cupon')
        self.assertIn(self.reward.titulo, notificacion.titulo)
        self.assertIn(self.business.nombre, notificacion.cuerpo)
        self.assertIn('billetera', notificacion.cuerpo)

    def test_reintento_idempotente_no_duplica_notificacion(self):
        clave = uuid4()
        with self.captureOnCommitCallbacks(execute=True):
            primera = self.adquirir(clave=clave)
        with self.captureOnCommitCallbacks(execute=True):
            segunda = self.adquirir(clave=clave)

        self.assertEqual(primera.status_code, 201)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(
            models.Notificacion.objects.filter(
                usuario=self.consumer, tipo='cupon',
            ).count(),
            1,
        )

    def test_adquisicion_rechazada_no_genera_notificacion(self):
        caro = crear_recompensa(self.business, costo=500, titulo='Caro')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.adquirir(reward=caro)

        self.assertEqual(response.status_code, 409)
        self.assertFalse(models.Notificacion.objects.exists())

    def test_fallo_de_notificacion_no_revierte_la_adquisicion(self):
        with patch(
            'core.services.notificaciones.models.Notificacion.objects.create',
            side_effect=RuntimeError('fallo simulado de notificación'),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.adquirir()

        self.assertEqual(response.status_code, 201)
        self.assertTrue(models.CuponUsuario.objects.filter(
            usuario=self.consumer, recompensa=self.reward,
        ).exists())
        self.assertFalse(models.Notificacion.objects.exists())

    def test_idempotencia_con_otra_recompensa_es_conflicto(self):
        otra = crear_recompensa(self.business, costo=10, titulo='Otra')
        clave = uuid4()
        self.assertEqual(self.adquirir(clave=clave).status_code, 201)
        response = self.adquirir(reward=otra, clave=clave)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'conflicto_idempotencia')
        self.assertEqual(models.CuponUsuario.objects.count(), 1)

    def test_sin_puntos_insuficientes(self):
        caro = crear_recompensa(self.business, costo=500, titulo='Caro')
        response = self.adquirir(reward=caro)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'puntos_insuficientes')
        self.assertEqual(models.CuponUsuario.objects.count(), 0)

    def test_sin_stock(self):
        self.reward.cantidad_disponible = 0
        self.reward.save(update_fields=['cantidad_disponible'])
        response = self.adquirir()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'sin_stock')

    def test_recompensa_inactiva(self):
        self.reward.status = False
        self.reward.save(update_fields=['status'])
        response = self.adquirir()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'recompensa_inactiva')

    def test_cupon_conserva_condiciones_tras_desactivar_recompensa(self):
        response = self.adquirir()
        self.assertEqual(response.status_code, 201)
        titulo = self.reward.titulo
        self.reward.titulo = 'Título nuevo'
        self.reward.status = False
        self.reward.save(update_fields=['titulo', 'status'])
        cupon = models.CuponUsuario.objects.get()
        self.assertEqual(cupon.titulo_beneficio, titulo)
        self.assertEqual(cupon.status, 'disponible')

    def test_vencimiento_se_recorta_al_fin_de_la_dinamica(self):
        dinamica = crear_dinamica_puntos(self.business, puntos=1)
        dinamica.fecha_fin = timezone.now() + timedelta(days=2)
        dinamica.save(update_fields=['fecha_fin'])
        recompensa = crear_recompensa(
            self.business, costo=1, titulo='Con dinámica',
            dinamica=dinamica, vigencia_dias=30,
        )
        response = self.adquirir(reward=recompensa)
        self.assertEqual(response.status_code, 201)
        cupon = models.CuponUsuario.objects.get(recompensa=recompensa)
        self.assertLessEqual(cupon.fecha_expiracion, dinamica.fecha_fin)

    def test_clave_de_idempotencia_obligatoria(self):
        response = self.client.post('/api/v1/cupones/adquirir/', {
            'recompensa': self.reward.pk,
        }, format='json')
        self.assertEqual(response.status_code, 400)

    def test_clave_usada_en_ajuste_no_se_reutiliza_en_adquisicion(self):
        clave = uuid4()
        puntos.ajustar_puntos(
            usuario=self.consumer,
            negocio=self.business,
            cantidad=5,
            motivo='Ajuste previo',
            creado_por=self.admin,
            clave_idempotencia=str(clave),
        )
        response = self.adquirir(clave=clave)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'conflicto_idempotencia')
        self.assertEqual(models.CuponUsuario.objects.count(), 0)

    def test_clave_usada_en_adquisicion_no_se_reutiliza_en_ajuste(self):
        clave = uuid4()
        self.assertEqual(self.adquirir(clave=clave).status_code, 201)
        with self.assertRaises(ConflictoIdempotencia) as contexto:
            puntos.ajustar_puntos(
                usuario=self.consumer,
                negocio=self.business,
                cantidad=5,
                motivo='Ajuste posterior',
                creado_por=self.admin,
                clave_idempotencia=str(clave),
            )
        self.assertEqual(contexto.exception.codigo, 'conflicto_idempotencia')


class CatalogoTests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.business = crear_negocio()
        self.client = APIClient()
        self.client.force_authenticate(self.consumer)

    def test_catalogo_excluye_meta_agotadas_e_inactivas(self):
        disponible = crear_recompensa(self.business, costo=10, titulo='Disponible')
        crear_recompensa(
            self.business, costo=10, titulo='Agotada', cantidad_disponible=0,
        )
        crear_recompensa(self.business, costo=10, titulo='Inactiva', status=False)
        _, meta = crear_tarjeta(self.business)
        response = self.client.get(f'/api/v1/negocios/{self.business.pk}/catalogo/')
        self.assertEqual(response.status_code, 200)
        ids = [fila['id'] for fila in response.data['recompensas']]
        self.assertEqual(ids, [disponible.pk])
        self.assertNotIn(meta.pk, ids)


class ExpiracionCuponesTests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.other = crear_usuario()
        self.business = crear_negocio()
        self.other_business = crear_negocio('Otro')
        self.reward = crear_recompensa(self.business, costo=10, titulo='Café')
        self.other_reward = crear_recompensa(
            self.other_business, costo=10, titulo='Té',
        )

    def test_marca_vencido_el_cupon_disponible_expirado(self):
        cupon = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        self.assertEqual(cupones.expirar_cupones(), 1)
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'vencido')

    def test_cupon_vigente_permanece_disponible(self):
        cupon = crear_cupon(
            self.consumer, self.business, self.reward, dias=30,
        )
        self.assertEqual(cupones.expirar_cupones(), 0)
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'disponible')

    def test_canjeados_y_anulados_conservan_su_estado(self):
        canjeado = crear_cupon(
            self.consumer, self.business, self.reward,
            dias=-1, status='canjeado',
        )
        anulado = crear_cupon(
            self.other, self.business, self.reward,
            dias=-1, status='anulado',
        )
        self.assertEqual(cupones.expirar_cupones(), 0)
        canjeado.refresh_from_db()
        anulado.refresh_from_db()
        self.assertEqual(canjeado.status, 'canjeado')
        self.assertEqual(anulado.status, 'anulado')

    def test_segunda_ejecucion_es_idempotente(self):
        crear_cupon(self.consumer, self.business, self.reward, dias=-1)
        self.assertEqual(cupones.expirar_cupones(), 1)
        self.assertEqual(cupones.expirar_cupones(), 0)

    def test_no_genera_movimientos_ni_altera_saldos(self):
        puntos.otorgar_puntos(
            usuario=self.consumer,
            negocio=self.business,
            cantidad=100,
            origen='ajuste',
            referencia='saldo-inicial',
        )
        crear_cupon(self.consumer, self.business, self.reward, dias=-1)
        movimientos_antes = models.MovimientoPuntos.objects.count()
        saldo_antes = models.SaldoPuntos.objects.get(
            usuario=self.consumer, negocio=self.business,
        ).saldo_actual
        self.assertEqual(cupones.expirar_cupones(), 1)
        self.assertEqual(models.MovimientoPuntos.objects.count(), movimientos_antes)
        self.assertEqual(models.SaldoPuntos.objects.get(
            usuario=self.consumer, negocio=self.business,
        ).saldo_actual, saldo_antes)

    def test_acota_por_usuario(self):
        propio = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        ajeno = crear_cupon(self.other, self.business, self.reward, dias=-1)
        self.assertEqual(cupones.expirar_cupones(usuario=self.consumer), 1)
        propio.refresh_from_db()
        ajeno.refresh_from_db()
        self.assertEqual(propio.status, 'vencido')
        self.assertEqual(ajeno.status, 'disponible')

    def test_acota_por_negocio(self):
        propio = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        ajeno = crear_cupon(
            self.consumer, self.other_business, self.other_reward, dias=-1,
        )
        self.assertEqual(cupones.expirar_cupones(negocio=self.business), 1)
        propio.refresh_from_db()
        ajeno.refresh_from_db()
        self.assertEqual(propio.status, 'vencido')
        self.assertEqual(ajeno.status, 'disponible')

    def test_acota_por_cupon_uuid(self):
        objetivo = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        otro = crear_cupon(self.other, self.business, self.reward, dias=-1)
        self.assertEqual(cupones.expirar_cupones(cupon_uuid=objetivo.uuid), 1)
        objetivo.refresh_from_db()
        otro.refresh_from_db()
        self.assertEqual(objetivo.status, 'vencido')
        self.assertEqual(otro.status, 'disponible')

    def test_uuid_invalido_devuelve_cero(self):
        cupon = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        self.assertEqual(cupones.expirar_cupones(cupon_uuid='no-es-uuid'), 0)
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'disponible')

    def test_dry_run_cuenta_sin_modificar(self):
        crear_cupon(self.consumer, self.business, self.reward, dias=-1)
        cupon = models.CuponUsuario.objects.get()
        self.assertEqual(cupones.expirar_cupones(dry_run=True), 1)
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'disponible')


class ExpirarCuponesCommandTests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.business = crear_negocio()
        self.reward = crear_recompensa(self.business, costo=10)
        self.vencido = crear_cupon(
            self.consumer, self.business, self.reward, dias=-1,
        )
        self.vigente = crear_cupon(
            self.consumer, self.business, self.reward, dias=30,
        )

    def test_dry_run_no_modifica_datos(self):
        salida = StringIO()
        call_command('expirar_cupones', '--dry-run', stdout=salida)
        self.assertIn('Cupones por vencer (dry-run): 1', salida.getvalue())
        self.vencido.refresh_from_db()
        self.assertEqual(self.vencido.status, 'disponible')

    def test_filtra_por_usuario_y_negocio(self):
        otro = crear_usuario()
        otro_negocio = crear_negocio('Otro')
        otra_recompensa = crear_recompensa(otro_negocio, costo=10)
        ajeno = crear_cupon(otro, otro_negocio, otra_recompensa, dias=-1)

        salida = StringIO()
        call_command(
            'expirar_cupones', f'--usuario={self.consumer.pk}', stdout=salida,
        )
        self.assertIn('Cupones vencidos: 1', salida.getvalue())
        self.vencido.refresh_from_db()
        ajeno.refresh_from_db()
        self.assertEqual(self.vencido.status, 'vencido')
        self.assertEqual(ajeno.status, 'disponible')

        salida = StringIO()
        call_command(
            'expirar_cupones', f'--negocio={otro_negocio.pk}', stdout=salida,
        )
        self.assertIn('Cupones vencidos: 1', salida.getvalue())
        ajeno.refresh_from_db()
        self.assertEqual(ajeno.status, 'vencido')

    def test_ejecucion_repetida_es_idempotente(self):
        primera = StringIO()
        call_command('expirar_cupones', stdout=primera)
        self.assertIn('Cupones vencidos: 1', primera.getvalue())
        segunda = StringIO()
        call_command('expirar_cupones', stdout=segunda)
        self.assertIn('Cupones vencidos: 0', segunda.getvalue())
