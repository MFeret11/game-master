// Game sounds, made by the browser (Web Audio): no sound files to download or license.
//
// Each sound is a few notes from simple tone shapes ("square" is the chiptune
// buzz, "triangle" softer, "sine" softest). Frequencies are in Hz: 440 is the A
// above middle C, and doubling a number goes up an octave.
//
// TV speakers are small: they barely play anything below about 150 Hz. So the
// jingles' bass and the wrong-answer notes also sound an octave up, quietly, and
// the ear fills in the low note.
//
// Everything plays through a small room (a short reverb), and the buzzy shapes
// (square, sawtooth) through a soft filter that takes the fizz off their top end,
// so it sounds like a TV studio instead of an old handheld. Cabinet of Challenge's
// mechanical sounds stay dry and bright: they're meant to sound like a machine.
//
// The judge turns sound off and on from the Start menu; the choice is saved in
// this browser (localStorage).

const STORAGE_KEY = "gm-sound";
const VOLUME = 0.9;            // everything at once; each sound sets its own level too
const CASINO_LOUDER = 2.3;     // Cabinet of Challenge's sounds, against the rest
const CASINO = document.body.classList.contains("rl");   // on Cabinet of Challenge's page

// The room: how much reverb is mixed in, and how long it rings (seconds).
const ROOM = CASINO ? 0.06 : 0.22;
const ROOM_SECONDS = 1.6;
// The soft filter on square and sawtooth notes: it lets through this many times
// the note's pitch (its first few overtones), between these limits in Hz.
const SOFTEN = CASINO ? 0 : 4;
const SOFTEN_LOW = 1200, SOFTEN_HIGH = 5000;
const SOFTEN_LOUDER = 1.35;   // the filter takes some level away; this gives it back

// One pitch per team, in team order (Blue, Red, Green, Purple, Orange, Pink),
// so the room can hear who buzzed: C, D, E, G, A, high C.
const TEAM_PITCH = [523, 587, 659, 784, 880, 1047];

// Final Peril thinking tune (our own, not the TV show's): a clock ticks
// every half second under a slow, looping eight-note melody.
const THINK_MELODY = [392, 523, 392, 330, 392, 523, 587, 523];
const THINK_STEP = 0.5;        // seconds per tick and per melody note

// Game-show jingles: one always plays when a game starts and for the champion;
// a short one replaces the right-answer chime now and then (1 in this many).
const JINGLE_EVERY = 3;

let ctx = null;
let master = null;
let on = localStorage.getItem(STORAGE_KEY) !== "off";

function audio() {
  if (!ctx) {
    ctx = new AudioContext();
    master = ctx.createGain();
    master.gain.value = on ? VOLUME : 0;
    // A limiter at the end: only the loudest peaks (the cabinet's clunks) are
    // held down, so they don't crackle; everything quieter passes untouched.
    const limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -3;
    limiter.knee.value = 0;
    limiter.ratio.value = 20;
    limiter.attack.value = 0.002;
    limiter.release.value = 0.1;
    master.connect(limiter).connect(ctx.destination);
    const room = ctx.createConvolver();
    room.buffer = roomSound(ctx);
    const send = ctx.createGain();
    send.gain.value = ROOM;
    master.connect(send).connect(room).connect(limiter);
  }
  if (ctx.state === "suspended") ctx.resume();
  return ctx;
}

// The room's echo: a burst of hiss that dies away, a little different in each ear.
function roomSound(a) {
  const length = Math.ceil(a.sampleRate * ROOM_SECONDS);
  const buffer = a.createBuffer(2, length, a.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const data = buffer.getChannelData(ch);
    for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * Math.exp(-5 * i / length);
  }
  return buffer;
}

export const soundOn = () => on;

export function setSound(value) {
  on = value;
  localStorage.setItem(STORAGE_KEY, on ? "on" : "off");
  if (master) master.gain.value = on ? VOLUME : 0;
  if (!on) stopThinking();
}

// One note. at: seconds from now. slide: end on this pitch instead (a swoop).
// wobble: vibrato depth in Hz, for the strike's buzz. detune: in cents (a hundredth
// of a semitone), to thicken a sound with two slightly different copies.
function tone(freq, seconds, type = "square", { at = 0, volume = 0.16, slide = 0, wobble = 0, detune = 0 } = {}) {
  if (!on) return;
  try {
    const a = audio();
    const start = a.currentTime + at;
    const osc = a.createOscillator();
    const gain = a.createGain();
    osc.type = type;
    osc.detune.value = detune;
    osc.frequency.setValueAtTime(freq, start);
    if (slide) osc.frequency.exponentialRampToValueAtTime(slide, start + seconds);
    if (wobble) {
      const lfo = a.createOscillator();
      const depth = a.createGain();
      lfo.frequency.value = 6;
      depth.gain.value = wobble;
      lfo.connect(depth).connect(osc.frequency);
      lfo.start(start);
      lfo.stop(start + seconds);
    }
    let out = osc;
    if (SOFTEN && (type === "square" || type === "sawtooth")) {
      const soft = a.createBiquadFilter();
      soft.type = "lowpass";
      soft.frequency.value = Math.min(Math.max(freq * SOFTEN, SOFTEN_LOW), SOFTEN_HIGH);
      soft.Q.value = 0.7;
      out = osc.connect(soft);
      volume *= SOFTEN_LOUDER;
    }
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(volume, start + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + seconds);
    out.connect(gain).connect(master);
    osc.start(start);
    osc.stop(start + seconds + 0.02);
    return osc;
  } catch {
    return null;
  }
}

// A burst of hiss: a cymbal crash or a drum hit.
function noise(seconds, { at = 0, volume = 0.12, high = 3000 } = {}) {
  if (!on) return;
  try {
    const a = audio();
    const buffer = a.createBuffer(1, Math.ceil(a.sampleRate * seconds), a.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length) ** 2;
    const src = a.createBufferSource();
    const filter = a.createBiquadFilter();
    const gain = a.createGain();
    src.buffer = buffer;
    filter.type = "highpass";
    filter.frequency.value = high;
    gain.gain.value = volume;
    src.connect(filter).connect(gain).connect(master);
    src.start(a.currentTime + at);
  } catch {}
}

// A struck thing: a short burst of hiss through a narrow band at center Hz, so
// it rings at that pitch. Low centers sound like a heavy thud, high ones like a
// metal click; a higher q is a purer, more metallic ring.
function knock(center, seconds, { at = 0, volume = 0.3, q = 4 } = {}) {
  if (!on) return;
  try {
    const a = audio();
    const buffer = a.createBuffer(1, Math.ceil(a.sampleRate * seconds), a.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * Math.exp(-6 * i / data.length);
    const src = a.createBufferSource();
    const filter = a.createBiquadFilter();
    const gain = a.createGain();
    src.buffer = buffer;
    filter.type = "bandpass";
    filter.frequency.value = center;
    filter.Q.value = q;
    gain.gain.value = volume;
    src.connect(filter).connect(gain).connect(master);
    src.start(a.currentTime + at);
  } catch {}
}

const chance = () => Math.random() < 1 / JINGLE_EVERY;

// Jingles ------------------------------------------------------------------------
//
// A tiny band. Each part is a list of [note, beat, beats long]; notes are names
// like "C5" (C above middle C). Drums are just the beats they hit on.

const NOTE_INDEX = { C: 0, "C#": 1, D: 2, "D#": 3, E: 4, F: 5, "F#": 6, G: 7, "G#": 8, A: 9, "A#": 10, B: 11 };
const hz = (name) => {
  const [, letter, octave] = name.match(/^([A-G]#?)(\d)$/);
  return 440 * 2 ** ((NOTE_INDEX[letter] + (Number(octave) - 4) * 12 - 9) / 12);
};

// The instruments. t: start time in seconds; len: length in seconds.
const INSTRUMENT = {
  // Bright lead: two sawtooths a hair apart (a fuller, brassy synth), with a soft
  // square an octave up for sparkle, quick plucky decay.
  lead: (f, t, len) => {
    tone(f, Math.max(len, 0.25), "sawtooth", { at: t, volume: 0.045, detune: -8 });
    tone(f, Math.max(len, 0.25), "sawtooth", { at: t, volume: 0.045, detune: 8 });
    tone(f * 2, Math.max(len * 0.6, 0.15), "square", { at: t, volume: 0.018 });
  },
  // Bells: a sine plus a ringing overtone.
  bell: (f, t, len) => {
    tone(f, len + 0.6, "sine", { at: t, volume: 0.14 });
    tone(f * 2.76, 0.5, "sine", { at: t, volume: 0.04 });
  },
  // Bass, with the octave above it so TV speakers can carry it.
  bass: (f, t, len) => {
    tone(f, len, "triangle", { at: t, volume: 0.26 });
    tone(f * 2, len, "triangle", { at: t, volume: 0.1 });
  },
  // Chord stabs, like a game show's horn-and-synth hits.
  stab: (f, t, len) => {
    tone(f, len, "sawtooth", { at: t, volume: 0.024, detune: -10 });
    tone(f, len, "sawtooth", { at: t, volume: 0.024, detune: 10 });
  },
};
const DRUM = {
  kick: (t) => tone(150, 0.18, "sine", { at: t, volume: 0.45, slide: 45 }),
  clap: (t) => noise(0.12, { at: t, volume: 0.12, high: 1500 }),
  hat: (t) => noise(0.04, { at: t, volume: 0.05, high: 7000 }),
  crash: (t) => noise(1.4, { at: t, volume: 0.1, high: 4000 }),
};
const chord = (names, beat, beats) => names.split(" ").map((n) => [n, beat, beats]);

function play(song) {
  if (!on) return;
  const beat = 60 / song.bpm;
  for (const [part, notes] of Object.entries(song.parts)) {
    for (const [note, at, beats] of notes) INSTRUMENT[part](hz(note), at * beat, beats * beat);
  }
  for (const [drum, beats] of Object.entries(song.drums || {})) {
    for (const at of beats) DRUM[drum](at * beat);
  }
}

// Our own little tunes, in the style of a TV game show with a darker edge: they
// start in C minor and climb through A-flat and B-flat, two chords borrowed from
// the minor key, to land on C major (or an open chord), so a win sounds like a
// win but never quite innocent. Each stays short: under about three seconds.
const JINGLES = {
  // "Let's play!": up the minor chord, down through A-flat and B-flat, and an
  // open finish (C with a D on top, neither happy nor sad).
  start: {
    bpm: 160,
    parts: {
      lead: [["C5", 0, 0.5], ["D#5", 0.5, 0.5], ["G5", 1, 0.5], ["C6", 1.5, 1], ["A#5", 2.5, 0.5], ["G#5", 3, 0.5], ["G5", 3.5, 2]],
      stab: [...chord("C4 D#4 G4", 0, 0.4), ...chord("G#3 C4 D#4", 1.5, 0.4), ...chord("A#3 D4 F4", 2.5, 0.4), ...chord("C4 G4 C5 D5", 3.5, 2)],
      bass: [["C3", 0, 0.5], ["G2", 1, 0.5], ["G#2", 1.5, 0.5], ["A#2", 2.5, 0.5], ["A#2", 3, 0.5], ["C3", 3.5, 1.5]],
    },
    drums: { kick: [0, 1, 1.5, 2.5, 3.5], clap: [1, 3], hat: [0.5, 1.5, 2, 2.5, 3], crash: [3.5] },
  },
  // A right answer: A-flat, B-flat, C major, with bells on top.
  right: {
    bpm: 170,
    parts: {
      bell: [["D#6", 0, 0.5], ["F6", 0.5, 0.5], ["G6", 1, 2]],
      stab: [...chord("G#4 C5 D#5", 0, 0.45), ...chord("A#4 D5 F5", 0.5, 0.45), ...chord("C5 E5 G5", 1, 1.2)],
      bass: [["G#2", 0, 0.5], ["A#2", 0.5, 0.5], ["C3", 1, 1]],
    },
    drums: { kick: [1], crash: [1] },
  },
  // The other right-answer jingle, so it isn't the same every time: a run up
  // through the borrowed notes to C, over B-flat then C major.
  rightToo: {
    bpm: 180,
    parts: {
      lead: [["G5", 0, 0.5], ["G#5", 0.5, 0.5], ["A#5", 1, 0.5], ["B5", 1.5, 0.5], ["C6", 2, 1.5]],
      stab: [...chord("A#4 D5 F5", 1, 0.9), ...chord("C5 E5 G5", 2, 1)],
      bass: [["A#2", 1, 1], ["C3", 2, 1]],
    },
    drums: { kick: [0, 1, 2], clap: [1], crash: [2] },
  },
  // The champion: the start tune's opening, then the A-flat, B-flat climb to a
  // big C major with a D on top.
  champion: {
    bpm: 150,
    parts: {
      lead: [["C5", 0, 0.5], ["D#5", 0.5, 0.5], ["G5", 1, 0.5], ["C6", 1.5, 1], ["G#5", 2.5, 0.5], ["A#5", 3, 0.5], ["C6", 3.5, 2.5]],
      stab: [...chord("C4 D#4 G4", 0, 0.4), ...chord("G#3 C4 D#4", 1.5, 0.4), ...chord("G#3 C4 D#4 G#4", 2.5, 0.45),
        ...chord("A#3 D4 F4 A#4", 3, 0.45), ...chord("C4 E4 G4 D5", 3.5, 2.5)],
      bass: [["C3", 0, 0.5], ["G2", 1, 0.5], ["G#2", 1.5, 0.5], ["G#2", 2.5, 0.5], ["A#2", 3, 0.5], ["C3", 3.5, 2]],
    },
    drums: { kick: [0, 1, 1.5, 2.5, 3, 3.5], clap: [1, 3], hat: [0.5, 1.5, 2, 2.5, 3], crash: [3.5] },
  },
};

const run = (list, type, step, length, volume) =>
  list.forEach((f, i) => tone(f, length, type, { at: i * step, volume }));

export const jingle = (name) => play(JINGLES[name]);   // tools/render_sounds.py

export const sounds = {
  // The judge's controller.
  move: () => tone(1400, 0.04, "sine", { volume: 0.05 }),
  press: () => tone(660, 0.07, "square", { volume: 0.06, slide: 990 }),
  back: () => tone(500, 0.08, "square", { volume: 0.05, slide: 330 }),
  lockIn: () => run([660, 990], "square", 0.06, 0.1, 0.07),

  // Cabinet of Challenge: a mechanical slot machine. Louder than the menu sounds
  // (CASINO_LOUDER), since the reels are the show.
  clack: () => {   // a row passing the payline: a soft, weighty tock from a heavy drum
    tone(150, 0.07, "sine", { volume: 0.16 * CASINO_LOUDER, slide: 95 });
    knock(700, 0.035, { volume: 0.5 * CASINO_LOUDER, q: 3 });
    knock(2400, 0.015, { volume: 0.12 * CASINO_LOUDER, q: 6 });
  },
  heartbeat: () => {   // lub-dub, while the reel slows
    tone(70, 0.16, "sine", { volume: 0.5 * CASINO_LOUDER, slide: 40 });
    tone(62, 0.14, "sine", { at: 0.2, volume: 0.38 * CASINO_LOUDER, slide: 38 });
  },
  // The arm, timed to its swing (LEVER_MS in roulette.js; it reaches bottom about
  // 0.52 s in): a metal ratchet clicking faster as it goes down, a heavy ka-chunk
  // with a short metallic ring at the bottom, then a latch click when it's back up.
  lever: () => {
    [0.06, 0.16, 0.24, 0.31, 0.37, 0.42, 0.46, 0.49].forEach((at, i) => {
      knock(1900 + i * 40, 0.018, { at, volume: 0.22 * CASINO_LOUDER, q: 7 });
      knock(4200, 0.008, { at, volume: 0.06 * CASINO_LOUDER, q: 10 });
    });
    knock(260, 0.05, { at: 0.5, volume: 0.6 * CASINO_LOUDER, q: 2 });     // ka-
    knock(180, 0.16, { at: 0.53, volume: 1.1 * CASINO_LOUDER, q: 1.5 });  // -chunk
    tone(90, 0.25, "sine", { at: 0.53, volume: 0.55 * CASINO_LOUDER, slide: 50 });
    [[620, 0.05], [1240, 0.03], [1870, 0.02]].forEach(([f, v]) =>          // the cabinet's ring
      tone(f, 0.4, "sine", { at: 0.54, volume: v * CASINO_LOUDER }));
    knock(1400, 0.03, { at: 1.24, volume: 0.25 * CASINO_LOUDER, q: 5 });  // the latch
    tone(230, 0.06, "sine", { at: 1.24, volume: 0.12 * CASINO_LOUDER, slide: 150 });
  },
  rumble: () => {   // the heavy reel lets go: a low whir that rises as it gets up to speed
    tone(55, 0.9, "triangle", { volume: 0.18 * CASINO_LOUDER, slide: 85 });
    tone(110, 0.7, "sine", { volume: 0.06 * CASINO_LOUDER, slide: 170 });
  },
  reelStop: () => {   // the reel locks: a solid clunk and a click, no hiss
    tone(150, 0.16, "sine", { volume: 0.8 * CASINO_LOUDER, slide: 55 });
    tone(1800, 0.025, "square", { volume: 0.05 * CASINO_LOUDER });
    tone(420, 0.06, "triangle", { at: 0.02, volume: 0.12 * CASINO_LOUDER, slide: 260 });
  },
  chosen: (at = 0) => {   // a reel settled on a format or category: a quick, bright two-note ding
    tone(1047, 0.07, "square", { at, volume: 0.045 * CASINO_LOUDER });
    tone(1568, 0.35, "square", { at: at + 0.07, volume: 0.045 * CASINO_LOUDER });
  },
  jackpot: () =>   // the win: a quick run of bells up to a bright note
    [784, 1047, 1319, 1568].forEach((f, i) =>
      tone(f, i === 3 ? 0.5 : 0.14, "triangle", { at: 0.08 + i * 0.07, volume: 0.16 * CASINO_LOUDER })),

  // A team buzzed in: its own pitch, with a quick swoop up.
  buzz: (team = 1) => {
    const f = TEAM_PITCH[(team - 1) % TEAM_PITCH.length];
    tone(f * 0.75, 0.08, "square", { volume: 0.14, slide: f });
    tone(f, 0.32, "square", { at: 0.08, volume: 0.14 });
  },
  right: () => run([523, 659, 784, 1047], "triangle", 0.09, 0.3, 0.2),
  // Two low notes a half step apart (G, then F-sharp sagging flat). Each has its
  // octave above it, quieter, so TV speakers can carry it.
  wrong: () => {
    [[196, 0, 0.3, 0], [185, 0.28, 0.6, 174]].forEach(([f, at, seconds, slide]) => {
      tone(f, seconds, "triangle", { at, volume: 0.22, slide });
      tone(f * 2, seconds, "triangle", { at, volume: 0.12, slide: slide * 2 });
    });
  },
  // Household Quarrel: an answer flips up (a bright two-note ding), and a strike (a harsh low buzz).
  ding: () => {
    tone(1319, 0.5, "sine", { volume: 0.2 });
    tone(1760, 0.7, "sine", { at: 0.09, volume: 0.18 });
  },
  strike: () => {
    tone(110, 0.7, "sawtooth", { volume: 0.2, wobble: 30 });
    tone(116, 0.7, "square", { volume: 0.12 });
  },
  crickets: () => [0, 0.5, 1.2].forEach((at) =>
    [0, 0.07, 0.14].forEach((d) => tone(4200, 0.05, "sine", { at: at + d, volume: 0.04 }))),
  // Three quick beeps, the last one long.
  timeUp: () => {
    tone(440, 0.12, "square", { volume: 0.1 });
    tone(440, 0.12, "square", { at: 0.2, volume: 0.1 });
    tone(330, 0.5, "square", { at: 0.4, volume: 0.1 });
  },
  // A siren, for the Double Trouble.
  doubleTrouble: () => [0, 1, 2, 3, 4, 5].forEach((i) =>
    tone(i % 2 ? 660 : 880, 0.22, "square", { at: i * 0.22, volume: 0.1 })),
  final: () => {
    run([392, 392, 523], "square", 0.22, 0.4, 0.14);
    noise(0.8, { at: 0.44, volume: 0.08 });
  },
  // Jingles.
  gameStart: () => play(JINGLES.start),
  // A right answer: the chime, or now and then (and on a streak) a winner's jingle.
  rightAnswer: (streak = false) => (streak || chance()
    ? play(Math.random() < 0.5 ? JINGLES.right : JINGLES.rightToo)
    : sounds.right()),
  champion: () => play(JINGLES.champion),
  // The title screen: a drum roll that swells into a big chord.
  title: () => {
    for (let i = 0; i < 14; i++) noise(0.06, { at: i * 0.05, volume: 0.02 + i * 0.004, high: 1200 });
    [523, 659, 784, 1047].forEach((f) => tone(f, 1.4, "square", { at: 0.72, volume: 0.07 }));
    tone(131, 1.4, "triangle", { at: 0.72, volume: 0.25 });
    noise(1.5, { at: 0.72, volume: 0.1 });
  },
};

// Final Peril: the thinking tune plays until the deadline (a time from
// Date.now()). Calling it again for the same deadline keeps it playing.
let thinking = null;

export function thinkUntil(deadline) {
  if (!on) return;
  if (thinking && Math.abs(thinking.deadline - deadline) < 1000) return;
  stopThinking();
  const steps = Math.floor((deadline - Date.now()) / 1000 / THINK_STEP);
  if (steps <= 0) return;
  const notes = [];
  for (let i = 0; i < steps; i++) {
    const at = i * THINK_STEP;
    notes.push(tone(i % 2 ? 2000 : 1600, 0.03, "sine", { at, volume: 0.05 }));   // tick, tock
    notes.push(tone(THINK_MELODY[i % THINK_MELODY.length], THINK_STEP * 0.9, "triangle", { at, volume: 0.09 }));
  }
  thinking = { deadline, notes };
}

export function stopThinking() {
  if (!thinking) return;
  for (const osc of thinking.notes) try { osc?.stop(); } catch {}
  thinking = null;
}
