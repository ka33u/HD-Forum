#!/usr/bin/env python3
"""Back up a stopped local forum and restore it alongside the original."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "upstream"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def postgres_environment(cfg):
    pg = cfg["postgres"]
    env = {**os.environ, "PGHOST": str(pg["host"]), "PGPORT": str(pg["port"]),
           "PGUSER": pg["username"] if "username" in pg else pg["user"],
           "PGPASSWORD": pg.get("password", ""), "PGDATABASE": pg["database"]}
    return env


def inventory(folder):
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"备份内出现符号链接：{path.name}")
        relative = path.relative_to(folder).as_posix()
        if not path.is_file() or relative == "manifest.json":
            continue
        with path.open("rb") as reader:
            digest = hashlib.sha256()
            for chunk in iter(lambda: reader.read(1024 * 1024), b""):
                digest.update(chunk)
            files[relative] = digest.hexdigest()
    return files


def verify(folder):
    manifest = read_json(folder / "manifest.json")
    if manifest["version"] != 1 or manifest["files"] != inventory(folder):
        raise ValueError("备份文件与校验清单不符")
    return manifest


def check_new_path(path):
    if path.exists() or path.is_symlink():
        raise ValueError(f"目标路径已存在：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)


def backup(destination):
    check_new_path(destination)
    config = read_json(APP / "config.json")
    port = int(config.get("port", 4567))
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            raise ValueError("请先执行 ./forum stop-web，让 PostgreSQL 保持运行")
    upload_root = (APP / (config.get("upload_path") or "public/uploads")).resolve()
    if destination == upload_root or upload_root in destination.parents:
        raise ValueError("请将备份保存在附件目录以外")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "snapshot"
        staged.mkdir()
        subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--no-acl",
                        "--file", str(staged / "database.dump")], env=postgres_environment(config), check=True)
        shutil.copy2(APP / "config.json", staged / "config.json")
        # upload_path is relative to the NodeBB checkout when configured.
        shutil.copytree(upload_root, staged / "uploads", symlinks=True)
        package = read_json(APP / "package.json")
        write_json(staged / "manifest.json", {"version": 1, "nodebb": package["version"],
                                               "files": inventory(staged)})
        staged.rename(destination)
    print(f"备份完成：{destination}")


def restore(source, database, destination):
    verify(source)
    check_new_path(destination)
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,50}", database):
        raise ValueError("新数据库名称仅支持小写字母、数字及下划线")
    live_config = read_json(APP / "config.json")
    environment = postgres_environment(live_config)
    if database == environment["PGDATABASE"]:
        raise ValueError("请选择全新的恢复数据库名称")
    config = read_json(source / "config.json")
    # Restore to the operator's current database server. Keep the saved session secret.
    config["postgres"] = {**live_config["postgres"], "database": database}
    config["upload_path"] = str(destination / "uploads")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "restored"
        staged.mkdir()
        shutil.copytree(source / "uploads", staged / "uploads")
        write_json(staged / "config.json", config)
        # createdb fails if the database exists. No existing database can be overwritten.
        owner_env = environment.copy()
        owner_key = ROOT / ".local/cluster-password"
        if environment["PGHOST"] == "127.0.0.1" and environment["PGPORT"] == "55432" and owner_key.exists():
            owner_env.update(PGUSER="forum_owner", PGPASSWORD=owner_key.read_text().strip())
        subprocess.run(["createdb", "--template=template0", "--owner", environment["PGUSER"], database],
                       env=owner_env, check=True)
        try:
            subprocess.run(["pg_restore", "--single-transaction", "--exit-on-error", "--no-owner", "--no-acl",
                            "--dbname", database, str(source / "database.dump")], env=environment, check=True)
            staged.rename(destination)
        except (OSError, subprocess.CalledProcessError):
            # Only this invocation's newly created database is eligible for rollback.
            subprocess.run(["dropdb", database], env=owner_env, check=True)
            raise
    print(f"恢复完成：数据库 {database}，配套配置及附件 {destination}")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("backup", "verify", "restore"):
        command = commands.add_parser(action)
        command.add_argument("folder", type=Path)
        if action == "restore":
            command.add_argument("new_database")
            command.add_argument("new_folder", type=Path)
    args = parser.parse_args()
    if args.command == "backup":
        backup(args.folder.resolve())
    elif args.command == "verify":
        verify(args.folder.resolve())
        print("文件校验通过")
    else:
        restore(args.folder.resolve(), args.new_database, args.new_folder.resolve())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
