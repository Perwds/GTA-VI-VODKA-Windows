"""Downloads for the launcher. On Windows, Python trusts only the root
certificates already saved on the PC, while Windows itself fetches missing ones
when needed, so a site with a newer certificate (Let's Encrypt's newer chains,
GitHub's Sectigo one) can fail in Python on a fresh PC and still open in Edge.
When that happens the download is done again by Windows itself (PowerShell's
Invoke-WebRequest), which checks the certificate the same way Edge does."""

import os
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

WINDOWS = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WINDOWS else 0


class HTTPStatus(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.code = code


def _cert_problem(e):
    reason = getattr(e, "reason", e)
    return isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def _windows_get(url, headers, timeout, out_path):
    script = ("$ProgressPreference = 'SilentlyContinue'; "
              "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor "
              "[Net.SecurityProtocolType]::Tls13; "
              "$h = @{}; foreach ($l in ($env:GTAL_HEADERS -split \"`n\")) { if ($l) { $k, $v = $l -split ': ', 2; "
              "if ($k -ne 'User-Agent') { $h[$k] = $v } } }; "
              "try { Invoke-WebRequest -UseBasicParsing -Uri $env:GTAL_URL -OutFile $env:GTAL_OUT "
              "-Headers $h -UserAgent $env:GTAL_UA -TimeoutSec $env:GTAL_TIMEOUT; exit 0 } "
              "catch { $c = $_.Exception.Response.StatusCode.value__; if ($c) { [Console]::Out.Write($c); exit 3 }; "
              "[Console]::Error.Write($_.Exception.Message); exit 2 }")
    env = dict(os.environ, GTAL_URL=url, GTAL_OUT=str(out_path),
               GTAL_UA=headers.get("User-Agent", "gta-vi-launcher"),
               GTAL_HEADERS="\n".join(f"{k}: {v}" for k, v in headers.items()),
               GTAL_TIMEOUT=str(int(timeout)))
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                       capture_output=True, text=True, timeout=timeout * 3 + 30, creationflags=NO_WINDOW)
    if r.returncode == 3 and r.stdout.strip().isdigit():
        raise HTTPStatus(int(r.stdout.strip()))
    if r.returncode != 0:
        raise OSError(r.stderr.strip() or f"PowerShell download failed ({r.returncode})")


def get(url, headers=None, timeout=30, limit=None):
    """The body of `url` as bytes. Raises HTTPStatus for an HTTP error answer,
    OSError when the site can't be reached."""
    headers = dict(headers or {})
    headers.setdefault("User-Agent", "gta-vi-launcher")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            if limit and int(r.headers.get("Content-Length") or 0) > limit:
                raise OSError("The file is larger than allowed.")
            data = r.read(limit + 1 if limit else -1)
    except urllib.error.HTTPError as e:
        raise HTTPStatus(e.code) from e
    except (urllib.error.URLError, ssl.SSLError, TimeoutError) as e:
        if not (WINDOWS and _cert_problem(e)):
            raise OSError(str(getattr(e, "reason", e))) from e
        fd, tmp = tempfile.mkstemp(prefix="gtal-")
        os.close(fd)
        try:
            _windows_get(url, headers, timeout, tmp)
            data = Path(tmp).read_bytes()
        finally:
            Path(tmp).unlink(missing_ok=True)
    if limit and len(data) > limit:
        raise OSError("The file is larger than allowed.")
    return data
