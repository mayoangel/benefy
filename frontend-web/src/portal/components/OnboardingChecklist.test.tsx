import React from 'react';
import { beforeEach, expect, test, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const authState = vi.hoisted(() => ({
  role: 'dueno' as 'dueno' | 'empleado' | 'supervisor',
}));

vi.mock('../../auth/AuthProvider', () => ({
  useAuth: () => ({
    session: { user: { id: 'owner' } },
    context: {
      es_admin_sistema: false,
      membresias: [{
        id: 1,
        negocio: { id: 1, nombre: 'Café Nómada', status: true },
        rol_comercio: authState.role,
        status: true,
        sucursal: authState.role === 'empleado' ? { id: 11 } : null,
      }],
      sucursales: [{
        id: 11,
        nombre: 'Centro',
        negocio: 1,
        status: true,
      }],
      negocios: [],
    },
  }),
}));

vi.mock('../../lib/api', () => ({
  api: {
    getOnboardingProgress: vi.fn(),
    getBranchDetail: vi.fn(),
  },
}));

import { api } from '../../lib/api';
import OnboardingChecklist from './OnboardingChecklist';

const incomplete = {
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

function renderChecklist() {
  return render(
    <MemoryRouter>
      <OnboardingChecklist businessId={1} businessName="Café Nómada" />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  cleanup();
  window.localStorage.clear();
  authState.role = 'dueno';
  vi.clearAllMocks();
  vi.mocked(api.getOnboardingProgress).mockResolvedValue(incomplete as never);
});

test('muestra progreso real y permite ocultar y recuperar la guía', async () => {
  const first = renderChecklist();
  const progressbar = await screen.findByRole('progressbar', { name: 'Progreso de primeros pasos' });
  expect(progressbar.getAttribute('aria-valuenow')).toBe('40');
  expect(screen.getByText('2 de 5', { exact: true })).toBeTruthy();
  screen.getByRole('button', { name: 'Ocultar primeros pasos' }).click();
  expect(await screen.findByRole('button', { name: /Primeros pasos/ })).toBeTruthy();
  expect(window.localStorage.getItem('benefy.onboarding.owner.1')).toBe('1');

  first.unmount();
  renderChecklist();
  expect(await screen.findByRole('button', { name: /Primeros pasos/ })).toBeTruthy();
  screen.getByRole('button', { name: /Primeros pasos/ }).click();
  expect(await screen.findByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toBeTruthy();
});

test('no se muestra a empleados ni supervisores', async () => {
  authState.role = 'empleado';
  renderChecklist();
  await waitFor(() => expect(api.getOnboardingProgress).not.toHaveBeenCalled());
  expect(screen.queryByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toBeNull();
});

test('se retira cuando todas las tareas están completas', async () => {
  vi.mocked(api.getOnboardingProgress).mockResolvedValue({
    ...incomplete,
    completadas: 5,
    porcentaje: 100,
    tareas: incomplete.tareas.map((tarea) => ({ ...tarea, completada: true })),
  } as never);
  renderChecklist();
  await waitFor(() => expect(api.getOnboardingProgress).toHaveBeenCalled());
  expect(screen.queryByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toBeNull();
});

test('se retira cuando las tareas disponibles están completas aunque el plan limite otras', async () => {
  vi.mocked(api.getOnboardingProgress).mockResolvedValue({
    completadas: 4,
    total: 5,
    disponibles: 4,
    porcentaje: 100,
    tareas: [
      { clave: 'informacion', completada: true, disponible: true },
      { clave: 'sucursal', completada: true, disponible: true },
      { clave: 'programa', completada: true, disponible: true },
      { clave: 'recompensa', completada: false, disponible: false },
      { clave: 'visita', completada: true, disponible: true },
    ],
  } as never);
  renderChecklist();
  await waitFor(() => expect(api.getOnboardingProgress).toHaveBeenCalled());
  expect(screen.queryByRole('heading', { name: 'Prepara tu negocio para recibir visitas' })).toBeNull();
});

test('un fallo de la API se muestra sin bloquear el resto', async () => {
  vi.mocked(api.getOnboardingProgress).mockRejectedValue(new Error('Fallo controlado'));
  renderChecklist();
  expect(await screen.findByText('No pudimos cargar tu guía de inicio.')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Reintentar' })).toBeTruthy();
});

test('una respuesta inválida no rompe el portal', async () => {
  vi.mocked(api.getOnboardingProgress).mockResolvedValue({} as never);
  renderChecklist();
  expect(await screen.findByText('No pudimos cargar tu guía de inicio.')).toBeTruthy();
});

test('marca las tareas no disponibles según el plan', async () => {
  vi.mocked(api.getOnboardingProgress).mockResolvedValue({
    ...incomplete,
    tareas: incomplete.tareas.map((tarea) => (
      tarea.clave === 'recompensa' ? { ...tarea, disponible: false } : tarea
    )),
  } as never);
  renderChecklist();
  expect(await screen.findByText('Disponible en un plan superior.')).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Ver planes' })).toBeTruthy();
});
