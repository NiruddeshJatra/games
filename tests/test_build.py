"""The copy that gets packed for the web keeps the game's own sounds and drops the old files."""
import os
import shutil
import subprocess

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import build  # noqa: E402


def test_web_copy_keeps_game_sounds_and_drops_old_top_level_files(tmp_path):
    copy = build.prepare("tic-tac-toe", tmp_path)
    assert (copy / "tictactoe" / "sounds" / "chalk_1.ogg").exists()
    assert (copy / "engine" / "sounds" / "ui" / "click_1.ogg").exists()
    assert not (copy / "sounds").exists() and not (copy / "tic_tac_toe.py").exists()
    assert not (copy / "engine" / "tests").exists()


def test_page_asks_for_loader_music_only_when_the_game_has_it(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "HERE", tmp_path)
    monkeypatch.setattr(build, "how_to", lambda name: [])
    out = tmp_path / "dist" / "g"
    out.mkdir(parents=True)
    (out / "g.tar.gz").write_bytes(b"x" * 10)
    page = '<p>__NJ_ARCHIVE_BYTES__ __NJ_TIPS__</p>\n        <audio id="ld-music" src="loader.ogg" loop></audio>\n'
    (out / "index.html").write_text(page, encoding="utf-8")
    build.fill_loader("g")
    assert "loader.ogg" not in (out / "index.html").read_text(encoding="utf-8")   # no file: no 404

    (out / "index.html").write_text(page, encoding="utf-8")
    (out / "loader.ogg").write_bytes(b"OggS")
    build.fill_loader("g")
    assert "loader.ogg" in (out / "index.html").read_text(encoding="utf-8")


def test_install_files_make_the_page_an_installable_app(tmp_path, monkeypatch):
    import json

    import pygame as pg

    def fake_icon(name, folder, png, size=256):
        pg.image.save(pg.Surface((size, size)), str(png))

    monkeypatch.setattr(build, "HERE", tmp_path)
    monkeypatch.setattr(build, "draw_icon", fake_icon)
    out = tmp_path / "dist" / "snake"
    out.mkdir(parents=True)
    (out / "snake.tar.gz").write_bytes(b"game v1")
    build.add_install_files("snake")

    app = json.loads((out / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert app["name"] == "Snake" and app["start_url"] == "./" and app["scope"] == "./"
    assert app["display"] == "fullscreen" and app["orientation"] == "portrait"
    assert app["background_color"] == build.GAMES["snake"]["page"]
    for icon in app["icons"]:
        size = int(icon["sizes"].split("x")[0])
        assert pg.image.load(str(out / icon["src"])).get_size() == (size, size)
    assert {i["sizes"] for i in app["icons"]} == {"192x192", "512x512"}

    worker = (out / "sw.js").read_text(encoding="utf-8")
    assert "supabase.co" in worker                       # online play is never served from the cache
    assert 'addEventListener("message"' in worker        # takes the page's list of what already loaded
    node = shutil.which("node")
    if node:                                             # a worker with a syntax error never installs
        check = subprocess.run([node, "--check", str(out / "sw.js")], capture_output=True, text=True)
        assert check.returncode == 0, check.stderr
    first = worker
    (out / "snake.tar.gz").write_bytes(b"game v2")
    build.add_install_files("snake")
    assert (out / "sw.js").read_text(encoding="utf-8") != first   # a new build gets a new cache


def test_page_links_the_manifest_and_starts_the_offline_cache():
    page = (build.HERE / "paper.tmpl").read_text(encoding="utf-8")
    assert '<link rel="manifest" href="manifest.webmanifest">' in page
    assert 'register("sw.js")' in page
    assert "postMessage({ keep:" in page      # what loaded before the worker started gets kept too


def test_android_app_opens_the_game_on_the_site_full_screen():
    app = build.apk_manifest("tic-tac-toe")
    assert app["packageId"] == "space.niruddeshjatra.tictactoe"      # Java names: no dashes
    assert app["host"] == "niruddeshjatra.space" and app["startUrl"] == "/games/tic-tac-toe/"
    assert app["fullScopeUrl"] == "https://niruddeshjatra.space/games/tic-tac-toe/"
    assert app["iconUrl"] == "https://niruddeshjatra.space/games/tic-tac-toe/icon-512.png"
    assert app["webManifestUrl"] == "https://niruddeshjatra.space/games/tic-tac-toe/manifest.webmanifest"
    assert app["display"] == "fullscreen" and app["orientation"] == "portrait"
    assert app["name"] == app["launcherName"] == "Tic Tac Toe"
    assert app["themeColor"] == app["backgroundColor"] == build.GAMES["tic-tac-toe"]["page"]
    assert app["signingKey"] == {"path": str(build.APK_KEY), "alias": build.APK_KEY_ALIAS}
    assert app["enableNotifications"] is False


def test_android_app_declares_the_site_settings_activity_the_launcher_needs():
    # androidbrowserhelper 2.8 turns ManageDataLauncherActivity on or off at every launch, and
    # Bubblewrap only declares that activity when this is on; off, the app crashed on start.
    app = build.apk_manifest("tic-tac-toe")
    assert app["enableSiteSettingsShortcut"] is True
    assert build.APK_VERSION[1] >= 2          # a new build, so phones take it as an update
    assert app["splashScreenFadeOutDuration"] == 300            # left out, Bubblewrap writes a broken build.gradle
    ids = {build.apk_manifest(g)["packageId"] for g in build.GAMES}
    assert len(ids) == len(build.GAMES)                             # one app per game


def test_site_vouches_for_the_apps_signed_with_the_key():
    links = build.asset_links("AA:BB")
    assert {link["target"]["package_name"] for link in links} == {build.apk_manifest(g)["packageId"] for g in build.GAMES}
    for link in links:
        assert link["relation"] == ["delegate_permission/common.handle_all_urls"]
        assert link["target"] == {"namespace": "android_app", "package_name": link["target"]["package_name"],
                                  "sha256_cert_fingerprints": ["AA:BB"]}


def test_fingerprint_is_read_from_apksigner_in_assetlinks_format():
    report = ("Signer #1 certificate DN: CN=niruddeshjatra.space\n"
              "Signer #1 certificate SHA-256 digest: 0a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f9\n"
              "Signer #1 certificate SHA-1 digest: 0a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d\n")
    assert build.fingerprint_from(report) == ("0A:1B:2C:3D:4E:5F:60:71:82:93:A4:B5:C6:D7:E8:F9:"
                                              "0A:1B:2C:3D:4E:5F:60:71:82:93:A4:B5:C6:D7:E8:F9")


def test_apk_build_lets_windows_run_gradlew_from_the_project(monkeypatch, tmp_path):
    # Bubblewrap starts "gradlew.bat" by bare name; NoDefaultCurrentDirectoryInExePath hides it
    monkeypatch.setattr(build, "HERE", tmp_path)
    monkeypatch.setenv("NoDefaultCurrentDirectoryInExePath", "1")
    monkeypatch.setattr(build.shutil, "which", lambda name: "bubblewrap")
    monkeypatch.setattr(build, "jdk_tool", lambda tool: str(tmp_path / "jdk" / "bin" / tool))
    monkeypatch.setattr(build.shutil, "copy", lambda *a: None)
    envs = []
    monkeypatch.setattr(build.subprocess, "run", lambda cmd, **kw: envs.append(kw.get("env")))
    build.build_apk("snake")
    assert len(envs) == 2
    assert all(env is not None and "NoDefaultCurrentDirectoryInExePath" not in env for env in envs)
    # no Gradle left running afterwards, holding files the next build needs to replace
    assert all("-Dorg.gradle.daemon=false" in env["GRADLE_OPTS"] for env in envs)
    # Bubblewrap signs the app bundle with a bare "jarsigner", which lives in the JDK
    assert all(env["PATH"].split(build.os.pathsep)[0] == str(tmp_path / "jdk" / "bin") for env in envs)
