"""Reglas de negocio para propuestas, aceptación y beneficios de alianzas."""

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException

from core import models, permissions
from core.services import planes


CAMPOS_EDITABLES_RECOMPENSA_ALIANZA = frozenset({
    'titulo',
    'descripcion',
    'terminos_condiciones',
    'frecuencia_obtencion',
    'maximo_por_cliente',
    'cantidad_disponible',
    'campana_inicio',
    'campana_fin',
    'ambito_canje',
    'sucursales_autorizadas',
    'status',
})

# La modalidad B permite ajustar la economía mientras la fuente no la apruebe.
CAMPOS_ECONOMICOS_RECOMPENSA_ALIANZA_B = frozenset({
    'negocio_fuente',
    'costo_desbloqueo',
    'tipo',
    'descuento',
    'terminos_condiciones',
    'frecuencia_obtencion',
    'maximo_por_cliente',
    'campana_inicio',
    'campana_fin',
    'ambito_canje',
    'sucursales_autorizadas',
})

CAMPOS_EDITABLES_RECOMPENSA_ALIANZA_B = (
    CAMPOS_EDITABLES_RECOMPENSA_ALIANZA
    | CAMPOS_ECONOMICOS_RECOMPENSA_ALIANZA_B
)

# Una vez aprobada, la economía queda congelada. Modalidad, negocio y alianza
# nunca se editan en un beneficio existente.
CAMPOS_INMUTABLES_RECOMPENSA_ALIANZA_B_APROBADA = (
    CAMPOS_ECONOMICOS_RECOMPENSA_ALIANZA_B
    | {'modalidad_alianza', 'negocio', 'alianza'}
)


class ErrorAlianza(APIException):
    """Error estable para que el portal pueda mostrar el motivo."""

    def __init__(self, detalle, codigo='alianza_invalida', status_code=400):
        self.status_code = status_code
        super().__init__(detail={'codigo': codigo, 'detalle': detalle})


def es_dueno(user, negocio):
    """Comprueba una membresía de dueño sin incluir al admin del sistema."""
    return models.UsuarioNegocio.objects.filter(
        usuario=user,
        negocio=negocio,
        rol_comercio='dueno',
        sucursal__isnull=True,
        status=True,
    ).exists()


def _validar_dueno(user, negocio):
    if not es_dueno(user, negocio):
        raise ErrorAlianza(
            'Solo el propietario del negocio puede administrar sus alianzas.',
            codigo='sin_permiso_alianza',
            status_code=403,
        )


def _validar_fechas(fecha_inicio, fecha_fin):
    if fecha_fin <= fecha_inicio:
        raise ErrorAlianza('La fecha de fin debe ser posterior a la fecha de inicio.')
    if fecha_fin <= timezone.now():
        raise ErrorAlianza('La fecha de fin de la alianza debe ser futura.')


def _validar_puede_proponer(negocio):
    if not planes.tiene_caracteristica(negocio, 'alianzas_proponer'):
        raise planes.LimitePlan(
            'El plan actual no permite enviar solicitudes de alianza. '
            'Puedes recibir y aceptar solicitudes dentro de tu cupo.'
        )


def _registrar_evento(alianza, accion, actor, detalle=''):
    return models.EventoAlianza.objects.create(
        alianza=alianza,
        accion=accion,
        actor=actor,
        actor_correo=getattr(actor, 'correo', '') or '',
        detalle=detalle,
    )


def puede_ver(user, alianza):
    if permissions.es_admin_sistema(user):
        return True
    return es_dueno(user, alianza.negocio1) or es_dueno(user, alianza.negocio2)


def listar_alianzas(*, usuario, negocio=None, vista=None):
    """Devuelve las alianzas visibles para el dueño o el admin."""
    queryset = models.Alianza.objects.select_related(
        'negocio1', 'negocio1__categoria', 'negocio2', 'negocio2__categoria',
        'creado_por', 'respondido_por',
    ).prefetch_related('recompensas', 'eventos__actor')

    if permissions.es_admin_sistema(usuario):
        if negocio is not None:
            queryset = queryset.filter(Q(negocio1=negocio) | Q(negocio2=negocio))
    else:
        negocios = permissions.negocios_administrados(usuario)
        if negocio is not None:
            if not negocios.filter(pk=negocio.pk).exists():
                raise ErrorAlianza(
                    'No tienes permisos para consultar las alianzas de este negocio.',
                    codigo='sin_permiso_alianza',
                    status_code=403,
                )
            queryset = queryset.filter(Q(negocio1=negocio) | Q(negocio2=negocio))
        else:
            queryset = queryset.filter(
                Q(negocio1__in=negocios) | Q(negocio2__in=negocios),
            )

    if negocio is not None and vista:
        if vista == 'recibidas':
            queryset = queryset.filter(negocio2=negocio, status='pendiente')
        elif vista == 'enviadas':
            queryset = queryset.filter(negocio1=negocio, status='pendiente')
        elif vista == 'activas':
            queryset = queryset.filter(
                Q(negocio1=negocio) | Q(negocio2=negocio),
                status='activa',
            )
        elif vista == 'historial':
            queryset = queryset.filter(
                Q(negocio1=negocio) | Q(negocio2=negocio),
                status__in=('rechazada', 'finalizada'),
            )
        else:
            raise ErrorAlianza('La vista de alianzas no es válida.')

    return queryset.distinct()


def detalle_alianza(*, usuario, alianza_id):
    alianza = models.Alianza.objects.select_related(
        'negocio1', 'negocio1__categoria', 'negocio2', 'negocio2__categoria',
        'creado_por', 'respondido_por',
    ).prefetch_related('recompensas', 'eventos__actor').filter(
        pk=alianza_id,
    ).first()
    if alianza is None:
        raise ErrorAlianza(
            'La alianza no existe.', codigo='alianza_no_encontrada', status_code=404,
        )
    if not puede_ver(usuario, alianza):
        raise ErrorAlianza(
            'No tienes permisos para consultar esta alianza.',
            codigo='sin_permiso_alianza',
            status_code=403,
        )
    return alianza


def descubrir_negocios(*, usuario, negocio, buscar='', categoria=None):
    """Directorio mínimo de negocios activos, sin datos privados."""
    _validar_dueno(usuario, negocio)
    if not negocio.status:
        raise ErrorAlianza('El negocio debe estar activo para buscar alianzas.')

    excluidos = models.Alianza.objects.filter(
        status__in=('pendiente', 'activa'),
        fecha_fin__gte=timezone.now(),
    ).filter(
        Q(negocio1=negocio) | Q(negocio2=negocio),
    ).values_list('negocio1_id', 'negocio2_id')
    ids_excluidos = {negocio.pk}
    for negocio1_id, negocio2_id in excluidos:
        ids_excluidos.add(negocio1_id)
        ids_excluidos.add(negocio2_id)

    queryset = models.Negocio.objects.filter(status=True).exclude(
        pk__in=ids_excluidos,
    ).select_related('categoria')
    if buscar:
        queryset = queryset.filter(
            Q(nombre__icontains=buscar)
            | Q(descripcion__icontains=buscar)
            | Q(direccion__icontains=buscar)
            | Q(categoria__nombre__icontains=buscar)
        )
    if categoria is not None:
        queryset = queryset.filter(categoria=categoria)
    return queryset.order_by('nombre')[:50]


@transaction.atomic
def crear_solicitud(
    *, usuario, negocio_origen, negocio_destino, condicion_participacion,
    fecha_inicio, fecha_fin,
):
    _validar_dueno(usuario, negocio_origen)
    if not negocio_origen.status:
        raise ErrorAlianza('El negocio que propone la alianza debe estar activo.')
    if not negocio_destino.status:
        raise ErrorAlianza('El negocio destinatario debe estar activo.')
    if negocio_origen.pk == negocio_destino.pk:
        raise ErrorAlianza('Un negocio no puede crear una alianza consigo mismo.')
    condicion_participacion = (condicion_participacion or '').strip()
    if not condicion_participacion:
        raise ErrorAlianza('La condición de participación no puede estar vacía.')
    _validar_fechas(fecha_inicio, fecha_fin)

    # Bloquear ambos negocios serializa la propuesta con cambios de plan y
    # evita propuestas duplicadas concurrentes.
    list(models.Negocio.objects.select_for_update().filter(
        pk__in=(negocio_origen.pk, negocio_destino.pk),
    ).order_by('pk'))
    _validar_puede_proponer(negocio_origen)

    existente = models.Alianza.objects.select_for_update().filter(
        status__in=('pendiente', 'activa'),
        fecha_fin__gte=timezone.now(),
    ).filter(
        Q(negocio1=negocio_origen, negocio2=negocio_destino)
        | Q(negocio1=negocio_destino, negocio2=negocio_origen),
    ).exists()
    if existente:
        raise ErrorAlianza(
            'Ya existe una solicitud pendiente o una alianza activa con este negocio.',
            codigo='alianza_duplicada',
            status_code=409,
        )

    alianza = models.Alianza.objects.create(
        negocio1=negocio_origen,
        negocio2=negocio_destino,
        condicion_participacion=condicion_participacion,
        status='pendiente',
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        creado_por=usuario,
    )
    _registrar_evento(
        alianza, 'solicitud', usuario,
        f'Propuesta enviada a {negocio_destino.nombre}.',
    )
    return alianza


@transaction.atomic
def responder_solicitud(*, usuario, alianza_id, aceptar, ahora=None):
    ahora = ahora or timezone.now()
    alianza = models.Alianza.objects.select_for_update().select_related(
        'negocio1', 'negocio2',
    ).filter(pk=alianza_id).first()
    if alianza is None:
        raise ErrorAlianza(
            'La alianza no existe.', codigo='alianza_no_encontrada', status_code=404,
        )
    _validar_dueno(usuario, alianza.negocio2)
    if alianza.status != 'pendiente':
        raise ErrorAlianza(
            'Esta solicitud ya fue respondida.',
            codigo='alianza_ya_respondida',
            status_code=409,
        )
    if not alianza.negocio1.status or not alianza.negocio2.status:
        raise ErrorAlianza(
            'Ambos negocios deben estar activos para aceptar la alianza.',
            codigo='negocio_inactivo',
            status_code=409,
        )
    if aceptar and not (
        planes.tiene_caracteristica(alianza.negocio1, 'alianzas')
        and planes.tiene_caracteristica(alianza.negocio2, 'alianzas')
    ):
        raise planes.LimitePlan(
            'El plan actual de uno de los negocios no permite participar en alianzas.'
        )
    if alianza.fecha_fin <= ahora:
        raise ErrorAlianza(
            'La vigencia propuesta ya terminó.', codigo='alianza_vencida',
            status_code=409,
        )

    if aceptar:
        planes.verificar_capacidad_alianza(
            alianza.negocio1, alianza.negocio2,
        )
        duplicada = models.Alianza.objects.filter(
            status__in=('pendiente', 'activa'),
            fecha_fin__gte=ahora,
        ).filter(
            Q(negocio1=alianza.negocio1, negocio2=alianza.negocio2)
            | Q(negocio1=alianza.negocio2, negocio2=alianza.negocio1),
        ).exclude(pk=alianza.pk).exists()
        if duplicada:
            raise ErrorAlianza(
                'Ya existe otra solicitud pendiente o alianza activa con este negocio.',
                codigo='alianza_duplicada',
                status_code=409,
            )
        alianza.status = 'activa'
    else:
        alianza.status = 'rechazada'

    alianza.fecha_respuesta = ahora
    alianza.respondido_por = usuario
    alianza.save(update_fields=[
        'status', 'fecha_respuesta', 'respondido_por',
    ])
    _registrar_evento(
        alianza,
        'aceptacion' if aceptar else 'rechazo',
        usuario,
        'La alianza quedó activa.' if aceptar else 'La solicitud fue rechazada.',
    )
    return alianza


@transaction.atomic
def finalizar_alianza(*, usuario, alianza_id, ahora=None):
    ahora = ahora or timezone.now()
    alianza = models.Alianza.objects.select_for_update().select_related(
        'negocio1', 'negocio2',
    ).filter(pk=alianza_id).first()
    if alianza is None:
        raise ErrorAlianza(
            'La alianza no existe.', codigo='alianza_no_encontrada', status_code=404,
        )
    if not (
        es_dueno(usuario, alianza.negocio1)
        or es_dueno(usuario, alianza.negocio2)
    ):
        raise ErrorAlianza(
            'Solo los propietarios de la alianza pueden finalizarla.',
            codigo='sin_permiso_alianza',
            status_code=403,
        )
    if alianza.status != 'activa':
        raise ErrorAlianza(
            'Solo una alianza activa puede finalizarse.',
            codigo='alianza_no_activa',
            status_code=409,
        )

    alianza.status = 'finalizada'
    alianza.save(update_fields=['status'])
    _registrar_evento(
        alianza, 'finalizacion', usuario,
        'La alianza se marcó como finalizada; sus beneficios dejan de estar vigentes.',
    )
    # No se eliminan las recompensas: el catálogo ya las oculta cuando la
    # alianza no está activa y se conserva el historial de cupones emitidos.
    return alianza


def _otro_participante(alianza, negocio):
    if negocio.pk == alianza.negocio1_id:
        return alianza.negocio2
    if negocio.pk == alianza.negocio2_id:
        return alianza.negocio1
    return None


def _validar_sucursales_emisor(emisor, sucursales):
    if any(sucursal.pk is None for sucursal in sucursales):
        raise ErrorAlianza('Una de las sucursales indicadas no es válida.')
    ids = {sucursal.pk for sucursal in sucursales}
    if not ids:
        return
    if models.Sucursal.objects.filter(
        pk__in=ids, negocio=emisor,
    ).count() != len(ids):
        raise ErrorAlianza(
            'Todas las sucursales autorizadas deben pertenecer al negocio emisor.',
            codigo='sucursal_invalida',
        )


def _validar_campana(alianza, datos):
    inicio = datos.get('campana_inicio')
    fin = datos.get('campana_fin')
    if inicio is not None and fin is not None and inicio >= fin:
        raise ErrorAlianza(
            'La campaña debe iniciar antes de su fecha de fin.',
            codigo='campana_invalida',
        )
    if inicio is not None and inicio < alianza.fecha_inicio:
        raise ErrorAlianza(
            'La campaña no puede iniciar antes que la alianza.',
            codigo='campana_invalida',
        )
    if fin is not None and fin > alianza.fecha_fin:
        raise ErrorAlianza(
            'La campaña no puede terminar después de la alianza.',
            codigo='campana_invalida',
        )


def _validar_campos_beneficio(alianza, emisor, datos, sucursales):
    """Reglas compartidas de frecuencia, stock, alcance y campaña."""
    frecuencia = datos.get('frecuencia_obtencion', 'unica')
    if frecuencia not in dict(models.FRECUENCIAS_OBTENCION):
        raise ErrorAlianza(
            'La frecuencia de obtención no es válida.',
            codigo='configuracion_invalida',
        )
    maximo = datos.get('maximo_por_cliente')
    if maximo is not None and maximo <= 0:
        raise ErrorAlianza(
            'El máximo por cliente debe ser mayor que cero.',
            codigo='configuracion_invalida',
        )
    stock = datos.get('cantidad_disponible')
    if stock is not None and stock < 0:
        raise ErrorAlianza(
            'Las existencias no pueden ser negativas.',
            codigo='configuracion_invalida',
        )
    ambito = datos.get('ambito_canje', 'todas')
    if ambito not in dict(models.AMBITOS_CANJE):
        raise ErrorAlianza(
            'El ámbito de canje no es válido.',
            codigo='configuracion_invalida',
        )
    if ambito == 'seleccionadas':
        if not sucursales:
            raise ErrorAlianza(
                'Selecciona al menos una sucursal autorizada.',
                codigo='sucursal_invalida',
            )
        _validar_sucursales_emisor(emisor, sucursales)
    elif sucursales:
        raise ErrorAlianza(
            'Con ámbito de todas las sucursales no debes indicar sucursales autorizadas.',
            codigo='sucursal_invalida',
        )
    _validar_campana(alianza, datos)


def _validar_beneficio_visita(alianza, emisor, datos, sucursales):
    fuente = datos.get('negocio_fuente')
    if fuente is None:
        raise ErrorAlianza(
            'Indica el negocio que origina la visita.',
            codigo='negocio_fuente_invalido',
        )
    otro = _otro_participante(alianza, emisor)
    if otro is None or fuente.pk != otro.pk:
        raise ErrorAlianza(
            'El negocio fuente debe ser el otro participante de la alianza.',
            codigo='negocio_fuente_invalido',
        )
    if not fuente.status:
        raise ErrorAlianza(
            'El negocio fuente debe estar activo.',
            codigo='negocio_fuente_invalido',
            status_code=409,
        )
    _validar_campos_beneficio(alianza, emisor, datos, sucursales)


def _validar_beneficio_puntos(alianza, emisor, datos, sucursales):
    fuente = datos.get('negocio_fuente')
    if fuente is None:
        raise ErrorAlianza(
            'Indica el negocio que aporta los puntos.',
            codigo='negocio_fuente_invalido',
        )
    otro = _otro_participante(alianza, emisor)
    if otro is None or fuente.pk != otro.pk:
        raise ErrorAlianza(
            'El negocio que aporta los puntos debe ser el otro participante de la alianza.',
            codigo='negocio_fuente_invalido',
        )
    if not fuente.status:
        raise ErrorAlianza(
            'El negocio que aporta los puntos debe estar activo.',
            codigo='negocio_fuente_invalido',
            status_code=409,
        )
    costo = datos.get('costo_desbloqueo')
    if costo is None or costo <= 0:
        raise ErrorAlianza(
            'El costo en puntos debe ser mayor que cero.',
            codigo='configuracion_invalida',
        )
    _validar_tipo_descuento(
        datos.get('tipo', 'gratis'),
        datos.get('descuento'),
    )
    _validar_campos_beneficio(alianza, emisor, datos, sucursales)


@transaction.atomic
def crear_recompensa(*, usuario, alianza, negocio, datos):
    if not puede_ver(usuario, alianza):
        raise ErrorAlianza(
            'No tienes permisos para administrar los beneficios de esta alianza.',
            codigo='sin_permiso_alianza',
            status_code=403,
        )
    if negocio.pk not in (alianza.negocio1_id, alianza.negocio2_id):
        raise ErrorAlianza('El beneficio debe pertenecer a uno de los negocios de la alianza.')
    _validar_dueno(usuario, negocio)
    if not planes.tiene_caracteristica(negocio, 'alianzas'):
        raise planes.LimitePlan(
            'El plan actual no permite administrar beneficios de alianza.'
        )
    ahora = timezone.now()
    if (
        alianza.status != 'activa'
        or alianza.fecha_inicio > ahora
        or alianza.fecha_fin <= ahora
    ):
        raise ErrorAlianza(
            'Solo puedes agregar beneficios a una alianza activa y vigente.',
            codigo='alianza_no_activa',
            status_code=409,
        )
    planes.verificar_capacidad(negocio, 'recompensas')
    datos = dict(datos)
    datos.pop('alianza', None)
    datos.pop('negocio', None)
    sucursales = list(datos.pop('sucursales_autorizadas', None) or [])
    modalidad = datos.get('modalidad_alianza')
    if modalidad == 'puntos':
        if not getattr(settings, 'BENEFY_ALIANZAS_AB', False):
            raise ErrorAlianza(
                'La modalidad de beneficios con puntos no está habilitada.',
                codigo='funcionalidad_no_disponible',
                status_code=403,
            )
        _validar_beneficio_puntos(alianza, negocio, datos, sucursales)
        datos['aprobacion_fuente'] = 'pendiente'
        datos['aprobado_por'] = None
        datos['fecha_aprobacion'] = None
    elif modalidad == 'visita':
        if not getattr(settings, 'BENEFY_ALIANZAS_AB', False):
            raise ErrorAlianza(
                'La modalidad de beneficios por visita no está habilitada.',
                codigo='funcionalidad_no_disponible',
                status_code=403,
            )
        _validar_beneficio_visita(alianza, negocio, datos, sucursales)
        datos['costo_desbloqueo'] = 0
        datos['aprobacion_fuente'] = 'no_requerida'
    recompensa = models.Recompensa.objects.create(
        alianza=alianza,
        negocio=negocio,
        **datos,
    )
    if (
        modalidad in ('visita', 'puntos')
        and recompensa.ambito_canje == 'seleccionadas'
    ):
        recompensa.sucursales_autorizadas.set(sucursales)
    _registrar_evento(
        alianza, 'recompensa', usuario,
        f'Beneficio “{recompensa.titulo}” agregado para {negocio.nombre}.',
    )
    return recompensa


def _validar_tipo_descuento(tipo, descuento):
    if tipo not in dict(models.TIPOS_RECOMPENSAS):
        raise ErrorAlianza(
            'El tipo de beneficio no es válido.',
            codigo='configuracion_invalida',
        )
    if tipo == 'descuento':
        if descuento is None or descuento <= 0 or descuento > 100:
            raise ErrorAlianza(
                'El descuento porcentual debe ser mayor que cero y no superar 100.',
                codigo='configuracion_invalida',
            )
    elif tipo == 'descuento_fijo':
        if descuento is None or descuento <= 0:
            raise ErrorAlianza(
                'El descuento fijo debe ser mayor que cero.',
                codigo='configuracion_invalida',
            )
    elif descuento is not None:
        raise ErrorAlianza(
            'Un beneficio gratis no debe especificar un descuento.',
            codigo='configuracion_invalida',
        )


def _validar_edicion_beneficio_puntos(recompensa, datos, sucursales):
    """Valida una edición parcial B combinando datos nuevos y actuales."""
    alianza = recompensa.alianza
    fuente = datos.get('negocio_fuente', recompensa.negocio_fuente)
    if fuente is None:
        raise ErrorAlianza(
            'Indica el negocio que aporta los puntos.',
            codigo='negocio_fuente_invalido',
        )
    otro = _otro_participante(alianza, recompensa.negocio)
    if otro is None or fuente.pk != otro.pk:
        raise ErrorAlianza(
            'El negocio que aporta los puntos debe ser el otro participante de la alianza.',
            codigo='negocio_fuente_invalido',
        )
    if not fuente.status:
        raise ErrorAlianza(
            'El negocio que aporta los puntos debe estar activo.',
            codigo='negocio_fuente_invalido',
            status_code=409,
        )
    costo = datos.get('costo_desbloqueo', recompensa.costo_desbloqueo)
    if costo is None or costo <= 0:
        raise ErrorAlianza(
            'El costo en puntos debe ser mayor que cero.',
            codigo='configuracion_invalida',
        )
    _validar_tipo_descuento(
        datos.get('tipo', recompensa.tipo),
        datos.get('descuento', recompensa.descuento),
    )
    ambito = datos.get('ambito_canje', recompensa.ambito_canje)
    if sucursales is None:
        sucursales = (
            list(recompensa.sucursales_autorizadas.all())
            if ambito == 'seleccionadas'
            else []
        )
    _validar_campos_beneficio(
        alianza,
        recompensa.negocio,
        {
            'frecuencia_obtencion': datos.get(
                'frecuencia_obtencion', recompensa.frecuencia_obtencion,
            ),
            'maximo_por_cliente': datos.get(
                'maximo_por_cliente', recompensa.maximo_por_cliente,
            ),
            'cantidad_disponible': datos.get(
                'cantidad_disponible', recompensa.cantidad_disponible,
            ),
            'ambito_canje': ambito,
            'campana_inicio': datos.get(
                'campana_inicio', recompensa.campana_inicio,
            ),
            'campana_fin': datos.get(
                'campana_fin', recompensa.campana_fin,
            ),
        },
        sucursales,
    )


@transaction.atomic
def actualizar_recompensa_alianza(*, usuario, recompensa_id, datos):
    """Edita un beneficio A/B con bloqueo, validación y evento de auditoría."""
    recompensa = models.Recompensa.objects.select_for_update(
        of=('self',),
    ).select_related(
        'negocio', 'negocio_fuente', 'alianza',
    ).filter(pk=recompensa_id).first()
    if (
        recompensa is None
        or recompensa.modalidad_alianza not in ('visita', 'puntos')
    ):
        raise ErrorAlianza(
            'El beneficio de alianza no existe.',
            codigo='recompensa_no_encontrada',
            status_code=404,
        )
    _validar_dueno(usuario, recompensa.negocio)
    es_puntos = recompensa.modalidad_alianza == 'puntos'

    datos = dict(datos)
    permitidos = (
        CAMPOS_EDITABLES_RECOMPENSA_ALIANZA_B
        if es_puntos
        else CAMPOS_EDITABLES_RECOMPENSA_ALIANZA
    )
    no_permitidos = set(datos) - permitidos
    if no_permitidos:
        raise ErrorAlianza(
            'Campos no editables: ' + ', '.join(sorted(no_permitidos)) + '.',
            codigo='campo_inmutable',
        )
    if es_puntos and recompensa.aprobacion_fuente == 'aprobada':
        inmutables = (
            set(datos) & CAMPOS_INMUTABLES_RECOMPENSA_ALIANZA_B_APROBADA
        )
        if inmutables:
            raise ErrorAlianza(
                'Campos no editables tras la aprobación: '
                + ', '.join(sorted(inmutables)) + '.',
                codigo='campo_inmutable',
            )
    hubo_cambios = bool(datos)

    # La desactivación de seguridad se permite siempre, incluso con el flag
    # apagado, y es idempotente (no duplica el evento si ya estaba inactiva).
    solo_desactiva = set(datos) <= {'status'} and datos.get('status') is False
    if solo_desactiva:
        if recompensa.status:
            recompensa.status = False
            recompensa.save(update_fields=['status'])
            _registrar_evento(
                recompensa.alianza,
                'beneficio_desactivado',
                usuario,
                f'Beneficio “{recompensa.titulo}” desactivado.',
            )
        return recompensa

    # Con el flag apagado cualquier otra escritura (incluida una reactivación)
    # exige la funcionalidad habilitada.
    if not getattr(settings, 'BENEFY_ALIANZAS_AB', False):
        raise ErrorAlianza(
            'La modalidad de beneficios por '
            + ('puntos' if es_puntos else 'visita')
            + ' no está habilitada.',
            codigo='funcionalidad_no_disponible',
            status_code=403,
        )

    alianza = recompensa.alianza
    sucursales = datos.pop('sucursales_autorizadas', None)
    if sucursales is not None:
        sucursales = list(sucursales)

    if es_puntos:
        _validar_edicion_beneficio_puntos(recompensa, datos, sucursales)
    else:
        if 'frecuencia_obtencion' in datos and (
            datos['frecuencia_obtencion'] not in dict(models.FRECUENCIAS_OBTENCION)
        ):
            raise ErrorAlianza(
                'La frecuencia de obtención no es válida.',
                codigo='configuracion_invalida',
            )
        if 'ambito_canje' in datos and (
            datos['ambito_canje'] not in dict(models.AMBITOS_CANJE)
        ):
            raise ErrorAlianza(
                'El ámbito de canje no es válido.',
                codigo='configuracion_invalida',
            )
        maximo = datos.get('maximo_por_cliente')
        if maximo is not None and maximo <= 0:
            raise ErrorAlianza(
                'El máximo por cliente debe ser mayor que cero.',
                codigo='configuracion_invalida',
            )
        stock = datos.get('cantidad_disponible')
        if stock is not None and stock < 0:
            raise ErrorAlianza(
                'Las existencias no pueden ser negativas.',
                codigo='configuracion_invalida',
            )

        _validar_campana(alianza, {
            'campana_inicio': datos.get('campana_inicio', recompensa.campana_inicio),
            'campana_fin': datos.get('campana_fin', recompensa.campana_fin),
        })

        if sucursales is not None:
            _validar_sucursales_emisor(recompensa.negocio, sucursales)
        ambito = datos.get('ambito_canje', recompensa.ambito_canje)
        if ambito == 'seleccionadas':
            efectivas = (
                sucursales if sucursales is not None
                else list(recompensa.sucursales_autorizadas.all())
            )
            if not efectivas:
                raise ErrorAlianza(
                    'Selecciona al menos una sucursal autorizada.',
                    codigo='sucursal_invalida',
                )
        elif sucursales:
            raise ErrorAlianza(
                'Con ámbito de todas las sucursales no debes indicar sucursales autorizadas.',
                codigo='sucursal_invalida',
            )

    nuevo_status = datos.get('status', recompensa.status)
    estaba_activa = recompensa.status
    if not recompensa.status and nuevo_status:
        planes.verificar_capacidad(
            recompensa.negocio,
            'recompensas',
            excluir_ids=[recompensa.pk],
            accion='reactivar',
        )

    # Una edición de un borrador rechazado o revocado exige nueva aprobación.
    requiere_reaprobacion = (
        es_puntos
        and hubo_cambios
        and recompensa.aprobacion_fuente in ('rechazada', 'revocada')
    )
    if requiere_reaprobacion:
        datos['aprobacion_fuente'] = 'pendiente'
        datos['aprobado_por'] = None
        datos['fecha_aprobacion'] = None

    for campo, valor in datos.items():
        setattr(recompensa, campo, valor)
    if datos:
        recompensa.save(update_fields=list(datos))
    if sucursales is not None:
        recompensa.sucursales_autorizadas.set(sucursales)

    desactivado = datos.get('status') is False
    if desactivado and not estaba_activa:
        # Desactivación idempotente: ya estaba inactiva, no se duplica el evento.
        return recompensa
    _registrar_evento(
        alianza,
        'beneficio_desactivado' if desactivado else 'beneficio_editado',
        usuario,
        (
            f'Beneficio “{recompensa.titulo}” desactivado.'
            if desactivado
            else (
                f'Beneficio “{recompensa.titulo}” actualizado; '
                'requiere nueva aprobación.'
                if requiere_reaprobacion
                else f'Beneficio “{recompensa.titulo}” actualizado.'
            )
        ),
    )
    return recompensa


def _recompensa_puntos_bloqueada(recompensa_id):
    recompensa = models.Recompensa.objects.select_for_update(
        of=('self',),
    ).select_related(
        'negocio', 'negocio_fuente', 'alianza',
    ).filter(pk=recompensa_id).first()
    if recompensa is None or recompensa.modalidad_alianza != 'puntos':
        raise ErrorAlianza(
            'El beneficio de alianza no existe.',
            codigo='recompensa_no_encontrada',
            status_code=404,
        )
    return recompensa


def _validar_dueno_fuente(usuario, recompensa):
    fuente = recompensa.negocio_fuente
    if fuente is None:
        raise ErrorAlianza(
            'El beneficio de alianza no tiene un negocio fuente configurado.',
            codigo='configuracion_invalida',
            status_code=409,
        )
    # Solo el dueño ACTIVO del negocio que aporta los puntos aprueba, rechaza
    # o revoca. Ni el emisor ni el admin del sistema pasan por esta vía.
    _validar_dueno(usuario, fuente)


@transaction.atomic
def aprobar_recompensa_alianza(*, usuario, recompensa_id, ahora=None):
    """Aprueba un beneficio B pendiente; bloquea la misma fila que la compra."""
    ahora = ahora or timezone.now()
    recompensa = _recompensa_puntos_bloqueada(recompensa_id)
    _validar_dueno_fuente(usuario, recompensa)
    if recompensa.aprobacion_fuente != 'pendiente':
        raise ErrorAlianza(
            'Solo un beneficio pendiente puede aprobarse.',
            codigo='aprobacion_invalida',
            status_code=409,
        )
    recompensa.aprobacion_fuente = 'aprobada'
    recompensa.aprobado_por = usuario
    recompensa.fecha_aprobacion = ahora
    recompensa.save(update_fields=[
        'aprobacion_fuente', 'aprobado_por', 'fecha_aprobacion',
    ])
    _registrar_evento(
        recompensa.alianza,
        'beneficio_aprobado',
        usuario,
        f'Beneficio “{recompensa.titulo}” aprobado por {recompensa.negocio_fuente.nombre}.',
    )
    return recompensa


@transaction.atomic
def rechazar_recompensa_alianza(*, usuario, recompensa_id, ahora=None):
    """Rechaza un beneficio B pendiente; los cupones emitidos no se tocan."""
    ahora = ahora or timezone.now()
    recompensa = _recompensa_puntos_bloqueada(recompensa_id)
    _validar_dueno_fuente(usuario, recompensa)
    if recompensa.aprobacion_fuente != 'pendiente':
        raise ErrorAlianza(
            'Solo un beneficio pendiente puede rechazarse.',
            codigo='aprobacion_invalida',
            status_code=409,
        )
    recompensa.aprobacion_fuente = 'rechazada'
    recompensa.aprobado_por = None
    recompensa.fecha_aprobacion = None
    recompensa.save(update_fields=[
        'aprobacion_fuente', 'aprobado_por', 'fecha_aprobacion',
    ])
    _registrar_evento(
        recompensa.alianza,
        'beneficio_rechazado',
        usuario,
        f'Beneficio “{recompensa.titulo}” rechazado por {recompensa.negocio_fuente.nombre}.',
    )
    return recompensa


@transaction.atomic
def revocar_recompensa_alianza(*, usuario, recompensa_id, ahora=None):
    """Revoca un beneficio B aprobado y bloquea nuevas adquisiciones.

    La revocación comparte el bloqueo de la recompensa con la adquisición, de
    modo que ambas operaciones se serializan. Los cupones ya emitidos siguen
    siendo canjeables: no se anulan ni se les devuelven puntos.
    """
    ahora = ahora or timezone.now()
    recompensa = _recompensa_puntos_bloqueada(recompensa_id)
    _validar_dueno_fuente(usuario, recompensa)
    if recompensa.aprobacion_fuente != 'aprobada':
        raise ErrorAlianza(
            'Solo un beneficio aprobado puede revocarse.',
            codigo='aprobacion_invalida',
            status_code=409,
        )
    recompensa.aprobacion_fuente = 'revocada'
    recompensa.save(update_fields=['aprobacion_fuente'])
    _registrar_evento(
        recompensa.alianza,
        'beneficio_revocado',
        usuario,
        f'Beneficio “{recompensa.titulo}” revocado por {recompensa.negocio_fuente.nombre}.',
    )
    return recompensa


@transaction.atomic
def desactivar_recompensa_alianza(*, usuario, recompensa_id):
    """Desactiva sin borrar cualquier beneficio de alianza, con auditoría.

    Se usa desde el DELETE genérico para impedir el borrado físico de beneficios
    de alianza. Es idempotente y no depende del flag BENEFY_ALIANZAS_AB.
    """
    recompensa = models.Recompensa.objects.select_for_update(
        of=('self',),
    ).select_related(
        'negocio', 'alianza',
    ).filter(pk=recompensa_id).first()
    if recompensa is None or recompensa.alianza_id is None:
        raise ErrorAlianza(
            'El beneficio de alianza no existe.',
            codigo='recompensa_no_encontrada',
            status_code=404,
        )
    _validar_dueno(usuario, recompensa.negocio)
    if not recompensa.status:
        return recompensa
    recompensa.status = False
    recompensa.save(update_fields=['status'])
    _registrar_evento(
        recompensa.alianza,
        'beneficio_desactivado',
        usuario,
        f'Beneficio “{recompensa.titulo}” desactivado.',
    )
    return recompensa
