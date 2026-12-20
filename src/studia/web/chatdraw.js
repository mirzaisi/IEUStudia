/* IEUStudia: drawings in chat answers. The chat's AI may answer with one ```svg or ```html block (a circuit, a graph,
 * a diagram, a small demo with a slider: chat.py DRAW_LINE); the answer shows it drawn, with "Save as picture" (an SVG
 * drawing: a PNG, picture), "Open larger" and a small ⋯ menu where its code is, worded for students ("See how it's
 * made", "Copy its code": 5.1.0, the owner: a student who wanted a picture never meets its code on the bar). A block
 * still being written shows a short line instead, and is drawn once it is closed; an answer stopped in the middle of
 * one keeps it as code.
 *
 * What the AI writes is not trusted (a file the student added could steer it). Each drawing runs in its own frame:
 *   - <iframe sandbox="allow-scripts" srcdoc="…">: an opaque origin, so it can't reach this page, window.pywebview or
 *     the app; no forms, pop-ups, new windows, dialogs, downloads or navigating the window.
 *   - its document is made here, and its first element is a Content-Security-Policy: nothing is loaded from anywhere
 *     (no network, no other frames, no forms); only its own inline script, styles and data: pictures and fonts.
 *   - the AI's code is read inertly (inside a <template>), <meta http-equiv> (a refresh), <base>, <link> and
 *     speculation rules are taken out, and WebRTC (which no CSP covers) is removed, before it is put in the page.
 *   - a frame can always navigate itself (a link, its script setting location), and nothing in a page can stop that:
 *     the window keeps it off the network (app.py: nothing but the app's few picture servers is reached, no page is
 *     fetched, a frame stays on its own document, and frames inside a drawing never get one). So drawings are shown
 *     only where those guards are in: S.boot.draw (WebView2 on Windows); elsewhere a drawing is a line that says it
 *     can't be shown on this PC, its code behind its ⋯ menu.
 * The page only takes three things from a frame, each checked to come from that very frame (onMessage): its height, a
 * number; its own channel to the page, the first one it gives (gotPort: the page's own messages don't reach a
 * sandboxed frame from the app's file: page); and on that channel, only while the page waits for it after Save as
 * picture, a PNG's data: URL (nothing else is taken, and the app checks again that it is a PNG before it saves it:
 * api.chat_save_picture). The frame's sandbox is as it was: the picture is made inside it and handed over, nothing is
 * loaded or saved from in there.
 * Plugs into app.js through window.Studia (mdRender calls drawBlock; renderChatMsg calls drawKeep). */
(function () {
  "use strict";
  const St = window.Studia;
  const { esc, I, toast, A } = St;

  const MAX_CHARS = 200 * 1000;           // a drawing's code drawn at most (about 200 KB); bigger: shown as code
  const MIN_H = 40, MAX_H = 560, FIRST_H = 300;   // px: the frame's height (taller: it scrolls, or Open larger)
  const LANGS = { svg: "SVG", html: "HTML" };
  const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; " +
    "font-src data:; connect-src 'none'; frame-src 'none'; child-src 'none'; worker-src 'none'; object-src 'none'; " +
    "form-action 'none'; base-uri 'none'";
  // the frame's own page: a sheet as tall as what is on it (a page made to fill its window would grow with the frame,
  // step by step), the AI's code read inertly in a template, then cleaned and put in
  const BASE_CSS = "html{background:var(--paper);color:var(--ink);color-scheme:light;font:14px/1.5 \"Segoe UI Variable Text\",\"Segoe UI\",system-ui,sans-serif}" +
    "html,body{height:auto!important;min-height:0!important}body{margin:8px}body.svg{text-align:center}" +
    "svg{max-width:100%;height:auto}body.big.svg>svg{width:100%}" +
    // formulas typeset as MathML (typeset): the system's math font, a label's box sized to it once laid out (fitMath)
    "math{font-family:\"Cambria Math\",\"STIX Two Math\",math;font-size:1.05em}.studia-math{overflow:visible}" +
    ".studia-math-label{position:relative;padding:.25em;line-height:1.2;white-space:nowrap;text-align:left;" +
    "text-shadow:0 0 3px var(--paper),0 0 3px var(--paper)}.studia-math-box{display:inline-block}" +
    ".studia-math-base{display:inline-block;width:0;height:0}.studia-halo{stroke:var(--paper)}" +
    SHEET_CSS();
  /** The app's look for drawings (DRAW_LINE asks the AI for these classes rather than colours): a palette in the app's
   * hues for a light sheet and, for a drawing with no colours of its own (themable), a dark one; tinted, rounded,
   * softly shadowed boxes, coloured curves and shaded areas, arrows with heads (heads), a type scale for titles,
   * labels, notes and values. A hue class (on a shape, a text or a <g>) sets --h (shapes) and --c (lines, text). */
  function SHEET_CSS() {
    const hues = ["blue", "orange", "green", "red", "purple", "teal", "gray"];
    const is = (pre) => hues.map((h) => pre + "." + h).join(",");
    // a role on a shape, or on a <g> of them (a line's own stroke="currentColor" from paintDefaults loses to it)
    const lines = (...r) => r.map((c) => `.${c},.${c} :is(line,path,polyline)`).join(",");
    const shapes = (...r) => r.map((c) => `.${c},.${c} :is(rect,circle,ellipse,polygon,path)`).join(",");
    return ":root{--paper:#fff;--ink:#1f2328;--ink-2:#4b5563;--muted:#6b7280;--grid:#e8eaee;--mix:12%;" +
      "--blue:#2563eb;--orange:#ea580c;--green:#16a34a;--red:#dc2626;--purple:#7c3aed;--teal:#0d9488;--gray:#71717a;" +
      "--h:var(--blue);--c:var(--ink);--lift:drop-shadow(0 1px 1px rgb(15 23 42/.10)) drop-shadow(0 3px 5px rgb(15 23 42/.07))}" +
      "html.dark{--paper:#1c1c1c;--ink:#ececec;--ink-2:#c2c2c2;--muted:#a3a3a3;--grid:#303033;--mix:22%;" +
      "--blue:#7aa7ff;--orange:#ff9a52;--green:#5fd39a;--red:#f37b70;--purple:#b69bff;--teal:#4fd1c5;--gray:#a1a1aa;" +
      "--lift:drop-shadow(0 1px 2px rgb(0 0 0/.55));color-scheme:dark}" +
      hues.map((h) => `.${h}{--h:var(--${h});--c:var(--${h})}`).join("") +
      `${shapes("box")}{fill:color-mix(in srgb,var(--h) var(--mix),var(--paper));stroke:var(--h);stroke-width:1.75px;filter:var(--lift)}` +
      `${shapes("group")}{fill:color-mix(in srgb,var(--h) 5%,var(--paper));stroke:color-mix(in srgb,var(--h) 45%,var(--paper));stroke-width:1.5px;stroke-dasharray:6 5}` +
      `${shapes("dot")}{fill:var(--h);stroke:var(--paper);stroke-width:2px}` +
      `${lines("wire", "arrow")}{fill:none;stroke:var(--c);stroke-width:2px}` +
      `${lines("dash")}{fill:none;stroke:color-mix(in srgb,var(--c) 65%,var(--paper));stroke-width:1.5px;stroke-dasharray:5 5}` +
      `${lines("axis")}{fill:none;stroke:var(--ink-2);stroke-width:1.6px}${lines("grid")}{fill:none;stroke:var(--grid);stroke-width:1px}` +
      `${lines("curve")}{fill:none;stroke:var(--h);stroke-width:2.75px}${shapes("area")}{fill:var(--h);fill-opacity:.16;stroke:none}` +
      ".title{font-size:18px;font-weight:650;fill:var(--ink);color:var(--ink)}" +
      ".label{font-size:14px;fill:var(--ink);color:var(--ink)}" +
      ".note{font-size:12.5px;fill:var(--muted);color:var(--muted)}" +
      ".value{font-size:14px;font-weight:650;fill:var(--h);color:var(--h)}" +
      `${is("text")}{fill:var(--c)}${is(".studia-math-label")}{color:var(--c)}`;
  }
  /** A drawing that sets no colours of its own (only the classes, none, currentColor, var(…)) follows the app's dark
   * theme; one with its own colours, a canvas or a picture keeps a light sheet (its colours were picked for white). */
  const RAW_COLOUR = /(?<![&\w])#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(|\b(?:fill|stroke|stop-color|flood-color|color|background(?:-color)?)\s*[:=]\s*["']?\s*(?!none\b|currentcolor\b|transparent\b|inherit\b|initial\b|unset\b|var\(|url\(|color-mix\(|context-)[a-z]|<canvas\b|<image\b|<img\b|url\(\s*["']?data:/i;
  const themable = (code) => !RAW_COLOUR.test(String(code).replace(/url\(\s*['"]?#[^)]*\)|href\s*=\s*["']#[^"']*["']/gi, ""));
  const darkNow = () => { try { return document.documentElement.dataset.theme === "dark"; } catch (e) { return false; } };
  /** A line drawn as a path, a polyline or a line with no fill of its own (nor from a group around it) is filled black
   * by SVG's default: two dashed guides to a point became a black triangle. Such a line gets fill="none", and a
   * stroke in the text's colour when it has none either (else it would not show). An explicit fill (an attribute, a
   * style, a group's, a class's from a <style>: an attribute loses to those) stays; so does an arrowhead's in a
   * <marker>, and a closed shape with neither fill nor stroke (it is meant filled). Runs in the frame (RUN). */
  function paintDefaults(root) {
    var own = function (el, prop) {
      if (el.hasAttribute(prop)) return true;
      var st = el.getAttribute("style") || "";
      return new RegExp("(^|;)\\s*" + prop + "\\s*:", "i").test(st);
    };
    var given = function (el, prop) {
      for (var p = el; p && p.nodeType === 1; p = p.parentNode) {
        if (own(p, prop)) return true;
        if (String(p.nodeName).toLowerCase() === "svg") break;
      }
      return false;
    };
    var inMarker = function (el) {
      for (var p = el.parentNode; p && p.nodeType === 1; p = p.parentNode) {
        if (/^(marker|pattern|clippath|mask|symbol)$/i.test(String(p.nodeName))) return true;
      }
      return false;
    };
    var els = root.querySelectorAll("path, polyline, line");
    for (var i = 0; i < els.length; i++) {
      var el = els[i], name = String(el.nodeName).toLowerCase();
      if (given(el, "fill") || inMarker(el)) continue;
      var stroke = given(el, "stroke");
      if (!stroke && name === "path" && /z/i.test(el.getAttribute("d") || "")) continue;
      el.setAttribute("fill", "none");
      if (!stroke) el.setAttribute("stroke", "currentColor");
    }
  }
  /** A light tidy of an SVG drawing, before it is shown (runs in the frame, RUN): round line ends and joins, strokes
   * 1.75 wide where none is given, rounded corners on boxes that have none, a white edge round each label so a line
   * under it doesn't cross its letters, and an arrowhead for a marker the drawing names but never made. Only what the
   * drawing leaves unsaid: a value it gives (an attribute, a style, a class's rule) stays as it is. */
  function tidy(root) {
    var own = function (el, prop) {
      return el.hasAttribute(prop) || new RegExp("(^|;)\\s*" + prop + "\\s*:", "i").test(el.getAttribute("style") || "");
    };
    var given = function (el, prop) {
      for (var p = el; p && p.nodeType === 1; p = p.parentNode) {
        if (own(p, prop)) return true;
        if (String(p.nodeName).toLowerCase() === "svg") break;
      }
      return false;
    };
    var inDef = function (el) {
      for (var p = el.parentNode; p && p.nodeType === 1; p = p.parentNode) {
        if (/^(marker|pattern|clippath|mask|symbol|defs)$/i.test(String(p.nodeName))) return true;
      }
      return false;
    };
    var svgs = root.querySelectorAll("svg");
    for (var s = 0; s < svgs.length; s++) {
      var svg = svgs[s];
      if (svg.parentNode && svg.parentNode.closest && svg.parentNode.closest("svg")) continue;      // (the outer one only)
      if (!own(svg, "stroke-linecap")) svg.setAttribute("stroke-linecap", "round");
      if (!own(svg, "stroke-linejoin")) svg.setAttribute("stroke-linejoin", "round");
      // shapes and text with no fill in the sheet's ink (black by SVG's default: unseen on a dark sheet). (After
      // paintDefaults: a fill on the <svg> would count as a line's own fill there.)
      if (!own(svg, "fill")) svg.setAttribute("fill", "currentColor");
      var vb = (svg.getAttribute("viewBox") || "").split(/[\s,]+/).map(Number), area = vb.length === 4 ? vb[2] * vb[3] : 0;
      var shapes = svg.querySelectorAll("line, path, polyline, polygon, rect, circle, ellipse");
      for (var i = 0; i < shapes.length; i++) {
        var el = shapes[i];
        if (inDef(el)) continue;
        if (given(el, "stroke") && !given(el, "stroke-width")) el.setAttribute("stroke-width", "1.75");
        if (String(el.nodeName).toLowerCase() === "rect" && !own(el, "rx") && !own(el, "ry")) {
          var w = parseFloat(el.getAttribute("width")), h = parseFloat(el.getAttribute("height"));
          if (w >= 30 && h >= 20 && !(area && w * h >= area * 0.8)) el.setAttribute("rx", String(Math.min(8, Math.round(h / 4))));
        }
      }
      var texts = svg.querySelectorAll("text");
      for (var j = 0; j < texts.length; j++) {
        var tx = texts[j];
        if (inDef(tx) || given(tx, "stroke") || given(tx, "paint-order")) continue;
        tx.setAttribute("paint-order", "stroke"); tx.setAttribute("stroke", "#fff");
        tx.setAttribute("stroke-width", "3"); tx.setAttribute("stroke-linejoin", "round");
        tx.classList.add("studia-halo");            // (its colour: the sheet's, light or dark)
      }
      // an arrowhead the drawing points to (marker-end="url(#arrow)") but never defined
      var made = {}, ms = svg.querySelectorAll("marker[id]");
      for (var k = 0; k < ms.length; k++) made[ms[k].id] = true;
      var users = svg.querySelectorAll("[marker-end], [marker-start], [marker-mid]"), defs = null;
      for (var u = 0; u < users.length; u++) {
        ["marker-end", "marker-start", "marker-mid"].forEach(function (a) {
          var m = /url\(\s*['"]?#([^'")\s]+)['"]?\s*\)/.exec(users[u].getAttribute(a) || "");
          if (!m || made[m[1]]) return;
          made[m[1]] = true;
          var ns = "http://www.w3.org/2000/svg";
          if (!defs) { defs = document.createElementNS(ns, "defs"); svg.insertBefore(defs, svg.firstChild); }
          var mk = document.createElementNS(ns, "marker");
          mk.setAttribute("id", m[1]); mk.setAttribute("viewBox", "0 0 10 10"); mk.setAttribute("refX", "9"); mk.setAttribute("refY", "5");
          mk.setAttribute("markerWidth", "7"); mk.setAttribute("markerHeight", "7"); mk.setAttribute("orient", "auto-start-reverse");
          mk.setAttribute("data-studia-auto", "");    // (once laid out, each line gets one in its own colour: heads)
          var head = document.createElementNS(ns, "path");
          head.setAttribute("d", "M0,0 L10,5 L0,10 z"); head.setAttribute("fill", users[u].getAttribute("stroke") || "#1f2937");
          mk.appendChild(head); defs.appendChild(mk);
        });
      }
    }
  }
  /** Labels drawn on top of each other (an AI can't see what it drew): once the drawing is laid out, a label that
   * covers much of an earlier one moves down below it. Plain labels only (one x and y, no transform). Runs in the frame. */
  function unclutter(root) {
    var svgs = root.querySelectorAll("svg");
    for (var s = 0; s < svgs.length; s++) {
      var texts = Array.prototype.slice.call(svgs[s].querySelectorAll("text")).filter(function (tx) {
        if (!tx.getBBox || tx.querySelector("[y],[dy]") || tx.hasAttribute("dy")) return false;
        for (var p = tx; p && p !== svgs[s]; p = p.parentNode) if (p.hasAttribute && p.hasAttribute("transform")) return false;
        return /^\s*-?[\d.]+\s*$/.test(tx.getAttribute("y") || "");
      });
      if (texts.length < 2 || texts.length > 300) continue;
      var boxes = texts.map(function (tx) { var b = tx.getBBox(); return { el: tx, x: b.x, y: b.y, w: b.width, h: b.height }; });
      boxes.sort(function (a, b) { return a.y - b.y || a.x - b.x; });
      for (var i = 1; i < boxes.length; i++) {
        var a = boxes[i];
        for (var j = 0; j < i; j++) {
          var b = boxes[j];
          var ix = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), iy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
          if (ix <= 0 || iy <= 0 || ix * iy < 0.3 * Math.min(a.w * a.h, b.w * b.h)) continue;
          var d = b.y + b.h - a.y + 2;
          a.el.setAttribute("y", String(parseFloat(a.el.getAttribute("y")) + d)); a.y += d;
        }
      }
    }
  }
  /** Arrowheads in each line's own colour, once laid out (its colour may come from a class, and changes with the
   * theme): a line with class "arrow" or "axis" and no head of its own gets one at its end ("both": at its start too),
   * and a line pointing at a head tidy made up (one colour for all) gets its own. A head the drawing made stays.
   * Runs in the frame, again when the theme changes. */
  function heads(root) {
    var ns = "http://www.w3.org/2000/svg", svgs = root.querySelectorAll("svg");
    for (var s = 0; s < svgs.length; s++) {
      var svg = svgs[s];
      if (svg.parentNode && svg.parentNode.closest && svg.parentNode.closest("svg")) continue;
      var defs = svg.querySelector("defs[data-studia-heads]"), made = {};
      var els = svg.querySelectorAll(".arrow, .axis, .arrow *, .axis *, [marker-end], [marker-start]");
      for (var i = 0; i < els.length; i++) {
        var el = els[i], want = [], role = el.closest(".arrow, .axis"), ours = el.hasAttribute("data-studia-head");
        if (el.closest("marker, defs, pattern, symbol")) continue;
        if (role && /^(line|path|polyline)$/i.test(el.localName)) {     // (the line itself, or each line of a <g class="arrow">)
          if (!el.getAttribute("marker-end") || ours) want.push("marker-end");
          if (role.classList.contains("both") && (!el.getAttribute("marker-start") || ours)) want.push("marker-start");
        }
        ["marker-end", "marker-start"].forEach(function (a) {
          var m = /url\(\s*['"]?#([^'")\s]+)['"]?\s*\)/.exec(el.getAttribute(a) || ""), mk = null;
          if (!m || want.indexOf(a) >= 0) return;
          for (var k = 0, all = svg.querySelectorAll("marker"); k < all.length; k++) if (all[k].id === m[1]) mk = all[k];
          if (mk && (mk.hasAttribute("data-studia-auto") || mk.hasAttribute("data-studia-head"))) want.push(a);
        });
        if (!want.length) continue;
        var cs = getComputedStyle(el), col = cs.stroke && cs.stroke !== "none" ? cs.stroke : cs.color;
        if (!made[col]) {
          if (!defs) { defs = document.createElementNS(ns, "defs"); defs.setAttribute("data-studia-heads", ""); svg.insertBefore(defs, svg.firstChild); }
          var id = "studia-head-" + s + "-" + defs.children.length, mk2 = null;
          for (var c = 0; c < defs.children.length; c++) if (defs.children[c].getAttribute("data-colour") === col) mk2 = defs.children[c];
          if (!mk2) {
            mk2 = document.createElementNS(ns, "marker");
            mk2.setAttribute("id", id); mk2.setAttribute("data-studia-head", ""); mk2.setAttribute("data-colour", col);
            mk2.setAttribute("viewBox", "0 0 10 10"); mk2.setAttribute("refX", "8"); mk2.setAttribute("refY", "5");
            mk2.setAttribute("markerWidth", "5"); mk2.setAttribute("markerHeight", "5"); mk2.setAttribute("orient", "auto-start-reverse");
            var p = document.createElementNS(ns, "path");
            p.setAttribute("d", "M1,1 L9.5,5 L1,9 L3,5 z"); p.setAttribute("fill", col); p.setAttribute("stroke", "none");
            mk2.appendChild(p); defs.appendChild(mk2);
          }
          made[col] = mk2.id;
        }
        for (var w = 0; w < want.length; w++) el.setAttribute(want[w], "url(#" + made[col] + ")");
        el.setAttribute("data-studia-head", "");
      }
    }
  }
  /** A formula label (typeset) sized to the formula as drawn: its box measured once laid out (a \dfrac, a sum with
   * limits, a matrix or a root is taller than a line of text), and put so its baseline sits where the label's was
   * (its middle, for a label centred on its y; its top, for one hanging from it), so nothing of it is cut off. A
   * drawing whose labels then reach past its edges grows its viewBox to take them in. Runs in the frame (again after
   * fonts load: it is worked out from the label's place each time). */
  function fitMath(root) {
    var fos = root.querySelectorAll("foreignObject.studia-math"), grow = [];
    for (var i = 0; i < fos.length; i++) {
      var fo = fos[i], div = fo.firstElementChild, box = div && div.querySelector(".studia-math-box"),
        mk = box && box.querySelector(".studia-math-base");
      if (!mk) continue;
      var pad = box.offsetLeft, w = box.offsetWidth, h = box.offsetHeight, a = mk.offsetTop - box.offsetTop;
      if (!(w > 0 && h > 0)) continue;
      var x = +fo.getAttribute("data-x") || 0, y = +fo.getAttribute("data-y") || 0, an = fo.getAttribute("data-anchor"), bl = fo.getAttribute("data-base");
      var dy = fo.getAttribute("data-dy") || "";
      if (dy) y += /em$/i.test(dy) ? parseFloat(dy) * (parseFloat(getComputedStyle(div).fontSize) || 16) : parseFloat(dy) || 0;
      var fx = an === "middle" ? x - w / 2 : an === "end" ? x - w : x;
      var fy = bl === "middle" ? y - h / 2 : bl === "top" ? y : y - a;
      fo.setAttribute("x", String(fx - pad)); fo.setAttribute("y", String(fy - pad));
      fo.setAttribute("width", String(Math.ceil(w + 2 * pad))); fo.setAttribute("height", String(Math.ceil(h + 2 * pad)));
      grow.push(fo);
    }
    // labels past the drawing's edges (a tall formula near its top, say): the outer <svg>'s viewBox takes them in
    var seen = [];
    for (var j = 0; j < grow.length; j++) {
      var svg = grow[j].ownerSVGElement;
      while (svg && svg.ownerSVGElement) svg = svg.ownerSVGElement;
      if (svg && seen.indexOf(svg) < 0) seen.push(svg);
    }
    seen.forEach(function (svg) {
      var orig = svg.getAttribute("data-studia-vb");
      if (!orig) { if (!svg.getAttribute("viewBox")) return; orig = svg.getAttribute("viewBox"); svg.setAttribute("data-studia-vb", orig);
        svg.setAttribute("data-studia-wh", (svg.getAttribute("width") || "") + "|" + (svg.getAttribute("height") || "")); }
      var vb = orig.split(/[\s,]+/).map(Number);
      if (vb.length !== 4 || !(vb[2] > 0 && vb[3] > 0)) return;
      var m = svg.getScreenCTM(); if (!m) return;
      var inv = m.inverse(), pt = svg.createSVGPoint(), x0 = vb[0], y0 = vb[1], x1 = vb[0] + vb[2], y1 = vb[1] + vb[3];
      var labels = svg.querySelectorAll("foreignObject.studia-math");
      for (var k = 0; k < labels.length; k++) {
        var r = labels[k].getBoundingClientRect();
        if (!r.width) continue;
        [[r.left, r.top], [r.right, r.bottom]].forEach(function (c) {
          pt.x = c[0]; pt.y = c[1]; var q = pt.matrixTransform(inv);
          x0 = Math.min(x0, q.x - 2); y0 = Math.min(y0, q.y - 2); x1 = Math.max(x1, q.x + 2); y1 = Math.max(y1, q.y + 2);
        });
      }
      // (in the drawing's own units, whatever viewBox it has now: the drawing's own, out as far as its labels need)
      if (x0 >= vb[0] - 0.5 && y0 >= vb[1] - 0.5 && x1 <= vb[0] + vb[2] + 0.5 && y1 <= vb[1] + vb[3] + 0.5) { x0 = vb[0]; y0 = vb[1]; x1 = vb[0] + vb[2]; y1 = vb[1] + vb[3]; }
      var next = [x0, y0, x1 - x0, y1 - y0].map(function (v) { return Math.round(v * 10) / 10; }).join(" ");
      if (svg.getAttribute("viewBox") === next) return;
      svg.setAttribute("viewBox", next);
      var wh = svg.getAttribute("data-studia-wh").split("|"), px = /^\s*[\d.]+\s*(px)?\s*$/;
      if (px.test(wh[0])) svg.setAttribute("width", String(Math.round(parseFloat(wh[0]) * (x1 - x0) / vb[2])));
      if (px.test(wh[1])) svg.setAttribute("height", String(Math.round(parseFloat(wh[1]) * (y1 - y0) / vb[3])));
    });
  }
  /** Formulas in a drawing ("<text>$V = IR$</text>", "$\\omega_0$" in an HTML demo): typeset here with KaTeX as MathML
   * (the frame has no KaTeX and loads no fonts; WebView2 draws MathML itself, in Cambria Math), before the frame is
   * made. In SVG a label with a formula becomes a foreignObject at the label's place (its anchor, size and colour).
   * The AI's code is read in an inert template (nothing in it runs or loads here); anything else is left as written. */
  const MATH_IN = /\$(?=\S)[^$\n]{1,200}?(?<=\S)\$(?!\d)|\\\((?:[^\\\n]|\\(?!\)))+?\\\)/;      // (as Pandoc: "$5 and $6" is money)
  function typeset(code) {
    const K = window.katex;
    if (!K || !MATH_IN.test(code) || !document.createElement) return code;
    const ml = (tex) => { try { return K.renderToString(tex, { output: "mathml", throwOnError: true, strict: "ignore", trust: false, maxExpand: 500 }); } catch (e) { return null; } };
    // a text's pieces: [plain, mathml, plain, …] (null: nothing typeset in it)
    const pieces = (s) => {
      const re = /\$(?=\S)([^$\n]{1,200}?)(?<=\S)\$(?!\d)|\\\(((?:[^\\\n]|\\(?!\)))+?)\\\)/g; let m, last = 0, any = false; const out = [];
      while ((m = re.exec(s))) { const h = ml(m[1] != null ? m[1] : m[2]); if (!h) continue; out.push(esc(s.slice(last, m.index)), h); last = re.lastIndex; any = true; }
      out.push(esc(s.slice(last)));
      return any ? out.join("") : null;
    };
    const tpl = document.createElement("template");
    tpl.innerHTML = code;
    const root = tpl.content, SVG = "http://www.w3.org/2000/svg";
    let changed = false;
    // SVG labels: the whole <text> as a box at its place
    for (const tx of Array.from(root.querySelectorAll("text"))) {
      if (tx.namespaceURI !== SVG || !MATH_IN.test(tx.textContent || "")) continue;
      const html = pieces(tx.textContent); if (!html) continue;
      const num = (v, d) => { const n = parseFloat(String(v || "").split(/[\s,]+/)[0]); return Number.isFinite(n) ? n : d; };
      const up = (prop) => { for (let p = tx; p && p.nodeType === 1; p = p.parentNode) { const v = p.getAttribute(prop) || ((p.getAttribute("style") || "").match(new RegExp(`(?:^|;)\\s*${prop}\\s*:\\s*([^;]+)`, "i")) || [])[1]; if (v) return v.trim(); if (p.localName === "svg") break; } return ""; };
      // its place: x, y (and dy), its anchor and baseline; its box is sized to the formula once laid out (fitMath),
      // until then a roomy one round its place
      const given = up("font-size"), size = num(given, 16), anchor = up("text-anchor") || "start";
      const base = up("dominant-baseline") || up("alignment-baseline"), dy = String(tx.getAttribute("dy") || "").trim();
      const x = num(tx.getAttribute("x"), 0), y = num(tx.getAttribute("y"), 0);
      const bl = /middle|central/.test(base) ? "middle" : /hanging|before-edge|text-top/.test(base) ? "top" : "alpha";
      const an = anchor === "middle" || anchor === "end" ? anchor : "start", W = 1000, H = size * 8;
      const fo = document.createElementNS(SVG, "foreignObject");
      fo.setAttribute("class", "studia-math");
      fo.setAttribute("x", String(an === "middle" ? x - W / 2 : an === "end" ? x - W : x)); fo.setAttribute("y", String(y - H / 2));
      fo.setAttribute("width", String(W)); fo.setAttribute("height", String(H));
      fo.setAttribute("data-x", String(x)); fo.setAttribute("data-y", String(y)); fo.setAttribute("data-anchor", an); fo.setAttribute("data-base", bl);
      if (/^-?[\d.]+(em|px)?$/i.test(dy)) fo.setAttribute("data-dy", dy);    // (an em of its own size, known once laid out)
      if (tx.getAttribute("transform")) fo.setAttribute("transform", tx.getAttribute("transform"));
      const div = document.createElement("div"), fill = up("fill"), weight = up("font-weight");
      // its classes (a role, a hue: the sheet's size and colour), and what the label gives itself
      div.className = ("studia-math-label " + (tx.getAttribute("class") || "")).trim();
      div.setAttribute("style", (given ? `font-size:${size}px;` : "") + (fill && !/^(none|currentcolor)$/i.test(fill) ? `color:${fill};` : "") +
        (weight ? `font-weight:${weight};` : ""));
      div.innerHTML = `<span class="studia-math-box">${html}<span class="studia-math-base"></span></span>`;
      fo.appendChild(div);
      tx.replaceWith(fo); changed = true;
    }
    // words in an HTML demo
    const walk = document.createTreeWalker(root, 4);
    const texts = [];
    while (walk.nextNode()) texts.push(walk.currentNode);
    for (const n of texts) {
      const p = n.parentNode;
      if (!p || !MATH_IN.test(n.data) || (p.closest && p.closest("script, style, textarea, code, pre, title, svg, math"))) continue;
      const html = pieces(n.data); if (!html) continue;
      const span = document.createElement("span"); span.innerHTML = html;
      p.replaceChild(span, n); changed = true;
    }
    return changed ? tpl.innerHTML : code;
  }
  /** Save as picture (5.1.0, D1): the drawing as the student sees it, made into a PNG here in its frame, where its look
   * is (the sheet's classes and colours, the tidy, the typeset formulas, the arrowheads): its outer <svg> copied with
   * the frame's styles and the sheet's colours of now (light or dark) in it, drawn as an image on a canvas at twice its
   * size (at most 4000 px a side) on the sheet's paper, and posted to the page as a data: URL ("" when it can't be
   * made). Only an SVG drawing has it: an HTML demo is a live page (its canvases, sliders and the state its script
   * keeps), which an image made of its code would not give back. Runs in the frame (RUN), when the page asks; ``send``
   * answers on the frame's own channel to the page. */
  function picture(id, send) {
    var done = function (png) { send({ studiaPicture: id, png: png || "" }); };
    try {
      var svg = null, all = document.body.querySelectorAll("svg");
      for (var i = 0; i < all.length && !svg; i++) if (!(all[i].parentNode && all[i].parentNode.closest && all[i].parentNode.closest("svg"))) svg = all[i];
      var box = svg ? svg.getBoundingClientRect() : null, w = box ? Math.ceil(box.width) : 0, h = box ? Math.ceil(box.height) : 0;
      if (!(w > 0 && h > 0)) return done("");
      var root = getComputedStyle(document.documentElement), own = getComputedStyle(svg), copy = svg.cloneNode(true);
      var vars = ["--paper", "--ink", "--ink-2", "--muted", "--grid", "--mix", "--blue", "--orange", "--green", "--red", "--purple", "--teal", "--gray", "--h", "--c", "--lift"];
      var look = vars.map(function (v) { return v + ":" + root.getPropertyValue(v).trim(); }).join(";");
      copy.setAttribute("width", String(w)); copy.setAttribute("height", String(h));
      copy.setAttribute("style", (copy.getAttribute("style") || "") + ";" + look + ";width:" + w + "px;height:" + h + "px;max-width:none;color:" + own.color +
        ";font-family:" + own.fontFamily + ";font-size:" + own.fontSize + ";line-height:" + own.lineHeight);
      // the frame's sheet and any style the drawing has outside its <svg> (its own inside it came with the copy)
      var css = Array.prototype.map.call(document.querySelectorAll("style"), function (s) { return s.closest("svg") ? "" : s.textContent; }).join("\n");
      var sheet = document.createElementNS("http://www.w3.org/2000/svg", "style");
      sheet.textContent = css; copy.insertBefore(sheet, copy.firstChild);
      var bg = root.backgroundColor;
      if (!bg || bg === "transparent" || /^rgba\(.*,\s*0\)$/.test(bg)) bg = root.getPropertyValue("--paper").trim() || "#fff";
      var img = new Image(), k = Math.min(2, 4000 / Math.max(w, h));
      img.onload = function () {
        try {
          var cv = document.createElement("canvas");
          cv.width = Math.max(1, Math.round(w * k)); cv.height = Math.max(1, Math.round(h * k));
          var cx = cv.getContext("2d");
          cx.fillStyle = bg; cx.fillRect(0, 0, cv.width, cv.height);
          cx.drawImage(img, 0, 0, cv.width, cv.height);
          done(cv.toDataURL("image/png"));
        } catch (e) { done(""); }
      };
      img.onerror = function () { done(""); };
      img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(copy));
    } catch (e) { done(""); }
  }
  const RUN = "(function(){" +
    // WebRTC reaches the network past any CSP: gone before the drawing's own code runs
    "['RTCPeerConnection','webkitRTCPeerConnection','RTCDataChannel','RTCIceTransport','RTCSctpTransport'].forEach(function(k){" +
    "try{Object.defineProperty(window,k,{value:undefined,writable:false,configurable:false});}catch(e){}});" +
    // the frame's own channel to the page (5.1.0), handed over before the drawing's code runs (the page keeps the first
    // one a frame gives it): the page's own messages don't reach a sandboxed frame from the app's file: page, a
    // channel's do (the theme, Save as picture). Its end here stays in this function, out of the drawing's reach
    "var pc=null;try{pc=new MessageChannel();parent.postMessage({studiaPort:1},'*',[pc.port2]);}catch(e){pc=null;}" +
    "var tp=document.getElementById('studia-drawing'),f=document.importNode(tp.content,true),bd=document.body;tp.remove();" +
    "f.querySelectorAll('meta[http-equiv],base,link,script[type=\"speculationrules\" i]').forEach(function(e){e.remove();});" +
    // the AI's own <body> (a div in the template, see inert): its attributes (onload, a style) go on this page's body
    "var ob=f.querySelector('[data-studia-body]');if(ob){Array.prototype.slice.call(ob.attributes).forEach(function(a){" +
    "if(a.name==='class')bd.className+=' '+a.value;else if(a.name!=='data-studia-body')bd.setAttribute(a.name,a.value);});" +
    "while(ob.firstChild)ob.parentNode.insertBefore(ob.firstChild,ob);ob.remove();}" +
    // an <svg> with a width and a height but no viewBox would be cut off in a narrow chat: it gets one, so it scales
    "var px=/^\\s*\\d+(\\.\\d+)?(px)?\\s*$/;f.querySelectorAll('svg').forEach(function(s){" +
    "for(var p=s.parentNode;p;p=p.parentNode)if(p.nodeName==='svg')return;" +
    "var w=s.getAttribute('width')||'',h=s.getAttribute('height')||'';" +
    "if(!s.hasAttribute('viewBox')&&px.test(w)&&px.test(h))s.setAttribute('viewBox','0 0 '+parseFloat(w)+' '+parseFloat(h));});" +
    // a line with no fill: not a black shape (paintDefaults)
    "try{(" + paintDefaults.toString() + ")(f);}catch(e){}" +
    // the light tidy (round ends, stroke widths, rounded boxes, labels with an edge in the sheet's colour, missing arrowheads), then,
    // once laid out, labels moved off each other
    "try{(" + tidy.toString() + ")(f);}catch(e){}" +
    "bd.appendChild(f);" +
    // formulas' boxes sized to them, and arrowheads in their lines' colours (both again once laid out, below); the
    // sheet follows the app's theme when the page says it changed (a themable drawing only: doc)
    "var fit=" + fitMath.toString() + ",hd=" + heads.toString() + ";function look(){try{fit(bd);}catch(e){}try{hd(bd);}catch(e){}}look();" +
    "function theme(v){var c=document.documentElement.classList;if(typeof v!=='string'||!c.contains('themable'))return;" +
    "c.toggle('dark',v==='dark');look();}" +
    "addEventListener('message',function(e){if(e.source===parent&&e.data)theme(e.data.studiaTheme);});" +
    // on its channel: the theme, and Save as picture (the drawing as a PNG: picture, answered with the id it asked with)
    "var pic=" + picture.toString() + ";if(pc)pc.port1.onmessage=function(e){var d=e.data||{};" +
    "if(typeof d.studiaTheme==='string')theme(d.studiaTheme);" +
    "if(typeof d.studiaPicture==='string')pic(d.studiaPicture,function(m){pc.port1.postMessage(m);});};" +
    // (once the frame is laid out: measured while its document is still being read, labels have no size yet)
    "var unc=" + unclutter.toString() + ";function tid(){try{unc(bd);}catch(e){}look();}" +
    // its height for the page (a number, nothing else), with room for a scrollbar across its foot; a height that keeps
    // growing by a small step is one that grows with the frame (made to fill its window): no more after a few
    "var last=-1,ups=0;function send(){var b=document.body,d=document.documentElement;" +
    "var h=Math.ceil(Math.max(d.getBoundingClientRect().height,b.scrollHeight)+Math.max(0,innerHeight-d.clientHeight));" +
    "if(h===last)return;if(last>0&&h>last&&h-last<=40){if(++ups>4)return;}else ups=0;last=h;parent.postMessage(h,'*');}" +
    "send();addEventListener('load',function(){tid();send();});setTimeout(function(){tid();send();},150);setTimeout(function(){tid();send();},700);" +
    "if(window.ResizeObserver){var r=new ResizeObserver(send);r.observe(document.documentElement);r.observe(document.body);}" +
    "setTimeout(send,300);})();";

  /** The AI's code as it goes into the frame's template: "</template" and "<template" as text, so its code can't end
   * the template early and run before it is cleaned; its own <body> tag (the first) as a div that keeps its attributes
   * (a template drops a body tag), moved onto the frame's body once cleaned. Everything else is read as written. */
  const inert = (code) => String(code).replace(/<(\/?)(template)/gi, "&lt;$1$2").replace(/<body(?=[\s>\/])/i, "<div data-studia-body");
  /** The frame's whole document for a drawing (``lang`` "svg" or "html"; ``big``: for Open larger, an SVG fills it). */
  function doc(lang, code, big) {
    // a drawing with no colours of its own follows the app's theme (and is told when it changes: watchTheme)
    const look = themable(code) ? (darkNow() ? "themable dark" : "themable") : "";
    return `<!DOCTYPE html><html${look ? ` class="${look}"` : ""}><head><meta http-equiv="Content-Security-Policy" content="${CSP}">` +
      `<meta charset="utf-8"><meta name="referrer" content="no-referrer"><style>${BASE_CSS}</style></head>` +
      `<body class="${lang === "svg" ? "svg" : "html"}${big ? " big" : ""}"><template id="studia-drawing">${typeset(inert(code))}</template>` +
      `<script>${RUN}</script></body></html>`;
  }

  // a drawing's key: its language and code (the same drawing in an answer drawn again is the same frame)
  function hash(s) {
    let h = 0x811c9dc5;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193); }
    return (h >>> 0).toString(36);
  }
  const shown = new Map();                // key -> true: its code is shown instead of the drawing
  const heights = new Map();              // key -> px: the height its frame said (drawn again at that height)
  const codes = new Map();                // key -> {lang, code}: for Copy code and Open larger
  const remember = (map, k, v) => { if (map.size >= 300 && !map.has(k)) map.delete(map.keys().next().value); map.set(k, v); };

  const frameHTML = (cls, code, lang, height, big) => `<iframe class="${cls}"${themable(code) ? " data-themed" : ""} sandbox="allow-scripts" referrerpolicy="no-referrer"` +
    ` title="${esc(t("A drawing from the answer"))}"${height ? ` style="height:${height}px"` : ""} srcdoc="${esc(doc(lang, code, big))}"></iframe>`;
  // its ⋯ menu (draw-more): where its code is, for the few who want it (5.1.0, the owner: never on the bar)
  const moreBtn = (key) => `<button type="button" class="btn ghost icon sm cd-more" data-act="draw-more" data-key="${key}" aria-haspopup="menu" title="${esc(t("More"))}" aria-label="${esc(t("More"))}">${I("more", "sm")}</button>`;
  /** Drawings are shown: the window keeps them off the network (app.py; get_bootstrap's "draw"). */
  const allowed = () => ((St.S || {}).boot || {}).draw === true;
  // (5.1.0, the owner's finals list, D2/D3: a student who wanted a picture never gets a wall of SVG or HTML) a drawing
  // too big to draw says so and offers to ask for a simpler one in the same chat; a drawing on a PC where drawings
  // can't be shown safely (old chats on a Mac or Linux) is a short line, its code only behind its ⋯ menu. Their code is
  // in the page all the same, hidden (.cd-code): Copy as Markdown of a selection still gives the fenced block (math.js).
  const SIMPLER = () => t("Please draw that again more simply, with fewer parts, so it can be shown here.");

  /** A fenced block of an AI answer (app.js mdRender): its HTML when it is a drawing (``lang`` svg or html), else null
   * (it is shown as code, as any other). ``closed``: its closing fence has come; ``streaming``: the answer is still
   * being written. */
  function drawBlock(lang, code, closed, streaming) {
    lang = String(lang || "").toLowerCase();
    if (!LANGS[lang]) return null;
    code = String(code || "");
    if (!closed) {                        // still being written: drawn once it is closed (no frame for every word)
      return streaming ? `<div class="chat-draw-wait">${St.SPIN ? St.SPIN() : ""}<span>${esc(t("Drawing… it shows here once it is written."))}</span></div>` : null;
    }
    if (!code.trim()) return null;
    const key = lang[0] + hash(lang + "\n" + code), code_on = !!shown.get(key);
    if (!allowed()) {                     // no window guards here (S.boot.draw): a line, its code behind its ⋯ menu
      return `<div class="chat-draw no-draw${code_on ? " show-code" : ""}" data-key="${key}" data-lang="${lang}"><div class="note-sm chat-draw-big">${I("presentation", "sm")}<span>${esc(t("A drawing is here, but it can't be shown on this PC."))}</span><span class="spacer"></span>` +
        `${moreBtn(key)}</div><pre class="cd-code"><code>${esc(code)}</code></pre></div>`;
    }
    if (code.length > MAX_CHARS) {           // a note and a button (its code hidden: copied as its fenced code, math.js)
      return `<div class="chat-draw too-big" data-key="${key}" data-lang="${lang}"><div class="note-sm chat-draw-big">${I("info", "sm")}<span>${esc(t("This drawing is too large to show. Ask for a simpler one."))}</span><span class="spacer"></span>` +
        `<button type="button" class="btn ghost sm" data-act="draw-simpler">${I("refresh", "sm")} ${esc(t("Ask for a simpler drawing"))}</button></div>` +
        `<pre class="cd-code"><code>${esc(code)}</code></pre></div>`;
    }
    remember(codes, key, { lang, code });
    // (its bar says only "Drawing": "SVG" and "HTML" mean nothing to most students, D1; then Save as picture for an SVG
    // drawing, Open larger and its ⋯ menu; with its code shown, Show drawing takes it back)
    return `<div class="chat-draw${code_on ? " show-code" : ""}" data-key="${key}" data-lang="${lang}">` +
      `<div class="cd-bar"><span class="cd-name" title="${esc(t("It runs apart from IEUStudia, without the internet."))}">${I("presentation", "sm")} ${esc(t("Drawing"))}</span><span class="spacer"></span>` +
      `<button type="button" class="btn ghost sm cd-back" data-act="draw-code" data-key="${key}">${I("eye", "sm")} ${esc(t("Show drawing"))}</button>` +
      (lang === "svg" ? `<button type="button" class="btn ghost sm cd-save" data-act="draw-save" data-key="${key}">${I("download", "sm")} ${esc(t("Save as picture"))}</button>` : "") +
      `<button type="button" class="btn ghost icon sm" data-act="draw-big" data-key="${key}" title="${esc(t("Open larger"))}" aria-label="${esc(t("Open larger"))}">${I("expand", "sm")}</button>${moreBtn(key)}</div>` +
      frameHTML("cd-frame", code, lang, heights.get(key) || FIRST_H) +
      `<pre class="cd-code"><code>${esc(code)}</code></pre></div>`;
  }

  // ---- the frame's height: a number posted by that very frame (by its window), nothing else is read; a frame that
  // posts more than PER_S of them in a second has the rest of that second ignored (a drawing posting in a loop)
  const PER_S = 20, posted = new WeakMap();        // a frame's window -> {at, n}: its messages this second
  function onMessage(e) {
    const h = e ? e.data : null;
    if (h && typeof h === "object" && h.studiaPort === 1 && e.source) return gotPort(e);
    if (typeof h !== "number" || !Number.isFinite(h) || !e.source) return false;
    const now = Date.now(), seen = posted.get(e.source);
    if (seen && now - seen.at < 1000 && ++seen.n > PER_S) return false;
    if (!seen || now - seen.at >= 1000) { try { posted.set(e.source, { at: now, n: 1 }); } catch (err) { /* not a window */ } }
    const frames = document.querySelectorAll ? document.querySelectorAll("iframe.cd-frame") : [];
    for (const f of Array.from(frames || [])) {
      if (!f || f.contentWindow !== e.source) continue;
      const px = Math.max(MIN_H, Math.min(MAX_H, Math.ceil(h)));
      f.style.height = px + "px";
      const box = f.closest ? f.closest(".chat-draw") : null, key = box && box.getAttribute("data-key");
      if (key) remember(heights, key, px);
      return true;
    }
    return false;
  }
  // ---- each frame's own channel (5.1.0): the page's messages to a sandboxed frame don't arrive from the app's file:
  // page (checked in Edge: test_chat_draw_picture_page), a channel's do. The frame hands its end over before the
  // drawing's code runs; the page keeps the first one from each drawing frame's window (by that window: a drawing
  // can't give one for another frame) and talks to the frame on it: the theme, Save as picture
  const ports = new WeakMap();            // a frame's window -> its channel's end
  function gotPort(e) {
    const port = e.ports && e.ports[0];
    if (!port || typeof port.postMessage !== "function") return false;
    const frames = document.querySelectorAll ? document.querySelectorAll("iframe.cd-frame, iframe.cd-big-frame") : [];
    if (!Array.from(frames || []).some((f) => f && f.contentWindow === e.source)) return false;
    try { if (ports.has(e.source)) return false; ports.set(e.source, port); } catch (err) { return false; }
    port.onmessage = (m) => gotPicture(port, m.data);
    return true;
  }
  // Save as picture: the page asks a drawing's frame (on its channel) for its picture, and takes back only a PNG's
  // data: URL, only on that channel, only while it waits for that id (15 s at most)
  const PNG = /^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/, PNG_MAX = 56 * 1024 * 1024;   // (api.PICTURE_MAX as base64)
  const pictures = new Map();             // id asked -> {port, done, timer}
  function askPicture(frame) {
    return new Promise((done) => {
      const port = frame && frame.contentWindow ? ports.get(frame.contentWindow) : null;
      if (!port) { done(""); return; }
      const id = Math.random().toString(36).slice(2) + Date.now().toString(36);
      const timer = setTimeout(() => { if (pictures.delete(id)) done(""); }, St.draw.wait);
      pictures.set(id, { port, done, timer });
      try { port.postMessage({ studiaPicture: id }); } catch (err) { clearTimeout(timer); pictures.delete(id); done(""); }
    });
  }
  function gotPicture(port, d) {
    const p = d && typeof d === "object" && typeof d.studiaPicture === "string" ? pictures.get(d.studiaPicture) : null;
    if (!p || p.port !== port) return false;
    pictures.delete(d.studiaPicture); clearTimeout(p.timer);
    p.done(typeof d.png === "string" && d.png.length <= PNG_MAX && PNG.test(d.png) ? d.png : "");
    return true;
  }
  if (typeof window.addEventListener === "function") window.addEventListener("message", onMessage);
  /** The app's theme changed: each drawing that follows it is told (its frame isn't made again), on its channel. */
  function watchTheme() {
    if (typeof MutationObserver !== "function" || !document.documentElement || !document.documentElement.nodeType) return;
    new MutationObserver(() => {
      const theme = darkNow() ? "dark" : "light";
      for (const f of Array.from(document.querySelectorAll("iframe[data-themed]"))) {
        try { const p = ports.get(f.contentWindow); if (p) p.postMessage({ studiaTheme: theme }); else f.contentWindow.postMessage({ studiaTheme: theme }, "*"); } catch (e) { /* not loaded yet */ }
      }
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  }
  watchTheme();

  // ---- an answer drawn again (every streamed word): the parts with a drawing are changed in place, so its frame is
  // the same element and isn't loaded again (it would blink, and lose what the student did in it)
  const isDraw = (n) => n && n.nodeType === 1 && n.classList && n.classList.contains("chat-draw");
  const hasDraw = (n) => n && n.nodeType === 1 && (isDraw(n) || (n.querySelector && !!n.querySelector(".chat-draw")));
  function morph(a, b) {
    if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName) { a.replaceWith(b); return; }
    if (a.nodeType !== 1) { if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue; return; }
    if (isDraw(a) && isDraw(b) && a.getAttribute("data-key") === b.getAttribute("data-key")) return;   // the same drawing
    if (!hasDraw(a) || isDraw(a)) { a.replaceWith(b); return; }        // nothing to keep inside: replaced whole
    for (const at of Array.from(a.attributes || [])) if (!b.hasAttribute(at.name)) a.removeAttribute(at.name);
    for (const at of Array.from(b.attributes || [])) if (a.getAttribute(at.name) !== at.value) a.setAttribute(at.name, at.value);
    const ak = Array.from(a.childNodes), bk = Array.from(b.childNodes);
    bk.forEach((x, k) => { if (k < ak.length) morph(ak[k], x); else a.appendChild(x); });
    ak.slice(bk.length).forEach((x) => x.remove());
  }
  /** Draw a message again from its new HTML, keeping its drawings' frames. False: it has none (app.js replaces it). */
  function drawKeep(node, html) {
    if (!hasDraw(node) || !document.createElement) return false;
    const tpl = document.createElement("template");
    tpl.innerHTML = html;
    const kids = Array.from(tpl.content.childNodes).filter((x) => x.nodeType === 1);
    if (kids.length !== 1) return false;
    morph(node, kids[0]);
    return true;
  }

  // ---- its buttons
  function codeOf(el) {
    const key = el && el.dataset ? el.dataset.key : "", c = codes.get(key);
    if (c) return c;
    const box = el && el.closest ? el.closest(".chat-draw") : null, pre = box && box.querySelector(".cd-code");
    return pre ? { lang: box.getAttribute("data-lang") || "html", code: pre.textContent || "" } : null;
  }
  // its code shown in the drawing's place, or the drawing again (kept when the answer is drawn again: shown)
  A["draw-code"] = (el) => {
    const box = el.closest(".chat-draw"); if (!box) return;
    const on = !box.classList.contains("show-code");
    box.classList.toggle("show-code", on);
    if (on) shown.set(el.dataset.key, true); else shown.delete(el.dataset.key);
  };
  A["draw-copy"] = async (el) => {
    const c = codeOf(el); if (!c) return;
    const r = await St.call("copy_text", c.code);
    toast(r && r.ok ? t("Code copied.") : (r && r.error) || t("Copy failed"), r && r.ok ? "success" : "error");
  };
  // the ⋯ menu: its code, worded for a student ("See how it's made"), and Copy its code
  A["draw-more"] = (el) => {
    const box = el.closest(".chat-draw"); if (!box) return;
    const on = box.classList.contains("show-code"), alone = box.classList.contains("no-draw");
    St.menu(el, [
      { id: "draw-code", icon: on ? (alone ? "eye-off" : "eye") : "terminal",
        label: on ? (alone ? t("Hide code") : t("Show drawing")) : t("See how it's made (code)"), run: () => A["draw-code"](el) },
      { id: "draw-copy", icon: "copy", label: t("Copy its code"), run: () => A["draw-copy"](el) },
    ]);
  };
  // Save as picture (an SVG drawing): its frame makes the PNG (picture), the app saves it where the student picks
  A["draw-save"] = async (el) => {
    const box = el.closest(".chat-draw"), frame = box && box.querySelector("iframe.cd-frame");
    if (!frame || el.disabled) return;
    const failed = () => t("This drawing couldn't be saved as a picture.");
    el.disabled = true;
    try {
      const png = await askPicture(frame);
      if (!png) { toast(failed(), "error"); return; }
      const c = (St.S.chat || {}).data, r = await St.call("chat_save_picture", c && !St.S.chat.draft ? c.id : "", png);
      if (!r || !r.ok) { toast((r && r.error) || failed(), "error"); return; }
      if (r.path) toast(t("Picture saved: {name}", { name: r.name }), "success", { label: t("Show in folder"), act: "xp-show", data: { path: r.path } });
    } finally { el.disabled = false; }
  };
  // a drawing too big to draw: the same chat is asked for a simpler one (sent as the student's next message; while an
  // answer is still being written it waits for it, as any message does: app.js sendChat)
  A["draw-simpler"] = () => A["chat-suggest"]({ dataset: { text: SIMPLER() } });
  A["draw-big"] = (el) => {
    const c = codeOf(el); if (!c) return;
    St.modal(`<div class="cd-big"><div class="cd-big-head"><b>${esc(t("Drawing"))}</b><span class="spacer"></span>
      <button type="button" class="btn ghost sm" data-act="modal-close" autofocus>${I("x", "sm")} ${esc(t("Close"))}</button></div>
      ${frameHTML("cd-big-frame", c.code, c.lang, 0, true)}</div>`);
  };

  St.drawBlock = drawBlock;
  St.drawKeep = drawKeep;
  St.draw = { doc, inert, typeset, tidy, unclutter, fitMath, heads, themable, css: BASE_CSS, drawBlock, drawKeep, morph, onMessage, paintDefaults, picture, askPicture, pictures, ports, wait: 15000, CSP, MAX_CHARS, MAX_H, MIN_H, heights, shown, codes };
})();
