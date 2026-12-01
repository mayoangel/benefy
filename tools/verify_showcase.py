"""Validación real de Auth/API. Nunca imprime contraseñas, sesiones ni claves."""
import argparse
import json
from pathlib import Path
import sys
import traceback
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dev

API = 'http://127.0.0.1:5173'
ACCOUNTS = {
    'admin': 'admin@benefy.com',
    'business': 'business@benefy.com',
    'business-aurora': 'aurora@benefy.com',
    'business-impulso': 'impulso@benefy.com',
    'business-verde': 'verde@benefy.com',
    'user': 'user@benefy.com',
    'supervisor': 'supervisor@benefy.com',
    'employee': 'employee@benefy.com',
}
OWNERS = {
    'business': ('Barbería Norte', 'free'),
    'business-aurora': ('Café Aurora', 'premium'),
    'business-impulso': ('Impulso Fitness', 'premium'),
    'business-verde': ('Casa Verde', 'free'),
}
SINGLE_BRANCH = {'Barbería Norte', 'Casa Verde'}


def request(url, headers, data=None, method=None):
    req = Request(url, data=json.dumps(data).encode() if data is not None else None,
                  headers={**headers, 'Content-Type': 'application/json'}, method=method)
    try:
        with urlopen(req, timeout=30) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except HTTPError as error:
        try:
            body = json.loads(error.read())
        except ValueError:
            body = {}
        return error.code, body


def verify(exercise=False):
    values = dev.read_env(dev.CONFIG)
    if values['SUPABASE_URL'].rstrip('/') != 'https://rmwwrgahhuztylqkduya.supabase.co':
        raise RuntimeError('Destino de validación fuera del proyecto autorizado.')
    passwords = json.loads(values['BENEFY_SHOWCASE_PASSWORDS'])
    auth = values['SUPABASE_URL'].rstrip('/') + '/auth/v1/'
    public = {'apikey': values['SUPABASE_PUBLISHABLE_KEY']}
    results = {}
    sessions = {}
    owners = {}
    try:
        for name, email in ACCOUNTS.items():
            password = passwords.get(name, passwords.get('customers'))
            assert isinstance(password, str) and password
            status, session = request(auth + 'token?grant_type=password', public,
                                      {'email': email, 'password': password})
            assert status == 200 and session['user']['email_confirmed_at']
            sessions[name] = session
            headers = {'Authorization': 'Bearer ' + session['access_token']}
            status, context = request(API + '/api/v1/mi/contexto/', headers)
            assert status == 200
            if name == 'admin':
                assert context['es_admin_sistema']
                status, businesses = request(API + '/api/v1/negocios/listar/', headers)
                assert status == 200 and len(businesses) == 4
            elif name in OWNERS:
                expected_name, expected_plan = OWNERS[name]
                assert len(context['membresias']) == 1 and context['membresias'][0]['rol_comercio'] == 'dueno'
                assert len(context['negocios']) == 1 and context['negocios'][0]['nombre'] == expected_name
                business = context['negocios'][0]
                status, metrics = request(f'{API}/api/v1/negocios/{business["id"]}/metricas/?desde=2026-05-01', headers)
                assert status == 200 and metrics['visitas_validas'] > 100
                status, plan = request(f'{API}/api/v1/negocios/{business["id"]}/plan/', headers)
                assert status == 200 and plan['plan']['codigo'] == expected_plan and not plan['excedentes']
                owners[name] = {'context': context, 'headers': headers}
            elif name == 'user':
                assert not context['puede_portal'] and not context['membresias']
                status, wallet = request(API + '/api/v1/mi/billetera/', headers)
                assert status == 200 and len(wallet['saldos']) == 4 and wallet['tarjetas'] and wallet['cupones']
                assert any(card['sellos_actuales'] == card['meta'] - 1 for card in wallet['tarjetas'])
                status, history = request(API + '/api/v1/mi/historial/', headers)
                assert status == 200 and history['visitas'] and history['movimientos'] and history['canjes']
                single_branch = [item for item in history['canjes']
                                 if item.get('negocio_nombre') in SINGLE_BRANCH]
                assert single_branch and all(item['sucursal'] is not None for item in single_branch)
                status, inbox = request(API + '/api/v1/notificaciones/listar/', headers)
                assert status == 200 and inbox
                inbox_types = {item['tipo'] for item in inbox}
                assert 'visita' in inbox_types and 'cupon' in inbox_types
            else:
                role = 'empleado' if name == 'employee' else 'supervisor'
                assert len(context['membresias']) == 4 and all(m['rol_comercio'] == role for m in context['membresias'])
                business_id = context['negocios'][0]['id']
                status, _ = request(f'{API}/api/v1/negocios/{business_id}/clientes/', headers)
                assert status == 403
                status, metrics = request(f'{API}/api/v1/negocios/{business_id}/metricas/', headers)
                assert status == 200 and metrics['alcance'] == 'sucursal'
            results[name] = {'login': True, 'confirmed': True, 'permissions': True}

        aurora = owners['business-aurora']
        aurora_id = aurora['context']['negocios'][0]['id']
        status, activas = request(f'{API}/api/v1/alianzas/?negocio={aurora_id}&vista=activas', aurora['headers'])
        assert status == 200
        active = next((item for item in activas if {
            'Café Aurora', 'Impulso Fitness',
        } <= {item['negocio1']['nombre'], item['negocio2']['nombre']}), None)
        assert active is not None and active['status'] == 'activa' and active['vigente']
        status, detail = request(f'{API}/api/v1/alianzas/{active["id"]}/?negocio={aurora_id}', aurora['headers'])
        assert status == 200
        participants = {detail['negocio1']['id'], detail['negocio2']['id']}
        benefit_businesses = {benefit['negocio'] for benefit in detail['recompensas']}
        assert participants <= benefit_businesses
        status, enviadas = request(f'{API}/api/v1/alianzas/?negocio={aurora_id}&vista=enviadas', aurora['headers'])
        assert status == 200 and any(
            item['status'] == 'pendiente' and item['negocio2']['nombre'] == 'Barbería Norte'
            for item in enviadas
        )
        norte = owners['business']
        norte_id = norte['context']['negocios'][0]['id']
        status, recibidas = request(f'{API}/api/v1/alianzas/?negocio={norte_id}&vista=recibidas', norte['headers'])
        assert status == 200 and any(item['negocio1']['nombre'] == 'Café Aurora' for item in recibidas)

        if exercise:
            owner_headers = owners['business']['headers']
            user_headers = {'Authorization': 'Bearer ' + sessions['user']['access_token']}
            branch = owners['business']['context']['sucursales'][0]
            status, detail = request(f'{API}/api/v1/sucursal/detalle/{branch["id"]}/', owner_headers)
            assert status == 200
            payload = {'qr_uuid': detail['qr_uuid'], 'metodo_validacion': 'qr'}
            for _ in range(2):
                status, visit = request(API + '/api/v1/visitas/registrar/', user_headers, payload)
                assert status in (200, 201)
            assert visit['already_registered']
            business_id = branch['negocio']
            status, catalog = request(f'{API}/api/v1/negocios/{business_id}/catalogo/', user_headers)
            assert status == 200
            reward = next(r for r in catalog['recompensas'] if r['costo_desbloqueo'] == 30)
            key = str(uuid5(NAMESPACE_URL, 'benefy-showcase-live-check:' + str(business_id)))
            status, coupon = request(API + '/api/v1/cupones/adquirir/', user_headers,
                {'recompensa': reward['id'], 'clave_idempotencia': key})
            assert status in (200, 201)
            coupon = coupon.get('cupon', coupon)
            status, _ = request(f'{API}/api/v1/cupones/{coupon["uuid"]}/canjear/', user_headers, {})
            assert status in (200, 201, 409)
            status, history = request(API + '/api/v1/mi/historial/', user_headers)
            assert status == 200 and any(item['cupon'] == coupon['uuid'] for item in history['canjes'])
            results['operations'] = {'daily_visit_idempotency': True, 'reward_acquisition': True, 'redemption': True}
    finally:
        for name, session in sessions.items():
            headers = {**public, 'Authorization': 'Bearer ' + session['access_token']}
            status, _ = request(auth + 'logout?scope=local', headers, {}, 'POST')
            refresh_status, _ = request(auth + 'token?grant_type=refresh_token', public, {'refresh_token': session['refresh_token']})
            results.setdefault(name, {})['logout'] = status in (200, 204) and refresh_status >= 400
    assert all(result.get('logout') for name, result in results.items() if name in sessions)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--exercise', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.exercise)))
    except Exception as error:
        frame = traceback.extract_tb(error.__traceback__)[-1]
        print(json.dumps({'validation_error': type(error).__name__, 'line': frame.lineno,
                          'file': Path(frame.filename).name, 'sensitive_details_omitted': True}), file=sys.stderr)
        sys.exit(1)
