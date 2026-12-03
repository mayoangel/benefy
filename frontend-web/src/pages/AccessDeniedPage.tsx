import { Link, Navigate } from 'react-router-dom';

import { useAuth } from '../auth/AuthProvider.tsx';
import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthStatus } from '../components/auth/AuthFeedback.tsx';

export default function AccessDeniedPage() {
  const { context, needsProfile, signOut, loading } = useAuth();

  if (loading) {
    return (
      <AuthLayout>
        <AuthPanel title="Revisando tu cuenta" description="Estamos comprobando tus accesos.">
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
    return <Navigate to="/portal" replace />;
  }

  return (
    <AuthLayout>
      <AuthPanel
        title="Tu cuenta no tiene un negocio asociado"
        description="El portal web está diseñado para dueños, supervisores y empleados de un negocio."
        footer={(
          <button className="auth-link" type="button" onClick={() => void signOut()}>
            Cerrar sesión
          </button>
        )}
      >
        <AuthStatus tone="info" title="Necesitas acceso a un negocio">
          <p>
            Puedes registrar tu propio negocio o pedir una invitación al equipo
            del negocio al que quieres entrar.
          </p>
          <div className="auth-status-actions">
            <Link className="auth-submit" to="/registrar-negocio">
              Registrar mi negocio
            </Link>
          </div>
        </AuthStatus>
      </AuthPanel>
    </AuthLayout>
  );
}
