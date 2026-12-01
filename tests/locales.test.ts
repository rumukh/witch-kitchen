import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { I18n, LOCALE_FILES, LOCALES, SOURCE_LOCALE, detectLocale, resolveLocale, type Catalogs, type Locale } from '../src/ui/i18n.js';

const load = (locale: Locale): Catalogs =>
  Object.fromEntries(LOCALE_FILES.map((f) => [f, JSON.parse(readFileSync(`content/locales/${locale}/${f}.json`, 'utf8'))])) as unknown as Catalogs;
const source = load(SOURCE_LOCALE);
const params = (s: string) => [...new Set([...s.matchAll(/\{(\w+)(?:\|[^{}]*)?\}/g)].map((m) => m[1]))].sort();

describe.each(LOCALES.filter((l) => l !== SOURCE_LOCALE))('%s catalogs match the source language', (locale) => {
  const cat = load(locale);

  it('has every key, and no others, with the same parameters', () => {
    for (const f of ['ui', 'whispers'] as const) {
      expect(Object.keys(cat[f]), f).toEqual(Object.keys(source[f]));
      for (const [k, v] of Object.entries(source[f])) expect(params(cat[f][k]!), `${f} ${k}`).toEqual(params(v));
    }
    expect(Object.keys(cat.stories)).toEqual(Object.keys(source.stories));
    for (const [k, st] of Object.entries(source.stories)) expect(cat.stories[k]!.fragments, k).toHaveLength(st.fragments.length);
  });

  it('keeps scene structure: speakers, voiced lines, spoilers and safe alternatives line by line', () => {
    expect(Object.keys(cat.scenes)).toEqual(Object.keys(source.scenes));
    const shape = (l: { s: string; t: string; e?: string }) => ({ s: l.s, e: l.e, params: params(l.t) });
    for (const [id, sc] of Object.entries(source.scenes)) {
      const own = cat.scenes[id]!;
      expect(own.lines.map(shape), id).toEqual(sc.lines.map(shape));
      expect(!!own.spoiler, id).toBe(!!sc.spoiler);
      expect((own.safe ?? []).map(shape), id).toEqual((sc.safe ?? []).map(shape));
    }
  });

  it('keeps tutorial cards anchored to the same targets and whispers', () => {
    const anchor = (c: Catalogs['onboarding']) => Object.entries(c).map(([id, x]) => [id, x.target, x.whisper ?? null]);
    expect(anchor(cat.onboarding)).toEqual(anchor(source.onboarding));
  });

  it('has replies for every listening topic and guest voice', () => {
    expect(Object.keys(cat.listen.topics)).toEqual(Object.keys(source.listen.topics));
    expect(Object.keys(cat.listen.guest)).toEqual(Object.keys(source.listen.guest));
    for (const list of [...Object.values(cat.listen.topics), ...Object.values(cat.listen.guest), cat.listen.warm, cat.listen.hasty]) expect(list.length).toBeGreaterThan(0);
  });

  it('contains no untranslated Cyrillic text', () => {
    for (const f of LOCALE_FILES) expect(JSON.stringify(cat[f]), f).not.toMatch(/[\u0400-\u04FF]/);
  });
});

describe.each(LOCALES)('%s texts', (locale) => {
  const cat = load(locale);

  it('shows each voiced scene line exactly as its whisper caption', () => {
    for (const [id, sc] of Object.entries(cat.scenes))
      for (const l of sc.lines) if (l.e) expect(l.t, `${id} ${l.e}`).toBe(cat.whispers[l.e]);
  });

  it('hides the spirit’s name in streamer mode', () => {
    const i18n = new I18n(cat, locale);
    i18n.streamer = true;
    const named = Object.values(cat.scenes).flatMap((sc) => sc.lines.map((l) => l.t)).filter((t) => i18n.filter(t) !== t);
    expect(named.length).toBeGreaterThan(0);
    expect(i18n.filter(cat.ui['game.title']!)).not.toContain(cat.ui['game.title']);
  });
});

describe('I18n', () => {
  it('picks plural forms by the locale’s rules', () => {
    const en = new I18n(load('en'), 'en');
    expect([1, 2, 0].map((n) => en.t('common.ticks', { n }))).toEqual(['1 tick', '2 ticks', '0 ticks']);
    const ru = new I18n({ ...source, ui: { k: '{n} {n|тик|тика|тиков}' } }, 'ru');
    expect([1, 3, 5, 21].map((n) => ru.t('k', { n }))).toEqual(['1 тик', '3 тика', '5 тиков', '21 тик']);
    expect(ru.t('k')).toBe('{n} {n|тик|тика|тиков}');
  });
});

describe('locale choice', () => {
  it('follows the browser on a first run, falling back to English', () => {
    expect(detectLocale(['de-DE', 'ru-RU', 'en'])).toBe('ru');
    expect(detectLocale(['EN-gb'])).toBe('en');
    expect(detectLocale(['uk-UA', 'de'])).toBe('en');
  });

  it('prefers ?lang, then the saved setting; older profiles stay Russian', () => {
    const base = { param: null, saved: undefined, hasProfile: false, languages: ['en-US'] };
    expect(resolveLocale(base)).toEqual({ locale: 'en', persist: true });
    expect(resolveLocale({ ...base, hasProfile: true })).toEqual({ locale: 'ru', persist: true });
    expect(resolveLocale({ ...base, hasProfile: true, saved: 'en' })).toEqual({ locale: 'en', persist: false });
    expect(resolveLocale({ ...base, saved: 'en', param: 'ru' })).toEqual({ locale: 'ru', persist: false });
    expect(resolveLocale({ ...base, saved: 'xx', param: 'zz', languages: ['ru'] })).toEqual({ locale: 'ru', persist: true });
  });
});
