import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';

import { useAuth } from '../../auth/AuthProvider.tsx';
import { api } from '../../lib/api.ts';
import { membresiaDelNegocio } from '../../lib/portal.ts';
import type {
  OnboardingTask,
  OnboardingTaskKey,
  PrimerosPasos,
  SucursalResumen,
} from '../../lib/types.ts';
import { PortalIcon } from './PortalUI.tsx';

const BranchQRDialog = lazy(() => import('./BranchQRDialog.tsx'));

type TaskDefinition = {
  title: string;
  description: string;
  action: string;
  route: string;
  icon: string;
};

const TASKS: Record<OnboardingTaskKey, TaskDefinition> = {
  informacion: {
    title: 'Completa la información de tu negocio',
    description: 'Agrega dirección y teléfono para que tus clientes te encuentren.',
    action: 'Completar datos',
    route: 'configuracion',
    icon: 'configuracion',
  },
  sucursal: {
    title: 'Registra tu primera sucursal',
    description: 'Cada sucursal tiene su propio QR y su actividad.',
    action: 'Crear sucursal',
    route: 'sucursales',
    icon: 'sucursales',
  },
  programa: {
    title: 'Configura tu programa de fidelización',
    description: 'Activa puntos o una tarjeta de sellos.',
    action: 'Configurar programa',
    route: 'puntos',
    icon: 'puntos',
  },
  recompensa: {
    title: 'Crea tu primera recompensa',
    description: 'Define el beneficio que podrán canjear tus clientes.',
    action: 'Crear recompensa',
    route: 'recompensas',
    icon: 'recompensas',
  },
  visita: {
    title: 'Registra tu primera visita válida',
    description: 'Comparte el QR de tu sucursal y explica cómo registrar una visita.',
    action: 'Ver QR',
    route: 'sucursales',
    icon: 'qr',
  },
};

function leerPreferencia(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === '1';
  } catch {
    return false;
  }
}

function guardarPreferencia(key: string, hidden: boolean) {
  try {
    if (hidden) window.localStorage.setItem(key, '1');
    else window.localStorage.removeItem(key);
  } catch {
    // El navegador puede bloquear localStorage; el progreso sigue en servidor.
  }
}

export default function OnboardingChecklist({
  businessId,
  businessName,
}: {
  businessId: number;
  businessName: string;
}) {
  const { context, session } = useAuth();
  const membresia = membresiaDelNegocio(context, businessId);
  const esDueno = membresia?.rol_comercio === 'dueno';
  const storageKey = session?.user.id
    ? `benefy.onboarding.${session.user.id}.${businessId}`
    : null;
  const [progress, setProgress] = useState<PrimerosPasos | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [hidden, setHidden] = useState(() => (storageKey ? leerPreferencia(storageKey) : false));
  const [reloadToken, setReloadToken] = useState(0);
  const [qrBranch, setQrBranch] = useState<SucursalResumen | null>(null);
  const [qrLoading, setQrLoading] = useState(false);
  const [qrError, setQrError] = useState<string | null>(null);

  const branch = useMemo(
    () => context?.sucursales.find(
      (sucursal) => sucursal.negocio === businessId && sucursal.status,
    ) ?? null,
    [businessId, context],
  );

  useEffect(() => {
    if (!storageKey) {
      setHidden(false);
      return;
    }
    setHidden(leerPreferencia(storageKey));
  }, [storageKey]);

  useEffect(() => {
    if (!esDueno) return;
    let active = true;
    setLoading(true);
    setError(null);
    api.getOnboardingProgress(businessId)
      .then((data) => {
        if (!active) return;
        if (!data || !Array.isArray(data.tareas)) {
          throw new Error('La respuesta de primeros pasos no es válida.');
        }
        setProgress(data);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'No pudimos cargar tus primeros pasos.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [businessId, esDueno, reloadToken]);

  function ocultar() {
    setHidden(true);
    if (storageKey) guardarPreferencia(storageKey, true);
  }

  function mostrar() {
    setHidden(false);
    if (storageKey) guardarPreferencia(storageKey, false);
  }

  function tareaCompleta(tarea: OnboardingTask) {
    return tarea.completada;
  }

  async function abrirQr(sucursal: { id: number }) {
    if (qrLoading) return;
    setQrLoading(true);
    setQrError(null);
    try {
      const detalle = await api.getBranchDetail(sucursal.id);
      setQrBranch(detalle);
    } catch (err) {
      setQrError(
        err instanceof Error ? err.message : 'No pudimos abrir el QR de la sucursal.',
      );
    } finally {
      setQrLoading(false);
    }
  }

  function accionTarea(tarea: OnboardingTask) {
    const definition = TASKS[tarea.clave];
    if (!tarea.disponible) {
      return (
        <Link className="portal-onboarding-action" to={`/portal/negocio/${businessId}/suscripcion`}>
          Ver planes
        </Link>
      );
    }
    if (tarea.clave === 'visita') {
      if (branch) {
        return (
          <button
            className="portal-onboarding-action"
            type="button"
            onClick={() => void abrirQr(branch)}
            disabled={qrLoading}
          >
            {qrLoading ? 'Abriendo…' : 'Ver QR'}
          </button>
        );
      }
      return (
        <Link className="portal-onboarding-action" to={`/portal/negocio/${businessId}/sucursales`}>
          Crear sucursal
        </Link>
      );
    }
    return (
      <Link
        className="portal-onboarding-action"
        to={`/portal/negocio/${businessId}/${definition.route}`}
      >
        {definition.action}
      </Link>
    );
  }

  if (!esDueno) return null;

  const tareasDisponibles = progress?.tareas.filter((tarea) => tarea.disponible) ?? [];
  if (tareasDisponibles.length > 0 && tareasDisponibles.every((tarea) => tarea.completada)) {
    return null;
  }

  if (hidden) {
    return (
      <>
        <button className="portal-onboarding-resume" type="button" onClick={mostrar}>
          <span className="portal-onboarding-resume-icon" aria-hidden="true">
            <PortalIcon name="inicio" />
          </span>
          <strong>Primeros pasos</strong>
          <span className="portal-onboarding-resume-count">
            {loading || !progress
              ? 'Ver guía'
              : `${progress.completadas} de ${progress.disponibles || progress.total}`}
          </span>
          <PortalIcon name="chevron" />
        </button>
        {qrBranch ? (
          <Suspense fallback={null}>
            <BranchQRDialog
              branch={qrBranch}
              businessName={businessName}
              onClose={() => setQrBranch(null)}
            />
          </Suspense>
        ) : null}
      </>
    );
  }

  if (loading && !progress) {
    return (
      <section className="portal-onboarding is-loading" aria-busy="true">
        <div className="portal-onboarding-head">
          <span className="portal-onboarding-icon" aria-hidden="true">
            <PortalIcon name="inicio" />
          </span>
          <div className="portal-onboarding-copy">
            <h2>Prepara tu negocio para recibir visitas</h2>
            <p>Cargando tus primeros pasos…</p>
          </div>
        </div>
        <div className="portal-onboarding-bar is-loading" aria-hidden="true" />
      </section>
    );
  }

  if (error && !progress) {
    return (
      <section className="portal-onboarding is-error" aria-labelledby="onboarding-error-title">
        <div className="portal-onboarding-head">
          <span className="portal-onboarding-icon" aria-hidden="true">
            <PortalIcon name="inicio" />
          </span>
          <div className="portal-onboarding-copy">
            <h2 id="onboarding-error-title">Primeros pasos</h2>
            <p>No pudimos cargar tu guía de inicio.</p>
          </div>
          <button
            className="portal-onboarding-hide"
            type="button"
            onClick={() => setReloadToken((value) => value + 1)}
          >
            Reintentar
          </button>
        </div>
      </section>
    );
  }

  if (!progress) return null;

  const total = progress.disponibles || progress.total;
  const porcentaje = Math.max(0, Math.min(100, progress.porcentaje));
  const visitaBranch = branch;

  return (
    <>
      <section className="portal-onboarding" aria-labelledby={`onboarding-${businessId}-title`}>
        <div className="portal-onboarding-head">
          <span className="portal-onboarding-icon" aria-hidden="true">
            <PortalIcon name="inicio" />
          </span>
          <div className="portal-onboarding-copy">
            <h2 id={`onboarding-${businessId}-title`}>Prepara tu negocio para recibir visitas</h2>
            <p>Completa estos pasos para dejar tu programa listo para operar.</p>
          </div>
          <div className="portal-onboarding-progress" aria-live="polite">
            <strong>{progress.completadas} de {total}</strong>
            <span>completados</span>
          </div>
          <button
            className="portal-onboarding-hide"
            type="button"
            onClick={ocultar}
            aria-label="Ocultar primeros pasos"
            aria-expanded="true"
          >
            <PortalIcon name="chevron" />
          </button>
        </div>
        <div
          className="portal-onboarding-bar"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={porcentaje}
          aria-label="Progreso de primeros pasos"
        >
          <span style={{ width: `${porcentaje}%` }} />
        </div>
        <ul className="portal-onboarding-tasks">
          {progress.tareas.map((tarea) => {
            const definition = TASKS[tarea.clave];
            const completada = tareaCompleta(tarea);
            const descripcion = tarea.clave === 'visita'
              ? (visitaBranch
                  ? `Comparte el QR de ${visitaBranch.nombre}. La tarea se completa con la primera visita válida.`
                  : 'Primero registra una sucursal para obtener su QR.')
              : definition.description;
            return (
              <li
                className={`portal-onboarding-task${completada ? ' is-done' : ''}${!tarea.disponible ? ' is-unavailable' : ''}`}
                key={tarea.clave}
              >
                <span className="portal-onboarding-check" aria-hidden="true">
                  {completada ? <PortalIcon name="check" /> : <span />}
                </span>
                <div className="portal-onboarding-task-copy">
                  <strong>{definition.title}</strong>
                  <span className="portal-sr-only">
                    {completada ? 'Completado' : 'Pendiente'}
                  </span>
                  <p>{descripcion}</p>
                  {!tarea.disponible ? <small>Disponible en un plan superior.</small> : null}
                </div>
                {accionTarea(tarea)}
              </li>
            );
          })}
        </ul>
        {qrError ? <p className="portal-onboarding-qr-error" role="alert">{qrError}</p> : null}
      </section>
      {qrBranch ? (
        <Suspense fallback={null}>
          <BranchQRDialog
            branch={qrBranch}
            businessName={businessName}
            onClose={() => setQrBranch(null)}
          />
        </Suspense>
      ) : null}
    </>
  );
}
