The x3star front page: a full-screen three.js city map you fly over. Every section of the site is a named marker on a beam of light; clicking one flies the camera there and opens its card, whose button goes to that section. The X3·STAR logo turns in 3D over the middle of the city, and the three stars orbiting it light the streets.

## What you provide

- The list of places, as the `places` array at the top of the script. Each has a kind, a display name, the `x3star.net` subdomain its button opens, and one line of text. The preview ships fourteen, one per public subdomain (`adult` is deliberately left off the map):
  - Chain: Blockchain, Block Explorer, Bridge, TPS (`blockchain-tps-go`), API, Analytics.
  - AI + Learn: AI, Agents, Academy, Blog.
  - Play: Casino, Community, Chat, Cam.
- The three kinds are Chain, AI + Learn and Play. Each owns one star colour (`star-a`, `star-b`, `star-c`) and one badge letter (C, A, P).
- The one-line card texts are placeholder until x3star supplies its own.
- Nothing for the scene: the city is generated in code, with no map data, images or models. It loads `three@0.160.0` from jsDelivr and reads every colour from the tokens.

## How the scene works

- The city is a generated street grid with a river through it, taller toward the middle. Buildings are lit boxes with `line-strong` outlines; streets are dashed `muted` lines. Windows glow in `ink`, and the river has a faint `star-b` surface.
- The city stands on cratered ground under a nebula sky, with a ringed planet and a dark moon low on the horizon and crystal spires in `line-strong` around its edge. Every texture is painted in code from the tokens.
- A marker is three parts in its kind's colour: the building under it filled solid, a beam of light, and a hexagon badge carrying the kind's letter in `on-star`. Every badge has its section's name beside it.
- The logo is built from geometry, not from an image: two extruded chrome slabs for the X, a core sphere, three elliptical rings and two dashed instrument circles. Its chrome reflects a sky painted from `ink`, `star-a`, `void`, `star-b` and `star-c`. It turns continuously and bobs slightly.
- Each ring carries one star with a point light, so the city's colour shifts as the stars go round. Points of light in the three star colours run along the streets.
- The page opens close on the logo and pulls back to the city after about two seconds, or at the first input.
- Drag to look around. With the canvas focused, the arrow keys or WASD fly across the map. Click a badge, or use Prev / Next, to visit a place; Esc or "Back to the map" returns. The three chips in the bottom bar show or hide each kind. There is no scroll hijacking.
- `prefers-reduced-motion` holds the logo, the street lights and the camera drift still, skips the opening move and cuts between views. If WebGL is unavailable the page stays a plain `void` hero with the same copy.

## Do

- Keep the map's centre right of the copy from 900px up, and the map above the copy below that.
- Keep one primary button (`star-a` fill, `on-star` label) per view.
- Give every kind a text label wherever its colour appears: the chip, the card and the letter on the badge.

## Don't

- Don't add a fourth marker colour. More kinds than three means sub-labels inside a kind, not new hues.
- Don't put copy over the map without the `void` scrim under it.
