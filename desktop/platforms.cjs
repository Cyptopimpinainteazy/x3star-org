'use strict';
// Launch destinations mirror the web catalog; these are native web sessions,
// not claims that the service exposes an inbox API to X3 STAR.
module.exports = [
  ['bigo', 'Bigo Live', 'https://www.bigo.tv/'],
  ['tiktok', 'TikTok', 'https://www.tiktok.com/'],
  ['youtube', 'YouTube', 'https://www.youtube.com/'],
  ['twitch', 'Twitch', 'https://www.twitch.tv/'],
  ['instagram', 'Instagram', 'https://www.instagram.com/'],
  ['kick', 'Kick', 'https://kick.com/'],
  ['discord', 'Discord', 'https://discord.com/app'],
  ['telegram', 'Telegram', 'https://web.telegram.org/'],
  ['x', 'X', 'https://x.com/'],
  ['bluesky', 'Bluesky', 'https://bsky.app/'],
  ['facebook', 'Facebook', 'https://www.facebook.com/'],
  ['poppo', 'Poppo Live', 'https://www.poppolive.com/'],
  ['tango', 'Tango Live', 'https://tango.me/'],
  ['mico', 'Mico Live', 'https://www.micous.com/'],
  ['chamet', 'Chamet', 'https://www.chametw.com/'],
  ['uplive', 'Uplive', 'https://up.live/'],
  ['clapper', 'Clapper', 'https://www.clapperapp.com/'],
  ['favorited', 'Favorited', 'https://www.favorited.com/'],
  ['yalla', 'Yalla Live', 'https://www.yalla.live/'],
  ['liveme', 'LiveMe', 'https://www.liveme.com/']
].map(([id, name, url]) => ({ id, name, url }));
