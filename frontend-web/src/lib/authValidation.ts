export const PASSWORD_MIN_LENGTH = 8;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateEmail(value: string): string | null {
  const email = value.trim();
  if (!email) return 'Ingresa tu correo electrónico.';
  if (!EMAIL_PATTERN.test(email)) return 'Ingresa un correo electrónico válido.';
  return null;
}

export function validatePassword(value: string): string | null {
  if (!value) return 'Crea una contraseña.';
  if (value.length < PASSWORD_MIN_LENGTH) {
    return `La contraseña debe tener al menos ${PASSWORD_MIN_LENGTH} caracteres.`;
  }
  return null;
}

export function validateNewPassword(value: string, confirmation: string): string | null {
  const passwordError = validatePassword(value);
  if (passwordError) return passwordError;
  if (value !== confirmation) return 'Las contraseñas no coinciden.';
  return null;
}

export function validateFullName(value: string): string | null {
  const name = value.trim();
  if (!name) return 'Ingresa tu nombre completo.';
  if (name.length < 2) return 'El nombre debe tener al menos 2 caracteres.';
  if (name.length > 200) return 'El nombre no puede exceder 200 caracteres.';
  return null;
}

export function validateBusinessName(value: string): string | null {
  const name = value.trim();
  if (!name) return 'Ingresa el nombre de tu negocio.';
  if (name.length < 2) return 'El nombre del negocio debe tener al menos 2 caracteres.';
  if (name.length > 150) return 'El nombre del negocio no puede exceder 150 caracteres.';
  return null;
}

export function validateVerificationCode(value: string): string | null {
  if (!/^\d{6}$/.test(value.trim())) {
    return 'Ingresa el código de 6 dígitos que enviamos a tu correo.';
  }
  return null;
}

export function formatCountdown(seconds: number): string {
  const minutes = Math.floor(Math.max(0, seconds) / 60);
  const rest = Math.max(0, seconds) % 60;
  return `${minutes}:${String(rest).padStart(2, '0')}`;
}

export function splitFullName(fullName: string): { nombre: string; apellido: string } {
  const parts = fullName.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return { nombre: '', apellido: '' };
  if (parts.length === 1) return { nombre: parts[0].slice(0, 100), apellido: '' };
  return {
    nombre: parts.slice(0, -1).join(' ').slice(0, 100),
    apellido: parts[parts.length - 1].slice(0, 100),
  };
}
