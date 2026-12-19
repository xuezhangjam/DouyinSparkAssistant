"""Create a portable ZIP; only the build output is included, never user data."""
import hashlib
from pathlib import Path
import shutil
import sys
import zipfile

from windows_core import VERSION

root = Path(__file__).resolve().parent
bundle = root / "dist" / "SparkAssistant-Windows-x64"
edition = "" if (bundle / "_internal" / "browsers").is_dir() else "-SystemBrowser"
archive = root / "dist" / f"SparkAssistant-{VERSION}-Windows-x64{edition}.zip"
if not all((bundle / name).is_file() for name in ("SparkAssistant.exe", "SparkWorker.exe")):
    raise SystemExit("Build SparkAssistant.spec first")
shutil.copytree(root / "licenses", bundle / "licenses", dirs_exist_ok=True)
shutil.copy2(root / "THIRD_PARTY_NOTICES.md", bundle / "THIRD_PARTY_NOTICES.md")
shutil.copy2(root / "WINDOWS.md", bundle / "使用说明.md")
shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", bundle / "licenses" / "Python.txt")
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as output:
    for path in sorted(bundle.rglob("*")):
        if path.is_symlink() or path.name.casefold() in {
            "clients.json", "settings.json", "cookies", "login data", "local state", "douyin_playwright.log"
        } or path.name.casefold().startswith("user_data"):
            raise SystemExit(f"Unexpected personal data or symlink in bundle: {path.name}")
        if ".links" in path.parts:  # Skip Playwright build-host cache references.
            continue
        if path.is_file():
            output.write(path, path.relative_to(bundle.parent))
with archive.open("rb") as stream:
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
print(f"{archive.name}: {archive.stat().st_size / 1024 / 1024:.1f} MiB")
print(f"SHA256: {digest}")
