import { useEffect, useState } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom';

import { useAuth } from '../auth/AuthProvider.tsx';
import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthAlert, AuthStatus } from '../components/auth/AuthFeedback.tsx';
import { ApiError, api } from '../lib/api.ts';
import { nombreRol } from '../lib/portal.ts';
import type { InvitacionResumen } from '../lib/types.ts';

const ESTADOS: Record<string, string> = {
  pendiente: 'Pendiente',
  aceptada: 'Aceptada',
  revocada: 'Revocada',
  expirada: 'Expirada',
};

function estadoClase(estado: string) {
  if (estado === 'pendiente') return '';
  if (estado === 'aceptada') return ' is-active';
  return ' is-muted';
}

export default function InvitationPage() {
  const { token = '' } = useParams();
  const {
    loading,
    needsProfile,
    refreshContext,
    signOut,
  } = useAuth();
  const navigate = useNavigate();
  const [invitacion, setInvitacion] = useState<InvitacionResumen | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorCodigo, setErrorCodigo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [aceptada, setAceptada] = useState(false);
  const [cargando, setCargando] = useState(true);
  const next = `/invitacion/${encodeURIComponent(token)}`;
  const loginPath = `/login?next=${encodeURIComponent(next)}`;

  useEffect(() => {
    if (loading || needsProfile) return;
    let activo = true;
    api.getInvitation(token)
      .then((datos) => {
        if (activo) setInvitacion(datos);
      })
      .catch((err) => {
        if (!activo) return;
        setError(
          err instanceof Error ? err.message : 'No se pudo cargar la invitación.',
        );
        setErrorCodigo(err instanceof ApiError ? err.codigo ?? null : null);
      })
      .finally(() => {
        if (activo) setCargando(false);
      });
    return () => {
      activo = false;
    };
  }, [loading, needsProfile, token]);

  if (loading) {
    return (
      <AuthLayout>
        <AuthPanel title="Revisando invitación" description="Estamos validando el enlace.">
          <AuthStatus tone="info" title="Un momento…">
            <p>Estamos comprobando los datos de la invitación.</p>
          </AuthStatus>
        </AuthPanel>
      </AuthLayout>
    );
  }
  if (needsProfile) {
    return <Navigate to={`/completar-perfil?next=${encodeURIComponent(next)}`} replace />;
  }
  if (cargando) {
    return (
      <AuthLayout>
        <AuthPanel title="Revisando invitación" description="Estamos validando el enlace.">
          <AuthStatus tone="info" title="Un momento…">
            <p>Estamos comprobando los datos de la invitación.</p>
          </AuthStatus>
        </AuthPanel>
      </AuthLayout>
    );
  }

  async function aceptar() {
    setBusy(true);
    setError(null);
    try {
      const resultado = await api.acceptInvitation(token);
      setAceptada(true);
      await refreshContext();
      navigate(`/portal/negocio/${resultado.negocio_id}`, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo aceptar la invitación.');
    } finally {
      setBusy(false);
    }
  }

  async function cambiarCuenta() {
    await signOut();
    navigate(loginPath, { replace: true });
  }

  if (error && !invitacion) {
    return (
      <AuthLayout>
        <AuthPanel
          title={errorCodigo === 'correo_no_coincide'
            ? 'Esta invitación es para otro correo'
            : 'No pudimos abrir la invitación'}
          description={errorCodigo === 'correo_no_coincide'
            ? 'La cuenta con la que iniciaste sesión no coincide con la persona invitada.'
            : 'El enlace puede haber vencido o la invitación ya no está disponible.'}
          footer={<Link to="/portal">Ir al portal</Link>}
        >
          <AuthStatus tone="error" title="No pudimos verificar la invitación">
            <p>{error}</p>
            <div className="auth-status-actions">
              {errorCodigo === 'correo_no_coincide' ? (
                <button className="auth-submit" type="button" onClick={() => void cambiarCuenta()}>
                  Usar otra cuenta
                </button>
              ) : (
                <Link className="auth-submit" to="/portal">Volver al portal</Link>
              )}
            </div>
          </AuthStatus>
          </AuthPanel>
      </AuthLayout>
    );
  }

  if (!invitacion) return null;

  const pendiente = invitacion.estado === 'pendiente';

  return (
    <AuthLayout>
      <AuthPanel
        title={pendiente ? `Únete a ${invitacion.negocio.nombre}` : 'Invitación no disponible'}
        description={pendiente
          ? 'Revisa los datos antes de aceptar. El acceso se activa al confirmar.'
          : 'Esta invitación ya no está pendiente.'}
        footer={(
          <>
            <Link to="/portal">Ir al portal</Link>
            {' · '}
            <button className="auth-link" type="button" onClick={() => void cambiarCuenta()}>
              Cerrar sesión
            </button>
          </>
        )}
      >
        {error ? <AuthAlert tone="error">{error}</AuthAlert> : null}

        <dl className="auth-summary">
          <div>
            <dt>Negocio</dt>
            <dd>{invitacion.negocio.nombre}</dd>
          </div>
          <div>
            <dt>Rol</dt>
            <dd>{nombreRol(invitacion.rol_comercio)}</dd>
          </div>
          <div>
            <dt>Sucursal</dt>
            <dd>{invitacion.sucursal?.nombre ?? 'Todo el negocio'}</dd>
          </div>
          <div>
            <dt>Estado</dt>
            <dd>
              <span className={`auth-invite-status${estadoClase(invitacion.estado)}`}>
                {ESTADOS[invitacion.estado] ?? invitacion.estado}
              </span>
            </dd>
          </div>
          <div>
            <dt>Expira</dt>
            <dd>
              {new Intl.DateTimeFormat('es-MX', {
                dateStyle: 'medium',
                timeStyle: 'short',
              }).format(new Date(invitacion.fecha_expiracion))}
            </dd>
          </div>
          {invitacion.creada_por_correo ? (
            <div>
              <dt>Invitó</dt>
              <dd>{invitacion.creada_por_correo}</dd>
            </div>
          ) : null}
        </dl>

        {pendiente ? (
          <div className="auth-form">
            <button
              className="auth-submit"
              type="button"
              onClick={() => void aceptar()}
              disabled={busy}
              aria-busy={busy || undefined}
            >
              {busy ? <span className="auth-spinner" aria-hidden="true" /> : null}
              <span>{busy ? 'Aceptando…' : 'Aceptar invitación'}</span>
            </button>
          </div>
        ) : (
          <AuthStatus
            tone={aceptada || invitacion.estado === 'aceptada' ? 'success' : 'info'}
            title={aceptada || invitacion.estado === 'aceptada'
              ? 'Tu acceso ya está activo'
              : 'La invitación ya no está disponible'}
          >
            <p>
              {aceptada || invitacion.estado === 'aceptada'
                ? 'Puedes entrar al portal y empezar a operar.'
                : 'Solicita una nueva invitación al negocio para volver a intentarlo.'}
            </p>
          </AuthStatus>
        )}
      </AuthPanel>
    </AuthLayout>
  );
}
