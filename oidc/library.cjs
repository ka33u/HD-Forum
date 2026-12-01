'use strict';

const fs = require('node:fs/promises');
const path = require('node:path');

const provider = 'tongpin-oidc';
const loginPath = '/auth/' + provider;
const callbackPath = loginPath + '/callback';

function accountsFrom(entries) {
  if (!Array.isArray(entries)) throw new Error('OIDC accounts must be an array');
  const result = new Map();
  for (const entry of entries) {
    if (typeof entry.sub !== 'string' || !entry.sub || result.has(entry.sub) ||
        !Number.isSafeInteger(entry.uid) || entry.uid <= 0) {
      throw new Error('Invalid or duplicate OIDC identity binding');
    }
    result.set(entry.sub, entry.uid);
  }
  return result;
}

// Authenticates only explicitly provisioned subject identifiers at one issuer.
async function createStrategy(clientConfig, callbackURL, resolveAccount) {
  const { Strategy } = await import('openid-client/passport');
  const client = await import('openid-client');
  client.enableNonRepudiationChecks(clientConfig);

  class EmployeeStrategy extends Strategy {
    authorizationRequestParams(req, options) {
      const params = super.authorizationRequestParams(req, options);
      params.set('state', client.randomState());
      params.set('nonce', client.randomNonce());
      return params;
    }
  }
  return new EmployeeStrategy({
    config: clientConfig,
    name: provider,
    sessionKey: provider,
    callbackURL,
    scope: 'openid',
  }, async (tokens, done) => {
    const claims = tokens.claims();
    const uid = claims?.sub && await resolveAccount(claims.sub);
    return uid ? done(null, { uid }) : done(null, false);
  });
}

async function strategies(active) {
  const nconf = nodebb.require('nconf');
  const configFile = process.env.FORUM_OIDC_CONFIG || nconf.get('tongpinOidcFile');
  if (!configFile) return active;
  if (!path.isAbsolute(configFile)) throw new Error('OIDC configuration path must be absolute');
  const settings = JSON.parse(await fs.readFile(configFile, 'utf8'));
  const issuer = new URL(settings.issuer);
  const callback = new URL(nconf.get('url').replace(/\/$/, '') + callbackPath);
  if (issuer.protocol !== 'https:' || callback.protocol !== 'https:') {
    throw new Error('Corporate OIDC requires HTTPS for issuer and forum');
  }
  if (!settings.clientId || !settings.clientSecret) throw new Error('Missing OIDC client configuration');
  const bindings = accountsFrom(settings.accounts);
  const client = await import('openid-client');
  const authMethod = settings.tokenEndpointAuthMethod || 'client_secret_basic';
  const authenticate = {
    client_secret_basic: client.ClientSecretBasic,
    client_secret_post: client.ClientSecretPost,
  }[authMethod];
  if (!['client_secret_basic', 'client_secret_post'].includes(authMethod)) {
    throw new Error('Unsupported OIDC token endpoint authentication method');
  }
  const configuration = await client.discovery(issuer, settings.clientId, settings.clientSecret,
    authenticate(settings.clientSecret));
  const users = nodebb.require('./src/user');
  const strategy = await createStrategy(configuration, callback, async (sub) => {
    const uid = bindings.get(sub);
    if (!uid || !await users.exists(uid) || await users.bans.isBanned(uid)) return null;
    return uid;
  });
  nodebb.require('passport').use(provider, strategy);
  return [...active, {
    name: provider,
    url: loginPath,
    callbackURL: callbackPath,
    // openid-client verifies its own session-bound state, nonce and PKCE challenge.
    checkState: false,
    icons: { normal: 'fa-solid fa-building' },
    labels: { login: 'tongpin-oidc:sign-in', register: 'tongpin-oidc:sign-in' },
  }];
}

module.exports = { strategies, createStrategy, accountsFrom };
