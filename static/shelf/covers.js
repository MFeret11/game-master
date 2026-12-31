// The front of each box, drawn in code: one flat color, one big picture, one title.
// Square, 300 by 300. A game without a drawing gets its name in big letters (boxes.js).

const title = (words, y, size, fill, font = "League Gothic", extra = "") =>
  `<text x="150" y="${y}" text-anchor="middle" font-family="${font}" font-size="${size}" fill="${fill}" ${extra}>${words}</text>`;
const face = (x, y, r, fill, look) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}"/>
  <circle cx="${x - r * .35}" cy="${y - r * .1}" r="${r * .25}" fill="#fff"/><circle cx="${x + r * .35}" cy="${y - r * .1}" r="${r * .25}" fill="#fff"/>
  <circle cx="${x - r * .35 + look[0]}" cy="${y - r * .1 + look[1]}" r="${r * .12}" fill="#1c1b22"/><circle cx="${x + r * .35 + look[0]}" cy="${y - r * .1 + look[1]}" r="${r * .12}" fill="#1c1b22"/>
  <path d="M${x - r * .3} ${y + r * .5}q${r * .3} ${r * .12 * look[2]} ${r * .6} 0" stroke="#1c1b22" stroke-width="4" fill="none" stroke-linecap="round"/>`;
const house = (x, wall, roof, flip) => `<g transform="translate(${x} 0) scale(${flip ? -1 : 1} 1)">
  <path d="M-52 130L6 78L64 130Z" fill="${roof}"/><rect x="-42" y="128" width="96" height="84" fill="${wall}"/>
  <rect x="-20" y="144" width="18" height="18" fill="#fff4d6"/><rect x="18" y="144" width="18" height="18" fill="#fff4d6"/>
  <path d="M-26 138l26 8M38 138l-24 8" stroke="#1c1b22" stroke-width="5" stroke-linecap="round"/><ellipse cx="10" cy="188" rx="20" ry="15" fill="#1c1b22"/><path d="M-4 194q14 -9 28 0q-4 9 -14 9t-14 -9Z" fill="#e2574c"/></g>`;

const art = {
  "Paper Airplane": `<rect width="300" height="300" fill="#2f8fc4"/><circle cx="235" cy="225" r="150" fill="#57aedb"/>
    <path d="M20 196C62 222 108 204 98 172S42 160 66 200S140 214 158 172" fill="none" stroke="#fff" stroke-width="5" stroke-dasharray="3 13" stroke-linecap="round"/>
    <path d="M272 42L48 104L128 134Z" fill="#fff"/><path d="M272 42L128 134L140 200Z" fill="#a9c6d6"/><path d="M272 42L160 146L140 200Z" fill="#7fa6bb"/><path d="M272 42L160 146L222 180Z" fill="#fff"/>
    ${title("PAPER AIRPLANE", 278, 58, "#10283a")}`,
  "Mental Division": `<rect width="300" height="300" fill="#eeb32b"/>${face(150, 54, 40, "#d8402f", [0, 5, -3])}
    <rect x="42" y="106" width="216" height="26" rx="13" fill="#1c1b22"/>${face(150, 184, 40, "#24569a", [0, -5, -3])}
    ${title("MENTAL DIVISION", 282, 56, "#1c1b22")}`,
  "Sock Toss": `<rect width="300" height="300" fill="#e2574c"/><path d="M40 200Q110 -40 214 118" fill="none" stroke="#ffd9c9" stroke-width="5" stroke-dasharray="2 14" stroke-linecap="round"/>
    <g transform="rotate(-24 96 82)"><path d="M70 24h46v62l40 26q16 14 2 30q-12 10 -28 4L78 120q-8 -5 -8 -16Z" fill="#fff4e2"/><path d="M70 24h46v14H70zM70 50h46v12H70z" fill="#1f6f6b"/><path d="M118 87l38 25q16 14 2 30q-12 10 -28 4l-10 -5q18 -22 -2 -54Z" fill="#1f6f6b"/></g>
    <path d="M176 140h94l-14 82h-66Z" fill="#cfd6da"/><ellipse cx="223" cy="140" rx="47" ry="13" fill="#38424a"/><path d="M178 134Q223 72 268 134" fill="none" stroke="#38424a" stroke-width="5"/>
    ${title("SOCK TOSS", 280, 43, "#fff4e2", "Alfa Slab One")}`,
  "Household Quarrel": `<rect width="300" height="300" fill="#2d7d5a"/><path d="M0 206h300v94H0z" fill="#1d5a40"/>${house(76, "#f2c14e", "#b8432f", false)}${house(224, "#e8e2d2", "#2a4d7c", true)}
    <path d="M150 20l12 30 30 -14 -14 30 26 14H96l26 -14 -14 -30 30 14Z" fill="#e2574c"/>
    ${title("HOUSEHOLD", 246, 37, "#fff4d6", "Alfa Slab One")}${title("QUARREL", 286, 43, "#f2c14e", "Alfa Slab One")}`,
  "Staring Contest": `<rect width="300" height="300" fill="#16343c"/>
    ${[[78, 1], [222, -1]].map(([x, way]) => `<circle cx="${x}" cy="118" r="70" fill="#f7f1e6"/>
      <path d="M${x - way * 66} 100l${way * 22} 8l${way * 8} -10M${x - way * 66} 138l${way * 24} -6l${way * 8} 12M${x - way * 40} 172l${way * 14} -18" stroke="#d8402f" stroke-width="3.5" fill="none"/>
      <circle cx="${x + way * 28}" cy="118" r="33" fill="${way > 0 ? "#e39b2d" : "#3f9fbf"}"/><circle cx="${x + way * 32}" cy="118" r="17" fill="#16181d"/><circle cx="${x + way * 32 - 7}" cy="110" r="6" fill="#fff"/>`).join("")}
    ${title("STARING", 236, 50, "#f7f1e6", "Alfa Slab One")}${title("CONTEST", 284, 50, "#e39b2d", "Alfa Slab One")}`,
  "Balloon Pop": `<rect width="300" height="300" fill="#f3e3cb"/><path d="M150 214q-20 30 4 50t-6 46" fill="none" stroke="#3a2b2b" stroke-width="4"/>
    <ellipse cx="150" cy="106" rx="104" ry="112" fill="#d8402f"/><path d="M136 214h28l8 16h-44Z" fill="#a92c1f"/><path d="M80 78q8 -34 42 -46" fill="none" stroke="#f3a08f" stroke-width="13" stroke-linecap="round"/>
    <path d="M298 52L252 70" stroke="#3a2b2b" stroke-width="5" stroke-linecap="round"/><circle cx="296" cy="53" r="13" fill="#24569a"/>
    ${title("BALLOON", 108, 35, "#fff4e2", "Alfa Slab One")}${title("POP", 162, 56, "#fff4e2", "Alfa Slab One")}`,
};
/** The color of the rest of the box, to go with the drawing. */
export const COVER_COLOR = {
  "Paper Airplane": "#2f8fc4", "Mental Division": "#eeb32b", "Household Quarrel": "#2d7d5a",
  "Staring Contest": "#16343c", "Sock Toss": "#e2574c", "Balloon Pop": "#d8402f",
};

export const cover = (name) => (art[name] ? `<svg viewBox="0 0 300 300" role="img" aria-label="${name}">${art[name]}</svg>` : "");
