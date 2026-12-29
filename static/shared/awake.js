// Keeps a phone's screen on while a game page is open. Without it the phone falls
// asleep between turns and drops off the Wi-Fi.
//
// Browsers offer a wake lock only to https pages, and this one is plain http on the
// home network. But they also keep the screen on while a video plays, so one plays,
// silent and invisible, behind the page. What counts as "a video playing" differs:
//
//   Android (Chrome's video_wake_lock.cc)    a live stream, or a video filling a fifth of the
//                                            screen. It may be muted, so it starts by itself
//                                            and never pauses the phone's own music.
//   iPhone (WebKit's shouldDisableSleep)     a video with a sound track, not muted and not
//                                            looping. The sound track is silence, and it can
//                                            only start on a touch.
//
// onFail is called if the phone won't play it, so the page can say to change the
// phone's own setting instead.

const isIPhone = /iP(hone|ad|od)/.test(navigator.userAgent) || (/Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const CHECK_MS = 3000;

export function keepAwake(onFail = () => {}) {
  if (window.isSecureContext && navigator.wakeLock) return realWakeLock();
  const video = document.createElement("video");
  video.className = "awake";
  video.setAttribute("aria-hidden", "true");
  Object.assign(video, { muted: true, playsInline: true, disableRemotePlayback: true });
  const canvas = document.createElement("canvas");
  if (!isIPhone && canvas.captureStream) video.srcObject = blankStream(canvas);
  else {
    video.src = "/static/shared/awake.mp4";
    // Not the loop attribute: WebKit lets the phone sleep then. Jump back before the end instead.
    video.addEventListener("timeupdate", () => { if (video.currentTime > video.duration - 8) video.currentTime = 1; });
    try { /** @type {any} */ (navigator).audioSession.type = "ambient"; } catch { /* older iPhones: no way to ask */ }   // don't stop their music
  }
  document.body.prepend(video);

  const play = () => { if (video.paused) video.play().catch(() => {}); };
  play();
  addEventListener("pointerdown", () => {
    if (isIPhone) video.muted = false;
    play();
  });
  document.addEventListener("visibilitychange", play);   // phones stop it while the page is hidden
  addEventListener("pointerdown", () => setTimeout(() => { if (video.paused) onFail(); }, CHECK_MS), { once: true });
}

// A live video of nothing. A stream only sends a frame when the canvas changes, so one pixel keeps changing.
function blankStream(canvas) {
  Object.assign(canvas, { width: 16, height: 16 });
  const paint = canvas.getContext("2d");
  let tick = 0;
  setInterval(() => {
    paint.fillStyle = tick++ % 2 ? "#0e1726" : "#0f1827";
    paint.fillRect(0, 0, 16, 16);
  }, 1000);
  return canvas.captureStream(1);
}

// On https (or this computer itself) browsers have a proper way.
function realWakeLock() {
  const ask = () => { if (document.visibilityState === "visible") navigator.wakeLock.request("screen").catch(() => {}); };
  ask();
  document.addEventListener("visibilitychange", ask);
  addEventListener("pointerdown", ask, { once: true });
}
