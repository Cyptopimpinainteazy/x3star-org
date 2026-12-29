"""The places on the city map.

One list feeds everything that names a place or a kind: the map key and its legend,
the labels on the globe, the place card and tour, the plain text list under the
scene, and the scene's own data. Change a name or a purpose here and every view follows.
"""

# Each kind has one letter and one name. Colour comes from the design tokens in the page.
CITY_KINDS = (
    {"key": "creators", "letter": "C", "name": "Creators"},
    {"key": "discover", "letter": "D", "name": "Discover"},
    {"key": "play", "letter": "P", "name": "Play"},
)

# lat and lon only place each light on the globe, and they are for spacing.
# Denver downtown is the only place at its real position.
CITY_PLACES = (
    {
        "kind": "creators",
        "name": "Denver downtown",
        "url": "/creators",
        "lat": 39.7392,
        "lon": -104.9903,
        "purpose": "Each raised tower is a top creator on the Bigo train.",
        "text": "Your home district, built from real Denver buildings. Click a raised tower to open that creator profile.",
    },
    {
        "kind": "creators",
        "name": "Your creator profile",
        "url": "/account/profile",
        "lat": 52,
        "lon": 8,
        "purpose": "A public page with your bio and your platform links.",
        "text": "Publish a bio and your platform links on one page you can share anywhere.",
    },
    {
        "kind": "discover",
        "name": "Explore platforms",
        "url": "/platforms",
        "lat": 33,
        "lon": 128,
        "purpose": "Creators across video, streaming and community platforms.",
        "text": "Discover creators across video, streaming and community platforms, each with its own platform page.",
    },
    {
        "kind": "discover",
        "name": "Creator opportunities",
        "url": "/scouts",
        "lat": -24,
        "lon": -48,
        "purpose": "Host and agency listings. Openings depend on partners.",
        "text": "Explore the existing host and agency listings. Availability depends on configured partners.",
    },
    {
        "kind": "play",
        "name": "Bigo creator train",
        "url": "/train",
        "lat": 2,
        "lon": 104,
        "purpose": "Where verified Bigo creators queue for promotion.",
        "text": "A separate promotion queue for accounts with verified Bigo ownership. Train points are not proof of an external follow.",
    },
    {
        "kind": "play",
        "name": "Tournament room",
        "url": "/tournament",
        "lat": -34,
        "lon": 151,
        "purpose": "The Bigo community leaderboard and room.",
        "text": "Visit the existing Bigo community leaderboard and room.",
    },
)

_KIND_BY_KEY = {kind["key"]: kind for kind in CITY_KINDS}


def places_for_page():
    """Every place with its kind's letter and name, in the order the map lists them."""
    return [
        {
            **place,
            "letter": _KIND_BY_KEY[place["kind"]]["letter"],
            "kind_name": _KIND_BY_KEY[place["kind"]]["name"],
        }
        for place in CITY_PLACES
    ]
