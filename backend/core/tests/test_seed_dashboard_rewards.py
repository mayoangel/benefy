from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase

from core import models
from core.services.lealtad.metricas import metricas_negocio
from core.tests.helpers import crear_negocio
from core.utils.tiempo import fecha_negocio


class SeedDashboardRewardsTests(TestCase):
    def setUp(self):
        self.negocio = crear_negocio()

    @patch(
        'core.management.commands.seed_dashboard_rewards.is_local_database',
        return_value=True,
    )
    def test_seed_creates_ranked_redemptions_and_is_idempotent(self, _local):
        salida = StringIO()
        call_command(
            'seed_dashboard_rewards',
            negocio_id=self.negocio.pk,
            apply=True,
            stdout=salida,
        )

        self.assertEqual(models.CuponUsuario.objects.filter(negocio=self.negocio).count(), 6)
        self.assertEqual(models.Canje.objects.filter(negocio=self.negocio, anulado=False).count(), 6)
        hoy = fecha_negocio(self.negocio)
        metricas = metricas_negocio(
            self.negocio,
            hoy - timedelta(days=30),
            hoy,
        )
        self.assertEqual(
            metricas['top_recompensas'],
            [
                {'titulo': f'Demo canjes dashboard {self.negocio.pk} #1', 'total': 3},
                {'titulo': f'Demo canjes dashboard {self.negocio.pk} #2', 'total': 2},
                {'titulo': f'Demo canjes dashboard {self.negocio.pk} #3', 'total': 1},
            ],
        )

        call_command(
            'seed_dashboard_rewards',
            negocio_id=self.negocio.pk,
            apply=True,
            stdout=salida,
        )
        self.assertEqual(models.CuponUsuario.objects.filter(negocio=self.negocio).count(), 6)
        self.assertEqual(models.Canje.objects.filter(negocio=self.negocio, anulado=False).count(), 6)

    @patch(
        'core.management.commands.seed_dashboard_rewards.is_local_database',
        return_value=False,
    )
    def test_refuses_non_local_database(self, _local):
        with self.assertRaises(CommandError):
            call_command(
                'seed_dashboard_rewards',
                negocio_id=self.negocio.pk,
                apply=True,
                stdout=StringIO(),
            )
        self.assertFalse(models.CuponUsuario.objects.exists())
        self.assertFalse(models.Canje.objects.exists())

    @patch(
        'core.management.commands.seed_dashboard_rewards.is_local_database',
        return_value=True,
    )
    def test_default_invocation_only_prints_plan(self, _local):
        call_command(
            'seed_dashboard_rewards',
            negocio_id=self.negocio.pk,
            stdout=StringIO(),
        )
        self.assertFalse(models.CuponUsuario.objects.exists())
        self.assertFalse(models.Canje.objects.exists())
