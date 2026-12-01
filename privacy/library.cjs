'use strict';

const crypto = require('node:crypto');
const path = require('node:path');
const db = nodebb.require('./src/database');
const posts = nodebb.require('./src/posts');
const messaging = nodebb.require('./src/messaging');
const privileges = nodebb.require('./src/privileges');
const user = nodebb.require('./src/user');

const md5 = value => crypto.createHash('md5').update(value).digest('hex');
const uploadPrefix = '/assets/uploads/files/';
const extensionSuffix = /-resized(?=\.[a-z0-9]+$)/i;

exports.newCategory = async function (payload) {
  payload.guestPrivileges = [];
  return payload;
};

exports.closeNewCategory = async function ({ category }) {
  // Core gives the same defaults to registered users and its remote pseudo-group.
  // Cloning a board can also copy old privileges after the category.create filter.
  await privileges.categories.rescind(privileges.categories.getGroupPrivilegeList(), category.cid,
    ['guests', 'spiders', 'fediverse']);
};

// Reset links and reconnect checks also run on the signed-out login screen.
const guestSocketActions = new Set(['user.reset.send', 'user.reset.commit', 'meta.reconnected', 'meta.rooms.leaveCurrent']);
exports.allowGuestSocket = async function (payload) {
  const event = payload.caller?.socket?.event;
  if (event && !(payload.caller.uid > 0) && !guestSocketActions.has(event)) {
    throw new Error('[[error:not-logged-in]]');
  }
  return payload;
};

function fileInMessage(content) {
  const result = new Set();
  for (const match of String(content || '').matchAll(/\/assets\/uploads(\/files\/[^\s)"'<>?#]+)/g)) {
    try {
      const key = decodeURIComponent(match[1]).replace(extensionSuffix, '');
      result.add(key);
    } catch { /* A malformed text link grants no file permissions. */ }
  }
  return result;
}

exports.indexMessage = async function ({ message }) {
  const files = fileInMessage(message.content);
  for (const filename of files) {
    const key = 'upload:' + md5(filename);
    const owner = await db.getObjectField(key, 'uid');
    if (owner && String(owner) === String(message.fromuid)) {
      await db.setAdd(key + ':tongpin:mids', message.mid);
    }
  }
};

async function canReadAttachment(filename, uid) {
  if (!uid || Number(uid) < 1) return false;
  if (await user.isAdministrator(uid)) return true;
  const basePath = filename.replace(extensionSuffix, '');
  const key = 'upload:' + md5(basePath);
  const owner = await db.getObjectField(key, 'uid');
  if (!owner) return false;

  // Sharing another person's URL does not turn a private upload into a public file.
  const references = await db.getSortedSetRange(key + ':pids', 0, -1);
  const sources = await posts.getPostsFields(references, ['pid', 'uid']);
  const owned = sources.filter(post => String(post.uid) === String(owner)).map(post => post.pid);
  if (owned.length) {
    const visible = await privileges.posts.filter('topics:read', owned, uid);
    if (visible.length && (await privileges.posts.filter('read', visible, uid)).length) return true;
  }

  const mids = await db.getSetMembers(key + ':tongpin:mids');
  for (const mid of mids) {
    const message = await messaging.getMessageFields(mid, ['mid', 'fromuid', 'roomId', 'content', 'deleted']);
    if (!message.roomId || Number(message.deleted) || String(message.fromuid) !== String(owner)) continue;
    if (fileInMessage(message.content).has(basePath) && await messaging.canViewMessage(mid, message.roomId, uid)) return true;
  }
  // An unposted file must remain available to its uploader in the composer.
  return !owned.length && !mids.length && String(uid) === String(owner);
}

exports.revokeCredentials = async function ({ uid }) {
  nodebb.require('./src/socket.io').server?.in('uid_' + uid).disconnectSockets(true);
  const api = nodebb.require('./src/api');
  const tokens = await db.getSortedSetRangeByScore('tokens:uid', 0, -1, uid, uid);
  await Promise.all(tokens.map(token => api.utils.tokens.delete(token)));
  await user.auth.revokeAllSessions(uid);
};

async function checkTokenAccount(req, res, next) {
  const match = /^Bearer\s+(\S+)$/i.exec(req.headers.authorization || '');
  if (!match) return next();
  const token = await nodebb.require('./src/api').utils.tokens.get(match[1]);
  if (!token) return res.status(401).json({ error: 'API 凭据无效' });
  const uid = token.uid || req.body?._uid || req.query?._uid;
  if (uid && await user.bans.isBanned(uid)) {
    return res.status(403).json({ error: '此账号已停用' });
  }
  return next();
}

exports.mount = async function ({ router, middleware }) {
  router.use((req, res, next) => checkTokenAccount(req, res, next).catch(next));
  // The default home route is internally rewritten to /categories before plugin routes run.
  // Use the native token middleware for clients that authenticate without a browser session.
  const staffRoute = /^\/(?:api\/)?(?:categories|category|topics?|post|posts|user|users|group|groups|tags|recent|popular|top|unread|search|compose|flags|post-queue|registration-queue|world|admin|v3)(?:\/|$)/i;
  router.get(staffRoute, middleware.authenticateRequest, (req, res, next) => {
    if (req.uid > 0) return next();
    res.set('Cache-Control', 'private, no-store');
    if (/^\/api\//i.test(req.path)) return res.status(401).json({ error: '请先登录' });
    const prefix = nodebb.require('nconf').get('relative_path') || '';
    return res.redirect(prefix + '/login');
  });
  router.get(/^\/(?:\.well-known\/(?:webfinger|nodeinfo|host-meta)|nodeinfo)(?:[./]|$)/i,
    (_req, res) => res.sendStatus(404));
  router.get('/robots.txt', (req, res) => res.type('text/plain').send('User-agent: *\nDisallow: /\n'));
  router.use((req, res, next) => {
    let requestPath;
    try {
      requestPath = path.posix.normalize(decodeURIComponent(req.path).replaceAll('\\', '/'));
    } catch {
      return res.sendStatus(400);
    }
    const lower = requestPath.toLowerCase();
    if (lower.startsWith('/assets/uploads/') && !lower.startsWith('/assets/uploads/system/') && !(req.uid > 0)) {
      res.set('Cache-Control', 'private, no-store');
      return res.sendStatus(403);
    }
    if (!lower.startsWith(uploadPrefix)) return next();
    res.set('Cache-Control', 'private, no-store');
    res.vary('Cookie');
    const filename = '/files/' + requestPath.slice(uploadPrefix.length);
    canReadAttachment(filename, req.uid)
      .then(allowed => allowed ? next() : res.sendStatus(403))
      .catch(next);
  });
};
