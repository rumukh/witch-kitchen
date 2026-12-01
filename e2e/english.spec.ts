import { expect, test } from '@playwright/test';
import { drain, playUntilDay } from './helpers.js';

test.use({ locale: 'en-US' });

test('English: first run follows the browser, plays night 1, switches language in place and keeps the choice', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const voices = new Set<string>();
  page.on('request', (r) => voices.add(/assets\/audio\/voice\/(\w+)\//.exec(r.url())?.[1] ?? ''));
  await page.goto('./?seed=e2e-en');
  await page.locator('[data-testid="info-ok"]').click();
  const title = page.locator('.title-card h1');
  await expect(title).toHaveText('Krestets');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page).toHaveTitle(/A Witch’s Kitchen/);
  await page.screenshot({ path: 'docs/screens/en-title.png' });

  // The title-screen switch names the other language in its own words.
  await page.locator('[data-testid="language"]').click();
  await expect(title).toHaveText('Крестец');
  await page.locator('[data-testid="language"]').click();
  await expect(title).toHaveText('Krestets');

  await page.locator('[data-testid="new-1"]').click();
  await page.locator('[data-testid="choice-0"]').click();
  await expect(page.locator('dialog[open] [data-testid="scene-text"]')).toBeVisible();
  await drain(page);
  await expect(page.locator('.clock-text')).toContainText('Tick 0 of 10');
  await page.waitForFunction(() => [...document.images].every((i) => i.complete && i.naturalWidth > 0));
  await page.screenshot({ path: 'docs/screens/en-tavern-night1.png' });
  await playUntilDay(page, 1);
  await expect(page.locator('[data-testid="night-report"]')).toContainText('After night 1');
  await page.screenshot({ path: 'docs/screens/en-day1.png' });
  // Granny's whispers played in English takes only.
  voices.delete('');
  expect([...voices]).toEqual(['en']);

  // Settings switch: the open screen is rebuilt in Russian without leaving the game.
  await page.locator('[data-testid="pause"]').click();
  await page.locator('dialog[open]').getByText('Settings').click();
  await page.locator('[data-testid="set-language"]').selectOption('ru');
  await expect(page.locator('html')).toHaveAttribute('lang', 'ru');
  await expect(page.locator('[data-testid="night-report"]')).toContainText('После ночи 1');
  await page.keyboard.press('Escape');

  await page.reload();
  await expect(page.locator('[data-testid="continue-1"]')).toHaveText('Продолжить');
  expect(errors).toEqual([]);
});
