"""Serializers de los endpoints transaccionales de lealtad."""

from django.utils import timezone
from rest_framework import serializers

from core import models


class RegistrarVisitaSerializer(serializers.Serializer):
    qr_uuid = serializers.UUIDField()
    metodo_validacion = serializers.ChoiceField(
        choices=('qr', 'nfc'), default='qr', required=False,
    )


class ResolverVisitaSerializer(serializers.Serializer):
    qr_uuid = serializers.UUIDField()


class NegocioQrSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Negocio
        fields = ['id', 'nombre', 'logo_url']


class SucursalQrSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Sucursal
        fields = ['id', 'nombre']


class AdquirirCuponSerializer(serializers.Serializer):
    recompensa = serializers.IntegerField(min_value=1)
    clave_idempotencia = serializers.UUIDField()


class CanjearCuponSerializer(serializers.Serializer):
    sucursal = serializers.IntegerField(
        min_value=1, max_value=9223372036854775807, required=False,
    )


class AjustePuntosSerializer(serializers.Serializer):
    usuario = serializers.IntegerField(min_value=1)
    negocio = serializers.IntegerField(min_value=1)
    cantidad = serializers.IntegerField()
    motivo = serializers.CharField(max_length=255)
    clave_idempotencia = serializers.UUIDField()

    def validate_cantidad(self, value):
        if value == 0:
            raise serializers.ValidationError('El ajuste no puede ser cero.')
        return value


class MotivoSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=500)


class NegocioResumenMixin:
    """Métodos públicos del negocio para evitar consultas adicionales del móvil."""

    def get_negocio_nombre(self, obj):
        return obj.negocio.nombre if obj.negocio_id else None

    def get_negocio_slug(self, obj):
        return obj.negocio.slug if obj.negocio_id else None

    def get_negocio_logo_url(self, obj):
        return obj.negocio.logo_url if obj.negocio_id else None


class VisitaResumenSerializer(NegocioResumenMixin, serializers.ModelSerializer):
    negocio_nombre = serializers.SerializerMethodField()
    negocio_slug = serializers.SerializerMethodField()
    negocio_logo_url = serializers.SerializerMethodField()
    sucursal_nombre = serializers.SerializerMethodField()

    class Meta:
        model = models.RegistroActividad
        fields = [
            'id', 'usuario', 'negocio', 'negocio_nombre', 'negocio_slug',
            'negocio_logo_url', 'sucursal', 'sucursal_nombre',
            'metodo_validacion', 'tipo', 'fecha', 'fecha_negocio', 'es_valida',
        ]

    def get_sucursal_nombre(self, obj):
        return obj.sucursal.nombre if obj.sucursal_id else None


class SaldoPuntosSerializer(NegocioResumenMixin, serializers.ModelSerializer):
    negocio_nombre = serializers.SerializerMethodField()
    negocio_slug = serializers.SerializerMethodField()
    negocio_logo_url = serializers.SerializerMethodField()

    class Meta:
        model = models.SaldoPuntos
        fields = [
            'negocio', 'negocio_nombre', 'negocio_slug', 'negocio_logo_url',
            'saldo_actual', 'fecha_actualizacion',
        ]


class LotePuntosSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.LotePuntos
        fields = [
            'id', 'negocio', 'dinamica', 'origen', 'cantidad_otorgada',
            'cantidad_disponible', 'fecha_otorgamiento', 'fecha_expiracion',
        ]


class MovimientoPuntosSerializer(NegocioResumenMixin, serializers.ModelSerializer):
    negocio_nombre = serializers.SerializerMethodField()
    negocio_slug = serializers.SerializerMethodField()
    negocio_logo_url = serializers.SerializerMethodField()

    class Meta:
        model = models.MovimientoPuntos
        fields = [
            'id', 'negocio', 'negocio_nombre', 'negocio_slug',
            'negocio_logo_url', 'lote', 'cupon', 'tipo', 'cantidad',
            'referencia', 'descripcion', 'fecha',
        ]


class CicloTarjetaSerializer(NegocioResumenMixin, serializers.ModelSerializer):
    negocio_nombre = serializers.SerializerMethodField()
    negocio_slug = serializers.SerializerMethodField()
    negocio_logo_url = serializers.SerializerMethodField()

    class Meta:
        model = models.CicloTarjeta
        fields = [
            'id', 'dinamica', 'negocio', 'negocio_nombre', 'negocio_slug',
            'negocio_logo_url', 'numero_ciclo', 'sellos_actuales', 'meta',
            'estado', 'recompensa_titulo', 'recompensa_descripcion',
            'recompensa_condiciones', 'fecha_inicio', 'fecha_fin', 'cupon',
        ]


class CuponAlianzaMixin:
    """Campos aditivos para cupones emitidos por alianzas A/B."""

    def get_es_alianza(self, obj):
        return (
            obj.origen in ('alianza_visita', 'alianza_puntos')
            or getattr(obj.recompensa, 'modalidad_alianza', None) in ('visita', 'puntos')
        )

    def get_es_alianza_visita(self, obj):
        return obj.origen == 'alianza_visita'

    def get_negocio_puntos_origen(self, obj):
        negocio = obj.negocio_puntos_origen
        if negocio is None:
            return None
        return {'id': negocio.pk, 'nombre': negocio.nombre}

    def get_negocio_aliado_origen(self, obj):
        recompensa = obj.recompensa
        negocio = None
        if (
            getattr(recompensa, 'modalidad_alianza', None) in ('visita', 'puntos')
            and recompensa.negocio_fuente_id
        ):
            negocio = recompensa.negocio_fuente
        elif obj.visita_origen_id:
            negocio = obj.visita_origen.negocio
        elif obj.negocio_puntos_origen_id:
            negocio = obj.negocio_puntos_origen
        if negocio is None:
            return None
        return {'id': negocio.pk, 'nombre': negocio.nombre}


class CuponLealtadSerializer(CuponAlianzaMixin, NegocioResumenMixin, serializers.ModelSerializer):
    negocio_nombre = serializers.SerializerMethodField()
    negocio_slug = serializers.SerializerMethodField()
    negocio_logo_url = serializers.SerializerMethodField()
    negocio_banner_url = serializers.URLField(source='negocio.banner_url', read_only=True, allow_null=True)
    es_alianza = serializers.SerializerMethodField()
    es_alianza_visita = serializers.SerializerMethodField()
    negocio_puntos_origen = serializers.SerializerMethodField()
    negocio_aliado_origen = serializers.SerializerMethodField()
    visita_origen = serializers.IntegerField(
        source='visita_origen_id', read_only=True, allow_null=True,
    )

    class Meta:
        model = models.CuponUsuario
        fields = [
            'uuid', 'recompensa', 'negocio', 'negocio_nombre', 'negocio_slug',
            'negocio_logo_url', 'negocio_banner_url', 'origen', 'status', 'titulo_beneficio',
            'descripcion_beneficio', 'tipo_beneficio', 'descuento_beneficio',
            'condiciones_beneficio', 'costo_pagado', 'fecha_emision',
            'fecha_expiracion', 'es_alianza', 'es_alianza_visita',
            'negocio_puntos_origen', 'negocio_aliado_origen', 'visita_origen',
            'canje_snapshot',
        ]


class SucursalDirectorioSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Sucursal
        fields = ['id', 'nombre', 'direccion', 'ciudad']


class NegocioDirectorioSerializer(serializers.ModelSerializer):
    categoria = serializers.SerializerMethodField()
    sucursales = serializers.SerializerMethodField()

    class Meta:
        model = models.Negocio
        fields = [
            'id', 'nombre', 'slug', 'descripcion', 'direccion', 'telefono',
            'logo_url', 'banner_url', 'categoria', 'sucursales',
        ]

    def get_categoria(self, obj):
        return {'id': obj.categoria_id, 'nombre': obj.categoria.nombre}

    def get_sucursales(self, obj):
        sucursales = getattr(obj, 'sucursales_activas', None)
        if sucursales is None:
            sucursales = obj.sucursal_set.filter(status=True).order_by('nombre')
        return SucursalDirectorioSerializer(sucursales, many=True).data


class CatalogoRecompensaSerializer(serializers.ModelSerializer):
    negocio_nombre = serializers.SerializerMethodField()
    negocio_logo_url = serializers.SerializerMethodField()
    negocio_banner_url = serializers.URLField(source='negocio.banner_url', read_only=True, allow_null=True)
    es_alianza = serializers.SerializerMethodField()

    class Meta:
        model = models.Recompensa
        fields = [
            'id', 'titulo', 'descripcion', 'tipo', 'descuento',
            'costo_desbloqueo', 'terminos_condiciones', 'fecha_expiracion',
            'vigencia_dias', 'cantidad_disponible', 'negocio', 'alianza',
            'negocio_nombre', 'negocio_logo_url', 'negocio_banner_url', 'es_alianza',
        ]

    def get_negocio_nombre(self, obj):
        return obj.negocio.nombre if obj.negocio_id else None

    def get_negocio_logo_url(self, obj):
        return obj.negocio.logo_url if obj.negocio_id else None

    def get_es_alianza(self, obj):
        return obj.alianza_id is not None


class RecompensaAliadaSerializer(serializers.ModelSerializer):
    """Beneficio de alianza A/B ofrecido por un aliado, con contrato comercial."""

    modalidad = serializers.CharField(source='modalidad_alianza', read_only=True)
    emisor = serializers.SerializerMethodField()
    negocio_canje = serializers.SerializerMethodField()
    negocio_puntos = serializers.SerializerMethodField()
    frecuencia = serializers.CharField(source='frecuencia_obtencion', read_only=True)
    frecuencia_texto = serializers.SerializerMethodField()
    sucursales_autorizadas = serializers.SerializerMethodField()
    estado_disponibilidad = serializers.SerializerMethodField()

    class Meta:
        model = models.Recompensa
        fields = [
            'id', 'titulo', 'descripcion', 'tipo', 'descuento', 'modalidad',
            'emisor', 'negocio_canje', 'negocio_puntos', 'frecuencia',
            'frecuencia_texto', 'maximo_por_cliente', 'vigencia_dias',
            'fecha_expiracion', 'campana_inicio', 'campana_fin',
            'ambito_canje', 'sucursales_autorizadas', 'terminos_condiciones',
            'cantidad_disponible', 'costo_desbloqueo', 'estado_disponibilidad',
        ]

    def get_emisor(self, obj):
        return {
            'id': obj.negocio_id,
            'nombre': obj.negocio.nombre,
            'logo_url': obj.negocio.logo_url,
        }

    def get_negocio_canje(self, obj):
        return {'id': obj.negocio_id, 'nombre': obj.negocio.nombre}

    def get_negocio_puntos(self, obj):
        if obj.modalidad_alianza != 'puntos' or obj.negocio_fuente_id is None:
            return None
        return {
            'id': obj.negocio_fuente_id,
            'nombre': obj.negocio_fuente.nombre,
        }

    def get_frecuencia_texto(self, obj):
        return {
            'unica': 'Una vez por cliente',
            'por_visita': 'Una vez por visita',
            'semanal': 'Una vez por semana',
            'mensual': 'Una vez por mes',
        }.get(obj.frecuencia_obtencion, '')

    def get_sucursales_autorizadas(self, obj):
        if obj.ambito_canje == 'todas':
            sucursales = obj.negocio.sucursal_set.filter(status=True)
        else:
            sucursales = obj.sucursales_autorizadas.filter(status=True)
        return [
            {'id': sucursal.pk, 'nombre': sucursal.nombre}
            for sucursal in sucursales.order_by('nombre', 'pk')
        ]

    def get_estado_disponibilidad(self, obj):
        if obj.fecha_expiracion is not None and obj.fecha_expiracion <= timezone.now():
            return 'vencido'
        if obj.cantidad_disponible is not None and obj.cantidad_disponible <= 0:
            return 'agotado'
        return 'disponible'
