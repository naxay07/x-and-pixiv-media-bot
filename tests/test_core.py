import json

import pytest

from bot.config import Config, ConfigError
from bot.links import parse
from bot.naming import file_name, safe_folder
from bot.settings import Store
from bot.tags import match

TAGS = ["fatih terim", "Şükrü Saracoğlu", "cats", "album 1"]


@pytest.mark.parametrize("text, tag", [
    ("fatih terim", "fatih terim"),
    ("FATİH TERİM", "fatih terim"),
    ("fatıh terım", "fatih terim"),
    ("#fatihterim", "fatih terim"),
    ("fatih trim", "fatih terim"),
    ("faith terim", "fatih terim"),
    ("terim fatih", "fatih terim"),
    ("ft", "fatih terim"),
    ("F.T.", "fatih terim"),
    ("f t", "fatih terim"),
    ("sukru saracoglu", "Şükrü Saracoğlu"),
    ("ss", "Şükrü Saracoğlu"),
    ("cast", "cats"),
])
def test_tag_matches(text, tag):
    assert match(text, TAGS).tag == tag


@pytest.mark.parametrize("text", ["album 2", "dogs", "fatih", "x", "c", "🙂"])
def test_tag_is_not_guessed(text):
    assert match(text, TAGS).tag is None


def test_near_tags_are_suggested():
    assert match("fatih", TAGS).suggestions[0] == "fatih terim"


def test_shared_initials_ask():
    found = match("ft", ["fatih terim", "fernando torres"])
    assert found.tag is None
    assert set(found.suggestions) == {"fatih terim", "fernando torres"}


def test_exact_name_beats_initials():
    assert match("ft", ["fatih terim", "ft"]).tag == "ft"


def test_equally_close_typos_ask():
    assert match("ali kaa", ["ali kaya", "ali kaan"]).tag is None


@pytest.mark.parametrize("url", [
    "https://x.com/nasa/status/123456",
    "https://twitter.com/nasa/status/123456?s=20&t=abc",
    "x.com/nasa/status/123456/photo/2",
    "https://mobile.twitter.com/nasa/statuses/123456",
    "https://x.com/i/web/status/123456",
    "https://www.x.com/i/status/123456",
    "https://vxtwitter.com/nasa/status/123456",
    "https://fxtwitter.com/nasa/status/123456",
    "https://d.fixupx.com/nasa/status/123456",
])
def test_links(url):
    assert parse(url) == (["123456"], "")
    assert parse(f"fatih terim {url}") == (["123456"], "fatih terim")
    assert parse(f"{url}\nfatih terim") == (["123456"], "fatih terim")


def test_several_links_once_each():
    text = "ft https://x.com/a/status/11 https://x.com/b/status/22 https://x.com/a/status/11"
    assert parse(text) == (["11", "22"], "ft")


@pytest.mark.parametrize("text", ["hello", "https://notx.com/a/status/1", "https://x.com/nasa"])
def test_no_links(text):
    assert parse(text)[0] == []


def test_file_names():
    assert file_name("nasa", "123", 1, 1, "jpg") == "@nasa-123.jpg"
    assert file_name("nasa", "123", 2, 3, "mp4") == "@nasa-123-2.mp4"


@pytest.mark.parametrize("name, folder", [
    ("fatih terim", "fatih terim"), ("../x", "x"), ("a/b\\c", "a b c"), ("..", ""), (" a: b? ", "a b"),
])
def test_safe_folder(name, folder):
    assert safe_folder(name) == folder


def test_store_survives_restart(tmp_path):
    store = Store(tmp_path / "s.json", {"nextcloud"}, {"telegram"})
    store.toggle("image", "telegram")
    store.set_mode("video", "fixupx")
    assert store.add_tag("Fatih Terim") == "Fatih Terim"
    again = Store(tmp_path / "s.json", {"local"}, {"local"})
    assert again.destinations("image") == {"nextcloud", "telegram"}
    assert again.mode("video") == "fixupx"
    assert again.tags == ["Fatih Terim"]


def test_store_rules(tmp_path):
    store = Store(tmp_path / "s.json", {"nextcloud"}, {"telegram"})
    assert store.toggle("image", "nextcloud") is False  # the last one stays
    assert store.destinations("image") == {"nextcloud"}
    store.add_tag("Fatih Terim")
    assert store.add_tag("fatıh  terim") == "Fatih Terim"
    assert store.tags == ["Fatih Terim"]
    with pytest.raises(ValueError):
        store.add_tag("../")
    with pytest.raises(ValueError):
        store.set_mode("image", "vxtwitter")
    store.remove_tag("Fatih Terim")
    assert store.tags == []


def test_store_ignores_unknown_values(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"image": {"to": ["ftp"], "mode": "zip"}}))
    store = Store(path, {"nextcloud"}, {"telegram"})
    assert store.destinations("image") == {"nextcloud"}
    assert store.mode("image") == "quick"


ENV = {"TELEGRAM_BOT_TOKEN": "1:a", "ALLOWED_USER_IDS": "5, 6"}


def test_config():
    cfg = Config.from_env(ENV | {"NEXTCLOUD_URL": "https://c.example/", "NEXTCLOUD_USER": "u",
                                 "NEXTCLOUD_PASSWORD": "p"})
    assert cfg.allowed == {5, 6}
    assert cfg.nextcloud.url == "https://c.example"
    assert cfg.nextcloud.folder == cfg.nextcloud.tags_folder == "X media"
    assert cfg.local_folder is None
    assert Config.from_env(ENV).nextcloud is None


@pytest.mark.parametrize("env", [
    {}, ENV | {"ALLOWED_USER_IDS": "me"}, ENV | {"NEXTCLOUD_URL": "https://c.example"},
])
def test_config_errors(env):
    with pytest.raises(ConfigError):
        Config.from_env(env)
