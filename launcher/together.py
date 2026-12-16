"""Play together: ReVIved-MP (https://github.com/ReVIvedMP/ReVIved-MP, GPL-3.0),
multiplayer for larp-based builds. One player hosts (a small server on their
PC, which this starts) and everyone, the host too, joins it. You share one
world: each player plays from their own story save, past the prologue.

The files come from ReVIved-MP's latest GitHub release, checked against the
SHA-256 GitHub lists for each download: the client DLL (copied into the game's
mods folder only for a together session) and the server for this system."""

import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import tkinter as tk
import urllib.request
import zipfile
from pathlib import Path
from tkinter import messagebox, ttk

import net
import ui

REPO = "ReVIvedMP/ReVIved-MP"
WINDOWS = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WINDOWS else 0
PORT = 7777
DEFAULTS = {"mode": "off", "name": "", "host": "", "password": "", "world_sync": True, "story": True}
STORY_PORT = 7778  # TCP: the host's launcher hands its story save to joining players.


class FetchError(Exception):
    pass


def settings(state):
    saved = state.get("together") or {}
    return {k: saved.get(k, d) for k, d in DEFAULTS.items()}


def installed(base):
    """{'version', 'dll', 'server', 'presets'} of the downloaded copy, or None."""
    info = Path(base) / "installed.json"
    try:
        data = json.loads(info.read_text())
    except (OSError, ValueError):
        return None
    if not (Path(base) / data["dll"]).is_file():
        return None
    return data


def _get(url, accept=None):
    headers = {"User-Agent": "gta-vi-launcher"}
    if accept:
        headers["Accept"] = accept
    try:
        return net.get(url, headers, timeout=120)
    except (net.HTTPStatus, OSError) as e:
        raise FetchError(f"Could not download {url.rsplit('/', 1)[-1]}: {e}") from e


def _asset(assets, ending):
    for a in assets:
        if a["name"].endswith(ending):
            data = _get(a["browser_download_url"])
            want = (a.get("digest") or "").removeprefix("sha256:")
            if not want:
                raise FetchError(f"GitHub lists no checksum for {a['name']}; not used.")
            if hashlib.sha256(data).hexdigest() != want:
                raise FetchError(f"{a['name']} did not match its checksum; not used.")
            return a["name"], data
    raise FetchError(f"The latest ReVIved-MP release has no file ending in {ending}.")


def latest_version():
    rel = json.loads(_get(f"https://api.github.com/repos/{REPO}/releases/latest", "application/vnd.github+json"))
    return rel["tag_name"], rel


def fetch(base, say=lambda text: None):
    """Downloads the latest release into base\\<tag>. Returns installed()."""
    base = Path(base)
    say("Checking ReVIved-MP's latest release…")
    tag, rel = latest_version()
    have = installed(base)
    if have and have["version"] == tag:
        return have
    dest = base / tag
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    say(f"Downloading ReVIved-MP {tag} (about 16 MB)…")
    _, data = _asset(rel["assets"], "-Multiplayer-Windows.zip")
    dll = presets = server = None
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for m in z.infolist():
            parts = Path(m.filename).parts
            if m.is_dir() or len(parts) < 2 or ".." in parts:
                continue
            rel_path = Path(*parts[1:])
            keep = (rel_path.parts[0] == "mods" and rel_path.suffix.lower() == ".dll"
                    or rel_path.as_posix() == "presets/locations.tsv"
                    or WINDOWS and rel_path.parts[0] == "server")
            if not keep:
                continue
            out = dest / rel_path
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(m))
            if rel_path.parts[0] == "mods":
                dll = out
            elif rel_path.name == "locations.tsv":
                presets = out
            elif rel_path.name == "revived-server.exe":
                server = out
    if not WINDOWS:
        say("Downloading the ReVIved-MP server for Linux…")
        _, data = _asset(rel["assets"], "-server-linux-x86_64.tar.gz")
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            for m in t.getmembers():
                parts = Path(m.name).parts
                if not m.isfile() or len(parts) < 2 or ".." in parts:
                    continue
                out = dest / "server" / Path(*parts[1:])
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(t.extractfile(m).read())
                if out.name in ("revived-server", "revived-supervisor"):
                    out.chmod(0o755)
                if out.name == "revived-server":
                    server = out
    if not dll:
        raise FetchError("The release zip had no client DLL in mods\\.")
    data = {"version": tag, "dll": str(dll.relative_to(base)),
            "server": str(server.relative_to(base)) if server else "",
            "presets": str(presets.relative_to(base)) if presets else ""}
    (base / "installed.json").write_text(json.dumps(data, indent=1))
    for old in base.iterdir():  # Older downloads.
        if old.is_dir() and old != dest:
            shutil.rmtree(old, ignore_errors=True)
    return data


def place_client(base, mods_dir, on):
    """Puts the client DLL into the game's mods folder for a together session
    and takes it out again otherwise (and any older ReVIved DLL we placed)."""
    mods_dir = Path(mods_dir)
    have = installed(base)
    ours = Path(base) / have["dll"] if have else None
    for old in mods_dir.glob("revived-*.dll"):
        if not (on and ours and old.name == ours.name):
            old.unlink()
    if on and ours:
        target = mods_dir / ours.name
        if not target.exists() or target.stat().st_size != ours.stat().st_size:
            mods_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ours, target)


def game_path(path):
    """A path as the game (under Wine on Linux) sees it."""
    if WINDOWS:
        return str(path)
    return "Z:" + str(path).replace("/", "\\")


def client_env(state, base, mods_dir):
    s = settings(state)
    have = installed(base)
    host = "127.0.0.1" if s["mode"] == "host" else s["host"].strip()
    env = {
        "REVIVED_ENABLED": "1", "REVIVED_PUPPETS": "1", "REVIVED_DEDICATED": "1",
        "REVIVED_OVERLAY": "0", "REVIVED_GAME_THREAD": "0",
        "REVIVED_AMBIENT": "1", "REVIVED_AMBIENT_PEDS": "1",
        "REVIVED_SERVER": host if ":" in host else f"{host}:{PORT}",
        "REVIVED_NAME": s["name"].strip(),
        "REVIVED_PASSWORD": s["password"],
        "REVIVED_LOG": game_path(Path(mods_dir) / "revived-lan-client.log"),
        "REVIVED_CLIENT_STATUS": game_path(Path(mods_dir) / "revived-lan-status.json"),
    }
    if have and have.get("presets"):
        env["REVIVED_PRESETS"] = game_path(Path(base) / have["presets"])
    return env


def problem(state, base):
    """Why a together session can't start yet, or ''."""
    s = settings(state)
    if s["mode"] in ("off", "menyoo"):
        return ""
    if not installed(base):
        return "ReVIved-MP isn't downloaded yet."
    if not s["name"].strip():
        return "Pick a player name in Play together."
    if s["mode"] == "join" and not s["host"].strip():
        return "Enter the host's address in Play together."
    if s["mode"] == "host" and not (installed(base) or {}).get("server"):
        return "The ReVIved-MP server is missing; press Update in Play together."
    return ""


def stop_stray_servers(base):
    """Ends ReVIved-MP servers this launcher started earlier and lost track of
    (the launcher restarted, say after an update): they hold port 7777."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/F", "/IM", "revived-server.exe"], capture_output=True,
                           timeout=10, creationflags=NO_WINDOW)
        else:
            ours = str(Path(base).resolve())
            out = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True, timeout=5).stdout
            for line in out.splitlines():
                pid, _, args = line.strip().partition(" ")
                if args.startswith(ours) and "/revived-server" in args.split(" ")[0]:
                    os.kill(int(pid), 15)
        time.sleep(0.5)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


# ---- story progress: joining players start from the host's save
def _key(password):
    return hashlib.sha256(("gta-vi-story:" + password).encode()).hexdigest()


class StoryShare:
    """While hosting, serves the host's current save (zipped on each request,
    so it is the newest) on TCP 7778 to players who know the session password."""

    def __init__(self, data_dir, password, name):
        import http.server
        import threading

        import saves
        key, data_dir = _key(password), Path(data_dir)

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                from urllib.parse import parse_qs, urlparse
                url = urlparse(self.path)
                if parse_qs(url.query).get("key", [""])[0] != key:
                    self.send_error(403)
                    return
                user = saves.user_dir(data_dir)
                if url.path == "/info":
                    body = json.dumps({"host": name, "story": saves.describe(user) if user.is_dir() else "",
                                       "has_save": user.is_dir()}).encode()
                    kind = "application/json"
                elif url.path == "/save.zip" and user.is_dir():
                    buf = io.BytesIO()
                    saves.export_zip(data_dir, buf)
                    body, kind = buf.getvalue(), "application/zip"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = http.server.ThreadingHTTPServer(("0.0.0.0", STORY_PORT), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _story_url(state, path):
    s = settings(state)
    host = s["host"].strip()
    if host.count(":") == 1:
        host = host.split(":")[0]
    return f"http://{host}:{STORY_PORT}{path}?key={_key(s['password'])}"


def host_story(state):
    """{'host', 'story', 'has_save'} from the host's launcher, or None."""
    import urllib.request
    try:
        with urllib.request.urlopen(_story_url(state, "/info"), timeout=4) as r:
            return json.loads(r.read(64 * 1024))
    except (OSError, ValueError):
        return None


def fetch_host_save(state, into):
    """Downloads the host's save and unpacks it; returns its 0009000000000001."""
    import urllib.request

    import saves
    with urllib.request.urlopen(_story_url(state, "/save.zip"), timeout=30) as r:
        data = r.read(64 * 2**20)
    tmp = Path(into).with_suffix(".zip")
    tmp.write_bytes(data)
    try:
        return saves.unpack_zip(tmp, into)
    finally:
        tmp.unlink(missing_ok=True)


def start_server(state, base):
    """Starts the host's server (UDP 7777 on every address of this PC)."""
    stop_stray_servers(base)
    s = settings(state)
    have = installed(base)
    exe = Path(base) / have["server"]
    password = s["password"].replace('"', "").replace("\\", "")
    config = exe.parent / "revived-server.toml"
    config.write_text(f'port = {PORT}\nbind = "0.0.0.0"\npassword = "{password}"\nmax_players = 16\n'
                      f'motd = "{s["name"].strip() or "GTA VI"}\'s session"\n'
                      f'ambient = {"true" if s["world_sync"] else "false"}\n')
    logs = Path(base) / "server-logs"
    logs.mkdir(exist_ok=True)
    for old in sorted(logs.glob("server-*.log"))[:-10]:
        old.unlink()
    log = open(logs / time.strftime("server-%Y%m%d-%H%M%S.log"), "w")
    kw = {"creationflags": NO_WINDOW} if WINDOWS else {"start_new_session": True}
    return subprocess.Popen([str(exe), "--config", str(config)], cwd=str(exe.parent), stdout=log,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)


def my_addresses():
    """This PC's IPv4 addresses, VPN ones (Tailscale 100.x, Radmin 26.x,
    Hamachi 25.x, ZeroTier) first, for telling a friend where to join."""
    found = set()
    try:
        if WINDOWS:
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "(Get-NetIPAddress -AddressFamily IPv4).IPAddress"],
                                 capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout
            found.update(out.split())
        else:
            out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True, timeout=5).stdout
            found.update(line.split()[3].split("/")[0] for line in out.splitlines() if len(line.split()) > 3)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("10.255.255.255", 1))
            found.add(sk.getsockname()[0])
    except OSError:
        pass
    found = {a for a in found if not a.startswith(("127.", "169.254.", "172.17."))}

    def rank(a):
        first, second = (int(x) for x in a.split(".")[:2])
        vpn = first in (25, 26) or first == 100 and 64 <= second <= 127
        return (not vpn, a)
    return sorted(found, key=rank)


def open_window(app, base):
    s = settings(app.state)
    win, body = ui.dialog(app.root, "Play together")
    ttk.Label(body, text="Play together", style="Title.TLabel").pack(anchor="w")
    ttk.Label(body, style="Small.TLabel", wraplength=560, justify="left", text=(
        "ReVIved-MP puts you and your friends in one world. Each of you loads your own story save "
        "past the prologue (the prologue's scripted scenes don't work with it); missions stay your "
        "own, but you drive, explore and fight together. Both PCs need this launcher's game, and you "
        "need to reach each other: the same home network, or a VPN you both join "
        "(Tailscale or ZeroTier work on Linux and Windows).")).pack(anchor="w", pady=(2, 12))

    mode = tk.StringVar(value=s["mode"])
    row = ttk.Frame(body)
    row.pack(anchor="w", pady=(0, 10))
    buttons = {}

    form = ttk.Frame(body)
    form.pack(fill="x")
    name = tk.StringVar(value=s["name"])
    host = tk.StringVar(value=s["host"])
    password = tk.StringVar(value=s["password"])
    sync = tk.BooleanVar(value=s["world_sync"])

    def field(label, var, r, show=None):
        ttk.Label(form, text=label).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 12))
        e = ttk.Entry(form, textvariable=var, width=28, show=show or "")
        e.grid(row=r, column=1, sticky="w", pady=4)
        return e

    field("Your player name", name, 0)
    host_label = ttk.Label(form, text="Host's address")
    host_entry = ttk.Entry(form, textvariable=host, width=28)
    field("Session password", password, 2, show="•")
    sync_box = ttk.Checkbutton(form, text="Share traffic and pedestrians (world sync)", variable=sync)
    story = tk.BooleanVar(value=s["story"])
    story_box = ttk.Checkbutton(form, variable=story)
    note = tk.StringVar()
    ttk.Label(body, textvariable=note, style="Small.TLabel", wraplength=560, justify="left").pack(anchor="w", pady=(10, 0))

    def paint():
        m = mode.get()
        for k, b in buttons.items():
            b.configure(style="SegOn.TButton" if k == m else "Seg.TButton")
        for w in form.winfo_children():
            w.grid_remove() if m in ("off", "menyoo") else w.grid()
        if m != "join":
            host_label.grid_remove()
            host_entry.grid_remove()
        if m != "host":
            sync_box.grid_remove()
        story_box.configure(text="Share my story progress: players who join start from my save"
                            if m == "host" else "Follow the host's story: start from the host's save")
        if m == "off":
            note.set("PLAY starts the game on your own, as before.")
        elif m == "menyoo":
            note.set("Story co-op with Menyoo DX12 (Online build): missions, objectives, story companions and "
                     "cutscenes sync, and no VPN is needed. PLAY turns Menyoo on. In the game press F7 > Online:\n"
                     "  - the host picks Host Session (the 6-letter invite code is copied; send it),\n"
                     "  - the friend picks Join by Code and pastes it.\n"
                     "Both players need the same Menyoo version. Start missions as the host; guests follow.")
        elif m == "host":
            addrs = my_addresses()
            note.set("PLAY starts your server, then the game. Your friend picks Join and enters "
                     + (f"your address: {', '.join(addrs[:3])}" if addrs else "your PC's address")
                     + ". The server listens on UDP port 7777; if your friend can't connect, "
                       "allow it in your firewall.")
        else:
            note.set("Start the game once the host is in. With Follow the host's story, PLAY loads the "
                     "host's latest save first (yours is backed up), so you're both at the same mission: "
                     "one plays it, the other rides along (F8 > Players: F6 takes a seat in their car).")

    for key, label in (("off", "Off"), ("menyoo", "Story co-op (Menyoo)"), ("join", "Shared world: Join"),
                       ("host", "Shared world: Host")):
        b = ttk.Button(row, text=label, command=lambda k=key: (mode.set(k), paint()))
        b.pack(side="left", padx=(0, 2))
        buttons[key] = b
    host_label.grid(row=1, column=0, sticky="w", pady=4, padx=(0, 12))
    host_entry.grid(row=1, column=1, sticky="w", pady=4)
    sync_box.grid(row=3, column=0, columnspan=2, sticky="w", pady=4)
    story_box.grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
    paint()

    have = installed(base)
    status = tk.StringVar(value=f"ReVIved-MP {have['version']} is downloaded." if have
                          else "ReVIved-MP is downloaded from GitHub when you save.")
    ttk.Label(body, textvariable=status, style="Small.TLabel").pack(anchor="w", pady=(10, 0))

    def download(then=None):
        def work():
            try:
                fetch(base, lambda t: app.root.after(0, lambda: status.set(t)))
                got = installed(base)
                app.root.after(0, lambda: status.set(f"ReVIved-MP {got['version']} is ready."))
                if then:
                    app.root.after(0, then)
            except (FetchError, OSError, ValueError, KeyError, zipfile.BadZipFile, tarfile.TarError) as e:
                app.root.after(0, lambda: status.set(f"Download failed: {e}"))
        import threading
        threading.Thread(target=work, daemon=True).start()

    def save():
        m = mode.get()
        if m in ("join", "host") and not name.get().strip():
            messagebox.showinfo("Play together", "Pick a player name (each player needs a different one).", parent=win)
            return
        if m == "join" and not host.get().strip():
            messagebox.showinfo("Play together", "Enter the host's address.", parent=win)
            return
        app.state["together"] = {"mode": m, "name": name.get().strip(), "host": host.get().strip(),
                                 "password": password.get(), "world_sync": sync.get(), "story": story.get()}
        app.remember()
        app.paint_together()
        app.share_story()

        def close():
            if win.winfo_exists():
                win.destroy()
        if m in ("join", "host") and not installed(base):
            download(close)
        else:
            close()

    bar = ttk.Frame(body)
    bar.pack(fill="x", pady=(14, 0))
    ttk.Button(bar, text="Save", style="Accent.TButton", command=save).pack(side="right")
    ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right", padx=8)
    ttk.Button(bar, text="Update ReVIved-MP", command=download).pack(side="left")
    return win
