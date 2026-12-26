# X media bot: design

**Intent:** send a Telegram bot an X link and have the post's media saved in full
resolution to the places you chose, with tags deciding the folder. Personal use.
Saving to several places and tags matter most.

## Decided with the user
- Media lookup goes through public relays, no X account. Private posts are out of scope.
- Images and videos each have their own set of destinations: Nextcloud, Telegram, local folder.
- Telegram copies are sent quick (compressed) or as a file.
- Videos sent to Telegram have a third choice: reply with a vxtwitter or d.fixupx link instead
  of uploading. Which one is picked in `/settings`. Other destinations are unaffected.
- A tag sent with the link picks the folder. Typos and initials work. Unclear or new
  tags get buttons, never a guess.
- File name `@{user-id}-{status-id}`, user-id being the handle.
- Settings are changed with buttons in the chat; secrets are environment variables.
- One small Python container for Docker and Podman. Only allowed Telegram accounts are answered.

## Approaches considered
- **FxTwitter with VxTwitter as backup (picked):** no account; a third party sees the links.
- **gallery-dl with X cookies:** can see more posts, but puts an X account at risk.
- **X's embed endpoint (as TwiGram does):** refuses requests since December 2026.
- Settings as a Telegram Mini App or web page: needs a public HTTPS address.

## Builder's calls
- FixupX links are accepted, but it has no API of its own: it is FxTwitter.
- GIFs follow the video settings (X serves them as MP4).
- Several files in one post get `-1`, `-2`…
- A post without media falls back to the media of the post it quotes, named after that post.
- Tag folders are inside the usual folder, unless `NEXTCLOUD_TAGS_FOLDER` says otherwise.
- A tag asks for a folder. If a kind of media only goes to Telegram, a tagged post is
  also saved to Nextcloud, or to the local folder when Nextcloud is not set up.
- A tag may arrive as its own message, before or after the link (iOS share sheet). A link without
  a known tag, or text without a link, waits two seconds for the other half. Both must have been
  sent within five seconds of each other.
- Matching ignores case, accents and Turkish dotted/dotless i. Numbers must match exactly.
- One failing destination never stops the others; the reply says what happened to each.
- Files over Telegram's limit are answered with the direct link.
- Media is only fetched from `twimg.com`, whatever a relay returns.

## Pixiv (added 2026-12-27)
- File name `{artist} - {post number} - {title}`, for example `LOWRISE - 153193811 - commission`.
  Posts with several pages get ` - 1`, ` - 2`... at the end. Long names are shortened to fit.
- Read straight from Pixiv without an account. Posts Pixiv only shows after signing in
  (age-restricted ones) are reported, not saved.
- Animations (ugoira) are zips of frames. They become MP4 with ffmpeg, keeping each frame's
  timing, and follow the video settings.
- `ANIMATIONS=false` builds the image without ffmpeg; the bot then says animations are off.
- Pixiv shares the destinations, tags and folders with X. The vxtwitter and d.fixupx choices
  only exist for X, so Pixiv animations are sent quick instead.
- Pixiv may send only 20-50 KB/s outside Japan. X and Pixiv each save two posts at a time, so
  Pixiv never holds up X; posts with several files show which one is being fetched; a download
  that gets no data for a minute continues where it stopped, up to three times.
- Posts show “Waiting” until their turn. The queue is in memory only; losing it on a restart is
  accepted.
- Pixiv's files cannot be opened by direct link, so an oversized one is answered with the post's link.
