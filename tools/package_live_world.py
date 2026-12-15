#!/usr/bin/env python3
"""Build a portable, backed-up installer. No npm/build step is needed on the Mac."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    "world_server.py", "static/world.html", "static/world.css",
    "static/world.js", "static/world-model.js",
    "static/vendor/three.module.js", "static/vendor/OrbitControls.js",
    "static/vendor/RoundedBoxGeometry.js", "static/vendor/THREE-LICENSE.txt",
    "docs/LIVE_WORLD.md",
]

def build(output):
    output.mkdir(parents=True, exist_ok=True)
    target = output / "Home_Brain_Realistic_Update.zip"
    manifest = {"name": "Home Brain Realistic Live World", "files": []}
    base_server = (ROOT / "tests/fixtures/original_world_server.py.txt").read_bytes()
    try:
        patch_base = subprocess.check_output(
            ["git", "rev-parse", "--verify", "5b5cb65^{commit}"], cwd=ROOT,
            stderr=subprocess.DEVNULL,
        ).decode().strip()
    except subprocess.CalledProcessError:
        # A rewritten or shallow checkout may not contain the original commit.
        # In that case, the review patch represents the complete tracked source.
        patch_base = subprocess.check_output(
            ["git", "hash-object", "-t", "tree", "-w", "--stdin"],
            cwd=ROOT, input=b"",
        ).decode().strip()
    manifest["source_patch_base"] = patch_base
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        prefix = "Home_Brain_Realistic_Update/"
        for name in FILES:
            data = (ROOT / name).read_bytes()
            item = {"path": name, "sha256": hashlib.sha256(data).hexdigest()}
            if name == "world_server.py":
                item["base_sha256"] = hashlib.sha256(base_server).hexdigest()
            manifest["files"].append(item)
            archive.writestr(prefix + "payload/" + name, data)
        archive.writestr(prefix + "manifest.json", json.dumps(manifest, indent=2))
        archive.write(ROOT / "tools/apply_live_world.py", prefix + "apply_update.py")
        source_patch = subprocess.check_output(
            ["git", "diff", "--binary", patch_base, "--", "."], cwd=ROOT)
        archive.writestr(prefix + "source-changes.patch", source_patch)
        if os.getenv("WORLD_SHOTS"):
            screenshots = Path(os.environ["WORLD_SHOTS"])
            for name in ["home-brain-overview.png", "home-brain-fire.png"]:
                if (screenshots / name).is_file():
                    archive.write(screenshots / name, prefix + "previews/" + name)
        archive.writestr(prefix + "READ_ME_FIRST.txt", """HOME BRAIN — REALISTIC LIVE WORLD

1. Unzip this archive in Downloads.
2. Stop only your old world_server.py terminal with Ctrl+C.
3. Run:

   python3 ~/Downloads/Home_Brain_Realistic_Update/apply_update.py --project ~/home-brain
   cd ~/home-brain
   python3 world_server.py

4. Open http://localhost:8080 and refresh the browser.
   Your separate main.py terminal supplies live sensor and agent events.

REHEARSAL / BACKUP DEMO:
Open http://localhost:8080/?preview=1 and click Guided demo.
Preview telemetry and council messages are explicitly scripted, not live AI.
All 3D libraries are local; there is no CDN dependency.

UNDO:
The installer prints a backup path. Restore it with:
   python3 ~/Downloads/Home_Brain_Realistic_Update/apply_update.py --restore /THE/PRINTED/BACKUP/PATH
Then restart world_server.py and reload the page.

All payload checksums are validated before writing. Existing files are backed
up. Custom backend routes are preserved when the server differs from the
repository baseline. Agents, inference, bus, simulation and .env files are
outside this update. See payload/docs/LIVE_WORLD.md for the full demo guide.

SOURCE REVIEW:
source-changes.patch contains the complete code, documentation and tests
relative to source_patch_base recorded in manifest.json. If the original Git
baseline is unavailable, it is a full snapshot relative to an empty tree.
Use the drop-in installer to update an existing working copy.
""")
    print(target)
    return target

if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist")
