"""Run an isolated, loopback-only NodeBB installation from its pinned release."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
UPSTREAM = ROOT / "upstream"
CLUSTER = LOCAL / "postgres"
ADMIN = LOCAL / "admin.json"
CONFIG = UPSTREAM / "config.json"
PG_HOST = "127.0.0.1"
PG_PORT = "55432"
WEB_PORT = "4567"
URL = f"http://127.0.0.1:{WEB_PORT}"
# Official release tag points to 9df08d2c0987fdce6047992e4274cb2cbfd1948d.
VERSION = "v4.16.9"
ARCHIVE = LOCAL / f"nodebb-{VERSION[1:]}.tar.gz"
SOURCE = f"https://codeload.github.com/NodeBB/NodeBB/tar.gz/refs/tags/{VERSION}"
DIGEST = "36c25ec06fadd195a8d1cb4d2fd84e623d465914f269099e76af0dc5e9e83db2"


def run(args, **options):
    return subprocess.run([str(x) for x in args], check=True, **options)


def private_file(path, initial):
    """Create once, retain credentials across retries and restarts."""
    if not path.exists():
        with path.open("x", encoding="utf-8") as stream:
            stream.write(initial)
    path.chmod(0o600)
    return path.read_text().strip()


def pg_running():
    return subprocess.run(["pg_ctl", "-D", CLUSTER, "status"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def database():
    """Never borrow another service that happens to share our configured port."""
    superpass = private_file(LOCAL / "cluster-password", secrets.token_hex(32))
    apppass = private_file(LOCAL / "app-password", secrets.token_hex(32))
    if not (CLUSTER / "PG_VERSION").is_file():
        run(["initdb", "-D", CLUSTER, "-U", "forum_owner", "--encoding=UTF8", "--locale=C",
             "--auth=scram-sha-256", "--pwfile", LOCAL / "cluster-password"])
        with (CLUSTER / "postgresql.auto.conf").open("a") as f:
            f.write("\nlisten_addresses = '127.0.0.1'\nport = " + PG_PORT +
                    "\nunix_socket_directories = ''\nlogging_collector = off\n")
    if not pg_running():
        run(["pg_ctl", "-D", CLUSTER, "-l", LOCAL / "postgres.log", "-w", "start"])
    adminenv = {**os.environ, "PGPASSWORD": superpass}
    psql = ["psql", "-X", "--no-password", "--quiet", "--tuples-only", "--no-align",
            "-h", PG_HOST, "-p", PG_PORT, "-U", "forum_owner", "-d", "postgres",
            "--set", "ON_ERROR_STOP=1"]

    def sql(statement):
        return run(psql, input=statement, text=True, capture_output=True, env=adminenv).stdout.strip()

    if sql("SELECT 1 FROM pg_roles WHERE rolname='forum_app'") != "1":
        # apppass is a locally generated hexadecimal secret.
        if not all(ch in "0123456789abcdef" for ch in apppass):
            raise ValueError("Invalid app-password format")
        sql(f"CREATE ROLE forum_app LOGIN PASSWORD '{apppass}'")
    if sql("SELECT 1 FROM pg_database WHERE datname='internal_forum'") != "1":
        sql("CREATE DATABASE internal_forum OWNER forum_app")
    return apppass


def source_and_dependencies():
    if not (LOCAL / ("source-" + VERSION)).is_file() or not (UPSTREAM / "nodebb").is_file():
        if not ARCHIVE.is_file() or hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() != DIGEST:
            bundled = ROOT / "vendor" / ARCHIVE.name
            if bundled.is_file() and hashlib.sha256(bundled.read_bytes()).hexdigest() == DIGEST:
                shutil.copyfile(bundled, ARCHIVE)
            else:
                run(["curl", "-L", "--fail", "--retry", "3", SOURCE, "-o", ARCHIVE])
        if hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() != DIGEST:
            raise RuntimeError("NodeBB 发布包 SHA-256 校验失败")
        UPSTREAM.mkdir(exist_ok=True)
        run(["tar", "-xzf", ARCHIVE, "-C", UPSTREAM, "--strip-components=1"])
        (LOCAL / ("source-" + VERSION)).touch()
    manifest = json.loads((UPSTREAM / "install/package.json").read_text())
    if manifest["version"] != VERSION[1:]:
        raise RuntimeError("upstream 版本与本项目不匹配")
    if not (UPSTREAM / "package.json").exists():
        shutil.copyfile(UPSTREAM / "install/package.json", UPSTREAM / "package.json")
    locked = ROOT / "dependencies.lock.json"
    fingerprint = hashlib.sha256(locked.read_bytes()).hexdigest()
    installed = LOCAL / "deps-ok"
    if (not installed.exists() or installed.read_text() != fingerprint
            or not (UPSTREAM / "node_modules/nconf").exists()):
        # npm ci replaces node_modules, including any optional local plugin links.
        oidc_link = UPSTREAM / "node_modules/nodebb-plugin-tongpin-oidc"
        restore_oidc_link = LOCAL / "restore-oidc-link"
        if oidc_link.is_symlink() and oidc_link.resolve() == ROOT / "oidc":
            restore_oidc_link.touch()
        shutil.copyfile(locked, UPSTREAM / "package-lock.json")
        run(["npm", "ci", "--omit=dev", "--no-fund", "--no-audit",
             "--registry=https://registry.npmjs.org"], cwd=UPSTREAM)
        if restore_oidc_link.exists():
            oidc_link.symlink_to(ROOT / "oidc", target_is_directory=True)
            restore_oidc_link.unlink()
        installed.write_text(fingerprint)
    for name, folder in (("brand", "branding"), ("privacy", "privacy"), ("search", "search")):
        plugin = UPSTREAM / "node_modules" / f"nodebb-plugin-tongpin-{name}"
        relative = Path("../..") / folder
        if plugin.is_symlink() and os.readlink(plugin) == str(ROOT / folder):
            new_link = plugin.with_name(plugin.name + ".new")
            new_link.symlink_to(relative, target_is_directory=True)
            new_link.replace(plugin)
        elif not plugin.is_symlink():
            plugin.symlink_to(relative, target_is_directory=True)


def nodebb(*args, **options):
    return run([UPSTREAM / "nodebb", *args], cwd=UPSTREAM, **options)


def install_database(apppass):
    finished = LOCAL / "native-setup-ok"
    admin = json.loads(private_file(ADMIN, json.dumps({
        "username": "forumadmin", "password": secrets.token_urlsafe(24) + "9a!",
        "email": "forumadmin@intranet.invalid",
    }, indent=2) + "\n"))
    if not finished.exists():
        # Passwords travel in the child's environment, never command-line arguments.
        env = {**os.environ, "NODEBB_ADMIN_USERNAME": admin["username"],
               "NODEBB_ADMIN_PASSWORD": admin["password"], "NODEBB_ADMIN_EMAIL": admin["email"],
               "NODEBB_DB": "postgres", "NODEBB_DB_HOST": PG_HOST, "NODEBB_DB_PORT": PG_PORT,
               "NODEBB_DB_USER": "forum_app", "NODEBB_DB_PASSWORD": apppass,
               "NODEBB_DB_NAME": "internal_forum", "NODEBB_URL": URL, "NODEBB_PORT": WEB_PORT}
        nodebb("setup", '{"submitPluginUsage":"no","trust_proxy":false}', "--skip-build", env=env)
        if not CONFIG.is_file():
            raise RuntimeError("NodeBB 初始化未生成 config.json")
        finished.touch()
    config = json.loads(CONFIG.read_text())
    config.update({"bind_address": "127.0.0.1", "trust_proxy": False})
    replacement = CONFIG.with_suffix(".new")
    replacement.write_text(json.dumps(config, indent=2) + "\n")
    replacement.replace(CONFIG)
    CONFIG.chmod(0o600)


def setup():
    if responding():
        raise RuntimeError("安装前请运行 ./forum stop-web")
    (LOCAL / "ready").unlink(missing_ok=True)
    source_and_dependencies()
    install_database(database())
    run(["node", ROOT / "scripts/provision.cjs"], cwd=UPSTREAM)
    nodebb("build")
    (LOCAL / "ready").touch()
    print("安装完成。运行 ./forum start。", flush=True)


def responding():
    try:
        with urllib.request.urlopen(URL + "/api/config", timeout=2) as response:
            config = json.load(response)
            return response.status == 200 and isinstance(config, dict) and "csrf_token" in config
    except (OSError, TimeoutError, ValueError):
        return False


def start():
    if not (LOCAL / "ready").is_file() or not CONFIG.exists():
        raise RuntimeError("请先运行 ./forum setup 完成初始化和权限设置")
    database()
    nodebb("start")
    for _ in range(75):
        if responding():
            print("论坛已在 " + URL + " 就绪。")
            return
        time.sleep(1)
    raise RuntimeError("论坛未在限定时间就绪。请检查 upstream/logs/output.log")


def stop_web():
    if CONFIG.is_file():
        nodebb("stop")
        for _ in range(30):
            if not (UPSTREAM / "pidfile").exists() and not responding():
                return
            time.sleep(1)
        raise RuntimeError("论坛仍在运行，请检查 upstream/logs/output.log")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("setup", "start", "start-db", "stop", "stop-web", "status"))
    command = parser.parse_args().command
    os.umask(0o077)
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    if command == "status":
        print("PostgreSQL", "已启动" if pg_running() else "已停止")
        print("NodeBB", URL if responding() else "未就绪")
        return
    with (LOCAL / "lifecycle.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if command == "setup":
            setup()
        elif command == "start-db":
            database()
            print("PostgreSQL 已在 127.0.0.1:" + PG_PORT + " 就绪。")
        elif command == "start":
            start()
        else:
            stop_web()
            if command == "stop" and pg_running():
                run(["pg_ctl", "-D", CLUSTER, "-w", "-m", "fast", "stop"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
