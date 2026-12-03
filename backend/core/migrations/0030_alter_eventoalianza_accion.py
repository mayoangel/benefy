from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0029_validar_alianza_ab'),
    ]

    operations = [
        migrations.AlterField(
            model_name='eventoalianza',
            name='accion',
            field=models.CharField(
                choices=[
                    ('solicitud', 'Solicitud enviada'),
                    ('aceptacion', 'Alianza aceptada'),
                    ('rechazo', 'Solicitud rechazada'),
                    ('finalizacion', 'Alianza finalizada'),
                    ('recompensa', 'Beneficio de alianza creado'),
                    ('beneficio_editado', 'Beneficio de alianza editado'),
                    ('beneficio_desactivado', 'Beneficio de alianza desactivado'),
                ],
                max_length=30,
            ),
        ),
    ]
