#!/usr/bin/env python3
"""
One-click ApexVault Auto-Updater & Deployer
Usage:
    python update_site.py apexvault_complete_v3.zip /path/to/your/live/site
"""
import os, shutil, sys, zipfile
from datetime import datetime

def auto_update(zip_path: str, target_dir: str):
    if not os.path.exists(zip_path):
        print(f"Error: ZIP file not found -> {zip_path}")
        sys.exit(1)
    os.makedirs(target_dir, exist_ok=True)
    db_path = os.path.join(target_dir, "data", "apexvault.db")
    if os.path.exists(db_path):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        bak = f"{db_path}.bak_{ts}"
        shutil.copy2(db_path, bak)
        print(f"[Backup] Saved live database -> {bak}")
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            parts = member.split("/", 1)
            rel_path = parts[1] if len(parts) > 1 else parts[0]
            if not rel_path or rel_path.endswith("/") or ".." in rel_path:
                continue
            if rel_path.endswith("apexvault.db") and os.path.exists(db_path):
                print(f"[Skip] Preserving live database: {rel_path}")
                continue
            dest = os.path.join(target_dir, rel_path)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(member) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
    print("[Done] Site files updated cleanly! uvicorn --reload will pick up changes automatically.")

if __name__ == "__main__":
    z = sys.argv[1] if len(sys.argv) > 1 else "apexvault_complete_v3.zip"
    t = sys.argv[2] if len(sys.argv) > 2 else "."
    auto_update(z, t)
