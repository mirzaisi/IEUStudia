"""Save as picture on a chat drawing (5.1.0, D1), in Edge with the preview's made-up data (edge_page.py): the drawing's
own sandboxed frame makes the PNG of what it shows (its sheet's colours, a typeset formula label: the canvas is not
held back by it), at twice its size, and in the app's theme of now (the frame is told on its own channel: the page's
own messages don't reach a sandboxed frame from a file: page); the page saves it through the app (the preview's
stand-in) and says where.

(Headless Edge runs on virtual time, which the drawing's frame, a process of its own, doesn't follow: the page's
waits jump ahead while the frame works in real time. So the page waits for the picture without its 15 s limit
(St.draw.wait), in many short steps.)"""

import json

from edge_page import browser, run

SVG = ('<svg viewBox="0 0 200 100" xmlns="http://www.w3.org/2000/svg"><rect class="box blue" x="10" y="10" width="80" '
       'height="50"/><line class="wire" x1="90" y1="35" x2="180" y2="35"/><text x="120" y="80" class="label">$V = IR$</text></svg>')


@browser
def test_an_svg_drawing_saves_as_a_png_of_what_it_shows(tmp_path):
    out = run(tmp_path, """
    St.draw.wait = 1e9;
    const picture = async (frame) => { let png = null; St.draw.askPicture(frame).then((v) => { png = v; }); await until(() => png !== null, 500000); return png; };
    S.boot = { ...(S.boot || {}), draw: true };
    const holder = document.createElement("div");
    holder.className = "md"; holder.style.width = "600px";
    document.body.appendChild(holder);
    holder.innerHTML = St.drawBlock("svg", %s, true, false);
    const frame = holder.querySelector("iframe.cd-frame");
    await until(() => St.draw.ports.has(frame.contentWindow) && frame.style.height !== "300px", 500000);   // (its height posted: drawn)
    const png = await picture(frame);
    out.head = png.slice(0, 22);
    const img = new Image(); img.src = png; await img.decode();
    out.size = [img.naturalWidth, img.naturalHeight];
    const cv = document.createElement("canvas"); cv.width = img.naturalWidth; cv.height = img.naturalHeight;
    const cx = cv.getContext("2d"); cx.drawImage(img, 0, 0);
    const px = cx.getImageData(0, 0, cv.width, cv.height).data;
    let blue = 0, white = 0, dark = 0;
    for (let i = 0; i < px.length; i += 4) {
      const r = px[i], g = px[i + 1], b = px[i + 2];
      if (b > 200 && r < 90 && g < 130) blue++;                  // the box's edge (--blue: #2563eb)
      else if (r > 245 && g > 245 && b > 245) white++;           // the sheet
      else if (r < 80 && g < 80 && b < 80) dark++;               // the wire and the formula, in the sheet's ink
    }
    out.blue = blue; out.white = white; out.dark = dark;
    // the app's theme changed: the drawing follows it (told on its channel), and so does its picture
    document.documentElement.dataset.theme = "dark";
    let corner = null;
    for (let n = 0; n < 40 && !(corner && corner[0] < 100); n++) {
      const dimg = new Image(); dimg.src = await picture(frame); await dimg.decode();
      const dc = document.createElement("canvas"); dc.width = 4; dc.height = 4;
      dc.getContext("2d").drawImage(dimg, 0, 0, 4, 4, 0, 0, 4, 4);
      corner = [...dc.getContext("2d").getImageData(0, 0, 1, 1).data].slice(0, 3);
    }
    out.darkCorner = corner;
    document.documentElement.dataset.theme = "light";
    // Save as picture: the app saves it and the toast says where
    holder.querySelector("[data-act='draw-save']").click();
    await until(() => document.querySelector("#toasts .toast"), 500000);
    out.toast = document.querySelector("#toasts .toast").textContent.trim();
""" % json.dumps(SVG), budget=1500000)
    assert out["head"] == "data:image/png;base64,"
    w, h = out["size"]
    assert w > 600 and abs(h * 2 - w) <= 8                          # twice its size, its shape kept (200 × 100)
    assert out["blue"] > 100 and out["white"] > w * h * 0.5 and out["dark"] > 100
    assert out["darkCorner"] == [0x1c, 0x1c, 0x1c]                  # the dark sheet (--paper: #1c1c1c)
    assert out["toast"].startswith("Picture saved: Drawing.png") and "Show in folder" in out["toast"]
