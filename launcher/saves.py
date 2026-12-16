"""Story saves: see which mission each is at, start from another save (to skip
the prologue, or from a friend's progress), share yours, and keep backups.

The game keeps its saves in <data>\\7952987A\\saves\\0009000000000001\\
<config>\\<container>\\v<N>\\ (the same layout ReVIved-MP and larp use). A
"save" here is that whole 0009000000000001 folder. Story containers are
SARC00NN (the autosave among them); each newest v<N>\\0 blob starts "ASAV"
with the slot's title (the mission) as UTF-16 at byte 40."""

import re
import shutil
import time
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox


TITLE_ID = "7952987A"
USER = "0009000000000001"


def user_dir(data_dir):
    return Path(data_dir) / TITLE_ID / "saves" / USER


def backups_dir(data_dir):
    return Path(data_dir).parent / "save-backups"


def _newest_version(container):
    best = None
    for v in container.iterdir():
        m = re.fullmatch(r"v(\d+)", v.name)
        if m and v.is_dir() and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), v)
    return best[1] if best else None


def slots(user):
    """The story saves in a 0009000000000001 folder, newest first:
    [{'title', 'autosave', 'when'}]."""
    out = []
    user = Path(user)
    if not user.is_dir():
        return out
    for container in user.glob("*/SARC*"):
        v = _newest_version(container)
        blob = v / "0" if v else None
        if not blob or not blob.is_file():
            continue
        head = blob.open("rb").read(512)
        title = ""
        if head[:4] == b"ASAV":
            title = head[40:].decode("utf-16-le", "replace").split("\0")[0].strip()
        auto = title.startswith("(Autosave)")
        title = title.removeprefix("(Autosave)").strip() or container.name.split("~")[0]
        out.append({"title": title, "autosave": auto, "when": blob.stat().st_mtime})
    out.sort(key=lambda s: -s["when"])
    return out


def describe(user):
    s = slots(user)
    if not s:
        return "no story saves"
    newest = s[0]
    when = time.strftime("%b %d %H:%M", time.localtime(newest["when"]))
    return f"{newest['title']}{' (autosave)' if newest['autosave'] else ''}, {when}"


def find_user(path):
    """The 0009000000000001 folder in a picked folder (it, inside it, or up to
    three levels down), or None."""
    path = Path(path)
    if path.name == USER and path.is_dir():
        return path
    for depth in ("", "*/", "*/*/", "*/*/*/"):
        for p in path.glob(depth + USER):
            if p.is_dir():
                return p
    return None


def unpack_zip(zip_path, into):
    """Unpacks a shared save zip into `into`; returns its 0009000000000001."""
    into = Path(into)
    if into.exists():
        shutil.rmtree(into)
    into.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        for m in z.infolist():
            parts = Path(m.filename).parts
            if ".." in parts or Path(m.filename).is_absolute() or m.filename.startswith(("/", "\\")):
                continue
            if m.file_size > 64 * 2**20:
                raise ValueError("That zip has a file too large for a save.")
            z.extract(m, into)
    found = find_user(into)
    if not found:
        raise ValueError(f"That zip has no {USER} save folder in it.")
    return found


def backup(data_dir):
    """Copies the current save to save-backups\\<time>; returns that folder or None."""
    user = user_dir(data_dir)
    if not user.is_dir():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder, n = backups_dir(data_dir) / stamp, 1
    while folder.exists():
        n += 1
        folder = backups_dir(data_dir) / f"{stamp}-{n}"
    dest = folder / USER
    shutil.copytree(user, dest)
    old = sorted(p for p in backups_dir(data_dir).iterdir() if p.is_dir())
    for p in old[:-20]:  # The 20 newest.
        shutil.rmtree(p, ignore_errors=True)
    return dest.parent


def load(source_user, data_dir):
    """Makes `source_user` the game's save, after a backup. The player's own
    game settings (SettingsProfileSettings: controls, audio, display) stay."""
    source_user = Path(source_user)
    user = user_dir(data_dir)
    kept = backup(data_dir)
    own_settings = list(user.glob("*/SettingsProfileSettings*")) if user.is_dir() else []
    stash = None
    if own_settings:
        stash = Path(data_dir).parent / ".settings-keep"
        shutil.rmtree(stash, ignore_errors=True)
        for p in own_settings:
            shutil.copytree(p, stash / p.parent.name / p.name)
    if user.exists():
        shutil.rmtree(user)
    shutil.copytree(source_user, user)
    if stash:
        for p in stash.glob("*/*"):
            target = user / p.parent.name / p.name
            for other in target.parent.glob("SettingsProfileSettings*"):
                shutil.rmtree(other)
            shutil.copytree(p, target)
        shutil.rmtree(stash, ignore_errors=True)
    return kept


def export_zip(data_dir, out):
    """Zips the current save so that Load a save (here or in ReVIved-MP) finds it."""
    user = user_dir(data_dir)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(user.rglob("*")):
            if p.is_file():
                z.write(p, Path(USER) / p.relative_to(user))
    return out


class Actions:
    """The launcher's More-menu items for saves."""

    def __init__(self, app, data_dir, starter, downloads, game_running):
        self.app, self.data_dir = app, Path(data_dir)
        self.starter, self.downloads, self.game_running = starter, downloads, game_running

    def _busy(self, title):
        if self.game_running():
            messagebox.showinfo(title, "Close the game first.")
            return True
        return False

    def _loaded(self, what, kept):
        note = f"\n\nYour previous save was backed up to:\n{kept}" if kept else ""
        messagebox.showinfo("Saves", f"The game now starts from {what}. In the game, pick Continue "
                            f"(or Load Game).{note}")
        self.app.status.set(f"Save loaded: {what}.")

    def current(self):
        user = user_dir(self.data_dir)
        return describe(user) if user.is_dir() else "no save yet"

    def skip_prologue(self):
        title = "Skip the prologue"
        if self._busy(title):
            return
        src = find_user(self.starter) if self.starter and Path(self.starter).exists() else None
        if not src:
            messagebox.showinfo(title, "There is no starter save yet.\n\nLoad a save from a friend who "
                                "is past the prologue instead (they use More > Share my save).")
            return
        what = describe(src)
        if not messagebox.askyesno(title, f"Start from the starter save ({what}), past the prologue?\n\n"
                                   f"Your current save ({self.current()}) is backed up first."):
            return
        try:
            kept = load(src, self.data_dir)
        except OSError as e:
            messagebox.showerror(title, f"Could not copy the save: {e}")
            return
        self._loaded(f"the starter save ({what})", kept)

    def load_other(self):
        title = "Load a save"
        if self._busy(title):
            return
        path = filedialog.askopenfilename(title="Pick a save zip (Cancel to pick a folder instead)",
                                          filetypes=[("Save zip", "*.zip"), ("All files", "*")])
        if not path:
            path = filedialog.askdirectory(title=f"Pick the folder with the {USER} save")
        if not path:
            return
        tmp = self.data_dir.parent / ".save-import"
        try:
            if path.lower().endswith(".zip"):
                src = unpack_zip(path, tmp)
            else:
                src = find_user(path)
                if not src:
                    raise ValueError(f"No {USER} save folder in {path}.")
            what = describe(src)
            if not messagebox.askyesno(title, f"Start from this save ({what})?\n\n"
                                       f"Your current save ({self.current()}) is backed up first."):
                return
            kept = load(src, self.data_dir)
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            messagebox.showerror(title, str(e))
            return
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self._loaded(f"that save ({what})", kept)

    def share(self):
        user = user_dir(self.data_dir)
        if not user.is_dir():
            messagebox.showinfo("Share my save", "There is no save yet.")
            return
        Path(self.downloads).mkdir(parents=True, exist_ok=True)
        out = Path(self.downloads) / f"GTA-VI-save-{time.strftime('%Y%m%d-%H%M')}.zip"
        try:
            export_zip(self.data_dir, out)
        except OSError as e:
            messagebox.showerror("Share my save", str(e))
            return
        messagebox.showinfo("Share my save", f"Your save ({self.current()}) is in:\n{out}\n\n"
                            "Send it to a friend: they use More > Load a save and pick it.")

    def restore(self):
        title = "Go back to a backup"
        if self._busy(title):
            return
        root = backups_dir(self.data_dir)
        path = filedialog.askdirectory(title="Pick a backup (a date folder) to go back to",
                                       initialdir=str(root) if root.exists() else None)
        if not path:
            return
        src = find_user(path)
        if not src:
            messagebox.showerror(title, f"No {USER} save in that folder.")
            return
        try:
            kept = load(src, self.data_dir)
        except OSError as e:
            messagebox.showerror(title, str(e))
            return
        self._loaded(f"the backup ({describe(src)})", kept)
