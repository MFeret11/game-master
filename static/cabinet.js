// The Cabinet of Challenge: a dark purple arcade cabinet with antique gold trim,
// green accents and a lit sign, drawn as one SVG the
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

// Dark and low-key on purpose: the cabinet stays on the TV for hours, late into the
// night, so only the sign and the picked row are bright.
const INK = "#0e0716", PURPLE = "#3d1a5c", PURPLE_DARK = "#241038";
const SIDE_LIGHT = "#542580";   // the light catching the side panel's front edge
const JADE = "#2fae6e";         // the joystick ball, the side stripe and GAMEMASTER's outline
const GOLD = "#b8893a", GOLD_DARK = "#7a5520", CREAM = "#fbecd0";   // antique gold
const ROOF = "#1b0e29", ROOF_BAND = "#32164c";   // the top's two purples
const SCREEN_SURROUND = "#1a1024", STICK_BASE = "#2a1f3a";
// The sign: dark glass behind the lit letters (styles.css, "The marquee"), dark brass
// rails above and below it, and warm bulbs.
const SIGN_GLASS = "#2a1838", RAIL = "#3a2a1c", BULB = "#e6d4a8";
// The front strip under the controls: black lacquer with thin gold Art Deco
// linework, a nod to the old movie palaces.
const LACQUER = "#17100f";
// The name on the sign, word by word: [word, true when it's the small one].
/** @type {[string, boolean?][]} */
const SIGN_NAME = [["CABINET"], ["of", true], ["CHALLENGE"]];

const pt = (x, y, z) => [OX + S * (x - 0.55 * z), OY + S * (y - 0.18 * z)];
const str = (pts) => pts.map((p) => p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ");
const quad = (...corners) => str(corners.map((c) => pt(...c)));
const line = (a, b) => `M${a[0].toFixed(1)} ${a[1].toFixed(1)} L${b[0].toFixed(1)} ${b[1].toFixed(1)}`;
const oval = (p, rx, ry) => `M${p[0] - rx} ${p[1]} a${rx} ${ry} 0 1 0 ${2 * rx} 0 a${rx} ${ry} 0 1 0 ${-2 * rx} 0`;
const closed = (pts) => "M" + pts.map((p) => p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" L") + " Z";

// The top bows up a little between its front and back edges: lift is how far, at depth z.
const ROOF_BOW = 12;
const lift = (z) => ROOF_BOW * Math.sin((Math.PI * (z - MZ)) / (DEPTH - MZ));
const ROOF_STEPS = 24;   // short straight pieces that make up the curve
// The curve at x, from depth za to zb, and the piece of the top between two of them.
const roofLine = (x, za, zb) => Array.from({ length: ROOF_STEPS + 1 }, (_, i) => {
  const z = za + ((zb - za) * i) / ROOF_STEPS;
  return pt(x, -lift(z), z);
});
const roofPatch = (xa, xb, za, zb) => str([...roofLine(xa, zb, za), ...roofLine(xb, za, zb)]);

// The side profile, back top first, round the front, to the back bottom: [z, y].
const PROFILE = [[DEPTH, 0], [MZ, 0], [MZ, MH], [SZ, MH + 5], [SZ, PY], [0, PY + 50], [0, PY + 110],
  [30, PY + 120], [30, 900], [DEPTH, 900]];
const FRONT = PROFILE.slice(1, 9);
// The side panel's outline on screen: the profile, its top edge following the roof's curve.
const SIDE_PANEL = str([...roofLine(0, DEPTH, MZ), ...PROFILE.slice(2).map(([z, y]) => pt(0, y, z))]);
// A point on the control panel's top, t from its back (0) to its front edge (1).
const pan = (x, t) => pt(x, PY + 50 * t, SZ - SZ * t);
// Something lying flat on the control panel: drawn in its own units, u across
// and v down the slope toward the player, then laid on the panel at c. (The panel
// drops 50 and comes forward 80, so one unit down the slope is 1/94.3 of that.)
const SLOPE_LEN = Math.hypot(50, SZ);
const SLOPE_DIR = [S * 0.55 * SZ / SLOPE_LEN, S * (50 + 0.18 * SZ) / SLOPE_LEN];
const onPanel = (c) => `matrix(${S} 0 ${SLOPE_DIR[0].toFixed(3)} ${SLOPE_DIR[1].toFixed(3)} ${c[0].toFixed(1)} ${c[1].toFixed(1)})`;

// Where the page's own parts go, in drawing units of the 1600 x 900 box: [left, top, width, height].
/** @type {(from: number[], to: number[]) => [number, number, number, number]} */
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

// The top's decoration: bands of two dark purples running front to back with thin gold
// lines between them, inside a double gold border. Bands stay even on a top seen at a
// slant, where anything fanning out from the middle looks lopsided.
const ROOF_INSET = 16, ROOF_BANDS = 15;   // an odd number, so both outer bands match
const TRIM_DEPTH = 36;                   // the gold trim along the top's front edge
function roofDeco() {
  const [x0, x1, z0, z1] = [ROOF_INSET, W - ROOF_INSET, MZ + TRIM_DEPTH, DEPTH - ROOF_INSET];
  const gap = 7;   // between the border's two lines; the bands fill the inside
  const bandEdge = (k) => x0 + gap + ((x1 - x0 - 2 * gap) * k) / ROOF_BANDS;
  const bands = Array.from({ length: ROOF_BANDS }, (_, k) => (k % 2 ? ""
    : `<polygon points="${roofPatch(bandEdge(k), bandEdge(k + 1), z0, z1 - gap)}" fill="${ROOF_BAND}" stroke-width="1.6" stroke-opacity=".6"/>`)).join("");
  // The border runs up the sides and along the back; the gold trim is its front.
  const border = (k) => "M" + [...roofLine(x0 + k, z0, z1 - k), ...roofLine(x1 - k, z1 - k, z0)].map((c) => c.join(" ")).join(" L");
  return `<g fill="none" stroke="${GOLD}" stroke-linecap="butt" stroke-linejoin="miter">
    ${bands}
    <path d="${border(0)}" stroke-width="3.8"/>
    <path d="${border(gap)}" stroke-width="1.9" opacity=".8"/>
  </g>`;
}

// The same scatter of points every time, so the picture never changes between loads:
// a small repeatable random generator (each call gives the next number, 0 to 1).
const scatter = (seed) => () => {
  seed = (seed * 16807) % 2147483647;
  return seed / 2147483647;
};

// Deep space behind the cabinet, seen in the strips either side of it: stars, soft clouds
// of colour and a few galaxies. All dim, so the sign stays the brightest thing. It is
// drawn wider than the TV because it drifts with the cabinet while the machine rests.
const SPACE = { left: -500, right: 2100, top: -60, bottom: 960 };
const STARS = 900, STAR_COLOURS = ["#e9e4ff", "#e9e4ff", "#bcd4ff", "#ffe3bd"];
const BEHIND_CABINET = [150, 1430];   // nothing drawn between these shows
// Clouds: [x, y, half width, half height, turn in degrees, colour, opacity].
/** @type {[number, number, number, number, number, string, number][]} */
const CLOUDS = [
  [1560, 250, 190, 300, 20, "#5b2a9a", 0.34], [1500, 640, 130, 230, -18, "#1d6f6a", 0.26],
  [1590, 800, 150, 170, 0, "#8a2f7a", 0.2], [40, 180, 170, 250, -20, "#1f4f8a", 0.24],
  [70, 640, 150, 260, 15, "#6a2a94", 0.32],
];
// Spiral galaxies: [x, y, radius, flatness (1 is face on), turn in degrees, arm colour].
/** @type {[number, number, number, number, number, string][]} */
const GALAXIES = [
  [1516, 215, 78, 0.48, -32, "#a58cff"],
  [70, 610, 56, 0.4, 35, "#7fb4ff"],
  [1548, 640, 34, 0.24, 20, "#ff9fd6"],
  [48, 150, 20, 0.3, -40, "#ffd9a0"],
];
const ARM_STARS = 230, ARM_TURNS = 1.25;   // stars in each of a galaxy's two arms, and how far an arm winds round
function galaxy([x, y, r, flat, turn, colour], k, next) {
  let dots = "";
  for (let i = 0; i < 2 * ARM_STARS; i++) {
    const out = next() ** 0.75;   // 0 at the middle, 1 at the arm's end
    const a = (i % 2) * Math.PI + out * ARM_TURNS * 2 * Math.PI;
    const loose = () => (next() + next() - 1) * r * (0.07 + 0.12 * out);   // how far off the arm's line
    const px = Math.cos(a) * out * r + loose(), py = Math.sin(a) * out * r + loose();
    dots += `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${(r * (0.006 + next() * 0.011)).toFixed(2)}" fill="${next() < 0.3 ? "#ffffff" : colour}" opacity="${((1 - out * 0.75) * (0.4 + next() * 0.6)).toFixed(2)}"/>`;
  }
  return `<radialGradient id="rl-galaxy-${k}"><stop offset="0" stop-color="#fff0d8" stop-opacity=".95"/><stop offset=".12" stop-color="#ffdcb8" stop-opacity=".55"/>
    <stop offset=".35" stop-color="${colour}" stop-opacity=".24"/><stop offset="1" stop-color="${colour}" stop-opacity="0"/></radialGradient>
  <g transform="translate(${x} ${y}) rotate(${turn}) scale(1 ${flat})" opacity=".8"><circle r="${r * 1.15}" fill="url(#rl-galaxy-${k})"/>${dots}</g>`;
}
function deepSpace() {
  const next = scatter(1999);
  const between = (a, b) => a + (b - a) * next();
  const stars = Array.from({ length: STARS }, (_, i) => {
    const x = between(SPACE.left, SPACE.right), y = between(SPACE.top, SPACE.bottom);
    const r = 0.5 + next() ** 4 * 1.7, bright = between(0.25, 0.85), colour = STAR_COLOURS[Math.floor(next() * STAR_COLOURS.length)];
    if (x > BEHIND_CABINET[0] && x < BEHIND_CABINET[1]) return "";
    const twinkle = i % 12 ? "" : ` class="rl-space-star" style="--i: ${i / 12}"`;
    return `<g opacity="${bright.toFixed(2)}"><circle${twinkle} cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(2)}" fill="${colour}"/></g>`;
  }).join("");
  const clouds = CLOUDS.map(([x, y, rx, ry, turn, colour, strength], k) =>
    `<radialGradient id="rl-cloud-${k}"><stop offset="0" stop-color="${colour}" stop-opacity="${strength}"/><stop offset=".5" stop-color="${colour}" stop-opacity="${strength * 0.45}"/><stop offset="1" stop-color="${colour}" stop-opacity="0"/></radialGradient>
    <ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" transform="rotate(${turn} ${x} ${y})" fill="url(#rl-cloud-${k})"/>`).join("");
  return `<svg class="rl-cab-art rl-space" viewBox="0 0 1600 900" aria-hidden="true">${clouds}${stars}${GALAXIES.map((g, k) => galaxy(g, k, next)).join("")}</svg>`;
}

// The front strip's Deco fans: rows of half-round fans with ribs, each row laid
// over the bottom of the one behind it, so only each fan's upper part shows.
// They fade out toward the middle, where the button help is printed, so the
// help reads on plain lacquer and the fans show as the strip's two ends.
const FAN_R = 24, FAN_ROW = 16, FAN_RIBS = 8;
const FAN_ENDS = 0.1;    // how far in from each end the fans fade out, as a share of the strip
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
  <linearGradient id="rl-front-fade" gradientUnits="userSpaceOnUse" x1="${l}" x2="${r}" y1="0" y2="0">
    <stop offset="0" stop-color="#fff"/><stop offset="${FAN_ENDS}" stop-color="#fff" stop-opacity="0"/>
    <stop offset="${1 - FAN_ENDS}" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff"/></linearGradient>
  <mask id="rl-front-mask"><rect x="${l}" y="${t}" width="${r - l}" height="${b - t}" fill="url(#rl-front-fade)"/></mask>
  <g clip-path="url(#rl-front-clip)" mask="url(#rl-front-mask)" stroke="${GOLD_DARK}" stroke-width="1.3" opacity=".7">${fans}</g>
  <path d="${line([l, t + 5], [r, t + 5])}" stroke="${GOLD}" stroke-width="2.5"/>`;
}

// A gold Deco quarter-fan in the side panel's bottom back corner, square to the
// panel's back edge and the bottom of the TV, the three stripes rising out of it.
// Drawn straight on screen (not laid on the side), so it sits in the corner.
const SIDE_FAN_R = 54, SIDE_FAN_RIBS = 5;
function sideFan() {
  const [cx] = pt(0, 0, DEPTH), cy = 900, r = SIDE_FAN_R;
  const quarter = (k) => `M${cx} ${cy - k} A${k} ${k} 0 0 1 ${cx + k} ${cy}`;
  const rib = Array.from({ length: SIDE_FAN_RIBS - 1 }, (_, i) => {
    const a = (Math.PI / 2) * ((i + 1) / SIDE_FAN_RIBS), c = Math.cos(a), sn = Math.sin(a);
    return line([cx + c * r * 0.34, cy - sn * r * 0.34], [cx + c * r * 0.78, cy - sn * r * 0.78]);
  }).join(" ");
  return `<path d="${quarter(r)} L${cx} ${cy} Z" fill="${LACQUER}" stroke="${INK}" stroke-width="5"/>
  <path d="${quarter(r * 0.86)} ${rib}" fill="none" stroke="${GOLD}" stroke-width="2.6" stroke-linecap="butt"/>
  <path d="${quarter(r * 0.24)} L${cx} ${cy} Z" fill="${GOLD}" stroke="none"/>`;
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

// The trophy, painted flat on the panel: the party's real one. A tall fluted gold
// cup with scroll handles, a short fluted stem on a round foot, on a black block
// whose front is all gold: GAME MASTER across the top, then the winners' plates
// in two columns of five either side of a black bar (left blank).
// Drawn upright in the panel's own units, its top toward the screen.
const PLINTH = "#120c1a";
const handle = (side) => {
  const k = side;   // -1 left, 1 right
  return `M${12 * k} -33 C${17 * k} -39 ${23 * k} -39 ${23 * k} -34 C${23 * k} -31 ${19 * k} -31 ${19 * k} -34 `
    + `M${21 * k} -32 C${22 * k} -24 ${17 * k} -18 ${9 * k} -16 C${7 * k} -15.5 ${6 * k} -18 ${8 * k} -18.5`;
};
const PLATE_ROWS = [1, 2, 3, 4].map((i) => `M-10.4 ${10.6 + i * 2.08} H10.4`).join(" ");   // five rows under the title
const FLUTES = [-2, -1, 0, 1, 2].map((k) => `M${k * 5.4} -38.5 Q${k * 3.4} -24 ${k * 1.3} -12`).join(" ");
export const TROPHY = `<g stroke="${INK}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke">
  <path d="M-15 22 H15 V26 H-15 Z" fill="${PLINTH}"/>
  <path d="M-13 6 H13 V22 H-13 Z" fill="${PLINTH}"/>
  <path d="M-11 7.5 H11 V21 H-11 Z" fill="${GOLD}" stroke-width="1.2"/>
  <path d="M-10.4 10.6 H10.4 ${PLATE_ROWS}" fill="none" stroke="${GOLD_DARK}" stroke-width="0.7" opacity=".5"/>
  <path d="M-0.6 11.4 H0.6 V21 H-0.6 Z" fill="${PLINTH}" stroke="none"/>
  <path d="${handle(-1)} ${handle(1)}" fill="none" stroke-width="7"/>
  <path d="${handle(-1)} ${handle(1)}" fill="none" stroke="${GOLD}" stroke-width="3.2"/>
  <path d="M-8 6 C-8 2.5 -5 1 0 1 C5 1 8 2.5 8 6 Z" fill="${GOLD}"/>
  <path d="M-3.2 1 C-1.6 -2.5 -1.6 -6 -3.2 -9 H3.2 C1.6 -6 1.6 -2.5 3.2 1 Z" fill="${GOLD}"/>
  <path d="M-4.5 -9 H4.5 V-12 H-4.5 Z" fill="${GOLD_DARK}"/>
  <path d="M-14.5 -40 C-14.5 -25 -8.5 -14 -3.5 -12 H3.5 C8.5 -14 14.5 -25 14.5 -40 Z" fill="${GOLD}"/>
  <path d="${FLUTES}" fill="none" stroke="${GOLD_DARK}" stroke-width="1.3"/>
  <path d="M-9.5 -37 C-9.5 -27 -6.5 -19 -3.5 -15" fill="none" stroke="#fbe3a6" stroke-width="2"/>
  <path d="M-14.5 -40 H14.5" fill="none"/>
</g>`;

// The joystick, in its own layer over the screen: it stands in front of the glass.
function stick() {
  const base = pt(BASE.x, BASE.y, BASE.z), rest = stickTop(0);
  return `<svg class="rl-cab-art" viewBox="0 0 1600 900" aria-hidden="true" fill="none" stroke="${INK}" stroke-linecap="round">
  <line class="rl-stick-rod" x1="${base[0]}" y1="${base[1]}" x2="${rest[0]}" y2="${rest[1]}" stroke-width="14"/>
  <line class="rl-stick-rod" x1="${base[0]}" y1="${base[1]}" x2="${rest[0]}" y2="${rest[1]}" stroke="#d6dae0" stroke-width="6"/>
  <circle class="rl-stick-ball" cx="${rest[0]}" cy="${rest[1]}" r="${BALL_R}" fill="${JADE}" stroke-width="5"/>
  <circle class="rl-stick-shine" cx="${rest[0] - 7}" cy="${rest[1] - 8}" r="6" fill="#fff" stroke="none" opacity=".85"/>
</svg>`;
}

function drawing() {
  // A side's gold edge, in two pieces: beside the marquee, then from the screen
  // down. The step between them faces down, out of sight from above.
  // On the left, the marquee box's side stands in front of the top of the lower
  // piece, so that piece goes down before the side panel, whose red cuts it off
  // along the box's bottom edge.
  const edge = (x0, x1, pts) => str([...pts.map(([z, y]) => pt(x0, y, z)), ...pts.slice().reverse().map(([z, y]) => pt(x1, y, z))]);
  const sideLight = "M" + FRONT.map(([z, y]) => pt(0, y, z + 10).map((v) => v.toFixed(1)).join(" ")).join(" L");
  // They run down into the quarter-fan in the bottom back corner, which covers their ends.
  const stripes = [262, 278, 294].map((z) => line(pt(0, 20, z), pt(0, 900, z)));
  // GAMEMASTER up the side panel (the plane x = 0), reading bottom to top, its
  // tops leaning toward the back like the panel.
  const artAt = pt(0, 267, 180);   // a little nearer the stripes than the front edge
  const art = `matrix(0 -1 0.95 0.31 ${artAt[0].toFixed(1)} ${artAt[1].toFixed(1)})`;
  const bulbY = [0, 0.25, 0.5, 0.75, 1].map((f) => STRIP + 11 + (MH - 2 * STRIP - 22) * f);
  // Numbered round the sign, up the left side and down the right, so a win's chase runs round.
  const bulbAt = [...bulbY.slice().reverse().map((y) => pt(T + 9, y, MZ)), ...bulbY.map((y) => pt(W - T - 9, y, MZ))];
  const bulbs = bulbAt.map(([x, y], i) =>
    `<circle class="rl-cab-bulb" style="--i: ${i}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="6"/>`).join("");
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
  // The top: a soft light where it curves, and a gold trim along the front edge.
  const roofFrom = pt(W / 2, 0, DEPTH), roofTo = pt(W / 2, 0, MZ);
  const shineFrom = pan(W / 2, 0), shineTo = pan(W / 2, 1);

  return `<svg class="rl-cab-art" viewBox="0 0 1600 900" aria-hidden="true" fill="none" stroke="${INK}" stroke-width="6" stroke-linejoin="round" stroke-linecap="round">
  <!-- The screen sits further back than the marquee, and the side
       panel: it goes first, and the side, its gold edge and the marquee overlap it. -->
  <polygon points="${quad([T, MH + 5, SZ], [W - T, MH + 5, SZ], [W - T, PY, SZ], [T, PY, SZ])}" fill="${SCREEN_SURROUND}"/>
  <rect x="${left - 4}" y="${top - 4}" width="${width + 8}" height="${height + 8}" rx="10" fill="#050304" stroke="${GOLD}" stroke-width="5"/>
  <polygon points="${edge(0, T, FRONT.slice(2))}" fill="${GOLD}"/>
  <polygon points="${SIDE_PANEL}" fill="${PURPLE_DARK}"/>
  <clipPath id="rl-side-clip"><polygon points="${SIDE_PANEL}"/></clipPath>
  <path d="${sideLight}" stroke="${SIDE_LIGHT}" stroke-width="10" stroke-linecap="butt" clip-path="url(#rl-side-clip)"/>
  <path d="M${pt(0, MH, MZ).join(" ")} L${pt(0, MH + 5, SZ).join(" ")} L${pt(0, MH + 60, SZ).join(" ")}" stroke-linejoin="miter"/>
  <polygon points="${edge(0, T, FRONT.slice(0, 2))}" fill="${GOLD}"/>
  ${[GOLD, JADE, CREAM].map((c, i) => `<path d="${stripes[i]}" stroke="${c}" stroke-width="9" stroke-linecap="butt"/>`).join("")}
  ${sideFan()}
  <g transform="${art}" font-family="Shrikhand, serif" font-size="92" letter-spacing="8" text-anchor="middle" dominant-baseline="central">
    <text y="6" stroke="${INK}" stroke-width="24" fill="${INK}">GAMEMASTER</text>
    <text stroke="${INK}" stroke-width="22" fill="${INK}">GAMEMASTER</text>
    <text stroke="${JADE}" stroke-width="10" fill="${JADE}">GAMEMASTER</text>
    <text stroke="${INK}" stroke-width="4" fill="${CREAM}">GAMEMASTER</text>
  </g>
  <polygon points="${edge(W - T, W, FRONT.slice(0, 2))}" fill="${GOLD}"/>
  <polygon points="${edge(W - T, W, FRONT.slice(2))}" fill="${GOLD}"/>
  <polygon points="${roofPatch(0, W, MZ, DEPTH)}" fill="${ROOF}" stroke="none"/>
  ${roofDeco()}
  <defs><linearGradient id="rl-roof-shine" gradientUnits="userSpaceOnUse" x1="0" y1="${roofFrom[1]}" x2="0" y2="${roofTo[1]}">
    <stop offset="0" stop-color="#000" stop-opacity=".35"/><stop offset=".6" stop-color="#fff" stop-opacity=".05"/><stop offset="1" stop-color="#000" stop-opacity=".1"/></linearGradient></defs>
  <polygon points="${roofPatch(0, W, MZ, DEPTH)}" fill="url(#rl-roof-shine)" stroke="none"/>
  <polygon points="${roofPatch(0, W, MZ, MZ + TRIM_DEPTH)}" fill="${GOLD}" stroke="none"/>
  <path d="${line(roofLine(0, MZ + TRIM_DEPTH, MZ)[0], roofLine(W, MZ + TRIM_DEPTH, MZ)[0])}" stroke-width="2.5"/>
  <polygon points="${roofPatch(0, W, MZ, DEPTH)}"/>
  <polygon points="${quad([T, 0, MZ], [W - T, 0, MZ], [W - T, MH, MZ], [T, MH, MZ])}" fill="${SIGN_GLASS}"/>
    <polygon points="${quad([T, 0, MZ], [W - T, 0, MZ], [W - T, STRIP, MZ], [T, STRIP, MZ])}" fill="${RAIL}"/>
  <polygon points="${quad([T, MH - STRIP, MZ], [W - T, MH - STRIP, MZ], [W - T, MH, MZ], [T, MH, MZ])}" fill="${RAIL}"/>
  <path d="${line(pt(T + 10, 4, MZ), pt(W - T - 10, 4, MZ))} ${line(pt(T + 10, MH - STRIP + 4, MZ), pt(W - T - 10, MH - STRIP + 4, MZ))}" stroke="${GOLD}" stroke-width="2"/>
  <defs><filter id="rl-glow" x="-150%" y="-150%" width="400%" height="400%">
    <feGaussianBlur in="SourceGraphic" stdDeviation="5" result="blur"/>
    <feColorMatrix in="blur" type="matrix" values="1 0 0 0 0  0 .8 0 0 0  0 0 .3 0 0  0 0 0 1.6 0" result="warm"/>
    <feMerge><feMergeNode in="warm"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
  <g fill="${BULB}" stroke-width="3">${bulbs}</g>
  <path class="rl-cab-star" d="${stars}" fill="${GOLD}" stroke-width="3"/>
  <defs><linearGradient id="rl-panel-shine" gradientUnits="userSpaceOnUse" x1="0" y1="${shineFrom[1]}" x2="0" y2="${shineTo[1]}">
    <stop offset="0" stop-color="#fff" stop-opacity=".24"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>
  <polygon points="${quad([T, PY, SZ], [W - T, PY, SZ], [W - T, PY + 50, 0], [T, PY + 50, 0])}" fill="${PURPLE}"/>
  <polygon points="${quad([T, PY, SZ], [W - T, PY, SZ], [W - T, PY + 50, 0], [T, PY + 50, 0])}" fill="url(#rl-panel-shine)" stroke="none"/>
  ${trim}
  <g transform="${onPanel(pan(W * 0.44, 0.48))}">${TROPHY}</g>
  <polygon points="${quad([T, PY + 50, 0], [W - T, PY + 50, 0], [W - T, PY + 110, 0], [T, PY + 110, 0])}" fill="${LACQUER}"/>
  ${frontDeco()}
  <polygon points="${quad([T, PY + 50, 0], [W - T, PY + 50, 0], [W - T, PY + 110, 0], [T, PY + 110, 0])}"/>
  <g transform="${onPanel(pt(BASE.x, BASE.y, BASE.z))}"><circle r="15" fill="${INK}" stroke="none"/><circle r="10" fill="${STICK_BASE}" stroke="none"/></g>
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
  art.innerHTML = deepSpace() + drawing();   // numbers worked out here only: no outside text goes in
  const front = document.createElement("div");
  front.className = "rl-cab-drawing rl-cab-front";
  front.innerHTML = stick();
  // The sign's name, one lit letter at a time (so the win can light them in a wave);
  // the small word between the two big ones is in script (.rl-letter.small).
  let i = 0;
  const tiles = SIGN_NAME.flatMap(([word, small], k) => [
    ...(k ? [h("span", { class: "rl-tile-gap" })] : []),
    ...[...word].map((ch) => h("span", { class: "rl-letter" + (small ? " small" : ""), style: `--i: ${i++}` }, ch))]);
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
    rods.forEach((r) => { r.setAttribute("x2", String(x)); r.setAttribute("y2", String(y)); });
    ball.setAttribute("cx", String(x));
    ball.setAttribute("cy", String(y));
    shine?.setAttribute("cx", String(x - 7));
    shine?.setAttribute("cy", String(y - 8));
    if (p < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
