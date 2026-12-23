/* IEUStudia — the chat's mic (5.0, owner): talk instead of typing. Press the mic and talk: the words appear in the
 * chat's box while you talk (its last words greyed until they settle), written on this PC with the speech model picked
 * in Settings (dictate.py; nothing leaves the PC). Press Stop: the last words come at once, to be read and changed
 * before Send. Turkish or English, as it was spoken. Esc while listening throws it away; Send (or Enter) while
 * listening stops, waits for the last words and sends them. Offered only where it is live: the speech model on a
 * graphics card fast enough for it (dictate_available; on a processor one guess took 8-11 s). The sound: getUserMedia →
 * an AudioContext at 16 kHz (else resampled here) → an AudioWorklet (else a ScriptProcessor) → 16-bit samples sent every
 * fifth of a second (dictate_feed), each answer the words so far; Stop takes what the worklet still holds. app.py lets
 * the app's own page use the microphone. Its button sits in the chat's box only (app.js composer: St.micBtn).
 * Turned off for now (5.3.0, owner: too slow even on his PC): only with get_bootstrap's "mic" (features.CHAT_MIC in
 * Python) is it offered at all; else no button whatever was kept from earlier use, nothing asked or loaded ahead. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, A } = St;
  const MAX_S = 120;                 // a question, not a lecture: it stops by itself at two minutes
  const SR = 16000;
  const FEED_MS = 200;               // sound to the speech model this often (each answer: the words so far)
  const RECENT_MS = 14 * 86400000;   // the mic used this recently: its model loads when the chat's box shows
  const LIVE_KEY = "studia-mic-live", USED_KEY = "studia-mic-used";
  const kept = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const keep = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* not kept */ } };
  // kb: the keyboard is on the mic (kept on it through its states: Stop, Writing…, the mic again). live: offered here,
  // as last known (so the button is there when the box is first drawn, not popping in after the check)
  const M = { state: "idle", sid: "", stream: null, ctx: null, node: null, analyser: null, buf: null, t0: 0, timer: 0,
    pend: [], rest: null, sending: null, before: "", text: "", tail: "", kb: false, asked: 0, warmed: false,
    live: kept(LIVE_KEY) === "1" ? true : kept(LIVE_KEY) === "0" ? false : null, flushing: null, sendAfter: false };
  St.mic = M;                        // (the tests)
  // turned on in this version at all (features.CHAT_MIC): off, nothing here is shown, asked for or loaded
  const on = () => (S.boot || {}).mic === true;

  // ------------------------------------------------------------------ is it offered here (a fast enough graphics card)
  function check() {
    if (!on() || Date.now() - M.asked < 30000) return;
    M.asked = Date.now();
    call("dictate_available").then((r) => {
      const live = !!(r && r.ok && r.live);
      keep(LIVE_KEY, live ? "1" : "0");
      if (live !== M.live) { M.live = live; redraw(); }
      if (live && recent()) warm();
    });
  }
  // asked soon after the window opens, not only when the chat's box is first drawn
  if (window.pywebview && window.pywebview.api) setTimeout(check, 3000);
  else window.addEventListener("pywebviewready", () => setTimeout(check, 3000), { once: true });
  const recent = () => { const u = Number(kept(USED_KEY) || 0); return u > 0 && Date.now() - u < RECENT_MS; };
  // its speech model loads before the press (cold, it took 9-15 s): when the chat's box shows for a student who used the
  // mic in the last two weeks, else when the pointer or the keyboard comes to the mic. Once until the mic is used again,
  // so a model freed after 10 idle minutes isn't loaded again and again for nothing
  function warm() {
    if (!on() || M.warmed || M.state !== "idle") return;
    M.warmed = true;
    call("dictate_warm");
  }
  const onMic = (e) => { const el = e.target && e.target.closest ? e.target.closest("#mic") : null; if (el && M.live) warm(); };
  document.addEventListener("pointerover", onMic);
  document.addEventListener("focusin", onMic);

  const clock = () => { const s = Math.max(0, Math.floor((Date.now() - M.t0) / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  function btnHTML() {
    if (!on()) return `<span id="mic" hidden></span>`;         // turned off: never, whatever localStorage says
    if (M.state === "idle") { check(); if (M.live && recent()) warm(); }
    if (M.state === "listening") {
      // (how loud it hears you: the dot's ring grows with your voice; the clock isn't read out every second)
      return `<span class="mic-live" id="mic"><i class="mic-dot" id="mic-level" aria-hidden="true"></i><span class="mic-label" role="status">${t("Listening…")}</span><span class="mic-time" id="mic-time" aria-hidden="true">${clock()}</span>
        <button type="button" class="btn ghost icon sm" data-act="mic" title="${esc(t("Stop"))}" aria-label="${esc(t("Stop"))}">${I("stop", "sm")}</button></span>`;
    }
    // (the model still loading when Stop came: it says so, the words follow once it is in)
    if (M.state === "writing") return `<span class="mic-writing" id="mic" tabindex="-1"><span role="status">${SPIN()} ${M.loading ? t("Getting ready…") : t("Writing…")}</span></span>`;
    // not offered on this PC (or not known yet): nothing in the box (Windows' own Win+H still types by voice)
    if (!M.live && M.state === "idle") return `<span id="mic" hidden></span>`;
    // (starting: aria-disabled, not disabled, so the keyboard stays on it)
    return `<button type="button" class="btn ghost icon sm mic-btn" id="mic" data-act="mic" ${M.state === "starting" ? 'aria-disabled="true"' : ""} title="${esc(t("Talk instead of typing"))}" aria-label="${esc(t("Talk instead of typing"))}">${I("mic", "sm")}</button>`;
  }
  St.micBtn = btnHTML;
  function redraw() {
    const el = document.getElementById("mic");
    if (!el) return;
    if (el.contains(document.activeElement)) M.kb = true;
    el.outerHTML = btnHTML();
    const now = document.getElementById("mic");
    const f = M.kb && now && (now.matches("[data-act], [tabindex]") ? now : now.querySelector("[data-act]"));
    if (f) f.focus({ preventScroll: true });
  }
  // the keyboard left the mic (a click or Tab elsewhere): its redraws leave the focus where it is
  document.addEventListener("focusin", (e) => { const el = document.getElementById("mic"); if (M.kb && el && !el.contains(e.target)) M.kb = false; });

  // ------------------------------------------------------------------ the words in the box while you talk
  // the box is shown as it will be: what was typed, the words so far, the last ones greyed (they may still change)
  // (each part a span of its own, changed in place: a screen reader is told the settled words as they come, not the
  // greyed ones that may still change, nor the whole box again every fifth of a second)
  function parts() {
    const said = [M.text, M.tail].some(Boolean);
    const sep = M.before && !/\s$/.test(M.before) && said ? " " : "";
    return [["mic-before", `${M.before}${sep}`, true], ["mic-said", M.text, false], ["mic-gap", M.text && M.tail ? " " : "", true],
      ["mic-tail", M.tail, true],
      // (after Stop the mic's pill says what is happening: no "keep talking" then)
      ["mic-hint", said || M.state === "writing" ? "" : `${M.before ? " " : ""}${M.loading ? t("Getting ready… keep talking.") : t("Start talking…")}`, false]];
  }
  function draftHTML() {
    return parts().map(([c, s, hide]) => `<span class="${c}"${hide ? ' aria-hidden="true"' : ""}>${esc(s)}</span>`).join("");
  }
  function paint() {
    const ta = document.getElementById("chat-input");
    if (!ta) return;
    const box = ta.parentElement;
    let d = document.getElementById("mic-draft");
    if (!d) {
      d = document.createElement("div");
      d.id = "mic-draft"; d.className = "mic-draft";
      if (d.setAttribute) d.setAttribute("aria-live", "polite");
      ta.insertAdjacentElement("afterend", d);
      d.innerHTML = draftHTML();
    } else {
      for (const [c, s] of parts()) {
        const el = d.querySelector ? d.querySelector(`.${c}`) : null;
        if (!el) { d.innerHTML = draftHTML(); break; }
        if (el.textContent !== s) el.textContent = s;
      }
    }
    if (box && box.classList) box.classList.add("mic-on");
    d.scrollTop = d.scrollHeight;
  }
  function unpaint() {
    const d = document.getElementById("mic-draft");
    if (d) d.remove();
    const ta = document.getElementById("chat-input");
    if (ta && ta.parentElement && ta.parentElement.classList) ta.parentElement.classList.remove("mic-on");
  }
  St.micDraft = draftHTML;           // (the tests)

  // ------------------------------------------------------------------ the sound
  // (asked "flush" at Stop: what it holds goes too, then "flushed": the last syllable isn't lost)
  const WORKLET = `class StudiaMic extends AudioWorkletProcessor {
    constructor() { super(); this.b = new Float32Array(1600); this.n = 0;
      this.port.onmessage = (e) => { if (e.data === "flush") { if (this.n) this.port.postMessage(this.b.slice(0, this.n)); this.n = 0; this.port.postMessage("flushed"); } }; }
    process(inputs) { const c = inputs[0] && inputs[0][0]; if (!c) return true;
      for (let i = 0; i < c.length; i++) { this.b[this.n++] = c[i]; if (this.n === this.b.length) { this.port.postMessage(this.b.slice(0)); this.n = 0; } }
      return true; } }
  registerProcessor("studia-mic", StudiaMic);`;
  function take(x) {
    if (x === "flushed") { if (M.flushing) M.flushing(); return; }
    if (M.state === "listening" || M.state === "starting" || M.flushing) M.pend.push(new Float32Array(x));
  }
  // Stop: the sound the worklet still holds, and what is on its way from it (at most a fifth of a second waited)
  function flush() {
    if (!M.node) return Promise.resolve();
    const port = M.node.port;
    return new Promise((resolve) => {
      const done = () => { if (M.flushing === done) M.flushing = null; resolve(); };
      M.flushing = done;
      setTimeout(done, 200);
      if (port && typeof port.postMessage === "function") port.postMessage("flush");
    });
  }
  async function capture() {
    const AC = window.AudioContext || window.webkitAudioContext;
    try { M.ctx = new AC({ sampleRate: SR }); } catch (e) { M.ctx = new AC(); }    // (else resampled in down())
    const src = M.ctx.createMediaStreamSource(M.stream);
    const mute = M.ctx.createGain(); mute.gain.value = 0; mute.connect(M.ctx.destination);
    try {
      // (a data: address: the app's page is a file:/// one, whose blob: modules Edge refuses as cross-origin, which left
      // the mic on the old ScriptProcessor until 5.0)
      await M.ctx.audioWorklet.addModule(`data:text/javascript;base64,${btoa(WORKLET)}`);
      M.node = new AudioWorkletNode(M.ctx, "studia-mic");
      M.node.port.onmessage = (e) => take(e.data);
    } catch (e) {
      M.node = M.ctx.createScriptProcessor(2048, 1, 1);
      // (Stop waits for its next delivery: what it held then comes too)
      M.node.onaudioprocess = (e) => { take(e.inputBuffer.getChannelData(0)); if (M.flushing) M.flushing(); };
    }
    src.connect(M.node); M.node.connect(mute);
    try { M.analyser = M.ctx.createAnalyser(); M.analyser.fftSize = 512; M.buf = new Uint8Array(M.analyser.fftSize); src.connect(M.analyser); }
    catch (e) { M.analyser = null; }       // (no bar then: the clock still says it listens)
    if (M.ctx.state === "suspended") { try { await M.ctx.resume(); } catch (e) { /* it plays once it may */ } }
  }
  // what came in since the last send, at 16 kHz, as 16-bit samples in base64
  function down(x, rate) {
    if (rate === SR) return x;
    const r = rate / SR, n = Math.floor(x.length / r), out = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = Math.floor(i * r), b = Math.min(x.length, Math.floor((i + 1) * r));
      let s = 0; for (let j = a; j < b; j++) s += x[j];
      out[i] = b > a ? s / (b - a) : 0;
    }
    return out;
  }
  function pcm() {
    if (!M.pend.length) return "";
    let len = M.pend.reduce((a, x) => a + x.length, 0);
    const all = new Float32Array(len); let o = 0;
    for (const x of M.pend) { all.set(x, o); o += x.length; }
    M.pend = [];
    const x = down(all, M.ctx ? M.ctx.sampleRate : SR);
    len = x.length;
    const bytes = new Uint8Array(len * 2), v = new DataView(bytes.buffer);
    for (let i = 0; i < len; i++) { const s = Math.max(-1, Math.min(1, x[i])); v.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true); }
    let str = "";
    for (let i = 0; i < bytes.length; i += 0x8000) str += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(str);
  }
  St.micPcm = (chunks, rate) => { M.pend = chunks; const c = M.ctx; M.ctx = { sampleRate: rate }; const b = pcm(); M.ctx = c; return b; };   // (the tests)

  // ------------------------------------------------------------------ press, talk, Stop
  const quit = () => { call("dictate_cancel", M.sid || ""); M.sid = ""; };      // (nothing sent: the lectures go on at once)
  async function start() {
    const md = navigator.mediaDevices;
    if (!md || !md.getUserMedia || !(window.AudioContext || window.webkitAudioContext)) { toast(t("The mic can't be used in this window."), "error"); return; }
    M.state = "starting"; redraw();
    const r = await call("dictate_ready");                   // (its speech model starts loading meanwhile)
    if (!r.ok || !r.ready) {
      M.state = "idle";
      if (r.why === "slow") { M.live = false; keep(LIVE_KEY, "0"); }
      redraw();
      toast(r.error || t("The mic can't be used in this window."), r.ok ? "info" : "error");
      return;
    }
    try {
      M.stream = await md.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
    } catch (e) {
      M.state = "idle"; redraw(); quit();
      toast(e && e.name === "NotFoundError" ? t("No microphone was found.") : t("IEUStudia can't use the microphone. Check Windows Settings → Privacy & security → Microphone."), "error");
      return;
    }
    if (!document.getElementById("chat-input")) { M.state = "idle"; release(); quit(); return; }    // the chat was left meanwhile
    M.pend = []; M.text = ""; M.tail = ""; M.loading = false;
    try { await capture(); } catch (e) { M.state = "idle"; release(); redraw(); quit(); toast(t("The mic can't be used in this window."), "error"); return; }
    const s = await call("dictate_start");
    if (!s.ok || M.state !== "starting") { const was = M.state; M.state = "idle"; release(); redraw(); quit(); if (was === "starting") toast(s.error || t("The mic can't be used in this window."), "error"); return; }
    M.sid = s.id;
    const ta = document.getElementById("chat-input");
    M.before = ta ? ta.value : S.chat.input || "";
    M.t0 = Date.now(); M.state = "listening";
    redraw(); paint();
    M.timer = setInterval(tick, FEED_MS);
  }
  function level() {
    if (!M.analyser) return 0;
    M.analyser.getByteTimeDomainData(M.buf);
    let sum = 0;
    for (let i = 0; i < M.buf.length; i++) { const v = (M.buf[i] - 128) / 128; sum += v * v; }
    return Math.min(1, Math.sqrt(sum / M.buf.length) * 4);
  }
  // the words so far, as the speech model has them now (each answer to a send)
  function feed() {
    if (M.sending || M.state !== "listening") return;
    const b = pcm(), sid = M.sid;
    M.sending = call("dictate_feed", sid, b).then((r) => {
      M.sending = null;
      if (M.state !== "listening" || sid !== M.sid) return;
      if (!r.ok) { fail(r); return; }
      M.loading = r.state === "loading";
      M.text = r.text || ""; M.tail = r.tail || "";
      paint();
    });
  }
  St.micFeed = feed;                 // (the tests)
  function tick() {
    if (M.state !== "listening") return;
    if (!document.getElementById("chat-input")) { cancel(); return; }     // the chat was left: thrown away
    if ((Date.now() - M.t0) / 1000 >= MAX_S) { stop(); return; }
    feed();
    if (!document.getElementById("mic-draft")) paint();                    // (the box was drawn again meanwhile)
    const c = document.getElementById("mic-time"); if (c) c.textContent = clock();
    const b = document.getElementById("mic-level"); if (b && M.analyser) b.style.setProperty("--lv", level().toFixed(2));
  }
  function release() {
    clearInterval(M.timer); M.timer = 0;
    try { if (M.node) { M.node.onaudioprocess = null; if (M.node.port) M.node.port.onmessage = null; M.node.disconnect(); } } catch (e) { /* gone */ }
    try { if (M.stream) M.stream.getTracks().forEach((x) => x.stop()); } catch (e) { /* already stopped */ }
    try { if (M.ctx) M.ctx.close(); } catch (e) { /* already closed */ }
    M.stream = null; M.node = null; M.analyser = null;
  }
  function fail(r) {
    M.state = "idle"; release(); M.sid = ""; M.ctx = null; M.sendAfter = false; M.loading = false;
    if (r && r.why === "slow") { M.live = false; keep(LIVE_KEY, "0"); }
    unpaint(); redraw();
    toast((r && r.error) || t("The mic can't be used in this window."), r && (r.why === "nothing" || r.why === "slow") ? "info" : "error");
  }
  async function stop() {
    if (M.state !== "listening") return;
    M.state = "writing"; redraw(); paint();
    clearInterval(M.timer); M.timer = 0;
    await flush();                                                        // (the last syllable, still in the worklet)
    if (M.sending) await M.sending;                                       // (the sound goes in its order)
    const b = pcm(), sid = M.sid;
    release(); M.ctx = null;
    let r;
    try { r = await call("dictate_stop", sid, b); } catch (e) { r = { ok: false, error: String(e) }; }
    M.sid = "";
    const send = M.sendAfter;
    M.sendAfter = false;
    if (M.state !== "writing") return;                                   // (thrown away meanwhile)
    M.state = "idle"; M.loading = false; unpaint();
    if (r.slow) { M.live = false; keep(LIVE_KEY, "0"); }                  // (this card is too slow for it: no mic from now)
    redraw();
    if (!r.ok) { toast(r.error || t("The mic can't be used in this window."), r.why === "nothing" ? "info" : "error"); return; }
    keep(USED_KEY, String(Date.now())); M.warmed = false;
    put(r.text || "");
    if (r.slow) toast(r.error, "info");
    if (send && r.text && St.sendChat) St.sendChat();                    // (Send was pressed while listening)
  }
  function cancel() {
    if (M.state !== "listening") return;
    M.state = "idle"; M.sendAfter = false;
    release(); M.ctx = null; M.pend = [];
    unpaint(); redraw();
    quit();
  }
  // the words into the box after what is typed there, for the student to check before Send
  function put(text) {
    if (!text) return;
    const ta = document.getElementById("chat-input");
    const before = ta ? ta.value : S.chat.input || "";
    const value = before && !/\s$/.test(before) ? `${before} ${text}` : `${before}${text}`;
    S.chat.input = value;
    if (!ta) return;
    ta.value = value;
    ta.dispatchEvent(new Event("input", { bubbles: true }));       // (app.js: kept, and the box grows)
    ta.focus({ preventScroll: true });
    try { ta.setSelectionRange(value.length, value.length); } catch (e) { /* not a text box */ }
  }
  St.micPut = put;                   // (the tests)

  // Send (or Enter) while the mic is on, as in ChatGPT or Claude: it stops, the last words come, and it all goes
  function holdSend(e) {
    if (M.state === "idle") return false;
    e.preventDefault(); e.stopImmediatePropagation();
    if (M.state === "starting") return true;                              // (nothing said yet)
    M.sendAfter = true;
    if (M.state === "listening") stop();
    return true;
  }
  document.addEventListener("keydown", (e) => {
    if (M.state === "listening" && e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); return; }
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target && e.target.id === "chat-input") holdSend(e);
  }, true);
  document.addEventListener("submit", (e) => { if (e.target && e.target.dataset && e.target.dataset.form === "chat") holdSend(e); }, true);

  Object.assign(A, {
    mic: () => (!on() ? undefined : M.state === "listening" ? stop() : M.state === "idle" ? start() : undefined),
  });

  // ------------------------------------------------------------------ browser preview (mock): the words come as you talk
  const SAID = () => (t.lang() === "tr" ? "Beklenen değer ile varyans arasındaki fark ne, bir örnekle anlatır mısın?"
    : "What's the difference between the expected value and the variance, with an example?").split(" ");
  let mockT0 = 0;
  St.mocks.dictate_available = () => ({ ok: true, live: true });
  St.mocks.dictate_warm = () => ({ ok: true, loading: false });
  St.mocks.dictate_ready = () => ({ ok: true, ready: true, why: "", error: "", model: "large-v3-turbo", label: t("Fast & accurate") });
  St.mocks.dictate_start = () => { mockT0 = Date.now(); return { ok: true, id: "mock" }; };
  St.mocks.dictate_feed = () => {
    const w = SAID(), n = Math.min(w.length, Math.max(0, Math.floor((Date.now() - mockT0 - 900) / 330)));
    const k = Math.max(0, n - 2);
    return { ok: true, state: "live", text: w.slice(0, k).join(" "), tail: w.slice(k, n).join(" ") };
  };
  St.mocks.dictate_stop = () => new Promise((resolve) => setTimeout(() => resolve({ ok: true, lang: t.lang() === "tr" ? "tr" : "en",
    text: SAID().slice(0, Math.max(1, Math.min(SAID().length, Math.floor((Date.now() - mockT0 - 900) / 330)))).join(" ") }), 300));
  St.mocks.dictate_cancel = () => ({ ok: true });
})();
