"""Renders the game's jingles and sounds to WAV files, to listen to them without the TV.

    .venv/bin/python tools/render_sounds.py [out-folder]

Runs static/shared/sounds.js in headless Chromium with an offline audio context (it
renders as fast as it can instead of playing), and saves one file per jingle or
sound, with its peak and its loudness (RMS, the average level) printed beside it.
"""

from __future__ import annotations

import base64
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Browser, Page, Server, free_port  # noqa: E402

SONGS = ["start", "right", "rightToo", "champion"]
# The everyday sounds (the sounds object in sounds.js) worth hearing on their own.
SOUNDS = ["buzz", "right", "wrong", "ding", "strike", "timeUp", "doubleTrouble", "final", "title", "crickets"]
SECONDS = 7          # long enough for the longest jingle and its ring-out
RATE = 44100

RENDER = """
(async (name, kind) => {
  let offline;
  window.AudioContext = function () { offline = new OfflineAudioContext(1, %d * %d, %d); return offline; };
  const m = await import('/static/shared/sounds.js?' + kind + '-' + name);
  if (kind === 'jingle') m.jingle(name); else m.sounds[name]();
  const data = (await offline.startRendering()).getChannelData(0);
  const peak = data.reduce((p, v) => Math.max(p, Math.abs(v)), 0);
  let sum = 0, n = 0;
  for (const v of data) if (Math.abs(v) > 1e-4) { sum += v * v; n++; }
  const rms = Math.sqrt(sum / Math.max(n, 1));
  const pcm = new Int16Array(data.length);
  for (let i = 0; i < data.length; i++) pcm[i] = Math.max(-1, Math.min(1, data[i])) * 32767;
  const bytes = new Uint8Array(pcm.buffer);
  let text = ''; for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return JSON.stringify({ peak, rms, pcm: btoa(text) });
})
""" % (SECONDS, RATE, RATE)


def wav(pcm: bytes) -> bytes:
    import struct
    header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(pcm), b"WAVE", b"fmt ", 16, 1, 1, RATE,
                         RATE * 2, 2, 16, b"data", len(pcm))
    return header + pcm


def main() -> int:
    import json
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sounds-out")
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    (tmp / "data").mkdir()
    server = Server(free_port(), tmp / "data")
    server.start()
    browser = Browser("chromium", free_port(), tmp)
    try:
        page = Page(browser, f"{server.base}/static/buzz/buzz.html")
        time.sleep(1)
        for kind, names in (("jingle", SONGS), ("sound", SOUNDS)):
            for name in names:
                result = json.loads(page.js(f"{RENDER}({json.dumps(name)}, {json.dumps(kind)})"))
                file = f"{name}.wav" if kind == "jingle" else f"sound-{name}.wav"
                (out / file).write_bytes(wav(base64.b64decode(result["pcm"])))
                print(f"{file:24} peak {result['peak']:.2f}  rms {result['rms']:.3f}"
                      + ("  (CLIPS)" if result["peak"] > 1 else ""))
    finally:
        browser.close()
        server.stop()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
