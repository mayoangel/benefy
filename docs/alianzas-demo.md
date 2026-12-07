# Demo de alianzas A/B

Guía corta para la presentación. No sustituye la documentación de operación.

## Estado

- Backend A/B completo: emisión automática por visita, compra con puntos del aliado, aprobación/revocación, trazabilidad, concurrencia e idempotencia.
- Panel web rediseñado: prioriza activas, separa “Beneficios que ofrecemos” y “Beneficios que recibimos”, wizard de dos modalidades.
- Móvil integrado: perfil con recompensas propias y beneficios de aliados, confirmación de visita con cupones individuales, cartera con origen y canje con sucursales autorizadas.
- Métricas avanzadas y documentación extensa: pospuestas.

## Arranque local con A/B habilitado

PowerShell:

```powershell
$env:BENEFY_ALIANZAS_AB = 'true'
python dev.py up
```

El flag es seguro por defecto (`false`). No se activa en producción ni en los tests.

## Guion mínimo de demostración

### Web (propietario)

1. Entrar al portal como propietario Premium de un negocio con alianza activa.
2. Abrir **Alianzas**: la pestaña inicial es **Activas**.
3. Abrir el detalle: verificar las secciones **Beneficios que ofrecemos** y **Beneficios que recibimos**.
4. Crear un beneficio **Por visitar al negocio aliado**. Aparece publicado; no requiere aprobación.
5. Crear un beneficio **Con puntos del negocio aliado**. Queda “Esperando aprobación”.
6. Entrar como propietario del negocio aliado, abrir el detalle y **Aprobar** el beneficio. Ya aparece en el catálogo móvil de sus clientes.
7. Probar **Revocar autorización**: deja de venderse, pero los cupones ya emitidos siguen vigentes.

### Móvil (cliente)

1. Abrir el perfil de un negocio con aliados: se distinguen recompensas propias y beneficios de aliados.
2. Abrir **Ver beneficios de aliados**: se separan “Por visitar {negocio}” y “Con tus puntos de {negocio}”.
3. Abrir un beneficio por visita: explica que se obtiene visitando el aliado y que no cuesta puntos.
4. Abrir un beneficio con puntos: indica cuántos puntos y de qué negocio se descuentan, y dónde se canjea.
5. Escanear el QR del negocio aliado. La confirmación muestra cada cupón con su título y negocio emisor.
6. Ir a la cartera: el cupón muestra “Cupón de alianza” y su origen (“Por tu visita en…”, “Con puntos de…”).
7. Preparar el canje: solo aparecen sucursales autorizadas; el contador usa la hora del servidor y la advertencia indica que es irreversible.
8. Estados: sin alianzas, sin beneficios, agotado y puntos insuficientes.

## Evidencia web

Capturas reales de la app ejecutada con API fixture local:

- `frontend-web/test-results/alianzas-activas.png`
- `frontend-web/test-results/alianzas-detalle.png`
- `frontend-web/test-results/alianzas-modalidades.png`
- `frontend-web/test-results/alianzas-formulario-puntos.png`

No son mockups: son Playwright sobre la aplicación Vite ejecutándose, con respuestas controladas.

## Validación móvil

No hay Android SDK/emulador en este entorno (`adb` y `emulator` no están disponibles), por lo que la validación visual móvil queda pendiente. El bundle Android sí se exportó correctamente (`npx expo export --platform android`).

Para validarla en un dispositivo:

```powershell
cd mobile-app
npx expo start
```

Abrir con Expo Go o un development build y ejecutar el guion móvil anterior. Si se usa un dispositivo físico, `EXPO_PUBLIC_API_URL` debe apuntar a la IP LAN del backend, no a `localhost`.

## Pruebas ejecutadas

- Backend: `python dev.py test-backend --local` → 630 OK (PostgreSQL aislado).
- Web: `npm test` → 89 OK; `npm run test:e2e` → 61 OK; `npm run analyze:bundle` → alianzas 475 KB < 500 KB.
- Móvil: `npm test` → 37 OK; `npm run typecheck` → OK; `npx expo export --platform android` → OK.
