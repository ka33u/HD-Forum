#!/usr/bin/env python3
"""Replay forum acceptance on a temporary restoration of an initial snapshot."""
import argparse
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

import acceptance
from snapshot import APP, ROOT, read_json, restore, write_json


def main(snapshot, baseline=False):
    port = 4569 if baseline else 4568
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    database = "internal_forum_verify_" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory(dir=ROOT / ".local", prefix="verify-") as tmp:
        restored = Path(tmp) / "restored"
        restore(snapshot, database, restored)
        config_file = restored / "config.json"
        config = read_json(config_file)
        config.update(url=f"http://127.0.0.1:{port}", port=port, bind_address="127.0.0.1",
                      secret=secrets.token_hex(32), jobsDisabled=True, sessionKey="tongpin.verify.sid")
        write_json(config_file, config)
        log = Path(tmp) / "verify.log"
        env = {**os.environ, "NODE_ENV": "production"}
        try:
            with log.open("w") as output:
                process = subprocess.Popen(["node", "app.js", "--config", config_file],
                    cwd=APP, env=env, stdout=output, stderr=subprocess.STDOUT)
                try:
                    for _ in range(100):
                        if process.poll() is not None:
                            raise RuntimeError("还原实例启动失败")
                        try:
                            with urllib.request.urlopen(config["url"] + "/sping", timeout=1) as reply:
                                if reply.read() == b"healthy":
                                    break
                        except OSError:
                            time.sleep(0.3)
                    else:
                        raise RuntimeError("还原实例未就绪")
                    if baseline:
                        from read_baseline import verify
                        verify(config)
                    else:
                        acceptance.verify(config)
                finally:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        finally:
            # Only the random database successfully created by restore above is disposable.
            pg = config["postgres"]
            owner_env = dict(os.environ, PGPASSWORD=(ROOT / ".local/cluster-password").read_text().strip())
            subprocess.run(["dropdb", "--host", pg["host"], "--port", str(pg["port"]),
                            "--username", "forum_owner", database], env=owner_env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--baseline", action="store_true", help="在独立副本测试八个员工会话的读请求")
    args = parser.parse_args()
    main(args.snapshot, args.baseline)
