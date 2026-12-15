#!/usr/bin/env python3
"""Apply or restore the portable live-world update. Uses only Python's standard library."""
from __future__ import annotations
import argparse
import ast
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid

def digest(data):
    return hashlib.sha256(data).hexdigest()

def safe_target(root, name):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Unsafe update path: " + name)
    target = root / relative
    target.resolve().relative_to(root.resolve())
    for parent in [target, *target.parents]:
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError("Refusing to overwrite a symbolic link: " + str(parent))
    return target

def patch_local_server(source):
    """Keep customized backend routes; patch only HTML location and asset serving."""
    tree = ast.parse(source)
    def assignment(name):
        return next((n for n in tree.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)), None)
    app, html = assignment("app"), assignment("HTML_PATH")
    if app is None or html is None:
        raise ValueError("Custom server has no supported app / HTML_PATH pattern. "
                         "No files were changed; add a static mount manually.")
    has_mount = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "app"
                    and n.func.attr == "mount" and n.args
                    and isinstance(n.args[0], ast.Constant) and n.args[0].value == "/static"
                    for n in ast.walk(tree))
    lines = source.splitlines(keepends=True)
    insertion = 0
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
        insertion = tree.body[0].end_lineno
    for n in tree.body:
        if isinstance(n, ast.ImportFrom) and n.module == "__future__":
            insertion = max(insertion, n.end_lineno)
    edits = [
        (html.lineno - 1, html.end_lineno,
         'HTML_PATH = _HomeBrainPath(__file__).resolve().parent / "static" / "world.html"\n'),
        (insertion, insertion, '\nfrom pathlib import Path as _HomeBrainPath\n'
         'from fastapi.staticfiles import StaticFiles as _HomeBrainStaticFiles\n'),
    ]
    if not has_mount:
        edits.append((app.end_lineno, app.end_lineno,
                      '\napp.mount("/static", _HomeBrainStaticFiles('
                      'directory=_HomeBrainPath(__file__).resolve().parent / "static"), '
                      'name="home-brain-world-assets")\n'))
    for start, end, replacement in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        lines[start:end] = [replacement]
    result = "".join(lines)
    ast.parse(result)
    return result

def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()

def restore(backup):
    manifest = json.loads((backup / "backup.json").read_text())
    root = Path(manifest["project"]).resolve()
    for entry in manifest["files"]:
        safe_target(root, entry["path"])
        if entry["existed"]:
            data = (backup / "files" / entry["path"]).read_bytes()
            if digest(data) != entry["sha256"]:
                raise ValueError("Backup integrity check failed: " + entry["path"])
    for entry in reversed(manifest["files"]):
        target = safe_target(root, entry["path"])
        if entry["existed"]:
            atomic_write(target, (backup / "files" / entry["path"]).read_bytes())
        elif target.exists():
            target.unlink()
    return root

def apply(project, package, dry_run=False):
    root = project.expanduser().resolve()
    if not (root / "world_server.py").is_file() or not (root / "static/world.html").is_file():
        raise ValueError("Choose your home-brain folder with --project ~/home-brain")
    manifest = json.loads((package / "manifest.json").read_text())
    prepared = []
    for entry in manifest["files"]:
        name = entry["path"]
        target = safe_target(root, name)
        data = safe_target((package / "payload").resolve(), name).read_bytes()
        if digest(data) != entry["sha256"]:
            raise ValueError("Update integrity check failed: " + name)
        if name == "world_server.py" and target.exists():
            old = target.read_bytes()
            if digest(old) not in {entry["sha256"], entry.get("base_sha256")}:
                data = patch_local_server(old.decode("utf-8")).encode("utf-8")
                print("Preserving custom server routes; adding local 3D assets.")
        prepared.append((name, target, data))
    # Backups may contain local customizations and must stay out of source control.
    ignore = safe_target(root, ".gitignore")
    ignore_data = ignore.read_bytes() if ignore.is_file() else b""
    if ".home-brain-backups/" not in ignore_data.decode("utf-8").splitlines():
        prepared.append((".gitignore", ignore, ignore_data + b"\n.home-brain-backups/\n"))
    if dry_run:
        for name, _, _ in prepared:
            print("Would update:", name)
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    backup = root / ".home-brain-backups" / stamp
    record = {"project": str(root), "files": []}
    backup.mkdir(parents=True)
    for name, target, _ in prepared:
        existed = target.is_file()
        entry = {"path": name, "existed": existed}
        if existed:
            destination = backup / "files" / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, destination)
            entry["sha256"] = digest(target.read_bytes())
        record["files"].append(entry)
    (backup / "backup.json").write_text(json.dumps(record, indent=2))
    try:
        for name, target, data in prepared:
            atomic_write(target, data)
            print("Updated:", name)
    except Exception:
        restore(backup)
        raise
    print("\nBackup:", backup)
    print("\nRestart world_server.py, then open http://localhost:8080")
    print("Visual rehearsal: http://localhost:8080/?preview=1")
    print("Keep main.py running separately for real sensor and council events.")
    return backup

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--restore", type=Path)
    args = parser.parse_args()
    try:
        if args.restore:
            print("Restored:", restore(args.restore.expanduser().resolve()))
        else:
            apply(args.project, Path(__file__).resolve().parent, args.dry_run)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        parser.exit(1, "Update stopped: " + str(error) + "\n")

if __name__ == "__main__":
    main()
