# X media bot

Send a Telegram bot an X link and it saves the post's images and videos in full resolution to
Nextcloud, back to the chat, to a local folder, or any mix of those. Images and videos have
separate settings. Add a tag to the message and the files go to that tag's folder.

## Set up

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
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

## Use

| You send | What happens |
|---|---|
| `https://x.com/nasa/status/123` | Saved to the usual places |
| `https://x.com/nasa/status/123 fatih terim` | Saved to the `fatih terim` folder |
| `ft https://x.com/nasa/status/123` | Same: initials work, and so do small typos (`fatih trim`) |

- If a tag is new or unclear, the bot asks with buttons. New tags can be created there.
- A tag asks for a folder. If your settings only send to Telegram, a tagged post is also saved to
  Nextcloud, or to the local folder if Nextcloud is not set up.
- Files are named `@handle-postnumber.jpg`. Posts with several files get `-1`, `-2` and so on.
- If a post has no media but quotes one that does, the quoted post's media is saved.

`/settings` has buttons for where images and videos go, and how Telegram copies are sent:

- **Quick:** compressed by Telegram, plays in the chat.
- **File:** the untouched original.
- **vxtwitter link** or **d.fixupx link** (videos only): a link instead of an upload.

`/tags` lists and removes tags, `/addtag name` adds one. Removing a tag keeps its files.

## Good to know

- Posts are looked up through FxTwitter, or VxTwitter if that fails. They see which posts you save.
  Private posts can't be saved.
- Telegram takes at most 50 MB per file from bots. For anything larger you get the direct link.
  Nextcloud and the local folder have no such limit. Running your own
  [Bot API server](https://core.telegram.org/bots/api#using-a-local-bot-api-server) and setting
  `TELEGRAM_API_URL` raises it to 2000 MB.
- `NEXTCLOUD_TAGS_FOLDER` puts tag folders somewhere other than inside `NEXTCLOUD_FOLDER`.

## Folder permissions

The bot runs as `PUID:PGID` from `.env` (1000 by default). That user must own `data` and
`downloads`: set them to the output of `id -u` and `id -g`, or `chown` the folders.

## Tests

```bash
podman run --rm -v .:/src:ro -w /src -e PYTHONDONTWRITEBYTECODE=1 docker.io/library/python:3.14-alpine sh -c "pip install -q -r requirements.txt pytest && pytest -q -p no:cacheprovider tests"
```
