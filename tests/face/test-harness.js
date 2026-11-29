/**
 * SPROUT — headless test harness
 * ---------------------------------------------------------------------------
 * A minimal DOM + WebSocket stub that lets the real engine (emotions.js,
 * animations.js, integration.js) run under plain Node, with no browser and
 * no dependencies.
 *
 * Used by:
 *   api-check.js     — API / emotion / parameter / rendering / message checks
 *   backend-check.js — live end-to-end test against the real FastAPI backend
 *
 * The stub only implements the DOM surface the engine actually touches, so if
 * the engine starts using a new API this harness throws instead of silently
 * passing.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const HERE = __dirname;
const FILES = ['emotions.js', 'animations.js', 'integration.js'];

/* ------------------------------------------------------------------ */
/* DOM stub                                                            */
/* ------------------------------------------------------------------ */
function makeElement(id) {
  const attrs = new Map();
  const classes = new Set();
  const el = {
    id: id || '',
    tagName: 'DIV',
    className: '',
    textContent: '',
    style: { setProperty() {}, removeProperty() {}, cssText: '' },
    dataset: {},
    children: [],
    parentNode: null,
    classList: {
      add: (c) => classes.add(c),
      remove: (c) => classes.delete(c),
      contains: (c) => classes.has(c),
      toggle: (c, force) => {
        if (force === undefined) { classes.has(c) ? classes.delete(c) : classes.add(c); }
        else if (force) classes.add(c); else classes.delete(c);
        return classes.has(c);
      }
    },
    getAttribute: (k) => (attrs.has(k) ? attrs.get(k) : null),
    setAttribute: (k, v) => { attrs.set(k, String(v)); },
    removeAttribute: (k) => { attrs.delete(k); },
    hasAttribute: (k) => attrs.has(k),
    appendChild: (c) => { el.children.push(c); c.parentNode = el; return c; },
    removeChild: (c) => { el.children = el.children.filter((x) => x !== c); return c; },
    addEventListener() {}, removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 0, height: 0 }),
    getBBox: () => ({ x: 0, y: 0, width: 0, height: 0 }),
    focus() {}, blur() {}, click() {}, contains: () => false
  };
  return el;
}

function makeDocument() {
  const cache = new Map();
  return {
    readyState: 'complete',
    documentElement: makeElement('html'),
    body: makeElement('body'),
    getElementById(id) {
      if (!cache.has(id)) cache.set(id, makeElement(id));
      return cache.get(id);
    },
    createElement: (tag) => { const e = makeElement(''); e.tagName = String(tag).toUpperCase(); return e; },
    createElementNS: (ns, tag) => { const e = makeElement(''); e.tagName = String(tag); return e; },
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {}, removeEventListener() {}
  };
}

/* ------------------------------------------------------------------ */
/* Sandbox                                                             */
/* ------------------------------------------------------------------ */
/**
 * @param {object} opts
 * @param {string} [opts.search]  value for window.location.search (deep links)
 * @param {boolean} [opts.realSocket] use the platform's real WebSocket
 * @returns {{sandbox, frames, sockets, doc, advance}}
 */
function makeSandbox(opts = {}) {
  const rafQueue = [];
  const sockets = [];
  let virtualNow = 0;

  /* A scripted stand-in for a real WebSocket connection. */
  class MockWebSocket {
    constructor(url) {
      this.url = url;
      this.readyState = 1;              // OPEN
      this.sent = [];
      sockets.push(this);
    }
    send(payload) { this.sent.push(payload); }
    close() { this.readyState = 3; }
  }
  MockWebSocket.OPEN = 1;
  MockWebSocket.CLOSED = 3;

  const sandbox = {
    console,
    setTimeout, clearTimeout, setInterval, clearInterval,
    URLSearchParams,
    performance: { now: () => virtualNow },
    Math, Date, JSON, Number, String, Object, Array, Boolean, Error, Set, Map,
    isNaN, parseFloat, parseInt,
    HTMLMediaElement: class HTMLMediaElement {},
    WebSocket: opts.realSocket ? globalThis.WebSocket : MockWebSocket
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  sandbox.document = makeDocument();
  sandbox.location = { search: opts.search || '', href: 'http://localhost/' + (opts.search || '') };
  sandbox.requestAnimationFrame = (cb) => { rafQueue.push(cb); return rafQueue.length; };
  sandbox.cancelAnimationFrame = () => {};
  sandbox.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });

  vm.createContext(sandbox);

  FILES.forEach((file) => {
    const code = fs.readFileSync(path.join(HERE, file), 'utf8');
    vm.runInContext(code, sandbox, { filename: file });
  });

  /** Advance the virtual clock and flush animation frames. */
  function frames(count, dtMs = 16) {
    for (let i = 0; i < count; i++) {
      virtualNow += dtMs;
      const due = rafQueue.splice(0, rafQueue.length);
      due.forEach((cb) => cb(virtualNow));
    }
  }

  /** Push the virtual clock forward without flushing frames (real time). */
  function advance(ms) { virtualNow += ms; }

  return { sandbox, frames, advance, sockets, doc: sandbox.document };
}

module.exports = { makeSandbox, makeDocument, makeElement };
