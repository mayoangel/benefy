from io import StringIO
from django.core.management import call_command
from django.db.models import Count
from django.test import TestCase
from django.utils import timezone
from core import models
from core.management.commands.seed_demo import Command
from core.services import notificaciones
from core.services.showcase_auth import SHOWCASE
from core.services.showcase_reset import clear_application_data, schema_fingerprint, verify_project
from django.core.management import CommandError
from unittest.mock import patch
from core.services.showcase_reset import remote_inventory


class ShowcaseDemoTests(TestCase):
    def run_seed(self):
        # TestCase mantiene una transacción abierta y los callbacks de
        # on_commit no se ejecutan; se crean de inmediato para validar el
        # contenido real de las notificaciones dentro del seed.
        with patch('core.services.notificaciones.programar_notificacion',
                   side_effect=notificaciones.crear_notificacion):
            call_command('seed_demo', apply=True, offline_profiles=True, stdout=StringIO())

    def test_reset_requires_an_explicit_option(self):
        parser = Command().create_parser('manage.py', 'seed_demo')
        self.assertIn('reset', {action.dest for action in parser._actions})

    def test_showcase_preserves_balances_and_is_idempotent(self):
        self.run_seed()
        self.assertEqual(models.Negocio.objects.count(), 4)
        self.assertEqual(models.Sucursal.objects.count(), 6)
        self.assertEqual(models.Usuario.objects.count(), 67)
        self.assertGreater(models.RegistroActividad.objects.count(), 1000)
        tracked = (models.Usuario, models.RegistroActividad, models.CuponUsuario, models.Canje,
                   models.MovimientoPuntos, models.Alianza, models.EventoAlianza, models.Recompensa,
                   models.Notificacion)
        before = {m.__name__: list(m.objects.order_by('pk').values_list('pk', flat=True)) for m in tracked}
        membership = models.UsuarioNegocio.objects.filter(rol_comercio='empleado').first()
        membership.status = False
        membership.save()
        self.run_seed()
        membership.refresh_from_db()
        self.assertFalse(membership.status)
        self.assertEqual(before, {m.__name__: list(m.objects.order_by('pk').values_list('pk', flat=True)) for m in tracked})

    def test_showcase_exposes_alliance_and_loyalty_flows(self):
        self.run_seed()
        aurora = models.Negocio.objects.get(slug=SHOWCASE + '-aurora')
        impulso = models.Negocio.objects.get(slug=SHOWCASE + '-impulso')
        norte = models.Negocio.objects.get(slug=SHOWCASE + '-norte')
        user = models.Usuario.objects.get(correo='user@benefy.com')

        alianza = models.Alianza.objects.get(negocio1=aurora, negocio2=impulso, status='activa')
        self.assertTrue(alianza.vigente)
        self.assertEqual(models.Recompensa.objects.filter(alianza=alianza, negocio=aurora).count(), 1)
        self.assertEqual(models.Recompensa.objects.filter(alianza=alianza, negocio=impulso).count(), 1)
        self.assertTrue(models.Alianza.objects.filter(
            negocio1=aurora, negocio2=norte, status='pendiente',
        ).exists())

        dinamica = models.Dinamica.objects.get(negocio=aurora, tipo='sellos')
        ciclo = models.CicloTarjeta.objects.get(usuario=user, dinamica=dinamica, estado='en_curso')
        self.assertEqual(ciclo.sellos_actuales, ciclo.meta - 1)
        self.assertTrue(models.CuponUsuario.objects.filter(
            usuario=user, status='disponible', fecha_expiracion__gt=timezone.now(),
        ).exists())
        self.assertTrue(models.Notificacion.objects.filter(usuario=user, tipo='visita').exists())
        self.assertTrue(models.Notificacion.objects.filter(usuario=user, tipo='cupon').exists())

        single_branch = models.Sucursal.objects.filter(status=True).values('negocio').annotate(
            n=Count('id')).filter(n=1).values_list('negocio', flat=True)
        self.assertFalse(models.Canje.objects.filter(
            negocio_id__in=single_branch, sucursal__isnull=True,
        ).exists())

    def test_cleanup_preserves_catalogue_and_schema(self):
        self.run_seed()
        before = schema_fingerprint()
        catalog = list(models.PlanSuscripcion.objects.values_list('pk', flat=True))
        clear_application_data()
        self.assertFalse(models.Usuario.objects.exists())
        self.assertFalse(models.Negocio.objects.exists())
        self.assertFalse(models.Alianza.objects.exists())
        self.assertFalse(models.EventoAlianza.objects.exists())
        self.assertFalse(models.ClienteStripe.objects.exists())
        self.assertFalse(models.CheckoutStripe.objects.exists())
        self.assertFalse(models.EliminacionCuenta.objects.exists())
        self.assertEqual(catalog, list(models.PlanSuscripcion.objects.values_list('pk', flat=True)))
        self.assertEqual(before, schema_fingerprint())

    def test_wrong_project_is_always_rejected(self):
        with self.assertRaises(CommandError):
            verify_project('another-project')

    def test_external_schema_reference_blocks_cleanup_even_with_same_table_name(self):
        with patch('core.services.showcase_reset.connection.cursor') as factory:
            cursor = factory.return_value.__enter__.return_value
            cursor.fetchall.side_effect = [[('uid',)], [('other_schema', 'core_usuario', 'public', 'core_usuario')]]
            cursor.fetchone.side_effect = [(0,), (0,)]
            with self.assertRaises(CommandError):
                remote_inventory([{'id': 'uid'}])
