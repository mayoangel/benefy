import { test, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';

vi.mock('../../auth/AuthProvider', () => ({
  useAuth: () => ({
    session: null,
    context: { membresias: [], es_admin_sistema: false },
  }),
}));

vi.mock('../../lib/api', () => ({
  ApiError: class ApiError extends Error {
    codigo?: string;
    constructor(message: string, codigo?: string) {
      super(message);
      this.codigo = codigo;
    }
  },
  api: {
    getAlliance: vi.fn(),
    getBranches: vi.fn(),
    updateAllianceReward: vi.fn(),
    approveAllianceReward: vi.fn(),
    rejectAllianceReward: vi.fn(),
    revokeAllianceReward: vi.fn(),
    acceptAlliance: vi.fn(),
    rejectAlliance: vi.fn(),
    finalizeAlliance: vi.fn(),
    createAllianceReward: vi.fn(),
  },
}));

import { api } from '../../lib/api';
import AllianceDetail from './AllianceDetail';

const negocio1 = {
  id: 1,
  nombre: 'Barbería Norte',
  descripcion: 'Cortes',
  direccion: 'Centro',
  logo_url: null,
  categoria: 1,
  categoria_nombre: 'Barbería',
};
const negocio2 = {
  id: 2,
  nombre: 'Cine Central',
  descripcion: 'Cine',
  direccion: 'Río',
  logo_url: null,
  categoria: 2,
  categoria_nombre: 'Cine',
};

function beneficio(overrides: Record<string, unknown>) {
  return {
    id: 1,
    titulo: 'Beneficio',
    descripcion: 'Descripción',
    tipo: 'gratis' as const,
    descuento: null,
    costo_desbloqueo: 0,
    terminos_condiciones: 'Condiciones',
    status: true,
    negocio: 1,
    fecha_expiracion: null,
    vigencia_dias: 30,
    cantidad_disponible: null,
    modalidad_alianza: 'visita' as const,
    negocio_fuente: 2,
    frecuencia_obtencion: 'unica' as const,
    maximo_por_cliente: null,
    ambito_canje: 'todas' as const,
    sucursales_autorizadas: [],
    campana_inicio: null,
    campana_fin: null,
    aprobacion_fuente: 'no_requerida' as const,
    aprobado_por: null,
    fecha_aprobacion: null,
    ...overrides,
  };
}

const detalle = {
  id: 10,
  negocio1,
  negocio2,
  condicion_participacion: 'Beneficios cruzados.',
  status: 'activa' as const,
  vigente: true,
  fecha_inicio: '2026-12-01T00:00:00Z',
  fecha_fin: '2027-12-01T00:00:00Z',
  fecha_solicitud: '2026-11-01T00:00:00Z',
  fecha_respuesta: '2026-11-02T00:00:00Z',
  direccion: 'enviada' as const,
  numero_beneficios: 2,
  eventos: [],
  recompensas: [
    beneficio({ id: 1, titulo: '2x1 en cortes' }),
    beneficio({
      id: 2,
      titulo: 'Palomitas gratis',
      negocio: 2,
      negocio_fuente: 1,
      modalidad_alianza: 'puntos',
      costo_desbloqueo: 100,
      aprobacion_fuente: 'pendiente',
    }),
  ],
  creado_por_correo: 'barberia@example.com',
  respondido_por_correo: 'cine@example.com',
  puede_responder: false,
  puede_finalizar: true,
  puede_agregar_beneficio: true,
};

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
    this.setAttribute('open', '');
  });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.removeAttribute('open');
    this.dispatchEvent(new Event('close'));
  });
  vi.mocked(api.getBranches).mockResolvedValue([]);
  vi.mocked(api.getAlliance).mockResolvedValue(detalle);
});

afterEach(() => cleanup());

test('separa los beneficios que ofrecemos de los que recibimos', async () => {
  render(
    <AllianceDetail businessId={1} allianceId={10} onClose={() => {}} onChanged={() => {}} />,
  );

  expect(await screen.findByText('Beneficios que ofrecemos')).toBeTruthy();
  expect(screen.getByText('Beneficios que recibimos')).toBeTruthy();
  expect(screen.getByText('2x1 en cortes')).toBeTruthy();
  expect(screen.getByText('Palomitas gratis')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Aprobar' })).toBeTruthy();
  expect(screen.getByText('100 puntos de Barbería Norte.')).toBeTruthy();
});

test('un beneficio B aprobado solo permite editar textos', async () => {
  vi.mocked(api.getAlliance).mockResolvedValue({
    ...detalle,
    recompensas: [
      beneficio({
        id: 3,
        titulo: 'Palomitas aprobadas',
        modalidad_alianza: 'puntos',
        costo_desbloqueo: 100,
        aprobacion_fuente: 'aprobada',
      }),
    ],
  });

  render(
    <AllianceDetail businessId={1} allianceId={10} onClose={() => {}} onChanged={() => {}} />,
  );

  fireEvent.click(await screen.findByRole('button', { name: 'Editar' }));

  expect(await screen.findByText(/ya fueron aprobadas/)).toBeTruthy();
  expect(screen.queryByLabelText('Puntos de Cine Central que cuesta')).toBeNull();
  expect(screen.getByLabelText('Título del beneficio')).toBeTruthy();
});
