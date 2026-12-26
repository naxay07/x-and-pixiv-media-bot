<p align="center"><img src="assets/icon.svg" alt="" width="128"></p>

<h1 align="center">X and Pixiv media bot</h1>

Send this Telegram bot an X or Pixiv link and it saves the post's images and videos in full
resolution to Nextcloud, back to the chat, to a local folder, or any mix of those. Images and videos
have separate settings. Add a tag to the message and the files go to that tag's folder.

## Set up

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token. For the profile photo, send
   BotFather `/setuserpic` and [assets/icon.png](assets/icon.png).
2. In Nextcloud, create an app password: Settings > Security > Devices & sessions.
3. On the server, in this folder:

   ```bash
   cp .env.example .env
   mkdir -p data downloads
   ```

4. Fill in `.env`. Leave `ALLOWED_USER_IDS` empty if you don't know your Telegram ID.
5. Start it with `docker compose up -d --build`.
6. If you left the ID empty, message the bot. It replies with the line to put in `.env`.
   Run `docker compose up -d` again afterwards.

With rootless Podman, set `PUID=0` and `PGID=0` in `.env` (that is your own user there, not real
root) and use `podman-compose` instead of `docker compose`.

`docker compose logs bot` shows what is wrong if it does not start.

To update later, run `git pull` and then `docker compose up -d --build`. Your tags and settings are
in `data/settings.json` and are kept.

## Use

| You send | What happens |
|---|---|
| `https://x.com/nasa/status/123` | Saved to the usual places |
| `https://x.com/nasa/status/123 fatih terim` | Saved to the `fatih terim` folder |
| `ft https://x.com/nasa/status/123` | Same: initials work, and so do small typos (`fatih trim`) |
| `https://www.pixiv.net/artworks/153193811 ft` | Pixiv links work the same way |

- The tag can also be its own message right before or after the link, which is how the iOS share
  sheet sends it. Links without a tag wait two seconds for one.
- If a tag is new or unclear, the bot asks with buttons. New tags can be created there.
- A tag asks for a folder. If your settings only send to Telegram, a tagged post is also saved to
  Nextcloud, or to the local folder if Nextcloud is not set up.
- If an X post has no media but quotes one that does, the quoted post's media is saved.

Files are named like this:

| | One file | Several files |
|---|---|---|
| X | `@nasa-123.jpg` | `@nasa-123-1.jpg`, `@nasa-123-2.jpg` |
| Pixiv | `LOWRISE - 153193811 - commission.png` | `LOWRISE - 153193811 - commission - 1.png` |

`/settings` has buttons for where images and videos go, and how Telegram copies are sent:

- **Quick:** compressed by Telegram, shows and plays in the chat.
- **File:** the file as saved, without Telegram's compression.
- **vxtwitter link** or **d.fixupx link** (X videos only): a link instead of an upload.

`/tags` lists and removes tags, `/addtag name` adds one. Removing a tag keeps its files.

## Good to know

- X posts are looked up through FxTwitter, or VxTwitter if that fails. They see which posts you save.
  Private posts can't be saved.
- Pixiv is read directly, without an account. Posts it only shows after signing in, such as
  age-restricted ones, can't be saved.
- X and Pixiv each save two posts at a time, and the rest show “🕒 Waiting”. The queue is only kept in
  memory: after a restart, send any unfinished links again.
- Pixiv can be slow outside Japan. Its downloads never hold up X links, posts with several files
  show progress, and a stalled download continues where it stopped.
- Pixiv animations become MP4s and follow the video settings. The converter, ffmpeg, more than
  doubles the size of the image. To leave it out, set `ANIMATIONS=false` in `.env` and rebuild with
  `docker compose up -d --build`. Still images are unaffected.
- Telegram takes at most 50 MB per file from bots. For anything larger you get a link.
  Nextcloud and the local folder have no such limit. Running your own
  [Bot API server](https://core.telegram.org/bots/api#using-a-local-bot-api-server) and setting
  `TELEGRAM_API_URL` raises it to 2000 MB.
- `NEXTCLOUD_TAGS_FOLDER` puts tag folders somewhere other than inside `NEXTCLOUD_FOLDER`.

## Folder permissions

The bot runs as `PUID:PGID` from `.env` (1000 by default). That user must own `data` and
`downloads`: set them to the output of `id -u` and `id -g`, or `chown` the folders.

## Tests

```bash
podman run --rm -v .:/src:ro -w /src -e PYTHONDONTWRITEBYTECODE=1 docker.io/library/python:3.14-alpine sh -c "pip install -q -r requirements.txt pytest && apk add -q ffmpeg && pytest -q -p no:cacheprovider tests"
```

## Credits

The bot relies on:

- [FxTwitter](https://github.com/FxEmbed/FxEmbed) and
  [VxTwitter](https://github.com/dylanpdx/BetterTwitFix), which look up X posts
- [aiogram](https://github.com/aiogram/aiogram), which talks to Telegram
- [FFmpeg](https://ffmpeg.org), which converts Pixiv animations

These projects were studied while building it. None of their code is included:

- [Twitter/X Media Downloader](https://greasyfork.org/en/scripts/560318-twitter-x-media-downloader) by
  KanashiiWolf, whose file naming for X posts is used here
- [Image Max URL](https://github.com/qsniyg/maxurl) by qsniyg, for how to get original-size images
- [TwiGram](https://github.com/Matin-B/TwiGram) and [TwiDLBot](https://github.com/Matin-B/TwiDLBot) by Matin-B

This project is not affiliated with X, Pixiv, Telegram or Nextcloud.

## Licence

[MIT](LICENSE)
