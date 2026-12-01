"""Elimina imágenes antiguas sin referencia en la base de datos."""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError

from core.services import supabase_storage


class Command(BaseCommand):
    help = 'Limpia imágenes huérfanas antiguas de Supabase Storage.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--antiguedad-horas',
            type=int,
            default=24,
            help='Antigüedad mínima para borrar objetos (por defecto 24 horas).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Muestra cuántos objetos se borrarían sin eliminarlos.',
        )

    def handle(self, *args, **options):
        horas = options['antiguedad_horas']
        if horas < 1:
            raise CommandError('--antiguedad-horas debe ser al menos 1.')

        resultado = supabase_storage.limpiar_archivos_huerfanos(
            antiguedad=timedelta(hours=horas),
            dry_run=options['dry_run'],
        )
        etiqueta = 'Candidatos' if options['dry_run'] else 'Eliminados'
        self.stdout.write(
            f"Imágenes revisadas: {resultado['revisados']}; "
            f"{etiqueta.lower()}: {resultado['candidatos'] if options['dry_run'] else resultado['eliminados']}; "
            f"recientes conservadas: {resultado['omitidos_recientes']}; "
            f"sin fecha conservadas: {resultado['omitidos_sin_fecha']}; "
            f"errores: {len(resultado['errores'])}."
        )
        if options['dry_run']:
            for ruta in resultado['rutas_candidatas']:
                self.stdout.write(f'Candidato: {ruta}')
        for error in resultado['errores']:
            self.stderr.write(
                f"No se pudo eliminar {error['ruta']}: {error['detalle']}",
            )
        if resultado['errores']:
            raise CommandError(
                'La limpieza terminó con errores; volver a ejecutar para reintentar.',
            )
