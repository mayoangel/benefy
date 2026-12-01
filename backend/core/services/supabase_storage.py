"""Operaciones de imágenes de perfil y negocio en Supabase Storage."""

import json
import re
import uuid
import warnings
from datetime import timedelta, timezone as datetime_timezone
from http.client import HTTPException
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime


class FotoPerfilInvalida(Exception):
    codigo = 'foto_invalida'

    def __init__(self, detalle='La foto de perfil no es válida.'):
        super().__init__(detalle)
        self.detalle = detalle


class ErrorSupabaseStorage(Exception):
    def __init__(self, detalle, status_code=None):
        super().__init__(detalle)
        self.detalle = detalle
        self.status_code = status_code


class SupabaseStorageNoConfigurado(ErrorSupabaseStorage):
    def __init__(self):
        super().__init__(
            'La integración con Supabase Storage no está configurada.',
        )


class ImagenNegocioInvalida(Exception):
    def __init__(self, detalle='La imagen del negocio no es válida.'):
        super().__init__(detalle)
        self.detalle = detalle


def _storage_configurado():
    return bool(settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY)


def _headers():
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    headers = {
        'apikey': key,
        'Accept': 'application/json',
        'Content-Type': 'application/json',
    }
    if not key.startswith('sb_secret_'):
        headers['Authorization'] = f'Bearer {key}'
    return headers


def _solicitud(method, url, body=None, timeout=10, permitir_404=False):
    if not _storage_configurado():
        raise SupabaseStorageNoConfigurado()
    data = json.dumps(body).encode('utf-8') if body is not None else None
    request = Request(url, data=data, method=method, headers=_headers())
    try:
        with build_opener(NoRedirects()).open(request, timeout=timeout) as response:
            raw = response.read()
            if not raw:
                return response.status, None
            try:
                return response.status, json.loads(raw.decode('utf-8'))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ErrorSupabaseStorage(
                    'Supabase Storage devolvió una respuesta inválida.',
                ) from exc
    except HTTPError as error:
        if error.code == 404 and permitir_404:
            return 404, None
        raise ErrorSupabaseStorage(
            f'Supabase Storage rechazó la operación (HTTP {error.code}).',
            status_code=error.code,
        ) from None
    except (URLError, TimeoutError, OSError, ValueError, HTTPException):
        raise ErrorSupabaseStorage(
            'No se pudo contactar a Supabase Storage.',
        ) from None


def listar_avatares(supabase_uid, timeout=10):
    """Lista los objetos de la carpeta del usuario (máximo 100 por página)."""
    if not supabase_uid:
        raise ErrorSupabaseStorage('La identidad del usuario no está disponible.')
    bucket = settings.SUPABASE_STORAGE_BUCKET_AVATARS
    url = f'{settings.SUPABASE_URL}/storage/v1/object/list/{bucket}'
    status, payload = _solicitud(
        'POST',
        url,
        {'prefix': str(supabase_uid), 'limit': 100, 'offset': 0},
        timeout=timeout,
        permitir_404=True,
    )
    if status == 404 or payload is None:
        return []
    if not isinstance(payload, list):
        raise ErrorSupabaseStorage('Supabase Storage devolvió un listado inválido.')
    return payload


def eliminar_avatar(supabase_uid, timeout=10):
    """Elimina todos los objetos bajo la carpeta del usuario, por páginas.

    La operación es idempotente: un bucket inexistente o una carpeta vacía se
    considera limpieza completada.
    """
    if not supabase_uid:
        raise ErrorSupabaseStorage('La identidad del usuario no está disponible.')
    uid = str(supabase_uid)
    bucket = settings.SUPABASE_STORAGE_BUCKET_AVATARS
    url = f'{settings.SUPABASE_URL}/storage/v1/object/{bucket}'

    for _ in range(100):
        objetos = listar_avatares(uid, timeout=timeout)
        if not objetos:
            return True
        rutas = []
        for objeto in objetos:
            nombre = objeto.get('name') if isinstance(objeto, dict) else None
            if not isinstance(nombre, str) or not nombre.strip():
                continue
            nombre = nombre.strip().lstrip('/')
            ruta = nombre if nombre.startswith(f'{uid}/') else f'{uid}/{nombre}'
            partes = ruta.split('/')
            if ruta == uid or not ruta.startswith(f'{uid}/') or '..' in partes:
                continue
            rutas.append(ruta)
        if not rutas:
            raise ErrorSupabaseStorage(
                'No se pudieron identificar los objetos de avatar del usuario.',
            )
        _solicitud(
            'DELETE', url, {'prefixes': rutas},
            timeout=timeout, permitir_404=True,
        )
    raise ErrorSupabaseStorage(
        'La limpieza de avatares excedió el número de páginas permitido.',
    )


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _base_publica():
    bucket = settings.SUPABASE_STORAGE_BUCKET_AVATARS
    return f'{settings.SUPABASE_URL}/storage/v1/object/public/{bucket}/'


def _validar_pertenencia(url, supabase_uid):
    if not settings.SUPABASE_URL:
        raise FotoPerfilInvalida(
            'La validación de fotos no está configurada en este entorno.',
        )
    if not supabase_uid:
        raise FotoPerfilInvalida(
            'El perfil no tiene una identidad Supabase para validar la foto.',
        )

    base = urlsplit(_base_publica())
    parsed = urlsplit(url)
    if (
        parsed.scheme != 'https'
        or parsed.netloc != base.netloc
        or parsed.query
        or parsed.fragment
        or not parsed.path.startswith(base.path)
    ):
        raise FotoPerfilInvalida(
            'La foto debe pertenecer al bucket de avatares de Benefy.',
        )

    ruta = unquote(parsed.path[len(base.path):])
    partes = [parte for parte in ruta.split('/') if parte]
    uid = str(supabase_uid)
    if len(partes) < 2 or partes[0] != uid or '..' in partes:
        raise FotoPerfilInvalida(
            'La foto debe estar en la carpeta del usuario autenticado.',
        )
    return url


def _ruta_avatar_objeto(url, supabase_uid):
    _validar_pertenencia(url, supabase_uid)
    base = urlsplit(_base_publica())
    parsed = urlsplit(url)
    ruta = unquote(parsed.path[len(base.path):])
    partes = ruta.split('/')
    if (
        len(partes) != 2
        or partes[0] != str(supabase_uid)
        or any(parte in ('', '.', '..') for parte in partes)
        or partes[1].startswith('.')
        or partes[1].rsplit('.', 1)[-1].lower() not in ('jpg', 'jpeg', 'png', 'webp')
    ):
        raise FotoPerfilInvalida(
            'La ruta no corresponde a un archivo de avatar individual.',
        )
    return ruta


def eliminar_avatar_objeto(url, supabase_uid, timeout=10):
    """Elimina un único avatar, solo si pertenece al usuario indicado."""
    ruta = _ruta_avatar_objeto(url, supabase_uid)
    bucket = settings.SUPABASE_STORAGE_BUCKET_AVATARS
    _solicitud(
        'DELETE',
        f'{settings.SUPABASE_URL}/storage/v1/object/{quote(bucket, safe="")}',
        {'prefixes': [ruta]},
        timeout=timeout,
        permitir_404=True,
    )
    return True


def validar_foto_perfil(url, supabase_uid):
    """Valida URL, pertenencia y contenido real del objeto en Supabase Storage.

    El bucket debe ser de lectura pública y escritura restringida por RLS. La
    descarga está acotada al tamaño máximo y valida formato y dimensiones.
    """
    url = _validar_pertenencia(url, supabase_uid)
    _validar_bytes_imagen(url, FotoPerfilInvalida)
    return url


_EXTENSIONES_IMAGEN = {
    'image/jpeg': 'jpg',
    'image/png': 'png',
    'image/webp': 'webp',
}
_FORMATOS_IMAGEN = {
    'JPEG': 'image/jpeg',
    'PNG': 'image/png',
    'WEBP': 'image/webp',
}
_IMAGEN_MAX_LADO = 4096
_IMAGEN_MAX_PIXELES = 16_777_216


def _validar_bytes_imagen(url, error_cls, content_type_esperado=None):
    request = Request(
        url,
        headers={'Accept': 'image/jpeg,image/png,image/webp', 'User-Agent': 'Benefy/1.0'},
    )
    try:
        with build_opener(NoRedirects()).open(request, timeout=10) as response:
            content_type = (
                response.headers.get('Content-Type') or ''
            ).split(';', 1)[0].strip().lower()
            content_length = response.headers.get('Content-Length')
            try:
                tamano_declarado = int(content_length) if content_length else None
            except ValueError:
                raise error_cls(
                    'No se pudo determinar el tamaño de la imagen.',
                ) from None
            if (
                content_type not in settings.SUPABASE_STORAGE_ALLOWED_TYPES
                or (
                    content_type_esperado
                    and content_type != content_type_esperado
                )
            ):
                raise error_cls('El tipo MIME de la imagen no es válido.')
            if tamano_declarado is not None and (
                tamano_declarado <= 0
                or tamano_declarado > settings.SUPABASE_STORAGE_MAX_BYTES
            ):
                raise error_cls('La imagen excede el tamaño máximo permitido.')
            contenido = response.read(settings.SUPABASE_STORAGE_MAX_BYTES + 1)
    except HTTPError as error:
        if error.code == 404:
            raise error_cls('La imagen no existe en Supabase Storage.') from None
        raise error_cls(
            'No se pudo verificar la imagen en Supabase Storage.',
        ) from None
    except (URLError, TimeoutError, OSError, ValueError, HTTPException):
        raise error_cls(
            'No se pudo verificar la imagen en Supabase Storage.',
        ) from None

    if (
        not contenido
        or len(contenido) > settings.SUPABASE_STORAGE_MAX_BYTES
        or (
            tamano_declarado is not None
            and len(contenido) != tamano_declarado
        )
    ):
        raise error_cls('La imagen excede el tamaño máximo permitido.')

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(contenido)) as imagen:
                formato = imagen.format
                ancho, alto = imagen.size
                if (
                    ancho <= 0
                    or alto <= 0
                    or ancho > _IMAGEN_MAX_LADO
                    or alto > _IMAGEN_MAX_LADO
                    or ancho * alto > _IMAGEN_MAX_PIXELES
                    or getattr(imagen, 'n_frames', 1) != 1
                ):
                    raise error_cls(
                        'Las dimensiones de la imagen exceden el máximo permitido '
                        '(4096 px por lado y 16 megapíxeles).',
                    )
                imagen.verify()
    except error_cls:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
    ):
        raise error_cls(
            'El archivo no contiene una imagen JPEG, PNG o WebP válida.',
        ) from None

    if _FORMATOS_IMAGEN.get(formato) != content_type:
        raise error_cls(
            'El tipo MIME declarado no coincide con el contenido de la imagen.',
        )


def _ruta_imagen_negocio(url, negocio_id=None, tipo=None):
    try:
        bucket = getattr(
            settings,
            'SUPABASE_STORAGE_BUCKET_BUSINESS_ASSETS',
            settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS,
        )
        base = (
            f'{settings.SUPABASE_URL}/storage/v1/object/public/'
            f'{quote(bucket, safe="")}/'
        )
        base_parsed = urlsplit(base)
        parsed = urlsplit(url)
    except (TypeError, ValueError):
        return None
    if (
        parsed.scheme != 'https'
        or parsed.netloc != base_parsed.netloc
        or parsed.query
        or parsed.fragment
        or not parsed.path.startswith(base_parsed.path)
    ):
        return None
    ruta = unquote(parsed.path[len(base_parsed.path):])
    partes = ruta.split('/')
    if (
        len(partes) != 4
        or partes[0] != 'businesses'
        or not partes[1].isdigit()
        or (negocio_id is not None and partes[1] != str(negocio_id))
        or (tipo is not None and partes[2] != tipo)
        or partes[2] not in ('logo', 'banner')
        or any(parte in ('', '.', '..') for parte in partes)
    ):
        return None
    nombre_partes = partes[3].rsplit('.', 1)
    if (
        len(nombre_partes) != 2
        or len(nombre_partes[0]) != 32
        or any(caracter not in '0123456789abcdef' for caracter in nombre_partes[0])
        or nombre_partes[1] not in ('jpg', 'png', 'webp')
    ):
        return None
    return ruta, nombre_partes[1]


def crear_subida_firmada_negocio(negocio_id, tipo, content_type, size_bytes):
    """Emite una autorización de un solo objeto para subir una imagen de negocio."""
    if not _storage_configurado():
        raise SupabaseStorageNoConfigurado()
    if tipo not in ('logo', 'banner'):
        raise ImagenNegocioInvalida('El tipo de imagen no está habilitado.')
    if content_type not in settings.SUPABASE_STORAGE_ALLOWED_TYPES:
        raise ImagenNegocioInvalida('El formato de imagen no está habilitado.')
    if content_type not in _EXTENSIONES_IMAGEN:
        raise ImagenNegocioInvalida('El formato de imagen no está habilitado.')
    if size_bytes <= 0 or size_bytes > settings.SUPABASE_STORAGE_MAX_BYTES:
        raise ImagenNegocioInvalida('La imagen excede el tamaño máximo permitido.')

    bucket = settings.SUPABASE_STORAGE_BUCKET_BUSINESS_ASSETS
    ruta = (
        f'businesses/{negocio_id}/{tipo}/'
        f'{uuid.uuid4().hex}.{_EXTENSIONES_IMAGEN[content_type]}'
    )
    url = (
        f'{settings.SUPABASE_URL}/storage/v1/object/upload/sign/'
        f'{quote(bucket, safe="")}/{quote(ruta, safe="/")}'
    )
    _, payload = _solicitud('POST', url, {})
    signed_url = payload.get('url') if isinstance(payload, dict) else None
    if not isinstance(signed_url, str):
        raise ErrorSupabaseStorage(
            'Supabase Storage devolvió una URL de subida inválida.',
            status_code=502,
        )
    parsed = urlsplit(signed_url)
    if parsed.scheme or parsed.netloc:
        origin = urlsplit(settings.SUPABASE_URL)
        if parsed.scheme != 'https' or parsed.netloc != origin.netloc:
            raise ErrorSupabaseStorage(
                'Supabase Storage devolvió una URL de subida inválida.',
                status_code=502,
            )
    ruta_firmada = unquote(parsed.path)
    sufijo_esperado = (
        f'/object/upload/sign/{bucket}/{ruta}'
    )
    tokens = parse_qs(parsed.query).get('token', [])
    if not ruta_firmada.endswith(sufijo_esperado) or len(tokens) != 1 or not tokens[0]:
        raise ErrorSupabaseStorage(
            'Supabase Storage devolvió una URL de subida inválida.',
            status_code=502,
        )

    public_url = (
        f'{settings.SUPABASE_URL}/storage/v1/object/public/'
        f'{quote(bucket, safe="")}/{quote(ruta, safe="/")}'
    )
    return {
        'bucket': bucket,
        'path': ruta,
        'token': tokens[0],
        'public_url': public_url,
        'content_type': content_type,
        'max_bytes': settings.SUPABASE_STORAGE_MAX_BYTES,
        'expires_in': 7200,
    }


def validar_imagen_negocio(url, negocio_id, tipo):
    """Valida la ruta, metadata, contenido y dimensiones de una imagen."""
    if not settings.SUPABASE_URL:
        raise ImagenNegocioInvalida(
            'La validación de imágenes de negocio no está configurada.',
        )
    ruta_imagen = _ruta_imagen_negocio(url, negocio_id, tipo)
    if ruta_imagen is None:
        raise ImagenNegocioInvalida(
            'La imagen debe pertenecer al bucket, negocio y tipo correspondientes.',
        )
    _, extension = ruta_imagen
    content_type = {
        extension: mime
        for mime, extension in _EXTENSIONES_IMAGEN.items()
    }[extension]
    _validar_bytes_imagen(url, ImagenNegocioInvalida, content_type)
    return url


def leer_imagen_negocio(archivo):
    """Valida el contenido real de un archivo antes de subirlo."""
    if not archivo.size or archivo.size > settings.SUPABASE_STORAGE_MAX_BYTES:
        raise ImagenNegocioInvalida(
            'La imagen debe pesar más de 0 y no exceder 5 MB.',
        )
    try:
        contenido = archivo.read()
    except OSError:
        raise ImagenNegocioInvalida(
            'No se pudo leer el archivo seleccionado.',
        ) from None
    if not contenido or len(contenido) > settings.SUPABASE_STORAGE_MAX_BYTES:
        raise ImagenNegocioInvalida(
            'La imagen debe pesar más de 0 y no exceder 5 MB.',
        )

    tipo = None
    extension = None
    if contenido.startswith(b'\x89PNG\r\n\x1a\n'):
        tipo, extension = 'image/png', 'png'
    elif contenido.startswith(b'\xff\xd8\xff'):
        tipo, extension = 'image/jpeg', 'jpg'
    elif (
        len(contenido) >= 12
        and contenido.startswith(b'RIFF')
        and contenido[8:12] == b'WEBP'
    ):
        tipo, extension = 'image/webp', 'webp'

    if tipo is None or tipo not in settings.SUPABASE_STORAGE_ALLOWED_TYPES:
        raise ImagenNegocioInvalida(
            'El archivo debe ser una imagen PNG, JPG o WebP válida.',
        )
    return contenido, tipo, extension


def subir_imagen_negocio(negocio_id, campo, contenido, tipo, extension):
    """Sube una imagen validada y devuelve su URL pública y ruta privada."""
    if campo not in ('logo', 'banner'):
        raise ValueError('El tipo de imagen de negocio no es válido.')
    if not _storage_configurado():
        raise ErrorSupabaseStorage(
            'La carga de imágenes de negocio no está configurada en el servidor.',
        )

    bucket = settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS
    ruta = f'{negocio_id}/{campo}-{uuid4().hex}.{extension}'
    objeto = f'{quote(bucket, safe="")}/{quote(ruta, safe="/")}'
    url = f'{settings.SUPABASE_URL}/storage/v1/object/{objeto}'
    request = Request(
        url,
        data=contenido,
        method='POST',
        headers={
            'Authorization': f'Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}',
            'apikey': settings.SUPABASE_SERVICE_ROLE_KEY,
            'Content-Type': tipo,
            'Cache-Control': 'max-age=3600',
            'x-upsert': 'false',
        },
    )
    try:
        with build_opener(NoRedirects()).open(request, timeout=15):
            pass
    except HTTPError as error:
        raise ErrorSupabaseStorage(
            f'Supabase Storage rechazó la imagen (HTTP {error.code}).',
            status_code=error.code,
        ) from None
    except (URLError, TimeoutError, OSError, ValueError, HTTPException):
        raise ErrorSupabaseStorage(
            'No se pudo subir la imagen a Supabase Storage.',
        ) from None

    public_url = (
        f'{settings.SUPABASE_URL}/storage/v1/object/public/{objeto}'
    )
    return public_url, ruta


def ruta_imagen_negocio(url, negocio_id):
    """Devuelve solo rutas de imágenes Benefy válidas del negocio indicado."""
    if not url:
        return None
    ruta_firmada = _ruta_imagen_negocio(url, negocio_id)
    if ruta_firmada is not None:
        return ruta_firmada[0]
    bucket = settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS
    base = urlsplit(
        f'{settings.SUPABASE_URL}/storage/v1/object/public/{quote(bucket, safe="")}/',
    )
    parsed = urlsplit(url)
    if (
        parsed.scheme != base.scheme
        or parsed.netloc != base.netloc
        or parsed.query
        or parsed.fragment
        or not parsed.path.startswith(base.path)
    ):
        return None
    ruta = unquote(parsed.path[len(base.path):])
    if re.fullmatch(
        rf'{negocio_id}/(?:logo|banner)-[0-9a-f]{{32}}\.(?:jpg|png|webp)',
        ruta,
    ):
        return ruta
    return None


def _ruta_imagen_negocio_legacy(url):
    """Reconoce rutas de negocio generadas por la carga multipart anterior."""
    try:
        bucket = settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS
        base = (
            f'{settings.SUPABASE_URL}/storage/v1/object/public/'
            f'{quote(bucket, safe="")}/'
        )
        base_parsed = urlsplit(base)
        parsed = urlsplit(url)
    except (TypeError, ValueError):
        return None
    if (
        parsed.scheme != 'https'
        or parsed.netloc != base_parsed.netloc
        or parsed.query
        or parsed.fragment
        or not parsed.path.startswith(base_parsed.path)
    ):
        return None
    ruta = unquote(parsed.path[len(base_parsed.path):])
    coincidencia = re.fullmatch(
        r'(?P<negocio_id>\d+)/(?:logo|banner)-[0-9a-f]{32}\.(?:jpg|png|webp)',
        ruta,
    )
    if coincidencia is None:
        return None
    if ruta_imagen_negocio(url, int(coincidencia.group('negocio_id'))) != ruta:
        return None
    return ruta


def eliminar_imagen_negocio(ruta_o_url, negocio_id=None):
    """Elimina solo una imagen canónica del bucket y negocio correspondientes."""
    if negocio_id is None:
        ruta_firmada = _ruta_imagen_negocio(ruta_o_url)
        ruta = ruta_firmada[0] if ruta_firmada is not None else (
            _ruta_imagen_negocio_legacy(ruta_o_url)
        )
        if ruta is None:
            raise ImagenNegocioInvalida(
                'La URL no corresponde a una imagen administrada por Benefy.',
            )
        bucket = (
            settings.SUPABASE_STORAGE_BUCKET_BUSINESS_ASSETS
            if ruta_firmada is not None
            else settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS
        )
    else:
        ruta = ruta_o_url
        url_publica = (
            f'{settings.SUPABASE_URL}/storage/v1/object/public/'
            f'{quote(settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS, safe="")}/'
            f'{quote(ruta, safe="/")}'
        )
        if ruta_imagen_negocio(url_publica, negocio_id) != ruta:
            raise ImagenNegocioInvalida(
                'La ruta de la imagen no pertenece al negocio indicado.',
            )
        bucket = settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS

    _solicitud(
        'DELETE',
        f'{settings.SUPABASE_URL}/storage/v1/object/{quote(bucket, safe="")}',
        {'prefixes': [ruta]},
        permitir_404=True,
    )
    return True


def _listar_objetos(bucket, prefix, timeout=10, page_size=100):
    url = (
        f'{settings.SUPABASE_URL}/storage/v1/object/list/'
        f'{quote(bucket, safe="")}'
    )
    objetos = []
    offset = 0
    while True:
        _, payload = _solicitud(
            'POST',
            url,
            {'prefix': prefix, 'limit': page_size, 'offset': offset},
            timeout=timeout,
        )
        if not isinstance(payload, list):
            raise ErrorSupabaseStorage(
                'Supabase Storage devolvió un listado inválido.',
            )
        objetos.extend(payload)
        if len(payload) < page_size:
            return objetos
        offset += len(payload)


def _nombre_relativo(objeto, prefix):
    if not isinstance(objeto, dict):
        return None
    nombre = objeto.get('name')
    if not isinstance(nombre, str) or not nombre:
        return None
    if nombre.startswith(f'{prefix}/'):
        nombre = nombre[len(prefix) + 1:]
    if '/' in nombre or nombre in ('.', '..'):
        return None
    return nombre


def _fecha_creacion_objeto(objeto):
    if not isinstance(objeto, dict):
        return None
    valor = objeto.get('created_at') or objeto.get('updated_at')
    if not isinstance(valor, str):
        return None
    try:
        fecha = parse_datetime(valor)
    except ValueError:
        return None
    if fecha is not None and timezone.is_naive(fecha):
        fecha = timezone.make_aware(fecha, datetime_timezone.utc)
    return fecha


def _url_publica(bucket, ruta):
    return (
        f'{settings.SUPABASE_URL}/storage/v1/object/public/'
        f'{quote(bucket, safe="")}/{quote(ruta, safe="/")}'
    )


def limpiar_archivos_huerfanos(antiguedad=timedelta(hours=24), dry_run=False):
    """Elimina imágenes antiguas de ambos buckets que no estén en la base."""
    if not isinstance(antiguedad, timedelta) or antiguedad <= timedelta(0):
        raise ValueError('La antigüedad debe ser un intervalo positivo.')

    from core import models

    ahora = timezone.now()
    resultado = {
        'revisados': 0,
        'candidatos': 0,
        'eliminados': 0,
        'omitidos_recientes': 0,
        'omitidos_sin_fecha': 0,
        'rutas_candidatas': [],
        'errores': [],
    }

    rutas_referenciadas = set()
    for logo, banner in models.Negocio.objects.values_list('logo_url', 'banner_url'):
        for url in (logo, banner):
            if not url:
                continue
            ruta = _ruta_imagen_negocio(url)
            if ruta is not None:
                rutas_referenciadas.add(ruta[0])

    usuarios = list(
        models.Usuario.objects.exclude(supabase_uid__isnull=True)
        .values_list('supabase_uid', 'foto_perfil'),
    )
    rutas_avatar_referenciadas = set()
    for uid, foto in usuarios:
        if not foto:
            continue
        try:
            rutas_avatar_referenciadas.add(_ruta_avatar_objeto(foto, uid))
        except FotoPerfilInvalida:
            continue

    def procesar(bucket, ruta, objeto, url, eliminar):
        resultado['revisados'] += 1
        if ruta in rutas_referenciadas or ruta in rutas_avatar_referenciadas:
            return
        fecha = _fecha_creacion_objeto(objeto)
        if fecha is None:
            resultado['omitidos_sin_fecha'] += 1
            return
        if ahora - fecha < antiguedad:
            resultado['omitidos_recientes'] += 1
            return
        resultado['candidatos'] += 1
        resultado['rutas_candidatas'].append(f'{bucket}/{ruta}')
        if dry_run:
            return
        try:
            eliminar(url)
        except (ErrorSupabaseStorage, ImagenNegocioInvalida, FotoPerfilInvalida) as exc:
            resultado['errores'].append({
                'ruta': f'{bucket}/{ruta}',
                'detalle': getattr(exc, 'detalle', str(exc)),
            })
            return
        resultado['eliminados'] += 1

    bucket_negocios = settings.SUPABASE_STORAGE_BUCKET_BUSINESS_ASSETS
    for negocio_obj in _listar_objetos(bucket_negocios, 'businesses'):
        negocio_nombre = _nombre_relativo(negocio_obj, 'businesses')
        if not negocio_nombre or not negocio_nombre.isdigit():
            continue
        negocio_prefix = f'businesses/{negocio_nombre}'
        for tipo_obj in _listar_objetos(bucket_negocios, negocio_prefix):
            tipo = _nombre_relativo(tipo_obj, negocio_prefix)
            if tipo not in ('logo', 'banner'):
                continue
            tipo_prefix = f'{negocio_prefix}/{tipo}'
            for imagen_obj in _listar_objetos(bucket_negocios, tipo_prefix):
                nombre = _nombre_relativo(imagen_obj, tipo_prefix)
                if not nombre:
                    continue
                ruta = f'{tipo_prefix}/{nombre}'
                url = _url_publica(bucket_negocios, ruta)
                ruta_validada = _ruta_imagen_negocio(url)
                if ruta_validada is None or ruta_validada[0] != ruta:
                    continue
                procesar(
                    bucket_negocios,
                    ruta,
                    imagen_obj,
                    url,
                    eliminar_imagen_negocio,
                )

    bucket_avatares = settings.SUPABASE_STORAGE_BUCKET_AVATARS
    for uid, _ in usuarios:
        prefijo_uid = str(uid)
        for imagen_obj in _listar_objetos(bucket_avatares, prefijo_uid):
            nombre = _nombre_relativo(imagen_obj, prefijo_uid)
            if not nombre:
                continue
            ruta = f'{prefijo_uid}/{nombre}'
            url = _url_publica(bucket_avatares, ruta)
            try:
                ruta_validada = _ruta_avatar_objeto(url, uid)
            except FotoPerfilInvalida:
                continue
            procesar(
                bucket_avatares,
                ruta_validada,
                imagen_obj,
                url,
                lambda avatar_url, avatar_uid=uid: eliminar_avatar_objeto(
                    avatar_url, avatar_uid,
                ),
            )

    return resultado
