# Imágenes de negocios en Supabase Storage

Los logos y banners se guardan en el bucket público `business-assets`. El
backend autoriza cada subida con una URL firmada de Supabase Storage; el
cliente no recibe ni necesita la service role key.

## Políticas del bucket

Permite lectura pública con una política `SELECT` sobre
`bucket_id = 'business-assets'`. No agregues políticas `INSERT`, `UPDATE` ni
`DELETE` para `anon` o `authenticated`: la relación entre usuario y dueño del
negocio vive en Django. El endpoint de autorización la comprueba antes de
emitir el token firmado.

Las URLs firmadas se limitan a un objeto concreto, no permiten sobrescribirlo y
expiran a las dos horas. La aplicación debe subir mediante
`uploadToSignedUrl(path, token, archivo, { contentType, upsert: false })`.

## Rutas y límites

```text
businesses/{negocio_id}/logo/{uuid}.{jpg|png|webp}
businesses/{negocio_id}/banner/{uuid}.{jpg|png|webp}
```

El endpoint valida el tipo y el tamaño declarado antes de emitir la firma.
Supabase aplica además el límite de 5 MB y la lista de MIME permitidos al
archivo subido. Al guardar `logo_url` o `banner_url`, Django verifica que la URL
corresponda al host, bucket, negocio y tipo esperados, descarga como máximo 5 MB
y valida el formato real del archivo y sus dimensiones. Se aceptan JPEG, PNG y
WebP de hasta 4096 px por lado y 16 megapíxeles; se rechazan imágenes animadas.

## Flujo API

1. El dueño solicita `POST /api/v1/negocios/{id}/imagenes/subida/` con
   `tipo` (`logo` o `banner`), `content_type` y `size_bytes`.
2. Django confirma el permiso de administración del negocio y devuelve `bucket`,
   `path`, `token`, `public_url`, `content_type`, `max_bytes` y `expires_in`.
3. El cliente sube los bytes a Storage usando `uploadToSignedUrl`.
4. El cliente envía `public_url` en
   `PATCH /api/v1/negocio/actualizar/{id}/` como `logo_url` o `banner_url`.
5. Django comprueba los bytes y guarda la URL. El endpoint de creación de negocio
   no acepta `logo_url` ni `banner_url`: primero debe existir el negocio para
   autorizar la ruta de Storage y la propiedad.

El token firmado tiene una vigencia de dos horas; el rate limit para solicitar
firmas es 20 por hora y usuario. Al reemplazar una imagen o eliminar un negocio,
el backend intenta borrar los objetos anteriores después del commit y solo si
ningún negocio sigue haciendo referencia a ellos. Un fallo de limpieza se
registra en el log del backend sin revertir el cambio de base de datos. El
comando de limpieza periódica también vuelve a intentar eliminar objetos
huérfanos antiguos que sigan sin referencias, incluso si pertenecen a negocios
eliminados. Una subida completada cuyo cliente nunca guarda la URL se conserva
durante un periodo de gracia y luego se elimina.

## Limpieza de archivos huérfanos

Primero inspecciona qué se eliminaría:

```shell
python manage.py limpiar_imagenes_storage --dry-run
```

La ejecución normal borra imágenes válidas en ambos buckets (`business-assets`
y `avatars`) que no estén asociadas a ningún negocio o perfil y tengan al menos
24 horas. La ventana evita interferir con una subida que aún no se ha asociado.
Se puede ajustar con `--antiguedad-horas N`; objetos sin metadata de fecha se
conservan. Programa el comando, por ejemplo, una vez al día. Si Storage rechaza
un borrado o falla temporalmente, el comando termina con error y la siguiente
ejecución vuelve a intentar la limpieza.

La limpieza inmediata de imágenes reemplazadas/eliminadas sigue ejecutándose
tras el commit de base de datos; el comando periódico sirve como recuperación
de fallos y como recolector de subidas que nunca se asociaron.

## Variables

```dotenv
SUPABASE_URL=https://<proyecto>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<solo-en-el-servidor>
SUPABASE_STORAGE_BUCKET_BUSINESS_ASSETS=business-assets
SUPABASE_STORAGE_MAX_BYTES=5242880
SUPABASE_STORAGE_ALLOWED_TYPES=image/jpeg,image/png,image/webp
THROTTLE_NEGOCIO_IMAGEN_SUBIDA=20/hour
```

`SUPABASE_SERVICE_ROLE_KEY` acepta una clave secreta `sb_secret_…` o una
clave legacy `service_role` de Supabase. Debe permanecer exclusivamente en el backend. No
se necesita una migración de base de datos: se reutilizan `Negocio.logo_url` y
`Negocio.banner_url`.
