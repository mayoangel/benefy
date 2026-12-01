"""Operaciones de imágenes de perfil y negocio en Supabase Storage."""

import json
import re
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from django.conf import settings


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
            'La limpieza de avatares en Supabase Storage no está configurada.',
        )


class ImagenNegocioInvalida(Exception):
    pass


def _storage_configurado():
    return bool(settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY)


def _headers():
    return {
        'Authorization': f'Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}',
        'apikey': settings.SUPABASE_SERVICE_ROLE_KEY,
        'Accept': 'application/json',
        'Content-Type': 'application/json',
    }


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


def validar_foto_perfil(url, supabase_uid):
    """Valida URL, pertenencia, tipo y tamaño del objeto en Supabase Storage.

    El bucket debe ser de lectura pública y escritura restringida por RLS. La
    comprobación HEAD confirma que el objeto existe y que su metadata declarada
    corresponde a una imagen permitida.
    """
    url = _validar_pertenencia(url, supabase_uid)
    request = Request(
        url,
        method='HEAD',
        headers={'Accept': 'image/*', 'User-Agent': 'Benefy/1.0'},
    )
    try:
        with build_opener(NoRedirects()).open(request, timeout=5) as response:
            content_type = (response.headers.get('Content-Type') or '').split(';', 1)[0].strip().lower()
            content_length = response.headers.get('Content-Length')
    except HTTPError as error:
        if error.code == 404:
            raise FotoPerfilInvalida(
                'La foto no existe en Supabase Storage.',
            ) from None
        raise FotoPerfilInvalida(
            'No se pudo verificar la foto en Supabase Storage.',
        ) from None
    except (URLError, TimeoutError, OSError, ValueError, HTTPException):
        raise FotoPerfilInvalida(
            'No se pudo verificar la foto en Supabase Storage.',
        ) from None

    if content_type not in settings.SUPABASE_STORAGE_ALLOWED_TYPES:
        raise FotoPerfilInvalida(
            'La foto debe ser JPEG, PNG o WebP.',
        )
    try:
        tamano = int(content_length or '')
    except (TypeError, ValueError):
        raise FotoPerfilInvalida(
            'No se pudo determinar el tamaño de la foto.',
        ) from None
    if tamano <= 0 or tamano > settings.SUPABASE_STORAGE_MAX_BYTES:
        raise FotoPerfilInvalida(
            'La foto excede el tamaño máximo permitido.',
        )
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


def eliminar_imagen_negocio(ruta, negocio_id):
    """Elimina un objeto generado por Benefy dentro de su carpeta de negocio."""
    if ruta_imagen_negocio(
        f'{settings.SUPABASE_URL}/storage/v1/object/public/'
        f'{quote(settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS, safe="")}/'
        f'{quote(ruta, safe="/")}',
        negocio_id,
    ) != ruta:
        raise ErrorSupabaseStorage(
            'La ruta de la imagen no pertenece al negocio indicado.',
        )
    bucket = quote(settings.SUPABASE_STORAGE_BUCKET_NEGOCIOS, safe='')
    _solicitud(
        'DELETE',
        f'{settings.SUPABASE_URL}/storage/v1/object/{bucket}',
        {'prefixes': [ruta]},
        permitir_404=True,
    )
