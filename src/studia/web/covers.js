/* IEUStudia: the pictures, drawn as SVG (nothing is loaded): a course's cover from its hue, and a picture for each kind
 * of thing made (videos, review sheet, study pack, cheatsheet, quiz, cards). Colours come from the nearest .tone
 * (--h, set from the course's code): --pic-0 (dark) ... --pic-5 (pale) and --sun, the one warm accent (styles.css).
 *   Covers.hue(c)            a stable hue for a course (from its code; the page's courses all differ)
 *   Covers.tone(c)           ' style="--h:217"' for an element with class "tone"
 *   Covers.pic(c)            the small square picture in lists (the sidebar)
 *   Covers.art(c, small)     the cover itself, to put in a .cover or .cc-cover
 *   Covers.kind(k, c)        a made thing's picture: "videos" | "prep" | "pack" | "sheet" | "quiz" | "cards"
 *   Covers.kindHue(k)        that kind's own hue (for a small tinted icon)
 *   Covers.lecture(c, n)     a lecture recording's picture in the course's colours (n: 0 board, 1 screen, 2 hall, 3 page) */
(function () {
  "use strict";
  const svg = (w, h, body, fit = "xMidYMid slice") => `<svg class="art" viewBox="0 0 ${w} ${h}" preserveAspectRatio="${fit}" aria-hidden="true" focusable="false">${body}</svg>`;
  const F = (v) => `fill="var(--${v})"`;
  const St = (v, w = 4, x = "") => `fill="none" stroke="var(--${v})" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" ${x}`;
  const bellPts = (mu, s, h, base, x0, x1) => { const p = []; for (let x = x0; x <= x1 + 0.1; x += (x1 - x0) / 56) p.push(`${x.toFixed(1)} ${(base - h * Math.exp(-((x - mu) ** 2) / (2 * s * s))).toFixed(1)}`); return p; };
  const bell = (mu, s, h, base, x0, x1) => `M${x0} ${base}L${bellPts(mu, s, h, base, x0, x1).join("L")}L${x1} ${base}Z`;
  const line = (mu, s, h, base, x0, x1) => `M${bellPts(mu, s, h, base, x0, x1).join("L")}`;

  // ---- covers: flat, few shapes; the quiet part left of x = 0 fills a wide header
  const COVER = {
    prob(small) {
      const dots = [[310, 78], [352, 44], [500, 84], [540, 40], [548, 128], [270, 128], [592, 66]], sun = small === "tall" ? [706, 118] : small ? [610, 132] : [424, 158];
      return `<rect width="800" height="400" ${F("pic-1")}/><g opacity=".55"><path d="${bell(-470, 210, 250, 400, -1200, 300)}" ${F("pic-2")} opacity=".6"/><path d="${bell(20, 170, 170, 400, -600, 560)}" ${F("pic-2")}/><path d="${line(-200, 130, 190, 400, -700, 300)}" ${St("pic-3", 3, 'stroke-dasharray="2 11"')}/>${[[-60, 70], [40, 120], [130, 54], [250, 100], [-220, 110], [-340, 60], [-520, 90]].map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="${4 + (i % 3) * 2}" ${F("pic-3")}/>`).join("")}</g><circle cx="${sun[0]}" cy="${sun[1]}" r="64" ${F("sun")}/>${dots.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="${4 + (i % 3) * 2}" ${F("pic-4")} opacity=".75"/>`).join("")}
        <path d="${bell(690, 120, 250, 400, 280, 860)}" ${F("pic-2")}/><path d="${bell(470, 92, 206, 400, 120, 820)}" ${F("pic-3")}/><path d="${bell(640, 70, 150, 400, 360, 860)}" ${F("pic-4")}/><path d="${bell(560, 150, 74, 400, 0, 1000)}" ${F("pic-0")}/>
        <path d="${line(470, 92, 206, 400, 400, 720)}" ${St("pic-5", 3, 'stroke-dasharray="2 11"')}/>`;
    },
    circ() {
      return `<rect width="800" height="400" ${F("pic-1")}/><g opacity=".75"><path d="M300 92H70l-60 60h-330l-50-50h-700M300 310H120l-50-50H-210l-60 60h-700M-40 152v60l-40 48M-480 102v80l60 60v78" ${St("pic-2", 9)}/>${[[10, 152], [-40, 152], [-80, 260], [-210, 260], [-480, 102], [-420, 320], [120, 310]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="13" ${F("pic-2")}/>`).join("")}</g><circle cx="640" cy="200" r="190" ${F("pic-2")}/><circle cx="640" cy="200" r="118" ${F("pic-3")} opacity=".55"/>
        <path d="M300 92h92l14-26 22 52 22-52 22 52 22-52 22 52 14-26h260M300 310h150M490 310h320M450 278v64M490 278v64" ${St("pic-4", 9)}/>
        <path d="M380 200c26-84 66-84 92 0s66 84 92 0 66-84 92 0 66 84 92 0 40-60 70-70" ${St("sun", 11)}/>
        <path d="M338 92v218" ${St("pic-4", 9)}/>${[[338, 92], [338, 310], [716, 92], [716, 310]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="13" ${F("pic-5")}/>`).join("")}<path d="M716 92v218" ${St("pic-4", 9)}/>`;
    },
    digi() {
      let b = "";
      const tone = ["pic-1", "pic-2", "pic-0", "pic-3", "pic-2", "pic-4", "pic-1", "pic-3", "pic-2", "pic-5"];
      for (let y = 0; y < 6; y++) for (let x = 0; x < 10; x++) { const n = (x * 7 + y * 13 + x * y * 3) % 10; if (x + 1 > (n % 3)) b += `<rect x="${288 + x * 54}" y="${14 + y * 54}" width="46" height="46" rx="11" fill="var(--${tone[n]})" opacity="${Math.min(1, 0.25 + x * 0.11)}"/>`; }
      for (let y = 0; y < 6; y++) for (let x = -20; x < 0; x++) if ((x * x * 5 + y * 7 + x * y * 3 + 400) % 5 < 2) b += `<rect x="${288 + x * 54}" y="${14 + y * 54}" width="46" height="46" rx="11" fill="var(--${(x + y) % 3 ? "pic-2" : "pic-0"})" opacity=".38"/>`;
      return `<rect width="800" height="400" ${F("pic-1")}/>${b}<path d="M330 362v-46h70v46h54v-46h100v46h48v-46h66v46h70v-46h80" ${St("sun", 11)}/>`;
    },
    lin() {
      let g = "";
      for (let i = -22; i < 9; i++) g += `<path d="M${330 + i * 62} 400 ${470 + i * 62} 0" ${St("pic-2", 2.5)}/>${i < -2 ? "" : `<path d="M-1200 ${50 + i * 46}H870" ${St("pic-2", 2.5)}/>`}`;
      return `<rect width="800" height="400" ${F("pic-1")}/>${g}<path d="M420 322 520 90l230 0-100 232z" ${F("pic-3")} opacity=".9"/><path d="M420 322 600 178l200 60-180 144z" ${F("pic-4")} opacity=".72"/>
        <path d="M420 322 600 178" ${St("pic-5", 9)}/><path d="m564 180 38-4-10 37" ${St("pic-5", 9)}/><path d="M420 322 516 100" ${St("sun", 11)}/><path d="m484 128 33-32 12 45" ${St("sun", 11)}/><circle cx="420" cy="322" r="13" ${F("pic-5")}/>`;
    },
    proj() {
      const cube = (x, y, top = "pic-4", l = "pic-3", r = "pic-2", s = 46) => `<path d="M${x} ${y}l${s} ${s * 0.56}-${s} ${s * 0.56}-${s}-${s * 0.56}z" ${F(top)}/><path d="M${x - s} ${y + s * 0.56}v${s}l${s} ${s * 0.56}v-${s}z" ${F(l)}/><path d="M${x + s} ${y + s * 0.56}v${s}l-${s} ${s * 0.56}v-${s}z" ${F(r)}/>`;
      const p = [];
      for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) { const h = [3, 2, 1, 0][k] - (r === 1 && k === 0 ? 0 : r > 1 ? r - 1 : 0); for (let z = 0; z <= Math.max(h, 0); z++) p.push([600 + (k - r) * 46, 150 + (k + r) * 25.8 - z * 46 + 40, r + k === 0 && z === Math.max(h, 0)]); }
      const far = [[250, 250, 1], [158, 300, 1], [66, 250, 0], [-60, 300, 2], [-152, 250, 1], [-300, 300, 1], [-392, 250, 0], [-520, 300, 1]].flatMap(([x, y, n]) => [...Array(n + 1)].map((_, z) => cube(x, y - z * 46, "pic-2", "pic-0", "pic-1"))).join("");
      return `<rect width="800" height="400" ${F("pic-1")}/><g opacity=".5">${far}</g><circle cx="610" cy="210" r="186" ${F("pic-0")} opacity=".5"/>${p.map(([x, y, top]) => (top ? cube(x, y, "sun", "pic-4", "pic-3") : cube(x, y))).join("")}`;
    },
  };
  const ARTS = Object.keys(COVER);

  // ---- a course: its hue and its picture, both from its code, so they stay the same on every PC and every term
  const HUES = [217, 330, 158, 262, 20, 188, 290, 142, 240, 350];
  const hash = (s) => { let h = 5381; for (const ch of String(s || "")) h = ((h * 33) ^ ch.charCodeAt(0)) >>> 0; return h; };
  const keyOf = (c) => String((c && (c.code || c.display_name || c.id)) || "").toUpperCase().replace(/\s+/g, " ").trim();
  // each code has a hue of its own; among the page's courses (St.S.courses, in code order) one whose hue is taken
  // already moves on to the next free one, so no two of this term's courses look alike
  let placedFor = null, placed = new Map();
  function place() {
    const list = ((window.Studia || {}).S || {}).courses || [];
    const keys = [...new Set(list.map(keyOf).filter(Boolean))].sort();
    const sig = keys.join("|");
    if (sig === placedFor) return placed;
    placedFor = sig; placed = new Map();
    const used = new Set();
    for (const k of keys) {
      if (used.size === HUES.length) used.clear();          // (more courses than hues: the next round repeats them)
      let i = hash(k) % HUES.length;
      while (used.has(i)) i = (i + 1) % HUES.length;
      used.add(i); placed.set(k, HUES[i]);
    }
    return placed;
  }
  const hue = (c) => { const k = keyOf(c); return place().get(k) ?? HUES[hash(k) % HUES.length]; };
  function artOf(c) {
    const words = `${keyOf(c)} ${String((c && (c.display_name || c.name)) || "")}`.toLowerCase();
    if (/probab|statist|olasılık|istatist/.test(words)) return "prob";
    if (/linear|matri|algebra|cebir|vector/.test(words)) return "lin";
    if (/digital|logic|sayısal|mantık/.test(words)) return "digi";
    if (/circuit|electr|devre|elektr|signal|sinyal/.test(words)) return "circ";
    if (/project|graduat|design|proje|bitirme|tasarım/.test(words)) return "proj";
    return ARTS[hash(keyOf(c) + "#") % ARTS.length];
  }
  const tone = (c) => ` style="--h:${hue(c)}"`;
  const art = (c, small) => svg(800, 400, COVER[artOf(c)](small), "xMaxYMid slice");
  const pic = (c) => `<span class="course-pic tone"${tone(c)} aria-hidden="true">${art(c, true)}</span>`;

  // ---- the made things: one ink on one pale ground, the kind's own colour (--kind) on one part only
  const P = (x, y, w, h, r = 0, rx = 8) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}" fill="var(--paper)" stroke="var(--tone-line)" stroke-width="1.5" ${r ? `transform="rotate(${r} ${x + w / 2} ${y + h / 2})"` : ""}/>`;
  const strip = (x, y, w, v = "pic-4", h = 6, o = 1) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${h / 2}" fill="var(--${v})" opacity="${o}"/>`;
  const KIND = {
    videos: () => `<rect x="76" y="18" width="136" height="80" rx="12" fill="var(--pic-4)" opacity=".55" transform="rotate(5 144 58)"/><rect x="34" y="34" width="156" height="92" rx="14" fill="var(--pic-2)"/><path d="${bell(112, 26, 42, 126, 34, 190)}" fill="var(--pic-5)" opacity=".2"/><circle cx="112" cy="78" r="23" fill="var(--paper)"/><path d="M105 67v22l18-11z" fill="var(--kind)"/>${strip(46, 114, 132, "pic-5", 5, 0.4)}${strip(46, 114, 52, "kind", 5)}`,
    guide: () => `${P(92, 14, 98, 128, 6)}${P(52, 12, 102, 134)}${strip(64, 26, 54, "pic-2", 9)}${strip(64, 43, 78)}${strip(64, 54, 70)}<rect x="64" y="67" width="78" height="38" rx="6" fill="var(--pic-5)"/><path d="${bell(103, 13, 26, 101, 68, 138)}" fill="var(--kind)"/>${strip(64, 113, 78)}${strip(64, 124, 62)}${strip(64, 135, 74)}`,
    sheet: () => `${P(36, 12, 168, 132)}${strip(48, 23, 60, "pic-2", 8)}${[[48, 38], [124, 38], [48, 88], [124, 88]].map(([x, y], i) => `<rect x="${x}" y="${y}" width="68" height="${i < 2 ? 42 : 48}" rx="6" fill="var(--pic-5)"/>${strip(x + 7, y + 8, 34, i === 1 ? "kind" : "pic-2", 5)}${strip(x + 7, y + 18, 52, "pic-4", 4)}${strip(x + 7, y + 27, 44, "pic-4", 4)}`).join("")}`,
    quiz: () => `${P(40, 14, 160, 126, 0, 14)}${strip(56, 30, 106, "pic-2", 8)}${[[50, 0], [78, 1], [106, 0]].map(([y, on]) => `<rect x="56" y="${y}" width="128" height="22" rx="11" fill="var(--${on ? "kind" : "pic-5"})"/><circle cx="68" cy="${y + 11}" r="6" fill="var(--paper)"/>${on ? `<path d="m64.5 89 2.5 2.8 4.8-5" fill="none" stroke="var(--kind)" stroke-width="2.2" stroke-linecap="round"/>` : ""}${strip(82, y + 8, [64, 78, 50][(y - 50) / 28], on ? "paper" : "pic-4")}`).join("")}`,
    cards: () => `<rect x="66" y="28" width="108" height="98" rx="14" fill="var(--pic-4)" opacity=".5" transform="rotate(-11 120 140)"/><rect x="66" y="26" width="108" height="98" rx="14" fill="var(--kind)" transform="rotate(9 120 140)"/>${P(62, 26, 112, 104, 0, 14)}<text x="118" y="88" text-anchor="middle" font-family="Segoe UI Variable Display, Segoe UI, sans-serif" font-weight="700" font-size="42" fill="var(--pic-2)">?</text>${strip(88, 106, 60)}`,
  };
  // the app's kinds of made things → the picture and the kind's hue
  const KINDS = { videos: ["videos", 25], prep: ["guide", 200], pack: ["guide", 150], sheet: ["sheet", 290], quiz: ["quiz", 330], cards: ["cards", 45] };
  function kind(k, c) {
    const [draw, kh] = KINDS[k] || KINDS.videos;
    return `<span class="kind-pic tone" style="--kh:${kh};--h:${c ? hue(c) : 230}" aria-hidden="true">${svg(240, 150, KIND[draw](), "xMidYMin meet")}</span>`;
  }

  const kindHue = (k) => (KINDS[k] || KINDS.videos)[1];

  // ---- a lecture: the lecturer's own recording, drawn from the course's figures (the board shows one of them)
  //   Covers.lecture(c, scene)   scene 0 at the board, 1 the screen, 2 the hall, 3 the page under the camera
  const FIG = {
    area: (a, b) => `<path d="${bell(150, 42, 92, 138, 20, 290)}" fill="var(--${b})" opacity=".35"/><path d="M150 138L${bellPts(150, 42, 92, 138, 150, 214).join("L")}L214 138Z" ${F("sun")}/><path d="${line(150, 42, 92, 138, 20, 290)}" ${St(a, 5)}/><path d="M18 138h276" ${St(a, 4)}/>`,
    table: (a, b) => { let r = ""; for (let y = 0; y < 5; y++) for (let x = 0; x < 7; x++) { const hit = x === 4 && y === 2, on = x === 4 || y === 2; r += `<rect x="${42 + x * 34}" y="${38 + y * 22}" width="29" height="17" rx="4" fill="var(--${hit ? "sun" : on ? a : b})" opacity="${hit ? 1 : on ? 0.75 : 0.35}"/>`; } return r; },
    full: (a, b) => `${[0, 1, 2, 3, 4].map((i) => `<path d="M${36 + i * 50} 142q25-150 50 0z" ${F(i % 2 ? b : "sun")} opacity="${i % 2 ? 0.6 : 1}"/><path d="M${36 + i * 50} 142q25-150 50 0" ${St(a, 5)}/>`).join("")}<path d="M24 142h276M24 40v112" ${St(a, 4)}/>`,
    wire: (a, b) => `<path d="M56 78V48h48l8-13 15 26 15-26 15 26 15-26 8 13h66v40M246 104v46H56v-30" ${St(a, 6)}/><circle cx="56" cy="100" r="21" ${F("sun")}/><path d="M46 100q5-12 10 0t10 0" ${St(a, 4)}/><path d="M226 88h40M226 104h40" ${St(b, 7)}/><path d="M150 48v102" ${St(b, 4, 'stroke-dasharray="1 9"')}/>`,
    clock: (a, b) => `<path d="M30 66V42h30v24h30V42h30v24h30V42h30v24h30V42h30v24h30" ${St(a, 6)}/><path d="M30 108h44V84h72v24h62V84h62" ${St(b, 6)}/><path d="M30 150h90v-24h90v24h60" ${St("sun", 7)}/><path d="M120 34v122M210 34v122" ${St(a, 2, 'stroke-dasharray="3 7"')}/>`,
    gate: (a, b) => `<path d="M112 44h42a48 48 0 0 1 0 96h-42z" fill="var(--${b})" opacity=".4"/><path d="M112 44h42a48 48 0 0 1 0 96h-42zM46 68h66M46 116h66M202 92h56" ${St(a, 6)}/><circle cx="46" cy="68" r="11" ${F("sun")}/><circle cx="46" cy="116" r="11" ${F(b)}/><circle cx="264" cy="92" r="13" ${F("sun")}/>`,
    vec: (a, b) => `${[0, 1, 2, 3, 4, 5].map((i) => `<path d="M40 ${38 + i * 24}h236" ${St(b, 2)}/><path d="M${40 + i * 47} 38v120" ${St(b, 2)}/>`).join("")}<path d="M87 134 134 62l94 0-47 72z" fill="var(--${b})" opacity=".5"/><path d="M87 134h94m-14-11 15 11-15 11" ${St(a, 7)}/><path d="m87 134 45-69m-18 4 19-5 3 19" ${St("sun", 7)}/>`,
    mat: (a, b) => `<path d="M84 34H66v124h18M228 34h18v124h-18" ${St(a, 7)}/>${[0, 1, 2].flatMap((y) => [0, 1, 2].map((x) => `<rect x="${89 + x * 46}" y="${44 + y * 37}" width="38" height="29" rx="7" fill="var(--${x === y ? "sun" : b})" opacity="${x === y ? 1 : 0.5}"/>`)).join("")}`,
    bars: (a, b) => `${[44, 70, 58, 96, 84].map((h, i) => `<rect x="${52 + i * 44}" y="${144 - h}" width="30" height="${h}" rx="6" fill="var(--${i === 3 ? "sun" : b})" opacity="${i === 3 ? 1 : 0.65}"/>`).join("")}<path d="M36 146h244M36 40v106" ${St(a, 5)}/>`,
    flow: (a, b) => `<path d="M100 66h34M208 66h24v46M196 128h-60" ${St(a, 5)}/><rect x="36" y="44" width="66" height="44" rx="10" fill="var(--${b})" opacity=".6"/><rect x="134" y="44" width="74" height="44" rx="10" ${F("sun")}/><rect x="196" y="108" width="74" height="44" rx="10" fill="var(--${b})" opacity=".6"/><rect x="62" y="108" width="74" height="44" rx="10" ${F(a)}/>`,
  };
  const FIGS = { prob: ["table", "area"], circ: ["wire", "full"], digi: ["gate", "clock"], lin: ["mat", "vec"], proj: ["flow", "bars"] };
  const SKIN = 'fill="var(--skin, #f0bf98)"', SKIN2 = 'fill="var(--skin2, #dba178)"';
  // one lecturer drawing per course (only the hair differs)
  const speaker = (n) => {
    const hair = [
      ["", '<path d="M251 76c-3-20 6-29 18-29s20 9 17 29c-3-9-7-13-17-13s-15 4-18 13z"/>'],
      ['<path d="M248 112c-2-12-1-24 0-36 1-18 9-28 21-28s20 10 21 28c1 12 2 24 0 36z"/>', '<path d="M253 74c2-12 12-11 20-16 4 4 10 6 12 16 2-16-6-24-16-24s-18 8-16 24z"/>'],
      ["", '<path d="M254 82c1 14 7 20 15 20s14-6 15-20c-3 5-6 6-15 6s-12-1-15-6z"/>'],
      ['<circle cx="269" cy="44" r="10"/>', '<path d="M252 76c-2-19 6-27 17-27s19 8 17 27c-3-11-9-13-17-13s-14 2-17 13z"/>'],
      ['<path d="M250 94c-3-8-2-16-1-22 2-16 10-23 20-23s18 7 20 23c1 6 2 14-1 22z"/>', '<path d="M253 76c4-12 14-8 31-14 0 5 1 9 1 14 2-18-5-26-16-26s-18 8-16 26z"/>'],
    ][n] || ["", ""];
    return `<g ${F("pic-0")}>${hair[0]}</g><path d="M234 180v-40c0-22 13-33 29-35h12c16 2 29 13 29 35v40z" ${F("pic-4")}/><path d="M262 92h14v14l-7 9-7-9z" ${SKIN2}/><path d="m255 106 7-3 7 12 7-12 7 3-14 20z" fill="#fff"/>
      <ellipse cx="269" cy="76" rx="15.5" ry="18.5" ${SKIN}/><g ${F("pic-0")}>${hair[1]}</g>${n === 2 ? `<g ${St("pic-0", 2)}><circle cx="263" cy="76" r="5"/><circle cx="276" cy="76" r="5"/></g>` : ""}
      <path d="m246 124-18 12-11-30" ${St("pic-4", 14)}/><path d="m246 126-18 11" ${St("pic-3", 3)} opacity=".7"/><circle cx="215" cy="99" r="7" ${SKIN}/><path d="m213 96-9-13" stroke="var(--skin, #f0bf98)" stroke-width="4.5" stroke-linecap="round" fill="none"/>`;
  };
  const room = `<rect width="320" height="180" ${F("pic-1")}/><path d="M0 0h320v180z" ${F("pic-2")} opacity=".35"/><path d="M0 146h320v34H0z" ${F("pic-0")}/>`;
  const wall = (x, fig) => `<rect x="${x + 4}" y="21" width="192" height="116" rx="7" ${F("pic-0")} opacity=".45"/><rect x="${x}" y="14" width="192" height="116" rx="7" fill="#fff"/><rect x="${x + 12}" y="24" width="52" height="6" rx="3" ${F("pic-3")}/><g transform="translate(${x - 6} 17) scale(.65)">${fig("pic-2", "pic-3")}</g>`;
  const SCENES = [
    (fig, who) => `${room}${wall(18, fig)}${speaker(who)}`,
    (fig) => `<rect width="320" height="180" ${F("pic-3")}/><rect x="14" y="12" width="292" height="146" rx="6" ${F("pic-4")}/><rect x="21" y="19" width="278" height="132" rx="3" ${F("pic-0")}/><g transform="translate(6 14) scale(.76)">${fig("pic-5", "pic-4")}</g><g ${St("pic-4", 3.5)} opacity=".8"><path d="M238 48h44M238 62h30M238 76h38M238 104h24M238 118h40"/></g><rect x="58" y="154" width="22" height="5" rx="2.5" fill="#fff"/><rect x="88" y="154" width="14" height="5" rx="2.5" ${F("sun")}/>`,
    (fig) => `<rect width="320" height="180" ${F("pic-0")}/><path d="M160 0 22 128h276z" ${F("pic-1")} opacity=".8"/><rect x="62" y="14" width="196" height="112" rx="4" fill="#fff"/><g transform="translate(58 14) scale(.64)">${fig("pic-2", "pic-3")}</g><g ${F("pic-2")}>${[26, 82, 138, 194, 250, 306].map((x) => `<circle cx="${x}" cy="142" r="11"/><path d="M${x - 20} 180c0-18 9-25 20-25s20 7 20 25z"/>`).join("")}</g><g ${F("pic-1")}>${[-2, 54, 110, 166, 222, 278].map((x) => `<circle cx="${x}" cy="160" r="13"/><path d="M${x - 25} 196c0-18 11-22 25-22s25 4 25 22z"/>`).join("")}</g>`,
    (fig) => `<rect width="320" height="180" ${F("pic-4")}/><g transform="rotate(-3 160 90)"><rect x="26" y="10" width="262" height="190" rx="6" ${F("pic-3")} opacity=".5" transform="translate(5 6)"/><rect x="26" y="10" width="262" height="190" rx="6" fill="#fff"/><rect x="44" y="24" width="84" height="7" rx="3.5" ${F("pic-3")}/><g transform="translate(10 22) scale(.86)">${fig("pic-1", "pic-3")}</g></g><path d="m238 118 52-58 14 12-52 58-19 8z" ${F("pic-0")}/><path d="m238 118-5 20 19-8z" ${F("sun")}/>`,
  ];
  function lecture(c, scene = 0) {
    const figs = FIGS[artOf(c)] || FIGS.prob, n = scene % SCENES.length;
    const body = SCENES[n](FIG[figs[n % 2]], hash(keyOf(c)) % 5);
    return `<span class="lecture-pic tone"${tone(c)} aria-hidden="true">${svg(320, 180, body)}</span>`;
  }

  window.Covers = { hue, tone, art, pic, kind, artOf, kindHue, lecture };
})();
