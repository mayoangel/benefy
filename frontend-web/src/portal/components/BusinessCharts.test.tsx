import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { TopRewardsChart, VisitsTrendChart } from './BusinessCharts';

afterEach(cleanup);

describe('BusinessCharts', () => {
  it('renders the visit trend from daily API values and fills missing days with zero', () => {
    render(
      <VisitsTrendChart
        data={[
          { fecha: '2026-11-01', total: 2 },
          { fecha: '2026-11-03', total: 3 },
        ]}
        from="2026-11-01"
        to="2026-11-03"
      />,
    );

    expect(screen.getByRole('group', { name: /visitas válidas por semana/i })).toBeTruthy();
    expect(screen.getByText(/5 visitas válidas en el periodo/)).toBeTruthy();
    expect(screen.getByRole('slider', { name: 'Explorar visitas por fecha' })).toBeTruthy();
  });

  it('switches between daily, weekly, and monthly buckets with keyboard-readable date details', () => {
    const { container } = render(
      <VisitsTrendChart
        data={[
          { fecha: '2026-11-02', total: 2 },
          { fecha: '2026-11-04', total: 3 },
          { fecha: '2026-12-01', total: 4 },
        ]}
        from="2026-11-02"
        to="2026-12-02"
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Día' }));
    expect(container.querySelectorAll('.portal-chart-point')).toHaveLength(31);
    expect(container.querySelector('.portal-chart-line')?.getAttribute('d')).toContain(' C ');

    const slider = screen.getByRole('slider', { name: 'Explorar visitas por fecha' });
    fireEvent.focus(slider);
    fireEvent.keyDown(slider, { key: 'End' });
    expect(screen.getByRole('tooltip').textContent).toContain('2 de diciembre de 2026');
    expect(slider.getAttribute('aria-valuetext')).toContain('0 visitas');

    fireEvent.click(screen.getByRole('button', { name: 'Semana' }));
    expect(container.querySelectorAll('.portal-chart-point')).toHaveLength(5);
    fireEvent.click(screen.getByRole('button', { name: 'Mes' }));
    expect(container.querySelectorAll('.portal-chart-point')).toHaveLength(2);
  });

  it('shows a useful empty state when the selected period has no visits', () => {
    render(<VisitsTrendChart data={[]} from="2026-11-01" to="2026-11-30" />);

    expect(screen.getByText(/aún no hay visitas válidas/i)).toBeTruthy();
  });

  it('renders reward bars with real counts and an accessible label', () => {
    render(
      <TopRewardsChart
        data={[
          { titulo: 'Café gratis', total: 4 },
          { titulo: 'Postre', total: 2 },
        ]}
        totalCanjes={6}
      />,
    );

    expect(screen.getByText('Café gratis')).toBeTruthy();
    expect(screen.getByText('Postre')).toBeTruthy();
    expect(screen.getByText('4 canjes')).toBeTruthy();
    expect(screen.getByText('66.7%')).toBeTruthy();
    const progress = screen.getByRole('progressbar', {
      name: 'Café gratis: 4 canjes, 66.7% del total',
    });
    expect(Number(progress.getAttribute('aria-valuenow'))).toBeCloseTo(66.7, 1);
  });
});
