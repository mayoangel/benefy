# Cuentas y dataset de demostración

El dataset de presentación crea negocios, sucursales, cuentas y actividad
histórica para revisar las interfaces con información real de la API. Es
opcional: no se genera al arrancar la aplicación.

## Cuentas incluidas

El seed provisiona estas identidades de Supabase Auth, con correo confirmado:

| Perfil | Correo | Rol |
| --- | --- | --- |
| Administración | `admin@benefy.com` | Administrador del sistema |
| Negocio | `business@benefy.com` | Dueño de los negocios de muestra |
| Consumidor principal | `user@benefy.com` | Consumidor sin acceso al portal de negocio |
| Supervisión | `supervisor@benefy.com` | Supervisor de sucursal |
| Empleado | `employee@benefy.com` | Empleado de sucursal |
| Consumidores de muestra | `cliente01@benefy.example.invalid` a `cliente59@benefy.example.invalid` | Consumidores |

Las contraseñas las defines tú en `.env`; el repositorio no incluye contraseñas
predeterminadas. Añade estos valores solo si vas a ejecutar el seed:

```dotenv
SUPABASE_SEED_ADMIN_KEY=sb_secret_TU_CLAVE_SECRETA_DE_SERVIDOR
BENEFY_SHOWCASE_PASSWORDS='{"admin":"CAMBIA_ESTA_CLAVE","business":"CAMBIA_ESTA_CLAVE","user":"CAMBIA_ESTA_CLAVE","supervisor":"CAMBIA_ESTA_CLAVE","employee":"CAMBIA_ESTA_CLAVE","customers":"CAMBIA_ESTA_CLAVE"}'
```

Reemplaza cada ejemplo por contraseñas de prueba seguras (mínimo 6 caracteres)
y no compartidas con otras cuentas. `customers` aplica a las 59 cuentas
`clienteNN`. Trata `SUPABASE_SEED_ADMIN_KEY` como una credencial privilegiada:
no la pongas en el frontend, no la publiques y no la subas a Git.

## Datos que crea

Incluye cuatro negocios de muestra, seis sucursales y 60 perfiles consumidores
(el usuario principal más 59 cuentas `clienteNN`), con visitas y operaciones
históricas para mostrar actividad, puntos, tarjetas, recompensas, cupones y
canjes. Los perfiles de supervisor y empleado tienen una membresía por negocio,
asignada a la primera sucursal de cada uno.

## Inicialización protegida

`python dev.py demo-init` crea primero un respaldo verificado y luego escribe
cuentas en Supabase Auth y datos de aplicación en PostgreSQL. El launcher valida
que ambos servicios apunten al proyecto de demostración autorizado fijado en el
código; el comando falla deliberadamente en proyectos distintos. También exige
que `.env` tenga las credenciales correspondientes y que el esquema de base de
datos esté preparado.

Antes de ejecutar:

1. Confirma con el responsable del entorno que ese proyecto Supabase es el
   destino correcto y que tienes autorización para modificarlo.
2. Revisa `.env` y confirma que Auth y PostgreSQL pertenecen al mismo proyecto.
3. Configura las contraseñas locales y la clave Admin de Auth de seed.
4. Comprueba el estado con `python dev.py check` y que PostgreSQL ya tenga las
   migraciones requeridas.
5. Ejecuta `python dev.py demo-init` solo después de confirmar el destino.

El seed por defecto es de solo lectura si se invoca directamente con
`manage.py seed_demo`; no lo confundas con `demo-init`. `python dev.py demo-reset`
es una operación de reemplazo de datos y cuentas existentes: no la uses para
iniciar el entorno ni para corregir un login; requiere autorización explícita y
genera un respaldo antes de proceder.

## Alternativa local

`BENEFY_DB_MODE=local` usa un PostgreSQL aislado en Docker. Los seeds locales
funcionan con perfiles offline para pruebas, pero esos perfiles no corresponden
a identidades de Supabase Auth y no sirven para iniciar sesión en la web.
Para explorar paneles con login en modo local, registra usuarios reales con
Supabase Auth y crea sus perfiles/membresías desde el flujo web; no ejecutes el
seed offline esperando cuentas de presentación utilizables.

Para iniciar sesión después de provisionar las cuentas, abre
[http://localhost:5173/login](http://localhost:5173/login). La contraseña de
cada perfil es la que configuraste en `BENEFY_SHOWCASE_PASSWORDS`.
