"""Builds the games for the browser and for Windows.

    python -m venv .venv
    .venv\\Scripts\\pip install pygame==2.6.1 pygbag==0.9.3 pyinstaller pillow pytest
    .venv\\Scripts\\python build.py tic-tac-toe          (web version  -> dist/<name>/)
    .venv\\Scripts\\python build.py --exe tic-tac-toe    (Windows app  -> desktop/<Name>.exe)
    .venv\\Scripts\\python build.py --shortcut tic-tac-toe   (double-click icon in E:\\Projects\\Game Shortcuts)
    .venv\\Scripts\\python build.py --apk-key            (once: the signing key for the Android apps)
    .venv\\Scripts\\python build.py --apk                (Android apps -> dist-android/<name>.apk)

The Android apps are Trusted Web Activities made with Bubblewrap (npm i -g @bubblewrap/cli; it
needs Java 17 and the Android SDK, set in ~/.bubblewrap/config.json): each opens its game's page
on the site full screen, so every web update reaches the app with no app update. The site proves
it owns the apps with /.well-known/assetlinks.json (written next to the apks; it goes in the
portfolio's public/.well-known/). Keep the signing key backed up: without it the apps can't be updated.

Each folder in dist/ is a complete web page: upload it anywhere and open its
index.html. The page downloads Python itself from pygame-web.github.io, so it
needs an internet connection.

Try it first with:  python -m http.server 8100 -d dist
then open http://127.0.0.1:8100/tic-tac-toe/ (not "localhost": pygbag treats
that name as its own test server and the game never finishes loading).
"""
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECTS = HERE                  # each game is a folder of this repo, named like its web address

# name in the web address: where the game lives and how its page looks
GAMES = {
    "tic-tac-toe": {
        "folder": "tic-tac-toe",
        "title": "Tic Tac Toe",
        "exe": "TicTacToe",
        "size": (600, 800),
        "icon": "tictactoe.chalk:icon",
        "page": "#141c19",              # the dark room around the blackboard (no wood)
        "note": ("#25332e", "#ece9de"),  # the "click to start" note: slate and chalk
        "leave_out": ["images", "sounds", "tests", "tic_tac_toe.py", "icon.ico", "*.lnk"],
    },
    "dots-and-boxes": {
        "folder": "dots-and-boxes",
        "title": "Dots & Boxes",
        "exe": "DotsAndBoxes",
        "size": (600, 800),
        "icon": "dots.paper:icon",
        "page": "#282e3a",              # the desk around the notebook page
        "note": ("#f8f6ee", "#262c46"),  # the "click to start" note: paper and pen
        "leave_out": ["Connecting Dots.py", "Connecting Dots.spec", "game", "get-pip.py", "icons", "sound",
                      "tests", "venv_connecting_dots", "README.md", "icon.ico", "*.lnk"],
    },
    "guess-the-number": {
        "folder": "guess-the-number",
        "title": "Guess the Number",
        "exe": "GuessTheNumber",
        "size": (600, 800),
        "icon": "safe.look:icon",
        "page": "#0e1115",              # the dark wall around the steel door
        "note": ("#1c2128", "#d4ac58"),  # the "click to start" note: steel and brass
        "leave_out": ["Guess_The_Number.py", "game", "Icons", "sound", "tests", "README.md", "icon.ico", "*.lnk"],
    },
    "snake": {
        "folder": "snake",
        "title": "Snake",
        "exe": "Snake",
        "size": (600, 800),
        "icon": "lcd.look:icon",
        "page": "#12161c",              # the phone around the LCD
        "note": ("#acc67e", "#222e1a"),  # the "click to start" note: LCD green and pixels
        "leave_out": ["Snake.py", "Snake.spec", "game", "high_score.pkl", "icons", "sound", "tests",
                      "README.md", "icon.ico", "*.lnk"],
    },
}

# what the shared template uses, swapped for each game's own colours
TEMPLATE_PAGE = "#eadfc8"
TEMPLATE_NOTE = ("#ffe97d", "#2b2b30")


def prepare(name, temp):
    """Copy the game into a temp folder (so the game folder stays clean) and draw its icon."""
    game = GAMES[name]
    copy = Path(temp) / name
    source = PROJECTS / game["folder"]
    anywhere = shutil.ignore_patterns(".*", "__pycache__", "build", "dist", "*_best*.txt")
    top = shutil.ignore_patterns(*game["leave_out"])          # old files sit at the game folder's top only

    def skip(folder, names):
        return anywhere(folder, names) | (top(folder, names) if Path(folder) == source else set())
    shutil.copytree(source, copy, ignore=skip)
    shutil.copytree(HERE / "engine", copy / "engine", ignore=shutil.ignore_patterns("__pycache__", "tests"))
    draw_icon(name, copy, copy / "icon.png")
    return copy


def draw_icon(name, folder, png, size=256):
    """Ask the game to draw its own icon, so the icon always matches the game."""
    module, func = GAMES[name]["icon"].split(":")
    draw = ("import os, sys; os.environ['SDL_VIDEODRIVER'] = 'dummy'; import pygame; pygame.init(); "
            f"from {module} import {func}; pygame.image.save({func}({size}), sys.argv[1])")
    subprocess.run([sys.executable, "-c", draw, str(png)], cwd=folder, check=True)


def build_web(name):
    game = GAMES[name]
    with tempfile.TemporaryDirectory() as temp:
        copy = prepare(name, temp)
        template = (HERE / "paper.tmpl").read_text(encoding="utf-8")
        template = template.replace(TEMPLATE_PAGE, game["page"])
        for old, new in zip(TEMPLATE_NOTE, game["note"]):
            template = template.replace(old, new)
        (Path(temp) / "game.tmpl").write_text(template, encoding="utf-8")
        width, height = game["size"]
        subprocess.run([sys.executable, "-m", "pygbag", "--build", "--title", game["title"],
                        "--width", str(width), "--height", str(height),
                        "--template", str(Path(temp) / "game.tmpl"), "--icon", str(copy / "icon.png"), str(copy)],
                       check=True, stdout=subprocess.DEVNULL)
        shutil.copytree(copy / "build" / "web", HERE / "dist" / name, dirs_exist_ok=True)
    fill_loader(name)
    add_install_files(name)
    print("built web", name)


def how_to(name):
    """The game's own HOW_TO list (in its game.py), so the loader's cards match the game."""
    package = GAMES[name]["icon"].split(".")[0]
    tree = ast.parse((PROJECTS / GAMES[name]["folder"] / package / "game.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "HOW_TO" for t in node.targets):
            return ast.literal_eval(node.value)
    return []


def fill_loader(name):
    """Put the archive's real size (for the progress bar) and the how-to cards into the page."""
    page = HERE / "dist" / name / "index.html"
    archive = (HERE / "dist" / name / f"{name}.tar.gz").stat().st_size
    tips = [t for t in how_to(name) if len(t) <= 220]          # cards short enough to read in 5 seconds
    html = page.read_text(encoding="utf-8")
    html = html.replace("__NJ_ARCHIVE_BYTES__", str(archive)).replace("__NJ_TIPS__", json.dumps(tips))
    if not (page.parent / "loader.ogg").exists():               # no music: don't ask for it (a 404 in the console)
        html = re.sub(r'\s*<audio id="ld-music"[^>]*></audio>', "", html)
    page.write_text(html, encoding="utf-8")


# The offline cache. The game's own files are fetched fresh when online (so a new build shows at
# once) and kept for offline; pygbag's CDN files never change under one address, so they are
# served from the cache. Online play always goes to the server.
SERVICE_WORKER = """const CACHE = "nj-__NAME__-__VERSION__";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(
    caches.keys()
        .then((keys) => Promise.all(keys.filter((k) => k.startsWith("nj-__NAME__-") && k !== CACHE).map((k) => caches.delete(k))))
        .then(() => self.clients.claim())));
const live = (url) => url.protocol.startsWith("http") && !url.hostname.endsWith("supabase.co");
// the page lists what it loaded before this worker started (the page itself, pygbag's files)
self.addEventListener("message", (e) => {
    const urls = ((e.data && e.data.keep) || []).filter((u) => live(new URL(u)));
    e.waitUntil(caches.open(CACHE).then((c) => Promise.all(urls.map((u) => c.match(u).then((hit) =>
        hit || fetch(u).then((r) => r.status === 200 ? c.put(u, r) : null).catch(() => null))))));
});
const keep = (request, response) => {
    if (response.status === 200 || response.type === "opaque") {
        const copy = response.clone();
        caches.open(CACHE).then((c) => c.put(request, copy));
    }
    return response;
};
self.addEventListener("fetch", (e) => {
    const request = e.request, url = new URL(request.url);
    if (request.method !== "GET" || !live(url)) return;
    if (url.origin === location.origin) {
        e.respondWith(fetch(request).then((r) => keep(request, r)).catch(() => caches.match(request)));
    } else {
        e.respondWith(caches.match(request).then((hit) => hit || fetch(request).then((r) => keep(request, r))));
    }
});
"""


def add_install_files(name):
    """Make the page an installable app: a manifest, its icons, and an offline cache."""
    from PIL import Image

    game, out = GAMES[name], HERE / "dist" / name
    with tempfile.TemporaryDirectory() as temp:
        png = Path(temp) / "icon.png"
        draw_icon(name, PROJECTS / game["folder"], png, 512)
        big = Image.open(png).convert("RGBA")
        big.save(out / "icon-512.png")
        big.resize((192, 192), Image.LANCZOS).save(out / "icon-192.png")
    app = {"name": game["title"], "short_name": game["title"], "start_url": "./", "scope": "./",
           "display": "fullscreen", "orientation": "portrait",
           "background_color": game["page"], "theme_color": game["page"],
           "icons": [{"src": f"icon-{s}.png", "sizes": f"{s}x{s}", "type": "image/png", "purpose": "any"}
                     for s in (192, 512)]}
    (out / "manifest.webmanifest").write_text(json.dumps(app, indent=2), encoding="utf-8")
    version = hashlib.sha1((out / f"{name}.tar.gz").read_bytes()).hexdigest()[:10]
    worker = SERVICE_WORKER.replace("__NAME__", name).replace("__VERSION__", version)
    (out / "sw.js").write_text(worker, encoding="utf-8")


SITE = "niruddeshjatra.space"
APK_KEY = Path.home() / ".android-keys" / "niruddeshjatra-games.keystore"   # never in the repo
APK_KEY_ALIAS = "games"
APK_VERSION = ("1.0.1", 2)          # the app shell only; the game itself updates on the site


def apk_manifest(name):
    """Bubblewrap's description of the Android app for one game."""
    game, page = GAMES[name], f"https://{SITE}/games/{name}/"
    return {
        "packageId": "space.niruddeshjatra." + name.replace("-", ""),
        "host": SITE, "startUrl": f"/games/{name}/", "fullScopeUrl": page,
        "name": game["title"], "launcherName": game["title"],
        "display": "fullscreen", "orientation": "portrait",
        "themeColor": game["page"], "themeColorDark": game["page"],
        "navigationColor": game["page"], "navigationColorDark": game["page"],
        "navigationDividerColor": game["page"], "navigationDividerColorDark": game["page"],
        "backgroundColor": game["page"],
        "iconUrl": page + "icon-512.png", "webManifestUrl": page + "manifest.webmanifest",
        "enableNotifications": False, "enableSiteSettingsShortcut": True,   # see test_build
        "fallbackType": "customtabs", "minSdkVersion": 24, "splashScreenFadeOutDuration": 300,
        "appVersion": APK_VERSION[0], "appVersionName": APK_VERSION[0], "appVersionCode": APK_VERSION[1],
        "signingKey": {"path": str(APK_KEY), "alias": APK_KEY_ALIAS},
        "generatorApp": "bubblewrap-cli", "shortcuts": [], "features": {},
    }


def asset_links(fingerprint):
    """The site's word that the apps signed with this key may show its pages full screen."""
    return [{"relation": ["delegate_permission/common.handle_all_urls"],
             "target": {"namespace": "android_app", "package_name": apk_manifest(g)["packageId"],
                        "sha256_cert_fingerprints": [fingerprint]}} for g in GAMES]


def jdk_tool(tool):
    config = json.loads((Path.home() / ".bubblewrap" / "config.json").read_text(encoding="utf-8"))
    return str(Path(config["jdkPath"]) / "bin" / tool)


def make_apk_key():
    """Once: the key every app is signed with. keytool asks for its password; keep both safe."""
    if APK_KEY.exists():
        sys.exit(f"{APK_KEY} already exists; a new key would orphan the apps signed with it")
    APK_KEY.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([jdk_tool("keytool"), "-genkeypair", "-keystore", str(APK_KEY), "-alias", APK_KEY_ALIAS,
                    "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
                    "-dname", f"CN={SITE}"], check=True)
    print("signing key made:", APK_KEY, "- back it up (and its password) somewhere safe")


def build_apk(name):
    folder, out = HERE / "android" / name, HERE / "dist-android"
    folder.mkdir(parents=True, exist_ok=True)
    out.mkdir(exist_ok=True)
    manifest = folder / "twa-manifest.json"
    manifest.write_text(json.dumps(apk_manifest(name), indent=2), encoding="utf-8")
    bubblewrap = shutil.which("bubblewrap") or sys.exit("Bubblewrap missing: npm i -g @bubblewrap/cli")
    # Bubblewrap starts "gradlew.bat" by bare name, which this setting stops Windows finding in the project
    env = {k: v for k, v in os.environ.items() if k.lower() != "nodefaultcurrentdirectoryinexepath"}
    # and no Gradle left running afterwards: on Windows it keeps files locked that the next build replaces
    env["GRADLE_OPTS"] = (env.get("GRADLE_OPTS", "") + " -Dorg.gradle.daemon=false").strip()
    # and Bubblewrap signs the app bundle with a bare "jarsigner", which is in the JDK's bin folder
    env["PATH"] = str(Path(jdk_tool("jarsigner")).parent) + os.pathsep + env.get("PATH", "")
    for step in (["update", "--skipVersionUpgrade"], ["build"]):
        subprocess.run([bubblewrap, *step, f"--directory={folder}", f"--manifest={manifest}"],
                       cwd=folder, env=env, check=True)
    shutil.copy(folder / "app-release-signed.apk", out / f"{name}.apk")
    print("built apk", name)


def fingerprint_from(report):
    """apksigner's SHA-256 line, written the way assetlinks.json wants it (AB:CD:...)."""
    digest = next(line.rsplit(":", 1)[1].strip() for line in report.splitlines() if "SHA-256 digest" in line)
    return ":".join(digest[k:k + 2] for k in range(0, len(digest), 2)).upper()


def apk_fingerprint(apk):
    """The SHA-256 of the key an apk is signed with."""
    config = json.loads((Path.home() / ".bubblewrap" / "config.json").read_text(encoding="utf-8"))
    tools = sorted((Path(config["androidSdkPath"]) / "build-tools").iterdir())[-1]
    report = subprocess.run([str(tools / "apksigner.bat"), "verify", "--print-certs", str(apk)],
                            capture_output=True, text=True, check=True, env={**os.environ, "JAVA_HOME": config["jdkPath"]}).stdout
    return fingerprint_from(report)


def build_exe(name):
    from PIL import Image

    game = GAMES[name]
    with tempfile.TemporaryDirectory() as temp:
        copy = prepare(name, temp)
        Image.open(copy / "icon.png").save(copy / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
                        "--name", game["exe"], "--icon", str(copy / "icon.ico"),
                        *(["--add-data", f"{copy / 'fonts'};fonts"] if (copy / "fonts").is_dir() else []),
                        "--distpath", str(HERE / "desktop"), "--workpath", str(Path(temp) / "work"),
                        "--specpath", str(Path(temp) / "spec"), "main.py"],
                       cwd=copy, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("built exe", HERE / "desktop" / f"{game['exe']}.exe")


def make_shortcut(name):
    """A "double-click to play" icon in the game's folder that starts main.py with
    your own Python (signed by the Python Software Foundation), for PCs where
    Windows Smart App Control refuses unsigned apps like the .exe."""
    from PIL import Image

    game = GAMES[name]
    folder = PROJECTS / game["folder"]
    with tempfile.TemporaryDirectory() as temp:
        draw_icon(name, folder, Path(temp) / "icon.png")
        Image.open(Path(temp) / "icon.png").save(folder / "icon.ico", sizes=[(s, s) for s in (16, 32, 48, 256)])
    pythonw = Path(sys.base_prefix) / "pythonw.exe"
    shortcuts = HERE.parent / "Game Shortcuts"        # all games' icons in one folder, ready to copy to the desktop
    shortcuts.mkdir(exist_ok=True)
    link = shortcuts / f"{game['title']}.lnk"
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK); "
              "$s.TargetPath = $env:PYW; $s.Arguments = 'main.py'; $s.WorkingDirectory = $env:DIR; "
              "$s.IconLocation = $env:ICO; $s.Save()")
    env = {**os.environ, "LINK": str(link), "PYW": str(pythonw), "DIR": str(folder), "ICO": str(folder / "icon.ico")}
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, check=True)
    print("made shortcut", link)


if __name__ == "__main__":
    args = sys.argv[1:]
    mode = next((a for a in args if a.startswith("--")), "--web")
    if mode == "--apk-key":
        make_apk_key()
        sys.exit()
    if mode == "--apk":                 # one password for all four, kept in this process only
        import getpass
        os.environ["BUBBLEWRAP_KEYSTORE_PASSWORD"] = os.environ["BUBBLEWRAP_KEY_PASSWORD"] = \
            getpass.getpass("signing key password: ")
    build = {"--web": build_web, "--exe": build_exe, "--shortcut": make_shortcut, "--apk": build_apk}[mode]
    for game in [a for a in args if not a.startswith("--")] or GAMES:
        build(game)
    if mode == "--apk":                 # the site's half of the deal, for the portfolio's public/.well-known/
        links = asset_links(apk_fingerprint(next((HERE / "dist-android").glob("*.apk"))))
        (HERE / "dist-android" / "assetlinks.json").write_text(json.dumps(links, indent=2), encoding="utf-8")
        print("wrote dist-android/assetlinks.json")
    if mode == "--web":                 # the bare address sends people to the games page on the portfolio
        (HERE / "dist").mkdir(exist_ok=True)
        (HERE / "dist" / "index.html").write_text(
            '<!doctype html><meta http-equiv="refresh" content="0; url=https://niruddeshjatra.space/games">'
            '<a href="https://niruddeshjatra.space/games">niruddeshjatra.space/games</a>', encoding="utf-8")
