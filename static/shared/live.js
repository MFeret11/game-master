// Shared by the TV and the phones: a WebSocket that never gives up (SPEC §5.1).
//
// - Reconnects by itself with backoff (0.5 s, 1 s, 2 s ... max 5 s).
// - Reconnects at once when the phone wakes up or the Wi-Fi comes back. A phone can wake
//   to a connection that died while it slept but still says it's open: one that has been
//   silent longer than a ping's answer should take is replaced too.
// - Pings every 10 s; a connection that stays silent for 25 s is treated as
//   dead and replaced, which catches Wi-Fi switches the browser misses.
// - Ignores snapshots older than the one on screen.
// - Loads the page again if the game was updated while it was open: a phone keeps its page
//   for hours, and only reconnects when Game Master is closed and opened.

import { addressesChanged } from "/static/shared/addresses.js";

const PING_MS = 10000;
const STALE_MS = 12000;     // on waking: a ping and its answer should have come by now
const DEAD_MS = 25000;

export class Live {
  /** @param {{ onMessage: (msg: import("/static/shared/types").Message) => void, onStatus?: (status: "online" | "offline") => void }} screen */
  constructor({ onMessage, onStatus }) {
    this.onMessage = onMessage;
    this.onStatus = onStatus || (() => {});
    this.version = -1;
    this.attempt = 0;
    this.ws = null;
    this.timer = null;
    this.heartbeat = null;
    this.lastHeard = 0;
    this.app = null;       // which version of the game this page came with
  }

  start() {
    this.open();
    const wake = () => {
      const connecting = this.ws && this.ws.readyState === WebSocket.CONNECTING;
      if (document.visibilityState !== "visible" || connecting) return;
      if (!this.isOpen() || Date.now() - this.lastHeard > STALE_MS) this.reconnectNow();
    };
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("online", () => this.reconnectNow());
    window.addEventListener("pageshow", wake);
    // Leaving the page: say so. Browsers can keep a left page (and its connection) around for a while.
    window.addEventListener("pagehide", () => this.ws?.close());
  }

  // Send a message now. Returns false when offline (nothing is queued).
  send(message) {
    if (!this.isOpen()) return false;
    this.ws.send(JSON.stringify(message));
    return true;
  }

  isOpen() {
    return this.ws && this.ws.readyState === WebSocket.OPEN;
  }

  reconnectNow() {
    clearTimeout(this.timer);
    clearInterval(this.heartbeat);
    this.attempt = 0;
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.close();
    }
    this.open();
  }

  open() {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${scheme}//${location.host}/ws?page=${encodeURIComponent(location.pathname)}`);
    this.ws = ws;
    ws.onopen = () => {
      this.attempt = 0;
      this.lastHeard = Date.now();
      this.onStatus("online");
      clearInterval(this.heartbeat);
      this.heartbeat = setInterval(() => this.beat(), PING_MS);
    };
    ws.onmessage = (e) => {
      this.lastHeard = Date.now();
      const msg = JSON.parse(e.data);
      if (msg.type === "pong") return;
      if (msg.type === "addresses") return addressesChanged();
      if (msg.type === "hello") {
        this.app ??= msg.app;
        if (this.app !== msg.app) return location.reload();
      }
      if (msg.type === "state") {
        if (msg.state.version < this.version) return;
        this.version = msg.state.version;
      }
      this.onMessage(msg);
    };
    ws.onclose = () => {
      clearInterval(this.heartbeat);
      if (this.ws !== ws) return;
      this.onStatus("offline");
      const wait = Math.min(5000, 500 * 2 ** this.attempt++) + Math.random() * 250;
      this.timer = setTimeout(() => this.open(), wait);
    };
  }

  beat() {
    if (!this.isOpen()) return;
    // Not just close(): on a dead connection the browser can take a long time to say it's closed.
    if (Date.now() - this.lastHeard > DEAD_MS) return this.reconnectNow();
    this.ws.send(JSON.stringify({ type: "ping" }));
  }
}

/** The class for a team's name wherever it's drawn big: longer ones are set smaller (up to NAME_MAX in team_names.py). */
export const nameSize = (/** @type {string} */ name) => (name.length > 32 ? " longest" : name.length > 16 ? " long" : "");

// Tiny DOM helper. Text always goes in as text, never as HTML, because names
// come from players' phones.
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === "class") el.className = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}
