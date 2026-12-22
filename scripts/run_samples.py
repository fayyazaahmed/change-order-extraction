"""Cross-platform replacement for `make samples`: runs every file in samples/ -> outputs/<name>.json (UTF-8)."""
import contextlib, io, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from co_extract.cli import main  # noqa: E402

(ROOT / "outputs").mkdir(exist_ok=True)
for f in sorted((ROOT / "samples").iterdir()):
    if not f.is_file() or f.name.startswith("."):
        continue
    buf = io.StringIO()
    print(f"== {f.name}", file=sys.stderr)
    with contextlib.redirect_stdout(buf):
        rc = main([str(f), "--explain"] + sys.argv[1:])
    if rc != 0:
        sys.exit(rc)
    (ROOT / "outputs" / f"{f.stem}.json").write_text(buf.getvalue(), encoding="utf-8")
