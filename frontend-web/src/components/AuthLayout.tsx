import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import {
  faArrowLeft,
  faCheck,
  faGift,
  faQrcode,
  faStamp,
} from '@fortawesome/free-solid-svg-icons';

import logoMark from '../assets/logo_no_name.png';

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="auth-shell">
      <a className="auth-skip" href="#auth-form-title">Saltar al formulario</a>
      <header className="auth-topbar">
        <div className="auth-topbar-inner">
          <Link className="auth-brand" to="/" aria-label="Benefy, volver al sitio">
            <img src={logoMark} alt="" width="488" height="319" />
            <strong>Benefy</strong>
            <span className="auth-brand-badge">Portal de negocios</span>
          </Link>
          <Link className="auth-top-link" to="/">
            <FontAwesomeIcon icon={faArrowLeft} aria-hidden="true" />
            Volver al sitio
          </Link>
        </div>
      </header>

      <main className="auth-main">
        <section className="auth-form-side" aria-label="Autenticación de Benefy">
          {children}
        </section>
        <aside className="auth-aside" aria-label="Benefy para negocios">
          <div className="auth-aside-inner">
            <div className="auth-aside-brand">
              <img src={logoMark} alt="" width="488" height="319" />
              <span>Benefy para negocios</span>
            </div>
            <h2>Cada visita puede ser el inicio de la siguiente.</h2>
            <p>Un solo lugar para tu programa de lealtad, tus sucursales y tu equipo.</p>
            <ol className="auth-loop">
              <li>
                <span className="auth-loop-icon" aria-hidden="true">
                  <FontAwesomeIcon icon={faQrcode} />
                </span>
                <div>
                  <strong>Visita registrada</strong>
                  <small>Tu cliente escanea el QR de la sucursal.</small>
                </div>
              </li>
              <li>
                <span className="auth-loop-icon" aria-hidden="true">
                  <FontAwesomeIcon icon={faStamp} />
                </span>
                <div>
                  <strong>Puntos o sellos</strong>
                  <small>El programa avanza con cada visita.</small>
                </div>
              </li>
              <li>
                <span className="auth-loop-icon" aria-hidden="true">
                  <FontAwesomeIcon icon={faGift} />
                </span>
                <div>
                  <strong>Recompensa entregada</strong>
                  <small>El equipo valida el beneficio una sola vez.</small>
                </div>
              </li>
            </ol>
            <p className="auth-aside-foot">
              <FontAwesomeIcon icon={faCheck} aria-hidden="true" />
              Plan gratis incluido
            </p>
          </div>
        </aside>
      </main>
    </div>
  );
}
