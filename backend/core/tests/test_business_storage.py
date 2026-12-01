import json
from datetime import timedelta
from io import BytesIO
from unittest.mock import MagicMock, patch
from uuid import uuid4

from PIL import Image
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core import models
from core.services import supabase_storage
from core.tests.helpers import crear_negocio, crear_usuario


STORAGE_SETTINGS = {
    'SUPABASE_URL': 'https://project.supabase.co',
    'SUPABASE_SERVICE_ROLE_KEY': 'service-role-test',
    'SUPABASE_STORAGE_BUCKET_AVATARS': 'avatars',
    'SUPABASE_STORAGE_BUCKET_BUSINESS_ASSETS': 'business-assets',
    'SUPABASE_STORAGE_MAX_BYTES': 5000,
    'SUPABASE_STORAGE_ALLOWED_TYPES': (
        'image/jpeg', 'image/png', 'image/webp',
    ),
}


class ConfiguracionBucketsStorageTests(SimpleTestCase):
    def test_alias_business_assets_apunta_al_bucket_de_negocios(self):
        self.assertEqual(
            settings.SUPABASE_STORAGE_BUCKET_BUSINESS_ASSETS,
            settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS,
        )


@override_settings(**STORAGE_SETTINGS)
class SubidaFirmadaImagenNegocioTests(SimpleTestCase):
    @override_settings(SUPABASE_SERVICE_ROLE_KEY='sb_secret_test')
    def test_envia_clave_secreta_solo_como_apikey(self):
        headers = supabase_storage._headers()
        self.assertEqual(headers['apikey'], 'sb_secret_test')
        self.assertNotIn('Authorization', headers)

    def image_bytes(self, image_format='WEBP', size=(20, 20)):
        output = BytesIO()
        Image.new('RGB', size, color='blue').save(output, format=image_format)
        return output.getvalue()

    def test_crea_subida_limitada_a_bucket_y_ruta_del_negocio(self):
        identificador = uuid4().hex
        response = MagicMock()
        response.read.return_value = json.dumps({
            'url': (
                '/object/upload/sign/business-assets/'
                f'businesses/42/logo/{identificador}.webp'
                '?token=upload-token'
            ),
        }).encode()
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response

        with (
            patch.object(supabase_storage.uuid, 'uuid4') as crear_uuid,
            patch.object(supabase_storage, 'build_opener', return_value=opener),
        ):
            crear_uuid.return_value.hex = identificador
            resultado = supabase_storage.crear_subida_firmada_negocio(
                42, 'logo', 'image/webp', 1200,
            )

        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), 'POST')
        self.assertTrue(request.full_url.startswith(
            'https://project.supabase.co/storage/v1/object/upload/sign/'
            'business-assets/businesses/42/logo/',
        ))
        self.assertEqual(request.get_header('Authorization'), 'Bearer service-role-test')
        self.assertEqual(resultado['bucket'], 'business-assets')
        self.assertEqual(
            resultado['path'],
            f'businesses/42/logo/{identificador}.webp',
        )
        self.assertEqual(resultado['token'], 'upload-token')
        self.assertTrue(resultado['public_url'].startswith(
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            'businesses/42/logo/',
        ))
        self.assertEqual(resultado['expires_in'], 7200)

    def test_rechaza_respuesta_sin_token(self):
        response = MagicMock()
        response.read.return_value = json.dumps({
            'url': '/object/upload/sign/business-assets/path',
        }).encode()
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response

        with patch.object(supabase_storage, 'build_opener', return_value=opener):
            with self.assertRaises(supabase_storage.ErrorSupabaseStorage):
                supabase_storage.crear_subida_firmada_negocio(
                    42, 'logo', 'image/webp', 1200,
                )

    def test_valida_url_y_metadata_de_imagen_del_negocio(self):
        filename = f'{uuid4().hex}.webp'
        url = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/42/banner/{filename}'
        )
        contenido = self.image_bytes()
        response = MagicMock()
        response.headers = {
            'Content-Type': 'image/webp',
            'Content-Length': str(len(contenido)),
        }
        response.read.return_value = contenido
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response

        with patch.object(supabase_storage, 'build_opener', return_value=opener):
            self.assertEqual(
                supabase_storage.validar_imagen_negocio(url, 42, 'banner'),
                url,
            )
        self.assertEqual(
            opener.open.call_args.args[0].get_method(),
            'GET',
        )

    def test_rechaza_ruta_ajena_y_mime_que_no_coincide(self):
        filename = f'{uuid4().hex}.png'
        base = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
        )
        invalidas = (
            (f'{base}businesses/43/logo/{filename}', 42, 'logo'),
            (f'{base}businesses/42/banner/{filename}', 42, 'logo'),
            (f'{base}businesses/42/logo/{filename}?token=bad', 42, 'logo'),
        )
        for url, business_id, tipo in invalidas:
            with self.subTest(url=url):
                with self.assertRaises(supabase_storage.ImagenNegocioInvalida):
                    supabase_storage.validar_imagen_negocio(url, business_id, tipo)

        response = MagicMock()
        response.headers = {
            'Content-Type': 'image/jpeg',
            'Content-Length': '3',
        }
        response.read.return_value = b'bad'
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        url = f'{base}businesses/42/logo/{filename}'
        with patch.object(supabase_storage, 'build_opener', return_value=opener):
            with self.assertRaises(supabase_storage.ImagenNegocioInvalida):
                supabase_storage.validar_imagen_negocio(url, 42, 'logo')

    def test_rechaza_imagen_invalida_y_dimensiones_excesivas(self):
        base = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/42/logo/{uuid4().hex}.png'
        )
        for contenido in (
            b'not an image',
            self.image_bytes(image_format='PNG', size=(4097, 1)),
        ):
            response = MagicMock()
            response.headers = {
                'Content-Type': 'image/png',
                'Content-Length': str(len(contenido)),
            }
            response.read.return_value = contenido
            opener = MagicMock()
            opener.open.return_value.__enter__.return_value = response
            with self.subTest(length=len(contenido)):
                with patch.object(supabase_storage, 'build_opener', return_value=opener):
                    with self.assertRaises(supabase_storage.ImagenNegocioInvalida):
                        supabase_storage.validar_imagen_negocio(base, 42, 'logo')

    @override_settings(SUPABASE_SERVICE_ROLE_KEY='')
    def test_falla_cerrado_sin_service_role(self):
        with self.assertRaises(supabase_storage.SupabaseStorageNoConfigurado):
            supabase_storage.crear_subida_firmada_negocio(
                42, 'logo', 'image/webp', 1200,
            )

    def test_elimina_unicamente_el_objeto_canonico_del_bucket_de_negocios(self):
        url = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/42/banner/{uuid4().hex}.png'
        )
        with patch.object(supabase_storage, '_solicitud') as solicitud:
            self.assertTrue(supabase_storage.eliminar_imagen_negocio(url))
        solicitud.assert_called_once_with(
            'DELETE',
            'https://project.supabase.co/storage/v1/object/business-assets',
            {'prefixes': [url.split('/public/business-assets/', 1)[1]]},
            permitir_404=True,
        )


@override_settings(**STORAGE_SETTINGS)
class LimpiezaArchivosHuerfanosTests(TestCase):
    def test_limpia_solo_imagenes_antiguas_no_referenciadas(self):
        usuario = crear_usuario()
        negocio = crear_negocio()
        nombre_referenciado = f'{uuid4().hex}.png'
        nombre_huerfano = f'{uuid4().hex}.webp'
        nombre_reciente = f'{uuid4().hex}.jpg'
        nombre_avatar_referenciado = 'perfil-actual.jpg'
        nombre_avatar_huerfano = 'perfil-anterior.png'
        fecha_antigua = (timezone.now() - timedelta(days=2)).isoformat()
        fecha_reciente = (timezone.now() - timedelta(hours=1)).isoformat()
        base_negocio = (
            'https://project.supabase.co/storage/v1/object/public/'
            'business-assets/businesses'
        )
        base_avatar = (
            'https://project.supabase.co/storage/v1/object/public/avatars'
        )
        logo_actual = (
            f'{base_negocio}/{negocio.pk}/logo/{nombre_referenciado}'
        )
        avatar_actual = (
            f'{base_avatar}/{usuario.supabase_uid}/{nombre_avatar_referenciado}'
        )
        negocio.logo_url = logo_actual
        negocio.save(update_fields=['logo_url'])
        usuario.foto_perfil = avatar_actual
        usuario.save(update_fields=['foto_perfil'])

        prefijo_negocio = f'businesses/{negocio.pk}'
        objetos = {
            ('business-assets', 'businesses'): [
                {'name': str(negocio.pk)},
            ],
            ('business-assets', prefijo_negocio): [
                {'name': 'logo'},
                {'name': 'banner'},
            ],
            ('business-assets', f'{prefijo_negocio}/logo'): [
                {'name': nombre_huerfano, 'created_at': fecha_antigua},
                {'name': nombre_referenciado, 'created_at': fecha_antigua},
                {'name': nombre_reciente, 'created_at': fecha_reciente},
                {'name': f'{uuid4().hex}.png'},
            ],
            ('business-assets', f'{prefijo_negocio}/banner'): [],
            ('avatars', str(usuario.supabase_uid)): [
                {
                    'name': nombre_avatar_huerfano,
                    'created_at': fecha_antigua,
                },
                {
                    'name': nombre_avatar_referenciado,
                    'created_at': fecha_antigua,
                },
            ],
        }

        def listar(bucket, prefix, **kwargs):
            return objetos[(bucket, prefix)]

        with patch.object(
            supabase_storage, '_listar_objetos', side_effect=listar,
        ), patch.object(
            supabase_storage, 'eliminar_imagen_negocio',
        ) as eliminar_negocio, patch.object(
            supabase_storage, 'eliminar_avatar_objeto',
        ) as eliminar_avatar:
            resultado = supabase_storage.limpiar_archivos_huerfanos()

        self.assertEqual(resultado['candidatos'], 2)
        self.assertEqual(resultado['eliminados'], 2)
        self.assertEqual(resultado['omitidos_recientes'], 1)
        self.assertEqual(resultado['omitidos_sin_fecha'], 1)
        eliminar_negocio.assert_called_once_with(
            f'{base_negocio}/{negocio.pk}/logo/{nombre_huerfano}',
        )
        eliminar_avatar.assert_called_once_with(
            f'{base_avatar}/{usuario.supabase_uid}/{nombre_avatar_huerfano}',
            usuario.supabase_uid,
        )

    def test_dry_run_no_elimina_objetos(self):
        usuario = crear_usuario()
        fecha_antigua = (timezone.now() - timedelta(days=2)).isoformat()
        objeto = {'name': 'perfil-antiguo.jpg', 'created_at': fecha_antigua}

        def listar(bucket, prefix, **kwargs):
            if bucket == 'business-assets':
                return []
            return [objeto]

        with patch.object(
            supabase_storage, '_listar_objetos', side_effect=listar,
        ), patch.object(
            supabase_storage, 'eliminar_avatar_objeto',
        ) as eliminar:
            resultado = supabase_storage.limpiar_archivos_huerfanos(dry_run=True)

        self.assertEqual(resultado['candidatos'], 1)
        self.assertEqual(resultado['eliminados'], 0)
        eliminar.assert_not_called()


@override_settings(**STORAGE_SETTINGS)
class APIImagenNegocioTests(TestCase):
    def setUp(self):
        self.owner = crear_usuario()
        self.other_owner = crear_usuario()
        self.member = crear_usuario()
        self.consumer = crear_usuario()
        self.business = crear_negocio()
        models.UsuarioNegocio.objects.create(
            usuario=self.owner,
            negocio=self.business,
            rol_comercio='dueno',
        )
        branch = models.Sucursal.objects.create(
            nombre='Sucursal',
            direccion='Centro',
            ciudad='Tijuana',
            negocio=self.business,
        )
        models.UsuarioNegocio.objects.create(
            usuario=self.member,
            negocio=self.business,
            sucursal=branch,
            rol_comercio='empleado',
        )
        self.client = APIClient()
        self.url = f'/api/v1/negocios/{self.business.pk}/imagenes/subida/'

    def test_dueno_solicita_url_firmada(self):
        self.client.force_authenticate(self.owner)
        resultado = {
            'bucket': 'business-assets',
            'path': f'businesses/{self.business.pk}/logo/id.webp',
            'token': 'signed-token',
            'public_url': (
                'https://project.supabase.co/storage/v1/object/public/'
                f'business-assets/businesses/{self.business.pk}/logo/id.webp'
            ),
            'content_type': 'image/webp',
            'max_bytes': 5000,
            'expires_in': 7200,
        }
        with patch(
            'core.services.supabase_storage.crear_subida_firmada_negocio',
            return_value=resultado,
        ) as crear:
            response = self.client.post(
                self.url,
                {
                    'tipo': 'logo',
                    'content_type': 'image/webp',
                    'size_bytes': 1200,
                },
                format='json',
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, resultado)
        crear.assert_called_once_with(
            negocio_id=self.business.pk,
            tipo='logo',
            content_type='image/webp',
            size_bytes=1200,
        )

    def test_miembro_y_consumidor_no_pueden_solicitar_subida(self):
        for user in (self.member, self.consumer, self.other_owner):
            with self.subTest(user=user.pk):
                self.client.force_authenticate(user)
                response = self.client.post(
                    self.url,
                    {
                        'tipo': 'logo',
                        'content_type': 'image/webp',
                        'size_bytes': 1200,
                    },
                    format='json',
                )
                self.assertEqual(response.status_code, 403)

    def test_rechaza_tipo_y_tamano_invalidos(self):
        self.client.force_authenticate(self.owner)
        for payload in (
            {
                'tipo': 'avatar',
                'content_type': 'image/webp',
                'size_bytes': 1200,
            },
            {
                'tipo': 'logo',
                'content_type': 'image/gif',
                'size_bytes': 1200,
            },
            {
                'tipo': 'banner',
                'content_type': 'image/png',
                'size_bytes': 5001,
            },
        ):
            with self.subTest(payload=payload):
                response = self.client.post(self.url, payload, format='json')
                self.assertEqual(response.status_code, 400)

    def test_actualizacion_valida_imagen_de_su_bucket_y_negocio(self):
        self.client.force_authenticate(self.owner)
        url = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/{self.business.pk}/logo/{uuid4().hex}.webp'
        )
        with patch(
            'core.services.supabase_storage.validar_imagen_negocio',
            return_value=url,
        ) as validar:
            response = self.client.patch(
                f'/api/v1/negocio/actualizar/{self.business.pk}/',
                {'logo_url': url},
                format='json',
            )

        self.assertEqual(response.status_code, 200)
        self.business.refresh_from_db()
        self.assertEqual(self.business.logo_url, url)
        validar.assert_called_once_with(url, self.business.pk, 'logo')

    def test_actualizacion_rechaza_url_que_no_es_de_storage_del_negocio(self):
        self.client.force_authenticate(self.owner)
        response = self.client.patch(
            f'/api/v1/negocio/actualizar/{self.business.pk}/',
            {'logo_url': 'https://example.com/logo.jpg'},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_alta_de_negocio_rechaza_urls_de_imagen(self):
        self.client.force_authenticate(self.consumer)
        response = self.client.post(
            '/api/v1/negocio/crear/',
            {
                'nombre': 'Nuevo negocio',
                'direccion': 'Centro',
                'correo': 'nuevo-negocio@example.com',
                'categoria': self.business.categoria_id,
                'logo_url': 'https://example.com/logo.png',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            models.Negocio.objects.filter(correo='nuevo-negocio@example.com').exists(),
        )

    def test_reemplazar_imagen_programa_limpieza_despues_del_commit(self):
        anterior = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/{self.business.pk}/logo/{uuid4().hex}.png'
        )
        nueva = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/{self.business.pk}/logo/{uuid4().hex}.webp'
        )
        self.business.logo_url = anterior
        self.business.save(update_fields=['logo_url'])
        self.client.force_authenticate(self.owner)

        with patch(
            'core.services.supabase_storage.validar_imagen_negocio',
            return_value=nueva,
        ), patch(
            'core.services.supabase_storage.eliminar_imagen_negocio',
        ) as eliminar:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.patch(
                    f'/api/v1/negocio/actualizar/{self.business.pk}/',
                    {'logo_url': nueva},
                    format='json',
                )

        self.assertEqual(response.status_code, 200)
        eliminar.assert_called_once_with(anterior)

    def test_no_elimina_imagen_aun_referenciada_por_otro_campo(self):
        imagen = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/{self.business.pk}/logo/{uuid4().hex}.png'
        )
        self.business.logo_url = imagen
        self.business.banner_url = imagen
        self.business.save(update_fields=['logo_url', 'banner_url'])
        self.client.force_authenticate(self.owner)
        nueva = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/{self.business.pk}/logo/{uuid4().hex}.webp'
        )

        with patch(
            'core.services.supabase_storage.validar_imagen_negocio',
            return_value=nueva,
        ), patch(
            'core.services.supabase_storage.eliminar_imagen_negocio',
        ) as eliminar:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.patch(
                    f'/api/v1/negocio/actualizar/{self.business.pk}/',
                    {'logo_url': nueva},
                    format='json',
                )

        self.assertEqual(response.status_code, 200)
        eliminar.assert_not_called()

    def test_eliminar_negocio_limpia_sus_imagenes_despues_del_commit(self):
        logo = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/{self.business.pk}/logo/{uuid4().hex}.png'
        )
        banner = (
            'https://project.supabase.co/storage/v1/object/public/business-assets/'
            f'businesses/{self.business.pk}/banner/{uuid4().hex}.webp'
        )
        self.business.logo_url = logo
        self.business.banner_url = banner
        self.business.save(update_fields=['logo_url', 'banner_url'])
        admin = crear_usuario(rol='admin_sistema')
        self.client.force_authenticate(admin)

        with patch(
            'core.services.supabase_storage.eliminar_imagen_negocio',
        ) as eliminar:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.delete(
                    f'/api/v1/negocio/eliminar/{self.business.pk}/',
                )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(models.Negocio.objects.filter(pk=self.business.pk).exists())
        self.assertCountEqual(
            [call.args[0] for call in eliminar.call_args_list],
            [logo, banner],
        )
