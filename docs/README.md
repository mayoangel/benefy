# Documentación

Documentación de producción de Benefy. Cada subproyecto mantiene su propia guía
de instalación, configuración y despliegue.

## Documentación transversal

| Documento | Contenido |
| --- | --- |
| [API](./api.md) | Rutas, permisos, payloads, errores y límites implementados |
| [Benef AI en el dashboard](./benef-ai-chat.md) | Proxy Django, autenticación HMAC, tools y chat React |
| [Aplicación móvil](./movil.md) | Pantallas, endpoints, caché, configuración y verificación Expo |
| [Reglas de lealtad](./reglas-lealtad.md) | Visitas, puntos, tarjetas, cupones y canje |
| [Planes Free y Premium](./planes-free-premium.md) | Límites, suscripciones y cambios de plan |
| [Desarrollo y demo](./desarrollo-demo.md) | Compose, configuración inicial, arranque local y acceso por rol |
| [Despliegue en Railway](./despliegue-railway.md) | Imagen de producción, variables, dominio y verificación |
| [Despliegue de Benef AI](./despliegue-benef-ai.md) | Servicio FastAPI, red privada, timeouts y health checks |
| [Migraciones de producción](./migraciones-produccion.md) | Respaldo, aplicación, verificación y recuperación |
| [Dataset de presentación](./demo-dataset.md) | Cuentas, negocios, respaldo e inicialización protegida |
| [Benefy SRS.pdf](./Benefy%20SRS.pdf) | Especificación de requisitos de software, revisión 1.0 |

## Guías por componente

| Guía | Contenido |
| --- | --- |
| [Backend](../backend/README.md) | API Django, configuración, comandos y pruebas |
| [Frontend web](../frontend-web/README.md) | Portal React, build y despliegue estático |
| [Aplicación móvil](../mobile-app/README.md) | Pantallas, endpoints, configuración y publicación Expo |
| [Benef AI](../benef-ai/README.md) | Contrato `/chat`, HMAC, tools, despliegue y pruebas |

## Desarrollo

| Documento | Contenido |
| --- | --- |
| [Desarrollo local y demostración](./desarrollo-local.md) | Compose, launcher, dataset de demo y pruebas locales |
| [Archivo histórico](./archive/README.md) | SRS y material fuera de la operación vigente |
