import { FormEvent, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faEnvelope } from '@fortawesome/free-solid-svg-icons';

import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthField } from '../components/auth/AuthFields.tsx';
import { AuthAlert, AuthStatus, AuthSubmit } from '../components/auth/AuthFeedback.tsx';
import { supabase } from '../lib/supabase.ts';
import { authErrorMessage } from '../lib/authErrors.ts';
import { formatCountdown, validateEmail } from '../lib/authValidation.ts';
import { safeReturnPath } from '../lib/navigation.ts';

export default function RecoverPage() {
  const [searchParams] = useSearchParams();
  const next = safeReturnPath(searchParams.get('next'));
  const loginPath = next ? `/login?next=${encodeURIComponent(next)}` : '/login';
  const [email, setEmail] = useState('');
  const [emailError, setEmailError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [resendSeconds, setResendSeconds] = useState(0);

  useEffect(() => {
    if (resendSeconds <= 0) return;
    const timer = window.setTimeout(() => {
      setResendSeconds((seconds) => Math.max(0, seconds - 1));
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [resendSeconds]);

  async function enviarEnlace(): Promise<boolean> {
    const validation = validateEmail(email);
    if (validation) {
      setEmailError(validation);
      return false;
    }
    const redirectTo = `${window.location.origin}/actualizar-password${
      next ? `?next=${encodeURIComponent(next)}` : ''
    }`;
    const { error: authError } = await supabase.auth.resetPasswordForEmail(
      email.trim().toLowerCase(),
      { redirectTo },
    );
    if (authError) throw new Error(authError.message);
    return true;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setEmailError(null);
    try {
      const ok = await enviarEnlace();
      if (!ok) return;
      setSent(true);
      setResendSeconds(60);
    } catch (err) {
      setError(authErrorMessage(err, 'recovery'));
    } finally {
      setBusy(false);
    }
  }

  async function reenviar() {
    if (resending || resendSeconds > 0) return;
    setResending(true);
    setError(null);
    try {
      const ok = await enviarEnlace();
      if (ok) setResendSeconds(60);
    } catch (err) {
      const message = authErrorMessage(err, 'recovery');
      setError(message);
      if (message.includes('Demasiados intentos')) setResendSeconds(60);
    } finally {
      setResending(false);
    }
  }

  return (
    <AuthLayout>
      {sent ? (
        <AuthPanel
          title="Revisa tu correo"
          description="Si el correo está registrado, recibirás un enlace de recuperación en unos minutos."
          footer={<Link to={loginPath}>Volver a iniciar sesión</Link>}
        >
          {error ? <AuthAlert tone="error">{error}</AuthAlert> : null}
          <AuthStatus tone="info" title="Revisa tu bandeja de entrada">
            <p>
              Enviamos las instrucciones a <strong>{email.trim().toLowerCase()}</strong>.
              Revisa también las carpetas de spam o promociones.
            </p>
            <div className="auth-status-actions">
              <button
                className="auth-secondary"
                type="button"
                onClick={() => void reenviar()}
                disabled={resending || resendSeconds > 0}
              >
                {resending
                  ? 'Reenviando…'
                  : resendSeconds > 0
                    ? `Reenviar en ${formatCountdown(resendSeconds)}`
                    : 'Reenviar enlace'}
              </button>
              <button
                className="auth-link"
                type="button"
                onClick={() => {
                  setSent(false);
                  setError(null);
                  setResendSeconds(0);
                }}
              >
                Usar otro correo
              </button>
            </div>
          </AuthStatus>
          </AuthPanel>
      ) : (
        <AuthPanel
          title="Recupera tu acceso"
          description="Ingresa tu correo y te enviaremos un enlace para crear una contraseña nueva."
          footer={<Link to={loginPath}>Volver a iniciar sesión</Link>}
        >
          {error ? <AuthAlert tone="error">{error}</AuthAlert> : null}
          <form className="auth-form" onSubmit={submit} noValidate>
            <AuthField
              id="recovery-email"
              name="email"
              label="Correo electrónico"
              type="email"
              autoComplete="email"
              inputMode="email"
              autoCapitalize="none"
              spellCheck={false}
              placeholder="nombre@empresa.com"
              value={email}
              onChange={(event) => {
                setEmail(event.target.value);
                if (emailError) setEmailError(null);
              }}
              error={emailError}
              leadingIcon={<FontAwesomeIcon icon={faEnvelope} />}
              disabled={busy}
            />
            <AuthSubmit loading={busy} loadingLabel="Enviando…">
              Enviar enlace de recuperación
            </AuthSubmit>
          </form>
          </AuthPanel>
      )}
    </AuthLayout>
  );
}
