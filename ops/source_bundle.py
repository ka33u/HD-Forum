#!/usr/bin/env python3
"""Package the deployable project and a verified upstream source archive."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import local

DIRECTORIES = ("branding", "oidc", "ops", "privacy", "scripts", "search")
FILES = ("README.md", "UPSTREAM.md", ".gitignore", "forum", "启动研发管理论坛.command", "dependencies.lock.json")


def sources():
    yield from (ROOT / name for name in FILES)
    for directory in DIRECTORIES:
        for base, subdirs, files in os.walk(ROOT / directory):
            subdirs[:] = sorted(d for d in subdirs if d not in {"node_modules", "__pycache__", ".git"})
            for name in sorted(files):
                if name != ".DS_Store" and not name.endswith(".pyc"):
                    yield Path(base) / name


def build():
    upstream = local.ARCHIVE
    if not upstream.exists():
        upstream = ROOT / "vendor" / upstream.name
    if hashlib.sha256(upstream.read_bytes()).hexdigest() != local.DIGEST:
        raise ValueError("上游源码归档校验失败")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    output = dist / ("tongpin-source-" + local.VERSION[1:] + ".zip")
    with tempfile.TemporaryDirectory(dir=dist) as temporary:
        staged = Path(temporary) / output.name
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in sources():
                if path.is_symlink():
                    raise ValueError("源码目录中出现符号链接")
                bundle.write(path, "internal-forum/" + path.relative_to(ROOT).as_posix())
            bundle.write(upstream, "internal-forum/vendor/" + upstream.name, compress_type=zipfile.ZIP_STORED)
            bundle.write(ROOT / "upstream/LICENSE", "internal-forum/vendor/NodeBB-LICENSE")
        with zipfile.ZipFile(staged) as bundle:
            if bundle.testzip() is not None:
                raise ValueError("源码包校验失败")
        staged.replace(output)
    print(output)


if __name__ == "__main__":
    build()
