import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';

import type { MetricasPortal, NegocioDetalle } from '../../lib/types';
import { api } from '../../lib/api';
import BusinessOverviewPage from './BusinessOverviewPage';

vi.mock('../../auth/AuthProvider', () => ({
  useAuth: () => ({ context: { membresias: [], sucursales: [] } }),
}));
vi.mock('../../lib/portal', () => ({
  membresiaDelNegocio: () => ({
    id: 1,
    negocio: {
      id: 1,
      nombre: 'Cafetería demo',
      logo_url: 'https://storage.example/business-assets/1/logo.png',
    },
    rol_comercio: 'dueno',
    sucursal: null,
  }),
  nombreRol: () => 'Dueño',
}));
vi.mock('../../lib/api', () => ({
  api: {
    getMetrics: vi.fn(),
    getBusinessActivity: vi.fn(),
    getBusinessVisits: vi.fn(),
    getBusinessDetail: vi.fn(),
    getAlliances: vi.fn(),
    getOnboardingProgress: vi.fn().mockResolvedValue({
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
    }),
  },
}));
vi.mock('../components/BusinessCharts', () => ({
  TopRewardsChart: () => null,
  VisitsTrendChart: () => null,
}));
vi.mock('../components/PlanPanel', () => ({ default: () => null }));
vi.mock('../hooks/usePlan', () => ({ usePlan: () => ({ plan: null, reload: vi.fn() }) }));

const metricas: MetricasPortal = {
  desde: '2026-03-01',
  hasta: '2026-03-30',
  alcance: 'negocio',
  sucursales: [],
  visitas_validas: 10,
  visitas_por_dia: [],
  clientes_unicos: 5,
  clientes_recurrentes: 2,
  puntos_otorgados: 12,
  puntos_consumidos: 3,
  cupones_emitidos: 4,
  cupones_canjeados: 1,
  tarjetas_completadas: 0,
  top_recompensas: [],
  periodo_anterior: {
    desde: '2026-01-30',
    hasta: '2026-02-28',
    visitas_validas: 8,
    clientes_unicos: 4,
    clientes_recurrentes: 1,
    puntos_otorgados: 9,
    puntos_consumidos: 2,
    cupones_emitidos: 3,
    cupones_canjeados: 1,
    tarjetas_completadas: 0,
  },
};

const negocioDetalle: NegocioDetalle = {
  id: 1,
  nombre: 'Cafetería demo',
  descripcion: null,
  direccion: 'Centro',
  telefono: null,
  correo: 'demo@example.com',
  logo_url: 'https://storage.example/business-assets/1/logo.png',
  banner_url: 'https://storage.example/business-assets/1/banner.webp',
  slug: 'cafeteria-demo',
  zona_horaria: 'America/Tijuana',
  qr_uuid: 'demo-qr',
  status: true,
  categoria: 1,
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/portal/negocio/1']}>
      <Routes>
        <Route path="/portal/negocio/:negocioId" element={<BusinessOverviewPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getMetrics).mockImplementation(async (_id, params) => ({
    ...metricas,
    desde: params?.desde ?? metricas.desde,
    hasta: params?.hasta ?? metricas.hasta,
  }));
  vi.mocked(api.getBusinessVisits).mockResolvedValue({
    count: 0,
    next: null,
    previous: null,
    results: [],
  });
  vi.mocked(api.getBusinessActivity).mockResolvedValue({
    count: 0,
    results: [],
  });
  vi.mocked(api.getBusinessDetail).mockResolvedValue(negocioDetalle);
  vi.mocked(api.getAlliances).mockResolvedValue([]);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test('muestra el logo y el banner del negocio en la tarjeta de información', async () => {
  renderPage();

  const banner = await screen.findByAltText('Banner de Cafetería demo');
  const logo = await screen.findByAltText('Logo de Cafetería demo');

  expect(banner.getAttribute('src')).toBe(negocioDetalle.banner_url);
  expect(logo.getAttribute('src')).toBe(negocioDetalle.logo_url);
});

test('el preset de 7 días consulta el rango inclusivo basado en la fecha del negocio', async () => {
  renderPage();
  await screen.findByRole('heading', { name: 'Métricas clave de rendimiento' });

  fireEvent.click(screen.getByRole('button', { name: 'Últimos 7 días' }));

  await waitFor(() => {
    expect(api.getMetrics).toHaveBeenLastCalledWith(1, {
      sucursal: undefined,
      desde: '2026-03-24',
      hasta: '2026-03-30',
    });
  });
  expect(screen.getByRole('button', { name: 'Últimos 7 días' }).getAttribute('aria-pressed')).toBe('true');
});

test('destaca las métricas clave sin repetir el rango de fechas', async () => {
  renderPage();

  expect(await screen.findByRole('heading', {
    level: 2,
    name: 'Métricas clave de rendimiento',
  })).toBeTruthy();
  expect(screen.queryByText('Actividad del 2026-03-01 al 2026-03-30.')).toBeNull();
});

test('editar el rango personalizado aplica el inicio indicado y conserva el fin actual', async () => {
  renderPage();
  await screen.findByRole('heading', { name: 'Métricas clave de rendimiento' });

  fireEvent.change(screen.getByLabelText('Desde'), { target: { value: '2026-03-10' } });

  await waitFor(() => {
    expect(api.getMetrics).toHaveBeenLastCalledWith(1, {
      sucursal: undefined,
      desde: '2026-03-10',
      hasta: '2026-03-30',
    });
  });
  expect(screen.getByRole('button', { name: 'Últimos 30 días' }).getAttribute('aria-pressed')).toBe('false');
});

test('exporta el resumen del periodo visible en CSV', async () => {
  const crearUrl = vi.fn(() => 'blob:reporte');
  const revocarUrl = vi.fn();
  vi.stubGlobal('URL', { createObjectURL: crearUrl, revokeObjectURL: revocarUrl });
  let nombreArchivo = '';
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    nombreArchivo = this.download;
  });

  renderPage();
  await screen.findByRole('heading', { name: 'Métricas clave de rendimiento' });
  fireEvent.click(screen.getByRole('button', { name: 'Exportar CSV' }));

  expect(crearUrl).toHaveBeenCalledOnce();
  expect(nombreArchivo).toBe('metricas-negocio-1-2026-03-01-2026-03-30.csv');
  await new Promise((resolve) => window.setTimeout(resolve, 5));
  expect(revocarUrl).toHaveBeenCalledWith('blob:reporte');
});

test('muestra la actividad como acciones legibles y oculta correos de prueba', async () => {
  vi.mocked(api.getBusinessActivity).mockResolvedValue({
    count: 1,
    results: [{
      id: 'canje-1',
      tipo: 'canje',
      usuario: 42,
      usuario_nombre: 'Cliente Demo',
      usuario_correo: 'dashboard-demo@example.invalid',
      sucursal_nombre: 'Centro',
      fecha: new Date().toISOString(),
      estado: 'canjeado',
      titulo_beneficio: 'Café 2x1',
      cantidad: null,
      movimiento_tipo: null,
      monto_transaccion: null,
    }],
  });

  renderPage();

  expect(await screen.findByText('Canjeó Café 2x1')).toBeTruthy();
  expect(screen.getByText('Cliente Demo')).toBeTruthy();
  expect(screen.getByText('Centro')).toBeTruthy();
  expect(screen.getByText('Canjeado')).toBeTruthy();
  expect(screen.queryByText(/@example\.invalid/)).toBeNull();
});

test('ofrece accesos de configuración cuando cupones y puntos están en cero', async () => {
  vi.mocked(api.getMetrics).mockResolvedValue({
    ...metricas,
    cupones_emitidos: 0,
    cupones_canjeados: 0,
    puntos_otorgados: 0,
    puntos_consumidos: 0,
  });

  renderPage();

  expect(await screen.findByRole('link', { name: 'Administrar recompensas' })).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Revisar programa de puntos' })).toBeTruthy();
});
