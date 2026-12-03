import { test, expect } from '@playwright/test';
import { installVisualFixture } from './visual-fixture.mjs';

const profile = {
  id: 1,
  nombre: 'Ana',
  apellido: 'Martínez',
  correo: 'ana@example.invalid',
  rol: 'consumidor',
  is_active: true,
};
const business = {
  id: 1,
  nombre: 'Café Nómada',
  slug: 'cafe-nomada',
  status: true,
  categoria: 1,
  zona_horaria: 'America/Tijuana',
  logo_url: null,
  plan: { id: 1, codigo: 'free', nombre: 'Free', descripcion: 'Plan free', orden: 1, status: true },
};
const context = {
  usuario: profile,
  puede_portal: true,
  es_admin_sistema: false,
  negocios: [business],
  sucursales: [{ id: 11, nombre: 'Centro', negocio: 1, status: true }],
  membresias: [{ id: 1, negocio: business, rol_comercio: 'dueno', status: true, sucursal: null }],
};
const plan = {
  negocio: 1,
  plan: business.plan,
  suscripcion: null,
  limites: Object.fromEntries([
    'sucursales', 'programas_puntos', 'tarjetas_sellos', 'recompensas', 'supervisores',
    'empleados', 'alianzas_activas', 'alianzas_con_free', 'alianzas_con_premium',
  ].map((key) => [key, { limite: 10, uso: 0, disponible: 10, excedido: false }])),
  caracteristicas: {},
  caracteristicas_implementadas: [],
  excedentes: [],
};
const metrics = {
  desde: '2026-11-01',
  hasta: '2026-11-17',
  alcance: 'negocio',
  sucursales: [11],
  visitas_validas: 100,
  visitas_por_dia: [],
  clientes_unicos: 10,
  clientes_recurrentes: 4,
  puntos_otorgados: 50,
  puntos_consumidos: 20,
  cupones_emitidos: 5,
  cupones_canjeados: 2,
  tarjetas_completadas: 1,
  top_recompensas: [],
  periodo_anterior: {
    desde: '2026-10-01',
    hasta: '2026-10-31',
    visitas_validas: 80,
    clientes_unicos: 8,
    clientes_recurrentes: 3,
    puntos_otorgados: 40,
    puntos_consumidos: 15,
    cupones_emitidos: 4,
    cupones_canjeados: 1,
    tarjetas_completadas: 0,
  },
};
const onboardingComplete = {
  completadas: 5,
  total: 5,
  disponibles: 5,
  porcentaje: 100,
  tareas: [
    { clave: 'informacion', completada: true, disponible: true },
    { clave: 'sucursal', completada: true, disponible: true },
    { clave: 'programa', completada: true, disponible: true },
    { clave: 'recompensa', completada: true, disponible: true },
    { clave: 'visita', completada: true, disponible: true },
  ],
};

async function asSignedOut(page) {
  await page.addInitScript(() => sessionStorage.setItem('benefy-test-signed-out', '1'));
}

async function mockPortal(page) {
  await page.route('**/api/v1/autenticacion/perfil/', (route) => route.fulfill({ json: profile }));
  await page.route('**/api/v1/mi/contexto/', (route) => route.fulfill({ json: context }));
  await page.route('**/api/v1/negocios/1/plan/', (route) => route.fulfill({ json: plan }));
  await page.route('**/api/v1/negocios/1/metricas/**', (route) => route.fulfill({ json: metrics }));
  await page.route('**/api/v1/negocios/1/actividad/**', (route) => route.fulfill({ json: { count: 0, results: [] } }));
  await page.route('**/api/v1/negocios/1/alianzas/**', (route) => route.fulfill({ json: [] }));
  await page.route('**/api/v1/negocios/1/primeros-pasos/', (route) => route.fulfill({ json: onboardingComplete }));
  await page.route('**/api/v1/negocio/detalle/1/', (route) => route.fulfill({
    json: {
      ...business,
      descripcion: null,
      direccion: 'Centro',
      telefono: null,
      correo: 'ana@example.invalid',
      banner_url: null,
      qr_uuid: 'business-qr',
    },
  }));
}

async function mockCategories(page) {
  await page.route('**/api/v1/categorias-negocio/publicas/', (route) => route.fulfill({
    json: [
      { id: 1, nombre: 'Cafetería' },
      { id: 2, nombre: 'Restaurante' },
      { id: 3, nombre: 'Panadería' },
      { id: 4, nombre: 'Barbería' },
    ],
  }));
}

async function fillAccount(page) {
  await page.locator('#register-name').fill('Ana Martínez');
  await page.locator('#register-email').fill('ana@example.invalid');
  await page.locator('#register-password').fill('frase-segura-2026');
  await page.locator('#register-terms').check();
}

test('login: el error de credenciales se traduce y la contraseña se puede mostrar', async ({ page }) => {
  await asSignedOut(page);
  await page.route('**/__test-auth/login', (route) => route.fulfill({
    json: { data: { session: null }, error: { message: 'Invalid login credentials' } },
  }));
  await page.goto('/login');
  await page.locator('#login-user').fill('ana@example.invalid');
  await page.locator('#login-pass').fill('incorrecta');
  await page.getByRole('button', { name: 'Iniciar sesión' }).click();

  await expect(page.getByRole('alert')).toContainText('El correo o la contraseña no coinciden');
  await expect(page.locator('body')).not.toContainText('Invalid login credentials');
  await page.getByRole('button', { name: 'Mostrar contraseña' }).click();
  await expect(page.locator('#login-pass')).toHaveAttribute('type', 'text');
  await expect(page.getByRole('button', { name: 'Ocultar contraseña' })).toHaveAttribute('aria-pressed', 'true');
});

test('registro: valida por paso, conserva los datos al volver y llama a signUp una sola vez', async ({ page }) => {
  await asSignedOut(page);
  await mockCategories(page);
  let signupCalls = 0;
  let signupBody: any = null;
  await page.route('**/__test-auth/signup', async (route) => {
    signupCalls += 1;
    signupBody = route.request().postDataJSON();
    await route.fulfill({
      json: { data: { user: { id: 'pending', identities: [{}] }, session: null }, error: null },
    });
  });

  await page.goto('/registro');
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByText('Ingresa tu nombre completo.')).toBeVisible();
  expect(signupCalls).toBe(0);

  await fillAccount(page);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByRole('heading', { name: 'Cuéntanos sobre tu negocio' })).toBeVisible();
  await page.getByRole('button', { name: 'Atrás' }).click();
  await expect(page.locator('#register-name')).toHaveValue('Ana Martínez');
  await expect(page.locator('#register-email')).toHaveValue('ana@example.invalid');
  await expect(page.locator('#register-password')).toHaveValue('frase-segura-2026');

  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.locator('#register-business').fill('Café Nómada');
  await page.getByRole('radio', { name: 'Cafetería' }).check();
  await page.getByRole('button', { name: 'Crear cuenta' }).click();
  await expect(page.getByRole('heading', { name: 'Verifica tu correo' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Reenviar en 1:00/ })).toBeDisabled();
  expect(signupCalls).toBe(1);
  expect(signupBody.options.data.benefy_tipo_registro).toBe('comercial');
  expect(signupBody.options.data.benefy_categoria_negocio_id).toBe(1);
  expect(signupBody.options.data.benefy_nombre_negocio).toBe('Café Nómada');
});

test('registro: bloquea envíos duplicados mientras crea la cuenta', async ({ page }) => {
  await asSignedOut(page);
  await mockCategories(page);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let calls = 0;
  await page.route('**/__test-auth/signup', async (route) => {
    calls += 1;
    await gate;
    await route.fulfill({
      json: { data: { user: { id: 'pending', identities: [{}] }, session: null }, error: null },
    });
  });

  await page.goto('/registro');
  await fillAccount(page);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.locator('#register-business').fill('Café Nómada');
  await page.getByRole('radio', { name: 'Cafetería' }).check();
  await page.getByRole('button', { name: 'Crear cuenta' }).click();
  await expect(page.getByRole('button', { name: 'Creando cuenta…' })).toBeDisabled();
  await page.evaluate(() => {
    document.querySelector<HTMLButtonElement>('.auth-form button[type="submit"]')?.click();
  });
  expect(calls).toBe(1);
  release();
  await expect(page.getByRole('heading', { name: 'Verifica tu correo' })).toBeVisible();
});

test('registro: un correo existente no simula el envío de un código', async ({ page }) => {
  await asSignedOut(page);
  await mockCategories(page);
  await page.route('**/__test-auth/signup', (route) => route.fulfill({
    json: {
      data: {
        user: {
          id: 'existing',
          email: 'ana@example.invalid',
          email_confirmed_at: '2026-01-01T00:00:00Z',
          identities: [],
        },
        session: null,
      },
      error: null,
    },
  }));

  await page.goto('/registro');
  await fillAccount(page);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.locator('#register-business').fill('Café Nómada');
  await page.getByRole('radio', { name: 'Cafetería' }).check();
  await page.getByRole('button', { name: 'Crear cuenta' }).click();

  await expect(page.getByRole('heading', { name: 'Este correo ya tiene una cuenta' })).toBeVisible();
  await expect(page.getByText(/ya está registrado/i)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Iniciar sesión', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Recuperar contraseña' })).toBeVisible();
  await expect(page.locator('#register-code')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Verifica tu correo' })).toHaveCount(0);
});

test('registro: código inválido y verificación OTP exitosa', async ({ page }) => {
  await asSignedOut(page);
  await mockCategories(page);
  await mockPortal(page);
  let verificationSucceeds = false;
  await page.route('**/__test-auth/signup', (route) => route.fulfill({
    json: { data: { user: { id: 'pending', identities: [{}] }, session: null }, error: null },
  }));
  await page.route('**/__test-auth/verify-otp', (route) => {
    if (!verificationSucceeds) {
      return route.fulfill({
        json: { data: {}, error: { message: 'Invalid token' } },
      });
    }
    return route.fulfill({
      json: {
        data: {
          session: {
            access_token: 'fixture',
            user: {
              id: 'new-owner',
              email: 'ana@example.invalid',
              email_confirmed_at: '2026-11-17T12:00:00Z',
            },
          },
        },
        error: null,
      },
    });
  });

  await page.goto('/registro');
  await fillAccount(page);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.locator('#register-business').fill('Café Nómada');
  await page.getByRole('radio', { name: 'Cafetería' }).check();
  await page.getByRole('button', { name: 'Crear cuenta' }).click();
  await expect(page.getByRole('heading', { name: 'Verifica tu correo' })).toBeVisible();

  await page.locator('#register-code').fill('000000');
  await page.getByRole('button', { name: 'Confirmar correo' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'El código no es válido' })).toBeVisible();
  await expect(page.locator('#register-code')).toBeFocused();

  verificationSucceeds = true;
  await page.locator('#register-code').fill('123456');
  await page.getByRole('button', { name: 'Confirmar correo' }).click();
  await expect(page).toHaveURL(/\/portal\/negocio\/1/);
  await expect(page.getByRole('heading', { name: 'Café Nómada' })).toBeVisible();
});

test('registro por invitación: no pide negocio y conserva el tipo de registro', async ({ page }) => {
  await asSignedOut(page);
  let signupBody: any = null;
  await page.route('**/__test-auth/signup', (route) => {
    signupBody = route.request().postDataJSON();
    return route.fulfill({
      json: { data: { user: { id: 'pending', identities: [{}] }, session: null }, error: null },
    });
  });

  await page.goto('/registro?invitacion=invite-token');
  await expect(page.getByRole('heading', { name: 'Crea tu cuenta para unirte' })).toBeVisible();
  await expect(page.locator('#register-business')).toHaveCount(0);
  await fillAccount(page);
  await page.getByRole('button', { name: 'Crear cuenta' }).click();
  await expect(page.getByRole('heading', { name: 'Verifica tu correo' })).toBeVisible();
  expect(signupBody.options.data.benefy_tipo_registro).toBe('invitacion');
  expect(signupBody.options.data.benefy_nombre_negocio).toBeUndefined();
  expect(signupBody.options.data.benefy_categoria_negocio_id).toBeUndefined();
});

test('confirmación por enlace: continúa al portal sin pedir otro login', async ({ page }) => {
  await page.goto('/login?confirmado=1');
  await expect(page.getByRole('heading', { name: 'Correo confirmado' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Continuar al portal' })).toBeVisible();
  await expect(page.locator('#login-user')).toHaveCount(0);
});

test('recuperación: confirma el envío y limita el reenvío', async ({ page }) => {
  await asSignedOut(page);
  await page.route('**/__test-auth/reset-password', (route) => route.fulfill({ json: { data: {}, error: null } }));
  await page.goto('/recuperar');
  await page.locator('#recovery-email').fill('ana@example.invalid');
  await page.getByRole('button', { name: 'Enviar enlace de recuperación' }).click();
  await expect(page.getByRole('heading', { name: 'Revisa tu correo' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Reenviar en 1:00/ })).toBeDisabled();
});

test('restablecimiento: un enlace sin sesión no permite enviar el formulario', async ({ page }) => {
  await asSignedOut(page);
  await page.goto('/actualizar-password');
  await expect(page.getByRole('heading', { name: 'Este enlace ya no es válido' })).toBeVisible({ timeout: 6000 });
  await expect(page.locator('#new-password')).toHaveCount(0);
});

test('restablecimiento: cierra la sesión local y confirma el cambio', async ({ page }) => {
  await mockPortal(page);
  await page.route('**/__test-auth/update-user', (route) => route.fulfill({ json: { data: { user: {} }, error: null } }));
  await page.goto('/actualizar-password');
  await page.locator('#new-password').fill('nueva-frase-2026');
  await page.locator('#confirm-password').fill('nueva-frase-2026');
  await page.getByRole('button', { name: 'Guardar contraseña' }).click();
  await expect(page.getByRole('heading', { name: 'Contraseña actualizada' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Iniciar sesión', exact: true })).toBeVisible();
  await expect(page.locator('#new-password')).toHaveCount(0);
});

test('invitación: muestra el contexto y activa el acceso al aceptar', async ({ page }) => {
  await mockPortal(page);
  await page.route('**/api/v1/invitaciones/invite-token/', (route) => route.fulfill({
    json: {
      token: 'invite-token',
      correo: 'owner@example.invalid',
      rol_comercio: 'empleado',
      sucursal: { id: 11, nombre: 'Centro' },
      negocio: { id: 1, nombre: 'Café Nómada' },
      estado: 'pendiente',
      creada_por_correo: 'dueno@example.invalid',
      motivo: 'Turno de tarde',
      fecha_creacion: '2026-11-15T12:00:00Z',
      fecha_expiracion: '2026-12-15T12:00:00Z',
      fecha_respuesta: null,
    },
  }));
  await page.route('**/api/v1/invitaciones/invite-token/aceptar/', (route) => route.fulfill({
    json: { aceptada: true, membresia_id: 2, negocio_id: 1 },
  }));
  await page.goto('/invitacion/invite-token');
  await expect(page.getByRole('heading', { name: 'Únete a Café Nómada' })).toBeVisible();
  await expect(page.getByText('Empleado')).toBeVisible();
  await expect(page.getByText('Centro')).toBeVisible();
  await page.getByRole('button', { name: 'Aceptar invitación' }).click();
  await expect(page).toHaveURL(/\/portal\/negocio\/1/);
});

test('invitación: un correo distinto ofrece cambiar de cuenta', async ({ page }) => {
  await mockPortal(page);
  await page.route('**/api/v1/invitaciones/invite-token/', (route) => route.fulfill({
    status: 403,
    json: { codigo: 'correo_no_coincide', detalle: 'La invitación pertenece a otro correo.' },
  }));
  await page.goto('/invitacion/invite-token');
  await expect(page.getByRole('heading', { name: 'Esta invitación es para otro correo' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Usar otra cuenta' })).toBeVisible();
});

const onboardingIncomplete = {
  completadas: 2,
  total: 5,
  disponibles: 5,
  porcentaje: 40,
  tareas: [
    { clave: 'informacion', completada: true, disponible: true },
    { clave: 'sucursal', completada: true, disponible: true },
    { clave: 'programa', completada: false, disponible: true },
    { clave: 'recompensa', completada: false, disponible: true },
    { clave: 'visita', completada: false, disponible: true },
  ],
};

test('onboarding: el propietario ve progreso real, puede ocultarlo y recuperarlo', async ({ page }) => {
  await installVisualFixture(page, { onboarding: onboardingIncomplete });
  await page.goto('/portal/negocio/1');
  await expect(page.getByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toBeVisible();
  await expect(page.getByRole('progressbar', { name: 'Progreso de primeros pasos' })).toHaveAttribute('aria-valuenow', '40');
  await expect(page.getByText('2 de 5', { exact: true })).toBeVisible();
  await expect(page.getByText('Configura tu programa de fidelización')).toBeVisible();

  await page.getByRole('button', { name: 'Ocultar primeros pasos' }).click();
  await expect(page.getByRole('button', { name: /Primeros pasos/ })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button', { name: /Primeros pasos/ })).toBeVisible();
  await page.getByRole('button', { name: /Primeros pasos/ }).click();
  await expect(page.getByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toBeVisible();
});

test('onboarding: no aparece a empleados ni cuando está completo', async ({ page }) => {
  await installVisualFixture(page, { role: 'empleado', onboarding: onboardingIncomplete });
  await page.goto('/portal/negocio/1');
  await expect(page.getByRole('heading', { name: 'Inicio' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toHaveCount(0);

  await installVisualFixture(page, { onboarding: onboardingComplete });
  await page.goto('/portal/negocio/1');
  await expect(page.getByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toHaveCount(0);
});

test('onboarding: un fallo de la API no bloquea el portal', async ({ page }) => {
  await installVisualFixture(page, { onboarding: onboardingIncomplete });
  await page.route('**/api/v1/negocios/1/primeros-pasos/', (route) => route.fulfill({
    status: 500,
    json: { detalle: 'Fallo controlado' },
  }));
  await page.goto('/portal/negocio/1');
  await expect(page.getByText('No pudimos cargar tu guía de inicio.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Métricas clave de rendimiento' })).toBeVisible();
});

test('onboarding: el CTA de QR abre el QR real de la sucursal', async ({ page }) => {
  await installVisualFixture(page, { onboarding: onboardingIncomplete });
  await page.goto('/portal/negocio/1');
  await page.getByRole('button', { name: 'Ver QR' }).click();
  await expect(page.getByRole('dialog', { name: 'QR de Centro' })).toBeVisible();
  await expect(page.getByText('3f2c1e9a-8b7d-4c6a-9e5f-1a2b3c4d5e6f')).toBeVisible();
});

for (const [path, name] of [
  ['/login', 'login'],
  ['/registro', 'registro'],
  ['/recuperar', 'recuperar'],
] as const) {
  test(`responsive: ${name} no genera desbordamiento horizontal en móvil`, async ({ page }) => {
    await asSignedOut(page);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(path);
    const overflows = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    expect(overflows).toBe(false);
  });
}
