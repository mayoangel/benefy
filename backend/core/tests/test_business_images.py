"""Pruebas de carga de imágenes de marca de negocios."""

from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core import models
from core.services import supabase_storage
from core.tests.helpers import crear_negocio, crear_sucursal, crear_usuario


@override_settings(
    SUPABASE_URL='https://project.supabase.co',
    SUPABASE_SERVICE_ROLE_KEY='service-role-test',
    SUPABASE_STORAGE_BUCKET_NEGOCIOS='business-assets',
    SUPABASE_STORAGE_MAX_BYTES=1024,
    SUPABASE_STORAGE_ALLOWED_TYPES=('image/jpeg', 'image/png', 'image/webp'),
)
class ImagenNegocioStorageTests(TestCase):
    def test_detecta_png_jpg_y_webp_por_contenido(self):
        imagenes = (
            (b'\x89PNG\r\n\x1a\ncontenido', 'image/png', 'png'),
            (b'\xff\xd8\xffcontenido', 'image/jpeg', 'jpg'),
            (b'RIFF\x00\x00\x00\x00WEBPcontenido', 'image/webp', 'webp'),
        )
        for contenido, tipo_esperado, extension_esperada in imagenes:
            with self.subTest(tipo=tipo_esperado):
                archivo = SimpleUploadedFile('imagen.bin', contenido)
                self.assertEqual(
                    supabase_storage.leer_imagen_negocio(archivo),
                    (contenido, tipo_esperado, extension_esperada),
                )

    def test_rechaza_archivo_no_imagen_y_tamano_excedido(self):
        archivo_invalido = SimpleUploadedFile('foto.png', b'<html>no es imagen</html>')
        with self.assertRaises(supabase_storage.ImagenNegocioInvalida):
            supabase_storage.leer_imagen_negocio(archivo_invalido)

        archivo_grande = SimpleUploadedFile('foto.png', b'\x89PNG\r\n\x1a\n' + b'x' * 1024)
        with self.assertRaises(supabase_storage.ImagenNegocioInvalida):
            supabase_storage.leer_imagen_negocio(archivo_grande)

    def test_subida_usa_service_role_y_devuelve_url_publica(self):
        opener = MagicMock()
        response = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        with patch.object(supabase_storage, 'build_opener', return_value=opener):
            url, ruta = supabase_storage.subir_imagen_negocio(
                7, 'logo', b'\x89PNG\r\n\x1a\nimagen', 'image/png', 'png',
            )

        solicitud = opener.open.call_args.args[0]
        self.assertEqual(solicitud.get_method(), 'POST')
        self.assertEqual(
            solicitud.full_url,
            f'https://project.supabase.co/storage/v1/object/business-assets/{ruta}',
        )
        self.assertEqual(solicitud.get_header('Authorization'), 'Bearer service-role-test')
        self.assertEqual(solicitud.get_header('Content-type'), 'image/png')
        self.assertTrue(url.startswith(
            'https://project.supabase.co/storage/v1/object/public/business-assets/7/logo-',
        ))


class CargaImagenNegocioAPITests(TestCase):
    def setUp(self):
        self.owner = crear_usuario()
        self.supervisor = crear_usuario()
        self.business = crear_negocio()
        self.branch = crear_sucursal(self.business, 'Centro')
        models.UsuarioNegocio.objects.create(
            usuario=self.owner,
            negocio=self.business,
            sucursal=None,
            rol_comercio='dueno',
        )
        models.UsuarioNegocio.objects.create(
            usuario=self.supervisor,
            negocio=self.business,
            sucursal=self.branch,
            rol_comercio='supervisor',
        )
        self.client = APIClient()

    def test_propietario_sube_logo_y_actualiza_url(self):
        self.client.force_authenticate(self.owner)
        imagen = SimpleUploadedFile(
            'logo.png', b'\x89PNG\r\n\x1a\ncontenido', content_type='image/png',
        )
        with patch.object(
            supabase_storage,
            'subir_imagen_negocio',
            return_value=(
                'https://project.supabase.co/storage/v1/object/public/business-assets/'
                f'{self.business.pk}/logo-0123456789abcdef0123456789abcdef.png',
                f'{self.business.pk}/logo-0123456789abcdef0123456789abcdef.png',
            ),
        ) as subir:
            response = self.client.patch(
                f'/api/v1/negocio/actualizar/{self.business.pk}/',
                {'logo': imagen},
                format='multipart',
            )

        self.assertEqual(response.status_code, 200)
        self.business.refresh_from_db()
        self.assertEqual(self.business.logo_url, response.data['logo_url'])
        self.assertEqual(response.data['id'], self.business.pk)
        subir.assert_called_once()

    def test_supervisor_no_puede_subir_imagen(self):
        self.client.force_authenticate(self.supervisor)
        imagen = SimpleUploadedFile(
            'logo.png', b'\x89PNG\r\n\x1a\ncontenido', content_type='image/png',
        )
        with patch.object(supabase_storage, 'subir_imagen_negocio') as subir:
            response = self.client.patch(
                f'/api/v1/negocio/actualizar/{self.business.pk}/',
                {'logo': imagen},
                format='multipart',
            )

        self.assertEqual(response.status_code, 403)
        subir.assert_not_called()

    def test_rechaza_contenido_que_no_es_imagen(self):
        self.client.force_authenticate(self.owner)
        archivo = SimpleUploadedFile(
            'logo.png', b'<html>imagen falsa</html>', content_type='image/png',
        )
        with patch.object(supabase_storage, 'subir_imagen_negocio') as subir:
            response = self.client.patch(
                f'/api/v1/negocio/actualizar/{self.business.pk}/',
                {'logo': archivo},
                format='multipart',
            )

        self.assertEqual(response.status_code, 400)
        subir.assert_not_called()

    def test_rechaza_urls_de_imagenes_en_actualizacion(self):
        self.client.force_authenticate(self.owner)
        response = self.client.patch(
            f'/api/v1/negocio/actualizar/{self.business.pk}/',
            {'logo_url': 'https://example.com/logo.png'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
