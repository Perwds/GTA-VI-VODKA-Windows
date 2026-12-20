"""VIctory Bogdy: a GPL-3.0 fork of VODKA for AMD Radeon cards on Windows
(victory-amd.exe; source rad:zAcnoYcDAjaT2pVwiEwrtdHZ2DRk on Radicle, releases
on git.victorybogdy.com). The launcher downloads its newest engine release
(one zip in four parts), checks every part and the joined zip against the
release's SHA256SUMS.txt, and unpacks it into engines\\victory-bogdy. The game is
started by the engine's own scripts\\PLAY_AMD.ps1, which sets its AMD tuning."""

import hashlib
import io
import json
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

import net

API = "https://git.victorybogdy.com/api/v1/repos/victory-bogdy/victory-bogdy/releases?limit=15"
# Made by the engine and the player here: never touched by an install or update.
KEEP = {"data", "cache", "logs", "mods"}


class BogdyError(Exception):
    pass


def _download(url, limit, progress):
    """A file, read in pieces so progress(done, total) can show how far it is.
    Falls back to net.get (Windows' downloader on a certificate problem)."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "gta-vi-launcher"})
    try:
        r = urllib.request.urlopen(req, timeout=120)
    except (urllib.error.URLError, OSError) as e:
        if not (net.WINDOWS and net._cert_problem(e)):
            raise OSError(str(getattr(e, "reason", e))) from e
        return net.get(url, timeout=600, limit=limit)
    with r:
        total = int(r.headers.get("Content-Length") or 0)
        buf = io.BytesIO()
        while chunk := r.read(1 << 18):
            buf.write(chunk)
            if buf.tell() > limit:
                raise OSError("the file is larger than expected")
            progress(buf.tell(), total)
        return buf.getvalue()


def installed(root):
    try:
        return json.loads((Path(root) / "installed.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return None


def latest():
    """(version, {part name: url}, sums url) of the newest engine release."""
    try:
        releases = json.loads(net.get(API, {"Accept": "application/json"}, timeout=20))
    except (net.HTTPStatus, OSError, ValueError) as e:
        raise BogdyError(f"Could not reach git.victorybogdy.com: {e}") from e
    for rel in releases:
        if not re.match(r"^v\d+\.\d+", rel.get("tag_name", "")) or rel.get("draft") or rel.get("prerelease"):
            continue
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        parts = {n: u for n, u in assets.items() if re.search(r"windows-x64.*\.zip\.\d{3}$", n)}
        if parts and "SHA256SUMS.txt" in assets:
            return rel["tag_name"].lstrip("v"), dict(sorted(parts.items())), assets["SHA256SUMS.txt"]
    raise BogdyError("No VIctory Bogdy engine release with a checksum list was found.")


def install(root, say=lambda text: None):
    """Downloads and unpacks the newest engine into root. Returns its version."""
    root = Path(root)
    version, parts, sums_url = latest()
    if installed(root) == version and (root / "victory-amd.exe").is_file():
        return version
    try:
        sums = {}
        for line in net.get(sums_url, timeout=30).decode().splitlines():
            m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(\S+)$", line.strip())
            if m:
                sums[m.group(2)] = m.group(1).lower()
    except (net.HTTPStatus, OSError, UnicodeError) as e:
        raise BogdyError(f"Could not read the checksum list: {e}") from e
    joined = io.BytesIO()
    for i, (name, url) in enumerate(parts.items(), 1):
        if name not in sums:
            raise BogdyError(f"{name} is not in the release's checksum list; not used.")
        say(f"Downloading VIctory Bogdy {version}: part {i} of {len(parts)}…")

        def progress(done, total, i=i):
            if total:
                say(f"Downloading VIctory Bogdy {version}: part {i} of {len(parts)}, {100 * done // total}% "
                    f"({done // 2**20} of {total // 2**20} MB)")
        try:
            data = _download(url, 200 * 2**20, progress)
        except (net.HTTPStatus, OSError) as e:
            raise BogdyError(f"Could not download {name}: {e}") from e
        if hashlib.sha256(data).hexdigest() != sums[name]:
            raise BogdyError(f"{name} did not match its checksum; nothing was changed.")
        joined.write(data)
    whole = re.sub(r"\.\d{3}$", "", next(iter(parts)))
    if whole in sums and hashlib.sha256(joined.getvalue()).hexdigest() != sums[whole]:
        raise BogdyError("The joined engine zip did not match its checksum; nothing was changed.")
    say(f"Unpacking VIctory Bogdy {version}…")
    root.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(joined) as z:
            members = [m for m in z.infolist() if not m.is_dir()]
            top = {PurePosixPath(m.filename).parts[0] for m in members}
            strip = 1 if len(top) == 1 and not any("/" not in m.filename for m in members) else 0
            for m in members:
                parts_ = PurePosixPath(m.filename).parts[strip:]
                if not parts_ or ".." in parts_ or PurePosixPath(m.filename).is_absolute():
                    continue
                if parts_[0] in KEEP and parts_[0] != "mods":
                    continue
                target = root.joinpath(*parts_)
                if parts_[0] == "mods" and target.exists():
                    continue  # The player's copy (BogdyMenu's settings) stays.
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".part")
                with z.open(m) as src, open(tmp, "wb") as out:
                    shutil.copyfileobj(src, out)
                tmp.replace(target)
    except (zipfile.BadZipFile, OSError) as e:
        raise BogdyError(f"Could not unpack the engine: {e}") from e
    (root / "installed.json").write_text(json.dumps({"version": version}))
    return version


def command(root, game_dir, console="series-x", intro=False):
    """The PowerShell command that starts the game through PLAY_AMD.ps1."""
    root = Path(root)
    for sub in ("data", "cache", "logs"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / "scripts" / "PLAY_AMD.ps1"),
           "-GameDirectory", str(game_dir), "-DataDirectory", str(root / "data"),
           "-CacheDirectory", str(root / "cache"), "-LogDirectory", str(root / "logs"), "-Console", console]
    if intro:
        cmd.append("-Intro")
    return cmd


def newest_log(root):
    logs = sorted((Path(root) / "logs").glob("*-runtime.log"), key=lambda p: p.stat().st_mtime)
    return logs[-1] if logs else None
