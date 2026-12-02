"""Download recommended SIL OFL-1.1 handwritten fonts into ./fonts/ with SHA-256 verification."""

import hashlib
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import urllib.request

FONTS_DIR = Path(__file__).resolve().parent

# Pinned upstream release asset (SIL OFL-1.1): https://github.com/lxgw/yozai-font/releases/tag/v0.868
SOURCES = {
    "Yozai-Light.ttf": {
        "url": "https://github.com/lxgw/yozai-font/releases/download/v0.868/Yozai-Light.ttf",
        "license": "SIL Open Font License 1.1",
        "sha256": "0efc843308810c04ec394d8af27d0871ada3a9cc4860a226abde88a1bc67b3bd",
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_checksum(path: Path, expected: str) -> None:
    actual = sha256_file(path)
    if actual != expected:
        raise SystemExit(f"SHA-256 mismatch for {path.name}: expected {expected}, got {actual}")


def main() -> None:
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    for name, info in SOURCES.items():
        dst = FONTS_DIR / name
        if dst.is_file():
            verify_checksum(dst, info["sha256"])
            print(f"[skip] {dst} already exists and matches the release checksum")
            continue
        print(f"[download] {name} ({info['license']}) <- {info['url']}")
        with TemporaryDirectory(dir=FONTS_DIR) as directory:
            download = Path(directory) / name
            with urllib.request.urlopen(info["url"], timeout=30) as response, download.open("wb") as output:
                shutil.copyfileobj(response, output)
            verify_checksum(download, info["sha256"])
            download.replace(dst)
        print(f"[ok] saved {dst} ({dst.stat().st_size / 1024:.1f} KB, SHA-256 verified)")
    print("Tip: Set HW_FONT_PRIMARY / HW_FONT_FALLBACK to override handwritten fonts at runtime.")


if __name__ == "__main__":
    main()
