"""Finalización del registro comercial y progreso de primeros pasos."""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import models, permissions
from core.authentication import SupabaseIdentity
from core.services import onboarding
from core.views_portal import construir_contexto


class CompletarRegistroComercialAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        identity = request.auth
        if not isinstance(identity, SupabaseIdentity):
            return Response(
                {
                    'codigo': 'identidad_invalida',
                    'detalle': 'No se pudo verificar la identidad de Supabase.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            resultado = onboarding.completar_registro_comercial(identity)
        except onboarding.ErrorOnboarding as exc:
            return Response(
                {'codigo': exc.codigo, 'detalle': exc.detalle},
                status=exc.status_code,
            )

        contexto = construir_contexto(resultado.usuario)
        return Response({
            'completado': True,
            'ya_existia': resultado.ya_existia,
            'usuario': contexto['usuario'],
            'negocio_id': resultado.negocio.pk,
            'contexto': contexto,
        })


class PrimerosPasosAPIView(APIView):
    """Progreso de configuración de un negocio para su propietario.

    Es una lectura pura: no crea recursos ni persiste estado de onboarding.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        negocio = get_object_or_404(models.Negocio, pk=pk)
        if not permissions.puede_administrar_negocio(request.user, negocio):
            return Response(
                {
                    'codigo': 'sin_permiso',
                    'detalle': 'Solo el propietario puede consultar los primeros pasos.',
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(onboarding.progreso_primeros_pasos(negocio))
