import { useEffect, useId, useRef, useState, type FormEvent } from 'react';

import type {
  FrecuenciaObtencion,
  RecompensaAlianza,
  SucursalResumen,
} from '../../lib/types.ts';

export type BeneficioFormValues = {
  titulo: string;
  descripcion: string;
  tipo: 'gratis' | 'descuento' | 'descuento_fijo';
  descuento: string;
  costo_desbloqueo: string;
  terminos_condiciones: string;
  vigencia_dias: string;
  cantidad_disponible: string;
  status: boolean;
  modalidad_alianza: 'visita' | 'puntos';
  frecuencia_obtencion: FrecuenciaObtencion;
  maximo_por_cliente: string;
  ambito_canje: 'todas' | 'seleccionadas';
  sucursales_autorizadas: number[];
  campana_inicio: string;
  campana_fin: string;
};

export const BENEFICIO_INICIAL: BeneficioFormValues = {
  titulo: '',
  descripcion: '',
  tipo: 'gratis',
  descuento: '',
  costo_desbloqueo: '0',
  terminos_condiciones: 'Válido para clientes del negocio aliado durante la alianza.',
  vigencia_dias: '7',
  cantidad_disponible: '',
  status: true,
  modalidad_alianza: 'visita',
  frecuencia_obtencion: 'unica',
  maximo_por_cliente: '',
  ambito_canje: 'todas',
  sucursales_autorizadas: [],
  campana_inicio: '',
  campana_fin: '',
};

function isoADatetimeLocal(value: string | null) {
  if (!value) return '';
  const fecha = new Date(value);
  if (Number.isNaN(fecha.getTime())) return '';
  const pad = (numero: number) => String(numero).padStart(2, '0');
  return [
    fecha.getFullYear(),
    '-',
    pad(fecha.getMonth() + 1),
    '-',
    pad(fecha.getDate()),
    'T',
    pad(fecha.getHours()),
    ':',
    pad(fecha.getMinutes()),
  ].join('');
}

export function valoresDesdeRecompensa(recompensa: RecompensaAlianza): BeneficioFormValues {
  return {
    titulo: recompensa.titulo,
    descripcion: recompensa.descripcion,
    tipo: recompensa.tipo,
    descuento: recompensa.descuento ?? '',
    costo_desbloqueo: String(recompensa.costo_desbloqueo ?? 0),
    terminos_condiciones: recompensa.terminos_condiciones,
    vigencia_dias: recompensa.vigencia_dias ? String(recompensa.vigencia_dias) : '',
    cantidad_disponible: recompensa.cantidad_disponible === null
      ? '' : String(recompensa.cantidad_disponible),
    status: recompensa.status,
    modalidad_alianza: recompensa.modalidad_alianza === 'puntos' ? 'puntos' : 'visita',
    frecuencia_obtencion: recompensa.frecuencia_obtencion ?? 'unica',
    maximo_por_cliente: recompensa.maximo_por_cliente === null
      ? '' : String(recompensa.maximo_por_cliente),
    ambito_canje: recompensa.ambito_canje ?? 'todas',
    sucursales_autorizadas: recompensa.sucursales_autorizadas ?? [],
    campana_inicio: isoADatetimeLocal(recompensa.campana_inicio),
    campana_fin: isoADatetimeLocal(recompensa.campana_fin),
  };
}

export default function AllianceBenefitForm({
  aliado,
  recompensa,
  sucursales,
  diasMaximos,
  busy,
  error,
  onCancel,
  onSubmit,
  onDirtyChange,
}: {
  aliado: { id: number; nombre: string };
  recompensa?: RecompensaAlianza;
  sucursales: SucursalResumen[];
  diasMaximos: number;
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onSubmit: (values: BeneficioFormValues) => void;
  onDirtyChange?: (dirty: boolean) => void;
}) {
  const id = useId();
  const esEdicion = Boolean(recompensa);
  const [paso, setPaso] = useState<1 | 2>(esEdicion ? 2 : 1);
  const [values, setValues] = useState<BeneficioFormValues>(() => recompensa
    ? valoresDesdeRecompensa(recompensa)
    : {
      ...BENEFICIO_INICIAL,
      vigencia_dias: String(Math.max(1, Math.min(30, diasMaximos || 7))),
    });
  const [localError, setLocalError] = useState<string | null>(null);
  const inicial = useRef(JSON.stringify(values));

  useEffect(() => {
    onDirtyChange?.(JSON.stringify(values) !== inicial.current);
  }, [values, onDirtyChange]);

  const aprobadaB = recompensa?.modalidad_alianza === 'puntos'
    && recompensa.aprobacion_fuente === 'aprobada';
  const esB = values.modalidad_alianza === 'puntos';
  const economiaEditable = !esEdicion
    || (recompensa?.modalidad_alianza === 'puntos' && !aprobadaB);
  const vigenciaEditable = !esEdicion;

  function actualizar<Clave extends keyof BeneficioFormValues>(
    clave: Clave,
    valor: BeneficioFormValues[Clave],
  ) {
    setValues((actual) => ({ ...actual, [clave]: valor }));
  }

  function validar() {
    if (!values.titulo.trim()) return 'Escribe un título para el beneficio.';
    if (!values.descripcion.trim()) return 'Describe qué obtiene el cliente.';
    if (!values.terminos_condiciones.trim()) return 'Agrega las condiciones de uso.';
    if (esB && economiaEditable && Number(values.costo_desbloqueo) <= 0) {
      return 'El costo en puntos del aliado debe ser mayor que cero.';
    }
    if (values.tipo !== 'gratis' && economiaEditable && Number(values.descuento) <= 0) {
      return 'Indica el valor del descuento.';
    }
    if (vigenciaEditable && Number(values.vigencia_dias) <= 0) {
      return 'La vigencia del cupón debe ser de al menos un día.';
    }
    if (values.maximo_por_cliente && Number(values.maximo_por_cliente) <= 0) {
      return 'El máximo por cliente debe ser mayor que cero.';
    }
    if (values.campana_inicio && values.campana_fin
      && new Date(values.campana_inicio) >= new Date(values.campana_fin)) {
      return 'La campaña debe terminar después de comenzar.';
    }
    if (values.ambito_canje === 'seleccionadas' && values.sucursales_autorizadas.length === 0) {
      return 'Selecciona al menos una sucursal autorizada.';
    }
    return null;
  }

  function enviar(event: FormEvent) {
    event.preventDefault();
    const problema = validar();
    if (problema) {
      setLocalError(problema);
      return;
    }
    setLocalError(null);
    onSubmit(values);
  }

  return (
    <form className="portal-form portal-alliance-benefit-form" onSubmit={enviar}>
      <div className="portal-alliance-section-head">
        <div>
          <h4>{esEdicion ? 'Editar beneficio' : 'Nuevo beneficio'}</h4>
          <p className="portal-muted">
            {esEdicion
              ? 'Los cambios aplican a nuevas emisiones; los cupones ya emitidos conservan sus condiciones.'
              : `Configura el beneficio que ofrecerás a los clientes de ${aliado.nombre}.`}
          </p>
        </div>
        <button type="button" className="portal-button-secondary" onClick={onCancel} disabled={busy}>
          Cerrar
        </button>
      </div>

      {error || localError ? <p className="portal-state portal-state-error" role="alert">{error || localError}</p> : null}

      {paso === 1 ? (
        <div className="portal-alliance-body">
          <div className="portal-alliance-modalities" role="radiogroup" aria-label="Cómo se obtiene el beneficio">
            <button
              type="button"
              role="radio"
              aria-checked={values.modalidad_alianza === 'visita'}
              className={`portal-alliance-modality${values.modalidad_alianza === 'visita' ? ' is-selected' : ''}`}
              onClick={() => setValues((actual) => ({
                ...actual,
                modalidad_alianza: 'visita',
                costo_desbloqueo: '0',
              }))}
            >
              <span className="portal-badge is-on">Por visita</span>
              <strong>Por visitar al negocio aliado</strong>
              <p>
                Cuando un cliente registre una visita en {aliado.nombre}, recibirá
                este cupón en tu negocio automáticamente. No cuesta puntos.
              </p>
              <small>Ej. 2x1 en tu negocio para quienes visiten {aliado.nombre}.</small>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values.modalidad_alianza === 'puntos'}
              className={`portal-alliance-modality${values.modalidad_alianza === 'puntos' ? ' is-selected' : ''}`}
              onClick={() => setValues((actual) => ({
                ...actual,
                modalidad_alianza: 'puntos',
                costo_desbloqueo: actual.costo_desbloqueo === '0' ? '' : actual.costo_desbloqueo,
              }))}
            >
              <span className="portal-badge is-soon">Con puntos</span>
              <strong>Con puntos del negocio aliado</strong>
              <p>
                Tus clientes usarán los puntos que acumularon en {aliado.nombre}
                para obtener este cupón en tu negocio. {aliado.nombre} deberá aprobarlo.
              </p>
              <small>Ej. Palomitas gratis por 100 puntos de {aliado.nombre}.</small>
            </button>
          </div>
          <div className="portal-form-actions">
            <button type="button" className="portal-button-secondary" onClick={onCancel} disabled={busy}>
              Cancelar
            </button>
            <button type="button" className="portal-button" onClick={() => setPaso(2)}>
              Continuar
            </button>
          </div>
        </div>
      ) : (
        <div className="portal-alliance-body">
          <div className="portal-alliance-choice-summary">
            <span className={`portal-badge ${esB ? 'is-soon' : 'is-on'}`}>
              {esB ? 'Con puntos del aliado' : 'Por visita al aliado'}
            </span>
            <p>
              {esB
                ? `El cliente usará puntos de ${aliado.nombre}. Tu negocio entrega y canjea el cupón.`
                : `El cliente obtendrá el cupón al visitar ${aliado.nombre}. Tu negocio lo entrega y canjea.`}
            </p>
            {!esEdicion ? (
              <button type="button" className="portal-inline-link" onClick={() => setPaso(1)}>
                Cambiar forma de obtención
              </button>
            ) : null}
          </div>

          {aprobadaB ? (
            <p className="portal-note">
              Las condiciones económicas de este beneficio ya fueron aprobadas por {aliado.nombre}.
              Solo puedes editar el título y la descripción. Para cambiar el costo o las condiciones,
              desactiva este beneficio y crea uno nuevo.
            </p>
          ) : null}

          <div className="portal-form-grid">
            <label className="portal-form-wide" htmlFor={`${id}-titulo`}>
              <span>Título del beneficio</span>
              <input
                id={`${id}-titulo`}
                value={values.titulo}
                onChange={(event) => actualizar('titulo', event.target.value)}
                maxLength={150}
                required
              />
            </label>

            {economiaEditable ? (
              <>
                <label htmlFor={`${id}-tipo`}>
                  <span>Tipo de beneficio</span>
                  <select
                    id={`${id}-tipo`}
                    value={values.tipo}
                    onChange={(event) => actualizar('tipo', event.target.value as BeneficioFormValues['tipo'])}
                  >
                    <option value="gratis">Producto o servicio gratis</option>
                    <option value="descuento">Descuento porcentual</option>
                    <option value="descuento_fijo">Descuento de monto fijo</option>
                  </select>
                </label>
                {values.tipo !== 'gratis' ? (
                  <label htmlFor={`${id}-descuento`}>
                    <span>{values.tipo === 'descuento' ? 'Porcentaje de descuento' : 'Monto de descuento'}</span>
                    <input
                      id={`${id}-descuento`}
                      type="number"
                      min="0.01"
                      step="0.01"
                      value={values.descuento}
                      onChange={(event) => actualizar('descuento', event.target.value)}
                      required
                    />
                  </label>
                ) : null}
                {esB ? (
                  <label htmlFor={`${id}-costo`}>
                    <span>Puntos de {aliado.nombre} que cuesta</span>
                    <input
                      id={`${id}-costo`}
                      type="number"
                      min="1"
                      step="1"
                      value={values.costo_desbloqueo}
                      onChange={(event) => actualizar('costo_desbloqueo', event.target.value)}
                      required
                    />
                  </label>
                ) : null}
              </>
            ) : (
              <p className="portal-form-wide portal-alliance-readonly">
                <strong>{values.tipo === 'gratis'
                  ? 'Producto o servicio gratis'
                  : values.tipo === 'descuento' ? `${values.descuento}% de descuento` : `$${values.descuento} de descuento`}</strong>
                {esB ? <span> · {values.costo_desbloqueo} puntos de {aliado.nombre}</span> : null}
                <span> · El tipo y el valor no se editan después de crear el beneficio.</span>
              </p>
            )}

            <label htmlFor={`${id}-frecuencia`}>
              <span>¿Con qué frecuencia puede obtenerlo un cliente?</span>
              <select
                id={`${id}-frecuencia`}
                value={values.frecuencia_obtencion}
                onChange={(event) => actualizar('frecuencia_obtencion', event.target.value as FrecuenciaObtencion)}
              >
                <option value="unica">Una sola vez por cliente</option>
                <option value="por_visita">Cada visita válida</option>
                <option value="semanal">Una vez por semana</option>
                <option value="mensual">Una vez por mes</option>
              </select>
            </label>

            {vigenciaEditable ? (
              <label htmlFor={`${id}-vigencia`}>
                <span>Vigencia del cupón (días)</span>
                <input
                  id={`${id}-vigencia`}
                  type="number"
                  min="1"
                  max={Math.max(1, diasMaximos)}
                  value={values.vigencia_dias}
                  onChange={(event) => actualizar('vigencia_dias', event.target.value)}
                  required
                />
              </label>
            ) : (
              <p className="portal-alliance-readonly">
                Vigencia del cupón: {values.vigencia_dias || '—'} días desde que se obtiene.
              </p>
            )}

            <label className="portal-form-wide" htmlFor={`${id}-descripcion`}>
              <span>Descripción para el cliente</span>
              <textarea
                id={`${id}-descripcion`}
                rows={2}
                value={values.descripcion}
                onChange={(event) => actualizar('descripcion', event.target.value)}
                required
              />
            </label>
            <label className="portal-form-wide" htmlFor={`${id}-terminos`}>
              <span>Condiciones de uso</span>
              <textarea
                id={`${id}-terminos`}
                rows={2}
                value={values.terminos_condiciones}
                onChange={(event) => actualizar('terminos_condiciones', event.target.value)}
                required
              />
            </label>
          </div>

          <details className="portal-alliance-advanced">
            <summary>Opciones avanzadas</summary>
            <div className="portal-form-grid">
              <label htmlFor={`${id}-stock`}>
                <span>Stock disponible (vacío = ilimitado)</span>
                <input
                  id={`${id}-stock`}
                  type="number"
                  min="0"
                  value={values.cantidad_disponible}
                  onChange={(event) => actualizar('cantidad_disponible', event.target.value)}
                />
              </label>
              <label htmlFor={`${id}-maximo`}>
                <span>Máximo total por cliente (opcional)</span>
                <input
                  id={`${id}-maximo`}
                  type="number"
                  min="1"
                  value={values.maximo_por_cliente}
                  onChange={(event) => actualizar('maximo_por_cliente', event.target.value)}
                />
              </label>
              <label htmlFor={`${id}-campana-inicio`}>
                <span>Inicio de la campaña (opcional)</span>
                <input
                  id={`${id}-campana-inicio`}
                  type="datetime-local"
                  value={values.campana_inicio}
                  onChange={(event) => actualizar('campana_inicio', event.target.value)}
                />
              </label>
              <label htmlFor={`${id}-campana-fin`}>
                <span>Fin de la campaña (opcional)</span>
                <input
                  id={`${id}-campana-fin`}
                  type="datetime-local"
                  value={values.campana_fin}
                  onChange={(event) => actualizar('campana_fin', event.target.value)}
                />
              </label>
              <label htmlFor={`${id}-ambito`}>
                <span>¿Dónde se puede canjear?</span>
                <select
                  id={`${id}-ambito`}
                  value={values.ambito_canje}
                  onChange={(event) => actualizar('ambito_canje', event.target.value as BeneficioFormValues['ambito_canje'])}
                >
                  <option value="todas">En todas mis sucursales activas</option>
                  <option value="seleccionadas">Solo en sucursales seleccionadas</option>
                </select>
              </label>
              {values.ambito_canje === 'seleccionadas' ? (
                <fieldset className="portal-form-wide portal-alliance-branches">
                  <legend>Sucursales autorizadas</legend>
                  {sucursales.length === 0 ? (
                    <p className="portal-muted">
                      No tienes sucursales activas. Crea una sucursal o usa “todas las sucursales”.
                    </p>
                  ) : sucursales.map((sucursal) => (
                    <label key={sucursal.id} className="portal-check">
                      <input
                        type="checkbox"
                        checked={values.sucursales_autorizadas.includes(sucursal.id)}
                        onChange={(event) => {
                          const activas = new Set(values.sucursales_autorizadas);
                          if (event.target.checked) activas.add(sucursal.id);
                          else activas.delete(sucursal.id);
                          actualizar('sucursales_autorizadas', [...activas]);
                        }}
                      />
                      <span>{sucursal.nombre}</span>
                    </label>
                  ))}
                </fieldset>
              ) : null}
              {esEdicion ? (
                <label className="portal-check portal-form-wide" htmlFor={`${id}-status`}>
                  <input
                    id={`${id}-status`}
                    type="checkbox"
                    checked={values.status}
                    onChange={(event) => actualizar('status', event.target.checked)}
                  />
                  <span>Beneficio activo</span>
                </label>
              ) : null}
            </div>
          </details>

          <div className="portal-form-actions">
            {!esEdicion ? (
              <button type="button" className="portal-button-secondary" onClick={() => setPaso(1)} disabled={busy}>
                Volver
              </button>
            ) : null}
            <button type="button" className="portal-button-secondary" onClick={onCancel} disabled={busy}>
              Cancelar
            </button>
            <button type="submit" className="portal-button" disabled={busy}>
              {busy ? 'Guardando...' : esEdicion ? 'Guardar cambios' : esB ? 'Enviar a aprobación' : 'Crear beneficio'}
            </button>
          </div>
        </div>
      )}
    </form>
  );
}
