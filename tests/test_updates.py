"""The update check and the search for Cellpose installations (no network, no real environments)."""

import io
import json

from fast_hippos import __version__, cellpose_envs, updates


def release(tag, setup=True, **kw):
    assets = [{"name": f"FAST-HIPPOS-Setup-{tag.lstrip('v')}.exe", "browser_download_url": "https://x/setup.exe"}] if setup else []
    return {"tag_name": tag, "assets": assets, "body": "notes", "html_url": "https://x", "zipball_url": "https://x/z"} | kw


def test_version_order():
    order = ["0.1.0.dev1", "0.1.0a2", "0.1.0b1", "0.1.0b2.dev0", "0.1.0b2", "0.1.0rc1", "0.1.0", "0.1.1", "0.2.0", "1.0.0"]
    keys = [updates.version_key(v) for v in order]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)
    assert updates.is_newer("v0.1.0rc1", "0.1.0b2") and not updates.is_newer("0.1.0b2", "0.1.0rc1")


def test_only_published_releases_with_the_setup_count():
    found = [release("example-data", setup=False), release("v0.3.0", draft=True), release("v0.4.0", prerelease=True),
             release("v0.1.0b2"), release("v0.2.0")]
    assert updates.pick_latest(found)["version"] == "0.2.0"
    assert updates.pick_latest([release("example-data", setup=False)]) is None
    assert updates.pick_latest({"message": "rate limit"}) is None


def test_daily_check_and_choices(tmp_path, monkeypatch):
    url = tmp_path / "releases.json"
    url.write_text(json.dumps([release("v99.0.0")]))
    monkeypatch.setenv("FAST_HIPPOS_UPDATE_URL", url.as_uri())
    u = updates.Updater(tmp_path / "updates.json")
    assert u.due() and updates.CHECK_EVERY == 24 * 3600
    info = u.check()
    assert info["newer"] and info["offer"] and info["latest"]["version"] == "99.0.0" and info["current"] == __version__
    assert not u.due()  # not again today
    assert not u.choice("skip")["offer"]
    again = updates.Updater(tmp_path / "updates.json")  # remembered
    assert again.data["skip"] == "99.0.0" and not again.offer()
    assert not again.choice("auto_off")["check"] and not again.due()


def test_failed_check_keeps_the_last_answer(tmp_path, monkeypatch):
    url = tmp_path / "releases.json"
    url.write_text(json.dumps([release("v99.0.0")]))
    monkeypatch.setenv("FAST_HIPPOS_UPDATE_URL", url.as_uri())
    u = updates.Updater(tmp_path / "updates.json")
    u.check()
    url.unlink()
    info = u.check()
    assert info["error"] and info["latest"]["version"] == "99.0.0"


def test_no_update_during_an_analysis(tmp_path):
    u = updates.Updater(tmp_path / "updates.json")
    u.data["latest"] = {"version": "99.0.0"}
    try:
        u.start(1234, True, lambda: None)
    except ValueError as e:
        assert "analysis" in str(e)
    else:
        raise AssertionError("must refuse")


def make_env(root, version, conda=False):
    root.mkdir(parents=True)
    (root / "conda-meta" if conda else root).mkdir(exist_ok=True)
    if not conda:
        (root / "pyvenv.cfg").write_text("")
    python = root / ("python.exe" if conda else "Scripts/python.exe")
    python.parent.mkdir(exist_ok=True)
    python.write_text("")
    (root / "Lib" / "site-packages" / f"cellpose-{version}.dist-info").mkdir(parents=True)
    return python


def test_finds_environments_without_starting_them(tmp_path):
    a = make_env(tmp_path / "data" / "project" / ".venv", "3.1.1.3")
    b = make_env(tmp_path / "miniforge3" / "envs" / "cp4", "4.2.1.1", conda=True)
    make_env(tmp_path / "windows" / "skipped", "3.0.0")  # a system folder
    envs = list(cellpose_envs.walk_for_envs([tmp_path], lambda: False))
    assert {e.name for e in envs} == {".venv", "cp4"}
    assert cellpose_envs.env_python(envs[0]) in (a, b)
    assert {cellpose_envs.cellpose_version(e) for e in envs} == {"3.1.1.3", "4.2.1.1"}


def test_search_can_be_cancelled(tmp_path):
    make_env(tmp_path / "x", "3.1.1.3")
    assert list(cellpose_envs.walk_for_envs([tmp_path], lambda: True)) == []


def test_found_is_only_offered(tmp_path):
    env = tmp_path / "env"
    python = make_env(env, "4.2.1.1")
    s = cellpose_envs.CellposeSetup(tmp_path / "state")
    s._add(env)
    s._save()
    st = cellpose_envs.CellposeSetup(tmp_path / "state").state()  # kept for the next start
    assert st["found"] == [{"python": str(python), "version": "4.2.1.1", "major": 4}]
    assert st["bundled"] == {"3": None, "4": None}  # a found installation is not used by itself


def test_pytorch_for_intel_macs():
    """PyTorch stopped at 2.2.2 for Intel Macs (also an Intel Python under Rosetta); everything else gets the tested pair."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("install", Path(__file__).parents[1] / "installer" / "install.py")
    install = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(install)
    assert install.torch_for("darwin", "x86_64") == ["torch==2.2.2", "torchvision==0.17.2", "numpy<2"]
    assert install.torch_for("darwin", "arm64") == install.torch_for("win32", "AMD64") == install.TORCH


FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry><updated>2026-12-20T10:00:00Z</updated>
<link rel="alternate" type="text/html" href="https://github.com/Jalink-lab/FAST-HIPPOS-Python/releases/tag/v9.0.0"/>
<content type="html">&lt;p&gt;Big news.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;&lt;strong&gt;New&lt;/strong&gt; thing&lt;/li&gt;&lt;li&gt;Other&lt;/li&gt;&lt;/ul&gt;</content></entry>
<entry><updated>2026-01-01T10:00:00Z</updated>
<link rel="alternate" type="text/html" href="https://github.com/Jalink-lab/FAST-HIPPOS-Python/releases/tag/example-data"/>
<content type="html">data</content></entry>
</feed>"""


def test_the_feed_when_the_api_limit_is_used_up(tmp_path, monkeypatch):
    """403 from the API (rate limit): the releases feed of github.com, and the newest release whose setup exists."""
    import urllib.error

    feed = tmp_path / "releases.atom"
    feed.write_text(FEED, encoding="utf-8")
    monkeypatch.setenv("FAST_HIPPOS_FEED_URL", feed.as_uri())
    monkeypatch.setattr(updates, "_exists", lambda url, timeout: url.endswith("Setup-9.0.0.exe"))

    def limited(*a, **k):
        raise urllib.error.HTTPError("https://api.github.com", 403, "rate limit exceeded", {}, None)

    monkeypatch.delenv("FAST_HIPPOS_UPDATE_URL", raising=False)
    def urlopen(req, timeout=15):
        if "api.github.com" in getattr(req, "full_url", str(req)):
            limited()
        return io.BytesIO(feed.read_bytes())

    monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
    info = updates.latest()
    assert info["version"] == "9.0.0" and info["notes"] == "Big news.\n- **New** thing\n- Other"
    assert info["source"].endswith("/v9.0.0/FAST-HIPPOS-9.0.0-source.zip")


def test_the_attached_sources_are_downloaded():
    found = [release("v1.0.0", assets=[{"name": "FAST-HIPPOS-Setup-1.0.0.exe", "browser_download_url": "s"},
                                       {"name": "FAST-HIPPOS-1.0.0-source.zip", "browser_download_url": "src"}])]
    assert updates.pick_latest(found)["source"] == "src"
    assert updates.pick_latest([release("v0.9.0")])["source"] == updates.source_url("v0.9.0")  # (not the API's zipball)
