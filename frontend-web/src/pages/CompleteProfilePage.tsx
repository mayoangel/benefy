import { FormEvent, useRef, useState } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faUser } from '@fortawesome/free-solid-svg-icons';

import { useAuth } from '../auth/AuthProvider.tsx';
import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthField } from '../components/auth/AuthFields.tsx';
import { AuthAlert, AuthSubmit } from '../components/auth/AuthFeedback.tsx';
import { safeReturnPath } from '../lib/navigation.ts';
import { splitFullName } from '../lib/authValidation.ts';

export default function CompleteProfilePage() {
  const {
    createProfile,
    needsProfile,
    context,
    session,
    signOut,
  } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const next = safeReturnPath(searchParams.get('next'));
  const metadata = session?.user.user_metadata ?? {};
  const nombreMetadata = typeof metadata.benefy_nombre_completo === 'string'
    ? metadata.benefy_nombre_completo
    : typeof metadata.nombre_completo === 'string'
      ? metadata.nombre_completo
      : '';
  const inicial = splitFullName(nombreMetadata);
  const [nombre, setNombre] = useState(inicial.nombre);
  const [apellido, setApellido] = useState(inicial.apellido);
  const [errors, setErrors] = useState<{ nombre?: string; apellido?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nombreRef = useRef<HTMLInputElement>(null);
  const apellidoRef = useRef<HTMLInputElement>(null);

  if (!needsProfile && context) {
    return <Navigate to={next ?? '/portal'} replace />;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const nextErrors: { nombre?: string; apellido?: string } = {};
    if (!nombre.trim()) nextErrors.nombre = 'Ingresa tu nombre.';
    if (!apellido.trim()) nextErrors.apellido = 'Ingresa tu apellido.';
    setErrors(nextErrors);
    setError(null);
    if (Object.keys(nextErrors).length > 0) {
      if (nextErrors.nombre) nombreRef.current?.focus();
      else apellidoRef.current?.focus();
      return;
    }
    setBusy(true);
    try {
      const updated = await createProfile(nombre.trim(), apellido.trim());
      navigate(
        next ?? (
          updated?.es_admin_sistema
            ? '/portal/admin'
            : updated?.membresias[0]
              ? `/portal/negocio/${updated.membresias[0].negocio.id}`
              : '/acceso-restringido'
        ),
        { replace: true },
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No pudimos crear tu perfil.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <AuthPanel
        title="Completa tu perfil"
        description="Usaremos tu nombre para identificarte ante los negocios."
        footer={(
          <button
            className="auth-link"
            type="button"
            onClick={() => void signOut()}
          >
            Cerrar sesión
          </button>
        )}
      >
        {error ? <AuthAlert tone="error">{error}</AuthAlert> : null}
        <form className="auth-form" onSubmit={submit} noValidate>
          <AuthField
            id="profile-name"
            name="nombre"
            ref={nombreRef}
            label="Nombre"
            autoComplete="given-name"
            placeholder="Ana"
            value={nombre}
            onChange={(event) => {
              setNombre(event.target.value);
              if (errors.nombre) setErrors((current) => ({ ...current, nombre: undefined }));
            }}
            error={errors.nombre}
            leadingIcon={<FontAwesomeIcon icon={faUser} />}
            disabled={busy}
          />
          <AuthField
            id="profile-lastname"
            name="apellido"
            ref={apellidoRef}
            label="Apellido"
            autoComplete="family-name"
            placeholder="Martínez"
            value={apellido}
            onChange={(event) => {
              setApellido(event.target.value);
              if (errors.apellido) setErrors((current) => ({ ...current, apellido: undefined }));
            }}
            error={errors.apellido}
            leadingIcon={<FontAwesomeIcon icon={faUser} />}
            disabled={busy}
          />
          <AuthSubmit loading={busy} loadingLabel="Guardando…">
            Continuar
          </AuthSubmit>
        </form>
      </AuthPanel>
    </AuthLayout>
  );
}
