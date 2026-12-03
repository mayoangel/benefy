import { describe, expect, test } from 'vitest';
import { authErrorMessage } from './authErrors';

describe('authErrorMessage', () => {
  test('traduce credenciales inválidas sin filtrar el mensaje de Supabase', () => {
    expect(authErrorMessage(new Error('Invalid login credentials'), 'login'))
      .toBe('El correo o la contraseña no coinciden. Revísalos e inténtalo de nuevo.');
  });

  test('distingue correo no confirmado y rate limit', () => {
    expect(authErrorMessage(new Error('Email not confirmed'), 'login')).toContain('aún no está confirmado');
    expect(authErrorMessage(new Error('over_email_send_rate_limit'), 'resend')).toContain('Demasiados intentos');
  });

  test('traduce códigos vencidos y problemas de red', () => {
    expect(authErrorMessage(new Error('Token has expired'), 'verify')).toContain('ya venció');
    expect(authErrorMessage(new Error('Failed to fetch'), 'login')).toContain('Revisa tu conexión');
    expect(authErrorMessage(new Error('unexpected'), 'signup')).toBe('No pudimos crear la cuenta. Inténtalo de nuevo.');
  });
});
