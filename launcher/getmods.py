"""Finding and downloading mods for the GTA VI launcher.

Mods for the PC ports are published as GitHub projects. This module searches
GitHub, reads a project's latest release and downloads one of its files.
Nothing here is vetted: every install shows what it is and asks first.
"""

import json
import re
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from pathlib import Path
from tkinter import messagebox, ttk

import net
import ui

API = "https://api.github.com"
UA = "gta-launcher-mod-browser"
MOD_EXTS = (".zip", ".asi", ".dll")
MAX_DOWNLOAD = 300 * 1024 * 1024
# Release files that are rarely the mod itself.
UNLIKELY = re.compile(r"source|src|sdk|pdb|symbols|debug|linux|\.tar|setup|installer", re.I)
# Builds made for larp or VODKA, ahead of other ports' builds.
PREFERRED = re.compile(r"larp|vodka", re.I)
DEFAULT_QUERY = "GTA VI mod larp OR vodka"


class GitHubError(Exception):
    pass


def gh_get(path_or_url, params=None):
    url = path_or_url if path_or_url.startswith("https://") else API + path_or_url
    if params:
        url += "?" + urllib.parse.urlencode(params)
    try:
        return json.loads(net.get(url, {"User-Agent": UA, "Accept": "application/vnd.github+json"}, timeout=20))
    except net.HTTPStatus as e:
        if e.code == 403:
            raise GitHubError("GitHub's limit for searches was reached. Wait a minute and try again.") from e
        if e.code == 404:
            raise GitHubError("Not found on GitHub.") from e
        raise GitHubError(f"GitHub answered {e.code}.") from e
    except (OSError, ValueError) as e:
        raise GitHubError(f"Could not reach GitHub: {e}") from e


def search(query):
    data = gh_get("/search/repositories", {"q": query, "sort": "updated", "order": "desc", "per_page": 50})
    return [{
        "repo": r["full_name"],
        "stars": r["stargazers_count"],
        "updated": r["pushed_at"][:10],
        "created": r["created_at"][:10],
        "about": (r.get("description") or "").strip(),
        "url": r["html_url"],
    } for r in data.get("items", [])]


def parse_repo(text):
    """`owner/name` from a GitHub link or from `owner/name` itself."""
    text = text.strip()
    m = re.match(r"^(?:https?://)?(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)", text)
    if not m:
        m = re.match(r"^([\w.-]+)/([\w.-]+)$", text)
    if not m:
        return None
    name = m.group(2)
    return f"{m.group(1)}/{name[:-4] if name.endswith('.git') else name}"


def latest_release(repo):
    """The newest release that has a mod file. None when there is none."""
    releases = gh_get(f"/repos/{repo}/releases", {"per_page": 10})
    history = [{"tag": r.get("tag_name") or "", "date": (r.get("published_at") or "")[:10],
                "notes": (r.get("body") or "").strip()} for r in releases if not r.get("draft")]
    for rel in releases:
        if rel.get("draft"):
            continue
        assets = [{
            "name": a["name"],
            "size": a["size"],
            "url": a["browser_download_url"],
            "downloads": a.get("download_count", 0),
        } for a in rel.get("assets", []) if a["name"].lower().endswith(MOD_EXTS)]
        if assets:
            assets.sort(key=lambda a: (bool(UNLIKELY.search(a["name"])), not PREFERRED.search(a["name"]),
                                       -a["downloads"]))
            return {
                "tag": rel.get("tag_name") or "",
                "date": (rel.get("published_at") or "")[:10],
                "prerelease": rel.get("prerelease", False),
                "assets": assets,
                "notes": (rel.get("body") or "").strip(),
                "history": history,  # newest first, for update logs
            }
    return None


def repo_info(repo):
    r = gh_get(f"/repos/{repo}")
    return {"repo": r["full_name"], "stars": r["stargazers_count"], "created": r["created_at"][:10],
            "updated": r["pushed_at"][:10], "about": (r.get("description") or "").strip(), "url": r["html_url"]}


def download(url, dest, progress=None):
    if not url.startswith("https://github.com/"):
        raise GitHubError("Only downloads from github.com are allowed.")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    done = 0
    try:
        r = urllib.request.urlopen(req, timeout=60)
    except (urllib.error.URLError, OSError) as e:
        if not (net.WINDOWS and net._cert_problem(e)):
            raise GitHubError(f"Could not download: {getattr(e, 'reason', e)}") from e
        try:
            data = net.get(url, {"User-Agent": UA}, timeout=120, limit=MAX_DOWNLOAD)
        except (net.HTTPStatus, OSError) as e2:
            raise GitHubError(f"Could not download: {e2}") from e2
        Path(dest).write_bytes(data)
        if progress:
            progress(len(data), len(data))
        return
    with r, open(dest, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        if total > MAX_DOWNLOAD:
            raise GitHubError("The file is larger than 300 MB, which is not a normal mod.")
        while chunk := r.read(1 << 16):
            done += len(chunk)
            if done > MAX_DOWNLOAD:
                raise GitHubError("The file is larger than 300 MB, which is not a normal mod.")
            out.write(chunk)
            if progress:
                progress(done, total)


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def looks_like_mod(path):
    """A .asi/.dll, or a zip that holds one."""
    suffix = path.suffix.lower()
    if suffix in (".asi", ".dll"):
        return True
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                return any(n.lower().endswith((".asi", ".dll")) for n in z.namelist())
        except (zipfile.BadZipFile, OSError):
            return False
    return False


PORTWATCH = "https://portwatch-vi.xyz/data/mods.json"
NOT_LAUNCHERS = "All mods"
PORTWATCH_PAGE = "https://portwatch-vi.xyz/mods/"
# The builds PortWatch testers report on that are the ones installed here.
PORT_BUILDS = {"VODKA": ("vodka",), "larp": ("cnf",)}


def portwatch_catalogue():
    try:
        data = json.loads(net.get(PORTWATCH, {"User-Agent": UA}, timeout=20))
    except (net.HTTPStatus, OSError, ValueError) as e:
        raise GitHubError(f"Could not read the PortWatch catalogue: {e}") from e
    items = []
    for m in data.get("mods", []):
        repo = m.get("repo") or ""
        if not re.match(r"^[\w.-]+/[\w.-]+$", repo):
            continue  # Only GitHub projects can be installed from here.
        gh = m.get("gh") or {}
        items.append({
            "id": m.get("id", ""),
            "name": m.get("name") or repo,
            "repo": repo,
            "category": m.get("category", ""),
            "likes": m.get("likes", 0),
            "works": {w["build"]: (w.get("yes", 0), w.get("n", 0)) for w in m.get("works", [])},
            "stars": gh.get("stars", 0),
            "updated": (gh.get("pushedAt") or "")[:10],
            "created": (gh.get("createdAt") or m.get("createdAt") or "")[:10],
            "about": (gh.get("description") or gh.get("lead") or "").strip(),
            "has_release": bool(gh.get("release")),
            "stale": m.get("stale", False),
            "url": f"https://github.com/{repo}",
        })
    return items


def portwatch_id(text):
    """The mod id from a PortWatch link (portwatch-vi.xyz/mods/#menyoo-dx12)."""
    m = re.match(r"^(?:https?://)?(?:www\.)?portwatch-vi\.xyz/mods/?#([\w.-]+)", text.strip())
    return m.group(1) if m else None


# ---- install recipes: mods whose release is not laid out for `mods`.
def _menyoo(paths, stage):
    """the trainer and Menyoo Online co-op together, in the mods folder
    (only the main Menyoo-DX12 zip is needed). It opens with F3, because F7
    and F9 already toggle first person and the performance panel; co-op is
    under Main Menu > Online."""
    zips = [p for p in paths if p.suffix.lower() == ".zip"]
    # The main zip carries every build; the Menyoo-Online zip is for Windows
    # desktop tools and is not needed.
    zips.sort(key=lambda p: "online" in p.name.lower())
    if not zips or "online" in zips[0].name.lower():
        raise GitHubError("Menyoo needs its main Menyoo-DX12-...-Windows-x64.zip (tick that file).")
    with zipfile.ZipFile(zips[0]) as z:
        names = z.namelist()
        # bins/both: trainer + online co-op, built for a mods folder.
        build = "bins/both/MenyooDX12.dll"
        root = next((n[: -len(build)] for n in names if n.endswith("/" + build)), None)
        mode = "both"
        if root is None:
            build, mode = "bins/trainer/dxgi.dll", "trainer"
            root = next((n[: -len(build)] for n in names if n.endswith("/" + build)), None)
        if root is None:
            raise GitHubError("This Menyoo zip has no bins/both or bins/trainer build; its layout changed.")
        for n in names:
            if n.endswith("/") or not n.startswith(root):
                continue
            rel = n[len(root):]
            if rel == build:
                target = stage / "MenyooDX12.dll"
            elif rel.startswith("menyooStuff/"):
                target = stage / rel
            else:
                continue
            if ".." in Path(rel).parts:
                raise GitHubError(f"unsafe path in archive: {n}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(target, "wb") as out:
                out.write(src.read())
    stuff = stage / "menyooStuff"
    stuff.mkdir(parents=True, exist_ok=True)
    (stuff / "install_mode.txt").write_text(mode + "\n", encoding="ascii")
    ini = stuff / "menyooConfig.ini"
    if ini.exists():
        text = ini.read_text(encoding="utf-8", errors="replace")
        text = re.sub(r"(?m)^open_key\s*=.*$", "open_key = 114", text)
        text = re.sub(r"(?m)^detached_cam_hotkey\s*=.*$", "detached_cam_hotkey = NONE", text)
        ini.write_text(text, encoding="utf-8")
    if mode == "both":
        return "Press F3 in the game to open Menyoo. Co-op: Main Menu > Online (Co-Op)."
    return "Press F3 in the game to open Menyoo."


RECIPES = {"joeplenty/menyoo-dx12": _menyoo}


class GetModsWindow:
    """Search GitHub and install a project's latest release."""

    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root, bg=ui.BG)
        self.win.title("Get mods")
        ui.fit_size(self.win, 880, 620)
        self.results = {}
        self.catalogue = None
        self.github = False  # False: PortWatch catalogue. True: all of GitHub.

        page = ttk.Frame(self.win, padding=(22, 18, 22, 16))
        page.pack(fill="both", expand=True)
        head = ttk.Frame(page)
        head.pack(fill="x")
        ttk.Label(head, text="Get mods", style="Title.TLabel").pack(side="left")
        self.where = ttk.Button(head, text="Search all of GitHub instead", style="Link.TButton",
                                command=self.switch_source)
        self.where.pack(side="right")
        self.subtitle = tk.StringVar()
        ttk.Label(page, textvariable=self.subtitle, style="Muted.TLabel").pack(anchor="w", pady=(2, 14))

        row = ttk.Frame(page)
        row.pack(fill="x")
        self.query = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.query, font=ui.font(12))
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda e: self.on_enter())
        entry.bind("<KeyRelease>", lambda e: None if self.github else self.show())
        entry.focus_set()
        self.category = tk.StringVar(value=NOT_LAUNCHERS)
        self.cat_box = ttk.Combobox(row, textvariable=self.category, values=(NOT_LAUNCHERS,), width=14,
                                    state="readonly")
        self.cat_box.pack(side="left", padx=(10, 0))
        self.category.trace_add("write", lambda *a: self.show())
        ttk.Label(page, text="Type to search, or paste a PortWatch or GitHub link and press Enter.",
                  style="Small.TLabel").pack(anchor="w", pady=(4, 10))

        box, self.tree = ui.scrolled_tree(page, columns=("likes", "works", "about"), show="tree headings",
                                          selectmode="browse")
        box.pack(fill="both", expand=True)
        self.tree.heading("#0", text="  Mod", anchor="w")
        self.tree.heading("likes", text="Likes")
        self.tree.heading("works", text=f"On {app.engine.get()}")
        self.tree.heading("about", text="What it does", anchor="w")
        self.tree.column("#0", width=210, stretch=False)
        self.tree.column("likes", width=60, anchor="center", stretch=False)
        self.tree.column("works", width=90, anchor="center", stretch=False)
        self.tree.column("about", width=440)
        self.tree.tag_configure("bad", foreground=ui.BAD)
        self.tree.bind("<Double-1>", lambda e: self.install_selected())
        self.tree.bind("<Return>", lambda e: self.install_selected())

        bottom = ttk.Frame(page)
        bottom.pack(fill="x", pady=(14, 0))
        ttk.Button(bottom, text="Install", style="Accent.TButton", command=self.install_selected).pack(side="right")
        ttk.Button(bottom, text="View page", command=self.open_selected).pack(side="right", padx=8)
        self.status = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.status, style="Small.TLabel", wraplength=480).pack(side="left")
        ttk.Label(page, style="Warn.TLabel", wraplength=820, text=(
            "Nobody checks these mods for safety, and a mod can read your files. "
            "Stick to ones with lots of likes that work on your version.")).pack(anchor="w", pady=(12, 0))
        self.paint_source()
        self.run_search()

    # ---- helpers
    def background(self, work, done, busy):
        """Runs `work` off the UI thread, then `done(result)` or an error box."""
        self.status.set(busy)

        def run():
            try:
                result = work()
            except Exception as e:  # noqa: BLE001 - shown to the user
                self.win.after(0, lambda: (self.status.set(""), messagebox.showerror("Get mods", str(e), parent=self.win)))
                return
            self.win.after(0, lambda: done(result))
        threading.Thread(target=run, daemon=True).start()

    def paint_source(self):
        if self.github:
            self.subtitle.set("Every GitHub project that mentions GTA VI mods. Not tested by anyone.")
            self.where.configure(text="Back to the PortWatch catalogue")
            self.cat_box.pack_forget()
        else:
            self.subtitle.set("From the PortWatch catalogue, with testers' likes and which versions they work on.")
            self.where.configure(text="Search all of GitHub instead")
            self.cat_box.pack(side="left", padx=(10, 0))

    def switch_source(self):
        self.github = not self.github
        self.results = {}
        self.paint_source()
        self.show()
        self.run_search()

    def on_enter(self):
        text = self.query.get().strip()
        if portwatch_id(text) or "github.com/" in text:
            self.install_link(text)
        elif self.github:
            self.run_search()

    def run_search(self):
        if not self.github:
            if self.catalogue is not None:
                self.results = {i["repo"]: i for i in self.catalogue}
                self.show()
                return

            def done(items):
                self.catalogue = items
                self.cat_box.configure(values=[NOT_LAUNCHERS]
                                       + sorted({i["category"].capitalize() for i in items if i["category"]}))
                self.results = {i["repo"]: i for i in items}
                self.show()
            self.background(portwatch_catalogue, done, "Loading…")
            return
        q = self.query.get().strip() or DEFAULT_QUERY

        def done(items):
            self.results = {i["repo"]: i for i in items}
            self.show()
        self.background(lambda: search(q), done, "Searching GitHub…")

    def works_text(self, item):
        works = item.get("works")
        if works is None:
            return ""
        yes = n = 0
        for build in PORT_BUILDS.get(self.app.engine.get(), ()):
            y, t = works.get(build, (0, 0))
            yes, n = yes + y, n + t
        if not n:
            return "untested"
        return f"✔  {yes}/{n}" if yes * 2 > n else f"✘  {yes}/{n}"

    def show(self):
        self.tree.delete(*self.tree.get_children())
        items = list(self.results.values())
        if not self.github:
            q = self.query.get().strip().lower()
            if portwatch_id(q) or q.startswith(("http", "github.com")):
                q = ""
            cat = self.category.get()
            items = [i for i in items if (cat == "All" or i["category"] == cat.lower()
                                          or (cat == NOT_LAUNCHERS and i["category"] != "launchers"))
                     and (not q or q in f"{i['name']} {i['repo']} {i['about']} {i['category']}".lower())]
            items.sort(key=lambda i: (-i.get("likes", 0), -i["stars"]))
        else:
            items.sort(key=lambda i: (-i["stars"], i["repo"]))
        for i in items:
            works = self.works_text(i)
            tags = ("good",) if works.startswith("✔") else ("bad",) if works.startswith("✘") else ()
            self.tree.insert("", "end", iid=i["repo"], text="  " + (i.get("name") or i["repo"]),
                             values=(i.get("likes", f"★ {i['stars']}"), works, i["about"]), tags=tags)
        self.tree.tag_configure("good", foreground=ui.TEXT)
        self.status.set(f"{len(items)} mods" if items else "Nothing found.")

    def selected(self):
        sel = self.tree.selection()
        return sel[0] if sel else None

    def open_selected(self):
        repo = self.selected()
        if repo:
            webbrowser.open(f"https://github.com/{repo}")

    def install_selected(self):
        repo = self.selected()
        if repo:
            self.install(repo, self.results.get(repo))

    def install_link(self, text):
        pw = portwatch_id(text)
        if pw:
            def find():
                items = self.catalogue if self.catalogue is not None else portwatch_catalogue()
                return items, next((i for i in items if i["id"] == pw), None)

            def done(result):
                items, item = result
                self.catalogue = items
                if not item:
                    self.status.set("")
                    messagebox.showerror("Get mods", f"'{pw}' is not in the PortWatch catalogue.", parent=self.win)
                    return
                self.install(item["repo"], item)
            self.background(find, done, "Looking it up on PortWatch…")
            return
        repo = parse_repo(text)
        if not repo:
            messagebox.showerror("Get mods", "That is not a PortWatch or GitHub link.\nIt should look like "
                                 "https://portwatch-vi.xyz/mods/#name or https://github.com/owner/project",
                                 parent=self.win)
            return
        self.install(repo, None)

    # ---- install
    def install(self, repo, info):
        def work():
            return (info or repo_info(repo)), latest_release(repo)

        def done(result):
            meta, rel = result
            self.status.set("")
            if not rel:
                if messagebox.askyesno("Get mods", f"{repo} has no release with a .zip, .asi or .dll to download.\n\n"
                                       "Open its page to see how it is installed?", parent=self.win):
                    webbrowser.open(f"https://github.com/{repo}")
                return
            self.choose_asset(meta, rel)
        self.background(work, done, f"Reading {repo}…")

    def choose_asset(self, meta, rel):
        dlg, body = ui.dialog(self.win, "Install mod")
        try:
            age_days = (time.time() - time.mktime(time.strptime(meta["created"], "%Y-%m-%d"))) / 86400
        except (ValueError, KeyError):
            age_days = 0
        name = meta.get("name") or meta["repo"].split("/", 1)[1]
        ttk.Label(body, text=name, style="Title.TLabel").pack(anchor="w")
        facts = []
        if "likes" in meta:
            facts.append(f"♥ {meta['likes']} likes")
            facts.append(f"on {self.app.engine.get()}: {self.works_text(meta).replace('  ', ' ')}")
        facts.append(f"★ {meta['stars']}")
        facts.append(f"version {rel['tag']}" + (" (preview)" if rel["prerelease"] else ""))
        facts.append(f"by {meta['repo'].split('/')[0]}")
        ttk.Label(body, text="   ·   ".join(facts), style="Muted.TLabel").pack(anchor="w", pady=(2, 12))
        if meta["about"]:
            ttk.Label(body, text=meta["about"], wraplength=520, justify="left").pack(anchor="w")
        if meta["repo"] in RECIPES:
            ttk.Label(body, style="Small.TLabel", wraplength=520, justify="left",
                      text="Set up for you: " + " ".join((RECIPES[meta["repo"]].__doc__ or "").split())
                      ).pack(anchor="w", pady=(10, 0))

        ticks = []
        defaults = default_ticks(rel["assets"])
        if len(rel["assets"]) > 1:
            ttk.Label(body, text="Files", style="Heading.TLabel").pack(anchor="w", pady=(16, 4))
            for a, on in zip(rel["assets"], defaults):
                var = tk.BooleanVar(value=on)
                ttk.Checkbutton(body, variable=var, text=f"{a['name']}   ·   {human_size(a['size'])}").pack(anchor="w")
                ticks.append((a, var))
        else:
            ticks.append((rel["assets"][0], tk.BooleanVar(value=True)))
            ttk.Label(body, text=f"{rel['assets'][0]['name']}   ·   {human_size(rel['assets'][0]['size'])}",
                      style="Small.TLabel").pack(anchor="w", pady=(12, 0))

        risky = (meta["stars"] < 5 and meta.get("likes", 0) < 5) or age_days < 7
        ttk.Label(body, style="Bad.TLabel" if risky else "Warn.TLabel", wraplength=520, justify="left", text=(
            ("Very new or barely used. " if risky else "")
            + "Only install mods from people you trust: a mod can read your files.")).pack(anchor="w", pady=(16, 0))

        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(18, 0))

        def go():
            chosen = [a for a, var in ticks if var.get()]
            if not chosen:
                messagebox.showerror("Install mod", "Tick at least one file.", parent=dlg)
                return
            dlg.destroy()
            self.download_and_add(meta["repo"], chosen, rel["tag"])
        ttk.Button(btns, text="Install", style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(btns, text="Cancel", command=dlg.destroy).pack(side="right", padx=8)
        ttk.Button(btns, text="View page", style="Link.TButton",
                   command=lambda: webbrowser.open(f"https://github.com/{meta['repo']}")).pack(side="left")

    def download_and_add(self, repo, assets, tag=None):
        dest_dir = self.app.downloads_dir() / repo.replace("/", "_")

        def progress(text):
            self.win.after(0, lambda: self.status.set(text))

        def done(result):
            paths, note, prepared = result
            self.status.set("")
            name = repo.split("/", 1)[1]
            if self.app.add(paths, name=name, source=f"https://github.com/{repo}", prepared=prepared is not None,
                            version={"tag": tag, "assets": [a["name"] for a in assets]}):
                self.status.set(f"Installed {name}. It is ticked and loads next time you press Play. " + (note or ""))
                if note:
                    messagebox.showinfo("Installed", f"{name} is installed.\n\n{note}", parent=self.win)
        self.background(lambda: fetch(repo, assets, dest_dir, progress), done, "Downloading…")


def default_ticks(assets):
    """Which release files to tick at first. Loose .dll/.asi files usually all
    belong together (a core DLL and its plugin); zips are usually the same mod
    built for different ports, so only the best one."""
    loose = [a["name"].lower().endswith((".dll", ".asi")) for a in assets]
    if any(loose):
        return loose
    return [i == 0 for i in range(len(assets))]


# ---- downloading a release, and updating a mod that came from one.
def fetch(repo, assets, dest_dir, say=None):
    """Downloads `assets` into dest_dir (files of older versions there are
    removed) and lays them out with the repo's recipe, if it has one.
    Returns (paths or prepared folder, note, prepared folder or None)."""
    import shutil
    dest_dir.mkdir(parents=True, exist_ok=True)
    wanted = {Path(a["name"]).name for a in assets}
    for old in dest_dir.iterdir():
        if old.is_file() and old.name not in wanted:
            old.unlink()
    paths = []
    for asset in assets:
        def progress(done, total, name=asset["name"]):
            if say:
                say(f"Downloading {name}: {human_size(done)}" + (f" of {human_size(total)}" if total else ""))
        dest = dest_dir / Path(asset["name"]).name
        download(asset["url"], dest, progress)
        paths.append(dest)
    recipe = RECIPES.get(repo)
    if not recipe:
        return paths, None, None
    stage = dest_dir / "prepared"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()
    note = recipe(paths, stage)
    return stage, note, stage


def repo_of(source):
    """owner/name from a mod's GitHub page, else None."""
    return parse_repo(source) if source and "github.com/" in source else None


def _shape(name):
    """A release file's name without its version, to find the same file in a
    newer release: Menyoo-DX12-v4.3.1-Windows-x64.zip -> menyoo-dx#-v#.#.#-windows-x#.zip."""
    return re.sub(r"\d+", "#", name.lower())


def pick_assets(rel, had):
    """The files of release `rel` that match the ones installed before (names
    in `had`), else the ones the install window ticks first."""
    shapes = {_shape(n) for n in had}
    same = [a for a in rel["assets"] if a["name"] in had or _shape(a["name"]) in shapes]
    if same:
        return same
    return [a for a, on in zip(rel["assets"], default_ticks(rel["assets"])) if on]


def check_update(repo, version, dest_dir):
    """Compares a mod with its newest release. `version` is what the launcher
    recorded at install ({"tag", "assets"}), possibly empty for mods added
    before it recorded one: then the files kept in dest_dir decide.
    Returns {"tag", "date", "assets", "newer", "known"}; None without a release."""
    rel = latest_release(repo)
    if not rel:
        return None
    version = version or {}
    kept = {p.name: p.stat().st_size for p in dest_dir.iterdir() if p.is_file()} if dest_dir.is_dir() else {}
    had = version.get("assets") or list(kept)
    assets = pick_assets(rel, had)
    if version.get("tag"):
        newer, known = version["tag"] != rel["tag"], True
    elif kept:
        newer = not all(kept.get(a["name"]) == a["size"] for a in assets)
        known = True
    else:
        newer, known = True, False
    log = []
    for h in rel["history"]:  # The notes of each release newer than the installed one.
        if version.get("tag") and h["tag"] == version["tag"]:
            break
        log.append(f"# {h['tag']}  ({h['date']})\n\n{h['notes'] or '(no notes for this release)'}")
        if not version.get("tag") or len(log) >= 6:
            break
    return {"tag": rel["tag"], "date": rel["date"], "prerelease": rel["prerelease"], "assets": assets,
            "newer": newer, "known": known, "notes": "\n\n".join(log)}
