"""Pruebas de la fase F2: beneficios A (cupón automático por visita).

Cubre elegibilidad, frecuencias con zona horaria, fan-out, concurrencia,
snapshots de canje, catálogo, CRUD de beneficios y contrato de cupones.
"""

import threading
from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.serializers_lealtad import RecompensaAliadaSerializer
from core.services.lealtad import alianzas as alianzas_lealtad
from core.services.lealtad import cupones, visitas
from core.services.lealtad.errores import (
    NegocioInactivo,
    SucursalInactiva,
    SucursalNoAutorizada,
    SucursalRequerida,
    SucursalesNoDisponibles,
)
from core.tests.helpers import (
    asegurar_planes,
    crear_cupon,
    crear_dinamica_puntos,
    crear_negocio,
    crear_recompensa,
    crear_sucursal,
    crear_tarjeta,
    crear_usuario,
)
from core.utils.tiempo import fecha_negocio, rango_utc_negocio


def crear_alianza(negocio1, negocio2, *, inicio=None, fin=None, status='activa'):
    ahora = timezone.now()
    return models.Alianza.objects.create(
        negocio1=negocio1,
        negocio2=negocio2,
        condicion_participacion='Beneficio cruzado de prueba.',
        status=status,
        fecha_inicio=inicio or ahora - timedelta(days=1),
        fecha_fin=fin or ahora + timedelta(days=60),
    )


def crear_beneficio(alianza, emisor, fuente, **extra):
    datos = {
        'titulo': f'Beneficio {uuid4().hex[:6]}',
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


def crear_visita(usuario, negocio, *, cuando=None, fecha=None, sucursal=None):
    cuando = cuando or timezone.now()
    return models.RegistroActividad.objects.create(
        usuario=usuario,
        negocio=negocio,
        sucursal=sucursal,
        metodo_validacion='qr',
        tipo='visita',
        fecha_negocio=fecha or fecha_negocio(negocio, cuando),
        es_valida=True,
    )


def crear_dueno(negocio):
    usuario = crear_usuario()
    models.UsuarioNegocio.objects.create(
        usuario=usuario,
        negocio=negocio,
        sucursal=None,
        rol_comercio='dueno',
    )
    return usuario


def fijar_emision(cupon, cuando):
    models.CuponUsuario.objects.filter(pk=cupon.pk).update(
        fecha_emision=cuando,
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
class BaseAlianzaATests(TestCase):
    def setUp(self):
        self.consumer = crear_usuario()
        self.emisor = crear_negocio('Emisor A', zona_horaria='America/Tijuana')
        self.fuente = crear_negocio('Fuente A', zona_horaria='America/Tijuana')
        self.alianza = crear_alianza(
            self.fuente,
            self.emisor,
            inicio=datetime(2020, 1, 1, tzinfo=dt_timezone.utc),
            fin=datetime(2030, 1, 1, tzinfo=dt_timezone.utc),
        )

    def emitir(self, beneficio, *, usuario=None, cuando=None, fecha=None):
        visita = crear_visita(
            usuario or self.consumer,
            self.fuente,
            cuando=cuando,
            fecha=fecha,
        )
        return alianzas_lealtad.emitir_beneficios_alianza(
            usuario=usuario or self.consumer,
            visita=visita,
            ahora=cuando or timezone.now(),
        )


class ElegibilidadTests(BaseAlianzaATests):
    def test_emite_cupon_con_snapshot_y_trazabilidad(self):
        sucursal = crear_sucursal(self.emisor)
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        beneficio.ambito_canje = 'seleccionadas'
        beneficio.cantidad_disponible = 3
        beneficio.save(update_fields=['ambito_canje', 'cantidad_disponible'])
        beneficio.sucursales_autorizadas.set([sucursal])
        ahora = timezone.now()

        emitidos = self.emitir(beneficio, cuando=ahora)

        self.assertEqual(len(emitidos), 1)
        cupon = emitidos[0]
        self.assertEqual(cupon.origen, 'alianza_visita')
        self.assertEqual(cupon.status, 'disponible')
        self.assertEqual(cupon.negocio_id, self.emisor.pk)
        self.assertIsNone(cupon.negocio_puntos_origen_id)
        self.assertEqual(cupon.costo_pagado, 0)
        self.assertIsNotNone(cupon.visita_origen_id)
        self.assertEqual(cupon.canje_snapshot, {
            'ambito': 'seleccionadas',
            'sucursales': [{'id': sucursal.pk, 'nombre': sucursal.nombre}],
        })
        self.assertEqual(cupon.titulo_beneficio, beneficio.titulo)
        self.assertEqual(cupon.descripcion_beneficio, beneficio.descripcion)
        self.assertEqual(cupon.tipo_beneficio, beneficio.tipo)
        self.assertEqual(cupon.condiciones_beneficio, beneficio.terminos_condiciones)
        self.assertLessEqual(cupon.fecha_expiracion, self.alianza.fecha_fin)
        beneficio.refresh_from_db()
        self.assertEqual(beneficio.cantidad_disponible, 2)

    def test_no_emite_para_alianza_pendiente_finalizada_o_rechazada(self):
        ahora = timezone.now()
        casos = (
            ('pendiente', ahora - timedelta(days=1), ahora + timedelta(days=30)),
            ('finalizada', ahora - timedelta(days=1), ahora + timedelta(days=30)),
            ('rechazada', ahora - timedelta(days=1), ahora + timedelta(days=30)),
        )
        for indice, (status, inicio, fin) in enumerate(casos):
            with self.subTest(status=status):
                emisor = crear_negocio(f'Emisor {status}')
                fuente = crear_negocio(f'Fuente {status}')
                alianza = crear_alianza(
                    fuente, emisor, status=status, inicio=inicio, fin=fin,
                )
                beneficio = crear_beneficio(alianza, emisor, fuente)
                visita = crear_visita(
                    self.consumer,
                    fuente,
                    fecha=date(2026, 1, 1) + timedelta(days=indice),
                )
                self.assertEqual(
                    alianzas_lealtad.emitir_beneficios_alianza(
                        usuario=self.consumer,
                        visita=visita,
                        ahora=timezone.now(),
                    ),
                    [],
                )
                self.assertFalse(models.CuponUsuario.objects.filter(
                    recompensa=beneficio,
                ).exists())

    def test_no_emite_para_alianza_vencida_o_no_iniciada(self):
        ahora = timezone.now()
        casos = (
            ('vencida', ahora - timedelta(days=30), ahora - timedelta(days=1)),
            ('futura', ahora + timedelta(days=1), ahora + timedelta(days=30)),
        )
        for indice, (etiqueta, inicio, fin) in enumerate(casos):
            with self.subTest(etiqueta=etiqueta):
                emisor = crear_negocio(f'Emisor {etiqueta}')
                fuente = crear_negocio(f'Fuente {etiqueta}')
                alianza = crear_alianza(fuente, emisor, inicio=inicio, fin=fin)
                beneficio = crear_beneficio(alianza, emisor, fuente)
                visita = crear_visita(
                    self.consumer,
                    fuente,
                    fecha=date(2026, 2, 1) + timedelta(days=indice),
                )
                self.assertEqual(
                    alianzas_lealtad.emitir_beneficios_alianza(
                        usuario=self.consumer,
                        visita=visita,
                        ahora=timezone.now(),
                    ),
                    [],
                )
                self.assertFalse(models.CuponUsuario.objects.filter(
                    recompensa=beneficio,
                ).exists())

    def test_no_emite_beneficio_inactivo_fuera_de_campana_o_sin_stock(self):
        ahora = timezone.now()
        for indice, extra in enumerate((
            {'status': False},
            {'campana_inicio': ahora + timedelta(days=1)},
            {'campana_fin': ahora - timedelta(days=1)},
            {'cantidad_disponible': 0},
        )):
            with self.subTest(extra=extra):
                beneficio = crear_beneficio(
                    self.alianza, self.emisor, self.fuente, **extra,
                )
                self.assertEqual(
                    self.emitir(
                        beneficio,
                        fecha=date(2026, 3, 1) + timedelta(days=indice),
                    ),
                    [],
                )

    def test_no_emite_si_emisor_inactivo_o_aprobacion_pendiente(self):
        for indice, extra in enumerate((
            {'aprobacion_fuente': 'pendiente'},
            {'aprobacion_fuente': 'rechazada'},
        )):
            with self.subTest(extra=extra):
                beneficio = crear_beneficio(
                    self.alianza, self.emisor, self.fuente, **extra,
                )
                self.assertEqual(
                    self.emitir(
                        beneficio,
                        fecha=date(2026, 4, 1) + timedelta(days=indice),
                    ),
                    [],
                )

        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        self.emisor.status = False
        self.emisor.save(update_fields=['status'])
        self.assertEqual(
            self.emitir(beneficio, fecha=date(2026, 4, 10)), [],
        )
        self.assertFalse(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).exists())

    def test_flag_apagado_no_emite(self):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        with override_settings(BENEFY_ALIANZAS_AB=False):
            self.assertEqual(self.emitir(beneficio), [])
        self.assertFalse(models.CuponUsuario.objects.exists())

    def test_defensa_cross_table_de_usuario_y_negocio(self):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        otro = crear_usuario()
        visita_ajena = crear_visita(otro, self.fuente)
        with self.assertRaises(ValueError):
            alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer,
                visita=visita_ajena,
                ahora=timezone.now(),
            )
        emitidos = self.emitir(beneficio)
        self.assertEqual(len(emitidos), 1)
        # La emisión no se contaminó con la visita ajena.
        cupon = models.CuponUsuario.objects.get(recompensa=beneficio)
        self.assertNotEqual(cupon.visita_origen_id, visita_ajena.pk)

    def test_rechaza_beneficio_cuya_fuente_no_participa_en_la_alianza(self):
        tercero = crear_negocio('Tercero de la alianza')
        alianza_ajena = crear_alianza(self.emisor, tercero)
        beneficio = crear_beneficio(
            alianza_ajena,
            self.emisor,
            self.fuente,
        )
        self.assertEqual(self.emitir(beneficio), [])
        self.assertFalse(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).exists())

    def test_visita_anulada_no_emite(self):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        visita = crear_visita(self.consumer, self.fuente)
        visita.es_valida = False
        visita.save(update_fields=['es_valida'])
        self.assertEqual(
            alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer,
                visita=visita,
                ahora=timezone.now(),
            ),
            [],
        )
        self.assertFalse(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).exists())


class FrecuenciaTests(BaseAlianzaATests):
    def test_unica_solo_emite_una_vez(self):
        beneficio = crear_beneficio(
            self.alianza, self.emisor, self.fuente,
            frecuencia_obtencion='unica',
        )
        primera = self.emitir(beneficio, fecha=date(2026, 5, 1))
        self.assertEqual(len(primera), 1)
        self.assertEqual(
            self.emitir(beneficio, fecha=date(2026, 5, 2)), [],
        )

    def test_por_visita_emite_cada_visita(self):
        beneficio = crear_beneficio(
            self.alianza, self.emisor, self.fuente,
            frecuencia_obtencion='por_visita',
        )
        self.assertEqual(len(self.emitir(beneficio, fecha=date(2026, 5, 1))), 1)
        self.assertEqual(len(self.emitir(beneficio, fecha=date(2026, 5, 2))), 1)
        self.assertEqual(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).count(), 2)

    def test_semanal_respeta_semana_iso_en_zona_del_negocio(self):
        negocio = crear_negocio('Fuente semanal', zona_horaria='America/Tijuana')
        emisor = crear_negocio('Emisor semanal', zona_horaria='America/Tijuana')
        alianza = crear_alianza(
            negocio,
            emisor,
            inicio=datetime(2020, 1, 1, tzinfo=dt_timezone.utc),
            fin=datetime(2030, 1, 1, tzinfo=dt_timezone.utc),
        )
        beneficio = crear_beneficio(
            alianza, emisor, negocio, frecuencia_obtencion='semanal',
        )
        lunes = datetime(2026, 5, 4, 18, 0, tzinfo=dt_timezone.utc)
        # Lunes 11:00 en Tijuana; miércoles y martes siguiente.
        miercoles = datetime(2026, 5, 6, 18, 0, tzinfo=dt_timezone.utc)
        martes_siguiente = datetime(2026, 5, 12, 18, 0, tzinfo=dt_timezone.utc)

        def emitir_en(cuando, fecha):
            visita = crear_visita(self.consumer, negocio, cuando=cuando, fecha=fecha)
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer, visita=visita, ahora=cuando,
            )

        primera = emitir_en(lunes, date(2026, 5, 4))
        self.assertEqual(len(primera), 1)
        fijar_emision(primera[0], lunes)
        self.assertEqual(emitir_en(miercoles, date(2026, 5, 6)), [])
        segunda = emitir_en(martes_siguiente, date(2026, 5, 12))
        self.assertEqual(len(segunda), 1)

    def test_mensual_respeta_mes_calendario_y_borde_de_mes(self):
        negocio = crear_negocio('Fuente mensual', zona_horaria='America/Tijuana')
        emisor = crear_negocio('Emisor mensual', zona_horaria='America/Tijuana')
        alianza = crear_alianza(
            negocio,
            emisor,
            inicio=datetime(2020, 1, 1, tzinfo=dt_timezone.utc),
            fin=datetime(2030, 1, 1, tzinfo=dt_timezone.utc),
        )
        beneficio = crear_beneficio(
            alianza, emisor, negocio, frecuencia_obtencion='mensual',
        )
        enero = datetime(2026, 1, 31, 23, 0, tzinfo=dt_timezone.utc)
        # 31 ene 15:00 y 1 feb 04:00 en Tijuana.
        febrero = datetime(2026, 2, 1, 12, 0, tzinfo=dt_timezone.utc)
        febrero_dos = datetime(2026, 2, 2, 12, 0, tzinfo=dt_timezone.utc)

        def emitir_en(cuando, fecha):
            visita = crear_visita(self.consumer, negocio, cuando=cuando, fecha=fecha)
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer, visita=visita, ahora=cuando,
            )

        primera = emitir_en(enero, date(2026, 1, 31))
        self.assertEqual(len(primera), 1)
        fijar_emision(primera[0], enero)
        segunda = emitir_en(febrero, date(2026, 2, 1))
        self.assertEqual(len(segunda), 1)
        fijar_emision(segunda[0], febrero)
        self.assertEqual(emitir_en(febrero_dos, date(2026, 2, 2)), [])

    def test_semanal_atraviesa_cambio_de_horario_de_verano(self):
        negocio = crear_negocio('Fuente DST', zona_horaria='America/Tijuana')
        emisor = crear_negocio('Emisor DST', zona_horaria='America/Tijuana')
        alianza = crear_alianza(
            negocio,
            emisor,
            inicio=datetime(2020, 1, 1, tzinfo=dt_timezone.utc),
            fin=datetime(2030, 1, 1, tzinfo=dt_timezone.utc),
        )
        beneficio = crear_beneficio(
            alianza, emisor, negocio, frecuencia_obtencion='semanal',
        )
        # Semana ISO del 2 al 8 de marzo de 2026 (PST -> PDT).
        domingo_tarde = datetime(2026, 3, 9, 6, 0, tzinfo=dt_timezone.utc)
        domingo_noche = datetime(2026, 3, 9, 6, 30, tzinfo=dt_timezone.utc)
        lunes = datetime(2026, 3, 9, 7, 30, tzinfo=dt_timezone.utc)
        desde, hasta = rango_utc_negocio(
            negocio, desde=date(2026, 3, 2), hasta=date(2026, 3, 8),
        )
        self.assertEqual(
            desde.astimezone(dt_timezone.utc).isoformat(),
            '2026-03-02T08:00:00+00:00',
        )
        self.assertEqual(
            hasta.astimezone(dt_timezone.utc).isoformat(),
            '2026-03-09T07:00:00+00:00',
        )

        def emitir_en(cuando, fecha):
            visita = crear_visita(self.consumer, negocio, cuando=cuando, fecha=fecha)
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer, visita=visita, ahora=cuando,
            )

        primera = emitir_en(domingo_tarde, date(2026, 3, 6))
        self.assertEqual(len(primera), 1)
        fijar_emision(primera[0], domingo_tarde)
        self.assertEqual(emitir_en(domingo_noche, date(2026, 3, 7)), [])
        self.assertEqual(len(emitir_en(lunes, date(2026, 3, 8))), 1)

    def test_maximo_por_cliente_es_tope_vitalicio(self):
        beneficio = crear_beneficio(
            self.alianza, self.emisor, self.fuente,
            frecuencia_obtencion='por_visita', maximo_por_cliente=2,
        )
        for indice in range(2):
            self.assertEqual(
                len(self.emitir(
                    beneficio, fecha=date(2026, 6, 1) + timedelta(days=indice),
                )),
                1,
            )
        self.assertEqual(
            self.emitir(beneficio, fecha=date(2026, 6, 3)), [],
        )
        self.assertEqual(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).count(), 2)

    def test_emision_vencida_o_anulada_sigue_contando_para_unica(self):
        for indice, estado in enumerate(('vencido', 'anulado')):
            with self.subTest(estado=estado):
                beneficio = crear_beneficio(
                    self.alianza,
                    self.emisor,
                    self.fuente,
                    frecuencia_obtencion='unica',
                )
                primera = self.emitir(
                    beneficio,
                    fecha=date(2026, 9, 1) + timedelta(days=indice * 3),
                )
                self.assertEqual(len(primera), 1)
                cupon = primera[0]
                cupon.status = estado
                cupon.save(update_fields=['status'])
                self.assertEqual(
                    self.emitir(
                        beneficio,
                        fecha=date(2026, 9, 2) + timedelta(days=indice * 3),
                    ),
                    [],
                )
                self.assertEqual(models.CuponUsuario.objects.filter(
                    recompensa=beneficio,
                ).count(), 1)

    def test_mensual_maneja_febrero_bisiesto(self):
        negocio = crear_negocio('Fuente bisiesto', zona_horaria='America/Tijuana')
        emisor = crear_negocio('Emisor bisiesto', zona_horaria='America/Tijuana')
        alianza = crear_alianza(
            negocio,
            emisor,
            inicio=datetime(2020, 1, 1, tzinfo=dt_timezone.utc),
            fin=datetime(2030, 1, 1, tzinfo=dt_timezone.utc),
        )
        beneficio = crear_beneficio(
            alianza, emisor, negocio, frecuencia_obtencion='mensual',
        )
        # 2028 es bisiesto; la zona es PST (UTC-8) en febrero.
        primero_febrero = datetime(2028, 2, 1, 8, 30, tzinfo=dt_timezone.utc)
        ultimo_febrero = datetime(2028, 3, 1, 7, 30, tzinfo=dt_timezone.utc)
        primero_marzo = datetime(2028, 3, 1, 8, 30, tzinfo=dt_timezone.utc)

        def emitir_en(cuando, fecha):
            visita = crear_visita(self.consumer, negocio, cuando=cuando, fecha=fecha)
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer, visita=visita, ahora=cuando,
            )

        primera = emitir_en(primero_febrero, date(2028, 2, 1))
        self.assertEqual(len(primera), 1)
        fijar_emision(primera[0], primero_febrero)
        self.assertEqual(
            emitir_en(ultimo_febrero, date(2028, 2, 29)), [],
        )
        self.assertEqual(
            len(emitir_en(primero_marzo, date(2028, 3, 1))), 1,
        )

    def test_mensual_maneja_fin_de_mes_de_treinta_y_un_dias(self):
        negocio = crear_negocio('Fuente julio', zona_horaria='America/Tijuana')
        emisor = crear_negocio('Emisor julio', zona_horaria='America/Tijuana')
        alianza = crear_alianza(
            negocio,
            emisor,
            inicio=datetime(2020, 1, 1, tzinfo=dt_timezone.utc),
            fin=datetime(2030, 1, 1, tzinfo=dt_timezone.utc),
        )
        beneficio = crear_beneficio(
            alianza, emisor, negocio, frecuencia_obtencion='mensual',
        )
        # Julio en Tijuana es PDT (UTC-7).
        ultimo_julio = datetime(2026, 8, 1, 6, 30, tzinfo=dt_timezone.utc)
        primero_agosto = datetime(2026, 8, 1, 7, 30, tzinfo=dt_timezone.utc)

        def emitir_en(cuando, fecha):
            visita = crear_visita(self.consumer, negocio, cuando=cuando, fecha=fecha)
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer, visita=visita, ahora=cuando,
            )

        primera = emitir_en(ultimo_julio, date(2026, 7, 31))
        self.assertEqual(len(primera), 1)
        fijar_emision(primera[0], ultimo_julio)
        segunda = emitir_en(primero_agosto, date(2026, 8, 1))
        self.assertEqual(len(segunda), 1)


class FanOutTests(BaseAlianzaATests):
    def test_fan_out_entre_alianzas_y_aislamiento_de_fallos(self):
        otro_emisor = crear_negocio('Emisor secundario')
        otra_alianza = crear_alianza(self.fuente, otro_emisor)
        valido = crear_beneficio(self.alianza, self.emisor, self.fuente)
        segundo = crear_beneficio(otra_alianza, otro_emisor, self.fuente)
        falla = crear_beneficio(
            otra_alianza,
            otro_emisor,
            self.fuente,
            vigencia_dias=None,
            fecha_expiracion=timezone.now() - timedelta(days=1),
        )
        sin_stock = crear_beneficio(
            otra_alianza,
            otro_emisor,
            self.fuente,
            cantidad_disponible=0,
        )
        crear_dinamica_puntos(self.fuente, puntos=10)
        crear_tarjeta(self.fuente, meta=3)

        resultado = visitas.registrar_visita(
            usuario=self.consumer,
            qr_uuid=self.fuente.qr_uuid,
            ahora=timezone.now(),
        )

        self.assertFalse(resultado['already_registered'])
        self.assertEqual(resultado['puntos_otorgados'], 10)
        self.assertEqual(len(resultado['tarjetas']), 1)
        self.assertEqual(len(resultado['cupones_emitidos']), 2)
        self.assertEqual(
            models.CuponUsuario.objects.filter(recompensa=valido).count(), 1,
        )
        self.assertTrue(models.CuponUsuario.objects.filter(
            recompensa=segundo,
        ).exists())
        self.assertFalse(models.CuponUsuario.objects.filter(
            recompensa__in=(falla, sin_stock),
        ).exists())
        self.assertEqual(
            models.MovimientoPuntos.objects.filter(tipo='otorgado').count(), 1,
        )

    def test_recompensa_eliminada_entre_candidatos_y_bloqueo_no_rompe_visita(self):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        crear_dinamica_puntos(self.fuente, puntos=10)
        crear_tarjeta(self.fuente, meta=3)
        beneficio_pk = beneficio.pk
        beneficio.delete()
        with patch(
            'core.services.lealtad.alianzas._recompensas_candidatas',
            return_value=[beneficio_pk],
        ):
            resultado = visitas.registrar_visita(
                usuario=self.consumer,
                qr_uuid=self.fuente.qr_uuid,
                ahora=timezone.now(),
            )
        self.assertFalse(resultado['already_registered'])
        self.assertEqual(resultado['puntos_otorgados'], 10)
        self.assertEqual(len(resultado['tarjetas']), 1)
        self.assertTrue(models.RegistroActividad.objects.filter(
            usuario=self.consumer, negocio=self.fuente, tipo='visita',
        ).exists())
        self.assertEqual(models.SaldoPuntos.objects.get().saldo_actual, 10)
        self.assertFalse(models.CuponUsuario.objects.exists())

    def test_integrity_error_en_un_beneficio_conserva_visita_puntos_y_sellos(self):
        beneficio = crear_beneficio(
            self.alianza,
            self.emisor,
            self.fuente,
            cantidad_disponible=3,
        )
        crear_dinamica_puntos(self.fuente, puntos=10)
        crear_tarjeta(self.fuente, meta=3)
        with patch(
            'core.services.lealtad.alianzas.models.CuponUsuario.objects.create',
            side_effect=IntegrityError('duplicado simulado'),
        ):
            resultado = visitas.registrar_visita(
                usuario=self.consumer,
                qr_uuid=self.fuente.qr_uuid,
                ahora=timezone.now(),
            )
        self.assertFalse(resultado['already_registered'])
        self.assertEqual(resultado['puntos_otorgados'], 10)
        self.assertEqual(len(resultado['tarjetas']), 1)
        self.assertTrue(models.RegistroActividad.objects.filter(
            usuario=self.consumer, negocio=self.fuente, tipo='visita',
        ).exists())
        self.assertEqual(models.SaldoPuntos.objects.get().saldo_actual, 10)
        self.assertFalse(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).exists())
        beneficio.refresh_from_db()
        self.assertEqual(beneficio.cantidad_disponible, 3)


class DuplicadosTests(BaseAlianzaATests):
    def test_visita_duplicada_no_emite_de_nuevo(self):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        ahora = timezone.now()
        primera = visitas.registrar_visita(
            usuario=self.consumer, qr_uuid=self.fuente.qr_uuid, ahora=ahora,
        )
        segunda = visitas.registrar_visita(
            usuario=self.consumer, qr_uuid=self.fuente.qr_uuid, ahora=ahora,
        )
        self.assertEqual(len(primera['cupones_emitidos']), 1)
        self.assertEqual(segunda['already_registered'], True)
        self.assertEqual(segunda['cupones_emitidos'], [])
        self.assertEqual(segunda['cupones_detalle'], [])
        self.assertEqual(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).count(), 1)


@override_settings(BENEFY_ALIANZAS_AB=True)
@skipUnless(connection.vendor == 'postgresql', 'Requiere PostgreSQL.')
class ConcurrenciaATests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.consumer = crear_usuario()
        self.emisor = crear_negocio('Emisor concurrente')
        self.fuente = crear_negocio('Fuente concurrente')
        self.alianza = crear_alianza(self.fuente, self.emisor)

    def test_dos_visitas_simultaneas_emiten_un_solo_cupon(self):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        ahora = timezone.now()

        def visitar(_):
            return visitas.registrar_visita(
                usuario=self.consumer,
                qr_uuid=self.fuente.qr_uuid,
                ahora=ahora,
            )

        resultados, errores = ejecutar_en_hilos(visitar)
        self.assertEqual(errores, [])
        self.assertEqual(
            sum(1 for r in resultados if not r['already_registered']), 1,
        )
        self.assertEqual(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).count(), 1)

    def test_dos_emisiones_simultaneas_con_stock_uno_solo_crean_un_cupon(self):
        beneficio = crear_beneficio(
            self.alianza,
            self.emisor,
            self.fuente,
            frecuencia_obtencion='por_visita',
            cantidad_disponible=1,
        )
        visitas_ = [
            crear_visita(
                self.consumer,
                self.fuente,
                fecha=date(2026, 7, 1) + timedelta(days=indice),
            )
            for indice in range(2)
        ]
        ahora = timezone.now()

        def emitir(indice):
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer,
                visita=visitas_[indice],
                ahora=ahora,
            )

        resultados, errores = ejecutar_en_hilos(emitir)
        self.assertEqual(errores, [])
        self.assertEqual(sum(len(emitidos) for emitidos in resultados), 1)
        beneficio.refresh_from_db()
        self.assertEqual(beneficio.cantidad_disponible, 0)
        self.assertEqual(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).count(), 1)

    def test_dos_emisiones_simultaneas_de_la_misma_visita_no_duplican(self):
        beneficio = crear_beneficio(
            self.alianza,
            self.emisor,
            self.fuente,
            frecuencia_obtencion='por_visita',
            cantidad_disponible=5,
        )
        visita = crear_visita(self.consumer, self.fuente)
        ahora = timezone.now()

        def emitir(_):
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer, visita=visita, ahora=ahora,
            )

        resultados, errores = ejecutar_en_hilos(emitir)
        self.assertEqual(errores, [])
        self.assertEqual(sum(len(emitidos) for emitidos in resultados), 1)
        self.assertEqual(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).count(), 1)
        beneficio.refresh_from_db()
        self.assertEqual(beneficio.cantidad_disponible, 4)

    def test_frecuencia_unica_concurrente_entre_visitas_distintas_emite_uno(self):
        beneficio = crear_beneficio(
            self.alianza,
            self.emisor,
            self.fuente,
            frecuencia_obtencion='unica',
        )
        visitas_ = [
            crear_visita(
                self.consumer,
                self.fuente,
                fecha=date(2026, 8, 1) + timedelta(days=indice),
            )
            for indice in range(2)
        ]
        ahora = timezone.now()

        def emitir(indice):
            return alianzas_lealtad.emitir_beneficios_alianza(
                usuario=self.consumer,
                visita=visitas_[indice],
                ahora=ahora,
            )

        resultados, errores = ejecutar_en_hilos(emitir)
        self.assertEqual(errores, [])
        self.assertEqual(sum(len(emitidos) for emitidos in resultados), 1)
        self.assertEqual(models.CuponUsuario.objects.filter(
            recompensa=beneficio,
        ).count(), 1)


class SnapshotCanjeTests(BaseAlianzaATests):
    def _cupon_con_snapshot(self, sucursales, ambito='seleccionadas'):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        beneficio.ambito_canje = ambito
        beneficio.save(update_fields=['ambito_canje'])
        if sucursales:
            beneficio.sucursales_autorizadas.set(sucursales)
        emitidos = self.emitir(beneficio)
        self.assertEqual(len(emitidos), 1)
        return beneficio, emitidos[0]

    def test_ambito_todas_mantiene_comportamiento_actual(self):
        primera = crear_sucursal(self.emisor, 'Sucursal uno')
        crear_sucursal(self.emisor, 'Sucursal dos')
        _, cupon = self._cupon_con_snapshot([], ambito='todas')
        self.assertEqual(cupon.canje_snapshot, {'ambito': 'todas'})
        canje, cupon = cupones.canjear_cupon(
            usuario=self.consumer, cupon_uuid=cupon.uuid,
        )
        self.assertIsNotNone(canje.pk)
        self.assertIsNone(canje.sucursal_id)
        self.assertEqual(cupon.status, 'canjeado')
        self.assertTrue(models.Sucursal.objects.filter(pk=primera.pk).exists())

    def test_seleccionadas_multiples_exige_sucursal_explicita(self):
        uno = crear_sucursal(self.emisor, 'Autorizada uno')
        dos = crear_sucursal(self.emisor, 'Autorizada dos')
        _, cupon = self._cupon_con_snapshot([uno, dos])

        with self.assertRaises(SucursalRequerida):
            cupones.canjear_cupon(usuario=self.consumer, cupon_uuid=cupon.uuid)
        self.assertEqual(cupon.status, 'disponible')

        _, cupon = cupones.canjear_cupon(
            usuario=self.consumer,
            cupon_uuid=cupon.uuid,
            sucursal_id=dos.pk,
        )
        self.assertEqual(cupon.status, 'canjeado')

    def test_seleccionadas_con_una_activa_autoselecciona(self):
        sucursal = crear_sucursal(self.emisor, 'Única autorizada')
        _, cupon = self._cupon_con_snapshot([sucursal])
        canje, _ = cupones.canjear_cupon(
            usuario=self.consumer, cupon_uuid=cupon.uuid,
        )
        self.assertEqual(canje.sucursal_id, sucursal.pk)

    def test_seleccionadas_sin_activas_bloquea_sin_ampliar(self):
        sucursal = crear_sucursal(self.emisor, 'Autorizada inactiva')
        _, cupon = self._cupon_con_snapshot([sucursal])
        sucursal.status = False
        sucursal.save(update_fields=['status'])
        crear_sucursal(self.emisor, 'Otra activa no autorizada')

        with self.assertRaises(SucursalesNoDisponibles):
            cupones.canjear_cupon(usuario=self.consumer, cupon_uuid=cupon.uuid)
        self.assertFalse(models.Canje.objects.exists())
        cupon.refresh_from_db()
        self.assertEqual(cupon.status, 'disponible')

    def test_sucursal_explicita_fuera_del_snapshot_se_rechaza(self):
        autorizada = crear_sucursal(self.emisor, 'Autorizada')
        fuera = crear_sucursal(self.emisor, 'Fuera del snapshot')
        _, cupon = self._cupon_con_snapshot([autorizada])

        with self.assertRaises(SucursalNoAutorizada):
            cupones.canjear_cupon(
                usuario=self.consumer,
                cupon_uuid=cupon.uuid,
                sucursal_id=fuera.pk,
            )
        self.assertFalse(models.Canje.objects.exists())

    def test_sucursal_borrada_no_amplia_el_alcance(self):
        autorizada = crear_sucursal(self.emisor, 'Autorizada borrada')
        _, cupon = self._cupon_con_snapshot([autorizada])
        autorizada.delete()
        nueva = crear_sucursal(self.emisor, 'Nueva activa')

        with self.assertRaises(SucursalesNoDisponibles):
            cupones.canjear_cupon(usuario=self.consumer, cupon_uuid=cupon.uuid)
        with self.assertRaises(SucursalNoAutorizada):
            cupones.canjear_cupon(
                usuario=self.consumer,
                cupon_uuid=cupon.uuid,
                sucursal_id=nueva.pk,
            )
        self.assertFalse(models.Canje.objects.exists())

    def test_editar_sucursales_tras_emitir_no_altera_el_snapshot(self):
        original = crear_sucursal(self.emisor, 'Original')
        nueva = crear_sucursal(self.emisor, 'Nueva')
        beneficio, cupon = self._cupon_con_snapshot([original])
        beneficio.sucursales_autorizadas.set([nueva])

        with self.assertRaises(SucursalNoAutorizada):
            cupones.canjear_cupon(
                usuario=self.consumer,
                cupon_uuid=cupon.uuid,
                sucursal_id=nueva.pk,
            )
        canje, _ = cupones.canjear_cupon(
            usuario=self.consumer,
            cupon_uuid=cupon.uuid,
            sucursal_id=original.pk,
        )
        self.assertEqual(canje.sucursal_id, original.pk)

    def test_sucursal_inactiva_explicita_se_rechaza(self):
        sucursal = crear_sucursal(self.emisor, 'Se apaga')
        _, cupon = self._cupon_con_snapshot([sucursal])
        sucursal.status = False
        sucursal.save(update_fields=['status'])
        with self.assertRaises(SucursalInactiva):
            cupones.canjear_cupon(
                usuario=self.consumer,
                cupon_uuid=cupon.uuid,
                sucursal_id=sucursal.pk,
            )

    def test_cupon_legacy_sin_snapshot_conserva_el_canje_actual(self):
        crear_sucursal(self.emisor, 'Sucursal A')
        crear_sucursal(self.emisor, 'Sucursal B')
        recompensa = crear_recompensa(self.emisor, costo=0)
        cupon = crear_cupon(self.consumer, self.emisor, recompensa)
        self.assertIsNone(cupon.canje_snapshot)
        canje, cupon = cupones.canjear_cupon(
            usuario=self.consumer, cupon_uuid=cupon.uuid,
        )
        self.assertIsNone(canje.sucursal_id)
        self.assertEqual(cupon.status, 'canjeado')

    def test_canje_tras_desactivar_beneficio_o_finalizar_alianza(self):
        cupones_emitidos = []
        beneficios = []
        for indice in range(3):
            beneficio = crear_beneficio(
                self.alianza,
                self.emisor,
                self.fuente,
                frecuencia_obtencion='unica',
            )
            beneficios.append(beneficio)
            emitidos = self.emitir(
                beneficio,
                fecha=date(2026, 10, 1) + timedelta(days=indice),
            )
            self.assertEqual(len(emitidos), 1)
            cupones_emitidos.append(emitidos[0])

        # Desactivar el beneficio no invalida cupones ya emitidos.
        beneficios[0].status = False
        beneficios[0].save(update_fields=['status'])
        canje, cupon = cupones.canjear_cupon(
            usuario=self.consumer,
            cupon_uuid=cupones_emitidos[0].uuid,
        )
        self.assertIsNotNone(canje.pk)
        self.assertEqual(cupon.status, 'canjeado')

        # Finalizar la alianza tampoco invalida cupones ya emitidos.
        self.alianza.status = 'finalizada'
        self.alianza.save(update_fields=['status'])
        canje, cupon = cupones.canjear_cupon(
            usuario=self.consumer,
            cupon_uuid=cupones_emitidos[1].uuid,
        )
        self.assertIsNotNone(canje.pk)
        self.assertEqual(cupon.status, 'canjeado')

        # Un emisor inactivo sí bloquea el canje.
        self.emisor.status = False
        self.emisor.save(update_fields=['status'])
        with self.assertRaises(NegocioInactivo):
            cupones.canjear_cupon(
                usuario=self.consumer,
                cupon_uuid=cupones_emitidos[2].uuid,
            )
        self.assertEqual(models.Canje.objects.count(), 2)


@override_settings(BENEFY_ALIANZAS_AB=True)
class CatalogoAliadoTests(BaseAlianzaATests):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.consumer)

    def test_catalogo_aliado_expone_solo_elegibles_y_contrato(self):
        sucursal = crear_sucursal(self.emisor, 'Sucursal aliada')
        valido = crear_beneficio(self.alianza, self.emisor, self.fuente)
        valido.ambito_canje = 'seleccionadas'
        valido.frecuencia_obtencion = 'semanal'
        valido.maximo_por_cliente = 2
        valido.save(update_fields=[
            'ambito_canje', 'frecuencia_obtencion', 'maximo_por_cliente',
        ])
        valido.sucursales_autorizadas.set([sucursal])
        ahora = timezone.now()
        crear_beneficio(
            self.alianza, self.emisor, self.fuente, status=False,
        )
        crear_beneficio(
            self.alianza, self.emisor, self.fuente,
            campana_inicio=ahora + timedelta(days=1),
        )
        crear_beneficio(
            self.alianza, self.emisor, self.fuente, cantidad_disponible=0,
        )
        crear_beneficio(
            self.alianza, self.emisor, self.fuente,
            aprobacion_fuente='pendiente',
        )

        response = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        self.assertEqual(response.status_code, 200)
        aliadas = response.data['recompensas_aliadas']
        self.assertEqual([fila['id'] for fila in aliadas], [valido.pk])
        fila = aliadas[0]
        self.assertEqual(fila['modalidad'], 'visita')
        self.assertEqual(fila['emisor'], {
            'id': self.emisor.pk,
            'nombre': self.emisor.nombre,
            'logo_url': self.emisor.logo_url,
        })
        self.assertEqual(fila['negocio_canje'], {
            'id': self.emisor.pk, 'nombre': self.emisor.nombre,
        })
        self.assertIsNone(fila['negocio_puntos'])
        self.assertEqual(fila['frecuencia'], 'semanal')
        self.assertEqual(fila['frecuencia_texto'], 'Una vez por semana')
        self.assertEqual(fila['maximo_por_cliente'], 2)
        self.assertEqual(fila['ambito_canje'], 'seleccionadas')
        self.assertEqual(fila['sucursales_autorizadas'], [
            {'id': sucursal.pk, 'nombre': sucursal.nombre},
        ])
        self.assertEqual(fila['estado_disponibilidad'], 'disponible')
        self.assertNotIn(valido.pk, [
            item['id'] for item in response.data['recompensas']
        ])

    def test_catalogo_aliado_omite_alianzas_ajenas_y_negocio_inactivo(self):
        tercero = crear_negocio('Tercero')
        alianza_ajena = crear_alianza(tercero, self.emisor)
        beneficio_ajeno = crear_beneficio(
            alianza_ajena, self.emisor, tercero,
        )
        response = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        self.assertNotIn(beneficio_ajeno.pk, [
            fila['id'] for fila in response.data['recompensas_aliadas']
        ])

        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        self.emisor.status = False
        self.emisor.save(update_fields=['status'])
        response = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        self.assertNotIn(beneficio.pk, [
            fila['id'] for fila in response.data['recompensas_aliadas']
        ])

    def test_flag_apagado_deja_catalogo_aliado_vacio(self):
        crear_beneficio(self.alianza, self.emisor, self.fuente)
        with override_settings(BENEFY_ALIANZAS_AB=False):
            response = self.client.get(
                f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['recompensas_aliadas'], [])

    def test_catalogo_todas_expone_sucursales_activas_del_emisor(self):
        activa = crear_sucursal(self.emisor, 'Activa')
        inactiva = crear_sucursal(self.emisor, 'Inactiva', status=False)
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        response = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        fila = next(
            fila for fila in response.data['recompensas_aliadas']
            if fila['id'] == beneficio.pk
        )
        self.assertEqual(fila['sucursales_autorizadas'], [
            {'id': activa.pk, 'nombre': activa.nombre},
        ])
        self.assertNotIn(
            inactiva.pk,
            [sucursal['id'] for sucursal in fila['sucursales_autorizadas']],
        )

    def test_catalogo_omite_beneficio_con_fecha_expiracion_vencida(self):
        ahora = timezone.now()
        vencido = crear_beneficio(
            self.alianza,
            self.emisor,
            self.fuente,
            vigencia_dias=None,
            fecha_expiracion=ahora - timedelta(days=1),
        )
        vigente = crear_beneficio(self.alianza, self.emisor, self.fuente)
        response = self.client.get(
            f'/api/v1/negocios/{self.fuente.pk}/catalogo/',
        )
        self.assertEqual(response.status_code, 200)
        ids = [fila['id'] for fila in response.data['recompensas_aliadas']]
        self.assertNotIn(vencido.pk, ids)
        self.assertIn(vigente.pk, ids)
        estado = RecompensaAliadaSerializer(vencido).data['estado_disponibilidad']
        self.assertEqual(estado, 'vencido')


@override_settings(BENEFY_ALIANZAS_AB=True)
class CrudBeneficioATests(BaseAlianzaATests):
    def setUp(self):
        super().setUp()
        asegurar_planes()
        self.owner_emisor = crear_dueno(self.emisor)
        self.owner_fuente = crear_dueno(self.fuente)
        self.sucursal_emisor = crear_sucursal(self.emisor, 'Emisora')
        self.sucursal_fuente = crear_sucursal(self.fuente, 'Fuente')
        self.client = APIClient()

    def datos(self, **extra):
        datos = {
            'negocio': self.emisor.pk,
            'titulo': f'Beneficio API {uuid4().hex[:6]}',
            'descripcion': 'Beneficio creado por API.',
            'tipo': 'gratis',
            'costo_desbloqueo': 99,
            'terminos_condiciones': 'Válido con la alianza.',
            'vigencia_dias': 10,
            'status': True,
            'modalidad_alianza': 'visita',
            'negocio_fuente': self.fuente.pk,
            'frecuencia_obtencion': 'por_visita',
            'ambito_canje': 'todas',
        }
        datos.update(extra)
        return datos

    def crear(self, usuario=None, alianza=None, **extra):
        self.client.force_authenticate(usuario or self.owner_emisor)
        return self.client.post(
            f'/api/v1/alianzas/{(alianza or self.alianza).pk}/recompensas/',
            self.datos(**extra),
            format='json',
        )

    def test_crea_beneficio_a_forzando_costo_y_aprobacion(self):
        response = self.crear()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['costo_desbloqueo'], 0)
        self.assertEqual(response.data['aprobacion_fuente'], 'no_requerida')
        self.assertEqual(response.data['modalidad_alianza'], 'visita')
        self.assertEqual(response.data['negocio_fuente'], self.fuente.pk)
        self.assertTrue(models.EventoAlianza.objects.filter(
            alianza=self.alianza, accion='recompensa',
        ).exists())

    def test_solo_el_dueno_del_emisor_puede_crear(self):
        response = self.crear(usuario=self.owner_fuente)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'sin_permiso_alianza')
        ajeno = crear_usuario()
        response = self.crear(usuario=ajeno)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(models.Recompensa.objects.filter(
            alianza=self.alianza,
        ).exists())

    def test_negocio_fuente_debe_ser_el_otro_participante(self):
        tercero = crear_negocio('Tercero fuente')
        response = self.crear(negocio_fuente=tercero.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['codigo'], 'negocio_fuente_invalido')
        response = self.crear(negocio_fuente=self.emisor.pk)
        self.assertEqual(response.status_code, 400)

    def test_sucursales_deben_pertenecer_al_emisor(self):
        response = self.crear(
            ambito_canje='seleccionadas',
            sucursales_autorizadas=[self.sucursal_fuente.pk],
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['codigo'], 'sucursal_invalida')

        response = self.crear(
            ambito_canje='seleccionadas',
            sucursales_autorizadas=[self.sucursal_emisor.pk],
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            list(response.data['sucursales_autorizadas']),
            [self.sucursal_emisor.pk],
        )

    def test_flag_apagado_rechaza_creacion_a(self):
        with override_settings(BENEFY_ALIANZAS_AB=False):
            response = self.crear()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'funcionalidad_no_disponible')

    def test_flag_apagado_bloquea_edicion_y_reactivacion_pero_permite_desactivar(self):
        creada = self.crear()
        self.assertEqual(creada.status_code, 201, creada.data)
        recompensa_id = creada.data['id']
        self.client.force_authenticate(self.owner_emisor)

        with override_settings(BENEFY_ALIANZAS_AB=False):
            response = self.client.patch(
                f'/api/v1/recompensa/actualizar/{recompensa_id}/',
                {'titulo': 'Intento con flag apagado'},
                format='json',
            )
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.data['codigo'], 'funcionalidad_no_disponible')

            desactivada = self.client.patch(
                f'/api/v1/recompensa/actualizar/{recompensa_id}/',
                {'status': False},
                format='json',
            )
            self.assertEqual(desactivada.status_code, 200, desactivada.data)
            self.assertFalse(desactivada.data['status'])
            self.assertTrue(models.EventoAlianza.objects.filter(
                accion='beneficio_desactivado',
            ).exists())

            reactivacion = self.client.patch(
                f'/api/v1/recompensa/actualizar/{recompensa_id}/',
                {'status': True},
                format='json',
            )
            self.assertEqual(reactivacion.status_code, 403)
            self.assertEqual(reactivacion.data['codigo'], 'funcionalidad_no_disponible')

            mixta = self.client.patch(
                f'/api/v1/recompensa/actualizar/{recompensa_id}/',
                {'status': False, 'titulo': 'Cambio mixto'},
                format='json',
            )
            self.assertEqual(mixta.status_code, 403)

    def test_delete_a_sin_cupones_desactiva_y_audita(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        self.client.force_authenticate(self.owner_emisor)
        response = self.client.delete(
            f'/api/v1/recompensa/eliminar/{recompensa_id}/',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['status'])
        recompensa = models.Recompensa.objects.get(pk=recompensa_id)
        self.assertFalse(recompensa.status)
        self.assertTrue(models.EventoAlianza.objects.filter(
            alianza=self.alianza,
            accion='beneficio_desactivado',
        ).exists())

    def test_delete_a_con_cupones_tambien_desactiva_sin_borrar(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        recompensa = models.Recompensa.objects.get(pk=recompensa_id)
        emitidos = self.emitir(recompensa)
        self.assertEqual(len(emitidos), 1)
        self.client.force_authenticate(self.owner_emisor)
        response = self.client.delete(
            f'/api/v1/recompensa/eliminar/{recompensa_id}/',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(models.Recompensa.objects.filter(
            pk=recompensa_id,
        ).exists())
        self.assertTrue(models.CuponUsuario.objects.filter(
            recompensa_id=recompensa_id,
        ).exists())
        recompensa.refresh_from_db()
        self.assertFalse(recompensa.status)

    def test_delete_a_es_idempotente(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        self.client.force_authenticate(self.owner_emisor)
        primera = self.client.delete(
            f'/api/v1/recompensa/eliminar/{recompensa_id}/',
        )
        segunda = self.client.delete(
            f'/api/v1/recompensa/eliminar/{recompensa_id}/',
        )
        self.assertEqual(primera.status_code, 200)
        self.assertEqual(segunda.status_code, 200)
        self.assertFalse(segunda.data['status'])
        self.assertEqual(models.EventoAlianza.objects.filter(
            accion='beneficio_desactivado',
        ).count(), 1)

    def test_delete_a_de_flag_apagado_desactiva(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        self.client.force_authenticate(self.owner_emisor)
        with override_settings(BENEFY_ALIANZAS_AB=False):
            response = self.client.delete(
                f'/api/v1/recompensa/eliminar/{recompensa_id}/',
            )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['status'])
        self.assertTrue(models.EventoAlianza.objects.filter(
            accion='beneficio_desactivado',
        ).exists())

    def test_delete_a_por_dueno_del_aliado_no_desactiva_ni_borra(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        self.client.force_authenticate(self.owner_fuente)
        response = self.client.delete(
            f'/api/v1/recompensa/eliminar/{recompensa_id}/',
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'sin_permiso_alianza')
        recompensa = models.Recompensa.objects.get(pk=recompensa_id)
        self.assertTrue(recompensa.status)

    def test_delete_legacy_de_alianza_tambien_desactiva(self):
        recompensa = crear_beneficio(
            self.alianza,
            self.emisor,
            self.fuente,
            modalidad_alianza='legacy',
        )
        self.client.force_authenticate(self.owner_emisor)
        response = self.client.delete(
            f'/api/v1/recompensa/eliminar/{recompensa.pk}/',
        )
        self.assertEqual(response.status_code, 200, response.data)
        recompensa.refresh_from_db()
        self.assertFalse(recompensa.status)
        self.assertTrue(models.EventoAlianza.objects.filter(
            accion='beneficio_desactivado',
        ).exists())

    def test_delete_de_beneficio_normal_conserva_borrado_fisico(self):
        normal = crear_recompensa(self.emisor, costo=0)
        self.client.force_authenticate(self.owner_emisor)
        response = self.client.delete(
            f'/api/v1/recompensa/eliminar/{normal.pk}/',
        )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(models.Recompensa.objects.filter(
            pk=normal.pk,
        ).exists())

    def test_campana_fuera_de_alianza_se_rechaza(self):
        response = self.crear(
            campana_inicio=self.alianza.fecha_inicio - timedelta(days=1),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['codigo'], 'campana_invalida')
        response = self.crear(
            campana_fin=self.alianza.fecha_fin + timedelta(days=1),
        )
        self.assertEqual(response.status_code, 400)
        response = self.crear(
            campana_inicio=timezone.now() + timedelta(days=2),
            campana_fin=timezone.now() + timedelta(days=1),
        )
        self.assertEqual(response.status_code, 400)

    def test_cupo_de_recompensas_del_plan_se_respeta(self):
        for indice in range(5):
            crear_recompensa(
                self.emisor,
                costo=0,
                titulo=f'Cupo {indice}',
            )
        response = self.crear()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'limite_plan')
        self.assertFalse(models.Recompensa.objects.filter(
            alianza=self.alianza,
        ).exists())

    def test_edita_y_desactiva_con_eventos_y_bloqueo(self):
        creada = self.crear()
        self.assertEqual(creada.status_code, 201)
        recompensa_id = creada.data['id']

        self.client.force_authenticate(self.owner_emisor)
        response = self.client.patch(
            f'/api/v1/recompensa/actualizar/{recompensa_id}/',
            {'titulo': 'Título editado'},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['titulo'], 'Título editado')
        self.assertTrue(models.EventoAlianza.objects.filter(
            accion='beneficio_editado',
        ).exists())

        response = self.client.patch(
            f'/api/v1/recompensa/actualizar/{recompensa_id}/',
            {'status': False},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['status'])
        self.assertTrue(models.EventoAlianza.objects.filter(
            accion='beneficio_desactivado',
        ).exists())

    def test_edicion_rechaza_campos_inmutables(self):
        creada = self.crear()
        recompensa_id = creada.data['id']
        self.client.force_authenticate(self.owner_emisor)
        for campo, valor in (
            ('negocio', self.fuente.pk),
            ('negocio_fuente', self.emisor.pk),
            ('modalidad_alianza', 'puntos'),
            ('alianza', self.alianza.pk),
        ):
            with self.subTest(campo=campo):
                response = self.client.patch(
                    f'/api/v1/recompensa/actualizar/{recompensa_id}/',
                    {campo: valor},
                    format='json',
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data['codigo'], 'campo_inmutable')

    def test_dueno_del_aliado_no_puede_editar_beneficio_ajeno(self):
        creada = self.crear()
        self.client.force_authenticate(self.owner_fuente)
        response = self.client.patch(
            f'/api/v1/recompensa/actualizar/{creada.data["id"]}/',
            {'titulo': 'Intento ajeno'},
            format='json',
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['codigo'], 'sin_permiso_alianza')

    def test_vigencia_larga_se_recorta_al_emitir_en_vez_de_rechazarse(self):
        ahora = timezone.now()
        alianza_corta = crear_alianza(
            self.fuente,
            self.emisor,
            inicio=ahora - timedelta(days=1),
            fin=ahora + timedelta(days=2),
        )
        response = self.crear(alianza=alianza_corta, vigencia_dias=365)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertGreater(response.data['vigencia_dias'], 2)
        beneficio = models.Recompensa.objects.get(pk=response.data['id'])
        visita = crear_visita(self.consumer, self.fuente)
        emitidos = alianzas_lealtad.emitir_beneficios_alianza(
            usuario=self.consumer, visita=visita, ahora=ahora,
        )
        cupon = next(
            cupon for cupon in emitidos if cupon.recompensa_id == beneficio.pk
        )
        self.assertEqual(cupon.fecha_expiracion, alianza_corta.fecha_fin)

    def test_legacy_conserva_la_validacion_estatica_de_vigencia(self):
        ahora = timezone.now()
        alianza_corta = crear_alianza(
            self.fuente,
            self.emisor,
            inicio=ahora - timedelta(days=1),
            fin=ahora + timedelta(days=2),
        )
        self.client.force_authenticate(self.owner_emisor)
        response = self.client.post(
            f'/api/v1/alianzas/{alianza_corta.pk}/recompensas/',
            {
                'negocio': self.emisor.pk,
                'titulo': 'Legacy larga',
                'descripcion': 'Beneficio legacy.',
                'tipo': 'gratis',
                'costo_desbloqueo': 0,
                'terminos_condiciones': 'Vigente.',
                'vigencia_dias': 365,
                'status': True,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('vigencia_dias', response.data)


@override_settings(BENEFY_ALIANZAS_AB=True)
class RespuestaVisitaTests(BaseAlianzaATests):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.consumer)

    def registrar(self):
        return self.client.post('/api/v1/visitas/registrar/', {
            'qr_uuid': str(self.fuente.qr_uuid),
        }, format='json')

    def test_cupones_emitidos_y_detalle_orden_estable(self):
        crear_tarjeta(self.fuente, meta=1, titulo='Meta')
        beneficio = crear_beneficio(
            self.alianza, self.emisor, self.fuente,
            titulo='2x1 en Cine Central',
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.registrar()
        self.assertEqual(response.status_code, 201, response.data)
        cuerpo = response.json()
        self.assertEqual(len(cuerpo['cupones_emitidos']), 2)
        self.assertTrue(all(
            isinstance(uuid, str) for uuid in cuerpo['cupones_emitidos']
        ))
        detalles = cuerpo['cupones_detalle']
        self.assertEqual(
            [str(fila['uuid']) for fila in detalles],
            [str(uuid) for uuid in cuerpo['cupones_emitidos']],
        )
        self.assertEqual(detalles[0]['origen'], 'meta')
        self.assertEqual(detalles[1]['origen'], 'alianza_visita')
        self.assertEqual(detalles[1]['titulo'], beneficio.titulo)
        self.assertEqual(detalles[1]['negocio'], {
            'id': self.emisor.pk,
            'nombre': self.emisor.nombre,
            'logo_url': self.emisor.logo_url,
        })

        notificacion_visita = models.Notificacion.objects.get(tipo='visita')
        self.assertIn(beneficio.titulo, notificacion_visita.cuerpo)
        self.assertIn(self.emisor.nombre, notificacion_visita.cuerpo)
        self.assertNotIn('con tus puntos', notificacion_visita.cuerpo)

        self.assertEqual(models.Notificacion.objects.filter(
            tipo='cupon', cuerpo__contains=beneficio.titulo,
        ).count(), 0)

    def test_visita_sin_meta_deja_detalle_con_solo_aliado(self):
        beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.registrar()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.data['cupones_emitidos']), 1)
        self.assertEqual(response.data['cupones_detalle'][0]['titulo'], beneficio.titulo)
        self.assertEqual(models.Notificacion.objects.filter(tipo='cupon').count(), 0)

    def test_visita_duplicada_devuelve_listas_vacias(self):
        crear_beneficio(self.alianza, self.emisor, self.fuente)
        self.assertEqual(self.registrar().status_code, 201)
        response = self.registrar()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['already_registered'])
        self.assertEqual(response.data['cupones_emitidos'], [])
        self.assertEqual(response.data['cupones_detalle'], [])

    def test_flag_apagado_no_emite_ni_detalla(self):
        crear_beneficio(self.alianza, self.emisor, self.fuente)
        with override_settings(BENEFY_ALIANZAS_AB=False):
            response = self.registrar()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['cupones_emitidos'], [])
        self.assertEqual(response.data['cupones_detalle'], [])
        self.assertFalse(models.CuponUsuario.objects.exists())


@override_settings(BENEFY_ALIANZAS_AB=True)
class SerializersCuponTests(BaseAlianzaATests):
    def setUp(self):
        super().setUp()
        self.beneficio = crear_beneficio(self.alianza, self.emisor, self.fuente)
        self.sucursal = crear_sucursal(self.emisor)
        self.beneficio.ambito_canje = 'seleccionadas'
        self.beneficio.save(update_fields=['ambito_canje'])
        self.beneficio.sucursales_autorizadas.set([self.sucursal])
        self.emitidos = self.emitir(self.beneficio)
        self.assertEqual(len(self.emitidos), 1)
        self.cupon = self.emitidos[0]

    def test_cupon_lealtad_expone_campos_de_alianza(self):
        from core.serializers_lealtad import CuponLealtadSerializer

        data = CuponLealtadSerializer(self.cupon).data
        self.assertTrue(data['es_alianza'])
        self.assertTrue(data['es_alianza_visita'])
        self.assertEqual(data['origen'], 'alianza_visita')
        self.assertIsNone(data['negocio_puntos_origen'])
        self.assertEqual(data['negocio_aliado_origen'], {
            'id': self.fuente.pk, 'nombre': self.fuente.nombre,
        })
        self.assertEqual(data['visita_origen'], self.cupon.visita_origen_id)
        self.assertEqual(data['canje_snapshot'], {
            'ambito': 'seleccionadas',
            'sucursales': [{'id': self.sucursal.pk, 'nombre': self.sucursal.nombre}],
        })

    def test_cupon_lista_movil_expone_campos_de_alianza(self):
        from core.serializers import CuponUsuarioSerializerList

        data = CuponUsuarioSerializerList(self.cupon).data
        self.assertTrue(data['es_alianza'])
        self.assertTrue(data['es_alianza_visita'])
        self.assertEqual(data['origen'], 'alianza_visita')
        self.assertIsNone(data['negocio_puntos_origen'])
        self.assertEqual(data['negocio_aliado_origen'], {
            'id': self.fuente.pk, 'nombre': self.fuente.nombre,
        })
        self.assertEqual(data['visita_origen'], self.cupon.visita_origen_id)
        self.assertEqual(data['canje_snapshot']['ambito'], 'seleccionadas')

    def test_cupon_legacy_conserva_campos_anteriores_y_nuevos_en_null(self):
        from core.serializers import CuponUsuarioSerializerList
        from core.serializers_lealtad import CuponLealtadSerializer

        recompensa = crear_recompensa(self.emisor, costo=0)
        cupon = crear_cupon(self.consumer, self.emisor, recompensa)
        for serializer in (CuponLealtadSerializer, CuponUsuarioSerializerList):
            data = serializer(cupon).data
            self.assertFalse(data['es_alianza'])
            self.assertFalse(data['es_alianza_visita'])
            self.assertEqual(data['origen'], 'puntos')
            self.assertIsNone(data['negocio_aliado_origen'])
            self.assertIsNone(data['negocio_puntos_origen'])
            self.assertIsNone(data['canje_snapshot'])
            self.assertIsNone(data['visita_origen'])

    def test_listado_movil_de_cupones_incluye_campos_de_alianza(self):
        client = APIClient()
        client.force_authenticate(self.consumer)
        response = client.get('/api/v1/cupones-usuario/listar/')
        self.assertEqual(response.status_code, 200)
        fila = next(
            fila for fila in response.data
            if fila['uuid'] == str(self.cupon.uuid)
        )
        self.assertTrue(fila['es_alianza'])
        self.assertEqual(fila['negocio_aliado_origen']['id'], self.fuente.pk)
