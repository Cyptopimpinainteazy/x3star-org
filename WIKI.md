# X3·STAR project map

The public product is the creator network in `bigo-train/`, a FastAPI application.
The visual source of truth lives in `project/README.md` and `project/api/tokens.md`.
The original 3D landing is retained at `/city`. Existing train ranks and rewards
use Redis; account-owned public profiles and sessions use SQLite (`social/`).

Read `bigo-train/README.md` for local startup, verification and deployment.
Historical social plans in `bigo-train/docs/superpowers/` describe future phases;
only executable routes and current tests establish delivered capabilities.

The universal journey is discover → account → publish creator profile → share.
External profile links are self-reported. Bigo ownership proof separately enables
Bigo train actions. Never infer verified ownership from a public link.

## What each light on /city is

`/city` is a map of the creator network, drawn over Denver. Click a light, or pick a
place in the map key, to fly there. The map key lists three kinds of place: C for
Creators, D for Discover and P for Play. Each kind has its own colour, and its letter
and name always appear with that colour.

- **Denver downtown.** The only place at its real position. Its buildings are real
  footprints, so the skyline is Denver's. The page draws all 113,314 of them.
- **Raised towers.** The top creators on the Bigo train. The founder comes first, then
  the rest of the queue, up to 40 riders. Each tower is cyan. Its height is at least
  its building's height and at least 60 m, so the top creator's tower is at least 150 m.
  Click a tower to open that creator's card.
- **Your home.** The dark grey box nearest the centre. It grows with your progress:
  14 m for a studio, 30 m for a loft, 60 m for a house and 110 m for an estate.
  Signed-out visitors see the studio.
- **Place lights.** The other places sit on a globe. Each one is a ring, a cluster of
  small towers and a faint beam, in the kind's colour. Its label gives the name and a
  one-line purpose, and shows when the light faces the camera. Positions are for
  spacing, except Denver, which is real.
- **Outlines.** Every building 12 m or taller has a thin line along its edges.
- **Lit windows.** Buildings 24 m or taller show lit windows on about one face in five,
  one row every 6 m.
- **Red points.** Buildings 100 m or taller carry a red point above the roof. The points pulse.
- **Caps.** Buildings 120 m or taller, and every twelfth building counting out from
  downtown, have a coloured cap. Caps pulse at their own rates.

The 16th Street Mall is a pale strip through the core. A bloom pass makes the lines glow.

## Where the building data comes from

The Denver footprints come from a City of Denver building outlines file. That file is
not stored in this repository. `bigo-train/scripts/build_south_denver.py` reads it and
writes `bigo-train/static/geo/south-denver-buildings.json`, which the page loads once.
The licence and release date of the source are not recorded here. See
`bigo-train/docs/unification.md` for the steps and the open questions.

## Where the place data lives

`bigo-train/city_places.py` holds the three kinds and the six places. The map key,
the labels, the tour, the place card and the plain text list under the scene all read
from that one list, so a change there reaches every view.
