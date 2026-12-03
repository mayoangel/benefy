# Despliegue en VPS

Runbook autoritativo del despliegue de Benefy en el VPS Hostinger. Para el
significado de las variables y el modelo de operación general, consulta
[operaciones.md](./operaciones.md). Este documento no sustituye ese contrato:
describe el procedimiento concreto para este servidor.

Los comandos asumen una sesión **root** a través del alias SSH `benefy-vps`,
salvo los marcados como locales (por ejemplo, el smoke y los checks desde
Windows). Los valores entre `<...>` son placeholders; nunca escribas secretos
reales en este archivo ni en el repositorio.

## 1. Arquitectura y datos del entorno

| Elemento | Valor |
| --- | --- |
| VPS | Hostinger KVM 1, Ubuntu 24.04, 1 vCPU, 3.8 GiB de RAM y 46 GB libres; inicialmente sin swap. |
| Traefik | v3.8.0 en `/docker/traefik`, `network_mode: host`, provider Docker con `exposedByDefault=false`, entrypoints `web` (:80) y `websecure` (:443), redirección global 80→443 y `certificatesResolvers.letsencrypt` por HTTP-01. |
| Dominios | `api.benefy.tech` y `ai.benefy.tech`, registros A hacia `187.6.170.136`. |
| Base de datos | PostgreSQL de Supabase por el pooler IPv4 `aws-0-<region>.pooler.supabase.com`; 5432 en modo session y 6543 en transaction. `pg_dump` exige 5432. |
| Código | Repositorio público `https://github.com/mayoangel/benefy.git`; `main` es la rama estable de producción y `dev` la de desarrollo. El despliegue actual del VPS permanece en el SHA ya validado (ancestro de `main`); las futuras actualizaciones salen de `main`. |
| Stack | `/docker/benefy`, proyecto Compose `benefy-prod`, archivo `compose.prod.yaml`. |
| Contenedores | Red bridge, escuchan en `0.0.0.0` dentro del contenedor y no publican puertos. Traefik, en modo host, alcanza directamente sus IPs bridge. Cada servicio tiene una sola red, así que no se declara `traefik.docker.network`. |

Traefik no usa una red Docker externa ni provider `file`. Las rutas se publican
con labels en los contenedores. El `acme.json` está vacío al inicio; los
certificados se emiten cuando el router TLS correspondiente recibe tráfico y
Traefik completa el desafío HTTP-01 por el puerto 80.

## 2. Requisitos previos

1. Acceso SSH no interactivo con el alias `benefy-vps`:

   ```bash
   ssh benefy-vps true
   ```

   Si falla, configura la clave SSH antes de continuar. No cambies la
   configuración de SSH ni el firewall en esta fase.

2. DNS resuelto desde la estación local y desde el VPS. Debe devolver la IP
   pública del VPS:

   ```bash
   getent ahostsv4 api.benefy.tech
   getent ahostsv4 ai.benefy.tech
   ```

   En Windows también puedes usar `Resolve-DnsName api.benefy.tech`.

3. Puertos 80 y 443 atendidos solo por Traefik. Los puertos 8000 y 5000 de las
   aplicaciones no deben estar publicados:

   ```bash
   ss -lntp | grep -E ':(80|443)\b'
   ss -lntp | grep -E ':(8000|5000)\b' || echo 'Sin puertos de aplicación en el host'
   ```

4. Docker y Compose disponibles:

   ```bash
   docker version
   docker compose version
   timedatectl
   ```

   El entorno verificado usa Docker 29.10.0, Compose v5.8.0 y NTP sincronizado.

5. El repositorio local de desarrollo tiene los valores reales en `.env`, fuera
   de Git. No los imprimas ni los copies a este documento.

## 3. Preparación del VPS (primera vez)

Un servidor de 1 vCPU compila e instala dependencias Python con poco margen de
memoria. Añade 2 GB de swap si el VPS no tiene swap activa; evita que una
instalación de `pip` o un build de imagen termine en OOM. Comprueba primero:

```bash
swapon --show
free -h
```

Si no hay ninguna swap activa, créala:

```bash
if [ -z "$(swapon --show=NAME --noheadings)" ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
fi

if [ -f /swapfile ] && ! grep -qE '^/swapfile[[:space:]]' /etc/fstab; then
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo 'vm.swappiness=10' > /etc/sysctl.d/99-benefy.conf
sysctl --system

swapon --show
free -h
```

`fallocate` funciona en el sistema de archivos habitual del VPS. Si fallara,
usa `dd if=/dev/zero of=/swapfile bs=1M count=2048 status=progress` y repite
`chmod`, `mkswap` y `swapon`. No reemplaces `/etc/fstab`: el bloque solo añade la
línea si no existe. No hace falta swap para arrancar los contenedores, pero sí
es una red de seguridad para los builds y para la demo.

## 4. Código

Una instalación nueva clona la rama estable `main`, que ya contiene la
aplicación:

```bash
mkdir -p /docker
test -d /docker/benefy/.git || \
  git clone --branch main https://github.com/mayoangel/benefy.git /docker/benefy
git -C /docker/benefy rev-parse HEAD
```

El despliegue actual de `/docker/benefy` permanece en el SHA ya validado; no lo
cambies ahora. Anota el SHA completo que devuelve el último comando: ese SHA es
la versión desplegada y el punto de rollback. Para actualizar en el futuro,
parte siempre de un commit validado en `main`:

```bash
git -C /docker/benefy fetch origin main
git -C /docker/benefy checkout <SHA validado en main>
git -C /docker/benefy rev-parse HEAD
```

Evita `git pull` sin revisar: fija siempre el SHA que hayas validado. `dev` es
la rama de desarrollo e integración; no se despliega directamente ni se elimina.

## 5. Variables de entorno

Los secretos de producción viven únicamente en el VPS, en archivos con permisos
`600`, fuera de Git y fuera de las imágenes. `.gitignore` y los `.dockerignore`
excluyen `.env` y `.env.*`; `compose.prod.yaml` los inyecta en tiempo de
ejecución con `env_file`.

Crea los dos archivos a partir de las plantillas del repo y de los valores
reales del `.env` local. No transferas el `.env` completo: prepara un archivo
temporal fuera del repositorio, con el editor, sin pegar valores en la terminal
ni en el historial.

Ejemplo en PowerShell (repite el flujo para `benef-ai`):

```powershell
$tmp = Join-Path $env:TEMP 'benefy-backend.env.production'
Copy-Item .\backend\.env.production.example $tmp
# Abre $tmp en un editor y sustituye cada placeholder por el valor real.
notepad $tmp
scp $tmp benefy-vps:/docker/benefy/backend/.env.production
ssh benefy-vps 'chmod 600 /docker/benefy/backend/.env.production'
Remove-Item -LiteralPath $tmp
```

En el VPS crea también el directorio de respaldos:

```bash
install -d -m 700 /docker/benefy/backups
```

Reglas estrictas:

- **Nunca** ejecutes `cat`, `echo`, `env`, `printenv` ni `docker compose config`
  sin `--quiet` sobre estos archivos: mostrarían secretos.
- **Nunca** commitees `.env.production`.
- **Nunca** uses `docker inspect` para leer `Config.Env` ni `docker compose exec`
  con `env` para depurar.
- El comando de validación es siempre
  `docker compose -f compose.prod.yaml config --quiet`.
- Comprueba solo permisos y existencia, no contenido:

  ```bash
  stat -c '%a %n' /docker/benefy/backend/.env.production \
    /docker/benefy/benef-ai/.env.production
  # Debe mostrar 600 en ambos.
  ```

### Matriz del backend (`backend/.env.production`)

| Variable | Valor |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `DEBUG` | `False` |
| `BENEFY_LOAD_DOTENV` | `0` (también lo fija Compose) |
| `SECRET_KEY` | Secreto aleatorio de 50+ caracteres. Reutiliza el local si cumple; si no, genera uno nuevo. |
| `ALLOWED_HOSTS` | `api.benefy.tech,localhost,127.0.0.1` |
| `PORT` | `8000` |
| `WEB_CONCURRENCY` | `3` (Compose lo fija; el archivo puede conservar el valor de la plantilla) |
| `GUNICORN_TIMEOUT` | `75` |
| `DB_HOST` | `aws-0-<region>.pooler.supabase.com` (pooler IPv4) |
| `DB_PORT` | `5432` |
| `DB_NAME` | `postgres` (o el nombre real del proyecto) |
| `DB_USER` | `postgres.<project-ref>` |
| `DB_PASSWORD` | Contraseña real de Supabase |
| `DB_SSLMODE` | `require` |
| `SUPABASE_URL` | Origen HTTPS del proyecto, sin ruta: `https://<project-ref>.supabase.co` |
| `SUPABASE_PUBLISHABLE_KEY` | Clave publicable |
| `SUPABASE_SERVICE_ROLE_KEY` | Clave service role; solo servidor |
| `SUPABASE_STORAGE_BUCKET_AVATARS` | `avatars` |
| `SUPABASE_STORAGE_BUCKET_NEGOCIOS` | `business-assets` (o el bucket real vigente) |
| `SUPABASE_STORAGE_MAX_BYTES` | `5242880` |
| `SUPABASE_STORAGE_ALLOWED_TYPES` | `image/jpeg,image/png,image/webp` |
| `BENEF_AI_URL` | `https://ai.benefy.tech` |
| `BENEF_AI_SERVICE_TOKEN` | Token aleatorio de 32+ caracteres; **el mismo** que en Benef AI |
| `BENEF_AI_TIMEOUT_SECONDS` | `60` |
| `THROTTLE_BENEF_AI_CHAT` | `20/hour` |
| `THROTTLE_NEGOCIO_IMAGEN_SUBIDA` | `20/hour` |
| `CANJE_VALIDACION_SEGUNDOS` | `300` |
| `CORS_ALLOWED_ORIGINS` | `https://benefy.tech` |
| `CSRF_TRUSTED_ORIGINS` | `https://api.benefy.tech,https://benefy.tech` |
| `SECURE_SSL_REDIRECT` | `True` |
| `SECURE_HSTS_SECONDS` | `31536000` |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | `False` |
| `SECURE_HSTS_PRELOAD` | `False` |
| `SESSION_COOKIE_SECURE` | `True` |
| `CSRF_COOKIE_SECURE` | `True` |
| `ADMIN_ENABLED` | `False` |
| `FRONTEND_URL` | `https://benefy.tech` |
| `STRIPE_*` | Copia del `.env` local, solo claves `test`/Sandbox. Si no hay claves: `STRIPE_ENABLED=false`. |
| `LOG_LEVEL` | `INFO` |

Conserva del ejemplo el resto de límites:
`THROTTLE_PERFIL=60/min`, `THROTTLE_VISITA_RESOLVER=60/min`,
`THROTTLE_VISITA_REGISTRAR=30/min`, `THROTTLE_DIRECTORIO=120/min`,
`THROTTLE_CUPON_ADQUIRIR=30/min`, `THROTTLE_CUPON_CANJEAR=30/min` y
`THROTTLE_CUENTA_ELIMINAR=5/hour`.

Para Stripe, copia `STRIPE_SECRET_KEY` (`sk_test_...`), `STRIPE_PUBLISHABLE_KEY`
(`pk_test_...`), `STRIPE_WEBHOOK_SECRET`, los identificadores de producto,
precio y portal, `STRIPE_GRACE_DAYS` y `STRIPE_CHECKOUT_TTL_MINUTES`. El
webhook debe apuntar a `https://api.benefy.tech/api/v1/stripe/webhook/`. No uses
claves live en esta demo.

`BENEF_AI_URL` debe ser un HTTPS público o una dirección privada admitida por
el código; en este VPS es el dominio público. No incluyas ruta en esa URL.

### Matriz de Benef AI (`benef-ai/.env.production`)

| Variable | Valor |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `BENEFY_LOAD_DOTENV` | `0` |
| `PORT` | `5000` |
| `WEB_CONCURRENCY` | `1` (Compose lo fija) |
| `KEEPALIVE_TIMEOUT` | `5` |
| `LOG_LEVEL` | `INFO` |
| `BACKEND_API_URL` | `https://api.benefy.tech/api/v1` (debe terminar en `/api/v1`) |
| `BACKEND_TIMEOUT_SECONDS` | `10` |
| `BENEF_AI_SERVICE_TOKEN` | El mismo token de 32+ caracteres que el backend |
| `GEMINI_API_KEY` | Clave del `.env` local |
| `GEMINI_MODEL` | El valor local o el default `gemini-3.1-flash-lite` |
| `GEMINI_TIMEOUT_MS` | `45000` |
| `BENEF_AI_TOTAL_TIMEOUT_MS` | `55000` |
| `BENEF_AI_ALLOWED_ORIGINS` | `https://benefy.tech` |

La cadena de timeouts debe ser coherente: `GEMINI_TIMEOUT_MS` (45 s) <
`BENEF_AI_TOTAL_TIMEOUT_MS` (55 s) < `BENEF_AI_TIMEOUT_SECONDS` (60 s) <
`GUNICORN_TIMEOUT` (75 s). Se ajustó por una latencia de generación observada de
~24 s; cada capa debe exceder a la inferior.

`compose.prod.yaml` fija `ENVIRONMENT`, `BENEFY_LOAD_DOTENV` y
`WEB_CONCURRENCY`; `environment` tiene precedencia sobre `env_file`. Deja
`PORT` en `8000`/`5000` para que coincidan el entrypoint, el healthcheck
interno y el label de Traefik.

### Generar secretos nuevos

Si el `.env` local no tiene un `SECRET_KEY` de 50+ caracteres o un
`BENEF_AI_SERVICE_TOKEN` de 32+, genera valores nuevos en el VPS. Los comandos
escriben el valor directamente en el archivo, sin mostrarlo en pantalla:

```bash
umask 077

secret=$(openssl rand -hex 32)
sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$secret|" /docker/benefy/backend/.env.production
unset secret

token=$(openssl rand -hex 32)
sed -i "s|^BENEF_AI_SERVICE_TOKEN=.*|BENEF_AI_SERVICE_TOKEN=$token|" \
  /docker/benefy/backend/.env.production
sed -i "s|^BENEF_AI_SERVICE_TOKEN=.*|BENEF_AI_SERVICE_TOKEN=$token|" \
  /docker/benefy/benef-ai/.env.production
unset token
```

`openssl rand -hex 32` produce 64 caracteres. Si la línea no existiera en el
archivo, añádela con el editor; no hagas `echo` del valor. Si reutilizas el
token local, no lo cambies en un solo servicio: ambos deben coincidir.

### Verificar conectividad a Supabase

Supabase puede anunciar IPv6, pero Docker en este host es IPv4-only. Usa el
pooler IPv4 y comprueba TCP desde el VPS antes de desplegar:

```bash
getent ahostsv4 aws-0-<region>.pooler.supabase.com | head -n 3
timeout 5 bash -c 'exec 3<>/dev/tcp/aws-0-<region>.pooler.supabase.com/5432' \
  && echo 'TCP 5432 OK'
```

El 5432 es el puerto de session pooler y el que necesita `pg_dump`. No cambies
`PGPORT` del servicio `backup`: está forzado a 5432 a propósito.

## 6. Validación y build

Valida la configuración sin imprimir secretos:

```bash
cd /docker/benefy
docker compose -f compose.prod.yaml config --quiet
```

Si no imprime nada y termina con código 0, el YAML, los `env_file` y la
interpolación son válidos. **Nunca** ejecutes `docker compose config` sin
`--quiet`: imprime todas las variables resueltas.

Compila en secuencia. Con 1 vCPU y swap, dos builds simultáneos compiten por
memoria y CPU:

```bash
docker compose -f compose.prod.yaml build backend
docker compose -f compose.prod.yaml build benef-ai
```

No ejecutes pruebas de negocio ni builds de imágenes en la fase de creación de
estos artefactos; este runbook es para la ventana de despliegue.

## 7. Migraciones controladas

Los `Dockerfile.prod` fijan un `ENTRYPOINT` que arranca la aplicación
(`collectstatic` + Gunicorn, o Uvicorn). `docker compose run` no reemplaza ese
entrypoint, así que los comandos de gestión y pruebas fuerzan
`--entrypoint python`. Sin ese flag, el comando se ignoraría y el contenedor
arrancaría el servidor. Además llevan `--label traefik.enable=false`: un
contenedor de un solo uso no debe heredar el router de producción y recibir
tráfico de Traefik.

Revisa primero el estado y el plan, sin aplicar nada:

```bash
docker compose -f compose.prod.yaml run --rm --label traefik.enable=false --entrypoint python \
  backend manage.py showmigrations core
docker compose -f compose.prod.yaml run --rm --label traefik.enable=false --entrypoint python \
  backend manage.py migrate --plan
```

- Si todo está aplicado: no hagas nada y continúa con el arranque.
- Si hay migraciones pendientes: crea un respaldo **antes** de aplicar.

Respaldo (requiere `DB_HOST` de pooler IPv4 y el directorio
`/docker/benefy/backups`):

```bash
install -d -m 700 /docker/benefy/backups
docker compose -f compose.prod.yaml --profile tools run --rm backup
ls -lh /docker/benefy/backups/*.dump | tail -n 5
```

Comprueba que el `.dump` exista, tenga tamaño distinto de cero y corresponda a
la fecha actual. El servicio fuerza `PGPORT=5432` porque `pg_dump` no funciona
contra el pooler en modo transaction.

Aplica las migraciones:

```bash
docker compose -f compose.prod.yaml run --rm --label traefik.enable=false --entrypoint python \
  backend manage.py migrate --noinput
docker compose -f compose.prod.yaml run --rm --label traefik.enable=false --entrypoint python \
  backend manage.py showmigrations core
```

**Prohibido** en este entorno: seeds, `demo-init`, `demo-reset`, `flush`,
`DROP`/`DELETE` manuales y editar migraciones ya aplicadas. Si el plan muestra
`RemoveField`, `DeleteModel`, `DropColumn`, `RunSQL` con `DROP`, `DELETE` o
`TRUNCATE`, **detente** y pide autorización antes de continuar.

## 8. Arranque

```bash
docker compose -f compose.prod.yaml up -d
docker compose -f compose.prod.yaml ps
```

Espera a que ambos servicios estén `healthy` (`starting` es transitorio):

```bash
docker inspect --format '{{.Name}} {{.State.Health.Status}}' \
  $(docker compose -f compose.prod.yaml ps -q backend) \
  $(docker compose -f compose.prod.yaml ps -q benef-ai)
```

El healthcheck interno de Django consulta
`http://127.0.0.1:8000/health/live/`; el de Benef AI,
`http://127.0.0.1:5000/health/live`. Por eso el backend incluye
`localhost,127.0.0.1` en `ALLOWED_HOSTS`.

Traefik descubre los contenedores por labels y emite los certificados ACME en
la primera petición TLS. Revisa sus logs y prueba los dominios:

```bash
docker logs --tail 50 traefik-traefik-1
curl -fsS https://api.benefy.tech/health/live/
curl -fsS https://ai.benefy.tech/health/live
```

Las rutas `/health/*` de Benef AI (FastAPI) solo aceptan `GET`: un `HEAD`
devuelve `405`. Por eso estos checks usan `GET` (`curl -fsS`) y no
`curl -I` ni `curl -sSI`.

Interpretación rápida:

- **404 de Traefik**: el router no coincide; revisa labels y que el contenedor
  esté en una sola red.
- **502/504**: Traefik alcanza el router pero no el puerto; revisa
  `loadbalancer.server.port`, que la app escuche en `0.0.0.0` y el estado
  `healthy`.
- **Error ACME**: revisa DNS, que el puerto 80 llegue desde Internet y los logs
  de Traefik. No modifiques `/docker/traefik` en esta fase.

## 9. Verificación posterior

Al conducir estos comandos por SSH no interactivo, añade `-T` a
`docker compose run`/`exec` y redirige stdin (`< /dev/null` o un heredoc) para
que no consuman el stdin del script remoto.

### Check de despliegue

```bash
docker compose -f compose.prod.yaml run --rm -T --label traefik.enable=false --entrypoint python \
  backend manage.py check --deploy < /dev/null
```

Las advertencias `W005` (HSTS sin `includeSubDomains`) y `W021` (HSTS sin
`preload`) son deliberadas y están documentadas en
[operaciones.md](./operaciones.md). No cambies esos flags solo para silenciarlas.

### Pruebas aisladas (sin tocar Supabase)

Levanta el PostgreSQL desechable del perfil `test` y espera a que esté healthy:

```bash
docker compose -f compose.prod.yaml --profile test up -d postgres-test
until [ "$(docker inspect -f '{{.State.Health.Status}}' \
  $(docker compose -f compose.prod.yaml --profile test ps -q postgres-test))" = healthy ]; do
  sleep 2
done
```

Backend:

```bash
docker compose -f compose.prod.yaml run --rm -T \
  --label traefik.enable=false \
  --entrypoint python \
  -e ENVIRONMENT=development \
  -e DEBUG=True \
  -e SECURE_SSL_REDIRECT=False \
  -e BENEFY_LOAD_DOTENV=0 \
  -e SECRET_KEY=ci-secret-key-solo-para-pruebas-1234567890 \
  -e ALLOWED_HOSTS=localhost,127.0.0.1 \
  -e DB_HOST=postgres-test \
  -e DB_PORT=5432 \
  -e DB_NAME=benefy_test \
  -e DB_USER=benefy_test \
  -e DB_PASSWORD=benefy_test \
  -e DB_SSLMODE=disable \
  -e SUPABASE_URL= \
  -e SUPABASE_PUBLISHABLE_KEY= \
  -e SUPABASE_SERVICE_ROLE_KEY= \
  -e BENEF_AI_URL= \
  -e BENEF_AI_SERVICE_TOKEN= \
  -e STRIPE_ENABLED=false \
  backend manage.py test core.tests --noinput < /dev/null
```

`env_file` de producción define `SECURE_SSL_REDIRECT=True`; se desactiva
explícitamente para que el cliente de pruebas no reciba redirecciones `301`.
Las variables de Supabase, Stripe y Benef AI se vacían para que la suite no
salga del PostgreSQL desechable.

Benef AI:

```bash
docker compose -f compose.prod.yaml run --rm -T \
  --label traefik.enable=false \
  --entrypoint python \
  -e ENVIRONMENT=development \
  -e BENEFY_LOAD_DOTENV=0 \
  -e BENEF_AI_SERVICE_TOKEN=token-de-pruebas-de-32-caracteres-xxxx \
  -e BACKEND_API_URL= \
  -e GEMINI_API_KEY= \
  benef-ai -m unittest discover -s tests -v < /dev/null
```

Limpia **solo** el contenedor desechable:

```bash
docker compose -f compose.prod.yaml --profile test rm -sf postgres-test
```

No uses `docker compose down` sin servicio: detiene todo el proyecto, incluidos
backend y Benef AI. Nunca ejecutes `down -v` sobre el stack de producción.

### Checks públicos

```bash
curl -fsS https://api.benefy.tech/health/live/
curl -fsS https://api.benefy.tech/health/db/
curl -fsS https://api.benefy.tech/health/ready/
curl -fsS https://ai.benefy.tech/health/live
curl -fsS https://ai.benefy.tech/health/ready
```

Redirección HTTP→HTTPS y HSTS:

```bash
curl -sSI http://api.benefy.tech/health/live/ | head -n 8
curl -sSI https://api.benefy.tech/health/live/ | grep -i '^strict-transport-security:'
```

El primer comando debe devolver `308` con `Location: https://...`; el segundo,
`max-age=31536000`. Confirma que las apps no son alcanzables por sus puertos
internos:

```bash
curl --connect-timeout 3 -sS http://api.benefy.tech:8000/health/live/
curl --connect-timeout 3 -sS http://ai.benefy.tech:5000/health/live
```

Ambos deben fallar. En el VPS, `ss -lntp | grep -E ':(8000|5000)\b'` no debe
mostrar nada.

### Checks de seguridad y conectividad

Estáticos de WhiteNoise y Admin deshabilitado:

```bash
curl -fsS -o /dev/null -w '%{http_code}\n' \
  https://api.benefy.tech/static/admin/css/base.css
curl -sS -o /dev/null -w '%{http_code}\n' https://api.benefy.tech/admin/
```

Esperado: `200` y `404`. Si el primer archivo no existe en tu versión, prueba
`/static/rest_framework/css/bootstrap.min.css`.

CORS: el origen permitido recibe `Access-Control-Allow-Origin`; uno ajeno no:

```bash
curl -sS -o /dev/null -D - -X OPTIONS \
  -H 'Origin: https://benefy.tech' -H 'Access-Control-Request-Method: GET' \
  https://api.benefy.tech/api/v1/autenticacion/perfil/ \
  | grep -i '^access-control-allow-origin:'
curl -sS -o /dev/null -D - -X OPTIONS \
  -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: GET' \
  https://api.benefy.tech/api/v1/autenticacion/perfil/ \
  | grep -i '^access-control-allow-origin:' || echo 'sin ACAO (correcto)'
```

Un Bearer inválido debe devolver `401`; esto confirma que Django valida el
token contra Supabase Auth:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' \
  -H 'Authorization: Bearer token-invalido' \
  https://api.benefy.tech/api/v1/autenticacion/perfil/
```

Conectividad a Supabase Auth y Storage desde el contenedor (solo lectura; las
claves se leen de `os.environ`, nunca se pasan por CLI):

```bash
docker compose -f compose.prod.yaml exec -T backend python - <<'PY'
import os
import requests
base = os.environ["SUPABASE_URL"].rstrip("/")
key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SECRET_KEY", "")
headers = {"apikey": key, "Authorization": f"Bearer {key}"}
auth = requests.get(base + "/auth/v1/health", headers=headers, timeout=15)
storage = requests.get(base + "/storage/v1/bucket", headers=headers, timeout=15)
print("auth", auth.status_code)
print("storage", storage.status_code, [b["name"] for b in storage.json()])
PY
```

Esperado: `auth 200` (GoTrue) y `storage 200` con los buckets `avatars` y
`business-assets`. No ejecutes escrituras ni seeds en producción.

### Smoke

El smoke está pensado para ejecutarse desde la estación local, no en el VPS:
en Windows usa `python` (del `.venv` o del sistema) y ejecútalo desde la raíz
del repositorio. Si lo ejecutas en el VPS, usa `python3` y la ruta
`/docker/benefy/tools/smoke_deploy.py`, con las variables `SMOKE_*` definidas
sin imprimir secretos.

Primero, solo health checks:

```bash
# Local, desde la raíz del repositorio
python tools/smoke_deploy.py --base-url https://api.benefy.tech --health-only

# En el VPS
python3 /docker/benefy/tools/smoke_deploy.py \
  --base-url https://api.benefy.tech --health-only
```

Después, el smoke completo con la cuenta demo `business@benefy.com`. Exporta
`SMOKE_BASE_URL`, `SMOKE_SUPABASE_URL`, `SMOKE_SUPABASE_KEY`, `SMOKE_EMAIL` y
`SMOKE_PASSWORD` desde tu entorno local sin imprimir la contraseña; el script
lee las variables `SMOKE_*` y, por defecto, **no registra visitas**. No uses
`--registrar-visita` sin autorización:

```bash
# Local, desde la raíz del repositorio
python tools/smoke_deploy.py

# En el VPS
python3 /docker/benefy/tools/smoke_deploy.py
```

### Comunicación Django → Benef AI

Antes de consumir Gemini, comprueba el circuito interno HMAC Django↔Benef AI
desde el propio backend. La firma es `HMAC-SHA256` del token compartido sobre
`f"{timestamp}.".encode() + body`; el token se lee de `os.environ` y nunca se
imprime:

```bash
docker compose -f compose.prod.yaml exec -T backend python - <<'PY'
import hashlib, hmac, json, os, time
import requests

base = os.environ["BENEF_AI_URL"].rstrip("/")
token = os.environ["BENEF_AI_SERVICE_TOKEN"]
body = json.dumps({"negocio_id": 1, "message": "prueba", "history": []}).encode()
ts = str(int(time.time()))
sig = hmac.new(token.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
headers = {
    "Authorization": "Bearer token-invalido",
    "Content-Type": "application/json",
    "X-Benef-Timestamp": ts,
    "X-Benef-Signature": sig,
}
signed = requests.post(base + "/chat", data=body, headers=headers, timeout=60)
unsigned = requests.post(
    base + "/chat", data=body, timeout=30,
    headers={"Authorization": "Bearer token-invalido", "Content-Type": "application/json"},
)
print("con firma", signed.status_code, signed.json().get("detail"))
print("sin firma", unsigned.status_code, unsigned.json().get("detail"))
PY
```

Esperado: con firma, `401` con el detalle propagado por Django (el token
inválido se valida contra Supabase Auth); sin firma, `401` con
`Solicitud interna no autorizada.` de Benef AI. Así se comprueba HMAC,
AI→Django por HTTPS y Django→Supabase sin consumir Gemini ni escribir datos.

Con un access token de la cuenta demo, haz **una sola** llamada de chat. Consume
cuota de Gemini y el throttle `20/hour`:

```bash
curl -sS -X POST \
  "https://api.benefy.tech/api/v1/negocios/<pk>/benef-ai/chat/" \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"message":"¿Cuántas visitas tuvimos este mes?"}'
```

Para una comprobación sin consumir Gemini, usa los endpoints de solo lectura:

```bash
curl -sS -H "Authorization: Bearer <access_token>" \
  "https://api.benefy.tech/api/v1/negocios/<pk>/benef-ai/contexto/"
curl -sS -H "Authorization: Bearer <access_token>" \
  "https://api.benefy.tech/api/v1/negocios/<pk>/benef-ai/analitica/"
```

No publiques tokens, contraseñas ni respuestas con datos personales.

## 10. Actualización y reinicio

Actualización estándar, con el SHA nuevo ya validado en `main`:

```bash
cd /docker/benefy
git fetch origin main
git checkout <SHA-nuevo validado en main>
git rev-parse HEAD
docker compose -f compose.prod.yaml config --quiet
docker compose -f compose.prod.yaml build backend
docker compose -f compose.prod.yaml build benef-ai
# Revisa migraciones y respalda si hay pendientes (paso 7).
docker compose -f compose.prod.yaml up -d
# Smoke (paso 9).
```

El orden es deliberado: build primero, revisión de migraciones después y
arranque al final. Si el cambio solo afecta a un servicio, puedes compilar solo
ese, pero mantén la secuencia y no ejecutes dos builds a la vez.

Reiniciar un servicio sin recrearlo:

```bash
docker compose -f compose.prod.yaml restart backend
docker compose -f compose.prod.yaml restart benef-ai
```

Recrear para aplicar cambios de entorno o de imagen:

```bash
docker compose -f compose.prod.yaml up -d --force-recreate backend
docker compose -f compose.prod.yaml up -d --force-recreate benef-ai
```

**Nunca** reinicies ni modifiques `traefik-traefik-1` ni `/docker/traefik`
desde este runbook. Traefik es infraestructura compartida y se gestiona aparte.

## 11. Rollback

El rollback fiable es por commit, no por imagen cacheada: el VPS tiene un cron
diario que poda imágenes no usadas con más de 24 horas. Los SHAs anteriores se
toman del historial de `main` (`git log`); usa solo commits que hayan estado en
producción.

```bash
cd /docker/benefy
git log --oneline -10
git checkout <SHA-anterior>
git rev-parse HEAD
docker compose -f compose.prod.yaml config --quiet
docker compose -f compose.prod.yaml build backend
docker compose -f compose.prod.yaml build benef-ai
docker compose -f compose.prod.yaml up -d
# Smoke (paso 9).
```

Las migraciones **no** se revierten automáticamente al volver a un commit
anterior. Si una migración ya aplicada es incompatible con el código de
rollback:

1. detente y solicita autorización;
2. conserva el `.dump` previo;
3. restaura el respaldo en una ventana controlada;
4. no edites migraciones aplicadas ni borres `django_migrations` para
   “reintentar”.

Si el rollback solo necesita código y las migraciones son compatibles, el
rebuild desde el commit anterior es suficiente.

## 12. Monitoreo y logs

```bash
docker stats --no-stream
free -h
df -h /
docker system df
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml logs --tail 100 backend
docker compose -f compose.prod.yaml logs --tail 100 benef-ai
```

Los logs no deben contener secretos. No imprimas variables de entorno ni
ejecutes `docker compose config` sin `--quiet`.

Límites actuales: backend 1 GB y 3 workers Gunicorn; Benef AI 768 MB y 1 worker
Uvicorn. Gunicorn en modo sync ocupa un worker durante una petición de chat de
hasta 45 segundos; con 1 vCPU, varias conversaciones simultáneas pueden hacer
cola. Si la demo lo requiere, ajusta `WEB_CONCURRENCY` en `compose.prod.yaml`
(recuerda que `environment` prevalece sobre el `.env`) y vigila memoria y swap.
No aumentes workers a ciegas: 3.8 GiB se comparten con el sistema, Traefik y los
builds.

## 13. URLs y variables para frontend y móvil

### Portal web (Cloudflare Pages)

Configuración del proyecto de Pages:

- Rama de producción: `main`. Las publicaciones salen de commits específicos
  validados en `main` o de un tag `vX.Y.Z` / `vX.Y.Z-rc.N` (por ejemplo,
  `v1.0.0-rc.1`); nunca de `dev`.
- Previews: `dev`.
- Root directory: `frontend-web`.
- Build command: `npm ci && npm run build`.
- Output directory: `dist`.

El hosting debe servir `index.html` para las rutas del cliente (SPA fallback);
en Pages puede explicitarse con `public/_redirects` y la regla
`/* /index.html 200`.

Configura estas variables públicas de build en el proyecto de Pages:

```text
VITE_API_BASE_URL=https://api.benefy.tech/api/v1
VITE_SUPABASE_URL=<SUPABASE_URL del proyecto>
VITE_SUPABASE_PUBLISHABLE_KEY=<clave publicable>
```

`CORS_ALLOWED_ORIGINS` ya permite `https://benefy.tech`. Si añades un dominio
`www` o un preview de Pages, agrégalo también al CORS y a
`CSRF_TRUSTED_ORIGINS`; no lo hagas en esta fase.

### App móvil (Expo/EAS)

No hace falta recompilar ahora. Cuando se genere un build, usa:

```text
EXPO_PUBLIC_API_URL=https://api.benefy.tech/api
EXPO_PUBLIC_SUPABASE_URL=<SUPABASE_URL del proyecto>
EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<clave publicable>
EXPO_PUBLIC_TERMS_URL=<opcional>
EXPO_PUBLIC_PRIVACY_URL=<opcional>
```

`EXPO_PUBLIC_API_URL` termina en `/api`; el cliente añade `/v1`. Nunca pongas
secretos en variables `VITE_*` ni `EXPO_PUBLIC_*`: se incluyen en el bundle
público. La service role key solo existe en el backend, y el token interno solo
en backend y Benef AI.

## 14. Seguridad y riesgos conocidos

- Los secretos de producción solo viven en el VPS, con permisos `600`, fuera de
  Git y de las imágenes. No los imprimas ni los dejes en el historial de la
  shell.
- Las apps no publican puertos; solo Traefik escucha en 80/443. Los puertos
  8000/5000 no deben ser alcanzables desde fuera.
- `ADMIN_ENABLED=False` en producción. Si se habilita, debe protegerse antes con
  un control de acceso externo.
- El VPS tiene SSH root con `PasswordAuthentication=yes` y UFW inactivo. Es un
  riesgo documentado; **no** cambies SSH ni firewall sin autorización explícita,
  porque un error puede dejar el servidor inaccesible.
- El email ACME de Traefik es un placeholder de Hostinger y la imagen usa
  `traefik:latest` sin pinear. No toques el stack de Traefik en esta tarea.
- Los endpoints push móviles existen en el código, pero el backend desplegado
  debe aplicar la migración `core.0024_dispositivo_push` y el proyecto EAS debe
  tener la credencial FCM V1 configurada. Sin ambos pasos el registro de
  dispositivos o la recepción de avisos no funcionarán.
- HSTS está activo durante un año sin `includeSubDomains` ni `preload`. Las
  advertencias W005/W021 son deliberadas mientras no se controlen todos los
  subdominios.
- Los respaldos contienen datos personales. Mantén `/docker/benefy/backups` con
  permisos `700`, no los subas a Git y verifica su fecha antes de confiar en
  ellos.
- Stripe debe permanecer en modo test/Sandbox. El backend rechaza claves live.
- El pooler de Supabase es la vía soportada desde Docker IPv4-only. No uses el
  host directo de la base de datos si resuelve solo a IPv6.

## 15. Referencias cruzadas

- [Operaciones de producción](./operaciones.md): variables, health checks,
  migraciones, respaldos y advertencias deliberadas.
- [Desarrollo local](./desarrollo-local.md): entorno de desarrollo y
  credenciales locales fuera de Git.
- [Plantilla de variables del backend](../backend/.env.production.example).
- [Plantilla de variables de Benef AI](../benef-ai/.env.production.example).
- [Smoke de despliegue](../tools/smoke_deploy.py).
- [Compose de producción](../compose.prod.yaml).
