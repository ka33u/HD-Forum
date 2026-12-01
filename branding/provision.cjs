'use strict';

const fs = require('node:fs/promises');
const { COPYFILE_EXCL } = require('node:fs').constants;
const path = require('node:path');

const brandId = 'nodebb-plugin-tongpin-brand';

async function installWidget(widgets, template, location, data) {
  const installed = await widgets.getArea(template, location);
  const widget = {
    widget: 'html',
    data: {
      'tongpin-id': brandId,
      title: '',
      container: '',
      groups: [],
      groupsHideFrom: [],
      ...data,
    },
  };
  await widgets.setArea({
    template,
    location,
    widgets: [widget, ...installed.filter(item => item?.data?.['tongpin-id'] !== brandId)],
  });
}

module.exports = async function provisionBrand({ db, meta, widgets, relativePath = '', uploadPath }) {
  for (const plugin of ['nodebb-widget-essentials', brandId]) {
    if (!await db.isSortedSetMember('plugins:active', plugin)) {
      const order = await db.sortedSetCard('plugins:active');
      await db.sortedSetAdd('plugins:active', order, plugin);
    }
  }
  const assetRoot = relativePath.replace(/\/$/, '') + '/assets/plugins/' + brandId + '/static';
  if (uploadPath) {
    const system = path.join(uploadPath, 'system');
    await fs.mkdir(system, { recursive: true });
    try {
      await fs.copyFile(path.join(__dirname, 'public/mark-email.png'), path.join(system, 'site-logo-x50.png'), COPYFILE_EXCL);
    } catch (error) {
      if (error.code !== 'EEXIST') throw error;
    }
  }
  await meta.configs.setMultiple({
    'brand:logo': assetRoot + '/mark.png',
    'brand:logo:alt': '研发管理论坛',
    'brand:favicon': assetRoot + '/favicon.ico',
    showSiteTitle: 1,
    themeColor: '#183eac',
  });
  await installWidget(widgets, 'login.tpl', 'header', {
    html: await fs.readFile(path.join(__dirname, 'login.html'), 'utf8'),
  });
  await installWidget(widgets, 'categories.tpl', 'header', {
    html: await fs.readFile(path.join(__dirname, 'home.html'), 'utf8'),
    groups: ['registered-users'],
  });
  await installWidget(widgets, 'global', 'brand-header', {
    html: await fs.readFile(path.join(__dirname, 'search.html'), 'utf8'),
    groups: ['registered-users'],
  });
};
