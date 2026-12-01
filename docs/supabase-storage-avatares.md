# Avatares en Supabase Storage

El backend no almacena archivos de imagen. El móvil sube el avatar directamente
a Supabase Storage y después envía la URL pública al perfil. Django valida que
la URL pertenezca al bucket y a la carpeta del usuario autenticado.

## Bucket

Nombre por defecto: `avatars`.

Configuración recomendada:

- lectura pública para servir el avatar;
- escritura, actualización y borrado restringidos por RLS al propietario;
- límite de 5 MB;
- tipos permitidos: `image/jpeg`, `image/png`, `image/webp`.

SQL canónico e idempotente:

[`docs/sql/avatars_storage.sql`](./sql/avatars_storage.sql)

El archivo crea/actualiza el bucket, activa RLS y aplica políticas separadas para
lectura, alta, actualización y borrado. Las políticas de escritura exigen que el
primer segmento de la ruta sea `auth.uid()::text`; la actualización también
valida el nuevo nombre con `with check`, por lo que un usuario no puede mover su
objeto a la carpeta de otro.

El SQL del repositorio es una referencia reproducible; las políticas ya fueron
aplicadas al proyecto Supabase por el administrador. El backend no inspecciona
ni verifica el estado remoto de las políticas.

## Convención de ruta

```text
avatars/{supabase_uid}/{archivo}.jpg
```

Django exige que la URL empiece por:

```text
https://<proyecto>.supabase.co/storage/v1/object/public/avatars/{supabase_uid}/
```

No acepta otros hosts, otros buckets, `http://`, rutas fuera de la carpeta del
usuario ni URLs con query string.

## Flujo del cliente

1. El usuario elige una imagen con el selector del dispositivo.
2. La app sube el archivo a
   `avatars/{supabase_uid}/perfil-{marca}.{jpg|png|webp}` usando la sesión de
   Supabase. El cliente lee el archivo local con `expo-file-system`, valida tipo
   y tamaño antes de subirlo y conserva la extensión correspondiente al MIME.
3. Obtiene la URL pública.
4. Envía `PATCH /api/v1/autenticacion/perfil/`:

```json
{"foto_perfil":"https://<proyecto>.supabase.co/storage/v1/object/public/avatars/<uid>/perfil-uuid.jpg"}
```

5. Django descarga como máximo 5 MB, valida el contenido real como JPEG, PNG o
   WebP y guarda la URL en `Usuario.foto_perfil`. Se permiten hasta 4096 px por
   lado y 16 megapíxeles; se rechazan imágenes animadas.

Para quitar la foto se envía `{"foto_perfil": ""}`.
Al reemplazar o quitar un avatar, Django intenta borrar el objeto anterior
después del commit. Solo lo borra si ningún otro perfil referencia la misma URL.
Si Storage falla, el objeto queda disponible para que lo recoja la limpieza
periódica de archivos huérfanos.

## Baja de cuenta

En la eliminación de cuenta, Django usa la service role key para listar y
borrar por páginas todos los objetos bajo `avatars/{supabase_uid}/`. La limpieza
es idempotente: una carpeta vacía o un bucket inexistente se consideran
completados. Si Storage falla, la solicitud `0021`/`0022` queda en estado
`anonimizada` y el comando `reintentar_eliminaciones_cuenta` vuelve a intentar
la limpieza y el borrado de Supabase Auth.

## Variables del backend

```dotenv
SUPABASE_STORAGE_BUCKET_AVATARS=avatars
SUPABASE_STORAGE_MAX_BYTES=5242880
SUPABASE_STORAGE_ALLOWED_TYPES=image/jpeg,image/png,image/webp
```

`SUPABASE_SERVICE_ROLE_KEY` no se usa para subir avatares desde el móvil. El
backend sí la usa para firmar las subidas de imágenes de negocio y para la
limpieza de Storage al eliminar una cuenta, reemplazar un avatar y ejecutar el
comando de limpieza. Debe permanecer exclusivamente en el servidor.

## Limpieza de archivos huérfanos

Las subidas que no llegan a asociarse a un perfil pueden quedar en el bucket.
El comando `python manage.py limpiar_imagenes_storage --dry-run` muestra
candidatos sin borrarlos. Para ejecutar la limpieza:

```shell
python manage.py limpiar_imagenes_storage
```

Por defecto, elimina solo imágenes canónicas sin referencia en la base de datos
y con al menos 24 horas de antigüedad. Se puede ajustar la retención con
`--antiguedad-horas N`. Los objetos recientes o sin fecha de creación se
conservan. Se recomienda programar el comando diariamente y revisar errores de
Storage; las ejecuciones posteriores vuelven a intentar borrar objetos que
sigan huérfanos.

## Errores

La validación de la foto responde `400` como error de campo `foto_perfil` si:

- la URL no es del bucket/host/carpeta permitidos;
- el objeto no existe;
- el `Content-Type` no es una imagen permitida;
- el tamaño es cero, supera el límite o no se puede determinar;
- las dimensiones exceden 4096 px por lado o 16 megapíxeles, o la imagen es animada;
- Supabase Storage no responde.
