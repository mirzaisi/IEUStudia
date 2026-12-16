/* IEUStudia: the pictures of the screens before the app (sign-in, the first-start setup), drawn as SVG in the covers'
 * way (covers.js): flat shapes in one hue's --pic-0 ... --pic-5 and --sun, set by the .tone they sit in.
 *   Covers.entry(key)   "signin" | "welcome" | "pc" | "speech" | "ai" | "background" | "download" | "done":
 *                       a <span class="entry-pic tone"> with the picture, in that step's own hue */
(function () {
  "use strict";
  const C = window.Covers;
  if (!C) return;
  const F = (v) => `fill="var(--${v})"`;
  const S = (v, w = 4) => `fill="none" stroke="var(--${v})" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"`;
  const bar = (x, y, w, v = "pic-4", h = 8) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${h / 2}" ${F(v)}/>`;
  const svg = (body) => `<svg class="art" viewBox="0 0 320 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">${body}</svg>`;
  const ground = `<rect width="320" height="200" ${F("pic-1")}/><circle cx="292" cy="-10" r="120" ${F("pic-2")} opacity=".5"/><circle cx="-20" cy="214" r="90" ${F("pic-0")} opacity=".35"/>`;
  const tick = (x, y, r = 11, on = "sun") => `<circle cx="${x}" cy="${y}" r="${r}" ${F(on)}/><path d="m${x - r * 0.42} ${y}l${r * 0.3} ${r * 0.32} ${r * 0.55}-${r * 0.62}" ${S("pic-0", r * 0.26)}/>`;

  const ART = {
    // this PC, checked: a laptop whose screen lists its parts, each ticked
    pc: () => `${ground}<rect x="74" y="30" width="172" height="112" rx="12" ${F("pic-0")}/><rect x="84" y="40" width="152" height="92" rx="5" ${F("pic-5")}/>
      ${[0, 1, 2].map((i) => `${tick(104, 62 + i * 25, 8, i === 1 ? "sun" : "pic-3")}${bar(120, 58 + i * 25, [86, 64, 76][i], "pic-4")}`).join("")}
      <path d="M52 150h216l-14 18H66z" ${F("pic-4")}/><rect x="140" y="150" width="40" height="5" rx="2.5" ${F("pic-2")}/>`,
    // a lecture becomes text: the sound on the left, the page it turns into on the right
    speech: () => `${ground}${[18, 40, 66, 30, 54, 80, 46, 24, 60, 36].map((h, i) => `<rect x="${34 + i * 13}" y="${100 - h / 2}" width="8" height="${h}" rx="4" ${F(i === 5 ? "sun" : "pic-4")}/>`).join("")}
      <path d="M172 100h22m-8-9 9 9-9 9" ${S("pic-5", 5)}/><rect x="208" y="34" width="84" height="132" rx="10" fill="var(--paper)"/>
      ${bar(220, 50, 44, "pic-2", 9)}${[68, 82, 96, 110, 124, 138, 152].map((y, i) => bar(220, y, [60, 52, 58, 40, 60, 48, 30][i], i === 3 ? "sun" : "pic-4", 6)).join("")}`,
    // AI help: a question and its answer
    ai: () => `${ground}<path d="M46 44h132a14 14 0 0 1 14 14v34a14 14 0 0 1-14 14H82l-20 16v-16H46a14 14 0 0 1-14-14V58a14 14 0 0 1 14-14z" ${F("pic-4")}/>
      ${bar(48, 62, 104, "pic-1")}${bar(48, 80, 70, "pic-2")}
      <path d="M142 96h132a14 14 0 0 1 14 14v42a14 14 0 0 1-14 14h-16v16l-20-16h-96a14 14 0 0 1-14-14v-42a14 14 0 0 1 14-14z" fill="var(--paper)"/>
      ${bar(146, 114, 118, "pic-3")}${bar(146, 130, 96, "pic-4")}${bar(146, 146, 108, "pic-4")}
      <path d="M262 46l5 12 12 5-12 5-5 12-5-12-12-5 12-5z" ${F("sun")}/><path d="M290 82l3 6 6 3-6 3-3 6-3-6-6-3 6-3z" ${F("pic-5")}/>`,
    // in the background: the desktop with a new-lecture notification by the clock
    background: () => `${ground}<rect y="168" width="320" height="32" ${F("pic-0")}/>${[0, 1, 2, 3].map((i) => `<rect x="${118 + i * 24}" y="176" width="16" height="16" rx="4" ${F(i === 1 ? "pic-4" : "pic-2")}/>`).join("")}
      ${bar(270, 178, 30, "pic-3", 6)}${bar(276, 187, 18, "pic-2", 4)}
      <rect x="150" y="84" width="152" height="70" rx="12" fill="var(--paper)"/><circle cx="178" cy="119" r="16" ${F("sun")}/>
      <path d="M171 124v-7a7 7 0 0 1 14 0v7l3 3h-20zM176 130a3 3 0 0 0 4 0" ${S("pic-0", 3)}/>${bar(204, 106, 76, "pic-2", 8)}${bar(204, 122, 56, "pic-4", 6)}${bar(204, 134, 66, "pic-4", 6)}`,
    // the downloads: an arrow into the PC and the bar filling up
    download: () => `${ground}<circle cx="160" cy="84" r="50" ${F("pic-2")}/><circle cx="160" cy="84" r="36" ${F("pic-3")} opacity=".6"/>
      <path d="M160 58v48m-18-18 18 18 18-18" ${S("paper", 9)}/><rect x="70" y="150" width="180" height="14" rx="7" ${F("pic-0")}/><rect x="70" y="150" width="116" height="14" rx="7" ${F("sun")}/>`,
    // all set: a big tick with a little confetti
    done: () => `${ground}${tick(160, 96, 46)}${[[78, 52, "pic-4"], [240, 48, "sun"], [252, 140, "pic-5"], [70, 146, "pic-3"], [112, 30, "pic-5"], [214, 168, "pic-4"]].map(([x, y, v], i) => i % 2 ? `<rect x="${x}" y="${y}" width="12" height="12" rx="3" ${F(v)} transform="rotate(${20 + i * 17} ${x + 6} ${y + 6})"/>` : `<circle cx="${x}" cy="${y}" r="7" ${F(v)}/>`).join("")}`,
  };
  // each step its own hue, as each kind of made thing has one
  const HUE = { signin: 158, welcome: 158, pc: 217, speech: 20, ai: 262, background: 188, download: 142, done: 158 };
  const COURSE = { code: "IEU", display_name: "probability" };       // the cover the welcome and the sign-in show

  C.entry = (key) => {
    // (the sign-in's picture is a tall strip showing only the cover's right end: its sun moves in, not cut by the edge)
    const body = ART[key] ? svg(ART[key]()) : C.art(COURSE, key === "signin" && "tall");
    return `<span class="entry-pic tone ${ART[key] ? "" : "cover-pic"}" style="--h:${HUE[key] || 158}" aria-hidden="true">${body}</span>`;
  };
})();
