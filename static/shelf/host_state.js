// What the tablet's tabs share: the evening as the server last sent it, and how to change it.

import { h } from "/static/shared/live.js";
import { post } from "/static/shared/post.js";
import { toast } from "/static/shared/toast.js";

export const tablet = {
  /** @type {import("/static/shared/types").Shelf} */
  shelf: null,
  ahead: 0,                // the server's clock, compared to this one (seconds)
};
export const seconds = () => Date.now() / 1000 + tablet.ahead;

let drawPage = () => {};
export const onRedraw = (draw) => { drawPage = draw; };
export const redraw = () => drawPage();

export const btn = (words, act, cls = "", more = {}) => h("button", { type: "button", class: `btn ${cls}`, onclick: act, ...more }, words);

/** Post it, and say what went wrong if it was refused. Resolves to whether it was done. */
export async function tell(path, body) {
  try {
    const reply = await post(path, body);
    if (reply.ok) return true;
    const { error, message } = await reply.json();
    if (error !== "moved_on") toast(message || "That didn't work.");
  } catch { toast("No answer from Gamemaster. Is the Wi-Fi on?"); }
  return false;
}

/** One tap, on the step this page is at: a second one in a hurry does nothing. */
export const send = (action, args = {}) => tell("/api/shelf", { action, at: tablet.shelf.at, ...args });
