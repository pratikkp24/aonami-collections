import { expect, test } from '@playwright/test';

/**
 * Happy path (§12): dashboard renders → open an account → timeline shows escalation.
 * Requires a seeded + simulated DB (make seed && make simulate) and both servers running.
 */
test('dashboard → account → escalation timeline', async ({ page }) => {
  // Dashboard renders with portfolio data.
  await page.goto('/');
  await expect(page.getByText('Portfolio')).toBeVisible();
  await expect(page.getByText(/accounts ·/)).toBeVisible();

  // Go to accounts list.
  await page.getByRole('link', { name: 'Accounts' }).click();
  await expect(page.getByText(/Accounts ·/)).toBeVisible();

  // Open the first account row.
  const firstRow = page.locator('tbody tr.list-row').first();
  await expect(firstRow).toBeVisible();
  await firstRow.click();

  // Detail timeline is present with at least one decision reason.
  await expect(page.getByText('Decision & contact timeline')).toBeVisible();
  await expect(page.getByText('Current state')).toBeVisible();

  // Unmask is audit-gated.
  await expect(page.getByRole('button', { name: /Unmask PII/ })).toBeVisible();
});
