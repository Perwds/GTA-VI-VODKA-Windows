"""Keeping VODKA up to date.

VODKA's own releases (github.com/skuza-oss/vodka) carry vodka-win64.zip:
vodka.exe and the shader-replace folder, which is all this launcher uses
(it starts vodka.exe itself, by the name larp.exe). An update is checked
against GitHub's checksum for the file and against the release's
SHA256SUMS.txt before anything is replaced; the version it replaces is kept
in bin/previous-version, so "Go back" can restore it.

bin/vodka-version.json says what is installed:
  {"version": "0.8.1", "build": "patched" | "official"}
"patched" is this package's own build (with the longer shader save); an
official build of the same version is not offered over it.

larp (LarpCity) cannot be updated: its GitHub repository has been blocked
(DMCA notice from Take-Two, December 2026), and the launcher does not look
for copies elsewhere.
"""
import hashlib
import io
import json
import shutil
import zipfile
from pathlib import Path

import net

REPO = "skuza-oss/vodka"
ASSET = "vodka-win64.zip"
SUMS = "SHA256SUMS.txt"
VERSION_FILE = "vodka-version.json"
EXE = "larp.exe"  # What vodka.exe is called in this launcher's layout.
LARP_NOTE = ("larp (LarpCity) has no updates: its GitHub repository was blocked after a DMCA notice "
             "from Take-Two in December 2026.")


class EngineError(Exception):
    pass


def parse(version):
    """'v0.8.1' -> (0, 8, 1); a pre-release suffix sorts below the release."""
    core, _, pre = version.strip().lstrip("vV").partition("-")
    nums = []
    for part in core.split("."):
        digits = "".join(c for c in part if c.isdigit())
        nums.append(int(digits or 0))
    nums += [0] * (3 - len(nums))
    return tuple(nums[:3]) + ((0,) if pre else (1,))


def installed(bin_dir):
    """{'version', 'build'} of the VODKA in bin_dir, or None when unknown."""
    try:
        data = json.loads((Path(bin_dir) / VERSION_FILE).read_text(encoding="utf-8"))
        return data if data.get("version") else None
    except (OSError, ValueError):
        return None


def _get_json(path):
    try:
        return json.loads(net.get("https://api.github.com/repos/" + REPO + path,
                                  {"Accept": "application/vnd.github+json"}, timeout=20))
    except net.HTTPStatus as e:
        raise EngineError(f"GitHub answered {e.code}.") from e
    except (OSError, ValueError) as e:
        raise EngineError(f"Could not reach GitHub: {e}") from e


def check(bin_dir):
    """The newest stable VODKA release, with the notes of every release
    newer than the installed one. {'version', 'date', 'notes', 'newer',
    'installed', 'url', 'size', 'sha256', 'sums_url', 'page'}; None when
    no release has the Windows zip."""
    have = installed(bin_dir)
    releases = [r for r in _get_json("/releases?per_page=15")
                if not r.get("draft") and not r.get("prerelease")]
    for rel in releases:
        assets = {a["name"]: a for a in rel.get("assets", [])}
        if ASSET in assets and SUMS in assets:
            break
    else:
        return None
    version = rel["tag_name"].lstrip("vV")
    newer = have is None or parse(version) > parse(have["version"])
    log = []
    for r in releases:
        v = r["tag_name"].lstrip("vV")
        if have and parse(v) <= parse(have["version"]):
            break
        log.append(f"# VODKA {v}  ({(r.get('published_at') or '')[:10]})\n\n{(r.get('body') or '').strip()}")
        if len(log) >= 6:
            break
    a = assets[ASSET]
    return {"version": version, "date": (rel.get("published_at") or "")[:10],
            "notes": "\n\n".join(log) if log else (rel.get("body") or "").strip(),
            "newer": newer, "installed": have, "url": a["browser_download_url"], "size": a.get("size", 0),
            "sha256": (a.get("digest") or "").removeprefix("sha256:"),
            "sums_url": assets[SUMS]["browser_download_url"], "page": rel.get("html_url", "")}


def install(bin_dir, info, say=lambda text: None):
    """Downloads, checks and puts VODKA `info` (from check) into bin_dir.
    The game must not be running. Returns the installed version."""
    bin_dir = Path(bin_dir)
    say(f"Downloading VODKA {info['version']} ({info['size'] / 2**20:.0f} MB)…")
    try:
        sums = net.get(info["sums_url"], timeout=30, limit=2**20).decode("utf-8", "replace")
        data = net.get(info["url"], timeout=300, limit=400 * 2**20)
    except (net.HTTPStatus, OSError) as e:
        raise EngineError(f"Could not download VODKA {info['version']}: {e}") from e
    digest = hashlib.sha256(data).hexdigest()
    listed = {line.split()[-1].lstrip("*"): line.split()[0].lower() for line in sums.splitlines() if len(line.split()) >= 2}
    if listed.get(ASSET) != digest or (info["sha256"] and info["sha256"] != digest):
        raise EngineError("The download did not match VODKA's published checksum; nothing was changed.")
    say(f"Installing VODKA {info['version']}…")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        top = ""  # The zip may hold everything in one folder.
        exe = next((n for n in names if n.split("/")[-1] == "vodka.exe" and n.count("/") <= 1), None)
        if not exe:
            raise EngineError("This VODKA release has no vodka.exe; its layout changed. Nothing was changed.")
        top = exe[: -len("vodka.exe")]
        shaders = [n for n in names if n.startswith(top + "shader-replace/") and not n.endswith("/")]
        if not shaders:
            raise EngineError("This VODKA release has no shader-replace folder. Nothing was changed.")
        for n in shaders:
            if ".." in n.split("/"):
                raise EngineError(f"Unsafe path in the VODKA zip: {n}")
        stage = bin_dir / "vodka-update.tmp"
        shutil.rmtree(stage, ignore_errors=True)
        (stage / "shader-replace").mkdir(parents=True)
        with z.open(exe) as src, open(stage / EXE, "wb") as out:
            shutil.copyfileobj(src, out)
        for n in shaders:
            target = stage / "shader-replace" / n[len(top + "shader-replace/"):]
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    # Keep what is there now, then swap the new files in.
    prev = bin_dir / "previous-version"
    shutil.rmtree(prev, ignore_errors=True)
    prev.mkdir()
    try:
        for name in (EXE, "shader-replace", VERSION_FILE):
            if (bin_dir / name).exists():
                shutil.move(str(bin_dir / name), prev / name)
        shutil.move(str(stage / EXE), bin_dir / EXE)
        shutil.move(str(stage / "shader-replace"), bin_dir / "shader-replace")
    except OSError as e:
        _restore(bin_dir, prev)
        raise EngineError(f"Could not replace VODKA (is the game still running?): {e}") from e
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    (bin_dir / VERSION_FILE).write_text(json.dumps({"version": info["version"], "build": "official"}, indent=1),
                                        encoding="utf-8")
    return info["version"]


def _restore(bin_dir, prev):
    for name in (EXE, "shader-replace", VERSION_FILE):
        if (prev / name).exists():
            if (bin_dir / name).is_dir():
                shutil.rmtree(bin_dir / name)
            elif (bin_dir / name).exists():
                (bin_dir / name).unlink()
            shutil.move(str(prev / name), bin_dir / name)


def previous(bin_dir):
    """The version kept in previous-version, or None."""
    prev = Path(bin_dir) / "previous-version"
    if not (prev / EXE).exists():
        return None
    return installed(prev) or {"version": "unknown", "build": "?"}


def go_back(bin_dir):
    """Swaps the current VODKA with the one in previous-version."""
    bin_dir = Path(bin_dir)
    prev = bin_dir / "previous-version"
    if not (prev / EXE).exists():
        raise EngineError("There is no earlier VODKA kept to go back to.")
    swap = bin_dir / "previous-version.swap"
    shutil.rmtree(swap, ignore_errors=True)
    swap.mkdir()
    for name in (EXE, "shader-replace", VERSION_FILE):
        if (bin_dir / name).exists():
            shutil.move(str(bin_dir / name), swap / name)
    _restore(bin_dir, prev)
    shutil.rmtree(prev)
    swap.rename(prev)
    return installed(bin_dir)
