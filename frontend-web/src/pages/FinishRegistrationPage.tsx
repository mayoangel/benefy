import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';

import { useAuth } from '../auth/AuthProvider.tsx';
import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthStatus, AuthSubmit } from '../components/auth/AuthFeedback.tsx';
import { portalDestination } from '../lib/portal.ts';

export default function FinishRegistrationPage() {
  const {
    context,
    loading,
    needsProfile,
    onboardingError,
    retryOnboarding,
    signOut,
  } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);

  if (loading) {
    return (
      <AuthLayout>
        <AuthPanel title="Preparando tu negocio" description="Estamos terminando de crear tu espacio.">
          <AuthStatus tone="info" title="Un momento…">
            <p>No cierres esta pestaña.</p>
          </AuthStatus>
        </AuthPanel>
      </AuthLayout>
    );
  }
  if (needsProfile) {
    return <Navigate to="/completar-perfil" replace />;
  }
  if (context?.puede_portal) {
    return <Navigate to={portalDestination(context)} replace />;
  }

  async function reintentar() {
    setBusy(true);
    try {
      const actualizado = await retryOnboarding();
      if (actualizado?.puede_portal) {
        navigate(portalDestination(actualizado), { replace: true });
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <AuthPanel
        title="No pudimos terminar de crear tu negocio"
        description="Tu cuenta y los datos del registro siguen guardados. Puedes reintentar sin volver a registrarte ni capturar el formulario otra vez."
        footer={(
          <>
            <button className="auth-link" type="button" onClick={() => void signOut()}>
              Cerrar sesión
            </button>
            {' · '}
            <Link to="/login">Volver a iniciar sesión</Link>
          </>
        )}
      >
        <AuthStatus tone="error" title="El negocio no se creó">
          <p>{onboardingError ?? 'No se pudo completar la operación.'}</p>
          <div className="auth-status-actions">
            <AuthSubmit
              type="button"
              loading={busy}
              loadingLabel="Reintentando…"
              onClick={() => void reintentar()}
            >
              Reintentar
            </AuthSubmit>
          </div>
        </AuthStatus>
      </AuthPanel>
    </AuthLayout>
  );
}
