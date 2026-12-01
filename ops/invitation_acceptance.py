"""Use a loopback, in-memory SMTP receiver to exercise the native invitation flow."""
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import default
import json
from pathlib import Path
from queue import Queue
import re
import secrets
import socketserver
import subprocess
import threading
import time
import urllib.request


class Mailbox(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(10)
        self.wfile.write(b'220 test.invalid SMTP\r\n')
        while line := self.rfile.readline(8192):
            command = line.split(maxsplit=1)[0].upper()
            if command == b'DATA':
                self.wfile.write(b'354 End with dot\r\n')
                message = bytearray()
                for record in self.rfile:
                    if record == b'.\r\n':
                        break
                    message.extend(record[1:] if record.startswith(b'..') else record)
                self.server.messages.put(bytes(message))
            elif command == b'QUIT':
                self.wfile.write(b'221 Bye\r\n')
                return
            elif command == b'RCPT' and not line.lower().strip().endswith(b'@test.invalid>'):
                self.wfile.write(b'550 Test addresses only\r\n')
                continue
            self.wfile.write(b'250 OK\r\n')


@contextmanager
def mailbox(admin):
    if admin.base != 'http://127.0.0.1:4568':
        raise ValueError('邀请验收要求独立还原实例')
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), Mailbox) as server:
        server.messages = Queue()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            request = urllib.request.Request(admin.base)
            cookies = next(handler.cookiejar for handler in admin.opener.handlers if hasattr(handler, 'cookiejar'))
            cookies.add_cookie_header(request)
            payload = {'base': admin.base, 'cookie': request.get_header('Cookie'), 'csrf': admin.csrf,
                       'port': server.server_address[1]}
            script = Path(__file__).with_name('test-mail-settings.cjs')
            subprocess.run(['node', script], input=json.dumps(payload), text=True, check=True, timeout=15)
            yield server.messages
        finally:
            server.shutdown()
            thread.join(timeout=3)


def run(admin, messages):
    address = 'joined-' + secrets.token_hex(3) + '@test.invalid'
    admin.call('POST', '/api/v3/users/' + str(admin.uid) + '/invites', {
        'emails': address, 'groupsToJoin': ['研发组'],
    })
    deadline = time.monotonic() + 8
    while True:
        mail = BytesParser(policy=default).parsebytes(messages.get(timeout=max(.1, deadline - time.monotonic())))
        if address in str(mail['To']):
            break
        if time.monotonic() >= deadline:
            raise AssertionError('在本机收件箱中未收到邀请')
    text = '\n'.join(part.get_content() for part in mail.walk() if part.get_content_type() in
                     ('text/plain', 'text/html'))
    token = re.search(re.escape(admin.base) + r'/register\?token=([\w-]+)', text)
    assert token, '邀请邮件缺少本机注册链接'
    guest = type(admin)(admin.base)
    password = secrets.token_urlsafe(20) + '9!'
    guest.call('POST', '/register', {'username': address.split('@')[0], 'password': password,
               'password-confirm': password, 'email': address, 'token': token.group(1)})
    if not guest.call('GET', '/api/config')['uid']:
        guest.call('POST', '/register/complete', {'gdpr_agree_data': 'on',
                   'gdpr_agree_email': 'on', 'agree-terms': 'on'})
    config = guest.call('GET', '/api/config')
    assert config['uid'] > 0, '受邀员工未完成注册'
    assert '研发工作区' in {c['name'] for c in guest.call('GET', '/api/categories')['categories']}
    print('通过：本机 SMTP 邀请、员工注册和初始部门权限', flush=True)
