from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class LimpiarImagenesStorageCommandTests(SimpleTestCase):
    @patch(
        'core.management.commands.limpiar_imagenes_storage.'
        'supabase_storage.limpiar_archivos_huerfanos',
    )
    def test_dry_run_usa_retencion_y_muestra_resumen(self, limpiar):
        limpiar.return_value = {
            'revisados': 4,
            'candidatos': 2,
            'eliminados': 0,
            'omitidos_recientes': 1,
            'omitidos_sin_fecha': 1,
            'rutas_candidatas': [
                'business-assets/businesses/1/logo/orphan.png',
            ],
            'errores': [],
        }
        salida = StringIO()

        call_command(
            'limpiar_imagenes_storage',
            '--antiguedad-horas',
            '48',
            '--dry-run',
            stdout=salida,
        )

        limpiar.assert_called_once_with(
            antiguedad=timedelta(hours=48),
            dry_run=True,
        )
        self.assertIn('candidatos: 2', salida.getvalue())
        self.assertIn(
            'Candidato: business-assets/businesses/1/logo/orphan.png',
            salida.getvalue(),
        )

    def test_rechaza_retencion_menor_a_una_hora(self):
        with patch(
            'core.management.commands.limpiar_imagenes_storage.'
            'supabase_storage.limpiar_archivos_huerfanos',
        ) as limpiar:
            with self.assertRaises(CommandError):
                call_command(
                    'limpiar_imagenes_storage',
                    '--antiguedad-horas',
                    '0',
                )
        limpiar.assert_not_called()
