import {
  FormEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import type { IconDefinition } from '@fortawesome/fontawesome-svg-core';
import {
  faBagShopping,
  faBreadSlice,
  faBriefcase,
  faCar,
  faDumbbell,
  faEnvelope,
  faGraduationCap,
  faHotel,
  faLock,
  faMugHot,
  faPaw,
  faScissors,
  faSpa,
  faStethoscope,
  faStore,
  faTshirt,
  faUser,
  faUtensils,
} from '@fortawesome/free-solid-svg-icons';

import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import GoogleSignInButton from '../components/GoogleSignInButton';
import { startGoogleSignIn } from '../lib/googleAuth';
import {
  AuthCheckbox,
  AuthField,
  AuthPasswordField,
} from '../components/auth/AuthFields.tsx';
import {
  AuthAlert,
  AuthStatus,
  AuthSubmit,
} from '../components/auth/AuthFeedback.tsx';
import { useAuth } from '../auth/AuthProvider.tsx';
import { api } from '../lib/api.ts';
import { supabase } from '../lib/supabase.ts';
import { authErrorMessage } from '../lib/authErrors.ts';
import {
  PASSWORD_MIN_LENGTH,
  formatCountdown,
  validateBusinessName,
  validateEmail,
  validateFullName,
  validatePassword,
  validateVerificationCode,
} from '../lib/authValidation.ts';
import type { CategoriaResumen } from '../lib/types.ts';

type Step = 'cuenta' | 'negocio' | 'verificacion';
type Errors = Record<string, string | undefined>;

const CATEGORY_ICONS: Array<[RegExp, IconDefinition]> = [
  [/caf|espresso|barista/i, faMugHot],
  [/restaur|comida|food|pizza|sushi|taquer/i, faUtensils],
  [/pan|bakery|reposter|pastel|cake/i, faBreadSlice],
  [/barber|peluquer|salon|estil/i, faScissors],
  [/spa|belleza|estetic|cosmet|uñas|unas/i, faSpa],
  [/tienda|retail|boutique|moda|ropa/i, faBagShopping],
  [/gym|fitness|deport|entren/i, faDumbbell],
  [/veterin|mascota|pet/i, faPaw],
  [/auto|car|taller|mecan/i, faCar],
  [/salud|clinic|medic|dental|consultorio/i, faStethoscope],
  [/educa|escuela|academia|curso/i, faGraduationCap],
  [/hotel|hostal|hospedaje/i, faHotel],
  [/servicio|profesional|oficina|consultor/i, faBriefcase],
];

function iconoCategoria(nombre: string): IconDefinition {
  const match = CATEGORY_ICONS.find(([pattern]) => pattern.test(nombre));
  return match?.[1] ?? faStore;
}

export default function RegisterPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const {
    session,
    loading,
    needsProfile,
    onboardingError,
    refreshSession,
  } = useAuth();
  const tokenInvitacion = searchParams.get('invitacion');
  const esInvitacion = Boolean(tokenInvitacion);
  const nextInvitacion = tokenInvitacion
    ? `/invitacion/${encodeURIComponent(tokenInvitacion)}`
    : null;
  const loginPath = nextInvitacion
    ? `/login?next=${encodeURIComponent(nextInvitacion)}`
    : '/login';
  const recoveryPath = nextInvitacion
    ? `/recuperar?next=${encodeURIComponent(nextInvitacion)}`
    : '/recuperar';

  const [step, setStep] = useState<Step>('cuenta');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [businessName, setBusinessName] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [accepted, setAccepted] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [alert, setAlert] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [categories, setCategories] = useState<CategoriaResumen[] | null>(null);
  const [categoriesLoading, setCategoriesLoading] = useState(false);
  const [categoriesError, setCategoriesError] = useState<string | null>(null);
  const [pendingEmail, setPendingEmail] = useState('');
  const [code, setCode] = useState('');
  const [codeError, setCodeError] = useState<string | null>(null);
  const [resending, setResending] = useState(false);
  const [resendSeconds, setResendSeconds] = useState(0);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [checkingSession, setCheckingSession] = useState(false);
  const [existingAccount, setExistingAccount] = useState(false);

  const submitLock = useRef(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const businessRef = useRef<HTMLInputElement>(null);
  const codeRef = useRef<HTMLInputElement>(null);
  const lastSessionCheck = useRef(0);

  const steps = esInvitacion
    ? [
        { label: 'Cuenta', state: step === 'cuenta' ? 'current' as const : 'complete' as const },
        { label: 'Verificación', state: step === 'verificacion' ? 'current' as const : 'upcoming' as const },
      ]
    : [
        { label: 'Cuenta', state: step === 'cuenta' ? 'current' as const : 'complete' as const },
        {
          label: 'Negocio',
          state: step === 'negocio'
            ? 'current' as const
            : step === 'verificacion' ? 'complete' as const : 'upcoming' as const,
        },
        { label: 'Verificación', state: step === 'verificacion' ? 'current' as const : 'upcoming' as const },
      ];
  const currentStep = esInvitacion
    ? (step === 'cuenta' ? 0 : 1)
    : (step === 'cuenta' ? 0 : step === 'negocio' ? 1 : 2);

  const loadCategories = useCallback(async () => {
    setCategoriesLoading(true);
    setCategoriesError(null);
    try {
      const data = await api.getPublicCategories();
      setCategories(data);
      if (!categoryId && data[0]) setCategoryId(String(data[0].id));
    } catch {
      setCategoriesError(
        'No pudimos cargar las categorías. Revisa tu conexión e inténtalo de nuevo.',
      );
    } finally {
      setCategoriesLoading(false);
    }
  }, [categoryId]);

  useEffect(() => {
    if (step !== 'negocio' || esInvitacion || categories !== null || categoriesLoading) return;
    void loadCategories();
  }, [categories, categoriesLoading, esInvitacion, loadCategories, step]);

  useEffect(() => {
    if (resendSeconds <= 0) return;
    const timer = window.setTimeout(() => {
      setResendSeconds((seconds) => Math.max(0, seconds - 1));
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [resendSeconds]);

  useEffect(() => {
    if (step !== 'verificacion' || !session?.user.email_confirmed_at) return;
    if (session.user.email?.toLowerCase() !== pendingEmail.toLowerCase()) return;
    setFinishing(true);
    setBusy(false);
    if (loading) return;
    if (onboardingError) {
      navigate('/completar-registro', { replace: true });
      return;
    }
    if (esInvitacion && nextInvitacion) {
      navigate(nextInvitacion, { replace: true });
      return;
    }
    if (needsProfile) {
      navigate('/completar-perfil', { replace: true });
      return;
    }
    navigate('/portal', { replace: true });
  }, [
    esInvitacion,
    loading,
    navigate,
    needsProfile,
    nextInvitacion,
    onboardingError,
    pendingEmail,
    session,
    step,
  ]);

  useEffect(() => {
    if (step !== 'verificacion') return;
    function comprobarSesion() {
      if (document.visibilityState === 'hidden') return;
      const now = Date.now();
      if (now - lastSessionCheck.current < 4000) return;
      lastSessionCheck.current = now;
      void refreshSession().catch(() => undefined);
    }
    window.addEventListener('focus', comprobarSesion);
    document.addEventListener('visibilitychange', comprobarSesion);
    return () => {
      window.removeEventListener('focus', comprobarSesion);
      document.removeEventListener('visibilitychange', comprobarSesion);
    };
  }, [refreshSession, step]);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' });
    if (step === 'negocio') businessRef.current?.focus();
    if (step === 'verificacion') codeRef.current?.focus();
  }, [step]);

  useEffect(() => {
    if (!codeError) return;
    codeRef.current?.focus();
    codeRef.current?.select();
  }, [codeError]);

  function validateAccount(): boolean {
    const nextErrors: Errors = {};
    const nameError = validateFullName(fullName);
    if (nameError) nextErrors.fullName = nameError;
    const emailError = validateEmail(email);
    if (emailError) nextErrors.email = emailError;
    const passwordError = validatePassword(password);
    if (passwordError) nextErrors.password = passwordError;
    if (!accepted) nextErrors.terms = 'Acepta los términos para continuar.';
    setErrors((current) => ({
      ...current,
      fullName: nextErrors.fullName,
      email: nextErrors.email,
      password: nextErrors.password,
      terms: nextErrors.terms,
    }));
    if (Object.keys(nextErrors).length === 0) return true;
    if (nextErrors.fullName) nameRef.current?.focus();
    else if (nextErrors.email) emailRef.current?.focus();
    else if (nextErrors.password) passwordRef.current?.focus();
    return false;
  }

  function validateBusiness(): boolean {
    const nextErrors: Errors = {};
    const businessError = validateBusinessName(businessName);
    if (businessError) nextErrors.businessName = businessError;
    if (!categoryId) nextErrors.categoryId = 'Elige la categoría de tu negocio.';
    setErrors((current) => ({
      ...current,
      businessName: nextErrors.businessName,
      categoryId: nextErrors.categoryId,
    }));
    if (Object.keys(nextErrors).length === 0) return true;
    if (nextErrors.businessName) businessRef.current?.focus();
    else document.querySelector<HTMLInputElement>('input[name="category"]')?.focus();
    return false;
  }

  function limpiarError(campo: string) {
    if (!errors[campo]) return;
    setErrors((current) => ({ ...current, [campo]: undefined }));
  }

  async function registerWithGoogle() {
    if (busy || googleBusy || submitLock.current) return;
    if (!accepted) {
      setAlert('Debes aceptar los términos para continuar.');
      return;
    }
    setAlert(null);
    setGoogleBusy(true);
    try {
      await startGoogleSignIn(loginPath);
    } catch {
      setAlert('No se pudo continuar con Google. Intenta de nuevo.');
      setGoogleBusy(false);
    }
  }

  function avanzarDesdeCuenta(event: FormEvent) {
    event.preventDefault();
    if (busy || googleBusy || submitLock.current) return;
    if (!validateAccount()) return;
    if (esInvitacion) {
      void crearCuenta();
      return;
    }
    setAlert(null);
    setStep('negocio');
  }

  async function crearCuenta() {
    if (submitLock.current || busy) return;
    const cuentaValida = validateAccount();
    const negocioValido = esInvitacion || validateBusiness();
    if (!cuentaValida || !negocioValido) return;
    if (!esInvitacion && (!categories || categories.length === 0)) {
      setAlert('No pudimos cargar las categorías. Reintenta antes de crear tu cuenta.');
      return;
    }

    submitLock.current = true;
    setBusy(true);
    setAlert(null);
    try {
      const { data, error: authError } = await supabase.auth.signUp({
        email: email.trim().toLowerCase(),
        password,
        options: {
          emailRedirectTo: `${window.location.origin}/login?confirmado=1${
            nextInvitacion
              ? `&next=${encodeURIComponent(nextInvitacion)}`
              : ''
          }`,
          data: esInvitacion
            ? {
                benefy_tipo_registro: 'invitacion',
                benefy_nombre_completo: fullName.trim(),
              }
            : {
                benefy_tipo_registro: 'comercial',
                benefy_nombre_negocio: businessName.trim(),
                benefy_nombre_completo: fullName.trim(),
                benefy_categoria_negocio_id: Number(categoryId),
              },
        },
      });
      if (authError) throw new Error(authError.message);

      const normalizedEmail = email.trim().toLowerCase();
      setPendingEmail(normalizedEmail);
      setPassword('');
      setStatusMessage(null);
      setCode('');
      setCodeError(null);

      if (data.session) {
        await refreshSession();
        navigate(nextInvitacion ?? '/portal', { replace: true });
        return;
      }

      const correoExistente = data.user?.identities?.length === 0
        || Boolean(data.user?.email_confirmed_at);
      if (correoExistente) {
        setExistingAccount(true);
        return;
      }

      setStep('verificacion');
      setResendSeconds(60);
    } catch (err) {
      setAlert(authErrorMessage(err, 'signup'));
    } finally {
      submitLock.current = false;
      setBusy(false);
    }
  }

  async function verificarCodigo(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const codeValidation = validateVerificationCode(code);
    if (codeValidation) {
      setCodeError(codeValidation);
      codeRef.current?.focus();
      return;
    }
    setBusy(true);
    setCodeError(null);
    setStatusMessage(null);
    try {
      const { data, error: authError } = await supabase.auth.verifyOtp({
        email: pendingEmail,
        token: code.trim(),
        type: 'signup',
      });
      if (authError) throw new Error(authError.message);
      if (data.session) {
        await refreshSession();
        setFinishing(true);
        return;
      }
      const activeSession = await refreshSession();
      if (activeSession?.user.email_confirmed_at) {
        setFinishing(true);
        return;
      }
      setCodeError('El código no es válido o ya venció. Revísalo o solicita uno nuevo.');
    } catch (err) {
      setCodeError(authErrorMessage(err, 'verify'));
      codeRef.current?.focus();
    } finally {
      setBusy(false);
    }
  }

  async function reenviarCodigo() {
    if (resending || resendSeconds > 0) return;
    setResending(true);
    setCodeError(null);
    setStatusMessage(null);
    try {
      const { error: authError } = await supabase.auth.resend({
        type: 'signup',
        email: pendingEmail,
      });
      if (authError) throw new Error(authError.message);
      setCode('');
      setResendSeconds(60);
      setStatusMessage('Enviamos un código nuevo. Revisa tu correo.');
      codeRef.current?.focus();
    } catch (err) {
      const message = authErrorMessage(err, 'resend');
      setCodeError(message);
      if (message.includes('Demasiados intentos')) setResendSeconds(60);
    } finally {
      setResending(false);
    }
  }

  async function comprobarConfirmacion() {
    if (checkingSession) return;
    setCheckingSession(true);
    setStatusMessage(null);
    try {
      const activeSession = await refreshSession();
      if (activeSession?.user.email_confirmed_at) {
        setFinishing(true);
      } else {
        setStatusMessage('Aún no detectamos la confirmación. Espera unos segundos e inténtalo de nuevo.');
      }
    } catch {
      setStatusMessage('No pudimos comprobar la confirmación. Revisa tu conexión e inténtalo de nuevo.');
    } finally {
      setCheckingSession(false);
    }
  }

  function usarOtroCorreo() {
    setExistingAccount(false);
    setStep('cuenta');
    setEmail('');
    setPassword('');
    setAlert(null);
    setStatusMessage(null);
    window.setTimeout(() => emailRef.current?.focus(), 0);
  }

  const footer = (
    <>
      ¿Ya tienes cuenta?{' '}
      <Link to={loginPath}>Inicia sesión</Link>
    </>
  );

  if (existingAccount) {
    return (
      <AuthLayout>
        <AuthPanel
          title="Este correo ya tiene una cuenta"
          description="No creamos una cuenta nueva ni enviamos un código adicional."
          footer={(
            <button className="auth-link" type="button" onClick={usarOtroCorreo}>
              Usar otro correo
            </button>
          )}
        >
          <AuthStatus tone="info" title="Ese correo ya está registrado">
            <p>
              La cuenta <strong>{pendingEmail}</strong> ya existe. Inicia sesión con tu
              contraseña o recupera tu acceso.
            </p>
            <p>
              Si todavía no confirmaste el correo, revisa el mensaje de verificación
              original. No enviamos un código nuevo para evitar crear una cuenta duplicada.
            </p>
            <div className="auth-status-actions">
              <Link className="auth-submit" to={loginPath}>
                Iniciar sesión
              </Link>
              <Link className="auth-secondary" to={recoveryPath}>
                Recuperar contraseña
              </Link>
            </div>
          </AuthStatus>
        </AuthPanel>
      </AuthLayout>
    );
  }

  if (step === 'verificacion') {
    return (
      <AuthLayout>
        <AuthPanel
          title={finishing ? 'Correo confirmado' : 'Verifica tu correo'}
          description={finishing
            ? 'Tu cuenta ya está confirmada.'
            : <>Enviamos un código de 6 dígitos a <strong>{pendingEmail}</strong>.</>}
          progress={{ steps, current: currentStep, label: 'Progreso del registro' }}
          footer={footer}
        >
          {finishing ? (
            <AuthStatus tone="success" title="Preparando tu espacio">
              <p>
                {esInvitacion
                  ? 'Estamos preparando tu acceso a la invitación.'
                  : 'Estamos creando tu negocio con los datos del registro.'}
              </p>
              <p role="status">Esto puede tardar unos segundos.</p>
            </AuthStatus>
          ) : (
            <>
              {alert ? <AuthAlert tone="error">{alert}</AuthAlert> : null}
              {statusMessage ? <AuthAlert tone="info">{statusMessage}</AuthAlert> : null}
              {codeError ? <AuthAlert tone="error">{codeError}</AuthAlert> : null}
              <form className="auth-form" onSubmit={verificarCodigo} noValidate>
                <AuthField
                  id="register-code"
                  name="code"
                  ref={codeRef}
                  label="Código de verificación"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  pattern="[0-9]*"
                  maxLength={6}
                  spellCheck={false}
                  placeholder="123456"
                  inputClassName="auth-code-input"
                  value={code}
                  onChange={(event) => {
                    setCode(event.target.value.replace(/\D/g, '').slice(0, 6));
                    if (codeError) setCodeError(null);
                  }}
                  hint="El código tiene 6 dígitos. Si venció, solicita uno nuevo."
                  disabled={busy}
                />
                <div className="auth-resend-row">
                  <p>¿No recibiste el código? Revisa spam o promociones.</p>
                  <button
                    className="auth-resend"
                    type="button"
                    onClick={() => void reenviarCodigo()}
                    disabled={busy || resending || resendSeconds > 0}
                  >
                    {resending
                      ? 'Reenviando…'
                      : resendSeconds > 0
                        ? `Reenviar en ${formatCountdown(resendSeconds)}`
                        : 'Reenviar código'}
                  </button>
                </div>
                <AuthSubmit
                  loading={busy}
                  loadingLabel="Verificando…"
                >
                  Confirmar correo
                </AuthSubmit>
                <button
                  className="auth-secondary"
                  type="button"
                  onClick={() => void comprobarConfirmacion()}
                  disabled={busy || checkingSession}
                >
                  {checkingSession ? 'Comprobando…' : 'Ya confirmé mi correo'}
                </button>
              </form>
            </>
          )}
        </AuthPanel>
      </AuthLayout>
    );
  }

  if (step === 'negocio') {
    return (
      <AuthLayout>
        <AuthPanel
          title="Cuéntanos sobre tu negocio"
          description="Estos datos nos ayudan a preparar tu espacio. Podrás completar dirección y contacto después."
          progress={{ steps, current: currentStep, label: 'Progreso del registro' }}
          className="auth-panel--wide"
          footer={footer}
        >
          {alert ? <AuthAlert tone="error">{alert}</AuthAlert> : null}
          <form className="auth-form" onSubmit={(event) => { event.preventDefault(); void crearCuenta(); }} noValidate>
            <AuthField
              id="register-business"
              name="organization"
              ref={businessRef}
              label="Nombre comercial"
              autoComplete="organization"
              placeholder="Ej. Café Nómada"
              maxLength={150}
              value={businessName}
              onChange={(event) => {
                setBusinessName(event.target.value);
                limpiarError('businessName');
              }}
              error={errors.businessName}
              leadingIcon={<FontAwesomeIcon icon={faStore} />}
              disabled={busy}
            />

            <div className={`auth-field${errors.categoryId ? ' has-error' : ''}`}>
              <span className="auth-field-label" id="register-category-label">Categoría</span>
              {categoriesLoading ? (
                <p className="auth-field-hint" role="status">Cargando categorías…</p>
              ) : categoriesError ? (
                <AuthAlert tone="error">
                  No pudimos cargar las categorías.{' '}
                  <button className="auth-link" type="button" onClick={() => void loadCategories()}>
                    Reintentar
                  </button>
                </AuthAlert>
              ) : categories && categories.length > 0 ? (
                <div
                  className="auth-category-grid"
                  role="radiogroup"
                  aria-labelledby="register-category-label"
                  aria-describedby={errors.categoryId ? 'register-category-error' : 'register-category-help'}
                >
                  {categories.map((categoria) => (
                    <label className="auth-category" key={categoria.id}>
                      <input
                        className="auth-category-input"
                        type="radio"
                        name="category"
                        value={categoria.id}
                        checked={categoryId === String(categoria.id)}
                        onChange={() => {
                          setCategoryId(String(categoria.id));
                          limpiarError('categoryId');
                        }}
                        disabled={busy}
                      />
                      <span className="auth-category-content">
                        <span className="auth-category-icon" aria-hidden="true">
                          <FontAwesomeIcon icon={iconoCategoria(categoria.nombre)} />
                        </span>
                        <span className="auth-category-label">{categoria.nombre}</span>
                      </span>
                    </label>
                  ))}
                </div>
              ) : (
                <AuthAlert tone="error">
                  No hay categorías disponibles. Reintenta en unos momentos.
                </AuthAlert>
              )}
              {errors.categoryId ? (
                <p className="auth-field-error" id="register-category-error" role="alert">{errors.categoryId}</p>
              ) : (
                <p className="auth-field-hint" id="register-category-help">Elige la que mejor describa tu negocio.</p>
              )}
            </div>

            <div className="auth-actions">
              <button
                className="auth-secondary"
                type="button"
                onClick={() => {
                  setAlert(null);
                  setStep('cuenta');
                }}
                disabled={busy}
              >
                Atrás
              </button>
              <AuthSubmit
                loading={busy}
                loadingLabel="Creando cuenta…"
                disabled={categoriesLoading || !categories?.length}
              >
                Crear cuenta
              </AuthSubmit>
            </div>
          </form>
        </AuthPanel>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout>
      <AuthPanel
        title={esInvitacion ? 'Crea tu cuenta para unirte' : 'Crea tu cuenta'}
        description={esInvitacion
          ? 'Usa el mismo correo al que se envió la invitación. No crearás un negocio nuevo.'
          : 'Empieza con tu cuenta de propietario. En el siguiente paso registramos tu negocio.'}
        progress={{ steps, current: currentStep, label: 'Progreso del registro' }}
        footer={footer}
      >
        {alert ? <AuthAlert tone="error">{alert}</AuthAlert> : null}
        <form className="auth-form" onSubmit={avanzarDesdeCuenta} noValidate>
          <AuthField
            id="register-name"
            name="name"
            ref={nameRef}
            label="Nombre completo"
            autoComplete="name"
            placeholder="Ana Martínez"
            maxLength={200}
            value={fullName}
            onChange={(event) => {
              setFullName(event.target.value);
              limpiarError('fullName');
            }}
            error={errors.fullName}
            leadingIcon={<FontAwesomeIcon icon={faUser} />}
            disabled={busy}
          />
          <AuthField
            id="register-email"
            name="email"
            ref={emailRef}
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
              limpiarError('email');
            }}
            error={errors.email}
            leadingIcon={<FontAwesomeIcon icon={faEnvelope} />}
            disabled={busy}
          />
          <AuthPasswordField
            id="register-password"
            name="password"
            ref={passwordRef}
            label="Contraseña"
            autoComplete="new-password"
            placeholder="Crea una contraseña"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
              limpiarError('password');
            }}
            error={errors.password}
            hint={`Mínimo ${PASSWORD_MIN_LENGTH} caracteres. Puedes usar una frase fácil de recordar.`}
            leadingIcon={<FontAwesomeIcon icon={faLock} />}
            disabled={busy}
          />
          <AuthCheckbox
            id="register-terms"
            checked={accepted}
            onChange={(value) => {
              setAccepted(value);
              limpiarError('terms');
            }}
            error={errors.terms}
          >
            Acepto los términos, la política de privacidad y el tratamiento de datos.
          </AuthCheckbox>
          <AuthSubmit
            loading={busy && esInvitacion}
            loadingLabel="Creando cuenta…"
            disabled={busy || googleBusy}
          >
            {esInvitacion ? 'Crear cuenta' : 'Continuar'}
          </AuthSubmit>
        </form>
        <GoogleSignInButton busy={googleBusy} disabled={busy} onPress={registerWithGoogle} />
      </AuthPanel>
    </AuthLayout>
  );
}
