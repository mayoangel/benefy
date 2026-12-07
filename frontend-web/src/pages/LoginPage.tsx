import { safeReturnPath } from '../lib/navigation';
import { FormEvent, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import {
  faCircleCheck,
  faCircleExclamation,
  faEnvelope,
  faEye,
  faEyeSlash,
  faLock,
} from '@fortawesome/free-solid-svg-icons';
import logo from '../assets/logo_reduced.png';
import AuthLayout from '../components/AuthLayout.tsx';
import { useAuth } from '../auth/AuthProvider.tsx';
import { portalDestination } from '../lib/portal.ts';
import { startGoogleSignIn } from '../lib/googleAuth';
import GoogleSignInButton from '../components/GoogleSignInButton';

type AlertState = {
  kind: 'error';
  text: string;
};

export default function LoginPage() {
  const { signIn, session, loading, onboardingError } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [alert, setAlert] = useState<AlertState | null>(null);
  const params = new URLSearchParams(location.search);
  const confirmationReturn = params.get('confirmado') === '1';
  const confirmationError = params.has('error') || params.has('error_code')
    || new URLSearchParams(location.hash.slice(1)).has('error');
  const registrationConfirmed = location.state?.registrationConfirmed === true;
  const next = safeReturnPath(params.get('next'));
  const loginPath = next ? `/login?next=${encodeURIComponent(next)}` : '/login';
  const googleReturn = params.get('google') === '1';
  const googleError = googleReturn && (confirmationError || (!loading && !session));

  async function handleGoogle() {
    if (busy || googleBusy) return;
    setAlert(null);
    setGoogleBusy(true);
    try {
      await startGoogleSignIn(loginPath);
    } catch {
      setAlert({ kind: 'error', text: 'No se pudo iniciar sesión con Google. Intenta de nuevo.' });
      setGoogleBusy(false);
    }
  }

  useEffect(() => {
    if (confirmationReturn || loading || busy || !session) return;
    if (onboardingError) {
      navigate('/completar-registro', { replace: true });
      return;
    }
    navigate(next ?? '/portal', { replace: true });
  }, [busy, confirmationReturn, loading, navigate, next, onboardingError, session]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || googleBusy) return;

    const emailVal = email.trim();
    if (!emailVal || !password) {
      setAlert({ kind: 'error', text: 'Por favor completa los campos requeridos.' });
      return;
    }
    if (!emailVal.includes('@') || !emailVal.includes('.')) {
      setAlert({ kind: 'error', text: 'Formato de correo electrónico inválido.' });
      return;
    }

    setAlert(null);
    setBusy(true);
    try {
      const result = await signIn(emailVal, password);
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
      navigate(next ?? portalDestination(result.context), {
        replace: true,
      });
    } catch (err) {
      setAlert({
        kind: 'error',
        text: err instanceof Error ? err.message : 'No se pudo iniciar sesión.',
      });
    } finally {
      setBusy(false);
    }
  }

  if (googleReturn && !googleError && (loading || session)) {
    return (
      <AuthLayout>
        <div className="auth-card">
          <div className="auth-card-head" role="status">
            <img className="auth-card-logo" src={logo} alt="" width="500" height="331" />
            <h1>Verificando tu sesión…</h1>
          </div>
        </div>
      </AuthLayout>
    );
  }

  if (confirmationReturn && !confirmationError && (loading || session?.user.email_confirmed_at)) {
    return <AuthLayout>
      <div className="auth-card">
        <div className="auth-card-head" role="status">
          <h1>{loading ? 'Verificando correo…' : 'Correo confirmado'}</h1>
          {!loading && <p>Ya puedes volver a la pestaña donde empezaste tu registro.</p>}
        </div>
        {!loading && <p className="auth-signup"><Link to={loginPath} replace>Continuar en esta pestaña</Link></p>}
      </div>
    </AuthLayout>;
  }

  return (
    <AuthLayout>
      <div className="auth-card">
        <div className="auth-card-head">
          <img className="auth-card-logo" src={logo} alt="" width="500" height="331" />
          <h1>Iniciar sesión</h1>
          <p>Accede al portal de negocios de Benefy</p>
        </div>

        {registrationConfirmed ? (
          <div className="auth-note" role="status">
            <FontAwesomeIcon icon={faCircleCheck} />
            <p>
              Correo confirmado. {session
                ? 'Estamos preparando tu negocio...'
                : 'Inicia sesión para terminar tu registro automáticamente.'}
            </p>
          </div>
        ) : null}

        {confirmationReturn && (
          <div className="auth-alert auth-alert--error" role="alert">
            <FontAwesomeIcon icon={faCircleExclamation} />
            <p>No se pudo comprobar el enlace. Si ya confirmaste tu correo, inicia sesión aquí.</p>
          </div>
        )}

        {alert ? (
          <div className="auth-alert auth-alert--error" role="alert">
            <FontAwesomeIcon icon={faCircleExclamation} />
            <p>{alert.text}</p>
          </div>
        ) : null}

        {googleError && (
          <div className="auth-alert auth-alert--error" role="alert">
            <p>No se pudo completar el acceso con Google. Intenta de nuevo.</p>
          </div>
        )}
        <form className="auth-form" id="form-credentials" onSubmit={handleSubmit} noValidate>
          <div className="auth-field">
            <label htmlFor="login-user">Correo comercial</label>
            <div className="auth-control">
              <span className="auth-control-icon" aria-hidden="true">
                <FontAwesomeIcon icon={faEnvelope} />
              </span>
              <input
                id="login-user"
                type="email"
                autoComplete="username"
                placeholder="nombre@empresa.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                disabled={busy}
              />
            </div>
          </div>

          <div className="auth-field">
            <div className="auth-label-row">
              <label htmlFor="login-pass">Contraseña</label>
              <Link className="auth-text-link" to="/recuperar">
                ¿Olvidaste tu contraseña?
              </Link>
            </div>
            <div className="auth-control">
              <span className="auth-control-icon" aria-hidden="true">
                <FontAwesomeIcon icon={faLock} />
              </span>
              <input
                id="login-pass"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                placeholder="••••••••••••"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={busy}
              />
              <button
                className="auth-eye"
                id="btn-toggle-eye"
                type="button"
                aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'}
                onClick={() => setShowPassword((value) => !value)}
              >
                <FontAwesomeIcon icon={showPassword ? faEyeSlash : faEye} />
              </button>
            </div>
          </div>

          <button
            className="auth-submit"
            id="btn-primary-login"
            type="submit"
            disabled={busy || googleBusy}
          >
            {busy ? <span className="auth-spinner" aria-hidden="true" /> : null}
            <span>{busy ? 'Verificando credenciales...' : 'Iniciar sesión'}</span>
          </button>
        </form>
        <GoogleSignInButton busy={googleBusy} disabled={busy} onPress={handleGoogle} />

        <p className="auth-signup">
          ¿Aún no tienes cuenta?{' '}
          <Link to="/registro">Registra tu negocio</Link>
        </p>
      </div>
    </AuthLayout>
  );
}
