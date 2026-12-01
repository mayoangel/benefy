import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';

import type { NegocioDetalle } from '../../lib/types';
import { api } from '../../lib/api';
import BusinessSettingsPage from './BusinessSettingsPage';

const mocks = vi.hoisted(() => ({
  getBusinessDetail: vi.fn(),
  updateBusiness: vi.fn(),
  uploadBusinessImage: vi.fn(),
  refreshContext: vi.fn(),
}));

vi.mock('../../auth/AuthProvider', () => ({
  useAuth: () => ({ context: null, refreshContext: mocks.refreshContext }),
}));
vi.mock('../../lib/portal', () => ({
  membresiaDelNegocio: () => ({ rol_comercio: 'dueno' }),
  nombreRol: () => 'Propietario',
}));
vi.mock('../../lib/api', () => ({
  api: {
    getBusinessDetail: mocks.getBusinessDetail,
    updateBusiness: mocks.updateBusiness,
    uploadBusinessImage: mocks.uploadBusinessImage,
  },
}));
vi.mock('../hooks/usePlan', () => ({
  usePlan: () => ({ plan: null, reload: vi.fn() }),
}));
vi.mock('../components/BranchQRDialog', () => ({ default: () => null }));
vi.mock('../components/PlanPanel', () => ({ default: () => null }));

const negocio: NegocioDetalle = {
  id: 1,
  nombre: 'Cafetería demo',
  descripcion: 'Café local',
  direccion: 'Centro',
  telefono: null,
  correo: 'cafe@example.com',
  logo_url: null,
  banner_url: null,
  slug: 'cafeteria-demo',
  zona_horaria: 'America/Tijuana',
  qr_uuid: 'qr-demo',
  status: true,
  categoria: 1,
};
const logoUrl = 'https://storage.example/business-assets/1/logo.png';

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/portal/negocio/1/configuracion']}>
      <Routes>
        <Route
          path="/portal/negocio/:negocioId/configuracion"
          element={<BusinessSettingsPage />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getBusinessDetail.mockResolvedValue(negocio);
  mocks.updateBusiness.mockResolvedValue({
    ...negocio,
    logo_url: logoUrl,
  });
  mocks.uploadBusinessImage.mockResolvedValue(logoUrl);
  mocks.refreshContext.mockResolvedValue(undefined);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test('sube el archivo seleccionado y guarda la URL pública del logo', async () => {
  vi.stubGlobal('URL', {
    createObjectURL: vi.fn(() => 'blob:logo-preview'),
    revokeObjectURL: vi.fn(),
  });
  renderPage();
  await screen.findByDisplayValue('Cafetería demo');

  expect(screen.queryByLabelText('URL del logo')).toBeNull();
  expect(screen.queryByLabelText('URL del banner')).toBeNull();

  const file = new File(
    [new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])],
    'logo.png',
    { type: 'image/png' },
  );
  fireEvent.change(screen.getByLabelText('Subir logo'), {
    target: { files: [file] },
  });

  expect(await screen.findByAltText('Vista previa del logo')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Guardar cambios' }));

  await waitFor(() => expect(api.updateBusiness).toHaveBeenCalledTimes(1));
  expect(api.uploadBusinessImage).toHaveBeenCalledExactlyOnceWith(1, 'logo', file);
  const body = vi.mocked(api.updateBusiness).mock.calls[0][1];
  expect(body).toMatchObject({ logo_url: logoUrl });
  expect(body).not.toHaveProperty('banner_url');
  const status = await screen.findByRole('status');
  expect(status.textContent).toContain('Los datos del negocio se guardaron.');
});
