import json

import pytest

from bot.config import Config, ConfigError
from bot.links import parse
from bot.naming import pixiv_name, safe_folder, x_name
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
    assert parse(url) == ([("x", "123456")], "")
    assert parse(f"fatih terim {url}") == ([("x", "123456")], "fatih terim")
    assert parse(f"{url}\nfatih terim") == ([("x", "123456")], "fatih terim")


def test_several_links_once_each():
    text = "ft https://x.com/a/status/11 https://x.com/b/status/22 https://x.com/a/status/11"
    assert parse(text) == ([("x", "11"), ("x", "22")], "ft")


@pytest.mark.parametrize("text", ["hello", "https://notx.com/a/status/1", "https://x.com/nasa"])
def test_no_links(text):
    assert parse(text)[0] == []


@pytest.mark.parametrize("url", [
    "https://www.pixiv.net/artworks/153193811",
    "https://www.pixiv.net/en/artworks/153193811#1",
    "pixiv.net/i/153193811",
    "https://www.pixiv.net/member_illust.php?mode=medium&illust_id=153193811",
    "https://www.phixiv.net/en/artworks/153193811",
])
def test_pixiv_links(url):
    assert parse(f"{url} fatih terim") == ([("pixiv", "153193811")], "fatih terim")


def test_both_sites_in_one_message():
    text = "https://www.pixiv.net/artworks/5 ft https://x.com/a/status/5"
    assert parse(text) == ([("pixiv", "5"), ("x", "5")], "ft")


def test_pixiv_file_names():
    assert pixiv_name("LOWRISE", "153193811", "commission", 1, 1, "png") == "LOWRISE - 153193811 - commission.png"
    assert pixiv_name("LOWRISE", "1", "a", 2, 3, "jpg") == "LOWRISE - 1 - a - 2.jpg"
    assert pixiv_name("az./万丈梓", "1", 'a/b: "c"?', 1, 1, "jpg") == "az. 万丈梓 - 1 - a b c.jpg"
    assert pixiv_name("../x", "1", "wait...", 1, 1, "jpg") == "x - 1 - wait....jpg"
    assert pixiv_name("///", "1", "", 1, 1, "jpg") == "unknown - 1.jpg"


def test_long_pixiv_names_fit_a_file_system():
    name = pixiv_name("名" * 100, "153193811", "題" * 100, 200, 200, "png")
    assert len(name.encode()) <= 240
    assert name.endswith(" - 200.png") and " - 153193811 - 題" in name


def test_file_names():
    assert x_name("nasa", "123", 1, 1, "jpg") == "@nasa-123.jpg"
    assert x_name("nasa", "123", 2, 3, "mp4") == "@nasa-123-2.mp4"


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
