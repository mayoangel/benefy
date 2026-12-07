import { PortalPageHeader, PortalForm, PortalFormSection } from '../components/PortalUI';
import { useRequestGuard } from '../hooks/useRequestGuard';
import { useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { FormEvent, useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { useAuth } from '../../auth/AuthProvider.tsx';
import { api } from '../../lib/api.ts';
import { membresiaDelNegocio } from '../../lib/portal.ts';
import type { NegocioDetalle } from '../../lib/types.ts';
import BranchQRDialog from '../components/BranchQRDialog.tsx';
import { PortalError, PortalLoading } from '../components/PortalState.tsx';
import PlanPanel from '../components/PlanPanel.tsx';
import { usePlan } from '../hooks/usePlan.ts';

const tiposImagen = ['logo', 'banner'] as const;
type TipoImagen = typeof tiposImagen[number];
const formatosImagen = ['image/jpeg', 'image/png', 'image/webp'];

function SelectorImagen({ tipo, url, archivo, onChange, onRemove }: {
  tipo: TipoImagen;
  url: string | null;
  archivo?: File;
  onChange: (file: File) => void;
  onRemove: () => void;
}) {
  const [vistaPrevia, setVistaPrevia] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!archivo) {
      setVistaPrevia(null);
      setError(null);
      return;
    }
    const local = URL.createObjectURL(archivo);
    setVistaPrevia(local);
    return () => URL.revokeObjectURL(local);
  }, [archivo]);

  const imagen = vistaPrevia ?? url;
  const inputId = `business-image-${tipo}`;
  return (
    <div className="portal-brand-image">
      <label htmlFor={inputId}>
        <span>{tipo === 'logo' ? 'Subir logo' : 'Subir banner'}</span>
        <input id={inputId} name={inputId} type="file" accept={formatosImagen.join(',')}
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = '';
            if (!file) return;
            if (!formatosImagen.includes(file.type) || !file.size || file.size > 5 * 1024 * 1024) {
              setError('Elige una imagen JPG, PNG o WebP de hasta 5 MB.');
              return;
            }
            setError(null);
            onChange(file);
          }}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      {archivo && <p className="portal-muted">Archivo seleccionado: {archivo.name}</p>}
      {imagen && <img className={`portal-brand-image-${tipo}`} src={imagen} alt={`Vista previa del ${tipo}`} />}
      {(archivo || url) && (
        <button className="portal-button-secondary" type="button" onClick={() => {
          setError(null);
          onRemove();
        }}>
          {archivo ? 'Cancelar selección' : `Quitar ${tipo}`}
        </button>
      )}
    </div>
  );
}

function firmaNegocio(negocio: NegocioDetalle) {
  return JSON.stringify({
    nombre: negocio.nombre,
    descripcion: negocio.descripcion ?? '',
    direccion: negocio.direccion,
    telefono: negocio.telefono ?? '',
    correo: negocio.correo,
    logo_url: negocio.logo_url ?? '',
    banner_url: negocio.banner_url ?? '',
    zona_horaria: negocio.zona_horaria,
    categoria: negocio.categoria,
  });
}

export default function BusinessSettingsPage() {
  const { context, refreshContext } = useAuth();
  const { negocioId } = useParams();
  const id = Number(negocioId);
  const membresia = membresiaDelNegocio(context, id);
  const { plan, reload: recargarPlan } = usePlan(id);
  const [negocio, setNegocio] = useState<NegocioDetalle | null>(null);
  const [original, setOriginal] = useState<NegocioDetalle | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [mostrarQr, setMostrarQr] = useState(false);
  const [imagenes, setImagenes] = useState<Partial<Record<TipoImagen, File>>>({});
  const [versionSelectores, setVersionSelectores] = useState(0);
  const dirty = Object.keys(imagenes).length > 0
    || Boolean(negocio && original && firmaNegocio(negocio) !== firmaNegocio(original));
  const { confirmClose } = useUnsavedChanges(dirty);

  const requestGuard = useRequestGuard(Number(negocioId));
  const cargar = useCallback(async () => {
    const vigente = requestGuard();
    setLoading(true);
    setError(null);
    try {
      const respuesta = await api.getBusinessDetail(id);
      if (!vigente()) return;
      setNegocio(respuesta);
      setOriginal(respuesta);
      setImagenes({});
    } catch (err) {
      if (!vigente()) return;
      setError(err instanceof Error ? err.message : 'No se pudo cargar el negocio.');
    } finally {
      if (vigente()) setLoading(false);
    }
  }, [requestGuard, id]);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  function actualizar(campo: keyof NegocioDetalle, valor: string) {
    setNegocio((actual) => actual ? { ...actual, [campo]: valor } : actual);
    setOk(null);
  }

  function seleccionarImagen(
    archivo: File | null,
    actualizarArchivo: (archivo: File | null) => void,
  ) {
    if (!archivo) return;
    const tipoValido = ['image/jpeg', 'image/png', 'image/webp'].includes(archivo.type)
      || /\.(jpe?g|png|webp)$/i.test(archivo.name);
    if (!tipoValido) {
      actualizarArchivo(null);
      setError('Selecciona una imagen PNG, JPG o WebP.');
      return;
    }
    if (!archivo.size || archivo.size > 5 * 1024 * 1024) {
      actualizarArchivo(null);
      setError('La imagen debe pesar más de 0 y no exceder 5 MB.');
      return;
    }
    actualizarArchivo(archivo);
    setError(null);
    setOk(null);
  }

  async function guardar(event: FormEvent) {
    event.preventDefault();
    if (!negocio || negocio.id !== id || busy) return;
    const vigente = requestGuard();
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      const urls: Partial<Record<`${TipoImagen}_url`, string | null>> = {};
      const hayArchivos = Object.keys(imagenes).length > 0;
      for (const tipo of tiposImagen) {
        const archivo = imagenes[tipo];
        const campo = `${tipo}_url` as const;
        if (archivo) urls[campo] = await api.uploadBusinessImage(id, tipo, archivo);
        else if (!hayArchivos || negocio[campo] !== original?.[campo]) {
          urls[campo] = negocio[campo] || '';
        }
        if (!vigente()) return;
      }
      const actualizado = await api.updateBusiness(id, {
        nombre: negocio.nombre,
        descripcion: negocio.descripcion ?? '',
        direccion: negocio.direccion,
        telefono: negocio.telefono ?? '',
        correo: negocio.correo,
        ...urls,
        zona_horaria: negocio.zona_horaria,
        categoria: negocio.categoria,
      });
      if (!vigente()) return;
      setNegocio(actualizado);
      setOriginal(actualizado);
      setImagenes({});
      setOk('Los datos del negocio se guardaron.');
      await refreshContext();
    } catch (err) {
      if (vigente()) setError(err instanceof Error ? err.message : 'No se pudo guardar.');
    } finally {
      setBusy(false);
    }
  }

  if (membresia?.rol_comercio !== 'dueno') {
    return <PortalError message="Solo el propietario puede editar el negocio." />;
  }
  if (loading) return <PortalLoading />;
  if (!negocio) return <PortalError message={error ?? 'Negocio no disponible.'} onRetry={() => void cargar()} />;

  return (
    <section className="portal-page">
      <PortalPageHeader eyebrow="Administración" title="Datos del negocio" description={<>Información pública y de contacto que verán tus clientes.</>}>
        <button
          className="portal-button-secondary"
          type="button"
          onClick={() => setMostrarQr(true)}
          disabled={!negocio.qr_uuid}
        >
          Ver QR del negocio
        </button>
        <Link className="portal-button-secondary" to={`/portal/negocio/${negocio.id}/sucursales`}>
          Gestionar sucursales
        </Link>
      </PortalPageHeader>

      {error ? <PortalError title="No se pudieron guardar los cambios" message={error} /> : null}
      {ok ? <div className="portal-note" role="status">{ok}</div> : null}

      <PortalForm onSubmit={guardar} aria-busy={busy}>
        <PortalFormSection disabled={busy} title="Identidad del negocio" description="El nombre y la descripción que conocen tus clientes.">
<label htmlFor="portal-businesssettings-1">
            <span>Nombre comercial</span>
            <input id="portal-businesssettings-1" name="nombre"
              value={negocio.nombre}
              onChange={(event) => actualizar('nombre', event.target.value)}
              required
            />
          </label>
<label className="portal-form-wide" htmlFor="portal-businesssettings-2">
            <span>Descripción</span>
            <textarea id="portal-businesssettings-2" name="descripcion"
              rows={3}
              value={negocio.descripcion ?? ''}
              onChange={(event) => actualizar('descripcion', event.target.value)}
            />
          </label>
        </PortalFormSection>
        <PortalFormSection disabled={busy} title="Ubicación y contacto" description="Mantén tus datos de contacto y zona horaria actualizados.">
<label htmlFor="portal-businesssettings-3">
            <span>Correo del negocio</span>
            <input id="portal-businesssettings-3" name="correo"
              type="email" autoComplete="section-business email"
              value={negocio.correo}
              onChange={(event) => actualizar('correo', event.target.value)}
              required
            />
          </label>
<label htmlFor="portal-businesssettings-4">
            <span>Teléfono</span>
            <input id="portal-businesssettings-4" name="telefono"
              inputMode="tel" autoComplete="section-business tel"
              value={negocio.telefono ?? ''}
              onChange={(event) => actualizar('telefono', event.target.value)}
            />
          </label>
<label htmlFor="portal-businesssettings-5">
            <span>Zona horaria</span>
            <input id="portal-businesssettings-5" name="zona_horaria"
              value={negocio.zona_horaria}
              onChange={(event) => actualizar('zona_horaria', event.target.value)}
              required
            />
          </label>
<label className="portal-form-wide" htmlFor="portal-businesssettings-6">
            <span>Dirección</span>
            <input id="portal-businesssettings-6" name="direccion"
              value={negocio.direccion}
              onChange={(event) => actualizar('direccion', event.target.value)}
            />
          </label>
        </PortalFormSection>
        <PortalFormSection disabled={busy} title="Recursos de marca" description="JPG, PNG o WebP de hasta 5 MB por imagen.">
          {tiposImagen.map((tipo) => (
            <SelectorImagen
              key={`${id}-${tipo}-${versionSelectores}`}
              tipo={tipo}
              url={negocio[`${tipo}_url`]}
              archivo={imagenes[tipo]}
              onChange={(file) => {
                setImagenes((actual) => ({ ...actual, [tipo]: file }));
                setOk(null);
              }}
              onRemove={() => {
                if (imagenes[tipo]) {
                  setImagenes((actual) => {
                    const siguiente = { ...actual };
                    delete siguiente[tipo];
                    return siguiente;
                  });
                } else {
                  actualizar(`${tipo}_url`, '');
                }
              }}
            />
          ))}
        </PortalFormSection>
        <div className="portal-form-actions">
          <span className={negocio.status ? 'portal-badge is-on' : 'portal-badge'}>
            {negocio.status ? 'Negocio activo' : 'Negocio inactivo'}
          </span>
          <button
            className="portal-button-secondary"
            type="button"
            disabled={busy || !dirty}
            onClick={() => confirmClose(() => {
              if (original) setNegocio(original);
              setImagenes({});
              setVersionSelectores((version) => version + 1);
              setError(null);
              setOk('Cambios descartados.');
            })}
          >
            Descartar cambios
          </button>
          <button className="portal-button" type="submit" disabled={busy}>
            {busy ? 'Guardando...' : 'Guardar cambios'}
          </button>
        </div>
      </PortalForm>

      {plan ? <PlanPanel plan={plan} /> : null}

      {mostrarQr ? (
        <BranchQRDialog
          kind="negocio"
          businessName={negocio.nombre}
          branch={{
            id: 0,
            nombre: 'Negocio completo',
            negocio: id,
            status: negocio.status,
            qr_uuid: negocio.qr_uuid,
          }}
          onRegenerate={async () => {
            const { qr_uuid } = await api.rotateVisitQr('negocio', id, negocio.qr_uuid);
            setNegocio((actual) => actual?.id === id ? { ...actual, qr_uuid } : actual);
            setOriginal((actual) => actual?.id === id ? { ...actual, qr_uuid } : actual);
          }}
          onClose={() => setMostrarQr(false)}
        />
      ) : null}
    </section>
  );
}
