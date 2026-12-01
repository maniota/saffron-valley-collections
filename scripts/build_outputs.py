"""Regenerate the hand-in CSVs from the inputs.  Usage: python scripts/build_outputs.py [--drive]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recon import exports  # noqa: E402
from recon.pipeline import ROOT, compute, default_files, local_files  # noqa: E402

if "--drive" in sys.argv:
    from recon.sources import drive_files
    files = drive_files("14PJncIOVyD0EqY2-jYVCexX4v53pYKIV") + local_files(ROOT / "data/supplementary", origin="email")
else:
    files = default_files()
o = compute(files)
out = ROOT / "outputs"
out.mkdir(exist_ok=True)
for name, df in exports.all_exports(o).items():
    df.to_csv(out / name, index=False)
    print(f"wrote outputs/{name} ({len(df)} rows)")
