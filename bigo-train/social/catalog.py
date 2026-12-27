"""Supported public profile destinations; links never imply API access or ownership."""

PLATFORMS = {
    'bigo': {'name': 'Bigo Live', 'hosts': ('bigo.tv',), 'tagline': 'Meet live hosts beyond a single room.', 'prompt': 'Share your public Bigo profile and explore other live creators. Bigo ownership verification separately unlocks the train.'},
    'tiktok': {'name': 'TikTok', 'hosts': ('tiktok.com',), 'tagline': 'Give short-form viewers a place to find the rest of your work.', 'prompt': 'Put your TikTok profile beside your other channels so visitors can choose where to follow you.'},
    'youtube': {'name': 'YouTube', 'hosts': ('youtube.com',), 'tagline': 'Connect your videos, streams and wider community.', 'prompt': 'Link your public YouTube channel, describe what you create, and help viewers find your other platforms.'},
    'twitch': {'name': 'Twitch', 'hosts': ('twitch.tv',), 'tagline': 'Stay discoverable between streams.', 'prompt': 'Share your Twitch channel alongside your videos and community links. Your X3·STAR page remains available when you are offline.'},
    'instagram': {'name': 'Instagram', 'hosts': ('instagram.com',), 'tagline': 'Let your profile open onto your whole creative world.', 'prompt': 'Bring your Instagram profile and other public channels together in one page you can share in your bio.'},
    'kick': {'name': 'Kick', 'hosts': ('kick.com',), 'tagline': 'Help viewers find you beyond the live stream.', 'prompt': 'Add your Kick channel and introduce your stream to creators and viewers across the network.'},
    'discord': {'name': 'Discord', 'hosts': ('discord.gg', 'discord.com'), 'tagline': 'Give your community a clear front door.', 'prompt': 'Add a public Discord invite to your creator page so people can choose to join your community.'},
    'telegram': {'name': 'Telegram', 'hosts': ('t.me',), 'tagline': 'Connect a public channel to the rest of your work.', 'prompt': 'Share your public Telegram channel or community link. Visitors choose whether to open it; no messages are sent automatically.'},
    'x': {'name': 'X', 'hosts': ('x.com', 'twitter.com'), 'tagline': 'Turn a short introduction into a lasting creator connection.', 'prompt': 'Link your public X profile and give people a single page to explore your other channels.'},
    'bluesky': {'name': 'Bluesky', 'hosts': ('bsky.app',), 'tagline': 'Make your creative work easy to follow across networks.', 'prompt': 'Add your public Bluesky profile beside your streams, videos and community links.'},
    'facebook': {'name': 'Facebook', 'hosts': ('facebook.com',), 'tagline': 'Bring your public creator page into a wider network.', 'prompt': 'Connect your public Facebook page with your other channels. X3·STAR does not import your private posts or contacts.'},
    'poppo': {'name': 'Poppo Live', 'hosts': ('poppolive.com',), 'tagline': 'Introduce your live community across platforms.', 'prompt': 'Publish your public Poppo profile link alongside your other channels. Train boarding is currently limited to verified Bigo accounts.'},
    'tango': {'name': 'Tango Live', 'hosts': ('tango.me',), 'tagline': 'Keep your community connected beyond the broadcast.', 'prompt': 'Share your Tango profile on a public creator page and discover people who create across live platforms.'},
    'mico': {'name': 'Mico Live', 'hosts': ('micous.com', 'mico.live'), 'tagline': 'Make your live identity easy to find.', 'prompt': 'Add your public Mico profile URL, then share one page with all your creator channels.'},
    'chamet': {'name': 'Chamet', 'hosts': ('chametw.com',), 'tagline': 'Give visitors one place to find your channels.', 'prompt': 'Share your public Chamet profile together with your other creator destinations.'},
    'uplive': {'name': 'Uplive', 'hosts': ('up.live',), 'tagline': 'Connect your audience across live communities.', 'prompt': 'Introduce your Uplive channel through your creator page, with a bio and links visitors can explore.'},
    'clapper': {'name': 'Clapper', 'hosts': ('clapperapp.com',), 'tagline': 'Bring your short videos and live community together.', 'prompt': 'Link your Clapper profile with your other public channels on a single shareable page.'},
    'favorited': {'name': 'Favorited', 'hosts': ('favorited.com',), 'tagline': 'Help new viewers find your live community.', 'prompt': 'Add your Favorited profile and introduce what you stream to creators across platforms.'},
    'yalla': {'name': 'Yalla Live', 'hosts': ('yalla.live',), 'tagline': 'Connect your live conversations to a wider audience.', 'prompt': 'Publish a public Yalla profile link alongside your other creator destinations.'},
    'liveme': {'name': 'LiveMe', 'hosts': ('liveme.com',), 'tagline': 'Build connections that last beyond a broadcast.', 'prompt': 'Add your public LiveMe profile URL and let visitors find your wider creative work.'},
}
TOPICS = ('Gaming', 'Music', 'Lifestyle', 'Art & design', 'Chat & community', 'Education', 'Other')
