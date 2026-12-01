'use strict';

// The ACP saves SMTP transport settings together so NodeBB can reload the transport atomically.
const path = require('node:path');
const { createRequire } = require('node:module');
const core = createRequire(path.resolve(__dirname, '../upstream/app.js'));

async function configure() {
  let input = '';
  for await (const chunk of process.stdin) input += chunk;
  const { base, cookie, csrf, port } = JSON.parse(input);
  if (base !== 'http://127.0.0.1:4568') throw new Error('Expected disposable acceptance instance');
  const socket = core('socket.io-client')(base, {
    path: '/socket.io', extraHeaders: { Cookie: cookie, Origin: base },
    query: { _csrf: csrf }, reconnection: false, timeout: 5000,
  });
  try {
    await new Promise((resolve, reject) => socket.once('connect', resolve).once('connect_error', reject));
    await new Promise((resolve, reject) => {
      socket.timeout(5000).emit('admin.config.setMultiple', {
        'email:smtpTransport:enabled': 1, 'email:smtpTransport:service': 'nodebb-custom-smtp',
        'email:smtpTransport:host': '127.0.0.1', 'email:smtpTransport:port': port,
        'email:smtpTransport:security': 'NONE', 'email:smtpTransport:user': '',
        'email:smtpTransport:pass': '', 'email:smtpTransport:pool': 0,
        'email:from': 'forum@test.invalid',
      }, (timeout, error) => timeout || error ? reject(new Error('SMTP settings failed')) : resolve());
    });
  } finally {
    socket.close();
  }
}
configure().catch(error => { console.error(error.message); process.exitCode = 1; });
