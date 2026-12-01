import assert from 'node:assert/strict';
import { createHash, generateKeyPairSync, sign } from 'node:crypto';
import test from 'node:test';
import * as oidc from 'openid-client';
import plugin from './library.cjs';

const issuer = 'https://idp.example.test';
const callback = new URL('https://forum.example.test/auth/tongpin-oidc/callback');
const clientId = 'forum-test';
const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const key = { ...publicKey.export({ format: 'jwk' }), use: 'sig', alg: 'RS256', kid: 'test' };

function token(claims) {
  const part = value => Buffer.from(JSON.stringify(value)).toString('base64url');
  const body = part({ alg: 'RS256', kid: 'test' }) + '.' + part(claims);
  return body + '.' + sign('RSA-SHA256', Buffer.from(body), privateKey).toString('base64url');
}

function step(strategy, url, session) {
  const req = { method: 'GET', protocol: 'https', host: callback.host, url, session };
  return new Promise((resolve, reject) => {
    Object.assign(Object.create(strategy), { redirect: resolve, success: resolve,
      fail: () => resolve(null), error: reject }).authenticate(req, {});
  });
}

async function signIn(sub, resolveAccount) {
  const metadata = { issuer, authorization_endpoint: issuer + '/authorize',
    token_endpoint: issuer + '/token', jwks_uri: issuer + '/keys',
    code_challenge_methods_supported: ['S256'] };
  const config = new oidc.Configuration(metadata, clientId, 'sample-secret');
  let request;
  config[oidc.customFetch] = async (url, options) => {
    if (url === metadata.jwks_uri) return Response.json({ keys: [key] });
    assert.equal(url, metadata.token_endpoint);
    const body = new URLSearchParams(options.body);
    assert.equal(body.get('redirect_uri'), callback.href);
    const challenge = createHash('sha256').update(body.get('code_verifier')).digest('base64url');
    assert.equal(challenge, request.get('code_challenge'));
    const now = Math.floor(Date.now() / 1000);
    return Response.json({ access_token: 'local-test', token_type: 'Bearer', id_token: token({
      iss: issuer, aud: clientId, sub, iat: now, exp: now + 60, nonce: request.get('nonce'),
    }) });
  };
  const strategy = await plugin.createStrategy(config, callback, resolveAccount);
  const session = {};
  request = new URL(await step(strategy, '/auth/tongpin-oidc', session)).searchParams;
  assert.equal(request.get('scope'), 'openid');
  assert.equal(request.get('code_challenge_method'), 'S256');
  assert.ok(request.get('nonce'));
  assert.ok(request.get('state'));
  const url = callback.pathname + '?code=sample&state=' + encodeURIComponent(request.get('state'));
  const identity = await step(strategy, url, session);
  assert.equal(await step(strategy, url, session), null);
  return identity;
}

test('已绑定的员工使用签名身份令牌及 PKCE 完成登录', async () => {
  const bindings = plugin.accountsFrom([{ sub: 'employee-1', uid: 8 }]);
  assert.deepEqual(await signIn('employee-1', sub => bindings.get(sub)), { uid: 8 });
});
test('未分配论坛账号的企业身份无法登录', async () => {
  assert.equal(await signIn('employee-2', () => undefined), null);
});
test('重复的身份绑定拒绝加载', () => {
  assert.throws(() => plugin.accountsFrom([{ sub: 'duplicate', uid: 2 }, { sub: 'duplicate', uid: 3 }]));
});
