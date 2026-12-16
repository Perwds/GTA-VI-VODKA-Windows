"""Windows only: fetches the files VODKA needs beside larp.exe that are not ours
to ship, each from its maker and checked against a known SHA-256:
Microsoft's Direct3D 12 Agility SDK (bin\\D3D12), NVIDIA DLSS (bin\\dlss) for RTX
cards, AMD FidelityFX / FSR (bin\\fsr) for the rest. The same files and sums as
VODKA's own launcher (launcher/src-tauri/src/runtimes.rs)."""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

AGILITY = ("https://api.nuget.org/v3-flatcontainer/microsoft.direct3d.d3d12/1.620.2/"
           "microsoft.direct3d.d3d12.1.620.2.nupkg")
AGILITY_FILES = {
    "D3D12Core.dll": ("build/native/bin/x64/D3D12Core.dll",
                      "70a6d47d335b4a15180544c01a35b84474522a369dc582d85fe057313a3aeaa0"),
    "LICENSE.txt": ("LICENSE.txt", "c30b054818f141f016901bbb6260069bed3bdb0ee30bbad52f389258ec1a50af"),
}
DLSS = "https://github.com/NVIDIA/DLSS/raw/9981c6350dc58c0ce21f024fd65e31e851c31689/lib/Windows_x86_64/rel/"
DLSS_FILES = {
    "nvngx_dlss.dll": "d00b5b0ab29c3ca101b70c3a5ecb3a01b7ef33766a3383a28a18623083e6123e",
    "nvngx_dlssd.dll": "b49435ae346f227feafe7bbe937d88277ea0ee7323975ec06488f377fdb46cee",
}
FSR = ("https://raw.githubusercontent.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/v2.4.0/"
       "Kits/FidelityFX/signedbin/")
FSR_FILES = {
    "amd_fidelityfx_loader_dx12.dll": "e2191d3c0828be45eb8affd4e3ec0378f2293adc345b772a7170edcf3b021ecb",
    "amd_fidelityfx_upscaler_dx12.dll": "aad4fccccb29084a655f9a4f9f613bd22c8c03fb4a0f8840148cc6543b4ccace",
    "amd_fidelityfx_framegeneration_dx12.dll": "e6843252f58b0341a0d80f6a20bc0d840643ee95bc48c22cac08745344577bb6",
}


class FetchError(Exception):
    pass


def _ok(path, sha):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == sha
    except OSError:
        return False


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "gta-vi-launcher"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except OSError as e:
        raise FetchError(f"Could not download {url.rsplit('/', 1)[-1]}: {e}") from e


def _put(path, data, sha):
    if hashlib.sha256(data).hexdigest() != sha:
        raise FetchError(f"{path.name} did not match its checksum; not used.")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def missing(bin_dir, upscaler):
    """What is not there yet, as names, for the status line."""
    bin_dir = Path(bin_dir)
    need = []
    if not all(_ok(bin_dir / "D3D12" / n, s) for n, (_, s) in AGILITY_FILES.items()):
        need.append("DirectX 12 runtime")
    if upscaler == "dlss" and not all(_ok(bin_dir / "dlss" / n, s) for n, s in DLSS_FILES.items()):
        need.append("NVIDIA DLSS")
    if upscaler != "dlss" and not all(_ok(bin_dir / "fsr" / n, s) for n, s in FSR_FILES.items()):
        need.append("AMD FSR")
    return need


def ensure(bin_dir, upscaler, say=lambda text: None):
    """Downloads what `missing` names. Raises FetchError."""
    bin_dir = Path(bin_dir)
    need = missing(bin_dir, upscaler)
    if "DirectX 12 runtime" in need:
        say("Downloading Microsoft's DirectX 12 runtime (Agility SDK)…")
        with zipfile.ZipFile(io.BytesIO(_get(AGILITY))) as z:
            for name, (member, sha) in AGILITY_FILES.items():
                _put(bin_dir / "D3D12" / name, z.read(member), sha)
    if "NVIDIA DLSS" in need:
        for name, sha in DLSS_FILES.items():
            if not _ok(bin_dir / "dlss" / name, sha):
                say(f"Downloading NVIDIA DLSS ({name})…")
                _put(bin_dir / "dlss" / name, _get(DLSS + name), sha)
    if "AMD FSR" in need:
        for name, sha in FSR_FILES.items():
            if not _ok(bin_dir / "fsr" / name, sha):
                say(f"Downloading AMD FSR ({name})…")
                _put(bin_dir / "fsr" / name, _get(FSR + name), sha)
