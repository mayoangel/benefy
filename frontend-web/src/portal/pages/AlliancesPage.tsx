import { lazy, Suspense, useCallback, useEffect, useMemo, useState, type KeyboardEvent } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';

import { useAuth } from '../../auth/AuthProvider.tsx';
import { api } from '../../lib/api.ts';
import { planLabel } from '../../lib/planLabels.ts';
import { membresiaDelNegocio } from '../../lib/portal.ts';
import type {
  AlianzaDetalle,
  AlianzaResumen,
  EstadoAlianza,
  NegocioAliado,
} from '../../lib/types.ts';
import AllianceWizard from '../components/AllianceWizard.tsx';
import { PortalMetric, PortalPageHeader } from '../components/PortalUI';
import { PortalEmpty, PortalError, PortalLoading } from '../components/PortalState.tsx';
import { useDebouncedValue } from '../hooks/useDebouncedValue.ts';
import { usePlan } from '../hooks/usePlan.ts';
import { useRequestGuard } from '../hooks/useRequestGuard.ts';

const AllianceDetail = lazy(() => import('../components/AllianceDetail.tsx'));

type Tab = 'activas' | 'recibidas' | 'enviadas' | 'historial' | 'descubrir';

const TABS: { id: Tab; label: string }[] = [
  { id: 'activas', label: 'Activas' },
  { id: 'recibidas', label: 'Recibidas' },
  { id: 'enviadas', label: 'Enviadas' },
  { id: 'historial', label: 'Historial' },
  { id: 'descubrir', label: 'Descubrir' },
];

const ESTADOS: Record<EstadoAlianza, { texto: string; clase: string }> = {
  pendiente: { texto: 'Pendiente', clase: 'is-soon' },
  activa: { texto: 'Activa', clase: 'is-on' },
  finalizada: { texto: 'Finalizada', clase: '' },
  rechazada: { texto: 'Rechazada', clase: 'is-danger' },
};

function estadoAlianza(alianza: AlianzaResumen) {
  if (alianza.status === 'activa' && !alianza.vigente) {
    return new Date(alianza.fecha_inicio) > new Date()
      ? { texto: 'Programada', clase: 'is-soon' }
      : { texto: 'Vencida', clase: 'is-danger' };
  }
  return ESTADOS[alianza.status];
}

function fecha(value: string) {
  return new Date(value).toLocaleDateString('es-MX', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

function inicial(nombre: string) {
  return nombre.trim().slice(0, 1).toUpperCase() || 'B';
}

function Logo({ negocio }: { negocio: NegocioAliado }) {
  if (negocio.logo_url) {
    return <img className="portal-alliance-logo" src={negocio.logo_url} alt="" loading="lazy" />;
  }
  return <span className="portal-alliance-logo is-fallback" aria-hidden="true">{inicial(negocio.nombre)}</span>;
}

function AlianzaCard({
  alianza,
  onOpen,
}: {
  alianza: AlianzaResumen;
  onOpen: () => void;
}) {
  const otro = alianza.direccion === 'recibida' ? alianza.negocio1 : alianza.negocio2;
  const estado = estadoAlianza(alianza);
  const accion = alianza.status === 'pendiente' && alianza.direccion === 'recibida'
    ? 'Revisar solicitud'
    : alianza.status === 'activa' ? 'Ver alianza' : 'Ver detalle';

  return (
    <article className="portal-alliance-card">
      <div className="portal-alliance-card-head">
        <Logo negocio={otro} />
        <div>
          <h2>{otro.nombre}</h2>
          <span className="portal-muted">{otro.categoria_nombre} · {otro.direccion}</span>
        </div>
        <span className={`portal-badge ${estado.clase}`}>{estado.texto}</span>
      </div>
      <p className="portal-alliance-condition">{alianza.condicion_participacion}</p>
      <dl className="portal-alliance-meta">
        <div><dt>Vigencia</dt><dd>{fecha(alianza.fecha_inicio)} — {fecha(alianza.fecha_fin)}</dd></div>
        <div><dt>Beneficios</dt><dd>{alianza.numero_beneficios}</dd></div>
      </dl>
      <div className="portal-alliance-card-actions">
        <button type="button" className="portal-button-secondary" onClick={onOpen}>
          {accion}
        </button>
      </div>
    </article>
  );
}

export default function AlliancesPage() {
  const { context } = useAuth();
  const { negocioId } = useParams();
  const id = Number(negocioId);
  const membresia = membresiaDelNegocio(context, id);
  const esDueno = membresia?.rol_comercio === 'dueno';
  const { plan, loading: planLoading } = usePlan(id);
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get('tab');
  const tab: Tab = TABS.some((item) => item.id === tabParam)
    ? tabParam as Tab
    : 'activas';
  const [alianzas, setAlianzas] = useState<AlianzaResumen[]>([]);
  const [descubiertos, setDescubiertos] = useState<NegocioAliado[]>([]);
  const [buscar, setBuscar] = useState('');
  const search = useDebouncedValue(buscar);
  const [loading, setLoading] = useState(true);
  const [descubrirLoading, setDescubrirLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [descubrirError, setDescubrirError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [merchant, setMerchant] = useState<NegocioAliado | null>(null);
  const detailParam = Number(searchParams.get('alianza'));
  const detailId = Number.isInteger(detailParam) && detailParam > 0 ? detailParam : null;
  const listGuard = useRequestGuard(id);
  const discoverGuard = useRequestGuard(id);

  const cargar = useCallback(async () => {
    const vigente = listGuard();
    setLoading(true);
    setError(null);
    try {
      const datos = await api.getAlliances(id);
      if (!vigente()) return;
      setAlianzas(datos);
    } catch (err) {
      if (!vigente()) return;
      setError(err instanceof Error ? err.message : 'No se pudieron cargar las alianzas.');
    } finally {
      if (vigente()) setLoading(false);
    }
  }, [listGuard, id]);

  const cargarDescubiertos = useCallback(async () => {
    const vigente = discoverGuard();
    setDescubrirLoading(true);
    setDescubrirError(null);
    try {
      const datos = await api.discoverAlliances(id, { q: search });
      if (!vigente()) return;
      setDescubiertos(datos);
    } catch (err) {
      if (!vigente()) return;
      setDescubrirError(err instanceof Error ? err.message : 'No se pudieron cargar los comercios.');
    } finally {
      if (vigente()) setDescubrirLoading(false);
    }
  }, [discoverGuard, id, search]);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  useEffect(() => {
    if (tab === 'descubrir') void cargarDescubiertos();
  }, [tab, cargarDescubiertos]);

  const recibidas = useMemo(
    () => alianzas.filter((item) => item.direccion === 'recibida' && item.status === 'pendiente'),
    [alianzas],
  );
  const enviadas = useMemo(
    () => alianzas.filter((item) => item.direccion === 'enviada' && item.status === 'pendiente'),
    [alianzas],
  );
  const activas = useMemo(
    () => alianzas.filter((item) => item.status === 'activa'),
    [alianzas],
  );
  const activasVigentes = useMemo(
    () => alianzas.filter((item) => item.status === 'activa' && item.vigente),
    [alianzas],
  );
  const proximasAVencer = useMemo(
    () => activasVigentes.filter((item) => {
      const dias = Math.ceil((new Date(item.fecha_fin).getTime() - Date.now()) / 86400000);
      return dias >= 0 && dias <= 30;
    }),
    [activasVigentes],
  );
  const historial = useMemo(
    () => alianzas.filter((item) => item.status === 'rechazada' || item.status === 'finalizada'),
    [alianzas],
  );
  const listado = tab === 'recibidas' ? recibidas
    : tab === 'enviadas' ? enviadas
      : tab === 'activas' ? activas
        : tab === 'historial' ? historial : [];
  const puedeProponer = plan?.caracteristicas.alianzas_proponer === true;
  const limites = plan?.limites;
  const totalActivas = limites?.alianzas_activas;
  const conFree = limites?.alianzas_con_free;
  const conPremium = limites?.alianzas_con_premium;
  const limiteTexto = (limite: number | null | undefined) => limite === null || limite === undefined
    ? '∞' : limite;

  function cambiarTab(next: Tab) {
    const params = new URLSearchParams(searchParams);
    params.set('tab', next);
    params.delete('alianza');
    setSearchParams(params);
  }

  function abrirDetalle(allianceId: number) {
    const params = new URLSearchParams(searchParams);
    params.set('alianza', String(allianceId));
    setSearchParams(params);
  }

  function cerrarDetalle() {
    const params = new URLSearchParams(searchParams);
    params.delete('alianza');
    setSearchParams(params);
  }

  function moverFocoTab(event: KeyboardEvent, indice: number) {
    const teclas = ['ArrowRight', 'ArrowLeft', 'Home', 'End'];
    if (!teclas.includes(event.key)) return;
    event.preventDefault();
    let destino = indice;
    if (event.key === 'ArrowRight') destino = (indice + 1) % TABS.length;
    if (event.key === 'ArrowLeft') destino = (indice - 1 + TABS.length) % TABS.length;
    if (event.key === 'Home') destino = 0;
    if (event.key === 'End') destino = TABS.length - 1;
    cambiarTab(TABS[destino].id);
    document.getElementById(`alliance-tab-${TABS[destino].id}`)?.focus();
  }

  function alCrear(alianza: AlianzaDetalle) {
    setMerchant(null);
    cambiarTab('enviadas');
    setOk(`Propuesta enviada a ${alianza.negocio2.nombre}.`);
    void cargar();
  }

  function alCambiar() {
    void cargar();
  }

  if (!esDueno) {
    return <PortalError message="Solo el propietario puede administrar las alianzas del negocio." />;
  }

  return (
    <section className="portal-page">
      <PortalPageHeader
        eyebrow="Alianzas"
        title="Alianzas comerciales"
        description={<>Conecta con otros negocios, acuerda beneficios y compártelos con tus clientes.</>}
      >
        <button type="button" className="portal-button-secondary" onClick={() => { cambiarTab('descubrir'); setBuscar(''); }}>
          Buscar comercios
        </button>
      </PortalPageHeader>

      {!planLoading && plan ? (
        <div className="portal-note portal-alliance-capacity">
          <strong>{planLabel(plan.plan)}:</strong>{' '}
          {puedeProponer
            ? 'puedes enviar y recibir solicitudes de alianza.'
            : 'puedes recibir, aceptar y rechazar solicitudes, pero no enviar nuevas.'}{' '}
          {totalActivas ? (
            <span>
              Alianzas activas: {totalActivas.uso} de {limiteTexto(totalActivas.limite)}.
            </span>
          ) : null}{' '}
          {plan.plan.codigo === 'premium' && conFree && conPremium ? (
            <span>
              Capacidad separada: {conFree.uso} de {limiteTexto(conFree.limite)} con el plan gratis y{' '}
              {conPremium.uso} de {limiteTexto(conPremium.limite)} con el plan premium.
            </span>
          ) : null}{' '}
          {!puedeProponer ? <Link to="/precios">Conocer el plan premium</Link> : null}
        </div>
      ) : null}
      {ok ? <p className="portal-note" role="status">{ok}</p> : null}
      {error ? <PortalError message={error} onRetry={() => void cargar()} /> : null}

      <div className="portal-alliance-kpis">
        <PortalMetric
          icon="alianzas"
          label="Alianzas activas"
          value={activasVigentes.length}
          detail="Vigentes hoy"
          featured
        />
        <PortalMetric
          icon="clientes"
          label="Solicitudes por responder"
          value={recibidas.length}
          detail={recibidas.length === 0 ? 'Nada pendiente' : 'Revisa las propuestas recibidas'}
        />
        <PortalMetric
          icon="actividad"
          label="Propuestas enviadas"
          value={enviadas.length}
          detail={enviadas.length === 0 ? 'Sin respuestas pendientes' : 'Esperando respuesta del aliado'}
        />
        <PortalMetric
          icon="calendario"
          label="Próximas a vencer"
          value={proximasAVencer.length}
          detail="En los próximos 30 días"
        />
      </div>

      <div className="portal-panel portal-alliance-tabs-panel">
        <div className="portal-tabs" role="tablist" aria-label="Secciones de alianzas">
          {TABS.map((item, indice) => {
            const conteo = item.id === 'recibidas' ? recibidas.length
              : item.id === 'enviadas' ? enviadas.length
                : item.id === 'activas' ? activas.length
                  : item.id === 'historial' ? historial.length : null;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                id={`alliance-tab-${item.id}`}
                aria-selected={tab === item.id}
                aria-controls="alliance-panel"
                tabIndex={tab === item.id ? 0 : -1}
                className={tab === item.id ? 'is-active' : ''}
                onClick={() => cambiarTab(item.id)}
                onKeyDown={(event) => moverFocoTab(event, indice)}
              >
                {item.label}
                {conteo ? <span>{conteo}</span> : null}
              </button>
            );
          })}
        </div>

        <div id="alliance-panel" role="tabpanel" aria-labelledby={`alliance-tab-${tab}`}>
          {tab === 'descubrir' ? (
            <>
              <div className="portal-filters portal-alliance-search">
                <label className="portal-filter-wide" htmlFor="alliance-search">
                  <span>Buscar por nombre, categoría o dirección</span>
                  <input
                    id="alliance-search"
                    value={buscar}
                    onChange={(event) => setBuscar(event.target.value)}
                    placeholder="Ej. cafetería, Tijuana, Café Centro"
                  />
                </label>
              </div>
              {descubrirLoading && descubiertos.length === 0 ? <PortalLoading label="Buscando comercios..." /> : null}
              {descubrirError ? <PortalError message={descubrirError} onRetry={() => void cargarDescubiertos()} /> : null}
              {!descubrirLoading && !descubrirError && descubiertos.length === 0 ? (
                <PortalEmpty
                  title="No encontramos comercios"
                  message="No hay comercios disponibles con esos criterios. Los comercios con una solicitud pendiente o una alianza activa no se muestran."
                />
              ) : null}
              {descubiertos.length > 0 ? (
                <div className="portal-alliance-grid">
                  {descubiertos.map((negocio) => (
                    <article className="portal-alliance-card" key={negocio.id}>
                      <div className="portal-alliance-card-head">
                        <Logo negocio={negocio} />
                        <div>
                          <h2>{negocio.nombre}</h2>
                          <span className="portal-muted">{negocio.categoria_nombre} · {negocio.direccion}</span>
                        </div>
                      </div>
                      <p className="portal-alliance-condition">
                        {negocio.descripcion || 'Este comercio aún no ha agregado una descripción.'}
                      </p>
                      <div className="portal-alliance-card-actions">
                        <button
                          type="button"
                          className="portal-button"
                          onClick={() => setMerchant(negocio)}
                          disabled={!puedeProponer}
                        >
                          Proponer alianza
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              ) : null}
            </>
          ) : (
            <>
              {loading && alianzas.length === 0 ? <PortalLoading /> : null}
              {loading && alianzas.length > 0 ? <p className="portal-muted" role="status">Actualizando alianzas...</p> : null}
              {!loading && !error && listado.length === 0 ? (
                <PortalEmpty
                  title={
                    tab === 'recibidas' ? 'No tienes solicitudes pendientes'
                      : tab === 'enviadas' ? 'No hay propuestas en espera'
                        : tab === 'activas' ? 'Aún no tienes alianzas activas'
                          : 'Tu historial está vacío'
                  }
                  message={
                    tab === 'recibidas' ? 'Cuando otro negocio te proponga una alianza, aparecerá aquí.'
                      : tab === 'enviadas' ? 'Las propuestas que envíes y aún no respondidas aparecerán aquí.'
                        : tab === 'activas' ? 'Busca un comercio y envíale una propuesta para empezar.'
                          : 'Las alianzas rechazadas o finalizadas se conservan aquí.'
                  }
                />
              ) : null}
              {listado.length > 0 ? (
                <div className="portal-alliance-grid">
                  {listado.map((alianza) => (
                    <AlianzaCard
                      key={alianza.id}
                      alianza={alianza}
                      onOpen={() => abrirDetalle(alianza.id)}
                    />
                  ))}
                </div>
              ) : null}
            </>
          )}
        </div>
      </div>

      {merchant && puedeProponer ? (
        <AllianceWizard
          businessId={id}
          merchant={merchant}
          onClose={() => setMerchant(null)}
          onCreated={alCrear}
        />
      ) : null}

      {detailId ? (
        <Suspense fallback={<PortalLoading label="Abriendo alianza..." />}>
          <AllianceDetail
            businessId={id}
            allianceId={detailId}
            onClose={cerrarDetalle}
            onChanged={alCambiar}
          />
        </Suspense>
      ) : null}
    </section>
  );
}
