"""Pruebas de la fase F3: beneficios B (recompensa de X con puntos de Y).

Cubre aprobación, inmutabilidad económica, adquisición con saldo del negocio
fuente, catálogo, snapshot de canje, idempotencia y concurrencia (incluido el
orden de bloqueo anti-ABBA frente a una visita).
"""

import threading
from datetime import timedelta
from unittest import skipUnless
from uuid import uuid4

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.services import alianzas as alianzas_servicio
from core.services.lealtad import cupones, puntos, visitas
from core.services.lealtad.errores import (
    AlianzaVencida,
    BeneficioNoAdquirible,
    ConflictoIdempotencia,
    LimiteObtencionAlcanzado,
    NegocioInactivo,
    PuntosInsuficientes,
    RecompensaVencida,
    SinStock,
    SucursalNoAutorizada,
)
from core.tests.helpers import (
    asegurar_planes,
    crear_dinamica_puntos,
    crear_negocio,
    crear_recompensa,
    crear_sucursal,
    crear_usuario,
)


def crear_alianza(negocio1, negocio2, *, inicio=None, fin=None, status='activa'):
    ahora = timezone.now()
    return models.Alianza.objects.create(
        negocio1=negocio1,
        negocio2=negocio2,
        condicion_participacion='Beneficio cruzado con puntos.',
        status=status,
        fecha_inicio=inicio or ahora - timedelta(days=1),
        fecha_fin=fin or ahora + timedelta(days=60),
    )


def crear_beneficio_b(alianza, emisor, fuente, **extra):
    datos = {
        'titulo': f'Beneficio B {uuid4().hex[:6]}',
        'descripcion': 'Beneficio canjeable con puntos del aliado.',
        'tipo': 'gratis',
        'descuento': None,
        'costo_desbloqueo': 30,
        'terminos_condiciones': 'Válido durante la alianza.',
        'status': True,
        'negocio': emisor,
        'alianza': alianza,
        'modalidad_alianza': 'puntos',
        'negocio_fuente': fuente,
        'frecuencia_obtencion': 'unica',
        'ambito_canje': 'todas',
        'vigencia_dias': 30,
        'fecha_expiracion': None,
        'aprobacion_fuente': 'aprobada',
    }
    datos.update(extra)
    return models.Recompensa.objects.create(**datos)


def crear_beneficio_a(alianza, emisor, fuente, **extra):
    datos = {
        'titulo': f'Beneficio A {uuid4().hex[:6]}',
        'descripcion': 'Beneficio por visita de alianza.',
        'tipo': 'gratis',
        'descuento': None,
        'costo_desbloqueo': 0,
        'terminos_condiciones': 'Válido durante la alianza.',
        'status': True,
        'negocio': emisor,
        'alianza': alianza,
        'modalidad_alianza': 'visita',
        'negocio_fuente': fuente,
        'frecuencia_obtencion': 'por_visita',
        'ambito_canje': 'todas',
        'vigencia_dias': 30,
        'fecha_expiracion': None,
        'aprobacion_fuente': 'no_requerida',
    }
    datos.update(extra)
    return models.Recompensa.objects.create(**datos)


def crear_dueno(negocio, *, status=True):
    usuario = crear_usuario()
    models.UsuarioNegocio.objects.create(
        usuario=usuario,
        negocio=negocio,
        sucursal=None,
        rol_comercio='dueno',
        status=status,
    )
    return usuario


def otorgar_saldo(usuario, negocio, cantidad=100, **extra):
    return puntos.otorgar_puntos(
        usuario=usuario,
        negocio=negocio,
        cantidad=cantidad,
        origen='ajuste',
        referencia=f'saldo-{uuid4().hex[:8]}',
        **extra,
    )


def ejecutar_en_hilos(func, cantidad=2):
    barrera = threading.Barrier(cantidad)
    resultados = []
    errores = []

    def worker(indice):
        connections.close_all()
        try:
            barrera.wait(timeout=15)
            resultados.append(func(indice))
        except Exception as exc:  # noqa: BLE001 - se reporta en la aserción
            errores.append(exc)
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=worker, args=(i,)) for i in range(cantidad)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join(timeout=30)
    return resultados, errores


@override_settings(BENEFY_ALIANZAS_AB=True)
class BaseAlianzaBTests(TestCase):
    def setUp(self):
        asegurar_planes()
        self.consumer = crear_usuario()
        self.emisor = crear_negocio('Emisor B')
        self.fuente = crear_negocio('Fuente B')
        self.alianza = crear_alianza(self.fuente, self.emisor)
        self.owner_emisor = crear_dueno(self.emisor)
        self.owner_fuente = crear_dueno(self.fuente)
        self.sucursal_emisor = crear_sucursal(self.emisor, 'Emisora')
        self.sucursal_fuente = crear_sucursal(self.fuente, 'Fuente')
        self.client = APIClient()


@override_settings(BENEFY_ALIANZAS_AB=True)
class AprobacionTests(BaseAlianzaBTests):
    def datos_creacion(self, **extra):
        datos = {
            'negocio': self.emisor.pk,
            'titulo': f'Con puntos {uuid4().hex[:6]}',
            'descripcion': 'Canjeable con puntos del aliado.',
            'tipo': 'gratis',
            'costo_desbloqueo': 30,
            'terminos_condiciones': 'Válido durante la alianza.',
            'vigencia_dias': 15,
            'status': True,
            'modalidad_alianza': 'puntos',
            'negocio_fuente': self.fuente.pk,
            'frecuencia_obtencion': 'unica',
            'ambito_canje': 'todas',
        }
        datos.update(extra)
        return datos

    def crear(self, usuario=None, **extra):
        self.client.force_authenticate(usuario or self.owner_emisor)
        return self.client.post(
            f'/api/v1/alianzas/{self.alianza.pk}/recompensas/',
            self.datos_creacion(**extra),
            format='json',
        )

    def aprobar(self, recompensa_id, usuario):
        self.client.force_authenticate(usuario)
        return self.client.post(
            f'/api/v1/alianzas/recompensas/{recompensa_id}/aprobar/',
            format='json',
        )

    def rechazar(self, recompensa_id, usuario):
        self.client.force_authenticate(usuario)
        return self.client.post(
            f'/api/v1/alianzas/recompensas/{recompensa_id}/rechazar/',
            format='json',
        )

    def revocar(self, recompensa_id, usuario):
        self.client.force_authenticate(usuario)
        return self.client.post(
            f'/api/v1/alianzas/recompensas/{recompensa_id}/revocar/',
            format='json',
        )

    def test_crear_b_queda_pendiente_y_auditado(self):
        response = self.crear()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['modalidad_alianza'], 'puntos')
        self.assertEqual(response.data['negocio_fuente'], self.fuente.pk)
        self.assertEqual(response.data['costo_desbloqueo'], 30)
        self.assertEqual(response.data['aprobacion_fuente'], 'pendiente')
        self.assertIsNone(response.data['aprobado_por'])
        self.assertIsNone(response.data['fecha_aprobacion'])
        self.assertTrue(models.EventoAlianza.objects.filter(
            alianza=self.alianza, accion='recompensa',
        ).exists())

    def test_creacion_b_valida_fuente_costo_y_campana(self):
        response = self.crear(negocio_fuente=self.emisor.pk)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data['codigo'], 'negocio_fuente_invalido')

        response = self.crear(costo_desbloqueo=0)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('costo_desbloqueo', response.data)

        response = self.crear(
            campana_fin=self.alianza.fecha_fin + timedelta(days=1),
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data['codigo'], 'campana_invalida')

        response = self.crear(
            ambito_canje='seleccionadas',
            sucursales_autorizadas=[self.sucursal_fuente.pk],
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data['codigo'], 'sucursal_invalida')
        self.assertFalse(models.Recompensa.objects.filter(
            alianza=self.alianza,
        ).exists())

    def test_flag_apagado_bloquea_creacion_b(self):
        with override_settings(BENEFY_ALIANZAS_AB=False):
            response = self.crear()
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(response.data['codigo'], 'funcionalidad_no_disponible')
        self.assertFalse(models.Recompensa.objects.filter(
            alianza=self.alianza,
        ).exists())

    def test_pendiente_fuera_de_catalogo_y_no_adquirible(self):
        response = self.crear()
        recompensa = models.Recompensa.objects.get(pk=response.data['id'])
        otorgar_saldo(self.consumer, self.fuente, 100)

        self.client.force_authenticate(self.consumer)
        catalogo = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        self.assertEqual(catalogo.status_code, 200)
        self.assertNotIn(recompensa.pk, [
            fila['id'] for fila in catalogo.data['recompensas_aliadas']
        ])
        with self.assertRaises(BeneficioNoAdquirible):
            cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=recompensa.pk,
                clave_idempotencia=uuid4(),
            )
        self.assertFalse(models.CuponUsuario.objects.exists())

    def test_aprobar_habilita_catalogo_y_adquisicion(self):
        response = self.crear()
        recompensa_id = response.data['id']
        otorgar_saldo(self.consumer, self.fuente, 100)

        aprobada = self.aprobar(recompensa_id, self.owner_fuente)
        self.assertEqual(aprobada.status_code, 200, aprobada.data)
        self.assertEqual(aprobada.data['aprobacion_fuente'], 'aprobada')
        self.assertEqual(aprobada.data['aprobado_por'], self.owner_fuente.pk)
        self.assertIsNotNone(aprobada.data['fecha_aprobacion'])
        self.assertTrue(models.EventoAlianza.objects.filter(
            alianza=self.alianza, accion='beneficio_aprobado',
        ).exists())

        self.client.force_authenticate(self.consumer)
        catalogo = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        ids = [fila['id'] for fila in catalogo.data['recompensas_aliadas']]
        self.assertIn(recompensa_id, ids)

        cupon, creado = cupones.adquirir_cupon(
            usuario=self.consumer,
            recompensa_id=recompensa_id,
            clave_idempotencia=uuid4(),
        )
        self.assertTrue(creado)
        self.assertEqual(cupon.origen, 'alianza_puntos')

    def test_solo_el_dueno_activo_de_la_fuente_aprueba_rechaza_y_revoca(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        tercero = crear_usuario()
        admin = crear_usuario(rol='admin_sistema')
        dueno_inactivo = crear_dueno(self.fuente, status=False)

        for usuario in (
            self.owner_emisor, tercero, admin, dueno_inactivo,
        ):
            with self.subTest(usuario=usuario.pk, accion='aprobar'):
                response = self.aprobar(recompensa_id, usuario)
                self.assertEqual(response.status_code, 403, response.data)
                self.assertEqual(response.data['codigo'], 'sin_permiso_alianza')
        recompensa = models.Recompensa.objects.get(pk=recompensa_id)
        self.assertEqual(recompensa.aprobacion_fuente, 'pendiente')

        self.assertEqual(
            self.aprobar(recompensa_id, self.owner_fuente).status_code, 200,
        )
        for usuario in (self.owner_emisor, tercero, admin):
            with self.subTest(usuario=usuario.pk, accion='revocar'):
                response = self.revocar(recompensa_id, usuario)
                self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(
            self.revocar(recompensa_id, self.owner_fuente).status_code, 200,
        )

        otra = self.crear()
        for usuario in (self.owner_emisor, tercero):
            with self.subTest(usuario=usuario.pk, accion='rechazar'):
                response = self.rechazar(otra.data['id'], usuario)
                self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(
            self.rechazar(otra.data['id'], self.owner_fuente).status_code, 200,
        )

    def test_rechazar_bloquea_adquisicion_y_catalogo(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        otorgar_saldo(self.consumer, self.fuente, 100)
        response = self.rechazar(recompensa_id, self.owner_fuente)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['aprobacion_fuente'], 'rechazada')
        self.assertTrue(models.EventoAlianza.objects.filter(
            alianza=self.alianza, accion='beneficio_rechazado',
        ).exists())

        self.client.force_authenticate(self.consumer)
        catalogo = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        self.assertNotIn(recompensa_id, [
            fila['id'] for fila in catalogo.data['recompensas_aliadas']
        ])
        with self.assertRaises(BeneficioNoAdquirible):
            cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=recompensa_id,
                clave_idempotencia=uuid4(),
            )

    def test_revocar_bloquea_nuevas_adquisiciones_y_conserva_cupones(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        self.assertEqual(
            self.aprobar(recompensa_id, self.owner_fuente).status_code, 200,
        )
        otorgar_saldo(self.consumer, self.fuente, 100)
        cupon, _ = cupones.adquirir_cupon(
            usuario=self.consumer,
            recompensa_id=recompensa_id,
            clave_idempotencia=uuid4(),
        )

        revocada = self.revocar(recompensa_id, self.owner_fuente)
        self.assertEqual(revocada.status_code, 200, revocada.data)
        self.assertEqual(revocada.data['aprobacion_fuente'], 'revocada')
        self.assertTrue(models.EventoAlianza.objects.filter(
            alianza=self.alianza, accion='beneficio_revocado',
        ).exists())

        with self.assertRaises(BeneficioNoAdquirible):
            cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=recompensa_id,
                clave_idempotencia=uuid4(),
            )
        canje, _ = cupones.canjear_cupon(
            usuario=self.consumer, cupon_uuid=cupon.uuid,
        )
        self.assertIsNotNone(canje.pk)
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'canjeado')

    def test_estados_invalidos_de_aprobacion(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        self.assertEqual(
            self.revocar(recompensa_id, self.owner_fuente).status_code, 409,
        )
        self.assertEqual(
            self.aprobar(recompensa_id, self.owner_fuente).status_code, 200,
        )
        self.assertEqual(
            self.aprobar(recompensa_id, self.owner_fuente).status_code, 409,
        )
        self.assertEqual(
            self.rechazar(recompensa_id, self.owner_fuente).status_code, 409,
        )


@override_settings(BENEFY_ALIANZAS_AB=True)
class InmutabilidadTests(BaseAlianzaBTests):
    def crear_aprobada(self):
        self.client.force_authenticate(self.owner_emisor)
        response = self.client.post(
            f'/api/v1/alianzas/{self.alianza.pk}/recompensas/',
            {
                'negocio': self.emisor.pk,
                'titulo': f'Inmutable {uuid4().hex[:6]}',
                'descripcion': 'Beneficio B.',
                'tipo': 'gratis',
                'costo_desbloqueo': 30,
                'terminos_condiciones': 'Válido.',
                'vigencia_dias': 15,
                'status': True,
                'modalidad_alianza': 'puntos',
                'negocio_fuente': self.fuente.pk,
                'frecuencia_obtencion': 'unica',
                'ambito_canje': 'todas',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        recompensa_id = response.data['id']
        self.client.force_authenticate(self.owner_fuente)
        aprobada = self.client.post(
            f'/api/v1/alianzas/recompensas/{recompensa_id}/aprobar/',
            format='json',
        )
        self.assertEqual(aprobada.status_code, 200, aprobada.data)
        return recompensa_id

    def patch(self, recompensa_id, datos, usuario=None):
        self.client.force_authenticate(usuario or self.owner_emisor)
        return self.client.patch(
            f'/api/v1/recompensa/actualizar/{recompensa_id}/',
            datos,
            format='json',
        )

    def test_tras_aprobar_los_campos_economicos_son_inmutables(self):
        recompensa_id = self.crear_aprobada()
        ahora = timezone.now()
        casos = (
            ('costo_desbloqueo', 50),
            ('tipo', 'gratis'),
            ('descuento', None),
            ('terminos_condiciones', 'Términos nuevos.'),
            ('frecuencia_obtencion', 'semanal'),
            ('maximo_por_cliente', 1),
            ('campana_inicio', ahora + timedelta(days=1)),
            ('campana_fin', ahora + timedelta(days=2)),
            ('ambito_canje', 'seleccionadas'),
            ('sucursales_autorizadas', [self.sucursal_emisor.pk]),
            ('negocio_fuente', self.fuente.pk),
            ('modalidad_alianza', 'visita'),
            ('negocio', self.fuente.pk),
            ('alianza', self.alianza.pk),
        )
        for campo, valor in casos:
            with self.subTest(campo=campo):
                response = self.patch(recompensa_id, {campo: valor})
                self.assertEqual(response.status_code, 400, response.data)
                self.assertEqual(response.data['codigo'], 'campo_inmutable')
        cambio_valido = self.patch(
            recompensa_id, {'tipo': 'descuento_fijo', 'descuento': 10},
        )
        self.assertEqual(cambio_valido.status_code, 400, cambio_valido.data)
        self.assertEqual(cambio_valido.data['codigo'], 'campo_inmutable')
        recompensa = models.Recompensa.objects.get(pk=recompensa_id)
        self.assertEqual(recompensa.costo_desbloqueo, 30)
        self.assertEqual(recompensa.tipo, 'gratis')
        self.assertEqual(recompensa.terminos_condiciones, 'Válido.')
        self.assertEqual(recompensa.frecuencia_obtencion, 'unica')
        self.assertEqual(recompensa.aprobacion_fuente, 'aprobada')

    def test_titulo_y_descripcion_siguen_editables_tras_aprobar(self):
        recompensa_id = self.crear_aprobada()
        response = self.patch(
            recompensa_id,
            {'titulo': 'Nuevo título', 'descripcion': 'Nueva descripción'},
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['titulo'], 'Nuevo título')
        self.assertEqual(response.data['descripcion'], 'Nueva descripción')
        self.assertEqual(response.data['aprobacion_fuente'], 'aprobada')

    def test_economia_editable_antes_de_aprobar(self):
        self.client.force_authenticate(self.owner_emisor)
        creada = self.client.post(
            f'/api/v1/alianzas/{self.alianza.pk}/recompensas/',
            {
                'negocio': self.emisor.pk,
                'titulo': 'Borrador B',
                'descripcion': 'Borrador.',
                'tipo': 'gratis',
                'costo_desbloqueo': 30,
                'terminos_condiciones': 'Válido.',
                'vigencia_dias': 15,
                'status': True,
                'modalidad_alianza': 'puntos',
                'negocio_fuente': self.fuente.pk,
                'frecuencia_obtencion': 'unica',
                'ambito_canje': 'todas',
            },
            format='json',
        )
        self.assertEqual(creada.status_code, 201, creada.data)
        response = self.patch(creada.data['id'], {
            'costo_desbloqueo': 45,
            'tipo': 'descuento',
            'descuento': 20,
        })
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['costo_desbloqueo'], 45)
        self.assertEqual(response.data['tipo'], 'descuento')
        self.assertEqual(response.data['aprobacion_fuente'], 'pendiente')

    def test_editar_rechazada_o_revocada_vuelve_a_pendiente(self):
        for estado in ('rechazada', 'revocada'):
            with self.subTest(estado=estado):
                self.client.force_authenticate(self.owner_emisor)
                creada = self.client.post(
                    f'/api/v1/alianzas/{self.alianza.pk}/recompensas/',
                    {
                        'negocio': self.emisor.pk,
                        'titulo': f'Borrador {estado}',
                        'descripcion': 'Borrador.',
                        'tipo': 'gratis',
                        'costo_desbloqueo': 30,
                        'terminos_condiciones': 'Válido.',
                        'vigencia_dias': 15,
                        'status': True,
                        'modalidad_alianza': 'puntos',
                        'negocio_fuente': self.fuente.pk,
                        'frecuencia_obtencion': 'unica',
                        'ambito_canje': 'todas',
                    },
                    format='json',
                )
                recompensa_id = creada.data['id']
                self.client.force_authenticate(self.owner_fuente)
                if estado == 'rechazada':
                    accion = self.client.post(
                        f'/api/v1/alianzas/recompensas/{recompensa_id}/rechazar/',
                        format='json',
                    )
                else:
                    self.client.post(
                        f'/api/v1/alianzas/recompensas/{recompensa_id}/aprobar/',
                        format='json',
                    )
                    accion = self.client.post(
                        f'/api/v1/alianzas/recompensas/{recompensa_id}/revocar/',
                        format='json',
                    )
                self.assertEqual(accion.status_code, 200, accion.data)
                response = self.patch(
                    recompensa_id, {'titulo': 'Borrador corregido'},
                )
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data['aprobacion_fuente'], 'pendiente')
                self.assertIsNone(response.data['aprobado_por'])
                self.assertIsNone(response.data['fecha_aprobacion'])

    def test_flag_apagado_permite_desactivar_pero_no_reactivar(self):
        recompensa_id = self.crear_aprobada()
        with override_settings(BENEFY_ALIANZAS_AB=False):
            desactivada = self.patch(recompensa_id, {'status': False})
            self.assertEqual(desactivada.status_code, 200, desactivada.data)
            self.assertFalse(desactivada.data['status'])
            reactivacion = self.patch(recompensa_id, {'status': True})
            self.assertEqual(reactivacion.status_code, 403)
            self.assertEqual(
                reactivacion.data['codigo'], 'funcionalidad_no_disponible',
            )
            mixta = self.patch(
                recompensa_id, {'status': False, 'titulo': 'Cambio mixto'},
            )
            self.assertEqual(mixta.status_code, 403)


@override_settings(BENEFY_ALIANZAS_AB=True)
class AdquisicionTests(BaseAlianzaBTests):
    def setUp(self):
        super().setUp()
        self.beneficio = crear_beneficio_b(self.alianza, self.emisor, self.fuente)
        self.beneficio.cantidad_disponible = 2
        self.beneficio.save(update_fields=['cantidad_disponible'])

    def adquirir(self, clave=None, usuario=None):
        return cupones.adquirir_cupon(
            usuario=usuario or self.consumer,
            recompensa_id=self.beneficio.pk,
            clave_idempotencia=clave or uuid4(),
        )

    def test_descuenta_solo_el_saldo_de_la_fuente_y_traza_el_cupon(self):
        otorgar_saldo(self.consumer, self.fuente, 100)

        with self.captureOnCommitCallbacks(execute=True):
            cupon, creado = self.adquirir()

        self.assertTrue(creado)
        self.assertEqual(cupon.origen, 'alianza_puntos')
        self.assertEqual(cupon.negocio_id, self.emisor.pk)
        self.assertEqual(cupon.negocio_puntos_origen_id, self.fuente.pk)
        self.assertIsNone(cupon.visita_origen_id)
        self.assertEqual(cupon.costo_pagado, 30)
        self.assertEqual(cupon.canje_snapshot, {'ambito': 'todas'})
        self.assertEqual(cupon.titulo_beneficio, self.beneficio.titulo)

        saldo_fuente = models.SaldoPuntos.objects.get(
            usuario=self.consumer, negocio=self.fuente,
        )
        self.assertEqual(saldo_fuente.saldo_actual, 70)
        self.assertEqual(
            sum(models.LotePuntos.objects.filter(
                usuario=self.consumer, negocio=self.fuente,
            ).values_list('cantidad_disponible', flat=True)),
            70,
        )
        self.assertFalse(models.SaldoPuntos.objects.filter(
            usuario=self.consumer, negocio=self.emisor,
        ).exists())
        self.assertFalse(models.LotePuntos.objects.filter(
            usuario=self.consumer, negocio=self.emisor,
        ).exists())
        self.assertFalse(models.MovimientoPuntos.objects.filter(
            usuario=self.consumer, negocio=self.emisor,
        ).exists())

        movimiento = models.MovimientoPuntos.objects.get(
            usuario=self.consumer, negocio=self.fuente, tipo='consumido',
        )
        self.assertEqual(movimiento.cantidad, -30)
        self.assertEqual(movimiento.cupon_id, cupon.pk)
        self.assertEqual(movimiento.referencia, f'adquisicion:{cupon.clave_idempotencia}')

        self.beneficio.refresh_from_db()
        self.assertEqual(self.beneficio.cantidad_disponible, 1)

        notificacion = models.Notificacion.objects.get(tipo='cupon')
        self.assertIn(self.beneficio.titulo, notificacion.cuerpo)
        self.assertIn(self.emisor.nombre, notificacion.cuerpo)
        self.assertIn(self.fuente.nombre, notificacion.cuerpo)

    def test_saldo_insuficiente_no_deja_estado_parcial(self):
        otorgar_saldo(self.consumer, self.fuente, 10)
        with self.assertRaises(PuntosInsuficientes):
            self.adquirir()
        self.assertFalse(models.CuponUsuario.objects.exists())
        self.assertEqual(models.MovimientoPuntos.objects.count(), 1)
        self.beneficio.refresh_from_db()
        self.assertEqual(self.beneficio.cantidad_disponible, 2)
        saldo = models.SaldoPuntos.objects.get(
            usuario=self.consumer, negocio=self.fuente,
        )
        self.assertEqual(saldo.saldo_actual, 10)

    def test_idempotencia_misma_clave_un_cupon_y_un_cobro(self):
        otorgar_saldo(self.consumer, self.fuente, 100)
        clave = uuid4()
        primero, creado_primero = self.adquirir(clave=clave)
        segundo, creado_segundo = self.adquirir(clave=clave)
        self.assertTrue(creado_primero)
        self.assertFalse(creado_segundo)
        self.assertEqual(primero.pk, segundo.pk)
        self.assertEqual(models.CuponUsuario.objects.count(), 1)
        self.assertEqual(
            models.MovimientoPuntos.objects.filter(
                usuario=self.consumer, negocio=self.fuente, tipo='consumido',
            ).count(),
            1,
        )
        saldo = models.SaldoPuntos.objects.get(
            usuario=self.consumer, negocio=self.fuente,
        )
        self.assertEqual(saldo.saldo_actual, 70)
        self.beneficio.refresh_from_db()
        self.assertEqual(self.beneficio.cantidad_disponible, 1)

    def test_clave_reutilizada_en_otra_recompensa_conflicta(self):
        otro = crear_beneficio_b(self.alianza, self.emisor, self.fuente)
        otorgar_saldo(self.consumer, self.fuente, 100)
        clave = uuid4()
        self.adquirir(clave=clave)
        with self.assertRaises(ConflictoIdempotencia):
            cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=otro.pk,
                clave_idempotencia=clave,
            )
        self.assertEqual(models.CuponUsuario.objects.count(), 1)

    def test_fifo_consume_primero_los_puntos_mas_proximos_a_vencer(self):
        ahora = timezone.now()
        models.Recompensa.objects.filter(pk=self.beneficio.pk).update(
            costo_desbloqueo=50,
        )
        primer_lote = otorgar_saldo(
            self.consumer,
            self.fuente,
            cantidad=40,
            fecha_expiracion=ahora + timedelta(days=1),
        )
        segundo_lote = otorgar_saldo(
            self.consumer,
            self.fuente,
            cantidad=60,
            fecha_expiracion=ahora + timedelta(days=30),
        )
        self.adquirir()
        primer_lote.refresh_from_db()
        segundo_lote.refresh_from_db()
        self.assertEqual(primer_lote.cantidad_disponible, 0)
        self.assertEqual(segundo_lote.cantidad_disponible, 50)

    def test_limite_unico_y_maximo_por_cliente_bloquean(self):
        otorgar_saldo(self.consumer, self.fuente, 100)
        self.adquirir()
        with self.assertRaises(LimiteObtencionAlcanzado):
            self.adquirir()

        otro = crear_beneficio_b(
            self.alianza,
            self.emisor,
            self.fuente,
            frecuencia_obtencion='por_visita',
            maximo_por_cliente=1,
        )
        cupones.adquirir_cupon(
            usuario=self.consumer,
            recompensa_id=otro.pk,
            clave_idempotencia=uuid4(),
        )
        with self.assertRaises(LimiteObtencionAlcanzado):
            cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=otro.pk,
                clave_idempotencia=uuid4(),
            )

    def test_flag_apagado_bloquea_adquisicion(self):
        otorgar_saldo(self.consumer, self.fuente, 100)
        with override_settings(BENEFY_ALIANZAS_AB=False):
            with self.assertRaises(BeneficioNoAdquirible):
                self.adquirir()
        self.assertFalse(models.CuponUsuario.objects.exists())

    def test_aprobacion_no_vigente_bloquea_adquisicion(self):
        otorgar_saldo(self.consumer, self.fuente, 100)
        for estado in ('pendiente', 'rechazada', 'revocada'):
            with self.subTest(estado=estado):
                models.Recompensa.objects.filter(pk=self.beneficio.pk).update(
                    aprobacion_fuente=estado,
                )
                with self.assertRaises(BeneficioNoAdquirible):
                    self.adquirir()
        self.assertFalse(models.CuponUsuario.objects.exists())

    def test_alianza_campana_y_expiracion_se_revalidan_al_adquirir(self):
        otorgar_saldo(self.consumer, self.fuente, 100)
        ahora = timezone.now()

        self.alianza.status = 'finalizada'
        self.alianza.save(update_fields=['status'])
        with self.assertRaises(AlianzaVencida):
            self.adquirir()
        self.alianza.status = 'activa'
        self.alianza.save(update_fields=['status'])

        models.Recompensa.objects.filter(pk=self.beneficio.pk).update(
            campana_inicio=ahora + timedelta(days=1),
        )
        with self.assertRaises(RecompensaVencida):
            self.adquirir()
        models.Recompensa.objects.filter(pk=self.beneficio.pk).update(
            campana_inicio=None,
            campana_fin=ahora - timedelta(days=1),
        )
        with self.assertRaises(RecompensaVencida):
            self.adquirir()
        models.Recompensa.objects.filter(pk=self.beneficio.pk).update(
            campana_fin=None,
            vigencia_dias=None,
            fecha_expiracion=ahora - timedelta(days=1),
        )
        with self.assertRaises(RecompensaVencida):
            self.adquirir()
        self.assertFalse(models.CuponUsuario.objects.exists())

    def test_emisor_inactivo_bloquea_adquisicion(self):
        otorgar_saldo(self.consumer, self.fuente, 100)
        self.emisor.status = False
        self.emisor.save(update_fields=['status'])
        with self.assertRaises(NegocioInactivo):
            self.adquirir()

    def test_saldo_restante_de_la_api_usa_la_fuente_en_b(self):
        otorgar_saldo(self.consumer, self.fuente, 100)
        self.client.force_authenticate(self.consumer)
        response = self.client.post('/api/v1/cupones/adquirir/', {
            'recompensa': self.beneficio.pk,
            'clave_idempotencia': str(uuid4()),
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['saldo_restante'], 70)
        self.assertEqual(
            response.data['cupon']['negocio_puntos_origen'],
            {'id': self.fuente.pk, 'nombre': self.fuente.nombre},
        )

    def test_saldo_restante_legacy_conserva_el_emisor(self):
        normal = crear_recompensa(self.emisor, costo=10)
        otorgar_saldo(self.consumer, self.emisor, 50)
        self.client.force_authenticate(self.consumer)
        response = self.client.post('/api/v1/cupones/adquirir/', {
            'recompensa': normal.pk,
            'clave_idempotencia': str(uuid4()),
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['saldo_restante'], 40)


@override_settings(BENEFY_ALIANZAS_AB=True)
class CatalogoTests(BaseAlianzaBTests):
    def test_catalogo_expone_solo_beneficios_aprobados_y_vigentes(self):
        aprobado = crear_beneficio_b(self.alianza, self.emisor, self.fuente)
        ahora = timezone.now()
        crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
            aprobacion_fuente='pendiente',
        )
        crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
            aprobacion_fuente='rechazada',
        )
        crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
            aprobacion_fuente='revocada',
        )
        crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
            campana_inicio=ahora + timedelta(days=1),
        )
        crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
            cantidad_disponible=0,
        )
        crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
            vigencia_dias=None,
            fecha_expiracion=ahora - timedelta(days=1),
        )
        crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
            status=False,
        )
        self.client.force_authenticate(self.consumer)
        response = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        self.assertEqual(response.status_code, 200)
        filas = response.data['recompensas_aliadas']
        self.assertEqual([fila['id'] for fila in filas], [aprobado.pk])
        fila = filas[0]
        self.assertEqual(fila['modalidad'], 'puntos')
        self.assertEqual(fila['emisor'], {
            'id': self.emisor.pk,
            'nombre': self.emisor.nombre,
            'logo_url': self.emisor.logo_url,
        })
        self.assertEqual(fila['negocio_canje'], {
            'id': self.emisor.pk, 'nombre': self.emisor.nombre,
        })
        self.assertEqual(fila['negocio_puntos'], {
            'id': self.fuente.pk, 'nombre': self.fuente.nombre,
        })
        self.assertEqual(fila['costo_desbloqueo'], 30)
        self.assertEqual(fila['frecuencia'], 'unica')
        self.assertEqual(fila['frecuencia_texto'], 'Una vez por cliente')
        self.assertNotIn(aprobado.pk, [
            item['id'] for item in response.data['recompensas']
        ])

    def test_catalogo_incluye_a_y_b_sin_mezclar_su_contrato(self):
        beneficio_a = crear_beneficio_a(self.alianza, self.emisor, self.fuente)
        beneficio_b = crear_beneficio_b(self.alianza, self.emisor, self.fuente)
        self.client.force_authenticate(self.consumer)
        response = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        por_id = {fila['id']: fila for fila in response.data['recompensas_aliadas']}
        self.assertIsNone(por_id[beneficio_a.pk]['negocio_puntos'])
        self.assertEqual(por_id[beneficio_a.pk]['modalidad'], 'visita')
        self.assertEqual(
            por_id[beneficio_b.pk]['negocio_puntos'],
            {'id': self.fuente.pk, 'nombre': self.fuente.nombre},
        )
        self.assertEqual(
            por_id[beneficio_b.pk]['costo_desbloqueo'], 30,
        )


@override_settings(BENEFY_ALIANZAS_AB=True)
class CanjeTests(BaseAlianzaBTests):
    def test_snapshot_seleccionadas_limita_el_canje_al_emisor(self):
        sucursal_autorizada = crear_sucursal(self.emisor, 'Autorizada')
        sucursal_extra = crear_sucursal(self.emisor, 'Extra')
        beneficio = crear_beneficio_b(
            self.alianza,
            self.emisor,
            self.fuente,
            ambito_canje='seleccionadas',
        )
        beneficio.sucursales_autorizadas.set([sucursal_autorizada])
        otorgar_saldo(self.consumer, self.fuente, 100)
        cupon, _ = cupones.adquirir_cupon(
            usuario=self.consumer,
            recompensa_id=beneficio.pk,
            clave_idempotencia=uuid4(),
        )
        self.assertEqual(cupon.canje_snapshot, {
            'ambito': 'seleccionadas',
            'sucursales': [{
                'id': sucursal_autorizada.pk,
                'nombre': sucursal_autorizada.nombre,
            }],
        })

        with self.assertRaises(SucursalNoAutorizada):
            cupones.canjear_cupon(
                usuario=self.consumer,
                cupon_uuid=cupon.uuid,
                sucursal_id=sucursal_extra.pk,
            )
        with self.assertRaises(SucursalNoAutorizada):
            cupones.canjear_cupon(
                usuario=self.consumer,
                cupon_uuid=cupon.uuid,
                sucursal_id=self.sucursal_fuente.pk,
            )
        canje, _ = cupones.canjear_cupon(
            usuario=self.consumer,
            cupon_uuid=cupon.uuid,
            sucursal_id=sucursal_autorizada.pk,
        )
        self.assertEqual(canje.negocio_id, self.emisor.pk)
        self.assertEqual(canje.sucursal_id, sucursal_autorizada.pk)

    def test_cupon_sobrevive_a_revocacion_y_finalizacion(self):
        beneficio = crear_beneficio_b(self.alianza, self.emisor, self.fuente)
        otorgar_saldo(self.consumer, self.fuente, 100)
        cupon, _ = cupones.adquirir_cupon(
            usuario=self.consumer,
            recompensa_id=beneficio.pk,
            clave_idempotencia=uuid4(),
        )
        alianzas_servicio.revocar_recompensa_alianza(
            usuario=self.owner_fuente,
            recompensa_id=beneficio.pk,
        )
        canje, _ = cupones.canjear_cupon(
            usuario=self.consumer, cupon_uuid=cupon.uuid,
        )
        self.assertEqual(canje.negocio_id, self.emisor.pk)

        beneficio_dos = crear_beneficio_b(
            self.alianza, self.emisor, self.fuente,
        )
        cupon_dos, _ = cupones.adquirir_cupon(
            usuario=self.consumer,
            recompensa_id=beneficio_dos.pk,
            clave_idempotencia=uuid4(),
        )
        alianzas_servicio.finalizar_alianza(
            usuario=self.owner_emisor, alianza_id=self.alianza.pk,
        )
        canje_dos, _ = cupones.canjear_cupon(
            usuario=self.consumer, cupon_uuid=cupon_dos.uuid,
        )
        self.assertEqual(canje_dos.negocio_id, self.emisor.pk)


@skipUnless(connection.vendor == 'postgresql', 'Requiere PostgreSQL.')
@override_settings(BENEFY_ALIANZAS_AB=True)
class ConcurrenciaBTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.consumer = crear_usuario()
        self.emisor = crear_negocio('Emisor concurrente B')
        self.fuente = crear_negocio('Fuente concurrente B')
        self.alianza = crear_alianza(self.fuente, self.emisor)
        self.owner_fuente = crear_dueno(self.fuente)

    def test_doble_gasto_concurrente_solo_cobra_una_vez(self):
        beneficio = crear_beneficio_b(
            self.alianza,
            self.emisor,
            self.fuente,
            costo_desbloqueo=40,
            frecuencia_obtencion='por_visita',
        )
        otorgar_saldo(self.consumer, self.fuente, 50)

        def adquirir(_):
            return cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=beneficio.pk,
                clave_idempotencia=uuid4(),
            )

        resultados, errores = ejecutar_en_hilos(adquirir)
        self.assertEqual(len(resultados), 1)
        self.assertEqual(len(errores), 1)
        self.assertIsInstance(errores[0], PuntosInsuficientes)
        self.assertEqual(models.CuponUsuario.objects.count(), 1)
        saldo = models.SaldoPuntos.objects.get(
            usuario=self.consumer, negocio=self.fuente,
        )
        self.assertEqual(saldo.saldo_actual, 10)
        self.assertEqual(models.MovimientoPuntos.objects.filter(
            tipo='consumido',
        ).count(), 1)

    def test_stock_uno_concurrente_solo_emite_un_cupon(self):
        beneficio = crear_beneficio_b(
            self.alianza,
            self.emisor,
            self.fuente,
            cantidad_disponible=1,
        )
        otorgar_saldo(self.consumer, self.fuente, 100)

        def adquirir(_):
            return cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=beneficio.pk,
                clave_idempotencia=uuid4(),
            )

        resultados, errores = ejecutar_en_hilos(adquirir)
        self.assertEqual(len(resultados), 1)
        self.assertEqual(len(errores), 1)
        self.assertIsInstance(errores[0], SinStock)
        self.assertEqual(models.CuponUsuario.objects.count(), 1)
        beneficio.refresh_from_db()
        self.assertEqual(beneficio.cantidad_disponible, 0)

    def test_revocacion_y_adquisicion_concurrentes_se_serializan(self):
        beneficio = crear_beneficio_b(self.alianza, self.emisor, self.fuente)
        otorgar_saldo(self.consumer, self.fuente, 100)

        def adquirir(_):
            return cupones.adquirir_cupon(
                usuario=self.consumer,
                recompensa_id=beneficio.pk,
                clave_idempotencia=uuid4(),
            )

        def revocar(_):
            return alianzas_servicio.revocar_recompensa_alianza(
                usuario=self.owner_fuente,
                recompensa_id=beneficio.pk,
            )

        barrera = threading.Barrier(2)
        resultados = []
        errores = []

        def worker(func):
            connections.close_all()
            try:
                barrera.wait(timeout=15)
                resultados.append(func(None))
            except Exception as exc:  # noqa: BLE001 - se valida el tipo
                errores.append(exc)
            finally:
                connections.close_all()

        hilos = [
            threading.Thread(target=worker, args=(adquirir,)),
            threading.Thread(target=worker, args=(revocar,)),
        ]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=30)

        # La revocación siempre gana o pierde limpiamente; la adquisición
        # puede completar antes o quedar bloqueada por la revocación.
        for error in errores:
            self.assertIsInstance(error, BeneficioNoAdquirible)
        beneficio.refresh_from_db()
        self.assertEqual(beneficio.aprobacion_fuente, 'revocada')
        cupones_emitidos = models.CuponUsuario.objects.count()
        self.assertIn(cupones_emitidos, (0, 1))
        saldo = models.SaldoPuntos.objects.filter(
            usuario=self.consumer, negocio=self.fuente,
        ).first()
        movimientos = models.MovimientoPuntos.objects.filter(
            usuario=self.consumer, negocio=self.fuente, tipo='consumido',
        )
        if cupones_emitidos == 0:
            self.assertEqual(saldo.saldo_actual if saldo else 0, 100)
            self.assertEqual(movimientos.count(), 0)
        else:
            self.assertEqual(saldo.saldo_actual, 70)
            self.assertEqual(movimientos.count(), 1)
            self.assertEqual(movimientos.get().cupon_id, models.CuponUsuario.objects.get().pk)

    def test_visita_en_la_fuente_y_adquisicion_b_no_interbloquean(self):
        crear_dinamica_puntos(self.fuente, puntos=5)
        crear_beneficio_a(self.alianza, self.emisor, self.fuente)
        beneficio_b = crear_beneficio_b(
            self.alianza, self.emisor, self.fuente, costo_desbloqueo=10,
        )
        otorgar_saldo(self.consumer, self.fuente, 100)

        barrera = threading.Barrier(2)
        resultados = []
        errores = []

        def worker(func):
            connections.close_all()
            try:
                barrera.wait(timeout=15)
                resultados.append(func())
            except Exception as exc:  # noqa: BLE001 - se reporta
                errores.append(exc)
            finally:
                connections.close_all()

        hilos = [
            threading.Thread(
                target=worker,
                args=(lambda: visitas.registrar_visita(
                    usuario=self.consumer,
                    qr_uuid=self.fuente.qr_uuid,
                ),),
            ),
            threading.Thread(
                target=worker,
                args=(lambda: cupones.adquirir_cupon(
                    usuario=self.consumer,
                    recompensa_id=beneficio_b.pk,
                    clave_idempotencia=uuid4(),
                ),),
            ),
        ]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=30)

        self.assertEqual(errores, [])
        self.assertEqual(len(resultados), 2)
        self.assertEqual(
            models.CuponUsuario.objects.filter(origen='alianza_visita').count(),
            1,
        )
        self.assertEqual(
            models.CuponUsuario.objects.filter(origen='alianza_puntos').count(),
            1,
        )
        saldo = models.SaldoPuntos.objects.get(
            usuario=self.consumer, negocio=self.fuente,
        )
        # 100 iniciales + 5 de la visita - 10 del beneficio B.
        self.assertEqual(saldo.saldo_actual, 95)
        self.assertFalse(models.SaldoPuntos.objects.filter(
            usuario=self.consumer, negocio=self.emisor,
        ).exists())
