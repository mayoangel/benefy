import { FormEvent, useEffect, useRef, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faBuilding, faEnvelope, faStore } from '@fortawesome/free-solid-svg-icons';

import { useAuth } from '../auth/AuthProvider.tsx';
import AuthLayout from '../components/AuthLayout.tsx';
import { AuthPanel } from '../components/auth/AuthPanel.tsx';
import { AuthField } from '../components/auth/AuthFields.tsx';
import { AuthAlert, AuthSubmit } from '../components/auth/AuthFeedback.tsx';
import { api } from '../lib/api.ts';
import type { CategoriaResumen } from '../lib/types.ts';

export default function NewBusinessPage() {
  const { createBusiness, needsProfile, context } = useAuth();
  const navigate = useNavigate();
  const [categorias, setCategorias] = useState<CategoriaResumen[]>([]);
  const [nombre, setNombre] = useState('');
  const [direccion, setDireccion] = useState('');
  const [correo, setCorreo] = useState('');
  const [telefono, setTelefono] = useState('');
  const [categoria, setCategoria] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nombreRef = useRef<HTMLInputElement>(null);
  const direccionRef = useRef<HTMLInputElement>(null);
  const correoRef = useRef<HTMLInputElement>(null);
  const categoriaRef = useRef<HTMLSelectElement>(null);

  useEffect(() => {
    api.getCategories()
      .then((data) => {
        setCategorias(data);
        if (data[0]) setCategoria(String(data[0].id));
      })
      .catch((err) => setError(
        err instanceof Error ? err.message : 'No se pudieron cargar las categorías.',
      ));
  }, []);

  if (needsProfile) {
    return <Navigate to="/completar-perfil" replace />;
  }

  const negocioPropio = context?.membresias.find(
    (item) => item.rol_comercio === 'dueno' && item.status,
  );
  if (negocioPropio) {
    return <Navigate to={`/portal/negocio/${negocioPropio.negocio.id}`} replace />;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!nombre.trim()) {
      setError('Ingresa el nombre del negocio.');
      nombreRef.current?.focus();
      return;
    }
    if (!direccion.trim()) {
      setError('Ingresa la dirección del negocio.');
      direccionRef.current?.focus();
      return;
    }
    if (!correo.trim()) {
      setError('Ingresa el correo del negocio.');
      correoRef.current?.focus();
      return;
    }
    if (!categoria) {
      setError('Selecciona la categoría del negocio.');
      categoriaRef.current?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await createBusiness({
        nombre: nombre.trim(),
        direccion: direccion.trim(),
        correo: correo.trim().toLowerCase(),
        telefono: telefono.trim() || undefined,
        categoria: Number(categoria),
      });
      const primera = updated?.membresias[0];
      navigate(
        primera ? `/portal/negocio/${primera.negocio.id}` : '/portal',
        { replace: true },
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo registrar el negocio.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <AuthPanel
        title="Registra tu negocio"
        description="Crea tu negocio y tu membresía de propietario. Después podrás añadir sucursales e invitar a tu equipo."
        footer={<Link to="/portal">Volver al portal</Link>}
      >
        {error ? <AuthAlert tone="error">{error}</AuthAlert> : null}
        <form className="auth-form" onSubmit={submit} noValidate>
          <AuthField
            id="new-business-name"
            name="nombre"
            ref={nombreRef}
            label="Nombre del negocio"
            autoComplete="organization"
            placeholder="Ej. Café Nómada"
            value={nombre}
            onChange={(event) => setNombre(event.target.value)}
            leadingIcon={<FontAwesomeIcon icon={faStore} />}
            disabled={busy}
          />
          <AuthField
            id="new-business-address"
            name="direccion"
            ref={direccionRef}
            label="Dirección"
            autoComplete="street-address"
            placeholder="Calle, número y colonia"
            value={direccion}
            onChange={(event) => setDireccion(event.target.value)}
            leadingIcon={<FontAwesomeIcon icon={faBuilding} />}
            disabled={busy}
          />
          <AuthField
            id="new-business-email"
            name="correo"
            ref={correoRef}
            label="Correo del negocio"
            type="email"
            autoComplete="email"
            inputMode="email"
            autoCapitalize="none"
            spellCheck={false}
            placeholder="contacto@negocio.com"
            value={correo}
            onChange={(event) => setCorreo(event.target.value)}
            leadingIcon={<FontAwesomeIcon icon={faEnvelope} />}
            disabled={busy}
          />
          <AuthField
            id="new-business-phone"
            name="telefono"
            label="Teléfono (opcional)"
            type="tel"
            autoComplete="tel"
            inputMode="tel"
            placeholder="664 123 4567"
            value={telefono}
            onChange={(event) => setTelefono(event.target.value)}
            disabled={busy}
          />
          <div className="auth-field">
            <label htmlFor="new-business-category">Categoría</label>
            <div className="auth-control">
              <select
                ref={categoriaRef}
                id="new-business-category"
                name="categoria"
                className="auth-input"
                value={categoria}
                onChange={(event) => setCategoria(event.target.value)}
                disabled={busy}
                required
              >
                <option value="">Selecciona una categoría</option>
                {categorias.map((item) => (
                  <option key={item.id} value={item.id}>{item.nombre}</option>
                ))}
              </select>
            </div>
          </div>
          <AuthSubmit loading={busy} loadingLabel="Registrando…">
            Crear negocio
          </AuthSubmit>
        </form>
      </AuthPanel>
    </AuthLayout>
  );
}
