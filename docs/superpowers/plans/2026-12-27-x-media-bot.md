# X Media Bot Implementation Plan

**Goal:** a Telegram bot that saves X media to Nextcloud, Telegram and/or a local folder, with tags.
**Architecture:** pure modules (tags, links, naming, relay parsing, settings) under a pipeline that
downloads each file once and hands it to every destination; aiogram handles chat and menus.
**Tech Stack:** Python 3.14, aiogram 3 (its aiohttp does all HTTP), pytest.
**Spec:** docs/superpowers/specs/2026-12-27-x-media-bot-design.md

## Global Constraints
- Only runtime dependency: aiogram. Secrets only from the environment.
- File name `@{handle}-{status_id}[-n].{ext}`.
- Telegram limits: 50 MB per file, 10 MB per quick photo.

## Review Focus
- Turkish letters in tags (`İ`, `ı`, `ş`) match their plain forms. (Task 1)
- `album 2` must not be taken for the tag `album 1`. (Task 1)
- Tag names such as `../x` cannot leave the folder. (Task 1)
- A relay returning a non-X address is refused. (Task 2)
- Nextcloud being down still leaves the Telegram copy delivered. (Task 2)

## Tasks
- [x] **1. Pure core:** `tags.py` `match(text, tags) -> Match(tag, suggestions)`; `links.py`
  `parse(text) -> (ids, rest)`; `naming.py` `file_name(...)`, `safe_folder(name)`;
  `settings.py` `Store`; `config.py` `Config.from_env(env)`. Tests for each.
- [x] **2. Media:** `relay.py` `parse_fx`, `parse_vx`, `fetch_post`; `destinations.py`
  `LocalFolder`, `Nextcloud`; `pipeline.py` `save_post`. Tests against local HTTP servers.
- [x] **3. Chat:** `telegram_out.py` sending with limits and fallbacks; `chat.py` handlers,
  video links (`vxtwitter`, `fixupx` modes, nothing downloaded for them), tag buttons, `/settings`, `/tags`, `/addtag`; `__main__.py`.
- [x] **4. Package:** Dockerfile, compose file, `.env.example`, README; run the container in
  Podman against a stand-in Telegram server and a real Nextcloud.
