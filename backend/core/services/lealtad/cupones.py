"""Adquisición y canje de cupones."""

import uuid
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction

from core import models
from core.services import notificaciones
from core.services.lealtad import puntos
from core.services.lealtad.errores import (
    AlianzaVencida,
    BeneficioNoAdquirible,
    ConflictoIdempotencia,
    ConfiguracionInvalida,
    CuponAjeno,
    CuponNoDisponible,
    CuponNoEncontrado,
    IdempotenciaInvalida,
    LimiteObtencionAlcanzado,
    NegocioInactivo,
    RecompensaInactiva,
    RecompensaVencida,
    SinStock,
    SucursalInactiva,
    SucursalInvalida,
    SucursalNoAutorizada,
    SucursalNoEncontrada,
    SucursalRequerida,
    SucursalesNoDisponibles,
)
from core.utils.tiempo import ahora_utc


def _normalizar_clave(clave):
    try:
        return str(uuid.UUID(str(clave)))
    except (TypeError, ValueError, AttributeError):
        raise IdempotenciaInvalida('La clave de idempotencia no es un UUID válido.')


def _validar_recompensa(recompensa, ahora):
    if not recompensa.status:
        raise RecompensaInactiva('La recompensa no está disponible en el catálogo.')
    if recompensa.negocio_id and not recompensa.negocio.status:
        raise NegocioInactivo('El negocio de la recompensa está inactivo.')
    if recompensa.dinamica_id:
        dinamica = recompensa.dinamica
        if not dinamica.status:
            raise RecompensaInactiva('La dinámica de la recompensa está inactiva.')
        if dinamica.fecha_inicio and dinamica.fecha_inicio > ahora:
            raise RecompensaVencida('La dinámica de la recompensa aún no inicia.')
        if dinamica.fecha_fin and dinamica.fecha_fin < ahora:
            raise RecompensaVencida('La dinámica de la recompensa ya finalizó.')
    if recompensa.alianza_id:
        alianza = recompensa.alianza
        if alianza.status != 'activa' or alianza.fecha_fin < ahora:
            raise AlianzaVencida('La alianza de la recompensa no está vigente.')
        # Corrección deliberada: el catálogo ya no publica alianzas futuras;
        # la adquisición directa tampoco debe permitirlas.
        if alianza.fecha_inicio > ahora:
            raise AlianzaVencida('La alianza de la recompensa aún no inicia.')
    if recompensa.cantidad_disponible is not None and recompensa.cantidad_disponible <= 0:
        raise SinStock('La recompensa no tiene existencias disponibles.')


def _validar_beneficio_puntos(usuario, recompensa, ahora):
    """Revalida una recompensa B bajo los bloqueos de saldo y recompensa.

    Importa los helpers de la modalidad A de forma diferida para evitar el
    ciclo ``alianzas -> cupones -> alianzas``.
    """
    from core.services.lealtad import alianzas as alianzas_lealtad

    if not getattr(settings, 'BENEFY_ALIANZAS_AB', False):
        raise BeneficioNoAdquirible(
            'La modalidad de beneficios con puntos no está habilitada.'
        )
    if recompensa.modalidad_alianza != 'puntos':
        raise BeneficioNoAdquirible(
            'El beneficio de alianza no se adquiere directamente con puntos.'
        )
    if recompensa.aprobacion_fuente != 'aprobada':
        raise BeneficioNoAdquirible(
            'El negocio que aporta los puntos aún no aprobó este beneficio.'
        )
    _validar_recompensa(recompensa, ahora)

    alianza = recompensa.alianza
    fuente = recompensa.negocio_fuente
    if fuente is None:
        raise ConfiguracionInvalida(
            'El beneficio de alianza no tiene un negocio fuente configurado.'
        )
    if not fuente.status:
        raise NegocioInactivo('El negocio que aporta los puntos está inactivo.')
    participantes = {alianza.negocio1_id, alianza.negocio2_id}
    if (
        recompensa.negocio_id not in participantes
        or fuente.pk not in participantes
        or fuente.pk == recompensa.negocio_id
    ):
        raise BeneficioNoAdquirible(
            'El beneficio no pertenece a los participantes de la alianza.'
        )
    if recompensa.campana_inicio and recompensa.campana_inicio > ahora:
        raise RecompensaVencida('La campaña del beneficio aún no inicia.')
    if recompensa.campana_fin and recompensa.campana_fin < ahora:
        raise RecompensaVencida('La campaña del beneficio ya finalizó.')
    if alianzas_lealtad._limite_alcanzado(usuario, recompensa, ahora):
        raise LimiteObtencionAlcanzado(
            'Ya alcanzaste el límite de obtenciones de este beneficio.'
        )


def _calcular_expiracion(recompensa, ahora):
    if recompensa.vigencia_dias:
        expiracion = ahora + timedelta(days=recompensa.vigencia_dias)
    elif recompensa.fecha_expiracion:
        expiracion = recompensa.fecha_expiracion
    else:
        raise ConfiguracionInvalida(
            'La recompensa no tiene una fecha o duración de vigencia configurada.'
        )
    if recompensa.dinamica_id and recompensa.dinamica.fecha_fin:
        expiracion = min(expiracion, recompensa.dinamica.fecha_fin)
    if recompensa.alianza_id:
        expiracion = min(expiracion, recompensa.alianza.fecha_fin)
    if expiracion <= ahora:
        raise RecompensaVencida('La vigencia de la recompensa ya terminó.')
    return expiracion


def _buscar_por_idempotencia(usuario, clave):
    return models.CuponUsuario.objects.select_related('recompensa').filter(
        usuario=usuario, clave_idempotencia=clave,
    ).first()


def adquirir_cupon(*, usuario, recompensa_id, clave_idempotencia, ahora=None):
    """Adquiere un cupón de forma atómica y con idempotencia por usuario."""
    ahora = ahora or ahora_utc()
    clave = _normalizar_clave(clave_idempotencia)

    if models.MovimientoPuntos.objects.filter(
        usuario=usuario, referencia=clave,
    ).exists():
        raise ConflictoIdempotencia(
            'La clave de idempotencia ya se usó para otra operación.'
        )

    existente = _buscar_por_idempotencia(usuario, clave)
    if existente:
        if existente.recompensa_id != int(recompensa_id):
            raise ConflictoIdempotencia(
                'La clave de idempotencia ya se usó para otra recompensa.'
            )
        return existente, False

    # Lectura previa sin bloqueo solo para decidir el orden de bloqueo. La
    # modalidad de un beneficio de alianza no es editable, así que no puede
    # cambiar entre esta lectura y el bloqueo de la fila. Todo ocurre dentro de
    # la misma transacción para que el bloqueo preventivo del saldo se retenga.
    try:
        with transaction.atomic():
            previa = models.Recompensa.objects.select_related(
                'negocio_fuente',
            ).filter(pk=recompensa_id).first()
            if previa is None:
                raise models.Recompensa.DoesNotExist
            if previa.modalidad_alianza == 'puntos':
                if not getattr(settings, 'BENEFY_ALIANZAS_AB', False):
                    raise BeneficioNoAdquirible(
                        'La modalidad de beneficios con puntos no está habilitada.'
                    )
                if previa.negocio_fuente_id is None:
                    raise ConfiguracionInvalida(
                        'El beneficio de alianza no tiene un negocio fuente configurado.'
                    )
                # Orden de bloqueo fijado: saldo del negocio fuente Y antes que
                # la recompensa X. Así la adquisición B comparte el orden de la
                # visita (saldo Y -> recompensa X) y no se produce un ciclo ABBA.
                puntos.bloquear_saldo(usuario, previa.negocio_fuente)

            recompensa = models.Recompensa.objects.select_for_update(
                of=('self',),
            ).select_related(
                'negocio', 'dinamica', 'alianza', 'negocio_fuente',
            ).get(pk=recompensa_id)

            # Segunda comprobación tras el bloqueo: otra petición pudo ganar.
            existente = _buscar_por_idempotencia(usuario, clave)
            if existente:
                if existente.recompensa_id != recompensa.pk:
                    raise ConflictoIdempotencia(
                        'La clave de idempotencia ya se usó para otra recompensa.'
                    )
                return existente, False

            if recompensa.modalidad_alianza == 'puntos':
                _validar_beneficio_puntos(usuario, recompensa, ahora)
                expiracion = _calcular_expiracion(recompensa, ahora)
                fuente = recompensa.negocio_fuente
                negocio = recompensa.negocio
                origen = 'alianza_puntos'
            else:
                if recompensa.modalidad_alianza == 'visita':
                    raise BeneficioNoAdquirible(
                        'Este beneficio de alianza se obtiene por visita, '
                        'no mediante adquisición directa.'
                    )
                _validar_recompensa(recompensa, ahora)
                expiracion = _calcular_expiracion(recompensa, ahora)
                negocio = recompensa.negocio or (
                    recompensa.dinamica.negocio if recompensa.dinamica_id else None
                )
                fuente = None
                origen = 'puntos'
            if negocio is None:
                raise ConfiguracionInvalida('La recompensa no tiene un negocio asociado.')

            if recompensa.cantidad_disponible is not None:
                recompensa.cantidad_disponible -= 1
                recompensa.save(update_fields=['cantidad_disponible'])

            datos_cupon = {
                'usuario': usuario,
                'recompensa': recompensa,
                'negocio': negocio,
                'status': 'disponible',
                'fecha_expiracion': expiracion,
                'titulo_beneficio': recompensa.titulo,
                'descripcion_beneficio': recompensa.descripcion,
                'tipo_beneficio': recompensa.tipo,
                'descuento_beneficio': recompensa.descuento,
                'condiciones_beneficio': recompensa.terminos_condiciones,
                'costo_pagado': recompensa.costo_desbloqueo,
                'clave_idempotencia': clave,
            }
            if origen == 'alianza_puntos':
                from core.services.lealtad.alianzas import _canje_snapshot

                datos_cupon.update(
                    origen=origen,
                    negocio_puntos_origen=fuente,
                    visita_origen=None,
                    canje_snapshot=_canje_snapshot(recompensa),
                )
            else:
                datos_cupon['origen'] = origen
            cupon = models.CuponUsuario.objects.create(**datos_cupon)

            if recompensa.costo_desbloqueo:
                negocio_puntos = fuente if origen == 'alianza_puntos' else negocio
                puntos.consumir_puntos(
                    usuario=usuario,
                    negocio=negocio_puntos,
                    cantidad=recompensa.costo_desbloqueo,
                    referencia=f'adquisicion:{clave}',
                    cupon=cupon,
                    descripcion=f'Adquisición de cupón: {recompensa.titulo}',
                    ahora=ahora,
                )

            notificaciones.notificar_cupon(
                usuario=usuario,
                negocio=negocio,
                cupon=cupon,
            )
            return cupon, True
    except IntegrityError:
        existente = _buscar_por_idempotencia(usuario, clave)
        if existente and existente.recompensa_id == int(recompensa_id):
            return existente, False
        raise


def _normalizar_sucursal_id(sucursal_id):
    if isinstance(sucursal_id, bool) or not isinstance(sucursal_id, (int, str)):
        raise SucursalInvalida('La sucursal no es válida.')
    try:
        sucursal_pk = int(sucursal_id.strip()) if isinstance(sucursal_id, str) else sucursal_id
    except (TypeError, ValueError):
        raise SucursalInvalida('La sucursal no es válida.') from None
    if sucursal_pk <= 0 or sucursal_pk > 9223372036854775807:
        raise SucursalInvalida('La sucursal no es válida.')
    return sucursal_pk


def _resolver_sucursal_actual(cupon, sucursal_id):
    """Comportamiento histórico: cualquier sucursal activa del emisor."""
    if sucursal_id is None:
        activas = list(
            models.Sucursal.objects.filter(
                negocio_id=cupon.negocio_id,
                status=True,
            ).order_by('pk')[:2]
        )
        return activas[0] if len(activas) == 1 else None

    sucursal_pk = _normalizar_sucursal_id(sucursal_id)
    sucursal = models.Sucursal.objects.filter(
        pk=sucursal_pk,
        negocio_id=cupon.negocio_id,
    ).first()
    if sucursal is None:
        raise SucursalNoEncontrada('La sucursal no existe.')
    if not sucursal.status:
        raise SucursalInactiva('La sucursal está inactiva.')
    return sucursal


def _sucursales_snapshot(cupon):
    """IDs congelados al emitir; cualquier estructura inválida falla cerrada."""
    snapshot = cupon.canje_snapshot
    if not isinstance(snapshot, dict):
        return None
    ids = []
    for fila in snapshot.get('sucursales') or []:
        if not isinstance(fila, dict):
            continue
        try:
            ids.append(int(fila.get('id')))
        except (TypeError, ValueError):
            continue
    return ids


def _resolver_sucursal_snapshot(cupon, sucursal_id):
    """Aplica el alcance congelado ``seleccionadas`` sin ampliarlo nunca."""
    ids = _sucursales_snapshot(cupon) or []
    if sucursal_id is None:
        activas = list(
            models.Sucursal.objects.filter(
                pk__in=ids,
                negocio_id=cupon.negocio_id,
                status=True,
            ).order_by('pk')[:2]
        )
        if not activas:
            raise SucursalesNoDisponibles(
                'Las sucursales autorizadas del cupón no están disponibles.'
            )
        if len(activas) > 1:
            raise SucursalRequerida(
                'Este cupón requiere que elijas una de sus sucursales autorizadas.'
            )
        return activas[0]

    sucursal_pk = _normalizar_sucursal_id(sucursal_id)
    if sucursal_pk not in ids:
        raise SucursalNoAutorizada(
            'La sucursal indicada no está autorizada para este cupón.'
        )
    sucursal = models.Sucursal.objects.filter(
        pk=sucursal_pk,
        negocio_id=cupon.negocio_id,
    ).first()
    if sucursal is None:
        raise SucursalNoEncontrada('La sucursal no existe.')
    if not sucursal.status:
        raise SucursalInactiva('La sucursal está inactiva.')
    return sucursal


def _resolver_sucursal_canje(cupon, sucursal_id):
    """Valida la sucursal explícita o la deduce solo si es única y está activa."""
    snapshot = cupon.canje_snapshot
    if snapshot is None:
        return _resolver_sucursal_actual(cupon, sucursal_id)
    if isinstance(snapshot, dict) and snapshot.get('ambito') == 'todas':
        return _resolver_sucursal_actual(cupon, sucursal_id)
    # ``seleccionadas`` (o un snapshot corrupto) siempre falla cerrado: no se
    # amplía el alcance a todas las sucursales del emisor.
    return _resolver_sucursal_snapshot(cupon, sucursal_id)


def canjear_cupon(*, usuario, cupon_uuid, sucursal_id=None, ahora=None):
    """Canje iniciado por el cliente. Consume el cupón de forma irreversible."""
    ahora = ahora or ahora_utc()
    try:
        cupon_uuid = uuid.UUID(str(cupon_uuid))
    except (TypeError, ValueError, AttributeError):
        raise CuponNoEncontrado('El cupón no existe.')

    # La expiración se persiste en su propia transacción, acotada al cupón y a
    # su propietario, para que el rechazo posterior no revierta el estado
    # 'vencido'. Nunca permite modificar cupones ajenos.
    expirar_cupones(usuario=usuario, cupon_uuid=cupon_uuid, ahora=ahora)

    try:
        with transaction.atomic():
            cupon = models.CuponUsuario.objects.select_for_update(
                of=('self',),
            ).select_related(
                'recompensa', 'negocio', 'negocio_puntos_origen',
                'visita_origen__negocio', 'recompensa__negocio_fuente',
            ).filter(uuid=cupon_uuid).first()
            if cupon is None:
                raise CuponNoEncontrado('El cupón no existe.')
            if cupon.usuario_id != usuario.pk:
                raise CuponAjeno('El cupón pertenece a otro usuario.')
            if cupon.status == 'vencido':
                raise CuponNoDisponible('El cupón está vencido.')
            if cupon.status != 'disponible':
                raise CuponNoDisponible('El cupón ya fue utilizado o anulado.')
            # Corrección deliberada: un negocio desactivado no debe validar
            # cupones ya emitidos. Los cupones históricos siguen consultables.
            if cupon.negocio_id and not cupon.negocio.status:
                raise NegocioInactivo('El negocio del cupón está inactivo.')
            if cupon.fecha_expiracion <= ahora:
                raise CuponNoDisponible('El cupón está vencido.')
            if models.Canje.objects.filter(cupon=cupon).exists():
                raise CuponNoDisponible('El cupón ya fue canjeado.')

            sucursal = _resolver_sucursal_canje(cupon, sucursal_id)

            token = uuid.uuid4()
            expira_en = ahora + timedelta(seconds=settings.CANJE_VALIDACION_SEGUNDOS)
            canje = models.Canje.objects.create(
                cupon=cupon,
                sucursal=sucursal,
                negocio=cupon.negocio,
                validado_por=None,
                origen='cliente',
                metodo='visual',
                token_validacion=token,
                expira_en=expira_en,
            )
            cupon.status = 'canjeado'
            cupon.save(update_fields=['status'])
            return canje, cupon
    except CuponNoDisponible:
        # Si la fecha venció entre la comprobación previa y el bloqueo, el
        # UPDATE condicional deja el estado persistido fuera de esta transacción.
        expirar_cupones(usuario=usuario, cupon_uuid=cupon_uuid, ahora=ahora)
        raise
    except IntegrityError:
        raise CuponNoDisponible('El cupón ya fue canjeado.') from None


def anular_cupon(*, cupon_uuid, motivo, administrador, ahora=None):
    """Anulación administrativa auditada. No devuelve puntos."""
    ahora = ahora or ahora_utc()
    if not motivo or not motivo.strip():
        raise ConfiguracionInvalida('El motivo de la anulación es obligatorio.')
    try:
        cupon_uuid = uuid.UUID(str(cupon_uuid))
    except (TypeError, ValueError, AttributeError):
        raise CuponNoEncontrado('El cupón no existe.')
    with transaction.atomic():
        cupon = models.CuponUsuario.objects.select_for_update().filter(
            uuid=cupon_uuid,
        ).first()
        if cupon is None:
            raise CuponNoEncontrado('El cupón no existe.')
        if cupon.status == 'anulado':
            return cupon
        cupon.status = 'anulado'
        cupon.anulada_en = ahora
        cupon.anulada_por = administrador
        cupon.motivo_anulacion = motivo
        cupon.save(update_fields=[
            'status', 'anulada_en', 'anulada_por', 'motivo_anulacion',
        ])
        canje = models.Canje.objects.select_for_update().filter(cupon=cupon).first()
        if canje is not None and not canje.anulado:
            canje.anulado = True
            canje.anulado_en = ahora
            canje.anulado_por = administrador
            canje.motivo_anulacion = motivo
            canje.save(update_fields=[
                'anulado', 'anulado_en', 'anulado_por', 'motivo_anulacion',
            ])
        return cupon


def expirar_cupones(*, usuario=None, negocio=None, cupon_uuid=None, ahora=None, dry_run=False):
    """Marca como vencidos los cupones disponibles cuya expiración ya pasó.

    Idempotente y transaccional. No genera movimientos de puntos ni devoluciones.
    Devuelve la cantidad de cupones marcados (o que se marcarían con dry_run).
    """
    ahora = ahora or ahora_utc()
    queryset = models.CuponUsuario.objects.filter(
        status='disponible',
        fecha_expiracion__isnull=False,
        fecha_expiracion__lte=ahora,
    )
    if usuario is not None:
        queryset = queryset.filter(usuario=usuario)
    if negocio is not None:
        queryset = queryset.filter(negocio=negocio)
    if cupon_uuid is not None:
        try:
            cupon_uuid = uuid.UUID(str(cupon_uuid))
        except (TypeError, ValueError, AttributeError):
            return 0
        queryset = queryset.filter(uuid=cupon_uuid)
    if dry_run:
        return queryset.count()
    # El UPDATE condicional es atómico: PostgreSQL reevalúa el WHERE tras el
    # bloqueo de fila, de modo que nunca pisa un cupón canjeado o anulado.
    with transaction.atomic():
        return queryset.update(status='vencido')
