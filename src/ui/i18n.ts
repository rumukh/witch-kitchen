// Browser-side loading of content/*.json and the text catalogs (content/locales/<locale>/*.json).
// Fetched at runtime so a balance or text edit only needs a page reload in dev (no TypeScript rebuild).
import { CONTENT_FILES, contentRevision, mergeContent, stripBom, validateContentData, type Content } from '../model/index.js';
import { contentPack } from '../engine/adapter.js';
import type { ContentPack } from '@aegis/runtime';

export const LOCALE_FILES = ['ui', 'whispers', 'onboarding', 'scenes', 'stories', 'listen'] as const;

/** Text and voice locales. Russian is the source language and completes any missing key. */
export const LOCALES = ['ru', 'en'] as const;
export type Locale = (typeof LOCALES)[number];
export const SOURCE_LOCALE: Locale = 'ru';
/** Each language's name in that language, for the language switch. */
export const LOCALE_NAMES: Record<Locale, string> = { ru: 'Русский', en: 'English' };

/** Texts needed before the catalogs are loaded: the loading line and the boot failure screen. */
export const BOOT_TEXT: Record<Locale, { loading: string; failed: string; retry: string }> = {
  ru: { loading: 'Крестец…', failed: 'Не удалось открыть игру: ', retry: 'Повторить' },
  en: { loading: 'Krestets…', failed: 'The game could not be opened: ', retry: 'Try again' },
};

export function isLocale(v: unknown): v is Locale {
  return typeof v === 'string' && (LOCALES as readonly string[]).includes(v);
}

/** The first supported language among the browser's preferences; English when none is supported. */
export function detectLocale(languages: readonly string[]): Locale {
  for (const l of languages) {
    const base = l.toLowerCase().split('-')[0];
    if (isLocale(base)) return base;
  }
  return 'en';
}

/**
 * Boot locale: `?lang=` wins, then the saved setting. A profile saved before the English
 * localization has no setting and stays Russian; a first run follows the browser. `persist`
 * is true while the profile has no valid setting.
 */
export function resolveLocale(o: { param: string | null; saved: unknown; hasProfile: boolean; languages: readonly string[] }): { locale: Locale; persist: boolean } {
  const saved = isLocale(o.saved) ? o.saved : null;
  const locale = isLocale(o.param) ? o.param : (saved ?? (o.hasProfile ? SOURCE_LOCALE : detectLocale(o.languages)));
  return { locale, persist: saved === null };
}

async function getJson(url: string): Promise<unknown> {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return JSON.parse(stripBom(await r.text()));
}

export async function loadContent(base = './'): Promise<ContentPack<Content>> {
  const files: Record<string, unknown> = {};
  await Promise.all(CONTENT_FILES.map(async (f) => (files[f] = await getJson(`${base}content/${f}.json`))));
  const data = mergeContent(files);
  const errors = validateContentData(data);
  if (errors.length) throw new Error('Content invalid:\n' + errors.join('\n'));
  return contentPack(data, contentRevision(data));
}

export interface Scene {
  lines: { s: string; t: string; e?: string }[];
  spoiler?: boolean;
  safe?: { s: string; t: string }[];
}
export interface Story {
  title: string;
  fragments: string[];
  ending: string;
}
export interface ListenCatalog {
  topics: Record<string, string[]>;
  warm: string[];
  hasty: string[];
  guest: Record<string, string[]>;
}

export interface Catalogs {
  ui: Record<string, string>;
  whispers: Record<string, string>;
  onboarding: Record<string, { target: string; title: string; what: string; why: string; whisper?: string }>;
  scenes: Record<string, Scene>;
  stories: Record<string, Story>;
  listen: ListenCatalog;
}

async function loadLocale(locale: Locale, base: string): Promise<Catalogs> {
  const out: Record<string, unknown> = {};
  await Promise.all(
    LOCALE_FILES.map(async (f) => {
      try {
        out[f] = await getJson(`${base}content/locales/${locale}/${f}.json`);
      } catch {
        out[f] = f === 'listen' ? { topics: {}, warm: [], hasty: [], guest: {} } : {};
      }
    }),
  );
  return out as unknown as Catalogs;
}

/** `over` key by key on top of `base` (lists of replies are taken whole). */
export function mergeCatalogs(base: Catalogs, over: Catalogs): Catalogs {
  const list = (a: string[] | undefined, b: string[] | undefined) => (b?.length ? b : (a ?? []));
  return {
    ui: { ...base.ui, ...over.ui },
    whispers: { ...base.whispers, ...over.whispers },
    onboarding: { ...base.onboarding, ...over.onboarding },
    scenes: { ...base.scenes, ...over.scenes },
    stories: { ...base.stories, ...over.stories },
    listen: {
      topics: { ...base.listen.topics, ...over.listen.topics },
      guest: { ...base.listen.guest, ...over.listen.guest },
      warm: list(base.listen.warm, over.listen.warm),
      hasty: list(base.listen.hasty, over.listen.hasty),
    },
  };
}

export async function loadCatalogs(locale: Locale = SOURCE_LOCALE, base = './'): Promise<Catalogs> {
  if (locale === SOURCE_LOCALE) return loadLocale(locale, base);
  const [own, source] = await Promise.all([loadLocale(locale, base), loadLocale(SOURCE_LOCALE, base)]);
  return mergeCatalogs(source, own);
}

const PLURAL_INDEX: Partial<Record<Intl.LDMLPluralRule, number>> = { zero: 0, one: 0, two: 1, few: 1, many: 2 };

/** Spoiler-aware message lookup (streamer mode hides twists, Q42). */
export class I18n {
  streamer = false;
  private readonly plural: Intl.PluralRules;
  private readonly name: { re: RegExp; to: string } | null;
  constructor(
    readonly cat: Catalogs,
    readonly locale: Locale = SOURCE_LOCALE,
  ) {
    this.plural = new Intl.PluralRules(locale);
    const pattern = cat.ui['streamer.namePattern'];
    this.name = pattern ? { re: new RegExp(pattern, 'g'), to: cat.ui['streamer.nameReplacement'] ?? '' } : null;
  }
  /** `{k}` inserts a parameter; `{k|one|other}` (Russian: `{k|one|few|many}`) picks the plural form for the number `k`. */
  t(key: string, params: Record<string, string | number> = {}): string {
    let s = this.cat.ui[key] ?? this.cat.whispers[key] ?? key;
    s = s.replace(/\{(\w+)\|([^{}]*)\}/g, (m, k: string, forms: string) => {
      const n = Number(params[k]);
      return k in params && Number.isFinite(n) ? this.pluralForm(n, forms.split('|')) : m;
    });
    for (const [k, v] of Object.entries(params)) s = s.split(`{${k}}`).join(String(v));
    return s;
  }
  private pluralForm(n: number, forms: string[]): string {
    const i = PLURAL_INDEX[this.plural.select(n)] ?? forms.length - 1;
    return forms[Math.min(i, forms.length - 1)]!;
  }
  has(key: string): boolean {
    return key in this.cat.ui;
  }
  /** Dialogue text only: the spirit's name (catalog `streamer.namePattern`) is replaced in streamer mode. */
  filter(s: string): string {
    if (!this.streamer || !this.name) return s;
    return s.replace(this.name.re, this.name.to);
  }
}
