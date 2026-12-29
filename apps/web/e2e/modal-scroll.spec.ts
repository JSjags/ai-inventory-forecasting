import { expect, test } from '@playwright/test';

const API_URL = process.env.E2E_API_URL || 'http://localhost:8080';

test.describe('Modal vertical scrolling (NFR7 mobile & desktop)', () => {
  const runId = Date.now().toString(36);
  const email = `modal-scroll-${runId}@example.test`;
  const password = 'ModalScroll123!';

  test.beforeAll(async ({ request }) => {
    const reg = await request.post(`${API_URL}/api/v1/auth/register`, {
      data: {
        name: 'Modal Test Trader',
        email,
        password,
        shop_name: `Modal Shop ${runId}`,
        preferred_language: 'en',
      },
    });
    expect(reg.status()).toBe(201);
    const token = (await reg.json()).access_token as string;

    const prod = await request.post(`${API_URL}/api/v1/products`, {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        name: 'Peak milk',
        unit: 'pack',
        purchase_unit: 'carton',
        unit_conversions: { carton: 12 },
        cost_price: 2500,
        selling_price: 3000,
        opening_stock: 20,
        lead_time_days: 2,
      },
    });
    expect(prod.status()).toBe(201);
  });

  test('ProductFormModal and StockAdjustmentModal scroll smoothly with visible footer', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/login');
    await page.locator('#login-identifier').fill(email);
    await page.locator('#login-password').fill(password);
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL((url) => url.pathname === '/', { timeout: 15_000 });

    // Navigate to Products via visible nav link so in-memory auth stays intact.
    await page.locator('nav a[href="/products"]').locator('visible=true').first().click();
    await page.waitForURL((url) => url.pathname === '/products', { timeout: 10_000 });

    // 1. Open ProductFormModal ("Add product") on mobile 390x844.
    await page.getByRole('button', { name: /\+?\s*add product/i }).first().click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();

    const modalBody = dialog.locator('.modal-body');
    const modalFooterSubmit = dialog.locator('.modal-footer button[type="submit"]');

    const metricsBefore = await modalBody.evaluate((el) => ({
      scrollHeight: el.scrollHeight,
      clientHeight: el.clientHeight,
      scrollTop: el.scrollTop,
      overflowY: getComputedStyle(el).overflowY,
    }));
    expect(metricsBefore.overflowY).toMatch(/auto|scroll/);
    expect(metricsBefore.scrollHeight).toBeGreaterThan(metricsBefore.clientHeight);
    expect(metricsBefore.scrollTop).toBe(0);

    // Footer submit button must stay inside viewport without scrolling the backdrop.
    const footerBox = await modalFooterSubmit.boundingBox();
    expect(footerBox).not.toBeNull();
    expect((footerBox?.y ?? 9999) + (footerBox?.height ?? 0)).toBeLessThanOrEqual(844);

    // Scroll inside .modal-body with mouse wheel and confirm scrollTop advances.
    const bodyBox = await modalBody.boundingBox();
    expect(bodyBox).not.toBeNull();
    await page.mouse.move(
      (bodyBox?.x ?? 0) + (bodyBox?.width ?? 100) / 2,
      (bodyBox?.y ?? 0) + (bodyBox?.height ?? 100) / 2,
    );
    await page.mouse.wheel(0, 600);
    await expect
      .poll(async () => modalBody.evaluate((el) => el.scrollTop))
      .toBeGreaterThan(100);

    // Scroll to the bottom input and confirm it is visible and interactive.
    const bottomInput = dialog.locator('#prod-expected-weekly');
    await bottomInput.scrollIntoViewIfNeeded();
    await expect(bottomInput).toBeVisible();
    await bottomInput.fill('35');
    await expect(bottomInput).toHaveValue('35');

    // Close modal.
    await dialog.getByRole('button', { name: /cancel/i }).click();
    await expect(dialog).toBeHidden();

    // 2. Verify StockAdjustmentModal scrolls cleanly on a compact 390x460 viewport.
    await page.setViewportSize({ width: 390, height: 460 });
    await page.getByRole('button', { name: /stock count/i }).first().click();
    await expect(dialog).toBeVisible();

    const stockBody = dialog.locator('.modal-body');
    const stockMetrics = await stockBody.evaluate((el) => ({
      scrollHeight: el.scrollHeight,
      clientHeight: el.clientHeight,
      overflowY: getComputedStyle(el).overflowY,
    }));
    expect(stockMetrics.overflowY).toMatch(/auto|scroll/);
    expect(stockMetrics.scrollHeight).toBeGreaterThan(stockMetrics.clientHeight);

    const stockFooterBox = await dialog
      .locator('.modal-footer button[type="submit"]')
      .boundingBox();
    expect(stockFooterBox).not.toBeNull();
    expect((stockFooterBox?.y ?? 9999) + (stockFooterBox?.height ?? 0)).toBeLessThanOrEqual(460);

    const stockReason = dialog.locator('#stock-reason');
    await stockReason.scrollIntoViewIfNeeded();
    await stockReason.fill('Shelf check');
    await expect(stockReason).toHaveValue('Shelf check');

    await dialog.getByRole('button', { name: /cancel/i }).click();
    await expect(dialog).toBeHidden();

    // 3. Verify ProductFormModal also scrolls cleanly on a desktop 1280x760 viewport.
    await page.setViewportSize({ width: 1280, height: 760 });
    await page.getByRole('button', { name: /\+?\s*add product/i }).first().click();
    await expect(dialog).toBeVisible();
    const desktopBody = dialog.locator('.modal-body');
    const desktopMetrics = await desktopBody.evaluate((el) => ({
      scrollHeight: el.scrollHeight,
      clientHeight: el.clientHeight,
      overflowY: getComputedStyle(el).overflowY,
    }));
    expect(desktopMetrics.overflowY).toMatch(/auto|scroll/);
    expect(desktopMetrics.scrollHeight).toBeGreaterThan(desktopMetrics.clientHeight);
    const desktopBox = await desktopBody.boundingBox();
    expect(desktopBox).not.toBeNull();
    await page.mouse.move(
      (desktopBox?.x ?? 0) + (desktopBox?.width ?? 100) / 2,
      (desktopBox?.y ?? 0) + (desktopBox?.height ?? 100) / 2,
    );
    await page.mouse.wheel(0, 500);
    await expect
      .poll(async () => desktopBody.evaluate((el) => el.scrollTop))
      .toBeGreaterThan(100);
  });

  test('Service Worker precache uses unique build revision and no-store header', async ({
    request,
  }) => {
    const res = await request.get('/serwist/sw.js');
    expect(res.status()).toBe(200);
    expect(res.headers()['cache-control'] ?? '').toContain('no-store');
    const body = await res.text();
    expect(body).not.toContain('revision:"0.1.0"');
    expect(body).toContain('url:"/products"');
  });

  test('Needs confirmation drafts can be deleted via confirmation modal (B24)', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: /stop guessing what to restock/i })).toBeVisible();

    await page.goto('/login');
    await page.locator('#login-identifier').fill(email);
    await page.locator('#login-password').fill(password);
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL((url) => url.pathname === '/', { timeout: 15_000 });

    await page.locator('nav a[href="/notes"]').locator('visible=true').first().click();
    await page.waitForURL((url) => url.pathname === '/notes', { timeout: 10_000 });

    const draftText = `I don sell 2 pack Peak milk discard ${runId}`;
    await page.locator('#note-text').fill(draftText);
    await page.getByRole('button', { name: /extract/i }).click();
    await expect(page.locator('.confirm-panel')).toBeVisible();

    const queueItem = page.locator('.queue-item', { hasText: draftText });
    await expect(queueItem).toBeVisible();
    await queueItem.getByRole('button', { name: /delete/i }).click();

    // Destructive action must open alertdialog confirmation modal first.
    const alertDialog = page.getByRole('alertdialog');
    await expect(alertDialog).toBeVisible();
    await expect(alertDialog).toContainText(draftText);
    await alertDialog.getByRole('button', { name: /delete note/i }).click();

    await expect(alertDialog).toBeHidden();
    await expect(queueItem).toBeHidden();
    await expect(page.locator('.confirm-panel')).toBeHidden();
  });
});
