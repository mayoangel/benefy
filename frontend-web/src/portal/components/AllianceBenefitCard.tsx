import type { RecompensaAlianza } from '../../lib/types.ts';

const FRECUENCIAS: Record<string, string> = {
  unica: 'Una sola vez por cliente',
  por_visita: 'Cada visita válida',
  semanal: 'Una vez por semana',
  mensual: 'Una vez por mes',
};

const APROBACIONES: Record<string, string> = {
  pendiente: 'Esperando aprobación',
  aprobada: 'Aprobado',
  rechazada: 'Rechazado',
  revocada: 'Revocado',
};

function fecha(value: string | null) {
  if (!value) return null;
  return new Date(value).toLocaleDateString('es-MX', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

function tipoBeneficio(recompensa: RecompensaAlianza) {
  if (recompensa.tipo === 'gratis') return 'Gratis';
  if (recompensa.tipo === 'descuento') return `${recompensa.descuento}% de descuento`;
  return `$${recompensa.descuento} de descuento`;
}

export default function AllianceBenefitCard({
  recompensa,
  negocioNombre,
  aliadoNombre,
  esPropio,
  busy,
  onEdit,
  onToggle,
  onApprove,
  onReject,
  onRevoke,
}: {
  recompensa: RecompensaAlianza;
  negocioNombre: string;
  aliadoNombre: string;
  esPropio: boolean;
  busy: boolean;
  onEdit?: () => void;
  onToggle?: () => void;
  onApprove?: () => void;
  onReject?: () => void;
  onRevoke?: () => void;
}) {
  const esVisita = recompensa.modalidad_alianza === 'visita';
  const esPuntos = recompensa.modalidad_alianza === 'puntos';
  const aprobacion = recompensa.aprobacion_fuente;
  const esPendiente = aprobacion === 'pendiente';
  const esAprobada = aprobacion === 'aprobada';
  const puedeAprobar = !esPropio && esPuntos && esPendiente && recompensa.negocio_fuente !== null;
  const puedeRevocar = !esPropio && esPuntos && esAprobada;
  const vigencia = recompensa.fecha_expiracion
    ? `Hasta ${fecha(recompensa.fecha_expiracion)}`
    : recompensa.vigencia_dias
      ? `${recompensa.vigencia_dias} días desde que se obtiene`
      : 'Sin vigencia configurada';
  const canje = recompensa.ambito_canje === 'seleccionadas'
    ? 'Solo en sucursales autorizadas'
    : `En todas las sucursales activas de ${negocioNombre}`;
  const requisito = esVisita
    ? `Se obtiene al visitar ${aliadoNombre}. No cuesta puntos.`
    : esPuntos
      ? `${recompensa.costo_desbloqueo} puntos de ${aliadoNombre}.`
      : 'Beneficio de alianza con las condiciones originales.';

  return (
    <li className={`portal-alliance-benefit${recompensa.status ? '' : ' is-inactive'}`}>
      <div className="portal-alliance-benefit-copy">
        <div className="portal-alliance-benefit-title">
          <strong>{recompensa.titulo}</strong>
          <span className={recompensa.status ? 'portal-badge is-on' : 'portal-badge'}>
            {recompensa.status ? 'Activo' : 'Inactivo'}
          </span>
          {esVisita ? <span className="portal-badge is-on">Por visita</span> : null}
          {esPuntos ? <span className="portal-badge is-soon">Con puntos</span> : null}
          {aprobacion !== 'no_requerida' ? (
            <span className={`portal-badge${esAprobada ? ' is-on' : esPendiente ? ' is-soon' : ' is-danger'}`}>
              {APROBACIONES[aprobacion] ?? aprobacion}
            </span>
          ) : null}
        </div>
        <p>{recompensa.descripcion}</p>
        <dl className="portal-alliance-benefit-details">
          <div><dt>Qué obtiene</dt><dd>{tipoBeneficio(recompensa)}</dd></div>
          <div><dt>Cómo se obtiene</dt><dd>{requisito}</dd></div>
          <div><dt>Vigencia</dt><dd>{vigencia}</dd></div>
          <div><dt>Frecuencia</dt><dd>{FRECUENCIAS[recompensa.frecuencia_obtencion] ?? 'Una sola vez por cliente'}</dd></div>
          <div><dt>Se canjea</dt><dd>{canje}</dd></div>
          {recompensa.cantidad_disponible !== null ? (
            <div><dt>Stock</dt><dd>{recompensa.cantidad_disponible} disponibles</dd></div>
          ) : null}
        </dl>
        <small className="portal-muted">
          {esPropio
            ? `Ofrecido por tu negocio para clientes de ${aliadoNombre}.`
            : `Ofrecido por ${negocioNombre} para tus clientes.`}
          {esPuntos ? ` Los puntos se descuentan de ${aliadoNombre}.` : ''}
        </small>
      </div>
      <div className="portal-alliance-benefit-side">
        {esPendiente && !esPropio ? (
          <p className="portal-muted">Revisa las condiciones antes de aprobar.</p>
        ) : null}
        <div className="portal-alliance-benefit-actions">
          {esPropio && onEdit ? (
            <button type="button" className="portal-row-action" onClick={onEdit} disabled={busy}>
              Editar
            </button>
          ) : null}
          {esPropio && onToggle ? (
            <button type="button" className="portal-row-action" onClick={onToggle} disabled={busy}>
              {recompensa.status ? 'Desactivar' : 'Activar'}
            </button>
          ) : null}
          {puedeAprobar && onApprove ? (
            <button type="button" className="portal-row-action" onClick={onApprove} disabled={busy}>
              Aprobar
            </button>
          ) : null}
          {puedeAprobar && onReject ? (
            <button type="button" className="portal-row-action" onClick={onReject} disabled={busy}>
              Rechazar
            </button>
          ) : null}
          {puedeRevocar && onRevoke ? (
            <button type="button" className="portal-row-action" onClick={onRevoke} disabled={busy}>
              Revocar autorización
            </button>
          ) : null}
        </div>
      </div>
    </li>
  );
}
