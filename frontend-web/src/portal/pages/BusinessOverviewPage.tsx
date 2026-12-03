import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom';

import { useAuth } from '../../auth/AuthProvider.tsx';
import { api } from '../../lib/api.ts';
import { planLabel } from '../../lib/planLabels.ts';
import { membresiaDelNegocio, nombreRol } from '../../lib/portal.ts';
import type {
  ActividadReciente,
  AlianzaResumen,
  MetricasPortal,
  NegocioDetalle,
} from '../../lib/types.ts';
import { PortalError, PortalLoading } from '../components/PortalState.tsx';
import { TopRewardsChart, VisitsTrendChart } from '../components/BusinessCharts.tsx';
import OnboardingChecklist from '../components/OnboardingChecklist.tsx';

const PlanPanel = lazy(() => import('../components/PlanPanel.tsx'));
import { PortalIcon, PortalMetric } from '../components/PortalUI.tsx';
import { usePlan } from '../hooks/usePlan.ts';
import { useRequestGuard } from '../hooks/useRequestGuard.ts';

function valor(valor: number | null) {
  return valor === null ? '—' : new Intl.NumberFormat('es-MX').format(valor);
}

function porcentaje(valor: number | null) {
  return valor === null
    ? '—'
    : `${new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 }).format(valor)}%`;
}

type PeriodoRapido = 'hoy' | '7dias' | '30dias' | 'mes' | null;

function fechaLocalActual() {
  const fecha = new Date();
  fecha.setMinutes(fecha.getMinutes() - fecha.getTimezoneOffset());
  return fecha.toISOString().slice(0, 10);
}

function moverFecha(fecha: string, dias: number) {
  const resultado = new Date(`${fecha}T00:00:00Z`);
  resultado.setUTCDate(resultado.getUTCDate() + dias);
  return resultado.toISOString().slice(0, 10);
}

function tiempoDesde(timestamp: number, ahora: number) {
  const minutos = Math.max(0, Math.floor((ahora - timestamp) / 60000));
  if (minutos < 1) return 'Actualizado hace unos segundos';
  if (minutos < 60) return `Actualizado hace ${minutos} min`;
  const horas = Math.floor(minutos / 60);
  if (horas < 24) return `Actualizado hace ${horas} h`;
  const dias = Math.floor(horas / 24);
  return `Actualizado hace ${dias} día${dias === 1 ? '' : 's'}`;
}

function tiempoRelativo(fecha: string, ahora: number) {
  const timestamp = Date.parse(fecha);
  if (!Number.isFinite(timestamp)) return 'Fecha no disponible';
  const segundos = Math.round((timestamp - ahora) / 1000);
  if (Math.abs(segundos) < 60) return segundos > 0 ? 'En unos segundos' : 'Hace unos segundos';
  const unidades = [
    { segundos: 60 * 60 * 24, unidad: 'day' as const },
    { segundos: 60 * 60, unidad: 'hour' as const },
    { segundos: 60, unidad: 'minute' as const },
  ];
  const absoluto = Math.abs(segundos);
  const unidad = unidades.find((opcion) => absoluto >= opcion.segundos);
  if (!unidad) return new Intl.RelativeTimeFormat('es-MX', { numeric: 'auto' }).format(segundos, 'second');
  return new Intl.RelativeTimeFormat('es-MX', { numeric: 'auto' }).format(
    Math.round(segundos / unidad.segundos),
    unidad.unidad,
  );
}

function nombreActividad(actividad: ActividadReciente) {
  return actividad.usuario_nombre || `Cliente #${actividad.usuario}`;
}

function inicialesActividad(nombre: string) {
  return nombre.split(/\s+/).filter(Boolean).slice(0, 2).map((parte) => parte[0]).join('').toUpperCase() || 'C';
}

function accionActividad(actividad: ActividadReciente) {
  if (actividad.tipo === 'canje') {
    const beneficio = actividad.titulo_beneficio || 'una recompensa';
    if (actividad.estado === 'anulado') return `Canje anulado: ${beneficio}`;
    if (actividad.estado === 'pendiente') return `Solicitó canjear ${beneficio}`;
    if (actividad.estado === 'expirado') return `Venció la solicitud de ${beneficio}`;
    return `Canjeó ${beneficio}`;
  }
  if (actividad.tipo === 'compra') {
    const monto = actividad.monto_transaccion === null
      ? ''
      : ` por ${new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(Number(actividad.monto_transaccion))}`;
    return `Registró una compra${monto}`;
  }
  if (actividad.tipo === 'puntos') {
    const cantidad = Math.abs(actividad.cantidad ?? 0);
    if (actividad.movimiento_tipo === 'otorgado') return `Sumó ${cantidad} puntos`;
    if (actividad.movimiento_tipo === 'consumido') return `Usó ${cantidad} puntos`;
    if (actividad.movimiento_tipo === 'expirado') return `Vencieron ${cantidad} puntos`;
    const signo = (actividad.cantidad ?? 0) > 0 ? '+' : '';
    return `Ajuste de ${signo}${actividad.cantidad ?? 0} puntos`;
  }
  return actividad.estado === 'anulada' ? 'Visita anulada' : 'Realizó una visita';
}

function etiquetaEstadoActividad(estado: string) {
  const etiquetas: Record<string, string> = {
    valida: 'Válida',
    anulada: 'Anulada',
    canjeado: 'Canjeado',
    anulado: 'Anulado',
    pendiente: 'Pendiente',
    otorgado: 'Otorgado',
    consumido: 'Consumido',
    expirado: 'Expirado',
    ajuste: 'Ajuste',
  };
  return etiquetas[estado] ?? estado;
}

function claseEstadoActividad(estado: string) {
  if (['valida', 'canjeado', 'otorgado'].includes(estado)) return 'is-on';
  if (['anulada', 'anulado', 'expirado'].includes(estado)) return 'is-danger';
  if (estado === 'pendiente') return 'is-soon';
  return '';
}

function valorCsv(valor: string | number | null) {
  const texto = valor === null ? 'No disponible' : String(valor);
  return `"${texto.replace(/"/g, '""')}"`;
}

function cambioCsv(actual: number | null, anterior: number | null, diferenciaEnPuntos = false) {
  if (actual === null || anterior === null) return 'No disponible';
  if (diferenciaEnPuntos) {
    const diferencia = Math.round((actual - anterior) * 10) / 10;
    const signo = diferencia > 0 ? '+' : '';
    return `${signo}${new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 }).format(diferencia)} p.p.`;
  }
  if (anterior === 0) return actual > 0 ? 'Nuevo' : 'Sin cambio';
  const cambio = Math.round(((actual - anterior) / anterior) * 1000) / 10;
  const signo = cambio > 0 ? '+' : '';
  return `${signo}${new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 }).format(cambio)}%`;
}

function exportarMetricasCsv(metricas: MetricasPortal, negocioId: number) {
  const anterior = metricas.periodo_anterior;
  const nuevos = Math.max(0, metricas.clientes_unicos - metricas.clientes_recurrentes);
  const nuevosAnteriores = Math.max(0, anterior.clientes_unicos - anterior.clientes_recurrentes);
  const tasaCanje = metricas.cupones_emitidos
    ? metricas.cupones_canjeados / metricas.cupones_emitidos * 100
    : null;
  const tasaCanjeAnterior = anterior.cupones_emitidos
    ? anterior.cupones_canjeados / anterior.cupones_emitidos * 100
    : null;
  const usoPuntos = metricas.puntos_otorgados
    ? (metricas.puntos_consumidos ?? 0) / metricas.puntos_otorgados * 100
    : null;
  const usoPuntosAnterior = anterior.puntos_otorgados
    ? (anterior.puntos_consumidos ?? 0) / anterior.puntos_otorgados * 100
    : null;
  const filas: (string | number | null)[][] = [
    ['Métrica', 'Periodo actual', 'Periodo anterior', 'Variación'],
    ['Periodo', `${metricas.desde} a ${metricas.hasta}`, `${anterior.desde} a ${anterior.hasta}`, ''],
    ['Visitas válidas', metricas.visitas_validas, anterior.visitas_validas, cambioCsv(metricas.visitas_validas, anterior.visitas_validas)],
    ['Clientes únicos', metricas.clientes_unicos, anterior.clientes_unicos, cambioCsv(metricas.clientes_unicos, anterior.clientes_unicos)],
    ['Clientes recurrentes', metricas.clientes_recurrentes, anterior.clientes_recurrentes, cambioCsv(metricas.clientes_recurrentes, anterior.clientes_recurrentes)],
    ['Clientes nuevos', nuevos, nuevosAnteriores, cambioCsv(nuevos, nuevosAnteriores)],
    ['Cupones emitidos', metricas.cupones_emitidos, anterior.cupones_emitidos, cambioCsv(metricas.cupones_emitidos, anterior.cupones_emitidos)],
    ['Cupones canjeados', metricas.cupones_canjeados, anterior.cupones_canjeados, cambioCsv(metricas.cupones_canjeados, anterior.cupones_canjeados)],
    ['Tasa canjes/emitidos', tasaCanje === null ? null : `${porcentaje(tasaCanje)}`, tasaCanjeAnterior === null ? null : `${porcentaje(tasaCanjeAnterior)}`, cambioCsv(tasaCanje, tasaCanjeAnterior, true)],
    ['Puntos otorgados', metricas.puntos_otorgados, anterior.puntos_otorgados, cambioCsv(metricas.puntos_otorgados, anterior.puntos_otorgados)],
    ['Puntos consumidos', metricas.puntos_consumidos, anterior.puntos_consumidos, cambioCsv(metricas.puntos_consumidos, anterior.puntos_consumidos)],
    ['Uso de puntos', usoPuntos === null ? null : porcentaje(usoPuntos), usoPuntosAnterior === null ? null : porcentaje(usoPuntosAnterior), cambioCsv(usoPuntos, usoPuntosAnterior, true)],
    ['Tarjetas completadas', metricas.tarjetas_completadas, anterior.tarjetas_completadas, cambioCsv(metricas.tarjetas_completadas, anterior.tarjetas_completadas)],
  ];
  const contenido = `\uFEFF${filas.map((fila) => fila.map(valorCsv).join(';')).join('\r\n')}`;
  const archivo = new Blob([contenido], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(archivo);
  const enlace = document.createElement('a');
  enlace.href = url;
  enlace.download = `metricas-negocio-${negocioId}-${metricas.desde}-${metricas.hasta}.csv`;
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function CambioPeriodo({
  actual,
  anterior,
  periodo,
  compacto = false,
}: {
  actual: number | null;
  anterior: number | null;
  periodo: string;
  compacto?: boolean;
}) {
  if (actual === null || anterior === null) return null;

  if (anterior === 0) {
    const nuevo = actual > 0;
    return (
      <span
        className={`portal-kpi-trend ${nuevo ? 'is-up' : 'is-neutral'}${compacto ? ' is-compact' : ''}`}
        title={`Comparado con ${periodo}`}
        aria-label={nuevo ? `Nuevo en el periodo; ${periodo} no tuvo registros` : `Sin actividad en ambos periodos`}
      >
        {nuevo ? <PortalIcon name="tendencia_subida" /> : null}
        <span>{nuevo ? 'Nuevo' : 'Sin cambio'}</span>
      </span>
    );
  }

  const cambio = Math.round(((actual - anterior) / anterior) * 1000) / 10;
  const direccion = cambio > 0 ? 'up' : cambio < 0 ? 'down' : 'neutral';
  const icono = cambio > 0 ? 'tendencia_subida' : cambio < 0 ? 'tendencia_bajada' : null;
  const etiqueta = `${cambio > 0 ? '+' : ''}${new Intl.NumberFormat('es-MX', {
    maximumFractionDigits: 1,
  }).format(cambio)}%`;

  return (
    <span
      className={`portal-kpi-trend is-${direccion}${compacto ? ' is-compact' : ''}`}
      title={`Comparado con ${periodo}`}
      aria-label={`${cambio > 0 ? 'Aumentó' : cambio < 0 ? 'Disminuyó' : 'Sin cambio'} ${etiqueta} respecto a ${periodo}`}
    >
      {icono ? <PortalIcon name={icono} /> : null}
      <span>{etiqueta}</span>
    </span>
  );
}

type AccesoRapido = {
  label: string;
  description: string;
  href: string;
  icon: string;
};

export default function BusinessOverviewPage() {
  const { context } = useAuth();
  const { negocioId } = useParams();
  const [searchParams] = useSearchParams();
  const id = Number(negocioId);
  const membresia = membresiaDelNegocio(context, id);
  const tituloNegocio = membresia?.negocio.nombre;
  const sucursalParam = searchParams.get('sucursal');
  const sucursalId = sucursalParam ? Number(sucursalParam) : undefined;
  const [metricas, setMetricas] = useState<MetricasPortal | null>(null);
  const { plan, reload: reloadPlan } = usePlan(id);
  const allowed = Boolean(membresia);
  const esDueno = membresia?.rol_comercio === 'dueno';
  const esSupervisor = membresia?.rol_comercio === 'supervisor';
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [desde, setDesde] = useState<string | null>(null);
  const [hasta, setHasta] = useState<string | null>(null);
  const [periodoRapido, setPeriodoRapido] = useState<PeriodoRapido>('30dias');
  const [fechaNegocio, setFechaNegocio] = useState<string | null>(null);
  const [actualizadoEn, setActualizadoEn] = useState<number | null>(null);
  const [ahora, setAhora] = useState(() => Date.now());
  const [actividadReciente, setActividadReciente] = useState<ActividadReciente[] | null>(null);
  const [actividadTotal, setActividadTotal] = useState(0);
  const [actividadBuscar, setActividadBuscar] = useState('');
  const [solicitudesPendientes, setSolicitudesPendientes] = useState<number | null>(null);
  const [actividadLoading, setActividadLoading] = useState(true);
  const [actividadError, setActividadError] = useState<string | null>(null);
  const [recursosVisuales, setRecursosVisuales] = useState<Pick<NegocioDetalle, 'logo_url' | 'banner_url'> | null>(null);
  const [recursosVisualesError, setRecursosVisualesError] = useState(false);

  const metricsGuard = useRequestGuard(Number(negocioId));
  const activityGuard = useRequestGuard(Number(negocioId));
  const brandGuard = useRequestGuard(Number(negocioId));

  useEffect(() => {
    if (!tituloNegocio) return;
    const tituloAnterior = document.title;
    document.title = `${tituloNegocio} | Benefy`;
    return () => { document.title = tituloAnterior; };
  }, [tituloNegocio]);

  useEffect(() => {
    const intervalo = window.setInterval(() => setAhora(Date.now()), 60000);
    return () => window.clearInterval(intervalo);
  }, []);

  useEffect(() => {
    if (!allowed) return;
    const vigente = brandGuard();
    setRecursosVisuales(null);
    setRecursosVisualesError(false);
    void api.getBusinessDetail(id)
      .then((negocio) => {
        if (vigente()) {
          setRecursosVisuales({
            logo_url: negocio.logo_url,
            banner_url: negocio.banner_url,
          });
        }
      })
      .catch(() => {
        if (vigente()) setRecursosVisualesError(true);
      });
  }, [brandGuard, id, allowed]);

  const cargar = useCallback(async () => {
    const vigente = metricsGuard();
    if (!allowed) return;
    if (desde && hasta && desde > hasta) {
      setLoading(false);
      setError('La fecha “Desde” no puede ser posterior a la fecha “Hasta”.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const metricasData = await api.getMetrics(id, {
        sucursal: sucursalId, desde: desde || undefined, hasta: hasta || undefined,
      });
      if (!vigente()) return;
      setMetricas(metricasData);
      setFechaNegocio((fecha) => fecha ?? metricasData.hasta);
      setActualizadoEn(Date.now());
    } catch (err) {
      if (!vigente()) return;
      setError(err instanceof Error ? err.message : 'No se pudieron cargar las métricas.');
    } finally {
      if (vigente()) setLoading(false);
    }
  }, [metricsGuard, desde, hasta, id, allowed, sucursalId]);

  const cargarActividad = useCallback(async () => {
    const vigente = activityGuard();
    if (!allowed) return;
    setActividadLoading(true);
    setActividadError(null);
    const [actividad, alianzas] = await Promise.allSettled([
      api.getBusinessActivity(id, {
        sucursal: sucursalId,
        buscar: actividadBuscar.trim() || undefined,
      }),
      esDueno && !actividadBuscar.trim()
        ? api.getAlliances(id)
        : Promise.resolve<AlianzaResumen[] | null>(null),
    ]);
    if (!vigente()) return;
    if (actividad.status === 'fulfilled') {
      setActividadReciente(actividad.value.results);
      setActividadTotal(actividad.value.count);
    } else {
      setActividadReciente(null);
      setActividadTotal(0);
      setActividadError('No se pudo cargar la actividad reciente.');
    }
    if (esDueno && alianzas.status === 'fulfilled' && alianzas.value) {
      const pendientes = alianzas.value.filter(
        (alianza) => alianza.direccion === 'recibida' && alianza.status === 'pendiente',
      ).length;
      setSolicitudesPendientes(pendientes);
    } else if (!esDueno) {
      setSolicitudesPendientes(null);
    }
    setActividadLoading(false);
  }, [activityGuard, id, allowed, esDueno, sucursalId, actividadBuscar]);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  useEffect(() => {
    const espera = window.setTimeout(() => void cargarActividad(), actividadBuscar ? 250 : 0);
    return () => window.clearTimeout(espera);
  }, [cargarActividad]);

  if (!membresia) {
    return <Navigate to="/portal" replace />;
  }

  const alcanceSucursal = metricas?.alcance === 'sucursal';
  const periodoAnterior = metricas?.periodo_anterior;
  const periodoComparado = periodoAnterior
    ? `${periodoAnterior.desde} a ${periodoAnterior.hasta}`
    : '';
  const diasDelPeriodo = metricas
    ? Math.max(1, Math.round((
      Date.parse(`${metricas.hasta}T00:00:00Z`)
      - Date.parse(`${metricas.desde}T00:00:00Z`)
    ) / 86400000) + 1)
    : 1;
  const nuevos = metricas
    ? Math.max(0, metricas.clientes_unicos - metricas.clientes_recurrentes)
    : 0;
  const porcentajeRecurrentes = metricas && metricas.clientes_unicos > 0
    ? metricas.clientes_recurrentes / metricas.clientes_unicos * 100
    : null;
  const tasaCanje = metricas?.cupones_emitidos
    ? metricas.cupones_canjeados / metricas.cupones_emitidos * 100
    : null;
  const usoPuntos = metricas?.puntos_otorgados
    ? (metricas.puntos_consumidos ?? 0) / metricas.puntos_otorgados * 100
    : null;

  function ruta(seccion: string, extra?: Record<string, string>) {
    const params = new URLSearchParams();
    if (sucursalParam) params.set('sucursal', sucursalParam);
    Object.entries(extra ?? {}).forEach(([clave, valor]) => {
      if (valor) params.set(clave, valor);
    });
    const search = params.toString();
    return `/portal/negocio/${id}/${seccion}${search ? `?${search}` : ''}`;
  }

  function seleccionarPeriodo(periodo: Exclude<PeriodoRapido, null>) {
    const fin = fechaNegocio ?? metricas?.hasta ?? fechaLocalActual();
    const inicio = periodo === 'hoy'
      ? fin
      : periodo === '7dias'
        ? moverFecha(fin, -6)
        : periodo === '30dias'
          ? moverFecha(fin, -29)
          : `${fin.slice(0, 7)}-01`;
    setPeriodoRapido(periodo);
    setDesde(inicio);
    setHasta(fin);
  }

  const accesos: AccesoRapido[] = [
    {
      label: 'Visitas',
      description: 'Consulta el historial y las validaciones recientes.',
      href: ruta('visitas'),
      icon: 'visitas',
    },
    {
      label: 'Canjes',
      description: 'Revisa cupones utilizados y operaciones del negocio.',
      href: ruta('canjes'),
      icon: 'canjes',
    },
  ];
  if (esDueno) {
    accesos.push(
      {
        label: 'Clientes',
        description: 'Identifica clientes con actividad, puntos o cupones.',
        href: ruta('clientes'),
        icon: 'clientes',
      },
      {
        label: 'Alianzas',
        description: solicitudesPendientes
          ? `${solicitudesPendientes} solicitud${solicitudesPendientes === 1 ? '' : 'es'} por revisar.`
          : 'Descubre comercios, revisa solicitudes y gestiona beneficios.',
        href: ruta('alianzas', solicitudesPendientes ? { tab: 'recibidas' } : undefined),
        icon: 'alianzas',
      },
      {
        label: 'Sucursales y QR',
        description: 'Administra sucursales y abre sus códigos QR.',
        href: ruta('sucursales'),
        icon: 'sucursales',
      },
      {
        label: 'Configuración y QR',
        description: 'Edita los datos del negocio y abre el QR general.',
        href: ruta('configuracion'),
        icon: 'configuracion',
      },
      {
        label: 'Plan y facturación',
        description: 'Consulta límites, consumo y administra la suscripción.',
        href: ruta('suscripcion'),
        icon: 'suscripcion',
      },
    );
  } else if (esSupervisor) {
    accesos.push({
      label: 'Equipo',
      description: 'Consulta el personal y sus accesos autorizados.',
      href: ruta('equipo'),
      icon: 'equipo',
    });
  }

  return (
    <section className="portal-page">
      <OnboardingChecklist
        businessId={id}
        businessName={membresia.negocio.nombre}
      />
      <div className="portal-panel portal-period-toolbar">
        <div className="portal-period-controls">
          <div className="portal-period-presets" role="group" aria-label="Periodos rápidos">
            <span className="portal-period-label">
              <PortalIcon name="calendario" />
              <span>Periodo</span>
            </span>
            <div className="portal-period-preset-group">
              {([
                ['hoy', 'Hoy'],
                ['7dias', 'Últimos 7 días'],
                ['30dias', 'Últimos 30 días'],
                ['mes', 'Este mes'],
              ] as const).map(([periodo, etiqueta]) => (
                <button
                  key={periodo}
                  type="button"
                  className={`portal-period-preset${periodoRapido === periodo ? ' is-active' : ''}`}
                  aria-pressed={periodoRapido === periodo}
                  onClick={() => seleccionarPeriodo(periodo)}
                >
                  {etiqueta}
                </button>
              ))}
            </div>
          </div>
          <div className="portal-period-custom" role="group" aria-label="Rango personalizado">
            <div className="portal-period-date-fields">
              <label htmlFor="portal-businessoverview-from">
                <span>Desde</span>
                <input
                  id="portal-businessoverview-from"
                  name="portal-businessoverview-from"
                  type="date"
                  value={desde ?? metricas?.desde ?? ''}
                  onChange={(e) => {
                    setDesde(e.target.value);
                    setHasta((actual) => actual ?? metricas?.hasta ?? null);
                    setPeriodoRapido(null);
                  }}
                />
              </label>
              <span className="portal-period-separator" aria-hidden="true">–</span>
              <label htmlFor="portal-businessoverview-to">
                <span>Hasta</span>
                <input
                  id="portal-businessoverview-to"
                  name="portal-businessoverview-to"
                  type="date"
                  value={hasta ?? metricas?.hasta ?? ''}
                  onChange={(e) => {
                    setDesde((actual) => actual ?? metricas?.desde ?? null);
                    setHasta(e.target.value);
                    setPeriodoRapido(null);
                  }}
                />
              </label>
            </div>
          </div>
        </div>
        <div className="portal-period-actions">
          <span className="portal-period-updated" role="status">
            {actualizadoEn === null ? 'Sin actualizar' : tiempoDesde(actualizadoEn, ahora)}
          </span>
          <button
            type="button"
            className="portal-button-secondary"
            onClick={() => { void cargar(); void cargarActividad(); void reloadPlan(); }}
            disabled={loading}
          >
            <PortalIcon name="actualizar" />
            Actualizar
          </button>
          <button
            type="button"
            className="portal-button"
            onClick={() => { if (metricas) exportarMetricasCsv(metricas, id); }}
            disabled={!metricas || loading}
          >
            <PortalIcon name="descargar" />
            Exportar CSV
          </button>
        </div>
      </div>

      {loading && !metricas ? <PortalLoading /> : null}
      {loading && metricas ? <p role="status">Actualizando resumen...</p> : null}
      {error ? <PortalError message={error} onRetry={() => void cargar()} /> : null}

      {metricas ? (
        <>
          <div className="portal-overview-summary">
            <div className="portal-overview-summary-main">
              <span className="portal-overview-summary-icon" aria-hidden="true">
                <PortalIcon name="actividad" />
              </span>
              <div>
                <h2 id="overview-performance-title">Métricas clave de rendimiento</h2>
              </div>
            </div>
          </div>

          <section className="portal-overview-block" aria-labelledby="overview-traffic-title">
            <div className="portal-overview-block-heading">
              <h2 id="overview-traffic-title">Tráfico y clientes</h2>
            </div>
            <div className="portal-kpi-grid portal-overview-kpis">
              <PortalMetric
                icon="visitas"
                label="Visitas válidas"
                value={valor(metricas.visitas_validas)}
                detail={`Promedio ${new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 }).format(metricas.visitas_validas / diasDelPeriodo)} por día`}
                trend={<CambioPeriodo actual={metricas.visitas_validas} anterior={periodoAnterior?.visitas_validas ?? null} periodo={periodoComparado} />}
                featured
              />
              <PortalMetric
                icon="clientes"
                label="Clientes únicos"
                value={valor(metricas.clientes_unicos)}
                detail={`${valor(nuevos)} nuevos en el periodo`}
                trend={<CambioPeriodo actual={metricas.clientes_unicos} anterior={periodoAnterior?.clientes_unicos ?? null} periodo={periodoComparado} />}
              />
              <PortalMetric
                icon="equipo"
                label="Clientes recurrentes"
                value={valor(metricas.clientes_recurrentes)}
                detail={`${porcentaje(porcentajeRecurrentes)} de clientes únicos`}
                trend={<CambioPeriodo actual={metricas.clientes_recurrentes} anterior={periodoAnterior?.clientes_recurrentes ?? null} periodo={periodoComparado} />}
              />
            </div>
          </section>

          <section className="portal-overview-block" aria-labelledby="overview-loyalty-title">
            <div className="portal-overview-block-heading">
              <h2 id="overview-loyalty-title">Programa de lealtad</h2>
            </div>
            <div className="portal-kpi-grid portal-overview-kpis">
              <PortalMetric
                icon="cupones"
                label="Cupones emitidos"
                value={valor(metricas.cupones_emitidos)}
                detail={metricas.cupones_emitidos === null ? (
                  <>
                    <span>{valor(metricas.cupones_canjeados)} canjeados · emisión disponible a nivel de negocio</span>
                    <span className="portal-kpi-secondary">Canjes <CambioPeriodo actual={metricas.cupones_canjeados} anterior={periodoAnterior?.cupones_canjeados ?? null} periodo={periodoComparado} compacto /></span>
                  </>
                ) : (
                  <>
                    <span>{valor(metricas.cupones_canjeados)} canjeados · Tasa de canje: {porcentaje(tasaCanje)}</span>
                    <span className="portal-kpi-secondary">Canjes <CambioPeriodo actual={metricas.cupones_canjeados} anterior={periodoAnterior?.cupones_canjeados ?? null} periodo={periodoComparado} compacto /></span>
                    {esDueno && metricas.cupones_emitidos === 0 ? (
                      <Link className="portal-kpi-action" to={ruta('recompensas')}>Administrar recompensas</Link>
                    ) : null}
                  </>
                )}
                trend={<CambioPeriodo actual={metricas.cupones_emitidos} anterior={periodoAnterior?.cupones_emitidos ?? null} periodo={periodoComparado} />}
              />
              <PortalMetric
                icon="puntos"
                label="Puntos otorgados"
                value={valor(metricas.puntos_otorgados)}
                detail={metricas.puntos_otorgados === null ? (
                  'Disponible a nivel de negocio'
                ) : (
                  <>
                    <span>{valor(metricas.puntos_consumidos)} consumidos · {porcentaje(usoPuntos)} de uso</span>
                    <span className="portal-kpi-secondary">Consumo <CambioPeriodo actual={metricas.puntos_consumidos} anterior={periodoAnterior?.puntos_consumidos ?? null} periodo={periodoComparado} compacto /></span>
                    {esDueno && metricas.puntos_otorgados === 0 ? (
                      <Link className="portal-kpi-action" to={ruta('puntos')}>Revisar programa de puntos</Link>
                    ) : null}
                  </>
                )}
                trend={<CambioPeriodo actual={metricas.puntos_otorgados} anterior={periodoAnterior?.puntos_otorgados ?? null} periodo={periodoComparado} />}
              />
              <PortalMetric
                icon="tarjetas"
                label="Tarjetas completadas"
                value={valor(metricas.tarjetas_completadas)}
                detail={metricas.tarjetas_completadas === null ? 'Disponible a nivel de negocio' : 'En el periodo'}
                trend={<CambioPeriodo actual={metricas.tarjetas_completadas} anterior={periodoAnterior?.tarjetas_completadas ?? null} periodo={periodoComparado} />}
              />
            </div>
          </section>

          {alcanceSucursal ? (
            <p className="portal-note">
              Los puntos, cupones emitidos y tarjetas se contabilizan a nivel de negocio.
              Para verlos, selecciona “Todas las sucursales” en el selector.
            </p>
          ) : null}

          <section className={`portal-overview-charts${esDueno ? '' : ' has-single-chart'}`} aria-label="Gráficas de actividad">
            <article className="portal-panel portal-chart-panel">
              <div className="portal-section-heading">
                <div>
                  <h2>Visitas a lo largo del periodo</h2>
                </div>
              </div>
              <VisitsTrendChart
                data={metricas.visitas_por_dia}
                from={metricas.desde}
                to={metricas.hasta}
              />
            </article>
            {esDueno ? (
              <article className="portal-panel portal-chart-panel">
                <div className="portal-section-heading">
                  <div>
                    <h2>Recompensas más canjeadas</h2>
                  </div>
                  <span className="portal-chart-top-badge">Top 3</span>
                </div>
                {alcanceSucursal ? (
                  <p className="portal-chart-empty">
                    Selecciona “Todas las sucursales” para consultar los datos consolidados del negocio.
                  </p>
                ) : (
                  <TopRewardsChart
                    data={metricas.top_recompensas}
                    totalCanjes={metricas.cupones_canjeados}
                  />
                )}
              </article>
            ) : null}
          </section>

          <div className="portal-overview-columns">
            <article className="portal-panel portal-activity-panel">
              <div className="portal-section-heading portal-activity-heading">
                <div>
                  <h2>Actividad reciente</h2>
                  <p className="portal-muted">
                    {actividadTotal
                      ? `${Math.min(actividadReciente?.length ?? 0, 8)} de ${valor(actividadTotal)} eventos`
                      : 'Visitas, canjes y movimientos del programa de lealtad'}
                  </p>
                </div>
                <div className="portal-activity-actions">
                  <Link className="portal-inline-link" to={ruta('visitas')}>Ver visitas</Link>
                  <Link className="portal-inline-link" to={ruta('canjes')}>Ver canjes</Link>
                </div>
              </div>
              <label className="portal-activity-search">
                <PortalIcon name="buscar" />
                <span className="portal-sr-only">Buscar actividad</span>
                <input
                  type="search"
                  value={actividadBuscar}
                  maxLength={100}
                  onChange={(event) => setActividadBuscar(event.target.value)}
                  placeholder="Buscar por cliente o recompensa"
                />
              </label>
              {actividadLoading ? <p className="portal-muted" role="status">Cargando actividad…</p> : null}
              {actividadError ? <div className="portal-muted-box" role="status">{actividadError}</div> : null}
              {!actividadLoading && !actividadError && actividadReciente?.length ? (
                <div className="portal-activity-table-wrap" role="region" aria-label="Actividad reciente" tabIndex={0}>
                  <table className="portal-activity-table">
                    <thead>
                      <tr>
                        <th scope="col">Cliente</th>
                        <th scope="col">Actividad</th>
                        <th scope="col">Sucursal</th>
                        <th scope="col">Estado</th>
                        <th scope="col">Fecha</th>
                      </tr>
                    </thead>
                    <tbody>
                      {actividadReciente.map((actividad) => {
                        const nombre = nombreActividad(actividad);
                        const nombreSeguro = actividad.usuario_nombre || (
                          actividad.usuario_correo && !actividad.usuario_correo.endsWith('.invalid')
                            ? actividad.usuario_correo
                            : null
                        );
                        const sucursalActividad = actividad.sucursal_nombre
                          ?? (actividad.tipo === 'puntos'
                            ? 'A nivel de negocio'
                            : actividad.tipo === 'visita'
                              ? 'QR del negocio'
                              : 'Sin sucursal registrada');
                        const fecha = new Date(actividad.fecha);
                        const fechaCompleta = Number.isNaN(fecha.getTime())
                          ? 'Fecha no disponible'
                          : new Intl.DateTimeFormat('es-MX', {
                            dateStyle: 'medium',
                            timeStyle: 'short',
                          }).format(fecha);
                        const cliente = esDueno && nombreSeguro
                          ? <Link className="portal-table-link" to={ruta('clientes', { buscar: nombreSeguro })}>{nombre}</Link>
                          : nombre;
                        const estadoClass = claseEstadoActividad(actividad.estado);
                        return (
                          <tr key={actividad.id}>
                            <td>
                              <div className="portal-activity-customer">
                                <span className="portal-activity-avatar" aria-hidden="true">{inicialesActividad(nombre)}</span>
                                <span>{cliente}</span>
                              </div>
                            </td>
                            <td className="portal-activity-action">{accionActividad(actividad)}</td>
                            <td>{sucursalActividad}</td>
                            <td><span className={`portal-badge${estadoClass ? ` ${estadoClass}` : ''}`}>{etiquetaEstadoActividad(actividad.estado)}</span></td>
                            <td>
                              <time dateTime={actividad.fecha} title={fechaCompleta}>
                                {tiempoRelativo(actividad.fecha, ahora)}
                              </time>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : null}
              {!actividadLoading && !actividadError && !actividadReciente?.length ? (
                <div className="portal-activity-empty">
                  <span className="portal-activity-empty-icon" aria-hidden="true"><PortalIcon name="actividad" /></span>
                  <strong>{actividadBuscar.trim() ? 'No encontramos coincidencias' : 'Aún no hay actividad reciente'}</strong>
                  <p>{actividadBuscar.trim()
                    ? 'Prueba con otro nombre de cliente o recompensa.'
                    : 'Las visitas, los canjes y los movimientos de puntos aparecerán aquí.'}</p>
                  {!actividadBuscar.trim() && esDueno ? (
                    <div className="portal-activity-empty-links">
                      <Link className="portal-inline-link" to={ruta('recompensas')}>Crear una recompensa</Link>
                      <Link className="portal-inline-link" to={ruta('puntos')}>Configurar puntos</Link>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </article>
            {esDueno && solicitudesPendientes ? (
              <article className="portal-panel portal-pending-summary">
                <div>
                  <strong>
                    {solicitudesPendientes === 1
                      ? 'Tienes una solicitud de alianza pendiente'
                      : `Tienes ${solicitudesPendientes} solicitudes de alianza pendientes`}
                  </strong>
                  <p>Revísalas antes de que pierdas la oportunidad de conectar con otro negocio.</p>
                  <Link className="portal-inline-link" to={ruta('alianzas', { tab: 'recibidas' })}>
                    Revisar solicitudes
                  </Link>
                </div>
                <span className="portal-pending-count">{solicitudesPendientes}</span>
              </article>
            ) : null}
          </div>

          <section aria-labelledby="overview-quick-title">
            <div className="portal-section-heading">
              <h2 id="overview-quick-title">Accesos rápidos</h2>
            </div>
            <div className="portal-quick-grid">
              {accesos.map((acceso) => (
                <Link
                  className={`portal-quick-card${acceso.label === 'Alianzas' && solicitudesPendientes ? ' is-pending' : ''}`}
                  key={acceso.label}
                  to={acceso.href}
                >
                  <span className="portal-quick-icon" aria-hidden="true">
                    <PortalIcon name={acceso.icon} />
                  </span>
                  <span className="portal-quick-copy">
                    <strong>{acceso.label}</strong>
                    <small>{acceso.description}</small>
                  </span>
                  <span className="portal-quick-arrow" aria-hidden="true">→</span>
                </Link>
              ))}
            </div>
          </section>

          <div className="portal-section-grid portal-overview-details">
            <article className="portal-panel portal-business-summary">
              <div className="portal-business-information">
                <h2>Información del negocio</h2>
                <dl className="portal-details">
                  <div><dt>Rol</dt><dd>{nombreRol(membresia.rol_comercio)}</dd></div>
                  <div><dt>Plan</dt><dd>{plan?.plan.nombre ?? '—'}</dd></div>
                  <div><dt>Zona horaria</dt><dd>{membresia.negocio.zona_horaria}</dd></div>
                  <div><dt>Estado</dt><dd>{membresia.negocio.status ? 'Activo' : 'Inactivo'}</dd></div>
                  <div><dt>Sucursales disponibles</dt><dd>{context?.sucursales.filter((s) => s.negocio === id).length ?? 0}</dd></div>
                </dl>
              </div>
              <div className="portal-business-visuals" aria-label="Identidad visual del negocio">
                <figure>
                  <figcaption>Banner del negocio</figcaption>
                  <div className="portal-business-image is-banner">
                    {recursosVisuales?.banner_url ? (
                      <img src={recursosVisuales.banner_url} alt={`Banner de ${membresia.negocio.nombre}`} />
                    ) : (
                      <span>
                        {recursosVisualesError
                          ? 'No se pudo cargar'
                          : recursosVisuales
                            ? 'Sin banner'
                            : 'Cargando…'}
                      </span>
                    )}
                  </div>
                </figure>
                <figure>
                  <figcaption>Logo</figcaption>
                  <div className="portal-business-image is-logo">
                    {(recursosVisuales ? recursosVisuales.logo_url : membresia.negocio.logo_url) ? (
                      <img
                        src={(recursosVisuales ? recursosVisuales.logo_url : membresia.negocio.logo_url) ?? undefined}
                        alt={`Logo de ${membresia.negocio.nombre}`}
                      />
                    ) : (
                      <span>{membresia.negocio.nombre.slice(0, 1).toUpperCase()}</span>
                    )}
                  </div>
                </figure>
                {recursosVisualesError ? (
                  <p className="portal-business-visuals-error" role="status">
                    No se pudieron actualizar las imágenes. Recarga la página para volver a intentar.
                  </p>
                ) : null}
              </div>
            </article>
          </div>

          {plan ? (
            <Suspense fallback={null}>
              <PlanPanel plan={plan} />
            </Suspense>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
