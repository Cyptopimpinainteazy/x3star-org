# Creator network integration — 2026-12-27

Goal: join the supplied visual city/design system, Redis creator train, and SQLite
account implementation into one usable creator discovery and sharing product.

Acceptance: creators from supported platforms can sign up, publish/edit/unpublish
an account-owned profile, appear in a paginated searchable directory, and share a
canonical profile. External URLs are HTTPS and platform restricted; they do not
claim ownership or API integration. Train writes still require Bigo ownership.

Execution: add SQLite profile/link storage and HTTP boundary tests; add shared
public navigation and responsive discovery/profile/editor pages; connect account
onboarding and retain the city; fix referral continuity, train promises, and
search metadata/sitemap; verify with pytest, real Redis/SQLite HTTP and browser
execution, then independently review the diff.

Measure campaign arrivals, successful signups, publishing and outbound profile
clicks with daily aggregate counters. No IP, raw referrer, visitor identifier or
third-party tracker is stored. Counters measure requests, not unique people.
No external posts are sent automatically. Public platform links are not synced
feeds. Friends, messaging, uploads and groups remain future social phases.

## Where the city page reads its data

| Part of the page | Source | Notes |
|---|---|---|
| Raised towers and the top creators list | Redis: the Bigo train queue (`train:queue:bigo`, top 40) and each rider's record (`user:bigo:<id>`) | Only public fields reach the page: nickname, avatar, Bigo ID, live and VIP flags, points, ripple count, and the card and profile links. |
| Founder | `MAIN_BIGO_ID`, read from the environment | Added first at rank "00", as on the train. Skipped if the record is missing; the page still renders. |
| Your home | Your account's progress: profile completion, linked networks, creator activity | Signed-out visitors see the studio tier. |
| Denver buildings | `bigo-train/static/geo/south-denver-buildings.json` | Built once by the script below. |
| Places, kinds and text | `bigo-train/city_places.py` | One list feeds the key, labels, tour, card and text list. |
| Colours | Design tokens `star-a`, `star-b` and `star-c` | Each kind maps to one token in the page. |

## Building data

**Source.** A building outlines file. The page's own code comment calls it the
"City of Denver 2018 outlines". The script reads it from a local upload path,
`/mnt/user-data/uploads/ODC_PROP_BUILDINGOUTLINES_A_-8442354176706690185.geojson`,
which is hard-coded at the top of `bigo-train/scripts/build_south_denver.py`. That
file is not in this repository. Its licence and release date are not recorded in the
repository either. Check the source's terms before publishing the derived data anywhere else.

**Build.** From `bigo-train/`, run
`python scripts/build_south_denver.py static/geo/south-denver-buildings.json`.
It needs `shapely`, which `requirements.txt` does not list. The script does this:

1. Keeps buildings whose centroid is inside this box: south 39.62, north 39.755,
   west -105.06, east -104.955. That runs from Englewood to downtown.
2. Projects to metres from downtown (lat 39.7392, lon -104.9903):
   x = (lon - lon0) × 111,320 × cos(lat0), and z = -(lat - lat0) × 110,574.
3. Drops footprints under 15 m².
4. Replaces each footprint with its minimum rotated rectangle, giving width, depth,
   angle and centre. Irregular footprints become boxes.
5. Sets height to BLDG_HEIGH (feet) × 0.3048, with a floor of 6 m.
6. Writes `origin`, `fields` (`x, z, w, d, angle, h`) and `buildings`.

**The shipped file.** It holds 113,314 buildings, from 6 m to 218.5 m tall. Of these,
3,885 are 12 m or taller, 1,240 are 24 m or taller, and 96 are 100 m or taller. The
file is 4.08 MB.

**Load and sort.** The page fetches the file once and sorts every building by distance
from downtown. The nearest building is your home slot. The next slots hold riders in
queue order.

The rider list can arrive before the file does, when there are no slots to fill yet.
So the page keeps the last list it was given, and applies it again when the file
arrives. Without that, the towers would wait for the next one-minute refresh.

## The places

Each place has a kind, a name, a link, a position, a purpose and a longer text.
`bigo-train/city_places.py` is the only list. A test keeps each purpose to 72
characters or fewer, so it fits on a label. Positions are for spacing. Denver is the
only place at its real position, and it has no visible light on the globe. Its
position is a click target only.

## Known gaps

- The build script hard-codes its source path. A rebuild needs that file at that
  path, or an edit to the script.
- `shapely` is missing from `requirements.txt`.
- Rider towers use the Creators colour, but they carry no letter or name. The design
  rules ask for a letter or name next to every kind colour.
- The scene hard-codes several colours, such as the red points and the window colours.
  The design rules ask for tokens.
- The scene enables shadows. The design rules say no shadows.
- The scene names two colours `NEON_CYAN` and `NEON_MAGENTA`, but they are cream and
  pale grey. Rename them before anyone reads them as cyan and magenta.
- `bigo-train/README.md` describes `/city` as a chrome-logo flyover. The page now shows
  the Denver map.
