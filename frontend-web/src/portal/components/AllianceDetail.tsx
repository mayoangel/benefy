import { useCallback, useEffect, useId, useRef, useState } from 'react';

import { ApiError, api } from '../../lib/api.ts';
import type {
  AlianzaDetalle,
  EstadoAlianza,
  RecompensaAlianza,
  SucursalResumen,
} from '../../lib/types.ts';
import { usePortalConfirmation } from './PortalConfirmation.tsx';
import { PortalEmpty, PortalError, PortalLoading } from './PortalState.tsx';
import { useRequestGuard } from '../hooks/useRequestGuard.ts';
import { useUnsavedChanges } from '../hooks/useUnsavedChanges.ts';
import AllianceBenefitCard from './AllianceBenefitCard.tsx';
import AllianceBenefitForm, {
  type BeneficioFormValues,
} from './AllianceBenefitForm.tsx';

const ESTADOS: Record<EstadoAlianza, { texto: string; clase: string }> = {
  pendiente: { texto: 'Pendiente', clase: 'is-soon' },
  activa: { texto: 'Activa', clase: 'is-on' },
  finalizada: { texto: 'Finalizada', clase: '' },
  rechazada: { texto: 'Rechazada', clase: 'is-danger' },
};

const ACCIONES: Record<string, string> = {
  solicitud: 'Propuesta enviada',
  aceptacion: 'Alianza aceptada',
  rechazo: 'Propuesta rechazada',
  finalizacion: 'Alianza finalizada',
  recompensa: 'Beneficio creado',
  beneficio_editado: 'Beneficio actualizado',
  beneficio_desactivado: 'Beneficio desactivado',
  beneficio_aprobado: 'Beneficio aprobado',
  beneficio_rechazado: 'Beneficio rechazado',
  beneficio_revocado: 'Autorización revocada',
};

const ERRORES: Record<string, string> = {
  campo_inmutable: 'Las condiciones económicas ya fueron aprobadas. Desactiva el beneficio y crea uno nuevo para cambiarlas.',
  aprobacion_invalida: 'Otro propietario ya respondió esta solicitud. Actualiza la página para ver el estado.',
  sin_permiso_alianza: 'Solo el propietario del negocio que aporta los puntos puede aprobar o revocar este beneficio.',
  funcionalidad_no_disponible: 'La modalidad de beneficios con puntos no está habilitada en este entorno.',
  limite_plan: 'Alcanzaste el límite de recompensas de tu plan. Desactiva otra o revisa tu plan.',
  sucursal_no_autorizada: 'La sucursal seleccionada no está autorizada para este beneficio.',
};

function fecha(value: string) {
  return new Date(value).toLocaleDateString('es-MX', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

function fechaHora(value: string) {
  return new Date(value).toLocaleString('es-MX', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function diasHasta(value: string) {
  return Math.max(0, Math.floor((new Date(value).getTime() - Date.now()) / 86400000));
}

function estadoAlianza(detalle: AlianzaDetalle) {
  if (detalle.status === 'activa' && !detalle.vigente) {
    return new Date(detalle.fecha_inicio) > new Date()
      ? { texto: 'Programada', clase: 'is-soon' }
      : { texto: 'Vencida', clase: 'is-danger' };
  }
  return ESTADOS[detalle.status];
}

function isoLocal(value: string) {
  return value ? new Date(value).toISOString() : null;
}

function mensajeError(err: unknown, respaldo: string) {
  if (err instanceof ApiError) {
    const codigo = err.codigo;
    if (codigo && ERRORES[codigo]) return ERRORES[codigo];
    return err.message || respaldo;
  }
  return err instanceof Error ? err.message : respaldo;
}

type Editor = { mode: 'create' } | { mode: 'edit'; recompensa: RecompensaAlianza };

export default function AllianceDetail({
  businessId,
  allianceId,
  onClose,
  onChanged,
}: {
  businessId: number;
  allianceId: number;
  onClose: () => void;
  onChanged: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  const { confirm, confirmation } = usePortalConfirmation();
  const [detalle, setDetalle] = useState<AlianzaDetalle | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [formDirty, setFormDirty] = useState(false);
  const [sucursales, setSucursales] = useState<SucursalResumen[]>([]);
  const requestGuard = useRequestGuard(businessId);
  const { confirmClose } = useUnsavedChanges(formDirty);

  const cargar = useCallback(async () => {
    const vigente = requestGuard();
    setLoading(true);
    setError(null);
    try {
      const respuesta = await api.getAlliance(businessId, allianceId);
      if (!vigente()) return;
      setDetalle(respuesta);
    } catch (err) {
      if (!vigente()) return;
      setError(mensajeError(err, 'No se pudo cargar la alianza.'));
    } finally {
      if (vigente()) setLoading(false);
    }
  }, [requestGuard, businessId, allianceId]);

  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
    void cargar();
  }, [cargar]);

  useEffect(() => {
    let activo = true;
    api.getBranches()
      .then((datos) => {
        if (activo) setSucursales(datos.filter((item) => item.negocio === businessId && item.status));
      })
      .catch(() => {
        // Las sucursales son opcionales; el backend valida las seleccionadas.
      });
    return () => { activo = false; };
  }, [businessId]);

  function solicitarCierre() {
    if (busy) return;
    confirmClose(onClose);
  }

  async function responder(aceptar: boolean) {
    if (!detalle) return;
    const confirmado = await confirm({
      title: aceptar ? '¿Aceptar la alianza?' : '¿Rechazar la solicitud?',
      message: aceptar
        ? `La alianza con ${detalle.negocio1.nombre} quedará activa y podrán agregar beneficios.`
        : 'La solicitud quedará rechazada. Podrás recibir una nueva propuesta más adelante.',
      action: aceptar ? 'Aceptar alianza' : 'Rechazar solicitud',
    });
    if (!confirmado) return;
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      const actualizada = aceptar
        ? await api.acceptAlliance(businessId, allianceId)
        : await api.rejectAlliance(businessId, allianceId);
      setDetalle(actualizada);
      setOk(aceptar ? 'La alianza está activa.' : 'La solicitud fue rechazada.');
      onChanged();
    } catch (err) {
      setError(mensajeError(err, 'No se pudo responder la solicitud.'));
    } finally {
      setBusy(false);
    }
  }

  async function finalizar() {
    if (!detalle) return;
    const confirmado = await confirm({
      title: '¿Finalizar la alianza?',
      message: 'Los beneficios dejarán de emitirse y no se podrán adquirir nuevos cupones. Los cupones ya obtenidos conservan su vigencia.',
      action: 'Finalizar alianza',
    });
    if (!confirmado) return;
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      const actualizada = await api.finalizeAlliance(businessId, allianceId);
      setDetalle(actualizada);
      setOk('La alianza quedó finalizada. Los cupones existentes siguen vigentes.');
      onChanged();
    } catch (err) {
      setError(mensajeError(err, 'No se pudo finalizar la alianza.'));
    } finally {
      setBusy(false);
    }
  }

  async function cambiarAprobacion(recompensa: RecompensaAlianza, accion: 'aprobar' | 'rechazar' | 'revocar') {
    const confirmado = await confirm({
      title: accion === 'aprobar'
        ? '¿Aprobar este beneficio?'
        : accion === 'rechazar' ? '¿Rechazar este beneficio?' : '¿Revocar la autorización?',
      message: accion === 'aprobar'
        ? `Los clientes podrán usar sus puntos de tu negocio para obtener “${recompensa.titulo}”.`
        : accion === 'rechazar'
          ? 'El beneficio no se publicará en el catálogo de tus clientes.'
          : 'Se bloquearán nuevas adquisiciones. Los cupones ya emitidos seguirán siendo canjeables.',
      action: accion === 'aprobar' ? 'Aprobar beneficio' : accion === 'rechazar' ? 'Rechazar beneficio' : 'Revocar autorización',
    });
    if (!confirmado) return;
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      if (accion === 'aprobar') await api.approveAllianceReward(recompensa.id);
      else if (accion === 'rechazar') await api.rejectAllianceReward(recompensa.id);
      else await api.revokeAllianceReward(recompensa.id);
      setOk(accion === 'aprobar'
        ? 'Beneficio aprobado y disponible para tus clientes.'
        : accion === 'rechazar' ? 'Beneficio rechazado.' : 'Autorización revocada.');
      await cargar();
      onChanged();
    } catch (err) {
      setError(mensajeError(err, 'No se pudo actualizar la aprobación.'));
    } finally {
      setBusy(false);
    }
  }

  async function cambiarEstado(recompensa: RecompensaAlianza) {
    const confirmado = await confirm({
      title: recompensa.status ? '¿Desactivar este beneficio?' : '¿Activar este beneficio?',
      message: recompensa.status
        ? 'Dejarán de emitirse o adquirirse nuevos cupones. Los cupones ya emitidos conservan su vigencia.'
        : 'El beneficio volverá a estar disponible según sus condiciones y campaña.',
      action: recompensa.status ? 'Desactivar beneficio' : 'Activar beneficio',
    });
    if (!confirmado) return;
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      await api.updateAllianceReward(recompensa.id, { status: !recompensa.status });
      setOk(recompensa.status ? 'Beneficio desactivado.' : 'Beneficio activado.');
      await cargar();
      onChanged();
    } catch (err) {
      setError(mensajeError(err, 'No se pudo cambiar el beneficio.'));
    } finally {
      setBusy(false);
    }
  }

  function construirPayload(values: BeneficioFormValues) {
    const base: Record<string, unknown> = {
      titulo: values.titulo.trim(),
      descripcion: values.descripcion.trim(),
      terminos_condiciones: values.terminos_condiciones.trim(),
      frecuencia_obtencion: values.frecuencia_obtencion,
      maximo_por_cliente: values.maximo_por_cliente ? Number(values.maximo_por_cliente) : null,
      cantidad_disponible: values.cantidad_disponible === '' ? null : Number(values.cantidad_disponible),
      campana_inicio: isoLocal(values.campana_inicio),
      campana_fin: isoLocal(values.campana_fin),
      ambito_canje: values.ambito_canje,
      sucursales_autorizadas: values.ambito_canje === 'seleccionadas'
        ? values.sucursales_autorizadas : [],
      status: values.status,
    };

    if (editor?.mode === 'create') {
      return {
        ...base,
        modalidad_alianza: values.modalidad_alianza,
        negocio_fuente: aliado?.id,
        costo_desbloqueo: values.modalidad_alianza === 'puntos'
          ? Number(values.costo_desbloqueo) : 0,
        tipo: values.tipo,
        descuento: values.tipo === 'gratis' ? null : Number(values.descuento),
        vigencia_dias: Number(values.vigencia_dias),
      };
    }

    if (editor?.mode === 'edit') {
      const recompensa = editor.recompensa;
      if (recompensa.modalidad_alianza === 'puntos' && recompensa.aprobacion_fuente === 'aprobada') {
        return {
          titulo: values.titulo.trim(),
          descripcion: values.descripcion.trim(),
          status: values.status,
        };
      }
      if (recompensa.modalidad_alianza === 'puntos') {
        return {
          ...base,
          negocio_fuente: aliado?.id,
          tipo: values.tipo,
          descuento: values.tipo === 'gratis' ? null : Number(values.descuento),
          costo_desbloqueo: Number(values.costo_desbloqueo),
        };
      }
      return base;
    }
    return base;
  }

  async function guardarBeneficio(values: BeneficioFormValues) {
    if (!detalle || !editor) return;
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      const payload = construirPayload(values);
      if (editor.mode === 'create') {
        await api.createAllianceReward(businessId, allianceId, payload);
        setOk(values.modalidad_alianza === 'puntos'
          ? 'Beneficio enviado. El aliado debe aprobarlo antes de publicarse.'
          : 'Beneficio creado y disponible para clientes del aliado.');
      } else {
        await api.updateAllianceReward(editor.recompensa.id, payload);
        setOk(editor.recompensa.modalidad_alianza === 'puntos'
          && editor.recompensa.aprobacion_fuente === 'aprobada'
          ? 'Datos del beneficio actualizados.'
          : 'Beneficio actualizado. Si cambiaste condiciones económicas, el aliado deberá aprobarlo de nuevo.');
      }
      setEditor(null);
      setFormDirty(false);
      await cargar();
      onChanged();
    } catch (err) {
      setError(mensajeError(err, 'No se pudo guardar el beneficio.'));
    } finally {
      setBusy(false);
    }
  }

  function cancelarEditor() {
    confirmClose(() => {
      setEditor(null);
      setFormDirty(false);
      setError(null);
    });
  }

  const estado = detalle ? estadoAlianza(detalle) : ESTADOS.pendiente;
  const miNegocio = detalle
    ? (detalle.negocio1.id === businessId ? detalle.negocio1 : detalle.negocio2)
    : null;
  const aliado = detalle
    ? (detalle.negocio1.id === businessId ? detalle.negocio2 : detalle.negocio1)
    : null;
  const ofrecidos = detalle?.recompensas.filter((item) => item.negocio === businessId) ?? [];
  const recibidos = detalle?.recompensas.filter((item) => item.negocio !== businessId) ?? [];
  const nombreEmisor = (recompensa: RecompensaAlianza) => {
    if (!detalle) return '';
    return recompensa.negocio === detalle.negocio1.id
      ? detalle.negocio1.nombre : detalle.negocio2.nombre;
  };
  const nombreFuente = (recompensa: RecompensaAlianza) => {
    if (!detalle) return '';
    return recompensa.negocio_fuente === detalle.negocio1.id
      ? detalle.negocio1.nombre : recompensa.negocio_fuente === detalle.negocio2.id
        ? detalle.negocio2.nombre : '';
  };
  const puedeAgregar = detalle?.puede_agregar_beneficio === true
    && detalle.status === 'activa' && detalle.vigente;

  return (
    <dialog
      ref={dialog}
      className="portal-alliance-dialog"
      aria-labelledby={`${id}-title`}
      onCancel={(event) => {
        event.preventDefault();
        solicitarCierre();
      }}
    >
      <div className="portal-alliance-head">
        <div>
          <span className="portal-eyebrow">Alianza comercial</span>
          <h2 id={`${id}-title`}>
            {loading || !detalle ? 'Detalle de la alianza' : aliado?.nombre ?? 'Alianza'}
          </h2>
          {detalle ? (
            <p>
              {detalle.status === 'pendiente' && detalle.direccion === 'enviada'
                ? `Propuesta enviada a ${aliado?.nombre ?? 'tu aliado'}`
                : detalle.direccion === 'recibida'
                  ? `Solicitud recibida de ${aliado?.nombre ?? 'tu aliado'}`
                  : `Alianza con ${aliado?.nombre ?? 'tu aliado'}`}
              {' · '}Tú: {miNegocio?.nombre}
            </p>
          ) : null}
        </div>
        <button type="button" className="portal-button-secondary" onClick={solicitarCierre} disabled={busy}>
          Cerrar
        </button>
      </div>

      {confirmation}

      {loading ? <PortalLoading label="Cargando alianza..." /> : null}
      {error && !loading ? <PortalError message={error} onRetry={() => void cargar()} /> : null}
      {ok ? <p className="portal-note" role="status">{ok}</p> : null}

      {detalle && !loading ? (
        <>
          <div className="portal-alliance-summary">
            <div>
              <span className={`portal-badge ${estado.clase}`}>{estado.texto}</span>
              <p>{detalle.condicion_participacion}</p>
              <small className="portal-muted">Mensaje de la propuesta</small>
            </div>
            <dl className="portal-details">
              <div><dt>Vigencia</dt><dd>{fecha(detalle.fecha_inicio)} — {fecha(detalle.fecha_fin)}</dd></div>
              <div><dt>Solicitada</dt><dd>{fecha(detalle.fecha_solicitud)}</dd></div>
              {detalle.fecha_respuesta ? <div><dt>Respondida</dt><dd>{fechaHora(detalle.fecha_respuesta)}</dd></div> : null}
              {detalle.creado_por_correo ? <div><dt>Propuesta por</dt><dd>{detalle.creado_por_correo}</dd></div> : null}
              {detalle.respondido_por_correo ? <div><dt>Respondida por</dt><dd>{detalle.respondido_por_correo}</dd></div> : null}
            </dl>
          </div>

          {detalle.status === 'pendiente' && detalle.direccion === 'recibida' ? (
            <div className="portal-alliance-actions">
              <button type="button" className="portal-button" onClick={() => void responder(true)} disabled={busy}>
                Aceptar alianza
              </button>
              <button type="button" className="portal-button-secondary" onClick={() => void responder(false)} disabled={busy}>
                Rechazar
              </button>
            </div>
          ) : null}

          {detalle.status === 'activa' && detalle.puede_finalizar ? (
            <div className="portal-alliance-actions">
              <button type="button" className="portal-button-secondary" onClick={() => void finalizar()} disabled={busy}>
                Finalizar alianza
              </button>
            </div>
          ) : null}

          <section className="portal-alliance-section" aria-labelledby={`${id}-ofrecemos`}>
            <div className="portal-alliance-section-head">
              <div>
                <h3 id={`${id}-ofrecemos`}>Beneficios que ofrecemos</h3>
                <p className="portal-muted">
                  Recompensas de tu negocio para los clientes de {aliado?.nombre ?? 'tu aliado'}.
                </p>
              </div>
              {puedeAgregar && !editor ? (
                <button type="button" className="portal-button" onClick={() => setEditor({ mode: 'create' })}>
                  Crear beneficio
                </button>
              ) : null}
            </div>

            {editor ? (
              <AllianceBenefitForm
                key={editor.mode === 'edit' ? `edit-${editor.recompensa.id}` : 'create'}
                aliado={aliado ? { id: aliado.id, nombre: aliado.nombre } : { id: 0, nombre: 'tu aliado' }}
                recompensa={editor.mode === 'edit' ? editor.recompensa : undefined}
                sucursales={sucursales}
                diasMaximos={Math.max(1, diasHasta(detalle.fecha_fin) + 1)}
                busy={busy}
                error={error}
                onCancel={cancelarEditor}
                onSubmit={(values) => void guardarBeneficio(values)}
                onDirtyChange={setFormDirty}
              />
            ) : null}

            {ofrecidos.length > 0 ? (
              <ul className="portal-alliance-benefits">
                {ofrecidos.map((recompensa) => (
                  <AllianceBenefitCard
                    key={recompensa.id}
                    recompensa={recompensa}
                    negocioNombre={nombreEmisor(recompensa)}
                    aliadoNombre={nombreFuente(recompensa)}
                    esPropio
                    busy={busy}
                    onEdit={() => {
                      setError(null);
                      setOk(null);
                      setEditor({ mode: 'edit', recompensa });
                    }}
                    onToggle={() => void cambiarEstado(recompensa)}
                  />
                ))}
              </ul>
            ) : !editor ? (
              <PortalEmpty
                title="Aún no ofreces beneficios"
                message={puedeAgregar
                  ? 'Crea el primer beneficio para los clientes de tu aliado.'
                  : 'La alianza debe estar activa para configurar beneficios.'}
              />
            ) : null}
          </section>

          <section className="portal-alliance-section" aria-labelledby={`${id}-recibimos`}>
            <div className="portal-alliance-section-head">
              <div>
                <h3 id={`${id}-recibimos`}>Beneficios que recibimos</h3>
                <p className="portal-muted">
                  Recompensas de {aliado?.nombre ?? 'tu aliado'} para tus clientes.
                  {aliado ? ' Cuando usan puntos, se descuentan de tu negocio y tú autorizas el beneficio.' : ''}
                </p>
              </div>
            </div>

            {recibidos.length > 0 ? (
              <ul className="portal-alliance-benefits">
                {recibidos.map((recompensa) => {
                  const esFuente = recompensa.negocio_fuente === businessId;
                  return (
                    <AllianceBenefitCard
                      key={recompensa.id}
                      recompensa={recompensa}
                      negocioNombre={nombreEmisor(recompensa)}
                      aliadoNombre={nombreFuente(recompensa)}
                      esPropio={false}
                      busy={busy}
                      onApprove={esFuente ? () => void cambiarAprobacion(recompensa, 'aprobar') : undefined}
                      onReject={esFuente ? () => void cambiarAprobacion(recompensa, 'rechazar') : undefined}
                      onRevoke={esFuente ? () => void cambiarAprobacion(recompensa, 'revocar') : undefined}
                    />
                  );
                })}
              </ul>
            ) : (
              <PortalEmpty
                title="Sin beneficios del aliado"
                message={`${aliado?.nombre ?? 'Tu aliado'} aún no ofrece beneficios a tus clientes.`}
              />
            )}
          </section>

          <section className="portal-alliance-section" aria-labelledby={`${id}-historial`}>
            <h3 id={`${id}-historial`}>Historial</h3>
            <ol className="portal-alliance-timeline">
              {detalle.eventos.map((evento) => (
                <li key={evento.id}>
                  <strong>{ACCIONES[evento.accion] ?? evento.accion}</strong>
                  <span>{evento.detalle}</span>
                  <small>{fechaHora(evento.fecha)}{evento.actor_correo ? ` · ${evento.actor_correo}` : ''}</small>
                </li>
              ))}
            </ol>
          </section>
        </>
      ) : null}
    </dialog>
  );
}
