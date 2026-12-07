"""Esquema F1 de beneficios de alianza por visita/puntos (expand-only).

Las columnas nuevas son nullables o tienen default seguro. Los índices se
crean de forma concurrente y el CHECK se agrega como NOT VALID para no tomar
un lock exclusivo durante un escaneo. La validación del CHECK ocurre en una
migración posterior, después del backfill.
"""

import django.db.models.deletion
from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


CHECK_ALIANZA_AB = """
SET LOCAL lock_timeout = '2s';
ALTER TABLE "core_recompensa"
ADD CONSTRAINT "recompensa_alianza_ab_valida"
CHECK (
    NOT ("modalidad_alianza" IN ('visita', 'puntos'))
    OR (
        "alianza_id" IS NOT NULL
        AND "negocio_id" IS NOT NULL
        AND "dinamica_id" IS NULL
        AND NOT "es_meta"
        AND "negocio_fuente_id" IS NOT NULL
        AND NOT ("negocio_fuente_id" = "negocio_id")
        AND (
            ("modalidad_alianza" = 'visita' AND "costo_desbloqueo" = 0)
            OR ("modalidad_alianza" = 'puntos' AND "costo_desbloqueo" > 0)
        )
    )
) NOT VALID;
"""

DROP_CHECK_ALIANZA_AB = """
ALTER TABLE "core_recompensa"
DROP CONSTRAINT IF EXISTS "recompensa_alianza_ab_valida";
"""

CREAR_INDICE_UNICO_VISITA = """
CREATE UNIQUE INDEX CONCURRENTLY "cupon_unico_por_visita"
ON "core_cuponusuario" ("recompensa_id", "visita_origen_id")
WHERE "visita_origen_id" IS NOT NULL;
"""

ELIMINAR_INDICE_UNICO_VISITA = (
    'DROP INDEX CONCURRENTLY IF EXISTS "cupon_unico_por_visita";'
)


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('core', '0024_dispositivopush'),
    ]

    operations = [
        migrations.AddField(
            model_name='recompensa',
            name='modalidad_alianza',
            field=models.CharField(
                blank=True,
                choices=[
                    ('legacy', 'Beneficio de alianza existente'),
                    ('visita', 'Beneficio por visita'),
                    ('puntos', 'Beneficio con puntos'),
                ],
                max_length=20,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='negocio_fuente',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='beneficios_alianza_como_fuente',
                to='core.negocio',
            ),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='frecuencia_obtencion',
            field=models.CharField(
                choices=[
                    ('unica', 'Única'),
                    ('por_visita', 'Por visita'),
                    ('semanal', 'Semanal'),
                    ('mensual', 'Mensual'),
                ],
                default='unica',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='maximo_por_cliente',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='ambito_canje',
            field=models.CharField(
                choices=[
                    ('todas', 'Todas las sucursales'),
                    ('seleccionadas', 'Sucursales seleccionadas'),
                ],
                default='todas',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='sucursales_autorizadas',
            field=models.ManyToManyField(
                blank=True,
                related_name='recompensas_autorizadas',
                to='core.sucursal',
            ),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='campana_inicio',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='campana_fin',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='aprobacion_fuente',
            field=models.CharField(
                choices=[
                    ('no_requerida', 'No requerida'),
                    ('pendiente', 'Pendiente'),
                    ('aprobada', 'Aprobada'),
                    ('rechazada', 'Rechazada'),
                    ('revocada', 'Revocada'),
                ],
                default='no_requerida',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='aprobado_por',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='beneficios_alianza_aprobados',
                to='core.usuario',
            ),
        ),
        migrations.AddField(
            model_name='recompensa',
            name='fecha_aprobacion',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='cuponusuario',
            name='visita_origen',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='cupones_alianza',
                to='core.registroactividad',
            ),
        ),
        migrations.AddField(
            model_name='cuponusuario',
            name='negocio_puntos_origen',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='cupones_como_origen_puntos',
                to='core.negocio',
            ),
        ),
        migrations.AddField(
            model_name='cuponusuario',
            name='canje_snapshot',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='cuponusuario',
            name='origen',
            field=models.CharField(
                choices=[
                    ('puntos', 'Adquirido con puntos'),
                    ('meta', 'Recompensa de tarjeta'),
                    ('admin', 'Emisión administrativa'),
                    ('alianza_visita', 'Beneficio por visita de alianza'),
                    ('alianza_puntos', 'Beneficio con puntos de alianza'),
                ],
                default='puntos',
                max_length=30,
            ),
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(CHECK_ALIANZA_AB, DROP_CHECK_ALIANZA_AB),
            ],
            state_operations=[
                migrations.AddConstraint(
                    model_name='recompensa',
                    constraint=models.CheckConstraint(
                        condition=(
                            ~models.Q(modalidad_alianza__in=['visita', 'puntos'])
                            | (
                                models.Q(
                                    alianza__isnull=False,
                                    negocio__isnull=False,
                                    dinamica__isnull=True,
                                    es_meta=False,
                                    negocio_fuente__isnull=False,
                                )
                                & ~models.Q(negocio_fuente=models.F('negocio'))
                                & (
                                    models.Q(
                                        modalidad_alianza='visita',
                                        costo_desbloqueo=0,
                                    )
                                    | models.Q(
                                        modalidad_alianza='puntos',
                                        costo_desbloqueo__gt=0,
                                    )
                                )
                            )
                        ),
                        name='recompensa_alianza_ab_valida',
                    ),
                ),
            ],
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    CREAR_INDICE_UNICO_VISITA,
                    ELIMINAR_INDICE_UNICO_VISITA,
                ),
            ],
            state_operations=[
                migrations.AddConstraint(
                    model_name='cuponusuario',
                    constraint=models.UniqueConstraint(
                        condition=models.Q(visita_origen__isnull=False),
                        fields=('recompensa', 'visita_origen'),
                        name='cupon_unico_por_visita',
                    ),
                ),
            ],
        ),
        AddIndexConcurrently(
            model_name='recompensa',
            index=models.Index(
                condition=models.Q(alianza__isnull=False),
                fields=['negocio_fuente', 'modalidad_alianza', 'status'],
                name='recompensa_alianza_fuente_idx',
            ),
        ),
        AddIndexConcurrently(
            model_name='cuponusuario',
            index=models.Index(
                fields=['usuario', 'recompensa', 'fecha_emision'],
                name='cupon_usuario_rec_fecha_idx',
            ),
        ),
        AddIndexConcurrently(
            model_name='cuponusuario',
            index=models.Index(
                fields=['recompensa', 'fecha_emision'],
                name='cupon_rec_fecha_idx',
            ),
        ),
    ]
