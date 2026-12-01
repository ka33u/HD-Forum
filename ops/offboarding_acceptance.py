"""Validate signup boundaries and account revocation on the disposable forum."""
import json
import secrets
import urllib.error
import urllib.request

from snapshot import ROOT, read_json


def bearer_categories(base, token, allowed):
    req = urllib.request.Request(base + '/api/categories', headers={
        'Authorization': 'Bearer ' + token, 'User-Agent': 'Mozilla/5.0 TongpinAcceptance',
        'Accept': 'application/json',
    })
    # A fresh client for each use keeps the token check independent of browser cookies.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        response = opener.open(req, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        if not allowed:
            assert response.code in (401, 403), '停用账号的 token 仍可用'
            return
        assert response.status == 200, '启用账号的 token 无法访问'
        assert '研发工作区' in {item['name'] for item in json.load(response)['categories']}


def run(admin, engineer):
    guest = type(admin)(admin.base)
    username = 'visitor-' + secrets.token_hex(3)
    password = secrets.token_urlsafe(24)
    rejection = guest.call('POST', '/register', {
        'username': username, 'email': username + '@test.invalid', 'password': password,
        'password-confirm': password,
    }, expect=(400,))
    assert 'invite.error-admin-only' in str(rejection), '注册请求未按管理员邀请策略拒绝'
    assert not guest.call('GET', '/api/config')['uid']

    token_request = {'uid': engineer.uid, 'description': '离职验收专用'}
    tokens_path = '/api/v3/admin/tokens'
    result = admin.call('POST', tokens_path, token_request, expect=(200, 401))
    if not (result.get('response') or {}).get('secret'):
        # NodeBB requires a fresh password confirmation before granting a token.
        credentials = read_json(ROOT / '.local/admin.json')
        admin.login(credentials['username'], credentials['password'])
        result = admin.call('POST', tokens_path, token_request)
    token = result['response']['secret']
    assert engineer.call('GET', '/api/self')['uid'] == engineer.uid
    bearer_categories(admin.base, token, allowed=True)

    admin.call('PUT', '/api/v3/users/' + str(engineer.uid) + '/ban',
               {'reason': '临时验收账号停用'})
    engineer.call('GET', '/api/categories', expect=(401, 403))
    bearer_categories(admin.base, token, allowed=False)
    print('通过：邀请制注册、停用账号后回收会话与 API 令牌', flush=True)
