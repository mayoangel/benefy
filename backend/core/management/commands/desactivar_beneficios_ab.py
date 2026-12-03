"""Desactiva los beneficios de alianza por visita/puntos para rollback."""

from django.core.management.base import BaseCommand

from core import models


class Command(BaseCommand):
    help = (
        'Desactiva (status=False) todos los beneficios de alianza con modalidad '
        'visita o puntos. Úsalo antes de volver a un backend anterior a F1.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Cuenta los beneficios afectados sin modificar datos.',
        )

    def handle(self, *args, **options):
        beneficios = models.Recompensa.objects.filter(
            modalidad_alianza__in=('visita', 'puntos'),
        )
        total = beneficios.count()
        activos = beneficios.filter(status=True).count()
        inactivos = total - activos

        if options['dry_run']:
            self.stdout.write(self.style.WARNING(
                'Beneficios A/B (dry-run): '
                f'total={total} activos_por_desactivar={activos} '
                f'ya_inactivos={inactivos}'
            ))
            return

        desactivados = beneficios.filter(status=True).update(status=False)
        self.stdout.write(self.style.SUCCESS(
            'Beneficios A/B desactivados: '
            f'total={total} desactivados={desactivados} '
            f'ya_inactivos={inactivos}'
        ))
