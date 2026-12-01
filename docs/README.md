# Documentación

Documentación funcional y técnica de Benefy. La ejecución y el estado del
proyecto están en el [README raíz](../README.md); cada subproyecto mantiene su
propia guía.

| Documento | Contenido |
| --- | --- |
| [Autenticación y permisos](./autenticacion.md) | Supabase Auth, sesión web, onboarding, roles y matriz de acceso |
| [Eliminación de cuenta](./eliminacion-cuenta.md) | Baja, anonimización, bloqueo de propietarios y reintentos |
| [Avatares en Supabase Storage](./supabase-storage-avatares.md) | Bucket, RLS, contrato de URL y validación |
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

El SRS describe requisitos de producto, no funcionalidades terminadas. Las
diferencias vigentes están resumidas en el
[README raíz](../README.md#diferencias-con-el-srs). Los informes de validación
no se versionan: las pruebas vigentes son la suite de Django (`backend/README.md`)
y el typecheck/build del frontend.
