'use strict';

const assert = require('node:assert/strict');
const path = require('node:path');
const { createRequire } = require('node:module');
const boards = require('./boards.cjs');
const applyBranding = require('../branding/provision.cjs');

const root = path.resolve(__dirname, '..');
const upstream = path.join(root, 'upstream');
const core = createRequire(path.join(upstream, 'app.js'));
process.chdir(upstream);
process.env.NODE_ENV ||= 'production';
core('./nodebb-global');
core('nconf').argv().env({ separator: '__' });
core('./src/prestart').loadConfig(path.join(upstream, 'config.json'));
core('./src/prestart').setupWinston();

const db = core('./src/database');
const meta = core('./src/meta');
const groups = core('./src/groups');
const categories = core('./src/categories');
const privileges = core('./src/privileges');
const topics = core('./src/topics');
const user = core('./src/user');
const nconf = core('nconf');
const read = ['find', 'read', 'topics:read'];
const participate = [...read, 'topics:create', 'topics:reply', 'topics:tag', 'posts:edit',
  'posts:history', 'posts:delete', 'posts:upvote', 'topics:delete'];
const external = ['guests', 'spiders', 'fediverse'];
const employees = 'registered-users';
const engineers = '研发组';
const editors = '公告编辑';
const state = 'tongpin:provision:v1';

const settings = {
  title: '研发管理论坛',
  description: '面向公司员工的内部交流论坛',
  defaultLang: 'zh-CN',
  autoDetectLang: 0,
  homePageRoute: 'categories',
  homePageTitle: '板块',
  registrationType: 'admin-invite-only',
  privateUploads: 1,
  privateUploadsExtensions: '',
  allowGuestReplyNotifications: 0,
  activitypubEnabled: 0,
  activitypubProbe: 0,
  'feeds:disableSitemap': 1,
  'feeds:disableRSS': 1,
  submitPluginUsage: 0,
  hideEmail: 1,
  minimumPasswordLength: 12,
  postDelay: 2,
  newbiePostDelay: 2,
  initialPostDelay: 0,
  minimumTagLength: 2,
  maximumFileSize: 20480,
  allowedFileExtensions: 'png,jpg,jpeg,webp,gif,pdf,txt,md,csv,docx,pptx,xlsx',
};

function groupPrivileges(names) {
  return names.map(name => 'groups:' + name);
}

async function ensureGroups() {
  for (const [name, description] of [
    [engineers, '研发部门成员，由管理员按部门分配。'],
    [editors, '负责发布和维护公司公告，由管理员指定。'],
  ]) {
    if (!await groups.exists(name)) {
      await groups.create({ name, description, private: 1, hidden: 0, disableJoinRequests: 1 });
    } else if (Number(await groups.getGroupField(name, 'hidden'))) {
      await groups.show(name); // Native invitations can assign visible private groups.
    }
  }
}

async function ensureBoard(board, order) {
  const saved = await db.getObjectField(state, 'cid:' + board.key);
  if (saved && await categories.exists(saved)) return Number(saved);
  // Recover a category created just before an interrupted provisioning run.
  const all = await categories.getAllCidsFromSet('categories:cid');
  const data = await categories.getCategoriesFields(all, ['cid', 'name', 'parentCid']);
  let category = data.find(item => Number(item.parentCid) === 0 && item.name === board.name);
  if (!category) {
    const { name, description, icon, bgColor, color } = board;
    category = await categories.create({ name, description, icon, bgColor, color, order });
  }
  await db.setObjectField(state, 'cid:' + board.key, category.cid);
  return Number(category.cid);
}

async function setPermissions(board, cid) {
  const all = privileges.categories.getGroupPrivilegeList();
  const keys = board.access === 'employees' ? participate : board.access === 'announcements' ? read : [];
  const allowed = groupPrivileges(keys);
  await privileges.categories.rescind(all.filter(key => !allowed.includes(key)), cid, employees);
  if (allowed.length) await privileges.categories.give(allowed, cid, employees);
  if (board.access === 'engineering') {
    // Global tag labels are visible to staff, so department documents use board-local search.
    await privileges.categories.give(groupPrivileges(participate.filter(k => k !== 'topics:tag')), cid, engineers);
  }
  if (board.access === 'announcements') {
    await privileges.categories.give(groupPrivileges([...participate, 'topics:schedule']), cid, editors);
  }
}

async function closeGuestAccess() {
  const all = await categories.getAllCidsFromSet('categories:cid');
  await privileges.global.rescind(privileges.global.getGroupPrivilegeList(), external);
  await privileges.global.rescind(['groups:local:login'], 'banned-users');
  await privileges.global.rescind(['groups:invite', 'groups:group:create'], employees);
  await privileges.global.give(groupPrivileges(['local:login', 'search:content', 'search:users', 'search:tags',
    'view:users', 'view:tags', 'view:groups', 'chat', 'upload:post:image', 'upload:post:file']), employees);
  for (const cid of [...all, -1]) {
    await privileges.categories.rescind(privileges.categories.getGroupPrivilegeList(), cid, external);
  }
}

async function archiveFactoryBoards() {
  const defaults = core('./install/data/categories.json');
  for (const [index, original] of defaults.entries()) {
    const cid = index + 1;
    const name = await categories.getCategoryField(cid, 'name');
    if (name === original.name) await categories.setCategoryField(cid, 'disabled', 1);
  }
}

async function seedGuide(board, cid, uid) {
  const guide = board.guide;
  if (!guide) return;
  const recorded = await db.getObjectField(state, 'tid:' + board.key);
  if (recorded) {
    if (board.key === 'announcements') await renameWelcomeGuide(recorded);
    return Number(recorded); // Keep later edits, unpins and deliberate deletions.
  }
  const ids = await db.getSortedSetRange('cid:' + cid + ':tids:create', 0, -1);
  const pinned = await db.getSortedSetRange('cid:' + cid + ':tids:pinned', 0, -1);
  const existing = await topics.getTopicsFields([...pinned, ...ids], ['tid', 'title', 'uid', 'pinned']);
  let topic = existing.find(item => item.title === guide.title && Number(item.uid) === uid);
  if (!topic) {
    const result = await topics.post({ cid, uid, title: guide.title, content: guide.content, tags: guide.tags });
    topic = result.topicData;
  }
  if (guide.pinned && !Number(topic.pinned)) await topics.tools.pin(topic.tid, uid);
  await db.setObjectField(state, 'tid:' + board.key, topic.tid);
  return Number(topic.tid);
}

async function renameWelcomeGuide(tid) {
  const topic = await topics.getTopicFields(tid, ['mainPid', 'title', 'deleted']);
  if (!topic?.mainPid || topic.deleted) return;
  if (topic.title === '从这里开始使用同频') {
    const title = boards.find(board => board.key === 'announcements').guide.title;
    const slug = core('./src/slugify')(title);
    await topics.setTopicFields(tid, { title, slug: tid + '/' + slug });
  }
  const posts = core('./src/posts');
  const post = await posts.getPostFields(topic.mainPid, ['content', 'sourceContent', 'deleted']);
  if (!post || post.deleted) return;
  for (const field of ['content', 'sourceContent']) {
    if (post[field]?.startsWith('欢迎来到同频。')) {
      await posts.setPostField(topic.mainPid, field, post[field].replace('欢迎来到同频。', '欢迎来到' + settings.title + '。'));
    }
  }
}

async function applySiteName() {
  const name = settings.title;
  const changes = { title: name, browserTitle: name, 'brand:logo:alt': name };
  const sender = meta.config['email:from_name'];
  if (!sender || ['同频', 'NodeBB'].includes(sender)) changes['email:from_name'] = name;
  await meta.configs.setMultiple(changes);
}

async function renameInstalledForum() {
  await applySiteName();
  const widgets = core('./src/widgets');
  const installed = await widgets.getArea('login.tpl', 'header');
  const loginBanner = installed.find(w => w?.data?.['tongpin-id'] === 'nodebb-plugin-tongpin-brand');
  if (loginBanner?.data.html?.includes('同频')) {
    loginBanner.data.html = loginBanner.data.html.replaceAll('同频员工社区', settings.title).replaceAll('同频', settings.title);
    await widgets.setArea({ template: 'login.tpl', location: 'header', widgets: installed });
  }
  const tid = await db.getObjectField(state, 'tid:announcements');
  if (tid) {
    await renameWelcomeGuide(tid);
    await indexGuides([tid]);
  }
  console.log('站点名称已更新为' + settings.title);
}

// The seed command runs before the web server and its asynchronous plugin hooks.
// Prepare only the starter guides here. Later posts use the normal DB Search hooks.
async function indexGuides(tids) {
  const index = core('nodebb-plugin-dbsearch/lib/postgres');
  const chinese = require('../search/library.cjs');
  await index.createIndices('english');
  for (const tid of tids) {
    const topic = await topics.getTopicData(tid);
    if (!topic || Number(topic.deleted)) continue;
    const post = await core('./src/posts').getPostData(topic.mainPid);
    if (!post || Number(post.deleted)) continue;
    for (const [kind, id, content, uid] of [
      ['topic', tid, topic.title, topic.uid],
      ['post', topic.mainPid, post.content, post.uid],
    ]) {
      const result = await chinese.index({ data: [{ content, cid: topic.cid, uid }] });
      await index.searchIndex(kind, result.data, [id]);
    }
  }
}

async function verifyBoard(cid, access) {
  const groupCan = (privilege, group) => groups.isMember(group, 'cid:' + cid + ':privileges:groups:' + privilege);
  for (const visitor of [0, -1, -2]) {
    assert.equal(await privileges.categories.can('topics:read', cid, visitor), false,
      'Visitor unexpectedly has access to board ' + cid);
  }
  const expected = access !== 'engineering';
  assert.equal(await groupCan('topics:read', employees), expected);
  assert.equal(await groupCan('topics:create', employees), access === 'employees');
  if (access === 'engineering') assert.equal(await groupCan('topics:create', engineers), true);
  if (access === 'announcements') assert.equal(await groupCan('topics:create', editors), true);
}

async function main() {
  await db.init();
  await meta.configs.init();
  if (process.argv.includes('--rename-only')) return renameInstalledForum();
  await meta.configs.setMultiple(settings);
  await applySiteName();
  await meta.configs.init();
  await privileges.init();
  const [initialAdmin] = await groups.getMembers('administrators', 0, 0);
  const adminUid = Number(initialAdmin);
  assert.ok(adminUid && await user.isAdministrator(adminUid), 'Initial administrator missing');
  const plugin = 'nodebb-plugin-tongpin-privacy';
  for (const id of [plugin, 'nodebb-plugin-tongpin-search']) {
    if (!await db.isSortedSetMember('plugins:active', id)) {
      await db.sortedSetAdd('plugins:active', await db.sortedSetCard('plugins:active'), id);
    }
  }

  // Web Push subscriptions require a secure application origin.
  if (new URL(nconf.get('url')).protocol !== 'https:') {
    await db.sortedSetRemove('plugins:active', 'nodebb-plugin-web-push');
  }

  await archiveFactoryBoards();
  await ensureGroups();
  const ids = new Map();
  for (const [order, board] of boards.entries()) {
    const cid = await ensureBoard(board, order + 1);
    ids.set(board, cid);
    await setPermissions(board, cid);
  }
  await closeGuestAccess();
  await applyBranding({ db, meta, widgets: core('./src/widgets'), relativePath: nconf.get('relative_path') || '', uploadPath: nconf.get('upload_path') });
  const guides = [];
  for (const [board, cid] of ids) {
    await verifyBoard(cid, board.access);
    const tid = await seedGuide(board, cid, adminUid);
    if (tid) guides.push(tid);
  }
  await indexGuides(guides);
  console.log(settings.title + '初始化完成，已核验 ' + ids.size + ' 个板块的访问策略。');
}

main().then(() => process.exit(0)).catch(error => {
  console.error(error.stack || error);
  process.exit(1);
});
