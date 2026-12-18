// The Challenge Casino cabinet: a cherry-red arcade cabinet, drawn as one SVG the
// size of the TV (1600 x 900 units, 16:9). The reels or the winner card go in its
// screen (SCREEN), and the button help along the control panel's front edge (HELP). The joystick
// is the casino's arm: pullStick() swings it toward the player.
//
// It is drawn in an oblique view: x across the front, y down, z = depth back from
// the front of the control panel. The back of the cabinet sits up and to the left,
// so the left side panel, with GAMEMASTER up it, shows.
//
// The design (proportions, colours, the side art) was worked out on the Challenge
// Casino design canvas, "Sketch 9, TV-size screen".

const S = 1.6, OX = 420, OY = 101;   // drawing units to screen units, and where the cabinet sits
const W = 640;                       // the cabinet's width
const T = 24;                        // side panel thickness (the gold edge, T-molding)
const MZ = 25, MH = 95, STRIP = 14;  // marquee: its face's depth, its height, the metal strips
const SZ = 80;                       // the screen's depth: upright, set back under the marquee
const PY = 410;                      // where the screen ends and the control panel starts
const DEPTH = 300;                   // the back of the cabinet

const INK = "#2a1418", CHERRY = "#d7263d", CHERRY_DARK = "#a81d32";
const BALL = "#8e1022";   // the joystick ball: deeper than the panel, so it stands out
const GOLD = "#e9b44c", GOLD_DARK = "#b8862f", ORANGE = "#f08a24", CREAM = "#fbecd0";
// The top and the front strip under the controls: black lacquer with thin gold
// Art Deco linework, a nod to the old movie palaces.
const LACQUER = "#17100f";

const pt = (x, y, z) => [OX + S * (x - 0.55 * z), OY + S * (y - 0.18 * z)];
const str = (pts) => pts.map((p) => p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ");
const quad = (...corners) => str(corners.map((c) => pt(...c)));
const line = (a, b) => `M${a[0].toFixed(1)} ${a[1].toFixed(1)} L${b[0].toFixed(1)} ${b[1].toFixed(1)}`;
const oval = (p, rx, ry) => `M${p[0] - rx} ${p[1]} a${rx} ${ry} 0 1 0 ${2 * rx} 0 a${rx} ${ry} 0 1 0 ${-2 * rx} 0`;
const closed = (pts) => "M" + pts.map((p) => p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" L") + " Z";

// The side profile, back top first, round the front, to the back bottom: [z, y].
const PROFILE = [[DEPTH, 0], [MZ, 0], [MZ, MH], [SZ, MH + 5], [SZ, PY], [0, PY + 50], [0, PY + 110],
  [30, PY + 120], [30, 900], [DEPTH, 900]];
const FRONT = PROFILE.slice(1, 9);
// A point on the control panel's top, t from its back (0) to its front edge (1).
const pan = (x, t) => pt(x, PY + 50 * t, SZ - SZ * t);
// Something lying flat on the control panel: drawn in its own units, u across
// and v down the slope toward the player, then laid on the panel at c. (The panel
// drops 50 and comes forward 80, so one unit down the slope is 1/94.3 of that.)
const SLOPE_LEN = Math.hypot(50, SZ);
const SLOPE_DIR = [S * 0.55 * SZ / SLOPE_LEN, S * (50 + 0.18 * SZ) / SLOPE_LEN];
const onPanel = (c) => `matrix(${S} 0 ${SLOPE_DIR[0].toFixed(3)} ${SLOPE_DIR[1].toFixed(3)} ${c[0].toFixed(1)} ${c[1].toFixed(1)})`;

// Where the page's own parts go, in drawing units of the 1600 x 900 box: [left, top, width, height].
const corner = (a, b) => [a[0], a[1], b[0] - a[0], b[1] - a[1]];
export const SCREEN = corner(pt(T + 12, MH + 5 + 9, SZ), pt(W - T - 12, PY - 9, SZ));
export const MARQUEE = pt(W / 2, MH / 2, MZ);                       // the centre of the name
export const HELP = corner(pt(T, PY + 50, 0), pt(W - T, PY + 110, 0));

// The joystick: upright at rest; the pull tips it on its base toward
// the player (forward and down), PULL_DEG at most.
const STICK = 38, BALL_R = 19, PULL_DEG = 45;
const PANEL_AT = 0.5;   // how far down the panel, back (0) to front edge (1): the middle
const BASE = { x: W * 0.14, y: PY + 50 * PANEL_AT, z: SZ * (1 - PANEL_AT) };
const stickTop = (deg) => {
  const a = (deg * Math.PI) / 180;
  return pt(BASE.x, BASE.y - STICK * Math.cos(a), BASE.z - STICK * Math.sin(a));
};

// A five-point star round a point on the marquee.
const star = (c, r) => closed(Array.from({ length: 10 }, (_, i) => {
  const a = -Math.PI / 2 + (i * Math.PI) / 5, k = i % 2 ? r * 0.42 : r;
  return [c[0] + Math.cos(a) * k, c[1] + Math.sin(a) * k];
}));

// The top's Deco sunburst: thin gold rays fanning back from the middle of its
// front edge (they meet under the gold trim), inside a gold inset border. Drawn flat in the top's own units, u
// across and v back (z), then laid on the top.
const onRoof = `matrix(${S} 0 ${-0.55 * S} ${-0.18 * S} ${OX} ${OY})`;
const ROOF_INSET = 16, RAYS = 23;
function roofDeco() {
  const [x0, x1, z0, z1] = [ROOF_INSET, W - ROOF_INSET, MZ + 40 + ROOF_INSET * 0.6, DEPTH - ROOF_INSET];
  const hub = [W / 2, MZ + 40];
  const reach = 2 * W;   // long enough to cross the border; the clip trims each ray
  const rays = Array.from({ length: RAYS }, (_, i) => {
    const a = (Math.PI * (i + 1)) / (RAYS + 1);
    return line(hub, [hub[0] + Math.cos(a) * reach, hub[1] + Math.sin(a) * reach]);
  }).join(" ");
  const box = `M${x0} ${z0} H${x1} V${z1} H${x0} Z`;
  const inner = `M${x0 + 7} ${z0 + 7} H${x1 - 7} V${z1 - 7} H${x0 + 7} Z`;
  return `<g transform="${onRoof}" fill="none" stroke-linecap="butt">
    <clipPath id="rl-roof-clip"><path d="${inner}"/></clipPath>
    <path d="${rays}" stroke="${GOLD}" stroke-width="1.6" opacity=".55" clip-path="url(#rl-roof-clip)" vector-effect="non-scaling-stroke"/>
    <path d="${box}" stroke="${GOLD}" stroke-width="2.4" vector-effect="non-scaling-stroke"/>
    <path d="${inner}" stroke="${GOLD}" stroke-width="1.2" opacity=".8" vector-effect="non-scaling-stroke"/>
  </g>`;
}

// The front strip's Deco fans: rows of half-round fans with ribs, each row laid
// over the bottom of the one behind it, so only each fan's upper part shows.
// Faint, so the button help printed over them still reads first.
const FAN_R = 24, FAN_ROW = 16, FAN_RIBS = 8;
function frontDeco() {
  const [l, t] = pt(T, PY + 50, 0), [r, b] = pt(W - T, PY + 110, 0);
  const arc = (cx, cy, k) => `M${cx - k} ${cy} A${k} ${k} 0 0 1 ${cx + k} ${cy}`;
  const fan = (cx, cy) => {
    const ribs = Array.from({ length: FAN_RIBS - 1 }, (_, i) => {
      const a = Math.PI * (1 + (i + 1) / FAN_RIBS);
      return line([cx + Math.cos(a) * FAN_R * 0.3, cy + Math.sin(a) * FAN_R * 0.3], [cx + Math.cos(a) * FAN_R * 0.8, cy + Math.sin(a) * FAN_R * 0.8]);
    }).join(" ");
    return `<path d="${arc(cx, cy, FAN_R)} Z" fill="${LACQUER}"/>`
      + `<path d="${arc(cx, cy, FAN_R)} ${arc(cx, cy, FAN_R * 0.88)} ${ribs}"/>`;
  };
  let fans = "";
  for (let row = 0, y = t + FAN_ROW; y < b + FAN_R; row++, y += FAN_ROW) {
    for (let x = l + (row % 2 ? FAN_R : 0); x < r + FAN_R; x += 2 * FAN_R) fans += fan(x, y);
  }
  return `<clipPath id="rl-front-clip"><rect x="${l}" y="${t}" width="${r - l}" height="${b - t}"/></clipPath>
  <g clip-path="url(#rl-front-clip)" stroke="${GOLD_DARK}" stroke-width="1.3" opacity=".5">${fans}</g>
  <path d="${line([l, t + 5], [r, t + 5])}" stroke="${GOLD}" stroke-width="2.5"/>`;
}

// A gold Deco quarter-fan low in the side panel's back corner, the three stripes
// rising out of it. Drawn flat on the side (the plane x = 0) in its own units,
// u = z (back) and v = y (down), then laid on the side.
const onSide = `matrix(${-0.55 * S} ${-0.18 * S} 0 ${S} ${OX} ${OY})`;
const SIDE_FAN = { y: 540, r: 46, ribs: 5 };   // its corner sits on the back edge, at y
function sideFan() {
  const { y, r, ribs } = SIDE_FAN, z = DEPTH;
  const quarter = (k) => `M${z - k} ${y} A${k} ${k} 0 0 1 ${z} ${y - k}`;
  const rib = Array.from({ length: ribs - 1 }, (_, i) => {
    const a = Math.PI * (1 + (i + 1) / (2 * ribs));
    return line([z + Math.cos(a) * r * 0.34, y + Math.sin(a) * r * 0.34], [z + Math.cos(a) * r * 0.78, y + Math.sin(a) * r * 0.78]);
  }).join(" ");
  return `<g transform="${onSide}" stroke-linecap="butt" vector-effect="non-scaling-stroke">
    <path d="${quarter(r)} L${z} ${y} Z" fill="${LACQUER}" stroke="${INK}" stroke-width="4" vector-effect="non-scaling-stroke"/>
    <path d="${quarter(r * 0.86)} ${rib}" fill="none" stroke="${GOLD}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>
    <path d="${quarter(r * 0.24)} L${z} ${y} Z" fill="${GOLD}" stroke="none"/>
  </g>`;
}

// The buttons: [x across, t down the panel, colour].
// Four across, in the usual arcade colours.
const RED = "#f0302a", YELLOW = "#ffd23a", GREEN = "#2fb34a", BLUE = "#2f6fe0", WHITE = "#f4f1ea";
// Spaced for one hand (the stick ball is about a button across), whatever the
// cabinet's width: BUTTON_STEP apart, centred at BUTTONS_AT.
const BUTTONS_AT = W * 0.8, BUTTON_STEP = 40;
// One straight row, all the same distance from the stripes along the front edge.
const BUTTONS_T = 0.5;
const BUTTONS = [RED, YELLOW, GREEN, BLUE].map((colour, i) => [BUTTONS_AT + (i - 1.5) * BUTTON_STEP, BUTTONS_T, colour]);
const BUTTON_R = 11, BUTTON_H = 5;
const SHADE = { [RED]: "#8c1410", [YELLOW]: "#b8901a", [GREEN]: "#1a6e2c", [BLUE]: "#1b3f8a", [WHITE]: "#b9b3a6" };
// Drawn level on screen, as a cartoon would, rather than skewed with the panel:
// the cabinet's slant turned round buttons into ovals leaning the wrong way.
const BUTTON_SQUASH = 0.55;   // how much flatter than round the top of a button looks
function button(c, fill) {
  const at = (k) => [c[0], c[1] - S * k];   // straight up on screen
  const disc = (k, r, attrs) => {
    const [x, y] = at(k);
    return `<ellipse cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" rx="${(S * r).toFixed(1)}" ry="${(S * r * BUTTON_SQUASH).toFixed(1)}" ${attrs}/>`;
  };
  const steps = Array.from({ length: BUTTON_H + 1 }, (_, k) => k);
  const [hx, hy] = at(BUTTON_H);
  return disc(0, BUTTON_R + 5, `fill="${INK}" stroke="none"`)
    + steps.map((k) => disc(k, BUTTON_R, `fill="${INK}" stroke="${INK}" stroke-width="5"`)).join("")
    + steps.map((k) => disc(k, BUTTON_R, `fill="${SHADE[fill]}" stroke="none"`)).join("")
    + disc(BUTTON_H, BUTTON_R, `fill="${fill}" stroke="${INK}" stroke-width="3"`)
    + `<ellipse cx="${(hx - S * 4).toFixed(1)}" cy="${(hy - S * 2.4).toFixed(1)}" rx="${S * 4}" ry="${S * 1.8}" fill="#fff" opacity=".7" stroke="none"/>`;
}

// The trophy, painted flat on the panel: a gold cup with handles on a stepped
// base, drawn upright in the panel's own units (its top toward the screen).
const TROPHY = `<g stroke="${INK}" stroke-width="2.4" stroke-linejoin="round" vector-effect="non-scaling-stroke">
  <path d="M-15 -26 C-27 -26 -27 -10 -12 -7 M15 -26 C27 -26 27 -10 12 -7" fill="none" stroke="${INK}" stroke-width="7"/>
  <path d="M-15 -26 C-27 -26 -27 -10 -12 -7 M15 -26 C27 -26 27 -10 12 -7" fill="none" stroke="${GOLD}" stroke-width="3.2"/>
  <path d="M-17 -30 H17 C17 -12 9 -3 0 -2 C-9 -3 -17 -12 -17 -30 Z" fill="${GOLD}"/>
  <path d="M-11 -26 C-11 -15 -7 -9 -3 -7" fill="none" stroke="#fbe3a6" stroke-width="2.4"/>
  <path d="M-3 -2 H3 V7 H-3 Z" fill="${GOLD_DARK}"/>
  <path d="M-10 7 H10 V12 H-10 Z" fill="${GOLD}"/>
  <path d="M-14 12 H14 V19 H-14 Z" fill="${GOLD_DARK}"/>
  <path d="${star([0, -18], 5)}" fill="${CREAM}" stroke-width="1.4"/>
</g>`;

// The joystick, in its own layer over the screen: it stands in front of the glass.
function stick() {
  const base = pt(BASE.x, BASE.y, BASE.z), rest = stickTop(0);
  return `<svg class="rl-cab-art" viewBox="0 0 1600 900" aria-hidden="true" fill="none" stroke="${INK}" stroke-linecap="round">
  <line class="rl-stick-rod" x1="${base[0]}" y1="${base[1]}" x2="${rest[0]}" y2="${rest[1]}" stroke-width="14"/>
  <line class="rl-stick-rod" x1="${base[0]}" y1="${base[1]}" x2="${rest[0]}" y2="${rest[1]}" stroke="#d6dae0" stroke-width="6"/>
  <circle class="rl-stick-ball" cx="${rest[0]}" cy="${rest[1]}" r="${BALL_R}" fill="${BALL}" stroke-width="5"/>
  <circle class="rl-stick-shine" cx="${rest[0] - 7}" cy="${rest[1] - 8}" r="6" fill="#fff" stroke="none" opacity=".85"/>
</svg>`;
}

function drawing() {
  const edge = (x0, x1) => str([...FRONT.map(([z, y]) => pt(x0, y, z)), ...FRONT.slice().reverse().map(([z, y]) => pt(x1, y, z))]);
  const sideLight = "M" + FRONT.map(([z, y]) => pt(0, y, z + 10).map((v) => v.toFixed(1)).join(" ")).join(" L");
  // They end inside the quarter-fan low in the back corner, rising out of it.
  const stripes = [262, 278, 294].map((z) => line(pt(0, 20, z), pt(0, SIDE_FAN.y - 2, z)));
  // GAMEMASTER up the side panel (the plane x = 0), reading bottom to top, its
  // tops leaning toward the back like the panel.
  const artAt = pt(0, 267, 180);   // a little nearer the stripes than the front edge
  const art = `matrix(0 -1 0.95 0.31 ${artAt[0].toFixed(1)} ${artAt[1].toFixed(1)})`;
  const bulbY = [0, 0.25, 0.5, 0.75, 1].map((f) => STRIP + 11 + (MH - 2 * STRIP - 22) * f);
  const bulbs = [T + 9, W - T - 9].flatMap((x) => bulbY.map((y) => oval(pt(x, y, MZ), 6, 6))).join(" ");
  const stars = [T + 32, W - T - 32].map((x) => star(pt(x, MH / 2, MZ), 20)).join(" ");
  const [left, top, width, height] = SCREEN;
  // The arcade buttons, each a short plunger standing in a dark ring.
  const buttons = BUTTONS.map(([x, t, fill]) => button(pan(x, t), fill)).join("");
  // Along the panel's front edge: a gold band and a thin black line, leading into
  // the black and gold front strip below. Each is a thin band on the panel, so its
  // ends follow the panel's slanted sides; they stop just inside the panel's outline.
  const band = (t0, t1, fill) =>
    `<polygon points="${str([pan(T + 2, t0), pan(W - T - 2, t0), pan(W - T - 2, t1), pan(T + 2, t1)])}" fill="${fill}" stroke="none"/>`;
  const trim = band(0.8, 0.9, GOLD) + band(0.93, 0.97, LACQUER);
  // The top: a soft light toward its front, and a thin gold trim along the front edge.
  const roofFrom = pt(W / 2, 0, DEPTH), roofTo = pt(W / 2, 0, MZ);
  const shineFrom = pan(W / 2, 0), shineTo = pan(W / 2, 1);

  return `<svg class="rl-cab-art" viewBox="0 0 1600 900" aria-hidden="true" fill="none" stroke="${INK}" stroke-width="6" stroke-linejoin="round" stroke-linecap="round">
  <polygon points="${str(PROFILE.map(([z, y]) => pt(0, y, z)))}" fill="${CHERRY_DARK}"/>
  <path d="${sideLight}" stroke="#c73348" stroke-width="10" stroke-linecap="butt"/>
  <polygon points="${edge(0, T)}" fill="${GOLD}"/>
  ${[GOLD, ORANGE, CREAM].map((c, i) => `<path d="${stripes[i]}" stroke="${c}" stroke-width="9" stroke-linecap="butt"/>`).join("")}
  ${sideFan()}
  <g transform="${art}" font-family="Shrikhand, serif" font-size="92" letter-spacing="8" text-anchor="middle" dominant-baseline="central">
    <text y="6" stroke="${INK}" stroke-width="24" fill="${INK}">GAMEMASTER</text>
    <text stroke="${INK}" stroke-width="18" fill="${INK}">GAMEMASTER</text>
    <text stroke="${ORANGE}" stroke-width="10" fill="${ORANGE}">GAMEMASTER</text>
    <text stroke="${INK}" stroke-width="4" fill="${CREAM}">GAMEMASTER</text>
  </g>
  <polygon points="${edge(W - T, W)}" fill="${GOLD}"/>
  <polygon points="${quad([0, 0, DEPTH], [W, 0, DEPTH], [W, 0, MZ], [0, 0, MZ])}" fill="${LACQUER}"/>
  ${roofDeco()}
  <defs><linearGradient id="rl-roof-shine" gradientUnits="userSpaceOnUse" x1="0" y1="${roofFrom[1]}" x2="0" y2="${roofTo[1]}">
    <stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff" stop-opacity=".1"/></linearGradient></defs>
  <polygon points="${quad([0, 0, DEPTH], [W, 0, DEPTH], [W, 0, MZ], [0, 0, MZ])}" fill="url(#rl-roof-shine)" stroke="none"/>
  <polygon points="${quad([3, 0, MZ + 4], [W - 3, 0, MZ + 4], [W - 3, 0, MZ + 40], [3, 0, MZ + 40])}" fill="${GOLD}" stroke="none"/>
  <polygon points="${quad([T, 0, MZ], [W - T, 0, MZ], [W - T, MH, MZ], [T, MH, MZ])}" fill="#ffd98a"/>
  <polygon points="${quad([T + 70, STRIP + 14, MZ], [W - T - 70, STRIP + 14, MZ], [W - T - 70, MH - STRIP - 14, MZ], [T + 70, MH - STRIP - 14, MZ])}" fill="#fff6dc" stroke="none"/>
  <polygon points="${quad([T, 0, MZ], [W - T, 0, MZ], [W - T, STRIP, MZ], [T, STRIP, MZ])}" fill="#c9ccd2"/>
  <polygon points="${quad([T, MH - STRIP, MZ], [W - T, MH - STRIP, MZ], [W - T, MH, MZ], [T, MH, MZ])}" fill="#c9ccd2"/>
  <path d="${line(pt(T + 10, 4, MZ), pt(W - T - 10, 4, MZ))} ${line(pt(T + 10, MH - STRIP + 4, MZ), pt(W - T - 10, MH - STRIP + 4, MZ))}" stroke="#fff" stroke-width="3"/>
  <path d="${bulbs}" fill="#fffdf5" stroke-width="3"/>
  <path d="${stars}" fill="${GOLD}" stroke-width="3"/>
  <polygon points="${quad([T, MH + 5, SZ], [W - T, MH + 5, SZ], [W - T, PY, SZ], [T, PY, SZ])}" fill="#3b2128"/>
  <rect x="${left - 4}" y="${top - 4}" width="${width + 8}" height="${height + 8}" rx="10" fill="#050304" stroke="${GOLD}" stroke-width="5"/>
  <defs><linearGradient id="rl-panel-shine" gradientUnits="userSpaceOnUse" x1="0" y1="${shineFrom[1]}" x2="0" y2="${shineTo[1]}">
    <stop offset="0" stop-color="#fff" stop-opacity=".24"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>
  <polygon points="${quad([T, PY, SZ], [W - T, PY, SZ], [W - T, PY + 50, 0], [T, PY + 50, 0])}" fill="${CHERRY}"/>
  <polygon points="${quad([T, PY, SZ], [W - T, PY, SZ], [W - T, PY + 50, 0], [T, PY + 50, 0])}" fill="url(#rl-panel-shine)" stroke="none"/>
  ${trim}
  <g transform="${onPanel(pan(W * 0.44, 0.52))} scale(1.4)">${TROPHY}</g>
  <polygon points="${quad([T, PY + 50, 0], [W - T, PY + 50, 0], [W - T, PY + 110, 0], [T, PY + 110, 0])}" fill="${LACQUER}"/>
  ${frontDeco()}
  <polygon points="${quad([T, PY + 50, 0], [W - T, PY + 50, 0], [W - T, PY + 110, 0], [T, PY + 110, 0])}"/>
  <g transform="${onPanel(pt(BASE.x, BASE.y, BASE.z))}"><circle r="15" fill="${INK}" stroke="none"/><circle r="10" fill="#4a2a30" stroke="none"/></g>
  ${buttons}
</svg>`;
}

// The cabinet, ready for the page to fill: its screen, the marquee's name and the
// help strip are empty boxes placed over the drawing.
export function cabinet(h) {
  const box = ([x, y, w, ht]) => `left: calc(var(--u) * ${x.toFixed(1)}); top: calc(var(--u) * ${y.toFixed(1)}); `
    + `width: calc(var(--u) * ${w.toFixed(1)}); height: calc(var(--u) * ${ht.toFixed(1)})`;
  const art = document.createElement("div");
  art.className = "rl-cab-drawing";
  art.innerHTML = drawing();   // numbers worked out here only: no outside text goes in
  const front = document.createElement("div");
  front.className = "rl-cab-drawing rl-cab-front";
  front.innerHTML = stick();
  const tiles = [..."CHALLENGE CASINO"].map((ch) => h("span", { class: ch === " " ? "rl-tile-gap" : "rl-letter" }, ch === " " ? "" : ch));
  return h("div", { class: "rl-cab" },
    art,
    h("div", { class: "rl-letters", style: `left: calc(var(--u) * ${MARQUEE[0].toFixed(1)}); top: calc(var(--u) * ${MARQUEE[1].toFixed(1)})` }, ...tiles),
    h("div", { class: "rl-cab-screen", style: box(SCREEN) }),
    h("div", { class: "rl-cab-help", style: box(HELP) }),
    front);
}

// The pull: one smooth swing toward the player, a short rest at the bottom, an easy
// return, over ms (the same shape as the old arm's rl-pull keyframes).
export function pullStick(ms) {
  const rods = document.querySelectorAll(".rl-stick-rod"), ball = document.querySelector(".rl-stick-ball");
  const shine = document.querySelector(".rl-stick-shine");
  if (!ball) return;
  const ease = (p) => (p < 0.5 ? 2 * p * p : 1 - 2 * (1 - p) * (1 - p));
  const t0 = performance.now();
  const frame = (now) => {
    const p = Math.min(1, (now - t0) / ms);
    const swing = p < 0.4 ? ease(p / 0.4) : p < 0.52 ? 1 : 1 - ease((p - 0.52) / 0.48);
    const [x, y] = stickTop(PULL_DEG * swing);
    rods.forEach((r) => { r.setAttribute("x2", x); r.setAttribute("y2", y); });
    ball.setAttribute("cx", x);
    ball.setAttribute("cy", y);
    shine?.setAttribute("cx", x - 7);
    shine?.setAttribute("cy", y - 8);
    if (p < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
