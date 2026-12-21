"""Updates the launcher (and, in the Windows package, VODKA) from the latest
release of github.com/Perwds/GTA-VI-VODKA-Windows.

The release's zip holds the package folder. An update copies its files over
the old ones and touches nothing else, so everything made on this PC stays:
mods (launcher\\library, vodka\\bin\\mods), the launcher's choices, saves,
settings, the shader cache, logs and the downloaded DLSS / FSR / DirectX files.
The zip is checked against the SHA-256 GitHub lists for it."""

import hashlib
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath

import net

REPO = "Perwds/GTA-VI-VODKA-Windows"
WINDOWS = sys.platform == "win32"
# Never written by an update, even if a release held them.
KEEP = ("launcher/launcher.json", "launcher/library/", "launcher/downloads/", "launcher/revived/",
        "launcher/last-run.log", "vodka/data/", "vodka/save-backups/", "vodka/cache/", "vodka/logs/", "vodka/bin/mods/",
        "vodka/bin/D3D12/", "vodka/bin/dlss/", "vodka/bin/fsr/", "vodka/controls.ini", "vodka/options.ini",
        "engines/")


class UpdateError(Exception):
    pass


def parse(version):
    out = []
    for part in version.strip().lstrip("vV").split("."):
        digits = "".join(c for c in part if c.isdigit())
        out.append(int(digits or 0))
    return tuple(out + [0] * (3 - len(out)))


def check(current):
    """The latest release if it is newer than `current`, else None.
    {'version', 'notes', 'url', 'size', 'sha256', 'page'}"""
    try:
        rel = json.loads(net.get(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 {"Accept": "application/vnd.github+json"}, timeout=15))
    except net.HTTPStatus as e:
        if e.code == 404:
            return None  # No release yet.
        raise UpdateError(f"GitHub answered {e.code}.") from e
    except (OSError, ValueError) as e:
        raise UpdateError(f"Could not reach GitHub: {e}") from e
    version = rel.get("tag_name", "").lstrip("vV")
    if not version or parse(version) <= parse(current):
        return None
    asset = next((a for a in rel.get("assets", []) if a["name"].lower().endswith(".zip")), None)
    if not asset:
        return None
    return {"version": version, "notes": (rel.get("body") or "").strip(), "page": rel.get("html_url", ""),
            "url": asset["browser_download_url"], "size": asset.get("size", 0),
            "sha256": (asset.get("digest") or "").removeprefix("sha256:")}


# VODKA's own files: an update of the launcher leaves them alone when the
# VODKA installed (by the Updates window) is newer than the one it carries.
VODKA_FILES = ("vodka/bin/larp.exe", "vodka/bin/shader-replace/", "vodka/bin/vodka-version.json")


def _installed_vodka_is_newer(z, package_root):
    import engineup
    member = next((n for n in z.namelist() if n.endswith("/vodka/bin/" + engineup.VERSION_FILE)), None)
    have = engineup.installed(Path(package_root) / "vodka" / "bin")
    if not have:
        return False
    try:
        packed = json.loads(z.read(member)) if member else {}
    except (KeyError, ValueError):
        packed = {}
    if not packed.get("version"):
        return True  # The update says nothing of its VODKA: keep the known one.
    return engineup.parse(have["version"]) > engineup.parse(packed["version"])


def _kept(rel):
    return any(rel == k or (k.endswith("/") and rel.startswith(k)) for k in KEEP)


def apply(update, package_root, launcher_dir):
    """Downloads the release zip and copies it in. On Windows the whole
    package (package_root holds launcher\\ and vodka\\); elsewhere only the
    launcher's own files, into launcher_dir. Returns the number of files."""
    if not update["sha256"]:
        raise UpdateError("GitHub lists no checksum for the update; not used.")
    try:
        data = net.get(update["url"], timeout=180, limit=500 * 2**20)
    except (net.HTTPStatus, OSError) as e:
        raise UpdateError(f"Could not download the update: {e}") from e
    if hashlib.sha256(data).hexdigest() != update["sha256"]:
        raise UpdateError("The update did not match its checksum; nothing was changed.")
    plan = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        keep_vodka = _installed_vodka_is_newer(z, package_root)
        for m in z.infolist():
            parts = PurePosixPath(m.filename).parts
            if m.is_dir() or len(parts) < 2 or ".." in parts or parts[-1] == ".keep":
                continue
            rel = "/".join(parts[1:])  # Below the package's top folder.
            if _kept(rel) or (keep_vodka and rel.startswith(VODKA_FILES)):
                continue
            if WINDOWS:
                target = Path(package_root) / rel
            elif rel.startswith("launcher/"):
                target = Path(launcher_dir) / rel[len("launcher/"):]
            else:
                continue
            plan.append((m, target))
        if not any(t.name == "launcher.py" for _, t in plan):
            raise UpdateError("The update has no launcher in it; nothing was changed.")
        # Write each file beside its target first, then swap them all in.
        staged = []
        try:
            for m, target in plan:
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".update")
                with z.open(m) as src, open(tmp, "wb") as out:
                    shutil.copyfileobj(src, out)
                staged.append((tmp, target))
        except OSError as e:
            for tmp, _ in staged:
                tmp.unlink(missing_ok=True)
            raise UpdateError(f"Could not write the update: {e}") from e
    failed = []
    for tmp, target in staged:
        try:
            tmp.replace(target)
        except OSError:
            failed.append(target.name)
            tmp.unlink(missing_ok=True)
    if failed:
        raise UpdateError("Some files were in use and kept their old version: " + ", ".join(failed[:5])
                          + ". Close the game and update again.")
    return len(staged)
