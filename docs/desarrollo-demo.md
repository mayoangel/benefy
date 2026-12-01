# Desarrollo local y demostración

Esta guía levanta la web, la API Django y Benef AI en Windows usando Docker
Compose. La web y la API son reales: para iniciar sesión se necesita Supabase
Auth y PostgreSQL configurados; no hay usuarios de prueba automáticos ni datos
simulados al arrancar.

## Requisitos

- Windows con Docker Desktop instalado y en ejecución (Docker Compose v2).
- Python 3.11 o posterior disponible como `python`.
- Un proyecto Supabase al que tengas acceso para obtener la URL de Auth, una
  clave publicable y las credenciales de PostgreSQL.
- Conexión a Internet para descargar imágenes y paquetes la primera vez.

Comprueba las herramientas desde PowerShell, en la raíz del repositorio:

```powershell
python --version
docker compose version
docker info
```

`docker info` debe mostrar el servidor Docker disponible. Si falla, inicia
Docker Desktop y espera a que indique que el motor está en ejecución.

## Preparar el entorno

El único archivo de configuración es `.env` en la raíz. Créalo sin sobrescribir
uno que ya exista:

```powershell
python dev.py init --from .env.example
```

Abre `.env` y sustituye los placeholders. Para el modo remoto normal, configura:

| Variable | Valor |
| --- | --- |
| `SECRET_KEY` | Secreto aleatorio local de Django |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Conexión PostgreSQL del mismo proyecto Supabase |
| `DB_SSLMODE` | `require` |
| `SUPABASE_URL` | URL HTTPS del proyecto Supabase, sin rutas ni parámetros |
| `SUPABASE_PUBLISHABLE_KEY` | Clave publicable del proyecto (nunca una clave secreta) |
| `BENEF_AI_SERVICE_TOKEN` | Token aleatorio local de al menos 32 caracteres |
| `GEMINI_API_KEY` | Opcional; necesaria para que responda Benef AI |

Puedes generar valores aleatorios en PowerShell con:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Ejecuta el comando por separado para `SECRET_KEY` y `BENEF_AI_SERVICE_TOKEN`.
El usuario y contraseña de PostgreSQL deben corresponder al mismo proyecto que
`SUPABASE_URL`; el launcher comprueba esta coincidencia cuando puede
identificarla. No uses una clave `service_role` o `sb_secret_...` como
`SUPABASE_PUBLISHABLE_KEY`.

`STRIPE_ENABLED=false` puede quedarse así; no se necesita Stripe para navegar
los paneles. `SUPABASE_SERVICE_ROLE_KEY` y las variables de seed son opcionales
y no deben copiarse a la web ni compartirse.
Para subir logos o banners, configura `SUPABASE_SERVICE_ROLE_KEY` y crea el
bucket público de Storage `business-assets` (o define
`SUPABASE_STORAGE_BUCKET_NEGOCIOS`).

## Arranque y esquema de base de datos

El arranque **no aplica migraciones ni crea datos**. Inicia los servicios desde
la raíz:

```powershell
python dev.py up
```

La primera vez puede tardar varios minutos mientras Docker descarga imágenes,
instala dependencias y verifica la salud de los servicios. Revisa el plan de
migraciones:

```powershell
python dev.py migrate-plan
```

Este comando solo muestra el plan. Si la base es nueva, es tuya y autorizas
inicializar su esquema, aplica las migraciones explícitamente:

```powershell
docker compose exec backend python manage.py migrate --noinput
```

No ejecutes migraciones contra una base compartida o con datos existentes sin
revisar el destino y contar con un respaldo. Si no tienes una base de desarrollo
remota autorizada, puedes usar el PostgreSQL aislado local: cambia
`BENEFY_DB_MODE=local` en `.env`, inicia los servicios con `python dev.py up`,
revisa el plan y aplica con `python dev.py migrate-local`. Este modo conserva
Supabase Auth para iniciar sesión, pero los perfiles offline del comando seed
no son cuentas Auth válidas para loguearse.

Al terminar:

- Web: [http://localhost:5173](http://localhost:5173)
- API: [http://localhost:8001/api/v1](http://localhost:8001/api/v1)
- Salud de la API y conexión a DB: [http://localhost:8001/health/db/](http://localhost:8001/health/db/)
- Benef AI: [http://localhost:5001](http://localhost:5001)

Comprueba el estado y la configuración:

```powershell
python dev.py status
python dev.py check
```

Si un servicio no inicia, revisa sus logs sin imprimir la configuración
completa, que contiene secretos:

```powershell
docker compose logs --tail 50 backend
docker compose logs --tail 50 web
docker compose logs --tail 50 benef-ai
```

Para apagar el entorno:

```powershell
python dev.py down
```

Esto conserva volúmenes y datos. No agregues `-v` a `docker compose down` salvo
que realmente quieras borrar los volúmenes locales.

## Iniciar sesión y revisar los paneles

Abre `/login` e inicia sesión con una cuenta de Supabase Auth confirmada que
tenga perfil y membresía en la base conectada. Una cuenta nueva puede registrarse
desde `/registro`; completa la confirmación de correo y el onboarding para crear
un negocio de prueba y entrar como dueño. Para revisar supervisor y empleado,
crea invitaciones desde **Equipo** en el negocio y acepta cada una con su cuenta
correspondiente. Después de iniciar sesión, `/portal` redirige según el rol y
contexto disponibles.

Los roles comerciales se asignan por negocio y sucursal. Usa cuentas separadas
para comparar la navegación:

| Rol | Acceso del portal |
| --- | --- |
| Dueño (`dueno`) | Resumen, actividad, fidelización, alianzas y administración del negocio |
| Supervisor (`supervisor`) | Resumen, visitas, canjes y equipo, limitado a su sucursal |
| Empleado (`empleado`) | Resumen, visitas y canjes, limitado a su sucursal |
| Administrador del sistema (`admin_sistema`) | Panel global en `/portal/admin` |
| Consumidor | No tiene dashboard de negocio en la web; sin membresía, verá acceso restringido. La experiencia de consumidor corresponde principalmente a la app móvil. |

La interfaz filtra enlaces por rol, pero Django valida los permisos en cada
solicitud. Para el acceso `admin_sistema`, no existe promoción automática:
consulta [Autenticación y permisos](./autenticacion.md#primer-administrador) y
haz la asignación solo en un entorno de desarrollo controlado.

El dataset con correos y configuración opcional de cuentas para presentación
está en [Cuentas y dataset de demostración](./demo-dataset.md). El comando
`demo-init` solo está habilitado para el proyecto Supabase de demostración
autorizado por el launcher; no lo uses como forma de inicializar un proyecto
Supabase cualquiera. Revisa esa guía antes de ejecutar cualquier seed.

### Probar recompensas canjeadas en el dashboard local

Para poblar el ranking de recompensas, el comando siguiente crea tres
recompensas de muestra, seis perfiles offline y canjes distribuidos 3/2/1.
Es idempotente y se niega a ejecutarse si Django no está conectado a la base
PostgreSQL local. Primero muestra un plan sin escribir datos:

```powershell
docker compose exec backend python manage.py seed_dashboard_rewards --negocio-id 1
```

Confirma que el ID corresponda al negocio que estás revisando y aplica el seed:

```powershell
docker compose exec backend python manage.py seed_dashboard_rewards --negocio-id 1 --apply
```

Los perfiles usan correos `.invalid` y no se crean cuentas en Supabase Auth.
Entra al portal con el dueño del negocio, deja seleccionado “Todas las
sucursales”, elige “Últimos 30 días” y pulsa “Actualizar”. El ranking se basa
en canjes válidos; no uses `demo-reset` para limpiar o preparar estos datos.

## Problemas frecuentes

- **El launcher dice que faltan variables:** verifica que `.env` esté en la
  raíz y que reemplazaste los valores requeridos, sin dejar placeholders.
- **PostgreSQL no conecta:** revisa host, puerto, usuario, contraseña, SSL y que
  la base corresponda al proyecto de `SUPABASE_URL`.
- **Supabase rechaza login o registro:** confirma URL y clave publicable,
  proveedor Email y confirmación de correo en Supabase Auth.
- **El backend arranca pero fallan rutas de negocio:** revisa que las
  migraciones necesarias estén aplicadas a la base correcta.
- **No puedes ver todos los enlaces:** la interfaz depende de rol y membresía.
  Usa cuentas distintas; no intentes cambiar el rol desde el navegador.
- **El puerto ya está ocupado:** libera el puerto local correspondiente
  (5173, 8001 o 5001) y vuelve a ejecutar `python dev.py up`.

## Referencias

- [Frontend web](../frontend-web/README.md)
- [Backend](../backend/README.md)
- [Autenticación y permisos](./autenticacion.md)
- [API](./api.md)
- [Aplicación móvil](./movil.md)
