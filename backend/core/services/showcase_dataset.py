"""Dataset de seis meses, generado por el motor de lealtad existente."""
from datetime import datetime, time, timedelta
from concurrent.futures import ThreadPoolExecutor
import random
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone

from core import access, models
from core.services import alianzas, membresias, planes
from core.services.lealtad import cupones, puntos, visitas
from core.services.showcase_auth import SHOWCASE, accounts

ZONE = ZoneInfo('America/Tijuana')
BUSINESSES = [
    ('aurora', 'Café Aurora', 'Cafetería', 'premium', ['Centro', 'Río'], 10, 5, 90, 'business-aurora'),
    ('norte', 'Barbería Norte', 'Barbería', 'free', ['Centro'], 15, 3, 180, 'business'),
    ('impulso', 'Impulso Fitness', 'Gimnasio', 'premium', ['Río', 'Playas'], 20, 8, 120, 'business-impulso'),
    ('verde', 'Casa Verde', 'Restaurante', 'free', ['Cacho'], 10, 4, 90, 'business-verde'),
]
ALIANZA_BENEFICIOS = {
    'aurora': ('10% de alianza · Café Aurora',
               'Descuento exclusivo para clientes de Impulso Fitness.'),
    'impulso': ('10% de alianza · Impulso Fitness',
                'Descuento exclusivo para clientes de Café Aurora.'),
}
FIRST = ['Mariana', 'Roberto', 'Valeria', 'Daniel', 'Sofía', 'Diego', 'Camila', 'Mateo', 'Lucía', 'Andrés', 'Elena', 'Nicolás']
LAST = ['García', 'Navarro', 'Cruz', 'López', 'Torres']


def stable_id(value):
    return uuid5(NAMESPACE_URL, SHOWCASE + ':' + value)


def profile_defaults(name, uid):
    if name.startswith('customer-'):
        i = int(name.split('-')[1])
        first, last = FIRST[i % len(FIRST)], LAST[i // len(FIRST)]
    else:
        first, last = {
            'admin': ('Ana', 'Administración'),
            'business': ('Alejandro', 'Martínez'),
            'business-aurora': ('Renata', 'Flores'),
            'business-impulso': ('Marco', 'Ruiz'),
            'business-verde': ('Lucía', 'Santos'),
            'user': ('Mariana', 'García'),
            'supervisor': ('Daniel', 'López'),
            'employee': ('Sofía', 'Torres'),
        }[name]
    return {'supabase_uid': uid, 'nombre': first, 'apellido': last,
            'rol': 'admin_sistema' if name == 'admin' else 'consumidor'}


def create_resource(model, lookup, defaults):
    obj = model.objects.filter(**lookup).first()
    if obj is not None:
        return obj, False
    access.verificar_limite_creacion(model, {**lookup, **defaults})
    return model.objects.create(**lookup, **defaults), True


def seed_showcase(identities, progress=lambda message: None, parallel=False):
    profiles = {}
    with transaction.atomic():
        for name, email in accounts().items():
            user, _ = models.Usuario.objects.get_or_create(correo=email, defaults=profile_defaults(name, identities[name]))
            if user.supabase_uid != identities[name]:
                raise CommandError('Una identidad existente no coincide con Auth; se cancela sin reasignarla.')
            profiles[name] = user
    customer_names = ['user'] + [f'customer-{i:02}' for i in range(1, 60)]
    jobs = list(enumerate(BUSINESSES))
    if parallel:
        # Cada negocio tiene sus saldos, lotes y claves de operación independientes.
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(_seed_business, spec, profiles, customer_names, progress) for spec in jobs]
            for future in futures:
                future.result()
    else:
        for spec in jobs:
            _seed_business(spec, profiles, customer_names, progress)
    _seed_alianzas(profiles, progress)
    _tarjeta_casi_completa(profiles)
    puntos.expirar_puntos()
    _ensure_available_coupon(profiles)
    return validate_showcase()


def _seed_business(spec, profiles, customer_names, progress):
    biz_index, (slug, title, category_name, plan_code, branch_names, grant, stamps, expiry, owner_name) = spec
    owner = profiles[owner_name]
    try:
        with transaction.atomic():
            category, _ = models.CategoriaNegocio.objects.get_or_create(nombre=category_name)
            business, created = models.Negocio.objects.get_or_create(slug=SHOWCASE + '-' + slug, defaults={
                'nombre': title, 'descripcion': f'{title}: calidad, atención cercana y beneficios por cada visita.',
                'correo': slug + '@negocios.benefy.example.invalid', 'direccion': 'Tijuana, Baja California',
                'categoria': category, 'qr_uuid': stable_id('business:' + slug),
            })
            if business.qr_uuid != stable_id('business:' + slug):
                raise CommandError('El negocio coincide con un identificador ajeno al dataset.')
            if created:
                anchor = timezone.now().astimezone(ZONE).date()
                start = datetime.combine(anchor - timedelta(days=190), time(10), ZONE)
                models.Negocio.objects.filter(pk=business.pk).update(fecha_registro=start)
                business.fecha_registro = start
                planes.asignar_free_inicial(business, actor=owner, motivo='Inicialización de demostración.')
                if plan_code == 'premium':
                    planes.cambiar_plan(negocio=business, plan=models.PlanSuscripcion.objects.get(codigo='premium'),
                                        actor=profiles['admin'], motivo='Demostración de capacidades Premium.')
            anchor_date = business.fecha_registro.astimezone(ZONE).date() + timedelta(days=190)
            anchor = datetime.combine(anchor_date, time(12), ZONE)
            start = anchor - timedelta(days=190)
            branches = []
            for branch_name in branch_names:
                branch, new = create_resource(models.Sucursal, {'qr_uuid': stable_id(slug + ':' + branch_name)}, {
                    'nombre': branch_name, 'negocio': business, 'ciudad': 'Tijuana',
                    'direccion': {'Centro': 'Av. Revolución 1200', 'Río': 'Paseo de los Héroes 9500',
                                  'Playas': 'Paseo Ensenada 120', 'Cacho': 'Av. Brasil 480'}[branch_name],
                })
                if new:
                    models.Sucursal.objects.filter(pk=branch.pk).update(fecha_registro=start)
                branches.append(branch)
            for name, role in [(owner_name, 'dueno'), ('supervisor', 'supervisor'), ('employee', 'empleado')]:
                branch = None if role == 'dueno' else branches[0]
                if not models.UsuarioNegocio.objects.filter(usuario=profiles[name], negocio=business).exists():
                    access.verificar_limite_creacion(models.UsuarioNegocio, {'negocio': business, 'rol_comercio': role, 'status': True})
                    membresias.crear_membresia(usuario=profiles[name], negocio=business, sucursal=branch,
                        rol_comercio=role, actor=owner, motivo='Equipo de demostración.')
            program, _ = create_resource(models.Dinamica, {'negocio': business, 'nombre': 'Puntos ' + title}, {
                'tipo': 'puntos', 'regla_conversion': grant, 'dias_expiracion_puntos': expiry, 'fecha_inicio': start,
            })
            card, _ = create_resource(models.Dinamica, {'negocio': business, 'nombre': 'Tu próxima recompensa · ' + title}, {
                'tipo': 'sellos', 'meta': stamps, 'es_repetible': True, 'fecha_inicio': start,
            })
            reward, _ = create_resource(models.Recompensa, {'negocio': business, 'titulo': ['Café de la casa', 'Arreglo de barba', 'Clase especial', 'Postre de temporada'][biz_index]}, {
                'descripcion': 'Un beneficio para agradecer tu preferencia.', 'tipo': 'gratis', 'costo_desbloqueo': 30,
                'terminos_condiciones': 'Una recompensa por visita. Sujeto a disponibilidad.', 'vigencia_dias': 60,
            })
            create_resource(models.Recompensa, {'negocio': business, 'titulo': '15% en tu próxima visita'}, {
                'descripcion': 'Un detalle para que vuelvas.', 'tipo': 'descuento', 'descuento': 15,
                'costo_desbloqueo': 80, 'terminos_condiciones': 'No acumulable.', 'vigencia_dias': 45,
            })
            create_resource(models.Recompensa, {'dinamica': card, 'es_meta': True}, {
                'negocio': business, 'titulo': 'Visita de cortesía · ' + title, 'descripcion': 'Tu constancia tiene premio.',
                'tipo': 'gratis', 'costo_desbloqueo': 0, 'terminos_condiciones': 'Válido al completar la tarjeta.', 'vigencia_dias': 60,
            })
        assigned = [name for index, name in enumerate(customer_names) if index % 4 == biz_index or name == 'user']
        for customer_index, name in enumerate(assigned):
            customer = profiles[name]
            rng = random.Random(str(stable_id(slug + ':' + name)))
            offsets = sorted(rng.sample(range(2, 180), 16) + [1, 180], reverse=True)
            with transaction.atomic():
                existing = set(models.RegistroActividad.objects.filter(usuario=customer, negocio=business, tipo='visita').values_list('fecha_negocio', flat=True))
                for visit_index, offset in enumerate(offsets):
                    when = anchor - timedelta(days=offset)
                    if when.date() in existing:
                        continue
                    branch = branches[rng.randrange(len(branches))]
                    result = visitas.registrar_visita(usuario=customer, qr_uuid=branch.qr_uuid, ahora=when)
                    if result['already_registered']:
                        continue
                    models.RegistroActividad.objects.filter(pk=result['visita'].pk).update(fecha=when)
                    models.MovimientoPuntos.objects.filter(usuario=customer, negocio=business,
                        referencia=f"visita:{result['visita'].pk}", tipo='otorgado').update(fecha=when)
                    models.CuponUsuario.objects.filter(uuid__in=result['cupones_emitidos']).update(fecha_emision=when)
                    if visit_index in (5, 11, 17):
                        coupon, new = cupones.adquirir_cupon(usuario=customer, recompensa_id=reward.pk,
                            clave_idempotencia=str(stable_id(f'coupon:{slug}:{name}:{visit_index}')), ahora=when)
                        if new:
                            models.CuponUsuario.objects.filter(pk=coupon.pk).update(fecha_emision=when)
                            models.MovimientoPuntos.objects.filter(usuario=customer, negocio=business,
                                referencia='adquisicion:' + coupon.clave_idempotencia).update(fecha=when)
                            if visit_index != 17:
                                redemption, _ = cupones.canjear_cupon(usuario=customer, cupon_uuid=coupon.uuid,
                                    sucursal_id=branch.pk, ahora=when)
                                models.Canje.objects.filter(pk=redemption.pk).update(fecha=when)
            if customer_index % 3 == 0:
                progress(f'{title}: historial de {customer_index + 1}/{len(assigned)} clientes completado.')
    finally:
        if not connection.in_atomic_block:
            connection.close()


def _business(slug):
    business = models.Negocio.objects.filter(slug=SHOWCASE + '-' + slug).first()
    if business is None:
        raise CommandError('Falta un negocio del dataset de demostración.')
    return business


def _alianza_vigente(first, second, ahora):
    return models.Alianza.objects.filter(
        status__in=('pendiente', 'activa'),
        fecha_fin__gte=ahora,
    ).filter(
        Q(negocio1=first, negocio2=second) | Q(negocio1=second, negocio2=first),
    ).order_by('pk').first()


def _seed_alianzas(profiles, progress):
    """Crea la alianza activa, sus beneficios y una solicitud pendiente."""
    aurora, impulso, norte = _business('aurora'), _business('impulso'), _business('norte')
    aurora_owner, impulso_owner = profiles['business-aurora'], profiles['business-impulso']
    ahora = timezone.now()
    with transaction.atomic():
        alianza = _alianza_vigente(aurora, impulso, ahora)
        if alianza is None:
            alianza = alianzas.crear_solicitud(
                usuario=aurora_owner,
                negocio_origen=aurora,
                negocio_destino=impulso,
                condicion_participacion='Intercambio de beneficios para clientes frecuentes de ambos negocios.',
                fecha_inicio=ahora - timedelta(days=30),
                fecha_fin=ahora + timedelta(days=90),
            )
        if alianza.status == 'pendiente':
            responder = impulso_owner if alianza.negocio2_id == impulso.pk else aurora_owner
            alianza = alianzas.responder_solicitud(
                usuario=responder, alianza_id=alianza.pk, aceptar=True, ahora=ahora,
            )
        if alianza.status != 'activa' or alianza.fecha_inicio > ahora or alianza.fecha_fin <= ahora:
            raise CommandError('La alianza de demostración no quedó activa y vigente.')
        for business, owner in ((aurora, aurora_owner), (impulso, impulso_owner)):
            if models.Recompensa.objects.filter(alianza=alianza, negocio=business).exists():
                continue
            slug = business.slug[len(SHOWCASE) + 1:]
            titulo, descripcion = ALIANZA_BENEFICIOS[slug]
            alianzas.crear_recompensa(
                usuario=owner, alianza=alianza, negocio=business,
                datos={
                    'titulo': titulo,
                    'descripcion': descripcion,
                    'tipo': 'descuento',
                    'descuento': 10,
                    'costo_desbloqueo': 40,
                    'terminos_condiciones': 'Válido una vez por cliente y por visita. No acumulable con otras promociones.',
                    'vigencia_dias': 60,
                },
            )
        pendiente = _alianza_vigente(aurora, norte, ahora)
        if pendiente is None:
            alianzas.crear_solicitud(
                usuario=aurora_owner,
                negocio_origen=aurora,
                negocio_destino=norte,
                condicion_participacion='Propuesta de beneficios cruzados para clientes de ambos negocios.',
                fecha_inicio=ahora,
                fecha_fin=ahora + timedelta(days=60),
            )
    progress('Alianzas de demostración preparadas.')


def _fecha_visita_disponible(business, usadas, ahora):
    anchor = datetime.combine(
        business.fecha_registro.astimezone(ZONE).date() + timedelta(days=190), time(12), ZONE,
    )
    for offset in range(0, 191):
        candidato = anchor - timedelta(days=offset)
        if candidato <= ahora and candidato.date() not in usadas:
            return candidato
    return None


def _tarjeta_casi_completa(profiles):
    """Deja la tarjeta de Café Aurora a un sello de completarse con visitas reales."""
    user, business = profiles['user'], _business('aurora')
    dinamica = models.Dinamica.objects.filter(
        negocio=business, tipo='sellos', status=True,
    ).order_by('-fecha_registro', '-pk').first()
    branch = models.Sucursal.objects.filter(negocio=business, status=True).order_by('pk').first()
    if dinamica is None or branch is None:
        raise CommandError('Falta la tarjeta de sellos o una sucursal activa de Café Aurora.')
    with transaction.atomic():
        ciclo = models.CicloTarjeta.objects.select_for_update().filter(
            usuario=user, dinamica=dinamica, estado='en_curso',
        ).first()
        if ciclo is None:
            raise CommandError('El cliente de demostración no tiene una tarjeta en curso en Café Aurora.')
        objetivo = max(ciclo.meta - 1, 0)
        if ciclo.sellos_actuales > objetivo:
            raise CommandError('La tarjeta de Café Aurora supera el estado esperado para la demostración.')
        if ciclo.sellos_actuales == objetivo:
            return
        usadas = set(models.RegistroActividad.objects.filter(
            usuario=user, negocio=business, tipo='visita',
        ).values_list('fecha_negocio', flat=True))
        ahora = timezone.now()
        while ciclo.sellos_actuales < objetivo:
            when = _fecha_visita_disponible(business, usadas, ahora)
            if when is None:
                raise CommandError('No quedan fechas disponibles para la tarjeta de demostración.')
            result = visitas.registrar_visita(usuario=user, qr_uuid=branch.qr_uuid, ahora=when)
            if result['already_registered']:
                usadas.add(when.date())
                continue
            models.RegistroActividad.objects.filter(pk=result['visita'].pk).update(fecha=when)
            models.MovimientoPuntos.objects.filter(
                usuario=user, negocio=business,
                referencia=f"visita:{result['visita'].pk}", tipo='otorgado',
            ).update(fecha=when)
            models.CuponUsuario.objects.filter(uuid__in=result['cupones_emitidos']).update(fecha_emision=when)
            usadas.add(when.date())
            ciclo.refresh_from_db()
        if ciclo.sellos_actuales != objetivo:
            raise CommandError('No fue posible dejar la tarjeta de demostración a un sello de completarse.')


def _ensure_available_coupon(profiles):
    """Garantiza un cupón disponible y vigente mediante una adquisición real."""
    user = profiles['user']
    ahora = timezone.now()
    if models.CuponUsuario.objects.filter(
        usuario=user, status='disponible', fecha_expiracion__gt=ahora,
    ).exists():
        return
    saldo = models.SaldoPuntos.objects.filter(
        usuario=user, saldo_actual__gte=30,
    ).select_related('negocio').order_by('-saldo_actual', 'negocio_id').first()
    if saldo is None:
        raise CommandError('El cliente de demostración no tiene saldo suficiente para un cupón disponible.')
    reward = models.Recompensa.objects.filter(
        negocio=saldo.negocio, status=True, es_meta=False, costo_desbloqueo=30,
    ).order_by('pk').first()
    if reward is None:
        raise CommandError('No existe una recompensa de 30 puntos para el cupón de demostración.')
    with transaction.atomic():
        coupon, created = cupones.adquirir_cupon(
            usuario=user, recompensa_id=reward.pk,
            clave_idempotencia=str(stable_id('coupon:showcase-available:user')), ahora=ahora,
        )
        if created:
            models.CuponUsuario.objects.filter(pk=coupon.pk).update(fecha_emision=ahora)
        if coupon.status != 'disponible' or coupon.fecha_expiracion <= ahora:
            raise CommandError('El cupón de demostración no quedó disponible y vigente.')


def validate_showcase():
    differences = puntos.verificar_saldos()
    duplicates = models.RegistroActividad.objects.filter(es_valida=True, tipo='visita').values('usuario', 'negocio', 'fecha_negocio').annotate(n=Count('id')).filter(n__gt=1).exists()
    wrong_canjes = models.Canje.objects.exclude(cupon__status='canjeado').filter(anulado=False).exists()
    wrong_lots = models.LotePuntos.objects.filter(cantidad_disponible__gt=F('cantidad_otorgada')).exists()
    wrong_memberships = models.UsuarioNegocio.objects.exclude(sucursal__isnull=True).exclude(sucursal__negocio=F('negocio')).exists()
    wrong_ledger = any((models.MovimientoPuntos.objects.filter(usuario_id=saldo.usuario_id, negocio_id=saldo.negocio_id).aggregate(total=Sum('cantidad'))['total'] or 0) != saldo.saldo_actual for saldo in models.SaldoPuntos.objects.all())
    wrong_scope = models.Negocio.objects.exclude(slug__startswith=SHOWCASE).exists()
    ahora = timezone.now()
    aurora = models.Negocio.objects.filter(slug=SHOWCASE + '-aurora').first()
    impulso = models.Negocio.objects.filter(slug=SHOWCASE + '-impulso').first()
    norte = models.Negocio.objects.filter(slug=SHOWCASE + '-norte').first()
    user = models.Usuario.objects.filter(correo='user@benefy.com').first()
    missing_alliance = True
    if aurora is not None and impulso is not None:
        alianza = models.Alianza.objects.filter(
            status='activa', fecha_inicio__lte=ahora, fecha_fin__gte=ahora,
        ).filter(
            Q(negocio1=aurora, negocio2=impulso) | Q(negocio1=impulso, negocio2=aurora),
        ).first()
        missing_alliance = alianza is None or not (
            models.Recompensa.objects.filter(alianza=alianza, negocio=aurora).exists()
            and models.Recompensa.objects.filter(alianza=alianza, negocio=impulso).exists()
        )
    missing_pending = norte is None or aurora is None or not models.Alianza.objects.filter(
        status='pendiente', negocio1=aurora, negocio2=norte,
    ).exists()
    wrong_card = True
    missing_coupon = True
    missing_notifications = True
    if user is not None and aurora is not None:
        dinamica = models.Dinamica.objects.filter(
            negocio=aurora, tipo='sellos', status=True,
        ).order_by('-fecha_registro', '-pk').first()
        wrong_card = dinamica is None or not models.CicloTarjeta.objects.filter(
            usuario=user, dinamica=dinamica, estado='en_curso', sellos_actuales=F('meta') - 1,
        ).exists()
        missing_coupon = not models.CuponUsuario.objects.filter(
            usuario=user, status='disponible', fecha_expiracion__gt=ahora,
        ).exists()
        missing_notifications = not models.Notificacion.objects.filter(
            usuario=user, tipo__in=('visita', 'cupon'),
        ).exists()
    single_branch = models.Sucursal.objects.filter(status=True).values('negocio').annotate(
        n=Count('id')).filter(n=1).values_list('negocio', flat=True)
    wrong_branch = models.Canje.objects.filter(
        negocio_id__in=single_branch, sucursal__isnull=True,
    ).exists()
    if (differences or duplicates or wrong_canjes or wrong_lots or wrong_memberships or wrong_ledger or wrong_scope
            or missing_alliance or missing_pending or wrong_card or missing_coupon or missing_notifications
            or wrong_branch):
        failed = [name for name, value in (
            ('saldos', bool(differences)), ('visitas_duplicadas', duplicates),
            ('canjes', wrong_canjes), ('lotes', wrong_lots), ('membresias', wrong_memberships),
            ('ledger', wrong_ledger), ('alcance', wrong_scope), ('alianza_activa', missing_alliance),
            ('solicitud_pendiente', missing_pending), ('tarjeta_meta_menos_uno', wrong_card),
            ('cupon_disponible', missing_coupon), ('notificaciones', missing_notifications),
            ('sucursal_canje', wrong_branch),
        ) if value]
        raise CommandError('El dataset no superó la validación de saldos, visitas, canjes, alianzas o referencias: '
                           + ', '.join(failed) + '.')
    for business in models.Negocio.objects.filter(slug__startswith=SHOWCASE):
        if planes.resumen_plan(business).get('excedentes'):
            raise CommandError('Un negocio supera los límites de su plan.')
    return {model.__name__: model.objects.count() for model in (models.Usuario, models.Negocio, models.Sucursal,
        models.UsuarioNegocio, models.Dinamica, models.Recompensa, models.RegistroActividad, models.CuponUsuario,
        models.Canje, models.SaldoPuntos, models.LotePuntos, models.MovimientoPuntos, models.CicloTarjeta,
        models.Alianza, models.EventoAlianza, models.Notificacion)}
