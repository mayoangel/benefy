"""Expira los cupones disponibles vencidos."""

from django.core.management.base import BaseCommand

from core import models
from core.services.lealtad import cupones


class Command(BaseCommand):
    help = 'Marca como vencidos los cupones disponibles cuya fecha de expiración ya pasó.'

    def add_arguments(self, parser):
        parser.add_argument('--usuario', type=int, help='Limita a un usuario.')
        parser.add_argument('--negocio', type=int, help='Limita a un negocio.')
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Cuenta los cupones por vencer sin modificar datos.',
        )

    def handle(self, *args, **options):
        usuario = None
        negocio = None
        if options.get('usuario'):
            usuario = models.Usuario.objects.get(pk=options['usuario'])
        if options.get('negocio'):
            negocio = models.Negocio.objects.get(pk=options['negocio'])
        total = cupones.expirar_cupones(
            usuario=usuario,
            negocio=negocio,
            dry_run=options['dry_run'],
        )
        if options['dry_run']:
            self.stdout.write(self.style.SUCCESS(f'Cupones por vencer (dry-run): {total}'))
        else:
            self.stdout.write(self.style.SUCCESS(f'Cupones vencidos: {total}'))
