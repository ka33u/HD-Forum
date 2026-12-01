#!/usr/bin/env python3
"""Exercise real employee, department and moderator flows on a restored copy."""
import argparse
import http.cookiejar
import json
from pathlib import Path
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from snapshot import APP, ROOT, read_json

class Session:
    def __init__(self, base):
        self.base = base
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf = self.call("GET", "/api/config")["csrf_token"]

    def call(self, method, path, data=None, expect=(200,)):
        headers = {"User-Agent": "Mozilla/5.0 TongpinAcceptance", "Accept": "application/json",
                   "Origin": self.base, "Content-Type": "application/json"}
        if getattr(self, "csrf", None):
            headers["x-csrf-token"] = self.csrf
        body = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(self.base + path, method=method, data=body, headers=headers)
        try:
            response = self.opener.open(req, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            contents = response.read().decode(errors="replace")
            if response.code not in expect:
                # Show error details only, never the login payload or cookie.
                raise AssertionError(f"{method} {path} -> {response.code}: {contents[:320]}")
            if "application/json" in response.headers.get("Content-Type", ""):
                return json.loads(contents)
            return contents

    def login(self, username, password):
        self.call("POST", "/login", {"username": username, "password": password})
        config = self.call("GET", "/api/config")
        assert config["uid"] > 0, "登录未建立员工会话"
        self.csrf = config["csrf_token"]
        self.uid = config["uid"]
        return self


def new_employee(admin, username):
    password = secrets.token_urlsafe(20) + "1!"
    profile = {"username": username, "password": password, "email": username + "@test.invalid"}
    admin.call("POST", "/api/v3/users", profile)
    return Session(admin.base).login(username, password)


def approved_topic(admin, writer, data):
    queued = writer.call("POST", "/api/v3/topics", data, expect=(202,))["response"]
    assert queued["queued"]
    accepted = admin.call("POST", "/api/v3/posts/queue/" + queued["id"], {})["response"]["post"]
    return {"tid": accepted["tid"], "mainPid": accepted["pid"]}


def search(session, text):
    params = urllib.parse.urlencode({"term": text, "in": "titles"})
    return session.call("GET", "/api/search?" + params)


def verify(config):
    if config["postgres"]["database"] == read_json(APP / "config.json")["postgres"]["database"]:
        raise ValueError("验收会创建测试帖子，请使用单独的还原库")
    if config["url"] != "http://127.0.0.1:4568":
        raise ValueError("验收实例必须位于本机独立端口 4568")
    guest = Session(config["url"])
    guest.call("GET", "/api/categories", expect=(401, 403))
    credentials = read_json(ROOT / ".local/admin.json")
    admin = Session(config["url"]).login(credentials["username"], credentials["password"])
    from invitation_acceptance import mailbox
    with mailbox(admin) as messages:
        verify_employees(admin, messages)


def verify_employees(admin, messages):
    names = {c["name"]: c["cid"] for c in admin.call("GET", "/api/categories")["categories"]}
    group = urllib.parse.quote("研发组")
    suffix = secrets.token_hex(3)
    employee = new_employee(admin, "staff-" + suffix)
    engineer = new_employee(admin, "eng-" + suffix)
    admin.call("PUT", f"/api/v3/groups/{group}/membership/{engineer.uid}", {})
    employee_boards = employee.call("GET", "/api/categories")["categories"]
    assert all(c["cid"] != names["研发工作区"] for c in employee_boards)
    assert any(c["cid"] == names["研发工作区"] for c in engineer.call("GET", "/api/categories")["categories"])
    print("通过：员工登录、部门分组和板块可见性", flush=True)
    post = {"title": "验收工作记录 " + suffix, "content": "记录部门协作流程和实际验收结果。"}
    employee.call("POST", "/api/v3/topics", dict(post, cid=names["公司公告"]), expect=(403,))
    hidden = approved_topic(admin, engineer, dict(post, title="部门专属讨论 " + suffix,
        cid=names["研发工作区"]))
    employee.call("GET", "/api/v3/topics/" + str(hidden["tid"]), expect=(403, 404))
    assert not search(employee, "部门专属讨论")["matchCount"]
    topic = approved_topic(admin, employee, dict(post, cid=names["综合讨论"]))
    tid = topic["tid"]
    pid = topic["mainPid"]
    root = f"/api/v3/topics/{tid}"
    time.sleep(2.2)
    reply = engineer.call("POST", root, {"content": "已根据讨论完成跨部门验证，附上验收结果。"})["response"]
    if reply.get("queued"):
        admin.call("POST", "/api/v3/posts/queue/" + reply["id"], {})
    engineer.call("PUT", root + "/follow", {})
    engineer.call("PUT", f"/api/v3/posts/{pid}/bookmark", {})
    engineer.call("PUT", f"/api/v3/posts/{pid}/vote", {"delta": 1})
    assert search(employee, "验收工作")["matchCount"] > 0
    assert search(employee, "项目复盘")["matchCount"] > 0
    print("通过：发帖、回帖、关注、收藏、赞同和中文检索", flush=True)
    engineer.call("POST", "/api/v3/flags", {"type": "post", "id": pid, "reason": "请版主核查这条验收记录。"})
    flags = admin.call("GET", "/api/flags")["flags"]
    flag = next(f for f in flags if str(f["targetId"]) == str(pid))
    admin.call("PUT", "/api/v3/flags/" + str(flag["flagId"]), {"state": "resolved"})
    admin.call("PUT", root + "/lock", {})
    employee.call("POST", root, {"content": "主题锁定后普通员工不能继续回复。"}, expect=(400, 403))
    print("通过：举报、版主结案与锁帖", flush=True)
    from attachment_acceptance import run
    run(admin, employee, engineer, names)
    print("通过：附件上传与按板块授权下载", flush=True)
    from invitation_acceptance import run as verify_invitation
    verify_invitation(admin, messages)
    from offboarding_acceptance import run as verify_offboarding
    verify_offboarding(admin, engineer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("restored_config", type=Path)
    verify(read_json(parser.parse_args().restored_config))
