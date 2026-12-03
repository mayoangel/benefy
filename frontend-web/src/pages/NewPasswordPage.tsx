import { FormEvent, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faLock } from '@fortawesome/free-solid-svg-icons';

import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthPasswordField } from '../components/auth/AuthFields.tsx';
import { AuthAlert, AuthStatus, AuthSubmit } from '../components/auth/AuthFeedback.tsx';
import { useAuth } from '../auth/AuthProvider.tsx';
import { supabase } from '../lib/supabase.ts';
import { authErrorMessage } from '../lib/authErrors.ts';
import { PASSWORD_MIN_LENGTH, validateNewPassword } from '../lib/authValidation.ts';
import { safeReturnPath } from '../lib/navigation.ts';

type PageStatus = 'checking' | 'ready' | 'invalid' | 'done';

function tieneErrorDeEnlace(search: string, hash: string) {
  const searchParams = new URLSearchParams(search);
  const hashParams = new URLSearchParams(hash.replace(/^#/, ''));
  return ['error', 'error_code', 'error_description'].some(
    (key) => searchParams.has(key) || hashParams.has(key),
  );
}

export default function NewPasswordPage() {
  const { signOutLocal } = useAuth();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const next = safeReturnPath(searchParams.get('next'));
  const loginPath = next ? `/login?next=${encodeURIComponent(next)}` : '/login';
  const recoveryPath = next ? `/recuperar?next=${encodeURIComponent(next)}` : '/recuperar';
  const [status, setStatus] = useState<PageStatus>('checking');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [errors, setErrors] = useState<{ password?: string; confirm?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const passwordRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (tieneErrorDeEnlace(location.search, location.hash)) {
      setStatus('invalid');
      return;
    }
    let active = true;
    let settled = false;
    const timeout = window.setTimeout(() => {
      if (!active || settled) return;
      setStatus('invalid');
    }, 3000);

    const { data: subscription } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!active) return;
      if (session) {
        settled = true;
        window.clearTimeout(timeout);
        setStatus('ready');
      }
    });

    void supabase.auth.getSession().then(({ data }) => {
      if (!active) return;
      if (data.session) {
        settled = true;
        window.clearTimeout(timeout);
        setStatus('ready');
      }
    });

    return () => {
      active = false;
      window.clearTimeout(timeout);
      subscription.subscription.unsubscribe();
    };
  }, [location.hash, location.search]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const passwordError = validateNewPassword(password, confirm);
    const nextErrors: { password?: string; confirm?: string } = {};
    if (passwordError) {
      if (passwordError.includes('coinciden')) nextErrors.confirm = passwordError;
      else nextErrors.password = passwordError;
    }
    setErrors(nextErrors);
    setError(null);
    if (Object.keys(nextErrors).length > 0) {
      if (nextErrors.password) passwordRef.current?.focus();
      else confirmRef.current?.focus();
      return;
    }

    setBusy(true);
    try {
      const { error: authError } = await supabase.auth.updateUser({ password });
      if (authError) throw new Error(authError.message);
      try {
        await signOutLocal();
      } catch {
        // La contraseña ya cambió; el cierre local no debe ocultar el éxito.
      }
      setPassword('');
      setConfirm('');
      setStatus('done');
    } catch (err) {
      const message = authErrorMessage(err, 'update');
      if (message.toLowerCase().includes('enlace') || message.toLowerCase().includes('sesión')) {
        setStatus('invalid');
        return;
      }
      setError(message);
    } finally {
      setBusy(false);
    }
  }

  if (status === 'checking') {
    return (
      <AuthLayout>
        <AuthPanel
          title="Comprobando enlace"
          description="Estamos validando tu enlace de recuperación."
        >
          <AuthStatus tone="info" title="Un momento…">
            <p>No cierres esta pestaña.</p>
          </AuthStatus>
        </AuthPanel>
      </AuthLayout>
    );
  }

  if (status === 'invalid') {
    return (
      <AuthLayout>
        <AuthPanel
          title="Este enlace ya no es válido"
          description="Por seguridad, los enlaces de recuperación vencen y solo pueden usarse una vez."
          footer={<Link to={loginPath}>Volver a iniciar sesión</Link>}
        >
          <AuthStatus tone="error" title="Solicita un enlace nuevo">
            <p>Puedes pedir otro enlace desde la pantalla de recuperación.</p>
            <div className="auth-status-actions">
              <Link className="auth-submit" to={recoveryPath}>
                Solicitar enlace nuevo
              </Link>
            </div>
          </AuthStatus>
          </AuthPanel>
      </AuthLayout>
    );
  }

  if (status === 'done') {
    return (
      <AuthLayout>
        <AuthPanel
          title="Contraseña actualizada"
          description="Tu contraseña cambió correctamente."
          footer={<Link to={loginPath}>Volver a iniciar sesión</Link>}
        >
          <AuthStatus tone="success" title="Ya puedes usar tu nueva contraseña">
            <p>Cerramos la sesión de este navegador para que entres de nuevo con la contraseña nueva.</p>
            <div className="auth-status-actions">
              <Link className="auth-submit" to={loginPath}>
                Iniciar sesión
              </Link>
            </div>
          </AuthStatus>
          </AuthPanel>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout>
      <AuthPanel
        title="Crea una contraseña nueva"
        description="Usa una contraseña que no hayas utilizado antes en este negocio."
        footer={<Link to={loginPath}>Volver a iniciar sesión</Link>}
      >
        {error ? <AuthAlert tone="error">{error}</AuthAlert> : null}
        <form className="auth-form" onSubmit={submit} noValidate>
          <AuthPasswordField
            id="new-password"
            name="new-password"
            ref={passwordRef}
            label="Contraseña nueva"
            autoComplete="new-password"
            placeholder="Crea una contraseña"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
              if (errors.password) setErrors((current) => ({ ...current, password: undefined }));
            }}
            error={errors.password}
            hint={`Mínimo ${PASSWORD_MIN_LENGTH} caracteres. Puedes usar una frase fácil de recordar.`}
            leadingIcon={<FontAwesomeIcon icon={faLock} />}
            disabled={busy}
          />
          <AuthPasswordField
            id="confirm-password"
            name="confirm-password"
            ref={confirmRef}
            label="Confirmar contraseña"
            autoComplete="new-password"
            placeholder="Repite tu contraseña"
            value={confirm}
            onChange={(event) => {
              setConfirm(event.target.value);
              if (errors.confirm) setErrors((current) => ({ ...current, confirm: undefined }));
            }}
            error={errors.confirm}
            leadingIcon={<FontAwesomeIcon icon={faLock} />}
            disabled={busy}
          />
          <AuthSubmit loading={busy} loadingLabel="Guardando…">
            Guardar contraseña
          </AuthSubmit>
        </form>
      </AuthPanel>
    </AuthLayout>
  );
}
