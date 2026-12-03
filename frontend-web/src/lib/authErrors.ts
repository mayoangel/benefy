export type AuthErrorContext =
  | 'login'
  | 'signup'
  | 'verify'
  | 'resend'
  | 'recovery'
  | 'update'
  | 'generic';

const FALLBACKS: Record<AuthErrorContext, string> = {
  login: 'No pudimos iniciar sesión. Inténtalo de nuevo.',
  signup: 'No pudimos crear la cuenta. Inténtalo de nuevo.',
  verify: 'No pudimos verificar el código. Inténtalo de nuevo.',
  resend: 'No pudimos reenviar el código. Inténtalo de nuevo.',
  recovery: 'No pudimos enviar el enlace. Inténtalo de nuevo.',
  update: 'No pudimos actualizar la contraseña. Inténtalo de nuevo.',
  generic: 'No pudimos completar la operación. Inténtalo de nuevo.',
};

function messageOf(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === 'string') return error;
  return '';
}

export function authErrorMessage(
  error: unknown,
  context: AuthErrorContext = 'generic',
): string {
  const message = messageOf(error);
  const normalized = message.toLowerCase();

  if (
    normalized.includes('failed to fetch')
    || normalized.includes('networkerror')
    || normalized.includes('network error')
    || normalized.includes('load failed')
  ) {
    return 'No pudimos conectar. Revisa tu conexión e inténtalo de nuevo.';
  }

  if (
    normalized.includes('over_email_send_rate_limit')
    || normalized.includes('email rate limit exceeded')
    || normalized.includes('too many requests')
    || normalized.includes('rate limit')
  ) {
    return 'Demasiados intentos. Espera un momento antes de volver a intentarlo.';
  }

  if (
    context === 'login'
    && (normalized.includes('invalid login credentials')
      || normalized.includes('invalid email or password')
      || normalized.includes('invalid credentials'))
  ) {
    return 'El correo o la contraseña no coinciden. Revísalos e inténtalo de nuevo.';
  }

  if (normalized.includes('email not confirmed')) {
    return 'Tu correo aún no está confirmado. Busca el mensaje de verificación que enviamos a este correo.';
  }

  if (
    context === 'verify'
    && (normalized.includes('token has expired')
      || normalized.includes('invalid token')
      || normalized.includes('token is invalid')
      || normalized.includes('otp_expired')
      || normalized.includes('expired'))
  ) {
    return 'El código no es válido o ya venció. Revísalo o solicita uno nuevo.';
  }

  if (
    normalized.includes('session missing')
    || normalized.includes('auth session missing')
    || normalized.includes('invalid refresh token')
    || normalized.includes('refresh token not found')
  ) {
    return context === 'update'
      ? 'Tu enlace de recuperación venció. Solicita uno nuevo.'
      : 'Tu sesión terminó. Vuelve a iniciar sesión.';
  }

  if (
    context === 'signup'
    && (normalized.includes('user already registered')
      || normalized.includes('already registered'))
  ) {
    return 'Si ya tienes una cuenta, inicia sesión. Si no, revisa el correo que enviamos.';
  }

  if (
    normalized.includes('password should be at least')
    || normalized.includes('password is too short')
    || normalized.includes('weak password')
  ) {
    return 'La contraseña no cumple los requisitos. Usa al menos 8 caracteres.';
  }

  if (normalized.includes('new password should be different')) {
    return 'La contraseña nueva debe ser diferente a la anterior.';
  }

  if (
    normalized.includes('signups not allowed')
    || normalized.includes('email signups are disabled')
  ) {
    return 'El registro con correo no está disponible en este momento.';
  }

  return FALLBACKS[context];
}
