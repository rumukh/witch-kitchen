# Localization

Locales: `ru` (source language, original texts) and `en`. Every text lives in
`content/locales/<locale>/{ui,whispers,onboarding,scenes,stories,listen}.json` under the same keys
as the Russian files; nothing translatable is hard-coded (the loading line and the boot-failure
screen use `BOOT_TEXT` in `src/ui/i18n.ts`, because they show before the catalogs load).

## How the language is chosen (DL-46)

1. `?lang=ru|en` in the URL (tests, links; not saved unless the profile has no language yet);
2. the profile setting `settings.language`, set by Settings → Language or the title-screen button
   (it names the other language in its own words, e.g. «English» on the Russian screen);
3. a profile saved before the English localization existed → Russian;
4. a first run → the first supported language in the browser's preferences, otherwise English.

Switching rebuilds the current screen in place (open dialogs close) and swaps the whisper voice
takes. Saves, night reports and the content revision contain no texts, so they work in any language.
Missing keys in a non-source locale fall back to Russian.

## Catalog syntax

- `{name}` inserts a parameter.
- `{n|one|other}` picks a plural form by the number `n` with the locale's rules (Russian:
  `{n|one|few|many}`), e.g. `"{n} {n|tick|ticks}"`.
- Scene lines: `s` speaker, `t` text, `e` the whisper played with the line. A line with `e` must show
  exactly the whisper's text (one caption = one voiced take). `safe` lines replace `lines` index by
  index in streamer mode, so both arrays keep the Russian length and speakers.
- `streamer.namePattern` (a regular expression) and `streamer.nameReplacement` hide the spirit's
  name in dialogue and stories in streamer mode.

`tests/locales.test.ts` checks every locale against Russian: keys, parameters, scene structure,
voiced lines, tutorial anchors, listening replies, no leftover Cyrillic, plural rules.

## Voice

Only the grandmother's whispers are voiced (Q40). Each whisper key has one take per locale in
`assets/audio/voice/<locale>/<key>.ogg|m4a` (manifest cue field `locale`); the game plays only the
current locale's takes. Russian takes come from Azure AI Speech; English takes are synthesized locally
with VoxCPM2 from one designed whisper voice (`tools/audio/voice_en.json`) and checked offline with
faster-whisper. After editing a whisper, re-run `tools/audio/make_voice_local.py` (only changed lines are
re-synthesized) and `tools/audio/build_voice.py`; see `tools/audio/README.md`. Spoken text may differ
from the caption only for pronunciation (`spoken` in the spec, e.g. Kupa → “Koopa”).

## Adding a language

1. Copy `content/locales/ru` to `content/locales/<xx>` and translate the values (keep keys,
   parameters, scene line counts and speakers).
2. Add `<xx>` to `LOCALES`, `LOCALE_NAMES` and `BOOT_TEXT` in `src/ui/i18n.ts`.
3. Run `npm test`; optionally produce voice takes and add an e2e spec like `e2e/english.spec.ts`.

## English style and glossary

British spelling; typographic quotes “ ” and apostrophes ’; guests are “they”, the Nameless Guest,
Kupa, Dubodyor and Proshka are “he”, Tikhaya is “she”. Granny calls Mira “dearie”; Kupa says
“missus”, Proshka “little missus”, the Salesman “madam”.

| Russian | English |
|---|---|
| Крестец (tavern, spirit) / хозяин перекрёстка | Krestets / the Master of the Crossroads |
| Ведьмина кухня на границе миров | A Witch's Kitchen at the Edge of Worlds |
| Аграфена Крестовна, бабушка | Granny Agrafena (Agrafena Krestovna), Granny |
| Леший Дубодёр, Берегиня Тихая, Домовой Прошка | Dubodyor the Leshy, Tikhaya the Bereginya, Proshka the Domovoi |
| Коммивояжёр из Зеркала | the Salesman from the Mirror |
| Лесовичок, Речная девочка | Little Woodling, River Girl |
| Гость без имени, Хранитель перекрёстка | the Nameless Guest, the Guardian of the Crossroads |
| Лес, Река, Город, Погост; поминальная тень | Forest, River, City, Churchyard; memorial shade |
| Радость, Грусть, Гнев, Страх, Ностальгия, Одиночество, Трепет | Joy, Sorrow, Anger, Fear, Nostalgia, Loneliness, Flutter |
| Надежда, Янтарная радость, Догорающая радость | Hope, Amber Joy, Smouldering Joy |
| Осадок, Мутное, чистая/мутная склянка | Sediment, Murk, pure/murky jar |
| Жар, искорки, ключи-заводные, Нити памяти, Пустое золото | Heat, sparks, winding keys, Memory threads, Empty gold |
| Межсветье | the Betweenlight |
| ходики, тик, Кукушка; Смена ветра, Предрассветный звон | the clock, tick, the cuckoo; Change of wind, Predawn chime |
| из печи / горячее / остывшее | straight from the stove / hot / cold |
| Слушать (до дна), Варить, Опыт, Сгустить, Отказать | Listen (to the bottom), Cook, Experiment, Condense, Turn away |
| Лавка Зеркала, Банка Тишины, Двухстворка, Рукавицы Купы | Mirror Shop, Jar of Silence, Twin Burner, Kupa's Mittens |
| Расклад бабушки, Трамвай 33, завет, сундучок | Granny's cards, Tram 33, vow, chest (save slot) |
| Чай с дымом, Нимбус-рамен, Дегтярные пряники, Сбитень из старой открытки | Smoky Tea, Nimbus Ramen, Tar Gingerbread, Old Postcard Sbiten |
| Уха из тумана, Пустые щи, Перепечи громовые, Ряпушка в янтаре | Fog Ukha, Empty Shchi, Thunder Perepechi, Vendace in Amber |
| Кисель забытых имён, Чай мужества, Болтушка из трамвайного билета | Kissel of Forgotten Names, Courage Tea, Tram Ticket Boltushka |
| Пряженец (двенадцати чувств), Пирог из собственной памяти | Spinner's Pie (of Twelve Feelings), Pie of One's Own Memory |
| «Заводная», «Помнишь?», «Новая пружина», «Письмо» | “Clockwork”, “Remember?”, “A New Spring”, “The Letter” |
| Стандарт, Бабушкин, Час волка | Standard, Granny's, Hour of the Wolf |
