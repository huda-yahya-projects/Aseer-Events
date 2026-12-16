"""Build only the public assets. No database, secrets or app imports."""
from pathlib import Path
from shutil import copy2

ROOT = Path(__file__).resolve().parent


def build(output):
    source = ROOT / "static"
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        if "uploads" in relative.parts or not path.is_file() or path.is_symlink():
            continue
        if path.suffix.lower() not in {".css", ".js", ".jpg", ".jpeg", ".png", ".webp", ".woff2", ".mp4"}:
            continue
        dest = output / relative
        dest.parent.mkdir(exist_ok=True, parents=True)
        copy2(path, dest)


if __name__ == "__main__":
    build(ROOT / "public/static")
