"""Verify attachment visibility against the disposable acceptance forum."""
import json
import secrets
import time
import urllib.error
import urllib.request


def upload(session, label):
    boundary = 'tongpin-' + secrets.token_hex(16)
    content = f'attachment acceptance: {label}'.encode()
    parts = [
        f'--{boundary}'.encode(),
        f'Content-Disposition: form-data; name="files[]"; filename="{label}.txt"'.encode(),
        b'Content-Type: text/plain',
        b'',
        content,
        f'--{boundary}--'.encode(),
        b'',
    ]
    req = urllib.request.Request(
        session.base + '/api/post/upload',
        data=b'\r\n'.join(parts),
        headers={'Content-Type': 'multipart/form-data; boundary=' + boundary,
                 'User-Agent': 'Mozilla/5.0 TongpinAcceptance',
                 'Origin': session.base, 'Accept': 'application/json',
                 'x-csrf-token': session.csrf},
    )
    with session.opener.open(req, timeout=10) as reply:
        body = json.load(reply)
    return body['response']['images'][0]['url'], content


def download(opener, url, expected, content=None):
    # Post-save and chat-save hooks may complete after the posting request.
    until = time.monotonic() + 3
    while True:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 TongpinAcceptance'})
            with opener.open(req, timeout=10) as reply:
                status, data = reply.status, reply.read()
                if status == 200:
                    assert 'no-store' in reply.headers.get('Cache-Control', ''), 'Attachment cache is public'
        except urllib.error.HTTPError as error:
            status, data = error.code, b''
        if status == expected:
            if content is not None:
                assert data == content, 'Downloaded file differs from uploaded bytes'
            return
        if expected == 200 and status == 403 and time.monotonic() < until:
            time.sleep(.15)
            continue
        raise AssertionError(f'Attachment response was {status}, expected {expected}')


def run(admin, employee, engineer, boards):
    outsiders = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    href, data = upload(admin, 'department-notes')
    url = admin.base + href
    download(outsiders, url, 403)
    download(employee.opener, url, 403)
    admin.call('POST', '/api/v3/topics', {
        'cid': boards['研发工作区'],
        'title': '附件验收 · 部门分享',
        'content': '部门资料仅供研发组访问。\n\n[验收资料](' + href + ')',
    })
    download(engineer.opener, url, 200, data)
    download(employee.opener, url, 403)
    download(outsiders, url, 403)

    chat_href, chat_data = upload(admin, 'room-notes')
    uid = engineer.call('GET', '/api/self')['uid']
    room = admin.call('POST', '/api/v3/chats', {'uids': [uid]})['response']
    admin.call('POST', '/api/v3/chats/' + str(room['roomId']), {
        'message': '[会话资料](' + chat_href + ')',
    })
    download(engineer.opener, admin.base + chat_href, 200, chat_data)
    download(employee.opener, admin.base + chat_href, 403)
    download(outsiders, admin.base + chat_href, 403)
    print('附件验收通过，已覆盖草稿、部门帖子、私聊及匿名下载。')
