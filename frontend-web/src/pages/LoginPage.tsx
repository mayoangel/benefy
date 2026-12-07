import { FormEvent, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faEnvelope, faLock } from '@fortawesome/free-solid-svg-icons';

import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthField, AuthPasswordField } from '../components/auth/AuthFields.tsx';
import { AuthAlert, AuthStatus } from '../components/auth/AuthFeedback.tsx';
import { useAuth } from '../auth/AuthProvider.tsx';
import { safeReturnPath } from '../lib/navigation.ts';
import { portalDestination } from '../lib/portal.ts';
import { authErrorMessage } from '../lib/authErrors.ts';
import { validateEmail } from '../lib/authValidation.ts';
import { startGoogleSignIn } from '../lib/googleAuth';
import GoogleSignInButton from '../components/GoogleSignInButton';

type FieldErrors = {
  email?: string;
  password?: string;
};

export default function LoginPage() {
  const {
    signIn,
    session,
    context,
    loading,
    needsProfile,
    onboardingError,
    refreshSession,
  } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState<FieldErrors>({});
  const [alert, setAlert] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [checkingConfirmation, setCheckingConfirmation] = useState(false);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const submitLock = useRef(false);

  const params = new URLSearchParams(location.search);
  const confirmationReturn = params.get('confirmado') === '1';
  const confirmationError = params.has('error') || params.has('error_code')
    || new URLSearchParams(location.hash.slice(1)).has('error');
  const next = safeReturnPath(params.get('next'));
  const loginPath = next ? `/login?next=${encodeURIComponent(next)}` : '/login';
  const googleReturn = params.get('google') === '1';
  const googleError = googleReturn && (confirmationError || (!loading && !session));

  async function handleGoogle() {
    if (busy || googleBusy || submitLock.current) return;
    setAlert(null);
    setGoogleBusy(true);
    try {
      await startGoogleSignIn(loginPath);
    } catch {
      setAlert('No se pudo iniciar sesión con Google. Intenta de nuevo.');
      setGoogleBusy(false);
    }
  }

  useEffect(() => {
    if (confirmationReturn || loading || busy || !session) return;
    if (onboardingError) {
      navigate('/completar-registro', { replace: true });
      return;
    }
    if (googleReturn && needsProfile) {
      navigate(`/completar-perfil${next ? `?next=${encodeURIComponent(next)}` : ''}`, { replace: true });
      return;
    }
    navigate(next ?? portalDestination(context), { replace: true });
  }, [busy, confirmationReturn, context, googleReturn, loading, navigate, needsProfile, next, onboardingError, session]);

  useEffect(() => {
    if (!confirmationReturn || confirmationError || loading) return;
    if (session?.user.email_confirmed_at) return;
    let active = true;
    setCheckingConfirmation(true);
    void refreshSession().finally(() => {
      if (active) setCheckingConfirmation(false);
    });
    return () => {
      active = false;
    };
  }, [confirmationReturn, confirmationError, loading, refreshSession, session]);

  function continuarAlPortal() {
    if (onboardingError) {
      navigate('/completar-registro', { replace: true });
      return;
    }
    if (needsProfile) {
      navigate(
        `/completar-perfil${next ? `?next=${encodeURIComponent(next)}` : ''}`,
        { replace: true },
      );
      return;
    }
    navigate(next ?? portalDestination(context), { replace: true });
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitLock.current || busy || googleBusy) return;

    const nextErrors: FieldErrors = {};
    const emailError = validateEmail(email);
    if (emailError) nextErrors.email = emailError;
    if (!password) nextErrors.password = 'Ingresa tu contraseña.';
    setErrors(nextErrors);
    setAlert(null);

    if (Object.keys(nextErrors).length > 0) {
      if (nextErrors.email) emailRef.current?.focus();
      else passwordRef.current?.focus();
      return;
    }

    submitLock.current = true;
    setBusy(true);
    try {
      const result = await signIn(email.trim(), password);
      if (result.needsProfile) {
        navigate(
          `/completar-perfil${next ? `?next=${encodeURIComponent(next)}` : ''}`,
          { replace: true },
        );
        return;
      }
      if (!result.context) {
        navigate('/completar-registro', { replace: true });
        return;
      }
      navigate(next ?? portalDestination(result.context), { replace: true });
    } catch (err) {
      setAlert(authErrorMessage(err, 'login'));
      passwordRef.current?.focus();
    } finally {
      submitLock.current = false;
      setBusy(false);
    }
  }

  if (googleReturn && !googleError && (loading || session)) {
    return (
      <AuthLayout>
        <AuthPanel title="Verificando tu sesión…">
          <div role="status">Estamos preparando tu acceso a Benefy.</div>
        </AuthPanel>
      </AuthLayout>
    );
  }

  if (confirmationReturn && !confirmationError) {
    if (loading || checkingConfirmation) {
      return (
        <AuthLayout>
          <AuthPanel
            title="Verificando tu correo"
            description="Estamos comprobando la confirmación de tu cuenta."
          >
            <AuthStatus tone="info" title="Un momento…">
              <p>No cierres esta pestaña.</p>
            </AuthStatus>
          </AuthPanel>
        </AuthLayout>
      );
    }

    if (session?.user.email_confirmed_at) {
      return (
        <AuthLayout>
          <AuthPanel
            title="Correo confirmado"
            description="Tu cuenta ya está lista para entrar al portal."
            footer={(
              <Link className="auth-link" to={loginPath}>
                Volver a iniciar sesión
              </Link>
            )}
          >
            <AuthStatus tone="success" title="Confirmación completada">
              <p>Ya puedes administrar tu negocio, tu equipo y tu programa de lealtad.</p>
              <div className="auth-status-actions">
                <button className="auth-submit" type="button" onClick={continuarAlPortal}>
                  Continuar al portal
                </button>
              </div>
            </AuthStatus>
          </AuthPanel>
        </AuthLayout>
      );
    }

    return (
      <AuthLayout>
        <AuthPanel
          title="No pudimos confirmar tu correo"
          description="El enlace pudo vencer o ya fue utilizado en otro dispositivo."
          footer={(
            <Link className="auth-link" to="/registro">
              Volver al registro
            </Link>
          )}
        >
          <AuthStatus tone="error" title="La confirmación no está disponible">
            <p>Si ya confirmaste tu correo, inicia sesión. También puedes solicitar un código nuevo desde el registro.</p>
            <div className="auth-status-actions">
              <Link className="auth-secondary" to={loginPath}>
                Ir a iniciar sesión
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
        title="Inicia sesión"
        description="Administra tu programa, tu equipo y la actividad de tu negocio."
        footer={(
          <>
            ¿Aún no tienes cuenta?{' '}
            <Link to="/registro">Crea tu cuenta</Link>
          </>
        )}
      >
        {googleError ? (
          <AuthAlert tone="error">No se pudo completar el acceso con Google. Intenta de nuevo.</AuthAlert>
        ) : confirmationError ? (
          <AuthAlert tone="error">
            El enlace de confirmación ya no es válido o venció. Inicia sesión o vuelve a registrarte.
          </AuthAlert>
        ) : null}

        {alert ? <AuthAlert tone="error">{alert}</AuthAlert> : null}

        <form className="auth-form" id="form-credentials" onSubmit={handleSubmit} noValidate>
          <AuthField
            id="login-user"
            name="email"
            ref={emailRef}
            label="Correo electrónico"
            type="email"
            autoComplete="username"
            placeholder="nombre@empresa.com"
            spellCheck={false}
            autoCapitalize="none"
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              if (errors.email) setErrors((current) => ({ ...current, email: undefined }));
            }}
            error={errors.email}
            leadingIcon={<FontAwesomeIcon icon={faEnvelope} />}
            disabled={busy}
          />

          <AuthPasswordField
            id="login-pass"
            name="password"
            ref={passwordRef}
            label="Contraseña"
            labelAction={(
              <Link className="auth-link" to={`/recuperar${next ? `?next=${encodeURIComponent(next)}` : ''}`}>
                ¿Olvidaste tu contraseña?
              </Link>
            )}
            autoComplete="current-password"
            placeholder="Tu contraseña"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
              if (errors.password) setErrors((current) => ({ ...current, password: undefined }));
            }}
            error={errors.password}
            leadingIcon={<FontAwesomeIcon icon={faLock} />}
            disabled={busy}
          />

          <button
            className="auth-submit"
            id="btn-primary-login"
            type="submit"
            disabled={busy || googleBusy}
            aria-busy={busy || undefined}
          >
            {busy ? <span className="auth-spinner" aria-hidden="true" /> : null}
            <span>{busy ? 'Iniciando sesión…' : 'Iniciar sesión'}</span>
          </button>
        </form>
        <GoogleSignInButton busy={googleBusy} disabled={busy} onPress={handleGoogle} />
      </AuthPanel>
    </AuthLayout>
  );
}
