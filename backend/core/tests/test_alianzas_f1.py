"""Pruebas de la fase F1 del rediseño de alianzas.

Cubre el backfill (llamando a las funciones reales de las migraciones), las
constraints, las guardas de catálogo/adquisición/canje, la trazabilidad de
puntos, el comando de rollback y el default del flag.
"""

import importlib
from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO
from uuid import uuid4

from django.apps import apps as django_apps
from django.conf import settings
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.services.lealtad import cupones, puntos
from core.services.lealtad.errores import NegocioInactivo
from core.tests.helpers import (
    crear_negocio,
    crear_recompensa,
    crear_usuario,
)

backfill_legacy = importlib.import_module(
    'core.migrations.0026_backfill_recompensas_alianza_legacy'
)
backfill_cupones = importlib.import_module(
    'core.migrations.0027_backfill_cupones_negocio_puntos_origen'
)
backfill_movimientos = importlib.import_module(
    'core.migrations.0028_backfill_movimientos_cupon_alianza'
)


def crear_alianza(
    negocio1, negocio2, *, inicio=None, fin=None, status='activa',
):
    ahora = timezone.now()
    return models.Alianza.objects.create(
        negocio1=negocio1,
        negocio2=negocio2,
        condicion_participacion='Beneficio cruzado de prueba.',
        status=status,
        fecha_inicio=inicio or ahora - timedelta(days=1),
        fecha_fin=fin or ahora + timedelta(days=60),
    )


def crear_recompensa_alianza(
    *, alianza, negocio, modalidad='visita', fuente=None, costo=0,
    titulo='Beneficio de alianza', dinamica=None, es_meta=False,
    status=True, cantidad_disponible=None,
):
    return models.Recompensa.objects.create(
        titulo=f'{titulo} {uuid4().hex[:6]}',
        descripcion='Beneficio de alianza de prueba.',
        tipo='gratis',
        costo_desbloqueo=costo,
        terminos_condiciones='Válido durante la alianza.',
        status=status,
        negocio=negocio,
        alianza=alianza,
        modalidad_alianza=modalidad,
        negocio_fuente=fuente,
        dinamica=dinamica,
        es_meta=es_meta,
        vigencia_dias=30,
        cantidad_disponible=cantidad_disponible,
    )


def crear_cupon(
    usuario, negocio, recompensa, *, origen='puntos', costo=0, clave=None,
):
    return models.CuponUsuario.objects.create(
        usuario=usuario,
        negocio=negocio,
        recompensa=recompensa,
        origen=origen,
        costo_pagado=costo,
        clave_idempotencia=clave,
        fecha_expiracion=timezone.now() + timedelta(days=30),
        titulo_beneficio=recompensa.titulo,
    )


class BackfillF1Tests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.negocio_a = crear_negocio('Backfill A')
        self.negocio_b = crear_negocio('Backfill B')
        self.alianza = crear_alianza(self.negocio_a, self.negocio_b)

    def test_backfill_recompensas_marca_solo_alianzas_legacy(self):
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad=None,
            fuente=self.negocio_b,
        )
        dinamica = models.Dinamica.objects.create(
            nombre='Dinámica alianza',
            tipo='puntos',
            regla_conversion=1,
            fecha_inicio=timezone.now() - timedelta(days=10),
            negocio=self.negocio_a,
        )
        con_dinamica = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad=None,
            fuente=self.negocio_b,
            dinamica=dinamica,
        )
        normal = crear_recompensa(self.negocio_a, costo=5)

        backfill_legacy.backfill_recompensas(
            django_apps, batch_size=1,
        )

        for fila in (recompensa, con_dinamica):
            fila.refresh_from_db()
            self.assertEqual(fila.modalidad_alianza, 'legacy')
            self.assertEqual(fila.frecuencia_obtencion, 'por_visita')
            self.assertEqual(fila.ambito_canje, 'todas')
            self.assertEqual(fila.aprobacion_fuente, 'no_requerida')
        normal.refresh_from_db()
        self.assertIsNone(normal.modalidad_alianza)
        self.assertEqual(normal.frecuencia_obtencion, 'unica')

        # Segunda ejecución: idempotente.
        backfill_legacy.backfill_recompensas(django_apps, batch_size=1)
        recompensa.refresh_from_db()
        self.assertEqual(recompensa.modalidad_alianza, 'legacy')

    def test_reversa_backfill_recompensas_restaura_null_y_defaults(self):
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad=None,
            fuente=self.negocio_b,
        )
        backfill_legacy.backfill_recompensas(django_apps)
        backfill_legacy.revertir_recompensas(django_apps)
        recompensa.refresh_from_db()
        self.assertIsNone(recompensa.modalidad_alianza)
        self.assertEqual(recompensa.frecuencia_obtencion, 'unica')
        self.assertEqual(recompensa.ambito_canje, 'todas')

    def test_backfill_cupones_solo_puntos_con_costo(self):
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            costo=10,
        )
        normal = crear_recompensa(self.negocio_a, costo=10)
        puntos_con_costo = crear_cupon(
            self.consumer, self.negocio_a, recompensa, costo=10,
        )
        meta = crear_cupon(
            self.consumer, self.negocio_a, recompensa, origen='meta', costo=10,
        )
        admin = crear_cupon(
            self.consumer, self.negocio_a, recompensa, origen='admin', costo=10,
        )
        sin_costo = crear_cupon(
            self.consumer, self.negocio_a, recompensa, costo=0,
        )
        normal_cupon = crear_cupon(
            self.consumer, self.negocio_a, normal, costo=10,
        )

        backfill_cupones.backfill_cupones(django_apps, batch_size=2)

        puntos_con_costo.refresh_from_db()
        self.assertEqual(puntos_con_costo.negocio_puntos_origen_id, self.negocio_a.pk)
        for cupon in (meta, admin, sin_costo, normal_cupon):
            cupon.refresh_from_db()
            self.assertIsNone(cupon.negocio_puntos_origen_id)

        backfill_cupones.revertir_cupones(django_apps)
        puntos_con_costo.refresh_from_db()
        self.assertIsNone(puntos_con_costo.negocio_puntos_origen_id)

    def test_backfill_movimientos_correlaciona_usuario_y_referencia(self):
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            costo=5,
        )
        clave = uuid4()
        cupon = crear_cupon(
            self.consumer, self.negocio_a, recompensa, costo=5, clave=clave,
        )
        movimiento = models.MovimientoPuntos.objects.create(
            usuario=self.consumer,
            negocio=self.negocio_a,
            tipo='consumido',
            cantidad=-5,
            referencia=f'adquisicion:{clave}',
        )
        ajeno = models.MovimientoPuntos.objects.create(
            usuario=crear_usuario(),
            negocio=self.negocio_a,
            tipo='consumido',
            cantidad=-5,
            referencia=f'adquisicion:{clave}',
        )

        backfill_movimientos.backfill_movimientos(django_apps)
        movimiento.refresh_from_db()
        ajeno.refresh_from_db()
        self.assertEqual(movimiento.cupon_id, cupon.pk)
        self.assertIsNone(ajeno.cupon_id)

        # Idempotente.
        backfill_movimientos.backfill_movimientos(django_apps)
        movimiento.refresh_from_db()
        self.assertEqual(movimiento.cupon_id, cupon.pk)

        backfill_movimientos.revertir_movimientos(django_apps)
        movimiento.refresh_from_db()
        self.assertIsNone(movimiento.cupon_id)

    def test_reporte_de_anomalias_no_corrige(self):
        anomalia = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=None,
            modalidad=None,
            fuente=self.negocio_b,
        )
        sano = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad=None,
            fuente=self.negocio_b,
        )

        ids = backfill_movimientos.detectar_anomalias_recompensas(django_apps)
        self.assertEqual(ids, [anomalia.pk])
        salida = StringIO()
        with redirect_stdout(salida):
            backfill_movimientos.reportar_anomalias(django_apps)
        self.assertIn('ALERTA', salida.getvalue())
        self.assertIn(str(anomalia.pk), salida.getvalue())
        anomalia.refresh_from_db()
        sano.refresh_from_db()
        self.assertIsNone(anomalia.negocio_id)
        self.assertEqual(sano.negocio_id, self.negocio_a.pk)


class ConstraintsF1Tests(TestCase):
    def setUp(self):
        self.negocio_a = crear_negocio('Constraint A')
        self.negocio_b = crear_negocio('Constraint B')
        self.alianza = crear_alianza(self.negocio_a, self.negocio_b)

    def datos(self, **extra):
        datos = {
            'titulo': f'Beneficio {uuid4().hex[:6]}',
            'descripcion': 'Prueba de constraint.',
            'tipo': 'gratis',
            'costo_desbloqueo': 0,
            'terminos_condiciones': 'Vigente.',
            'negocio': self.negocio_a,
            'alianza': self.alianza,
            'modalidad_alianza': 'visita',
            'negocio_fuente': self.negocio_b,
            'vigencia_dias': 30,
        }
        datos.update(extra)
        return datos

    def test_acepta_visita_y_puntos_validos(self):
        visita = models.Recompensa.objects.create(**self.datos())
        puntos = models.Recompensa.objects.create(**self.datos(
            modalidad_alianza='puntos', costo_desbloqueo=10,
        ))
        self.assertEqual(visita.modalidad_alianza, 'visita')
        self.assertEqual(puntos.modalidad_alianza, 'puntos')

    def test_rechaza_combinaciones_ab_invalidas(self):
        casos = (
            {'alianza': None},
            {'negocio': None},
            {'negocio_fuente': None},
            {'negocio_fuente': self.negocio_a},
            {'costo_desbloqueo': 5},
            {'modalidad_alianza': 'puntos', 'costo_desbloqueo': 0},
        )
        for extra in casos:
            with self.subTest(extra=extra):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        models.Recompensa.objects.create(**self.datos(**extra))

    def test_rechaza_ab_con_dinamica_o_meta(self):
        dinamica = models.Dinamica.objects.create(
            nombre='Dinámica A/B',
            tipo='puntos',
            regla_conversion=1,
            fecha_inicio=timezone.now() - timedelta(days=1),
            negocio=self.negocio_a,
        )
        for extra in ({'dinamica': dinamica}, {'dinamica': dinamica, 'es_meta': True}):
            with self.subTest(extra=extra):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        models.Recompensa.objects.create(**self.datos(**extra))

    def test_legacy_sin_negocio_sigue_permitido_para_detectarse(self):
        recompensa = models.Recompensa.objects.create(**self.datos(
            modalidad_alianza='legacy', negocio=None,
        ))
        self.assertIsNone(recompensa.negocio_id)


class CatalogoF1Tests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.negocio_a = crear_negocio('Catálogo A')
        self.negocio_b = crear_negocio('Catálogo B')
        self.alianza = crear_alianza(self.negocio_a, self.negocio_b)
        self.client = APIClient()
        self.client.force_authenticate(self.consumer)

    def test_catalogo_excluye_visita_y_puntos_pero_conserva_legacy(self):
        normal = crear_recompensa(self.negocio_a, costo=5, titulo='Normal')
        legacy = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            titulo='Legacy',
        )
        visita = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='visita',
            fuente=self.negocio_b,
            titulo='Visita',
        )
        con_puntos = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='puntos',
            fuente=self.negocio_b,
            costo=10,
            titulo='Puntos',
        )

        response = self.client.get(
            f'/api/v1/negocios/{self.negocio_a.pk}/catalogo/',
        )
        self.assertEqual(response.status_code, 200)
        ids = {fila['id'] for fila in response.data['recompensas']}
        self.assertIn(normal.pk, ids)
        self.assertIn(legacy.pk, ids)
        self.assertNotIn(visita.pk, ids)
        self.assertNotIn(con_puntos.pk, ids)

    def test_catalogo_filtra_alianza_que_aun_no_inicia(self):
        ahora = timezone.now()
        futura = crear_alianza(
            self.negocio_a,
            self.negocio_b,
            inicio=ahora + timedelta(days=2),
            fin=ahora + timedelta(days=30),
        )
        vencida = crear_alianza(
            self.negocio_a,
            self.negocio_b,
            inicio=ahora - timedelta(days=30),
            fin=ahora - timedelta(days=1),
        )
        visible = crear_alianza(
            self.negocio_a,
            self.negocio_b,
            inicio=ahora - timedelta(days=1),
            fin=ahora + timedelta(days=30),
        )
        for alianza, titulo in (
            (futura, 'Futura'), (vencida, 'Vencida'), (visible, 'Visible'),
        ):
            crear_recompensa_alianza(
                alianza=alianza,
                negocio=self.negocio_a,
                modalidad='legacy',
                fuente=self.negocio_b,
                titulo=titulo,
            )

        response = self.client.get(
            f'/api/v1/negocios/{self.negocio_a.pk}/catalogo/',
        )
        titulos = [fila['titulo'].split(' ')[0] for fila in response.data['recompensas']]
        self.assertIn('Visible', titulos)
        self.assertNotIn('Futura', titulos)
        self.assertNotIn('Vencida', titulos)


class AdquisicionF1Tests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.negocio_a = crear_negocio('Adquisición A')
        self.negocio_b = crear_negocio('Adquisición B')
        self.alianza = crear_alianza(self.negocio_a, self.negocio_b)
        self.client = APIClient()
        self.client.force_authenticate(self.consumer)
        puntos.otorgar_puntos(
            usuario=self.consumer,
            negocio=self.negocio_a,
            cantidad=100,
            origen='ajuste',
            referencia='saldo-a',
        )
        puntos.otorgar_puntos(
            usuario=self.consumer,
            negocio=self.negocio_b,
            cantidad=50,
            origen='ajuste',
            referencia='saldo-b',
        )

    def adquirir(self, recompensa, clave=None):
        return self.client.post('/api/v1/cupones/adquirir/', {
            'recompensa': recompensa.pk,
            'clave_idempotencia': str(clave or uuid4()),
        }, format='json')

    def test_adquisicion_rechaza_visita_y_puntos(self):
        for modalidad, costo in (('visita', 0), ('puntos', 10)):
            with self.subTest(modalidad=modalidad):
                recompensa = crear_recompensa_alianza(
                    alianza=self.alianza,
                    negocio=self.negocio_a,
                    modalidad=modalidad,
                    fuente=self.negocio_b,
                    costo=costo,
                    cantidad_disponible=1,
                )
                response = self.adquirir(recompensa)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(
                    response.data['codigo'], 'beneficio_no_adquirible',
                )
                recompensa.refresh_from_db()
                self.assertEqual(recompensa.cantidad_disponible, 1)
        self.assertFalse(models.CuponUsuario.objects.exists())
        self.assertFalse(models.MovimientoPuntos.objects.filter(
            tipo='consumido',
        ).exists())

    def test_movimiento_de_adquisicion_nueva_queda_ligado_al_cupon(self):
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            costo=10,
        )
        response = self.adquirir(recompensa)
        self.assertEqual(response.status_code, 201)
        cupon = models.CuponUsuario.objects.get()
        movimiento = models.MovimientoPuntos.objects.get(tipo='consumido')
        self.assertEqual(movimiento.cupon_id, cupon.pk)
        self.assertEqual(movimiento.referencia, f'adquisicion:{cupon.clave_idempotencia}')

    def test_flujo_legacy_no_toca_el_saldo_de_la_fuente(self):
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            costo=10,
        )
        self.assertEqual(self.adquirir(recompensa).status_code, 201)
        self.assertEqual(
            models.SaldoPuntos.objects.get(
                usuario=self.consumer, negocio=self.negocio_a,
            ).saldo_actual,
            90,
        )
        self.assertEqual(
            models.SaldoPuntos.objects.get(
                usuario=self.consumer, negocio=self.negocio_b,
            ).saldo_actual,
            50,
        )

    def test_idempotencia_legacy_se_conserva(self):
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            costo=10,
        )
        clave = uuid4()
        primera = self.adquirir(recompensa, clave)
        segunda = self.adquirir(recompensa, clave)
        self.assertEqual(primera.status_code, 201)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(
            primera.data['cupon']['uuid'], segunda.data['cupon']['uuid'],
        )
        self.assertEqual(models.CuponUsuario.objects.count(), 1)
        self.assertEqual(
            models.MovimientoPuntos.objects.filter(tipo='consumido').count(), 1,
        )

    def test_clave_usada_en_otra_recompensa_sigue_siendo_conflicto(self):
        otra = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            costo=10,
        )
        recompensa = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
            costo=10,
        )
        clave = uuid4()
        self.assertEqual(self.adquirir(recompensa, clave).status_code, 201)
        response = self.adquirir(otra, clave)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['codigo'], 'conflicto_idempotencia')
        self.assertEqual(models.CuponUsuario.objects.count(), 1)


class CanjeF1Tests(TestCase):
    def test_canje_rechaza_negocio_inactivo(self):
        consumer = crear_usuario()
        negocio = crear_negocio('Canje inactivo')
        recompensa = crear_recompensa(negocio, costo=10)
        cupon = crear_cupon(consumer, negocio, recompensa)

        negocio.status = False
        negocio.save(update_fields=['status'])

        with self.assertRaises(NegocioInactivo):
            cupones.canjear_cupon(usuario=consumer, cupon_uuid=cupon.uuid)
        self.assertFalse(models.Canje.objects.exists())
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'disponible')


class ComandoRollbackF1Tests(TestCase):
    def setUp(self):
        self.negocio_a = crear_negocio('Rollback A')
        self.negocio_b = crear_negocio('Rollback B')
        self.alianza = crear_alianza(self.negocio_a, self.negocio_b)
        self.visita = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='visita',
            fuente=self.negocio_b,
        )
        self.puntos = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='puntos',
            fuente=self.negocio_b,
            costo=10,
        )
        self.legacy = crear_recompensa_alianza(
            alianza=self.alianza,
            negocio=self.negocio_a,
            modalidad='legacy',
            fuente=self.negocio_b,
        )

    def test_dry_run_no_modifica_y_reporta_conteos(self):
        salida = StringIO()
        call_command('desactivar_beneficios_ab', '--dry-run', stdout=salida)
        texto = salida.getvalue()
        self.assertIn('total=2', texto)
        self.assertIn('activos_por_desactivar=2', texto)
        for recompensa in (self.visita, self.puntos, self.legacy):
            recompensa.refresh_from_db()
            self.assertTrue(recompensa.status)

    def test_desactiva_solo_visita_y_puntos(self):
        salida = StringIO()
        call_command('desactivar_beneficios_ab', stdout=salida)
        self.assertIn('desactivados=2', salida.getvalue())
        for recompensa in (self.visita, self.puntos):
            recompensa.refresh_from_db()
            self.assertFalse(recompensa.status)
        self.legacy.refresh_from_db()
        self.assertTrue(self.legacy.status)

        salida = StringIO()
        call_command('desactivar_beneficios_ab', stdout=salida)
        self.assertIn('desactivados=0', salida.getvalue())
        self.assertIn('ya_inactivos=2', salida.getvalue())


class FlagF1Tests(TestCase):
    def test_flag_ab_apagado_por_defecto(self):
        self.assertFalse(settings.BENEFY_ALIANZAS_AB)
