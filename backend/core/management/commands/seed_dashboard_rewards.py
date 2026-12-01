from uuid import NAMESPACE_URL, uuid5

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core import models
from core.management.commands.seed_demo import is_local_database
from core.services.lealtad import cupones


class Command(BaseCommand):
    help = 'Prepara canjes de muestra para la gráfica local de recompensas.'

    def add_arguments(self, parser):
        parser.add_argument('--negocio-id', type=int, required=True)
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        if not is_local_database():
            raise CommandError(
                'Este comando solo puede usarse con la base PostgreSQL local.'
            )

        negocio_id = options['negocio_id']
        negocio = models.Negocio.objects.filter(
            pk=negocio_id,
            status=True,
        ).first()
        if negocio is None:
            raise CommandError(
                f'No existe un negocio activo con ID {negocio_id}.'
            )
        if not options['apply']:
            self.stdout.write(
                f'Plan: crear hasta 3 recompensas y 6 canjes de prueba '
                f'para "{negocio.nombre}" (ID {negocio_id}). No se modificaron datos; '
                'agrega --apply para continuar.'
            )
            return

        creados = 0
        existentes = 0
        ahora = timezone.now()
        with transaction.atomic():
            negocio = models.Negocio.objects.select_for_update().filter(
                pk=negocio_id,
                status=True,
            ).first()
            if negocio is None:
                raise CommandError(
                    f'No existe un negocio activo con ID {negocio_id}.'
                )

            for posicion, cantidad in enumerate((3, 2, 1), start=1):
                titulo = f'Demo canjes dashboard {negocio.pk} #{posicion}'
                recompensa, _ = models.Recompensa.objects.get_or_create(
                    negocio=negocio,
                    titulo=titulo,
                    defaults={
                        'descripcion': 'Recompensa de prueba para el dashboard local.',
                        'tipo': 'gratis',
                        'costo_desbloqueo': 0,
                        'terminos_condiciones': 'Solo para validar el dashboard local.',
                        'vigencia_dias': 30,
                    },
                )
                if (
                    not recompensa.status
                    or recompensa.costo_desbloqueo != 0
                    or recompensa.vigencia_dias is None
                    or recompensa.dinamica_id is not None
                    or recompensa.alianza_id is not None
                ):
                    raise CommandError(
                        f'La recompensa demo "{titulo}" no es compatible; '
                        'no se hicieron cambios.'
                    )

                for numero in range(1, cantidad + 1):
                    correo = (
                        f'dashboard-canje-demo-{negocio.pk}-'
                        f'{posicion}-{numero}@example.invalid'
                    )
                    usuario, _ = models.Usuario.objects.get_or_create(
                        correo=correo,
                        defaults={
                            'nombre': 'Cliente',
                            'apellido': 'Demo',
                            'rol': 'consumidor',
                        },
                    )
                    if (
                        usuario.supabase_uid is not None
                        or usuario.rol != 'consumidor'
                        or not usuario.is_active
                    ):
                        raise CommandError(
                            f'El perfil de prueba {correo} no es un perfil '
                            'local seguro; no se hicieron cambios.'
                        )

                    clave = uuid5(
                        NAMESPACE_URL,
                        f'dashboard-reward-demo:{negocio.pk}:{recompensa.pk}:{usuario.pk}',
                    )
                    cupon, _ = cupones.adquirir_cupon(
                        usuario=usuario,
                        recompensa_id=recompensa.pk,
                        clave_idempotencia=clave,
                        ahora=ahora,
                    )
                    canje_existente = models.Canje.objects.filter(
                        cupon=cupon,
                    ).first()
                    if canje_existente:
                        if canje_existente.anulado:
                            raise CommandError(
                                f'El canje demo de {correo} está anulado. '
                                'No se modificaron datos.'
                            )
                        existentes += 1
                        continue

                    cupones.canjear_cupon(
                        usuario=usuario,
                        cupon_uuid=cupon.uuid,
                        ahora=ahora,
                    )
                    creados += 1

        self.stdout.write(self.style.SUCCESS(
            f'Canjes demo nuevos: {creados}; ya existentes: {existentes}. '
            'En el dashboard selecciona “Últimos 30 días” y pulsa “Actualizar”.'
        ))
