from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = ROOT / ".vendor"
REQUIREMENTS = ROOT / "requirements.txt"


def main() -> None:
    if not REQUIREMENTS.is_file():
        raise SystemExit(f"Missing requirements file: {REQUIREMENTS}")

    if VENDOR_DIR.exists():
        shutil.rmtree(VENDOR_DIR)
    VENDOR_DIR.mkdir(parents=True, exist_ok=True)

    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "-r",
        str(REQUIREMENTS),
        "--target",
        str(VENDOR_DIR),
    ]
    print("Installing nametag generator dependencies into .vendor ...")
    subprocess.run(command, check=True)
    print("Bootstrap complete.")


if __name__ == "__main__":
    main()
