X3·STAR is a chrome X caught in three orbits, hanging over a city of light. Every surface is deep space seen through a terminal: near-black ground, the logo's ice blue, violet and magenta, and monospace type.

## Voice

- Write short, declarative sentences. Two beats work best: "Three stars. One orbit."
- The wordmark is `X3·STAR`: capitals, a middle dot, set in the `display` family. In running copy and addresses write `x3star`.
- Address the reader as "you"; x3star is "we".
- Sentence case for headlines and buttons. Uppercase only in the `label` style, which may open with `//` like a code comment.
- No emoji, no exclamation marks.

## Colour

- Paint every page on `void`. Use `surface` only for panels and tags that must lift off it.
- Set copy in `ink`; secondary copy in `muted`.
- The three star colours come straight from the logo. `star-a` (ice blue) leads: it fills the primary button, draws the cursor, and marks the one thing to do next. `star-b` (violet) is for focus and the second kind of place. `star-c` (magenta) is the rarest: the third kind and one accent per view.
- Every use of a kind's colour also carries its letter or name. Never tell two things apart by colour alone.
- Keep star colours to small areas: lights on a dark field, not section backgrounds. No blue-to-violet gradient fills on UI; the gradient belongs to the logo's chrome only.
- Put `on-star` text on any star fill; never `ink`.
- Draw control borders in `line-strong`; decorative rules in `line`.
- Focus ring: 2px solid `star-b`, offset 2px, on every interactive element.

## Type

- Headlines and the wordmark in the `display` family (Orbitron), whose wide, squared capitals echo the logo's lettering. One `display` headline per page, ending in the blinking `_` cursor in `star-a`; `h1` and `h2` below it.
- Everything else in JetBrains Mono (`sans` and `mono` both name it): `body-lg` for leads, `body` for copy, `label` (uppercase, tracked) for eyebrows, tags and telemetry.
- Both families load from Google Fonts; there are no font files in this system.

## Space and shape

- Lay out on the four steps: `space-2`, `space-4`, `space-8`, `space-16`. Page gutter is `space-16` on desktop, `space-4` on phones.
- Corners are hard. Buttons, chips, inputs and tags use `radius-sm`; cards use `radius-md`. `radius-pill` is for status dots only.
- No shadows. Depth comes from light in the scene, and from `surface` on `void`.
- A faint scanline texture (1px `void` lines every 3px) may sit over the scene, never over text.

## Motion and the scene

- The front page is a live three.js world, not a backdrop: a night-time city map the visitor flies over, where every `x3star.net` subdomain is a marker on a beam of light and opens a card when clicked. Build it from `components/LandingPage/preview.html`.
- The logo hangs over the middle of the city in 3D and never stops turning: a chrome X, a core sphere, and three orbit rings. Each ring carries one star (`star-a`, `star-b`, `star-c`), and those three stars are the city's only coloured light.
- The page opens close on the logo, then pulls back to show the city.
- A marker takes the star colour of its kind, everywhere: lit building, beam, badge, chip and card. Buildings are outlined in `line-strong`; streets are `muted`, with points of light running along them.
- Read every scene colour from the tokens; never hard-code one.
- On wide screens keep the map's centre right of the headline, with a `void` scrim under the copy. On phones the map sits above the copy.
- With `prefers-reduced-motion`, hold the logo, the street lights, the camera drift and the cursor still, and skip the opening move.

## Logo and icons

- The logo is in the `logos` asset group as a poster on a starfield, with animated variants as video. There is no transparent or vector mark yet, so in UI set the wordmark `X3·STAR` in the `display` family at weight 800, in `ink`, and use the 3D logo from the landing page where a mark is needed.
- There is no icon set yet. Use text labels.


---

## Consuming this system (generated — do not edit)

Every path named below is under `project/` in this design system: read `project/api/tokens.md`, not `api/tokens.md`.

1 component is documented without a runnable `components/bundle.js`: read each component’s card, and its README where it has one (`components/<Comp>/README.md`), and build to those guidelines. Tokens: the values are on `api/tokens.md`; a Slides deck or Design canvas also takes `tokens.json` by file path. On a Design canvas, also copy `tokens.css` to `project/ds/<folder>/tokens.css` in the call that installs this system, and link it in each artboard that uses this system, right after the `support.js` line and before the system’s other stylesheets: `<link rel="stylesheet" href="ds/<folder>/tokens.css">` (with one `../` in front for each folder the artboard is in).

**Read, per thing:** a component’s props, parts and examples: `api/components/<Comp>.md`; token values: `api/tokens.md`; stored assets and their paths: `api/assets/<Group>.md`. After this README, fetch the cards and fonts you need in ONE message as parallel calls — none depends on another.

**Two rules.** Before you use a thing — a component, a token group, an icon, an asset — read its card from the index below; a value you did not read from a card is a guess. `tokens.json`, `manifest.json` and `design-system.json` are sources for tools: hand them over. `components/<Comp>/README.md` is the long-form second read a card links to; `SKILL.md` and `artifact-type/` beside them are authoring guidance, not needed to consume the system.

## Index (generated — do not edit)

**Tokens**

- `api/tokens.md` — Every token: surface, text, fill, palette, type, spacing, radius. (6.3k)

**Icons and assets**

- `api/assets/logos.md` — 10 files, by asset id. (1.7k)

**Components** (`api/components/<Comp>.md`, 1)

- **Pages**: `LandingPage` — The x3star front page: a full-screen three.js city map you fly over
