# Rollback de beneficios de alianza A/B

Este documento cubre la fase F1 del rediseño de alianzas: columnas nuevas,
guardas de compatibilidad, backfill y el flag `BENEFY_ALIANZAS_AB`. Las fases
F2/F3 agregarán creación, emisión y adquisición; este piso de rollback debe
revisarse cuando entren en producción.

## Piso de rollback

El piso mínimo es el release F1. Un backend anterior a F1 no conoce
`modalidad_alianza`, `negocio_fuente`, `canje_snapshot` ni las guardas del
catálogo, por lo que puede publicar y canjear beneficios A/B sin las
restricciones nuevas.

## Procedimiento

1. Apagar el flag `BENEFY_ALIANZAS_AB` (valor `0`/`false`) y reiniciar el
   backend. En F1 solo existe la bandera; las guardas siguen activas.
2. Si el destino del rollback es un backend **anterior a F1**, ejecutar:

   ```powershell
   python manage.py desactivar_beneficios_ab --dry-run
   python manage.py desactivar_beneficios_ab
   ```

   El comando pone `status=False` en toda `Recompensa` con
   `modalidad_alianza` `visita` o `puntos`. El backend viejo respeta
   `status=False` tanto en el catálogo como en la adquisición, por lo que los
   beneficios A/B dejan de ofrecerse.

3. Verificar que no queden beneficios A/B activos:

   ```powershell
   python manage.py desactivar_beneficios_ab --dry-run
   ```

   El resultado debe reportar `activos_por_desactivar=0`.

## Riesgo residual

- Los cupones A/B **ya emitidos** siguen siendo canjeables. Un backend anterior
  a F1 ignora `canje_snapshot` y podría permitir el canje en sucursales no
  autorizadas. Por eso un rollback por debajo de F1 requiere aprobación
  explícita y, si aplica, anulación manual de los cupones A/B abiertos.
- El esquema **no se revierte** mientras existan filas A/B: las columnas
  nuevas son la fuente de verdad de modalidad, fuente de puntos y snapshot.
  Revertir las migraciones con datos A/B perdería esa información.
- El backfill histórico de `MovimientoPuntos.cupon` y
  `CuponUsuario.negocio_puntos_origen` es de datos, no de esquema. Su reversa
  restaura `NULL` en las filas correlacionadas; no es necesario revertirla
  para operar con el backend anterior.
