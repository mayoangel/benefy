import { test, expect } from '@playwright/test';
import { installVisualFixture } from './visual-fixture.mjs';

test('captura el panel de alianzas activas, el detalle y el wizard de beneficios', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await installVisualFixture(page);

  await page.goto('/portal/negocio/1/alianzas?tab=activas');
  await expect(page.getByRole('heading', { name: 'Alianzas comerciales' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Activas/ })).toHaveAttribute('aria-selected', 'true');
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: 'test-results/alianzas-activas.png', fullPage: true });

  await page.getByRole('button', { name: 'Ver alianza' }).click();
  const dialog = page.getByRole('dialog', { name: 'Panadería Norte' });
  await expect(dialog.getByText('Beneficios que ofrecemos')).toBeVisible();
  await expect(dialog.getByText('Beneficios que recibimos')).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Crear beneficio' })).toBeVisible();
  await page.screenshot({ path: 'test-results/alianzas-detalle.png', fullPage: true });

  await dialog.getByRole('button', { name: 'Crear beneficio' }).click();
  await expect(dialog.getByText('Por visitar al negocio aliado')).toBeVisible();
  await expect(dialog.getByText('Con puntos del negocio aliado')).toBeVisible();
  await page.screenshot({ path: 'test-results/alianzas-modalidades.png', fullPage: true });

  await dialog.getByRole('radio', { name: /Con puntos del negocio aliado/ }).click();
  await dialog.getByRole('button', { name: 'Continuar' }).click();
  await expect(dialog.getByLabel('Puntos de Panadería Norte que cuesta')).toBeVisible();
  await page.screenshot({ path: 'test-results/alianzas-formulario-puntos.png', fullPage: true });
});
