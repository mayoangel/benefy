import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Link,
  NavLink,
  Navigate,
  Outlet,
  useNavigate,
  useLocation,
  useParams,
  useSearchParams,
} from 'react-router-dom';

import { useAuth } from '../auth/AuthProvider.tsx';
import logoMark from '../assets/logo_no_name.png';
import { planLabel } from '../lib/planLabels.ts';
import { membresiaDelNegocio } from '../lib/portal.ts';
import BenefAIChat from './components/BenefAIChat';
import { PortalIcon, PortalRoleBadge } from './components/PortalUI';
import { areaForRelativePath, areasForRole } from './navigation.ts';

export default function PortalLayout() {
  const { context, signOut, session } = useAuth();
  const { negocioId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [mobile, setMobile] = useState(() => window.matchMedia('(max-width: 860px)').matches);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const sidebar = useRef<HTMLElement>(null);
  const main = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const chatTrigger = useRef<HTMLButtonElement>(null);
  const location = useLocation();
  const cerrarChat = useCallback(() => setChatOpen(false), []);

  useEffect(() => {
    const query = window.matchMedia('(max-width: 860px)');
    const change = () => { setMobile(query.matches); setMenuOpen(false); };
    query.addEventListener('change', change);
    return () => query.removeEventListener('change', change);
  }, []);
  useEffect(() => { setMenuOpen(false); }, [location.pathname]);
  useEffect(() => {
    if (sidebar.current) sidebar.current.inert = mobile && !menuOpen;
    if (main.current) main.current.inert = mobile && menuOpen;
    if (!mobile || !menuOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    sidebar.current?.querySelector<HTMLButtonElement>('button')?.focus();
    return () => { document.body.style.overflow = previousOverflow; if (main.current) main.current.inert = false; trigger.current?.focus(); };
  }, [mobile, menuOpen]);

  function drawerKey(event: React.KeyboardEvent) {
    if (!mobile || !menuOpen) return;
    if (event.key === 'Escape') { event.preventDefault(); setMenuOpen(false); }
    if (event.key === 'Tab') {
      const nodes = sidebar.current?.querySelectorAll<HTMLElement>('a[href],button,select');
      if (!nodes?.length) return;
      const first = nodes[0], last = nodes[nodes.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  }

  const id = negocioId ? Number(negocioId) : null;
  const esAdmin = Boolean(context?.es_admin_sistema);
  const membresia = id ? membresiaDelNegocio(context, id) : null;
  const rol = membresia?.rol_comercio ?? null;
  const logoNegocio = esAdmin ? null : membresia?.negocio.logo_url;
  const planNegocio = id
    ? context?.negocios.find((negocio) => negocio.id === id)?.plan ?? null
    : null;
  const tieneNegocioPropio = Boolean(context?.membresias.some(
    (item) => item.rol_comercio === 'dueno' && item.status && item.negocio.status,
  ));

  const sucursales = useMemo(() => {
    if (!context || !id) return [];
    return context.sucursales.filter((sucursal) => sucursal.negocio === id);
  }, [context, id]);
  const sucursalesActivas = sucursales.filter((sucursal) => sucursal.status).length;

  const selectedSucursal = searchParams.get('sucursal') ?? '';
  const sucursalSeleccionada = sucursales.find(
    (sucursal) => String(sucursal.id) === selectedSucursal,
  ) ?? null;
  const base = id ? `/portal/negocio/${id}` : '/portal/admin';
  const relativePath = id && location.pathname.startsWith(base)
    ? location.pathname.slice(base.length).replace(/^\/+/, '')
    : '';
  const areas = useMemo(() => areasForRole(rol), [rol]);
  const activeArea = useMemo(
    () => areaForRelativePath(areas, relativePath),
    [areas, relativePath],
  );
  const pageBreadcrumb = esAdmin
    ? 'Administración global'
    : !relativePath
      ? 'Panel General'
      : activeArea?.items?.find((item) => item.path === relativePath)?.label
        ?? activeArea?.label
        ?? 'Portal';

  useEffect(() => {
    if (!activeArea?.items?.length) return;
    setOpenGroups((actual) => (
      actual[activeArea.key] ? actual : { ...actual, [activeArea.key]: true }
    ));
  }, [activeArea]);

  if (!context) {
    return <Navigate to="/acceso-restringido" replace />;
  }
  if (id && !membresia) {
    return <Navigate to="/portal" replace />;
  }

  function toggleGroup(key: string) {
    setOpenGroups((actual) => ({ ...actual, [key]: !actual[key] }));
  }

  function destination(path: string, extra?: Record<string, string>) {
    const params = new URLSearchParams();
    if (selectedSucursal) params.set('sucursal', selectedSucursal);
    Object.entries(extra ?? {}).forEach(([key, value]) => {
      if (value) params.set(key, value);
    });
    const search = params.toString();
    return {
      pathname: `${base}${path ? `/${path}` : ''}`,
      search: search ? `?${search}` : '',
    };
  }

  function cambiarNegocio(value: string) {
    if (!value) return;
    navigate(`/portal/negocio/${value}`);
  }

  function cambiarSucursal(value: string) {
    const next = new URLSearchParams(searchParams);
    if (value) next.set('sucursal', value);
    else next.delete('sucursal');
    setSearchParams(next);
  }

  return (
    <div className="portal-shell">
      <a className="portal-skip" href="#portal-title">Saltar al contenido</a>
      <aside ref={sidebar} id="portal-navigation" role={mobile && menuOpen ? 'dialog' : undefined}
        aria-modal={mobile && menuOpen ? true : undefined} aria-label="Portal de negocios" onKeyDown={drawerKey} className={`portal-sidebar${menuOpen ? ' is-open' : ''}`}>
        {mobile ? <button className="portal-drawer-close" type="button" onClick={() => setMenuOpen(false)}>Cerrar menú</button> : null}
        <div className="portal-sidebar-head">
          <div className="portal-brand">
            <span className="portal-brand-mark" aria-hidden="true">
              <img src={logoMark} alt="" width="488" height="319" />
            </span>
            <div>
              <strong>Benefy</strong>
              <small>{esAdmin ? 'Administración global' : 'Portal de negocios'}</small>
            </div>
          </div>

          {!esAdmin && context.membresias.length > 1 ? (
            <label className="portal-selector" htmlFor="portal-portallayout-1">
              <span>Negocio</span>
              <select id="portal-portallayout-1" name="portal-portallayout-1" value={id ?? ''} onChange={(event) => cambiarNegocio(event.target.value)}>
                {context.membresias.map((item) => (
                  <option key={item.id} value={item.negocio.id}>
                    {item.negocio.nombre}
                  </option>
                ))}
              </select>
            </label>
          ) : null}

        </div>

        <nav className="portal-nav" aria-label="Navegación del portal">
          {esAdmin ? (
            <div className="portal-nav-area">
              <span className="portal-nav-section-label">Plataforma</span>
              <NavLink end to="/portal/admin" className={({ isActive }) => `portal-nav-area-link${isActive ? ' is-active' : ''}`}>
                <PortalIcon name="admin" /><span>Administración global</span>
              </NavLink>
            </div>
          ) : areas.map((area) => {
            if (area.path !== undefined) {
              const active = activeArea?.key === area.key;
              return (
                <NavLink
                  end
                  key={area.key}
                  to={destination(area.path)}
                  className={() => `portal-nav-area-link${active ? ' is-active' : ''}`}
                  onClick={() => setMenuOpen(false)}
                >
                  <PortalIcon name={area.icon} />
                  <span>{area.label}</span>
                </NavLink>
              );
            }
            const open = Boolean(openGroups[area.key]);
            const current = activeArea?.key === area.key;
            return (
              <div className={`portal-nav-area${current ? ' is-current' : ''}`} key={area.key}>
                <button
                  type="button"
                  className="portal-nav-toggle"
                  aria-expanded={open}
                  aria-controls={`portal-nav-${area.key}`}
                  onClick={() => toggleGroup(area.key)}
                >
                  <PortalIcon name={area.icon} />
                  <span>{area.label}</span>
                  <span className="portal-nav-chevron" aria-hidden="true">
                    <PortalIcon name="chevron" />
                  </span>
                </button>
                <div
                  id={`portal-nav-${area.key}`}
                  className="portal-nav-submenu"
                  hidden={!open}
                >
                  {(area.items ?? []).map((item) => (
                    <NavLink
                      end
                      key={item.path}
                      to={destination(item.path)}
                      className={({ isActive }) => `portal-nav-sublink${isActive ? ' is-active' : ''}`}
                      onClick={() => setMenuOpen(false)}
                    >
                      <PortalIcon name={item.icon} />
                      <span>{item.label}</span>
                    </NavLink>
                  ))}
                </div>
              </div>
            );
          })}
        </nav>

        <div className="portal-sidebar-footer">
          {rol === 'dueno' && id ? (
            <Link to={destination('sucursales')}>Gestionar sucursales</Link>
          ) : !esAdmin && !tieneNegocioPropio ? (
            <Link to="/registrar-negocio">Registrar mi negocio</Link>
          ) : null}
          <Link to="/">Volver al sitio</Link>
          <button type="button" onClick={() => void signOut()}><PortalIcon name="salir" />Cerrar sesión</button>
        </div>
      </aside>

      {mobile && menuOpen ? <div className="portal-backdrop" onClick={() => setMenuOpen(false)} aria-hidden="true" /> : null}
      <div ref={main} className="portal-main">
        <header className={`portal-topbar${id ? ' is-business' : ' is-platform'}`}>
          <button
            type="button"
            ref={trigger}
            aria-expanded={menuOpen}
            aria-controls="portal-navigation"
            className="portal-menu-button"
            onClick={() => setMenuOpen((value) => !value)}
            aria-label="Abrir menú"
          >
            <PortalIcon name="menu" />
          </button>
          <div className="portal-header-copy">
            <nav className="portal-breadcrumbs" aria-label="Migas de pan">
              <Link to="/">Benefy</Link>
              <span aria-hidden="true">/</span>
              <Link to={base}>{id ? 'Portal Negocio' : 'Plataforma'}</Link>
              <span aria-hidden="true">/</span>
              <span aria-current="page">{pageBreadcrumb}</span>
            </nav>
            <div className="portal-topbar-identity">
              {logoNegocio && <img className="portal-topbar-logo" src={logoNegocio} alt="" />}
              {id && !relativePath ? (
                <h1 className="portal-topbar-title">{membresia?.negocio.nombre}</h1>
              ) : (
                <p className="portal-topbar-title">
                  {id ? membresia?.negocio.nombre : 'Panel de plataforma'}
                </p>
              )}
            </div>
          </div>
          {!esAdmin && id && sucursales.length > 1 ? (
            <label className="portal-header-branch" htmlFor="portal-portallayout-2">
              <span className="portal-sr-only">Sucursal</span>
              <PortalIcon name="sucursales" />
              <select
                id="portal-portallayout-2"
                name="portal-portallayout-2"
                aria-label="Sucursal"
                value={selectedSucursal}
                onChange={(event) => cambiarSucursal(event.target.value)}
              >
                {rol === 'dueno' ? (
                  <option value="">
                    Todas las sucursales ({sucursalesActivas}{' '}
                    {sucursalesActivas === 1 ? 'activa' : 'activas'})
                  </option>
                ) : null}
                {sucursales.map((sucursal) => (
                  <option key={sucursal.id} value={sucursal.id}>
                    {sucursal.nombre}
                  </option>
                ))}
              </select>
              <PortalIcon name="chevron" />
            </label>
          ) : null}
          <div className="portal-header-actions">
            {esAdmin ? <PortalRoleBadge className="portal-role" role="admin_sistema" /> : null}
            {!esAdmin && id && membresia ? (
              <button
                type="button"
                ref={chatTrigger}
                className="portal-ai-trigger"
                aria-expanded={chatOpen}
                aria-controls="benef-ai-panel"
                onClick={() => setChatOpen((value) => !value)}
              >
                <span className="portal-ai-trigger-mark" aria-hidden="true">
                  <PortalIcon name="ia" />
                </span>
                <span>Benef AI Insights</span>
                <span className="portal-ai-status" aria-hidden="true" />
              </button>
            ) : null}
            {!esAdmin && planNegocio ? (
              <span className={`portal-header-plan${planNegocio.codigo === 'premium' ? ' is-premium' : ''}`}>
                <span className="portal-header-plan-dot" aria-hidden="true" />
                Plan {planNegocio.nombre}
              </span>
            ) : null}
          </div>
        </header>
        <main className="portal-content" id="portal-title" tabIndex={-1}>
          <Outlet key={JSON.stringify([session?.user.id, id, context.membresias, context.es_admin_sistema])} />
        </main>
      </div>
      {!esAdmin && id && membresia ? (
        <BenefAIChat
          key={`${id}-${sucursalSeleccionada?.id ?? 'todas'}-${session?.user.id ?? 'anon'}`}
          open={chatOpen}
          businessId={id}
          businessName={membresia.negocio.nombre}
          branchId={sucursalSeleccionada?.id ?? null}
          branchName={sucursalSeleccionada?.nombre ?? null}
          canViewClients={rol === 'dueno'}
          onClose={cerrarChat}
          triggerRef={chatTrigger}
        />
      ) : null}
    </div>
  );
}
