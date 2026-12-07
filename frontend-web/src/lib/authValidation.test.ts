import { describe, expect, test } from 'vitest';
import {
  formatCountdown,
  splitFullName,
  validateBusinessName,
  validateEmail,
  validateNewPassword,
  validatePassword,
  validateVerificationCode,
} from './authValidation';

describe('authValidation', () => {
  test('valida correos y nombres de negocio', () => {
    expect(validateEmail('')).toBeTruthy();
    expect(validateEmail('ana@')).toBeTruthy();
    expect(validateEmail('ana@example.invalid')).toBeNull();
    expect(validateBusinessName('A')).toBeTruthy();
    expect(validateBusinessName('Café Nómada')).toBeNull();
  });

  test('exige contraseña de 8 caracteres y coincidencia', () => {
    expect(validatePassword('corta')).toBeTruthy();
    expect(validatePassword('frase-segura')).toBeNull();
    expect(validateNewPassword('frase-segura', 'otra-frase')).toBe('Las contraseñas no coinciden.');
    expect(validateNewPassword('frase-segura', 'frase-segura')).toBeNull();
  });

  test('valida el código OTP y formatea el reenvío', () => {
    expect(validateVerificationCode('12345')).toBeTruthy();
    expect(validateVerificationCode('123456')).toBeNull();
    expect(formatCountdown(60)).toBe('1:00');
    expect(formatCountdown(9)).toBe('0:09');
  });

  test('separa el nombre igual que el onboarding del backend', () => {
    expect(splitFullName('Ana María Pérez')).toEqual({ nombre: 'Ana María', apellido: 'Pérez' });
    expect(splitFullName('Ana')).toEqual({ nombre: 'Ana', apellido: '' });
  });
});
