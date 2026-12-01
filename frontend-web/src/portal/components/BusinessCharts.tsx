import { useId, useState, type KeyboardEvent, type PointerEvent } from 'react';

type VisitPoint = {
  fecha: string;
  total: number;
};

type RewardPoint = {
  titulo: string;
  total: number;
};

type Bucket = {
  desde: string;
  hasta: string;
  total: number;
};

type Granularidad = 'day' | 'week' | 'month';

const DAY_MS = 24 * 60 * 60 * 1000;
const CHART_WIDTH = 720;
const CHART_HEIGHT = 250;
const PLOT = { left: 48, top: 16, right: 16, bottom: 42 };
const numberFormat = new Intl.NumberFormat('es-MX');
const percentFormat = new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 });
const dateFormat = new Intl.DateTimeFormat('es-MX', {
  day: 'numeric',
  month: 'short',
  timeZone: 'UTC',
});
const fullDateFormat = new Intl.DateTimeFormat('es-MX', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  timeZone: 'UTC',
});
const granularidades: { id: Granularidad; label: string; dateLabel: string }[] = [
  { id: 'day', label: 'Día', dateLabel: 'día' },
  { id: 'week', label: 'Semana', dateLabel: 'semana' },
  { id: 'month', label: 'Mes', dateLabel: 'mes' },
];

function dayNumber(value: string) {
  const [year, month, day] = value.split('-').map(Number);
  return Date.UTC(year, month - 1, day) / DAY_MS;
}

function dayString(value: number) {
  return new Date(value * DAY_MS).toISOString().slice(0, 10);
}

function shortDate(value: string) {
  return dateFormat.format(new Date(`${value}T00:00:00.000Z`));
}

function fullDate(value: string) {
  return fullDateFormat.format(new Date(`${value}T00:00:00.000Z`));
}

function dateRange(from: string, to: string) {
  return from === to ? fullDate(from) : `${fullDate(from)} – ${fullDate(to)}`;
}

function bucketVisits(
  data: VisitPoint[],
  from: string,
  to: string,
  granularity: Granularidad,
): Bucket[] {
  const firstDay = dayNumber(from);
  const lastDay = dayNumber(to);
  if (!Number.isFinite(firstDay) || !Number.isFinite(lastDay) || lastDay < firstDay) return [];

  const buckets: Bucket[] = [];
  const bucketByDay = new Map<number, Bucket>();

  for (let cursor = firstDay; cursor <= lastDay;) {
    let bucketEnd = cursor;
    if (granularity === 'week') {
      const weekDay = new Date(cursor * DAY_MS).getUTCDay();
      const monday = cursor - ((weekDay + 6) % 7);
      bucketEnd = Math.min(lastDay, monday + 6);
    } else if (granularity === 'month') {
      const date = new Date(cursor * DAY_MS);
      const lastOfMonth = Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0) / DAY_MS;
      bucketEnd = Math.min(lastDay, lastOfMonth);
    }

    const bucket = {
      desde: dayString(cursor),
      hasta: dayString(bucketEnd),
      total: 0,
    };
    buckets.push(bucket);
    for (let day = cursor; day <= bucketEnd; day += 1) {
      bucketByDay.set(day, bucket);
    }
    cursor = bucketEnd + 1;
  }

  data.forEach((point) => {
    const bucket = bucketByDay.get(dayNumber(point.fecha));
    if (bucket) bucket.total += point.total;
  });

  return buckets;
}

function smoothPath(points: { x: number; y: number }[]) {
  if (!points.length) return '';
  let path = `M ${points[0].x} ${points[0].y}`;
  for (let index = 0; index < points.length - 1; index += 1) {
    const previous = points[index - 1] ?? points[index];
    const start = points[index];
    const end = points[index + 1];
    const next = points[index + 2] ?? end;
    const control1X = start.x + (end.x - previous.x) / 6;
    const minY = Math.min(start.y, end.y);
    const maxY = Math.max(start.y, end.y);
    const control1Y = Math.max(minY, Math.min(maxY, start.y + (end.y - previous.y) / 6));
    const control2X = end.x - (next.x - start.x) / 6;
    const control2Y = Math.max(minY, Math.min(maxY, end.y - (next.y - start.y) / 6));
    path += ` C ${control1X} ${control1Y}, ${control2X} ${control2Y}, ${end.x} ${end.y}`;
  }
  return path;
}

export function VisitsTrendChart({
  data,
  from,
  to,
}: {
  data: VisitPoint[];
  from: string;
  to: string;
}) {
  const id = useId().replace(/:/g, '');
  const [granularity, setGranularity] = useState<Granularidad>('week');
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const series = bucketVisits(data, from, to, granularity);
  const total = series.reduce((sum, point) => sum + point.total, 0);
  const peak = Math.max(0, ...series.map((point) => point.total));
  const plotWidth = CHART_WIDTH - PLOT.left - PLOT.right;
  const plotHeight = CHART_HEIGHT - PLOT.top - PLOT.bottom;
  const maxValue = Math.max(...series.map((point) => point.total), 1);
  const points = series.map((point, index) => {
    const x = PLOT.left + (series.length === 1 ? plotWidth / 2 : (index / (series.length - 1)) * plotWidth);
    const y = PLOT.top + plotHeight - (point.total / maxValue) * plotHeight;
    return { ...point, x, y };
  });
  const line = smoothPath(points);
  const area = points.length
    ? `${line} L ${points[points.length - 1].x} ${PLOT.top + plotHeight} L ${points[0].x} ${PLOT.top + plotHeight} Z`
    : '';
  const ticks = [...new Set([maxValue, Math.ceil(maxValue / 2), 0])];
  const labelIndexes = [...new Set([0, Math.floor((series.length - 1) / 2), series.length - 1])]
    .filter((index) => index >= 0);
  const activePoint = activeIndex === null ? null : points[activeIndex] ?? null;
  const activeGranularity = granularidades.find((option) => option.id === granularity)!;
  const activeLabel = activePoint
    ? `${dateRange(activePoint.desde, activePoint.hasta)}: ${numberFormat.format(activePoint.total)} visita${activePoint.total === 1 ? '' : 's'}`
    : '';

  function selectNearestPoint(event: PointerEvent<SVGSVGElement>) {
    if (!points.length) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    if (!bounds.width) return;
    const chartX = ((event.clientX - bounds.left) / bounds.width) * CHART_WIDTH;
    const position = Math.max(0, Math.min(1, (chartX - PLOT.left) / plotWidth));
    setActiveIndex(Math.round(position * (points.length - 1)));
  }

  function moveSelection(event: KeyboardEvent<SVGRectElement>) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    setActiveIndex((current) => {
      if (event.key === 'Home') return 0;
      if (event.key === 'End') return points.length - 1;
      const next = (current ?? 0) + (event.key === 'ArrowRight' ? 1 : -1);
      return Math.max(0, Math.min(points.length - 1, next));
    });
  }

  return (
    <figure className="portal-chart">
      <div className="portal-chart-toolbar">
        <span className="portal-chart-badge">
          {numberFormat.format(peak)} visitas pico
        </span>
        <div className="portal-chart-granularity" role="group" aria-label="Granularidad de visitas">
          {granularidades.map((option) => (
            <button
              key={option.id}
              type="button"
              aria-pressed={granularity === option.id}
              className={granularity === option.id ? 'is-active' : ''}
              onClick={() => {
                setGranularity(option.id);
                setActiveIndex(null);
              }}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>

      {total === 0 ? (
        <p className="portal-chart-empty">
          Aún no hay visitas válidas en este periodo. Los registros aparecerán aquí.
        </p>
      ) : (
        <>
          <div className="portal-chart-plot">
            <svg
              className="portal-chart-svg"
              viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
              role="group"
              aria-labelledby={`${id}-title ${id}-description`}
              onPointerMove={selectNearestPoint}
              onPointerDown={selectNearestPoint}
              onPointerLeave={(event) => {
                if (!event.currentTarget.contains(document.activeElement)) setActiveIndex(null);
              }}
            >
              <title id={`${id}-title`}>Visitas válidas por {activeGranularity.dateLabel}</title>
              <desc id={`${id}-description`}>
                {numberFormat.format(total)} visitas válidas entre {dateRange(from, to)}.
                Usa las flechas izquierda y derecha para explorar los datos.
              </desc>
              <defs>
                <linearGradient id={`${id}-area-gradient`} x1="0" x2="0" y1="0" y2="1">
                  <stop offset="0%" stopColor="#0bbf89" stopOpacity=".3" />
                  <stop offset="100%" stopColor="#0bbf89" stopOpacity=".015" />
                </linearGradient>
              </defs>
              {ticks.map((tick) => {
                const y = PLOT.top + plotHeight - (tick / maxValue) * plotHeight;
                return (
                  <g key={tick} className="portal-chart-gridline">
                    <line x1={PLOT.left} x2={CHART_WIDTH - PLOT.right} y1={y} y2={y} />
                    <text x={PLOT.left - 10} y={y + 4} textAnchor="end">
                      {numberFormat.format(tick)}
                    </text>
                  </g>
                );
              })}
              <rect
                className="portal-chart-interaction"
                x={PLOT.left}
                y={PLOT.top}
                width={plotWidth}
                height={plotHeight}
                fill="transparent"
                role="slider"
                aria-label="Explorar visitas por fecha"
                aria-valuemin={0}
                aria-valuemax={points.length - 1}
                aria-valuenow={activeIndex ?? 0}
                aria-valuetext={activeLabel || 'Enfoca y usa las flechas para explorar cada fecha'}
                aria-describedby={activePoint ? `${id}-tooltip` : undefined}
                tabIndex={0}
                onFocus={() => setActiveIndex((current) => current ?? 0)}
                onBlur={() => setActiveIndex(null)}
                onKeyDown={moveSelection}
              />
              <path
                className="portal-chart-area"
                d={area}
                fill={`url(#${id}-area-gradient)`}
              />
              <path className="portal-chart-line" d={line} />
              {points.map((point, index) => (
                <circle
                  className={`portal-chart-point${activeIndex === index ? ' is-active' : ''}`}
                  key={point.desde}
                  cx={point.x}
                  cy={point.y}
                  r={activeIndex === index ? 5 : 4}
                />
              ))}
              {labelIndexes.map((index) => {
                const point = points[index];
                return (
                  <text
                    className="portal-chart-date"
                    key={point.desde}
                    x={point.x}
                    y={CHART_HEIGHT - 12}
                    textAnchor={index === 0 ? 'start' : index === points.length - 1 ? 'end' : 'middle'}
                  >
                    {shortDate(point.desde)}
                  </text>
                );
              })}
            </svg>
            {activePoint ? (
              <div
                className="portal-chart-tooltip"
                id={`${id}-tooltip`}
                role="tooltip"
                data-align={activePoint.x < CHART_WIDTH * 0.25
                  ? 'start'
                  : activePoint.x > CHART_WIDTH * 0.75 ? 'end' : 'center'}
                style={{
                  left: `${(activePoint.x / CHART_WIDTH) * 100}%`,
                  top: `${(Math.max(activePoint.y, 56) / CHART_HEIGHT) * 100}%`,
                }}
              >
                <span className="portal-chart-tooltip-dot" aria-hidden="true" />
                <span>{dateRange(activePoint.desde, activePoint.hasta)}</span>
                <strong>
                  {numberFormat.format(activePoint.total)} visita{activePoint.total === 1 ? '' : 's'}
                </strong>
              </div>
            ) : null}
          </div>
          <figcaption className="portal-chart-caption">
            {numberFormat.format(total)} visitas válidas en el periodo, agrupadas por {activeGranularity.dateLabel}
          </figcaption>
        </>
      )}
    </figure>
  );
}

export function TopRewardsChart({
  data,
  totalCanjes,
}: {
  data: RewardPoint[];
  totalCanjes: number;
}) {
  if (!data.length || totalCanjes === 0) {
    return <p className="portal-chart-empty">Aún no se han canjeado recompensas en este periodo.</p>;
  }

  return (
    <ol className="portal-reward-chart">
      {data.map((item, index) => {
        const percentage = (item.total / totalCanjes) * 100;
        const progress = Math.min(100, Math.max(0, percentage));
        return (
          <li key={item.titulo}>
            <div className="portal-reward-chart-head">
              <div className="portal-reward-chart-title">
                <span className={`portal-reward-rank is-rank-${index + 1}`} aria-hidden="true">
                  {index + 1}
                </span>
                <span className="portal-reward-name" title={item.titulo}>{item.titulo}</span>
              </div>
              <div className="portal-reward-chart-count">
                <strong>{numberFormat.format(item.total)} canje{item.total === 1 ? '' : 's'}</strong>
                <span>{percentFormat.format(percentage)}%</span>
              </div>
            </div>
            <div
              className="portal-reward-chart-track"
              role="progressbar"
              aria-label={`${item.titulo}: ${numberFormat.format(item.total)} canjes, ${percentFormat.format(percentage)}% del total`}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={progress}
              aria-valuetext={`${percentFormat.format(percentage)}% del total de canjes`}
            >
              <span style={{ width: `${progress}%` }} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}
