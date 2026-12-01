import { afterEach, beforeEach, expect, test, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  getSession: vi.fn(),
  refreshSession: vi.fn(),
}));

vi.mock('./supabase.ts', () => ({
  supabase: {
    auth: {
      getSession: mocks.getSession,
      refreshSession: mocks.refreshSession,
    },
  },
}));

import { api } from './api';

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getSession.mockResolvedValue({
    data: { session: { access_token: 'test-token' } },
  });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    text: async () => '{}',
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

test('envía multipart sin fijar Content-Type para preservar el boundary', async () => {
  const form = new FormData();
  form.set('logo', new File(['image'], 'logo.png', { type: 'image/png' }));

  await api.updateBusiness(1, form);

  const request = vi.mocked(fetch).mock.calls[0][1] as RequestInit;
  expect(new Headers(request.headers).get('Content-Type')).toBeNull();
  expect(request.body).toBe(form);
});
