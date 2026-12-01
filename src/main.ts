import { App } from './ui/app.js';
import { BOOT_TEXT } from './ui/i18n.js';

const app = new App();
document.documentElement.lang = app.bootLocale;
app.boot().then(
  () => document.getElementById('app')?.removeAttribute('aria-busy'),
  (e: unknown) => {
    const text = BOOT_TEXT[app.locale];
    const root = document.getElementById('app')!;
    root.removeAttribute('aria-busy');
    root.textContent = '';
    const p = document.createElement('p');
    p.setAttribute('role', 'alert');
    p.textContent = text.failed + String((e as Error)?.message ?? e);
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.textContent = text.retry;
    retry.addEventListener('click', () => location.reload());
    root.append(p, retry);
  },
);
