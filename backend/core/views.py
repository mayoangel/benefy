"""Vistas CRUD explícitas con identidad Supabase y permisos de Django."""

import logging
from uuid import uuid4

from django.db import DatabaseError, IntegrityError, transaction
from rest_framework import generics, status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import models, permissions, serializers, throttling
from core.access import ResourceAccessMixin, authorize_write, programar_limpieza_avatar
from core.services import alianzas, cuentas, notificaciones, supabase_storage
from core.services.lealtad import cupones
from core.serializers_lealtad import ResolverVisitaSerializer

logger = logging.getLogger(__name__)


class ProfileConflict(APIException):
    status_code = 409
    default_detail = 'El perfil ya existe o requiere una vinculación manual. Contacta al administrador.'


class ErrorAlmacenamientoNegocio(APIException):
    status_code = 502
    default_detail = 'No se pudieron guardar las imágenes del negocio.'
    default_code = 'storage_unavailable'


class SoloLecturaMixin:
    """Bloquea escrituras del CRUD genérico; el motor usa endpoints propios."""

    http_method_names = ['get', 'options']


class UsuarioCreateAPIView(generics.CreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = serializers.UsuarioSerializerCreate

    def perform_create(self, serializer):
        identity = self.request.auth
        if isinstance(self.request.user, models.Usuario):
            raise ProfileConflict()
        try:
            with transaction.atomic():
                # Nunca vincular perfiles automáticamente por coincidencia de correo.
                if models.Usuario.objects.filter(correo__iexact=identity.email).exists():
                    raise ProfileConflict()
                serializer.save(supabase_uid=identity.uid, correo=identity.email, rol='consumidor')
        except IntegrityError:
            raise ProfileConflict() from None


class PerfilAPIView(APIView):
    throttle_classes = [throttling.PerfilThrottle]

    def get(self, request):
        return Response(serializers.UsuarioSerializerDetail(request.user).data)

    def patch(self, request):
        avatar_anterior = request.user.foto_perfil
        serializer = serializers.UsuarioSerializerUpdate(
            request.user,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if (
            avatar_anterior
            and avatar_anterior != request.user.foto_perfil
        ):
            programar_limpieza_avatar(request.user, avatar_anterior)
        return Response(serializers.UsuarioSerializerDetail(request.user).data)


class EliminarCuentaAPIView(APIView):
    permission_classes = [permissions.PuedeConsumir]
    throttle_classes = [throttling.EliminacionCuentaThrottle]

    def post(self, request):
        try:
            resultado = cuentas.solicitar_eliminacion(
                request.user,
                request.data.get('confirmacion', ''),
            )
        except cuentas.ErrorEliminacionCuenta as exc:
            return Response(
                {'codigo': exc.codigo, 'detalle': exc.detalle, **exc.datos},
                status=exc.status_code,
            )
        estado_http = (
            status.HTTP_200_OK
            if resultado.estado == 'completada'
            else status.HTTP_202_ACCEPTED
        )
        return Response(
            {
                'estado': resultado.estado,
                'supabase_eliminado': resultado.supabase_eliminado,
                'detalle': resultado.detalle,
            },
            status=estado_http,
        )


class UsuarioRolAPIView(generics.UpdateAPIView):
    permission_classes = [permissions.EsAdminSistema]
    queryset = models.Usuario.objects.all()
    serializer_class = serializers.UsuarioRolSerializer
    http_method_names = ['patch', 'options']

# Usuario: las cinco operaciones mantienen sus rutas independientes.
class UsuarioListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Usuario.objects.all()
    serializer_class = serializers.UsuarioSerializerList


class UsuarioDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Usuario.objects.all()
    serializer_class = serializers.UsuarioSerializerDetail


class UsuarioUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Usuario.objects.all()
    serializer_class = serializers.UsuarioSerializerUpdate


class UsuarioDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Usuario.objects.all()
    serializer_class = serializers.UsuarioSerializerDelete


# CategoriaNegocio: las cinco operaciones mantienen sus rutas independientes.
class CategoriaNegocioCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.CategoriaNegocio.objects.all()
    serializer_class = serializers.CategoriaNegocioSerializerCreate


class CategoriaNegocioListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.CategoriaNegocio.objects.all()
    serializer_class = serializers.CategoriaNegocioSerializerList


class CategoriasNegocioPublicasAPIView(APIView):
    """Catálogo mínimo para el registro, sin identidad ni datos internos."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        categorias = models.CategoriaNegocio.objects.order_by('nombre')
        response = Response(
            serializers.CategoriaNegocioSerializerList(categorias, many=True).data,
        )
        response['Cache-Control'] = 'public, max-age=300'
        return response


class CategoriaNegocioDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.CategoriaNegocio.objects.all()
    serializer_class = serializers.CategoriaNegocioSerializerDetail


class CategoriaNegocioUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.CategoriaNegocio.objects.all()
    serializer_class = serializers.CategoriaNegocioSerializerUpdate


class CategoriaNegocioDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.CategoriaNegocio.objects.all()
    serializer_class = serializers.CategoriaNegocioSerializerDelete


# Negocio: las cinco operaciones mantienen sus rutas independientes.
class NegocioCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Negocio.objects.all()
    serializer_class = serializers.NegocioSerializerCreate


class NegocioListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Negocio.objects.all()
    serializer_class = serializers.NegocioSerializerList


class NegocioDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Negocio.objects.all()
    serializer_class = serializers.NegocioSerializerDetail


class NegocioUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Negocio.objects.all()
    serializer_class = serializers.NegocioSerializerUpdate

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        negocio = self.get_object()
        archivos = {
            campo: request.FILES[campo]
            for campo in ('logo', 'banner')
            if campo in request.FILES
        }
        datos = request.data.copy()
        for campo in archivos:
            datos.pop(campo, None)

        serializer = self.get_serializer(
            negocio, data=datos, partial=partial,
        )
        serializer.is_valid(raise_exception=True)
        if archivos:
            authorize_write(
                request.user,
                models.Negocio,
                serializer.validated_data,
                negocio,
                request.method,
                request.data.keys(),
            )

        imagenes = {}
        for campo, archivo in archivos.items():
            try:
                imagenes[campo] = supabase_storage.leer_imagen_negocio(archivo)
            except supabase_storage.ImagenNegocioInvalida as exc:
                raise ValidationError({campo: str(exc)}) from None

        subidas = {}
        try:
            for campo, (contenido, tipo, extension) in imagenes.items():
                url, ruta = supabase_storage.subir_imagen_negocio(
                    negocio.pk, campo, contenido, tipo, extension,
                )
                subidas[campo] = (url, ruta)
                serializer.validated_data[f'{campo}_url'] = url
            self.perform_update(serializer)
        except supabase_storage.ErrorSupabaseStorage as exc:
            self._limpiar_subidas(subidas, negocio.pk)
            raise ErrorAlmacenamientoNegocio(exc.detalle) from None
        except (APIException, DatabaseError):
            self._limpiar_subidas(subidas, negocio.pk)
            raise

        return Response(serializers.NegocioSerializerDetail(serializer.instance).data)

    @staticmethod
    def _limpiar_subidas(subidas, negocio_id):
        for _, ruta in subidas.values():
            try:
                supabase_storage.eliminar_imagen_negocio(ruta, negocio_id)
            except supabase_storage.ErrorSupabaseStorage as exc:
                logger.warning(
                    'No se pudo limpiar una imagen temporal del negocio %s: %s',
                    negocio_id,
                    exc.detalle,
                )


class NegocioDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Negocio.objects.all()
    serializer_class = serializers.NegocioSerializerDelete


class RegenerarQRAPIView(ResourceAccessMixin, generics.GenericAPIView):
    serializer_class = ResolverVisitaSerializer

    def get_queryset(self):
        return super().get_queryset().select_for_update(of=('self',), no_key=True)

    @transaction.atomic
    def post(self, request, pk):
        recurso = self.get_object()
        negocio = recurso.negocio if isinstance(recurso, models.Sucursal) else recurso
        if not permissions.puede_administrar_negocio(request.user, negocio):
            raise PermissionDenied()

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if recurso.qr_uuid == serializer.validated_data['qr_uuid']:
            recurso.qr_uuid = uuid4()
            recurso.save(update_fields=['qr_uuid', 'fecha_actualizacion'])
        return Response({'qr_uuid': str(recurso.qr_uuid)})


# Sucursal: las cinco operaciones mantienen sus rutas independientes.
class SucursalCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Sucursal.objects.all()
    serializer_class = serializers.SucursalSerializerCreate


class SucursalListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Sucursal.objects.all()
    serializer_class = serializers.SucursalSerializerList


class SucursalDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Sucursal.objects.all()
    serializer_class = serializers.SucursalSerializerDetail


class SucursalUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Sucursal.objects.all()
    serializer_class = serializers.SucursalSerializerUpdate


class SucursalDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Sucursal.objects.all()
    serializer_class = serializers.SucursalSerializerDelete


# UsuarioNegocio: las cinco operaciones mantienen sus rutas independientes.
class UsuarioNegocioCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.UsuarioNegocio.objects.all()
    serializer_class = serializers.UsuarioNegocioSerializerCreate


class UsuarioNegocioListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.UsuarioNegocio.objects.all()
    serializer_class = serializers.UsuarioNegocioSerializerList


class UsuarioNegocioDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.UsuarioNegocio.objects.all()
    serializer_class = serializers.UsuarioNegocioSerializerDetail


class UsuarioNegocioUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.UsuarioNegocio.objects.all()
    serializer_class = serializers.UsuarioNegocioSerializerUpdate


class UsuarioNegocioDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.UsuarioNegocio.objects.all()
    serializer_class = serializers.UsuarioNegocioSerializerDelete


# Dinamica: las cinco operaciones mantienen sus rutas independientes.
class DinamicaCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Dinamica.objects.all()
    serializer_class = serializers.DinamicaSerializerCreate


class DinamicaListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Dinamica.objects.all()
    serializer_class = serializers.DinamicaSerializerList


class DinamicaDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Dinamica.objects.all()
    serializer_class = serializers.DinamicaSerializerDetail


class DinamicaUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Dinamica.objects.all()
    serializer_class = serializers.DinamicaSerializerUpdate


class DinamicaDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Dinamica.objects.all()
    serializer_class = serializers.DinamicaSerializerDelete


# Alianza: lectura genérica. La gestión pasa por el flujo de dueños.
class AlianzaCreateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Alianza.objects.all()
    serializer_class = serializers.AlianzaSerializerCreate


class AlianzaListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Alianza.objects.all()
    serializer_class = serializers.AlianzaSerializerList


class AlianzaDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Alianza.objects.all()
    serializer_class = serializers.AlianzaSerializerDetail


class AlianzaUpdateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Alianza.objects.all()
    serializer_class = serializers.AlianzaSerializerUpdate


class AlianzaDeleteAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Alianza.objects.all()
    serializer_class = serializers.AlianzaSerializerDelete


# Recompensa: las cinco operaciones mantienen sus rutas independientes.
class RecompensaCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Recompensa.objects.all()
    serializer_class = serializers.RecompensaSerializerCreate


class RecompensaListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Recompensa.objects.all()
    serializer_class = serializers.RecompensaSerializerList


class RecompensaDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Recompensa.objects.all()
    serializer_class = serializers.RecompensaSerializerDetail


class RecompensaUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Recompensa.objects.all()
    serializer_class = serializers.RecompensaSerializerUpdate

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.modalidad_alianza in ('visita', 'puntos'):
            # Los beneficios A/B se editan con lock, validación y evento de
            # alianza. La modalidad B además congela la economía al aprobarse.
            es_puntos = instance.modalidad_alianza == 'puntos'
            permitidos = (
                alianzas.CAMPOS_EDITABLES_RECOMPENSA_ALIANZA_B
                if es_puntos
                else alianzas.CAMPOS_EDITABLES_RECOMPENSA_ALIANZA
            )
            no_permitidos = set(request.data.keys()) - permitidos
            if no_permitidos:
                raise alianzas.ErrorAlianza(
                    'Campos no editables: ' + ', '.join(sorted(no_permitidos)) + '.',
                    codigo='campo_inmutable',
                )
            if (
                es_puntos
                and instance.aprobacion_fuente == 'aprobada'
                and set(request.data.keys())
                & alianzas.CAMPOS_INMUTABLES_RECOMPENSA_ALIANZA_B_APROBADA
            ):
                # El contrato debe ser estable aun si el valor enviado es
                # inválido para el serializer; la economía ya está congelada.
                raise alianzas.ErrorAlianza(
                    'La economía del beneficio ya fue aprobada y no puede editarse.',
                    codigo='campo_inmutable',
                )
            serializer_class = (
                serializers.RecompensaAlianzaBSerializerUpdate
                if es_puntos
                else serializers.RecompensaAlianzaSerializerUpdate
            )
            serializer = serializer_class(
                instance,
                data=request.data,
                partial=request.method == 'PATCH',
            )
            serializer.is_valid(raise_exception=True)
            recompensa = alianzas.actualizar_recompensa_alianza(
                usuario=request.user,
                recompensa_id=instance.pk,
                datos=serializer.validated_data,
            )
            return Response(
                serializers.RecompensaAlianzaSerializer(recompensa).data,
            )
        return super().update(request, *args, **kwargs)


class RecompensaDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Recompensa.objects.all()
    serializer_class = serializers.RecompensaSerializerDelete

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.alianza_id is not None:
            # Cualquier beneficio de alianza (A/B y legacy) se desactiva con
            # auditoría; nunca se borra físicamente. Funciona también con el
            # flag BENEFY_ALIANZAS_AB apagado por ser operación de seguridad.
            recompensa = alianzas.desactivar_recompensa_alianza(
                usuario=request.user,
                recompensa_id=instance.pk,
            )
            return Response(
                serializers.RecompensaAlianzaSerializer(recompensa).data,
                status=status.HTTP_200_OK,
            )
        return super().destroy(request, *args, **kwargs)


# RegistroActividad: las cinco operaciones mantienen sus rutas independientes.
class RegistroActividadCreateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.RegistroActividad.objects.all()
    serializer_class = serializers.RegistroActividadSerializerCreate


class RegistroActividadListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.RegistroActividad.objects.all()
    serializer_class = serializers.RegistroActividadSerializerList


class RegistroActividadDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.RegistroActividad.objects.all()
    serializer_class = serializers.RegistroActividadSerializerDetail


class RegistroActividadUpdateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.RegistroActividad.objects.all()
    serializer_class = serializers.RegistroActividadSerializerUpdate


class RegistroActividadDeleteAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.RegistroActividad.objects.all()
    serializer_class = serializers.RegistroActividadSerializerDelete


# ProgresoUsuario: las cinco operaciones mantienen sus rutas independientes.
class ProgresoUsuarioCreateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.ProgresoUsuario.objects.all()
    serializer_class = serializers.ProgresoUsuarioSerializerCreate


class ProgresoUsuarioListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.ProgresoUsuario.objects.all()
    serializer_class = serializers.ProgresoUsuarioSerializerList


class ProgresoUsuarioDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.ProgresoUsuario.objects.all()
    serializer_class = serializers.ProgresoUsuarioSerializerDetail


class ProgresoUsuarioUpdateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.ProgresoUsuario.objects.all()
    serializer_class = serializers.ProgresoUsuarioSerializerUpdate


class ProgresoUsuarioDeleteAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.ProgresoUsuario.objects.all()
    serializer_class = serializers.ProgresoUsuarioSerializerDelete


# CuponUsuario: las cinco operaciones mantienen sus rutas independientes.
class CuponUsuarioCreateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.CuponUsuario.objects.all()
    serializer_class = serializers.CuponUsuarioSerializerCreate


class CuponUsuarioListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.CuponUsuario.objects.all()
    serializer_class = serializers.CuponUsuarioSerializerList

    def get_queryset(self):
        user = self.request.user
        if permissions.es_usuario_benefy(user):
            if permissions.es_admin_sistema(user):
                cupones.expirar_cupones()
            else:
                cupones.expirar_cupones(usuario=user)
                for negocio in permissions.negocios_administrados(user):
                    cupones.expirar_cupones(negocio=negocio)
        return super().get_queryset().select_related(
            'negocio',
            'recompensa',
            'recompensa__negocio_fuente',
            'negocio_puntos_origen',
            'visita_origen__negocio',
            'usuario',
        )


class CuponUsuarioDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.CuponUsuario.objects.all()
    serializer_class = serializers.CuponUsuarioSerializerDetail


class CuponUsuarioUpdateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.CuponUsuario.objects.all()
    serializer_class = serializers.CuponUsuarioSerializerUpdate


class CuponUsuarioDeleteAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.CuponUsuario.objects.all()
    serializer_class = serializers.CuponUsuarioSerializerDelete


# Canje: las cinco operaciones mantienen sus rutas independientes.
class CanjeCreateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Canje.objects.all()
    serializer_class = serializers.CanjeSerializerCreate


class CanjeListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Canje.objects.all()
    serializer_class = serializers.CanjeSerializerList


class CanjeDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Canje.objects.all()
    serializer_class = serializers.CanjeSerializerDetail


class CanjeUpdateAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Canje.objects.all()
    serializer_class = serializers.CanjeSerializerUpdate


class CanjeDeleteAPIView(SoloLecturaMixin, ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Canje.objects.all()
    serializer_class = serializers.CanjeSerializerDelete


# PlanSuscripcion: las cinco operaciones mantienen sus rutas independientes.
class PlanSuscripcionCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.PlanSuscripcion.objects.all()
    serializer_class = serializers.PlanSuscripcionSerializerCreate


class PlanSuscripcionListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.PlanSuscripcion.objects.all()
    serializer_class = serializers.PlanSuscripcionSerializerList


class PlanSuscripcionDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.PlanSuscripcion.objects.all()
    serializer_class = serializers.PlanSuscripcionSerializerDetail


class PlanSuscripcionUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.PlanSuscripcion.objects.all()
    serializer_class = serializers.PlanSuscripcionSerializerUpdate


class PlanSuscripcionDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.PlanSuscripcion.objects.all()
    serializer_class = serializers.PlanSuscripcionSerializerDelete


# Suscripcion: las cinco operaciones mantienen sus rutas independientes.
class SuscripcionCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Suscripcion.objects.all()
    serializer_class = serializers.SuscripcionSerializerCreate


class SuscripcionListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Suscripcion.objects.all()
    serializer_class = serializers.SuscripcionSerializerList


class SuscripcionDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Suscripcion.objects.all()
    serializer_class = serializers.SuscripcionSerializerDetail


class SuscripcionUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Suscripcion.objects.all()
    serializer_class = serializers.SuscripcionSerializerUpdate


class SuscripcionDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Suscripcion.objects.all()
    serializer_class = serializers.SuscripcionSerializerDelete


# Pago: las cinco operaciones mantienen sus rutas independientes.
class PagoCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Pago.objects.all()
    serializer_class = serializers.PagoSerializerCreate


class PagoListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Pago.objects.all()
    serializer_class = serializers.PagoSerializerList


class PagoDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Pago.objects.all()
    serializer_class = serializers.PagoSerializerDetail


class PagoUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Pago.objects.all()
    serializer_class = serializers.PagoSerializerUpdate


class PagoDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Pago.objects.all()
    serializer_class = serializers.PagoSerializerDelete


# Notificacion: las cinco operaciones mantienen sus rutas independientes.
class NotificacionCreateAPIView(ResourceAccessMixin, generics.CreateAPIView):
    queryset = models.Notificacion.objects.all()
    serializer_class = serializers.NotificacionSerializerCreate


class NotificacionListAPIView(ResourceAccessMixin, generics.ListAPIView):
    queryset = models.Notificacion.objects.all()
    serializer_class = serializers.NotificacionSerializerList


class NotificacionDetailAPIView(ResourceAccessMixin, generics.RetrieveAPIView):
    queryset = models.Notificacion.objects.all()
    serializer_class = serializers.NotificacionSerializerDetail


class NotificacionUpdateAPIView(ResourceAccessMixin, generics.UpdateAPIView):
    queryset = models.Notificacion.objects.all()
    serializer_class = serializers.NotificacionSerializerUpdate


class NotificacionDeleteAPIView(ResourceAccessMixin, generics.DestroyAPIView):
    queryset = models.Notificacion.objects.all()
    serializer_class = serializers.NotificacionSerializerDelete


class NotificacionDispositivoAPIView(APIView):
    """Registra o elimina el token Expo del dispositivo autenticado."""

    permission_classes = [permissions.PuedeConsumir]

    def post(self, request):
        serializer = serializers.DispositivoPushSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data['expo_push_token']
        try:
            models.DispositivoPush.objects.update_or_create(
                expo_push_token=token,
                defaults={'usuario': request.user},
            )
        except IntegrityError:
            # Dos solicitudes simultáneas pueden insertar el mismo token. La
            # fila ya existe; reasignarla es suficiente y evita un 500.
            models.DispositivoPush.objects.filter(
                expo_push_token=token,
            ).update(usuario=request.user)
        return Response({'registrado': True})

    def delete(self, request):
        serializer = serializers.DispositivoPushSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data['expo_push_token']
        eliminado, _ = models.DispositivoPush.objects.filter(
            usuario=request.user,
            expo_push_token=token,
        ).delete()
        return Response({'eliminado': eliminado > 0})


class NotificacionPruebaAPIView(APIView):
    """Crea un aviso interno y lo envía a los dispositivos del usuario."""

    permission_classes = [permissions.PuedeConsumir]
    throttle_classes = [throttling.NotificacionPruebaThrottle]

    def post(self, request):
        notificacion = notificaciones.crear_notificacion(
            request.user,
            'sistema',
            'Notificación de prueba',
            'Este es un aviso de prueba de Benefy.',
        )
        if notificacion is None:
            raise APIException(
                'No se pudo crear la notificación de prueba.',
                code='notificacion_prueba_fallida',
            )
        return Response(serializers.NotificacionSerializerList(notificacion).data)
