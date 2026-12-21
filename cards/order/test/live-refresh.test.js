// The card stays open for days on wall tablets: queue position, menu and beans
// have to follow the app without a page reload.
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { loadCard } = require('./helpers/load-card.cjs');

const { GlpOrderCard } = loadCard();
const ok = (body) => ({ ok: true, status: 200, json: async () => body });

function makeCard(routes) {
  const inst = Object.create(GlpOrderCard.prototype);
  Object.assign(inst, {
    _hass: { user: { id: 'u1' } }, _menu: [{ name: 'Espresso' }], _activeBeans: [],
    _queueEta: null, _selected: null, _menuLoadedAt: Date.now(), calls: [],
  });
  inst._render = () => {};
  inst._fetch = async (path) => {
    inst.calls.push(path);
    const key = Object.keys(routes).find(k => path.startsWith(k));
    return key ? routes[key] : ok({});
  };
  return inst;
}

test('a waiting order reads the queue again with every poll', async () => {
  const queue = { positions: { o1: { position: 2 } } };
  const card = makeCard({ 'api/orders/mine': ok([{ id: 'o1', status: 'pending' }]), 'api/orders/queue-eta': ok(queue) });
  await card._loadStatus();
  assert.deepEqual(card._queueEta, queue);

  card._fetch = async (path) => (path.startsWith('api/orders/mine') ? ok([{ id: 'o1', status: 'pending' }]) : { ok: false, status: 500 });
  await card._loadStatus();
  assert.deepEqual(card._queueEta, queue, 'a failed read keeps the last known queue');
});

test('without an active order the queue is not read', async () => {
  const card = makeCard({ 'api/orders/mine': ok([]) });
  await card._loadStatus();
  assert.ok(!card.calls.includes('api/orders/queue-eta'));
});

test('menu and beans are read again after a minute, not on every poll', async () => {
  const card = makeCard({
    'api/orders/mine': ok([]),
    'api/orders/menu': ok([{ name: 'Filter', useBeans: true }]),
    'api/orders/active-beans': ok([{ id: 3, name: 'Alpha' }]),
  });
  card._selected = 'Espresso';
  await card._loadStatus();
  assert.ok(!card.calls.includes('api/orders/menu'));

  card._menuLoadedAt = Date.now() - 61000;
  await card._loadStatus();
  assert.equal(card._menu[0].name, 'Filter');
  assert.equal(card._activeBeans[0].name, 'Alpha');
  assert.equal(card._selected, null, 'a drink that left the menu is no longer selected');
});

test('a failed menu read keeps the menu on screen', async () => {
  const card = makeCard({ 'api/orders/mine': ok([]), 'api/orders/menu': { ok: false, status: 500 } });
  card._menuLoadedAt = Date.now() - 61000;
  await card._loadStatus();
  assert.equal(card._menu[0].name, 'Espresso');
});
