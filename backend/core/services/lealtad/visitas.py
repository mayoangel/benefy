"""Registro de visitas por QR y anulación administrativa."""

import uuid
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from core import models
from core.services import notificaciones
from core.services.lealtad import alianzas, puntos, tarjetas
from core.services.lealtad.errores import CuentaInactiva, NegocioInactivo, QRInvalido
from core.utils.tiempo import ahora_utc, fecha_negocio


def _detalle_cupon(cupon):
    negocio = cupon.negocio
    return {
        'uuid': str(cupon.uuid),
        'titulo': cupon.titulo_beneficio or cupon.recompensa.titulo,
        'negocio': {
            'id': negocio.pk if negocio is not None else None,
            'nombre': negocio.nombre if negocio is not None else None,
            'logo_url': negocio.logo_url if negocio is not None else None,
        },
        'origen': cupon.origen,
    }


def _detalle_emisiones(uuids, cupones_alianza):
    """Arma el detalle en el mismo orden estable que ``cupones_emitidos``."""
    por_uuid = {cupon.uuid: cupon for cupon in cupones_alianza}
    faltantes = [uuid for uuid in uuids if uuid not in por_uuid]
    if faltantes:
        for cupon in models.CuponUsuario.objects.select_related(
            'negocio', 'recompensa',
        ).filter(uuid__in=faltantes):
            por_uuid[cupon.uuid] = cupon
    return [
        _detalle_cupon(por_uuid[uuid])
        for uuid in uuids
        if uuid in por_uuid
    ]


def resolver_qr(qr_uuid, *, bloquear=False):
    """Devuelve (negocio, sucursal) para un QR de sucursal o de negocio."""
    try:
        qr_uuid = uuid.UUID(str(qr_uuid))
    except (TypeError, ValueError, AttributeError):
        raise QRInvalido('El código QR no es válido.')

    sucursales = models.Sucursal.objects.select_related('negocio')
    negocios = models.Negocio.objects.all()
    if bloquear:
        # La visita y la rotación toman el mismo bloqueo sobre el QR.
        sucursales = sucursales.select_for_update(of=('self',), no_key=True)
        negocios = negocios.select_for_update(no_key=True)
    sucursal = sucursales.filter(qr_uuid=qr_uuid).first()
    if sucursal is not None:
        return sucursal.negocio, sucursal

    negocio = negocios.filter(qr_uuid=qr_uuid).first()
    if negocio is not None:
        return negocio, None
    raise QRInvalido('El código QR no corresponde a ningún negocio.')


def registrar_visita(*, usuario, qr_uuid, metodo_validacion='qr', ahora=None):
    """Registra una visita válida y aplica puntos y tarjetas una sola vez al día."""
    if not usuario.is_active:
        raise CuentaInactiva('La cuenta está inactiva.')
    ahora = ahora or ahora_utc()
    with transaction.atomic():
        negocio, sucursal = resolver_qr(qr_uuid, bloquear=True)
        if not negocio.status:
            raise NegocioInactivo('El negocio está inactivo.')
        if sucursal is not None and not sucursal.status:
            raise NegocioInactivo('La sucursal está inactiva.')
        fecha = fecha_negocio(negocio, ahora)

        existente = models.RegistroActividad.objects.filter(
            usuario=usuario,
            negocio=negocio,
            fecha_negocio=fecha,
            tipo='visita',
        ).order_by('fecha', 'id').first()
        if existente is not None:
            return {
                'visita': existente,
                'already_registered': True,
                'puntos_otorgados': 0,
                'tarjetas': [],
                'cupones_emitidos': [],
                'cupones_detalle': [],
            }

        try:
            with transaction.atomic():
                visita = models.RegistroActividad.objects.create(
                    usuario=usuario,
                    negocio=negocio,
                    sucursal=sucursal,
                    metodo_validacion=metodo_validacion,
                    tipo='visita',
                    fecha_negocio=fecha,
                    es_valida=True,
                )
        except IntegrityError:
            existente = models.RegistroActividad.objects.filter(
                usuario=usuario,
                negocio=negocio,
                fecha_negocio=fecha,
                tipo='visita',
            ).order_by('fecha', 'id').first()
            return {
                'visita': existente,
                'already_registered': True,
                'puntos_otorgados': 0,
                'tarjetas': [],
                'cupones_emitidos': [],
                'cupones_detalle': [],
            }

        puntos_otorgados = 0
        dinamica = models.Dinamica.objects.filter(
            negocio=negocio,
            tipo='puntos',
            status=True,
            fecha_inicio__lte=ahora,
        ).filter(
            Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=ahora),
        ).order_by('-fecha_registro').first()
        if dinamica is not None:
            cantidad = int(dinamica.regla_conversion or 0)
            if cantidad > 0:
                expiracion = None
                if dinamica.dias_expiracion_puntos:
                    expiracion = ahora + timedelta(days=dinamica.dias_expiracion_puntos)
                puntos.otorgar_puntos(
                    usuario=usuario,
                    negocio=negocio,
                    cantidad=cantidad,
                    origen='visita',
                    referencia=f'visita:{visita.pk}',
                    fecha_expiracion=expiracion,
                    dinamica=dinamica,
                    descripcion=f'Visita en {negocio.nombre}.',
                    ahora=ahora,
                )
                puntos_otorgados = cantidad

        resultados_tarjetas = tarjetas.avanzar_tarjetas(
            usuario=usuario, negocio=negocio, ahora=ahora,
        )
        cupones_meta = [r['cupon'] for r in resultados_tarjetas if r['cupon']]
        cupones_alianza = alianzas.emitir_beneficios_alianza(
            usuario=usuario,
            visita=visita,
            ahora=ahora,
        )
        cupones = cupones_meta + [cupon.uuid for cupon in cupones_alianza]
        cupones_detalle = _detalle_emisiones(cupones, cupones_alianza)

        notificaciones.notificar_visita(
            usuario=usuario,
            negocio=negocio,
            puntos_otorgados=puntos_otorgados,
            tarjetas=resultados_tarjetas,
            cupones_alianza=cupones_alianza,
        )

        return {
            'visita': visita,
            'already_registered': False,
            'puntos_otorgados': puntos_otorgados,
            'tarjetas': resultados_tarjetas,
            'cupones_emitidos': cupones,
            'cupones_detalle': cupones_detalle,
        }


def anular_visita(*, visita_id, motivo, administrador, ahora=None):
    """Anula una visita conservando el registro y la auditoría."""
    ahora = ahora or timezone.now()
    if not motivo or not motivo.strip():
        raise ValueError('El motivo de la anulación es obligatorio.')
    with transaction.atomic():
        visita = models.RegistroActividad.objects.select_for_update().get(pk=visita_id)
        if visita.tipo != 'visita':
            raise ValueError('Solo se pueden anular registros de tipo visita.')
        if not visita.es_valida:
            return visita
        visita.es_valida = False
        visita.anulada_en = ahora
        visita.anulada_por = administrador
        visita.motivo_anulacion = motivo
        visita.save(update_fields=[
            'es_valida', 'anulada_en', 'anulada_por', 'motivo_anulacion',
        ])
        return visita
