"""One-time export of nflfastR's spread win probability model from R.

Runs ``Rscript`` to pull ``wp_model_spread`` out of the R package ``fastrmodels``
and writes it to ``models/``. This is the only place the project uses R.

Usage:
    python -m tvp.extract_model
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import xgboost as xgb

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_ROOT / "models"
JSON_PATH = MODELS_DIR / "wp_model_spread.json"
BIN_PATH = MODELS_DIR / "wp_model_spread.bin"
VERSION_PATH = MODELS_DIR / "MODEL_VERSION.txt"
EXPECTED_FEATURES = 12
CRAN = "https://cloud.r-project.org"

R_INSTALL_HELP = """\
Rscript was not found on PATH. R is needed once, to export the model.

Install R, then re-run `python -m tvp.extract_model`:
  macOS:   brew install --cask r     (or download from https://cloud.r-project.org)
  Ubuntu:  sudo apt-get install r-base
  Windows: https://cloud.r-project.org/bin/windows/base/
"""

# Installs missing packages, then exports by the route given as the first
# argument ("json" or "bin") to the path given as the second. Prints
# KEY=value lines that Python parses.
R_CODE = f"""
args <- commandArgs(trailingOnly = TRUE)
route <- args[1]
out_path <- args[2]

for (pkg in c("xgboost", "fastrmodels")) {{
  if (!requireNamespace(pkg, quietly = TRUE)) {{
    install.packages(pkg, repos = "{CRAN}", quiet = TRUE)
  }}
}}

m <- fastrmodels::wp_model_spread
cat("R_MODEL_CLASS=", paste(class(m), collapse = ","), "\\n", sep = "")

if (route == "json") {{
  bst <- if (inherits(m, "xgb.Booster")) m else xgboost::xgb.load.raw(m)
  xgboost::xgb.save(bst, out_path)
}} else {{
  raw_bytes <- if (is.raw(m)) m else xgboost::xgb.save.raw(m)
  writeBin(raw_bytes, out_path)
}}

cat("FASTRMODELS_VERSION=", as.character(packageVersion("fastrmodels")), "\\n", sep = "")
cat("R_XGBOOST_VERSION=", as.character(packageVersion("xgboost")), "\\n", sep = "")
"""


def run_r_export(route: str, out_path: Path) -> dict[str, str]:
    """Run the R export for one route and return the KEY=value lines it printed."""
    result = subprocess.run(
        ["Rscript", "-e", R_CODE, route, str(out_path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"R export ({route}) failed:\n{result.stderr.strip()}")
    info = {}
    for line in result.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            info[key.strip()] = value.strip()
    return info


def load_booster(path: Path) -> xgb.Booster:
    """Load an exported model file in Python xgboost."""
    bst = xgb.Booster()
    if path.suffix == ".bin":
        bst.load_model(bytearray(path.read_bytes()))
    else:
        bst.load_model(str(path))
    return bst


def main() -> int:
    if shutil.which("Rscript") is None:
        print(R_INSTALL_HELP)
        return 1

    MODELS_DIR.mkdir(exist_ok=True)
    errors = []
    for route, path in (("json", JSON_PATH), ("bin", BIN_PATH)):
        print(f"Trying route '{route}' -> {path.relative_to(PROJECT_ROOT)}")
        try:
            info = run_r_export(route, path)
            bst = load_booster(path)
        except Exception as exc:  # try the other route
            print(f"  failed: {exc}")
            errors.append(f"{route}: {exc}")
            path.unlink(missing_ok=True)
            continue

        n_features = bst.num_features()
        VERSION_PATH.write_text(
            f"fastrmodels {info.get('FASTRMODELS_VERSION', 'unknown')}\n"
            f"route {route}\n"
            f"file {path.name}\n"
            f"r_xgboost {info.get('R_XGBOOST_VERSION', 'unknown')}\n"
            f"python_xgboost {xgb.__version__}\n"
        )
        print(f"  route worked: {route}")
        print(f"  R model object class: {info.get('R_MODEL_CLASS', 'unknown')}")
        print(f"  fastrmodels {info.get('FASTRMODELS_VERSION')}")
        print(f"  xgboost: R {info.get('R_XGBOOST_VERSION')}, Python {xgb.__version__}")
        print(f"  features expected by model: {n_features}")
        if bst.feature_names:
            print(f"  feature names: {bst.feature_names}")
        if n_features != EXPECTED_FEATURES:
            print(f"  WARNING: expected {EXPECTED_FEATURES} features")
            return 1
        return 0

    print("Both export routes failed:\n  " + "\n  ".join(errors))
    return 1


if __name__ == "__main__":
    sys.exit(main())
