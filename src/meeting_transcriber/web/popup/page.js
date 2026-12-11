  // The processing panel is redrawn every second while a step runs. A click needs the same button on mouse-down and
  // mouse-up, so while a button is held down the redraw waits until it is released.
  let pressing = false, deferred = null, pressTimer = null;
  function release() {
    pressing = false;
    clearTimeout(pressTimer);
    if (deferred) { const d = deferred; deferred = null; setTimeout(() => window.render(d), 0); }
  }
  document.addEventListener("mousedown", () => { pressing = true; clearTimeout(pressTimer); pressTimer = setTimeout(release, 1500); }, true);
  document.addEventListener("mouseup", () => setTimeout(release, 0), true);

  let lastJson = "";
  // What makes one spec the same as another for drawing: everything but where a playing sample has got to (it changes with every push; the progress
  // reports move it on their own, and drawing the panel again would flicker the buttons under the pointer and set the marker back).
  function specKey(s) { return JSON.stringify({ ...s, fresh: false }, function (k, v) { return k === "at" && this && this.peaks ? undefined : v; }); }
  window.render = function (s) {
    if (pressing && s.kind === "status") { deferred = s; return; }
    if (s.kind === "docs" || s.kind === "status" || s.kind === "ctl") {
      const json = specKey(s);
      if (!s.fresh && json === lastJson && spec && spec.kind === s.kind) { report(); return; }  // nothing changed: leave the buttons alone (a fresh one always draws, to slide in)
      lastJson = json;
      if (s.kind === "docs" && spec && spec.kind === "docs" && patchDocs(s)) { spec = { ...s, fresh: false }; report(); return; }
    } else {
      lastJson = "";
    }
    if (s.fresh || s.kind !== "menu") subOpen = 0;
    spec = { ...s, fresh: false };
    hov = null;
    const listBox = wrap.querySelector(".lst"), keepList = listBox ? listBox.scrollTop : 0;
    const scroll = wrap.querySelector(".rows"), tabWas = wrap.querySelector(".card.docs"), keep = scroll && !(s.kind === "docs" && tabWas && tabWas.dataset.tab !== s.tab) ? scroll.scrollTop : 0;
    wrap.innerHTML = s.kind === "tip" ? renderTip(s) : s.kind === "toast" ? renderToast(s) : s.kind === "ctl" ? renderCtl(s) : s.kind === "menu" ? renderMenu(s) : s.kind === "docs" ? renderDocs(s) : renderStatus(s);
    if (s.kind === "menu") alignSubs();
    if (s.kind === "status" && window.__fitQuote) window.__fitQuote();
    const again = wrap.querySelector(".rows");
    if (again && keep) again.scrollTop = keep;  // the list is redrawn every second while files are being read: stay where you were
    const lstWas = keepList && wrap.querySelector(".lst");
    if (lstWas) lstWas.scrollTop = keepList;  // and so is the list of samples
    if (s.kind === "status" && window.__fitList) window.__fitList();  // unless another sample is the current one now
    const added = s.kind === "docs" && s.reveal && [...wrap.querySelectorAll(".dr")].find((r) => r.dataset.id === s.reveal);
    if (added) added.scrollIntoView({ block: "nearest" });  // what you just added is in view
    report();
  };

  function report() {
    const r = wrap.getBoundingClientRect();
    let h = Math.ceil(r.height);
    // The processing panel's window is always as tall as it can ever be: opening or closing a tab only changes what is drawn
    // inside it, never the window (resizing a web view flickers). Python lets clicks through everywhere but the card.
    if (spec && spec.kind === "status" && spec.maxH) h = Math.max(h, Math.floor(spec.maxH) + 28);
    lastSize = Math.ceil(r.width) + "x" + h;
    post({ op: "size", w: Math.ceil(r.width), h });
    postRects();
  }

  // The bar has slid all the way out (Python says so, a moment after it started): the buttons respond from now on, and their
  // places are measured again (they were measured while the bar was still moving).
  window.__ready = function () {
    const c = wrap.querySelector(".ctlclip");
    if (c && !c.classList.contains("out")) { c.classList.add("ready"); postRects(); }
  };
  window.__slideOut = function () { const c = wrap.querySelector(".ctlclip"); if (c) c.classList.add("out"); };
  window.__fade = function () { const t = wrap.querySelector(".toast"); if (t) t.classList.add("fade"); };
  window.addEventListener("resize", () => postRects());
  wrap.addEventListener("scroll", () => postRects(), true);  // scrolling the documents list moves the rows  // the panel was resized to fit: positions changed

  // What Python needs to know about this page: for the menu, which parts are really menu (everywhere else a click
  // must reach the app behind); for any page, where the rows and buttons are, so it can tell which one the pointer
  // is over (the page does not reliably hear about the mouse while its panel is not the key window).
  function postRects() {
    if (!spec) return;
    const list = [];
    if (spec.kind === "menu" || spec.kind === "status") {
      wrap.querySelectorAll(".card").forEach((el) => {
        if (getComputedStyle(el).visibility === "hidden") return;
        const r = el.getBoundingClientRect();
        list.push({ x: r.x, y: r.y, w: r.width, h: r.height });
      });
    }
    const rows = [];
    wrap.querySelectorAll(".row, .b, .x, .tr, .cb, .th, .sp, .ib i, .dr, .dtab").forEach((el, i) => {
      el.dataset.hi = i;
      const card = el.closest(".card");
      if (!card || getComputedStyle(card).visibility === "hidden") return;
      // (the sliding bar is measured where it will rest, not where the animation has it right now)
      let r = el.getBoundingClientRect();
      if (spec.kind === "ctl") {
        const m = new DOMMatrix(getComputedStyle(el.closest(".ctl")).transform);  // take the slide's offset back out
        r = { x: r.x - m.m41, y: r.y - m.m42, width: r.width, height: r.height, top: r.top - m.m42, bottom: r.bottom - m.m42 };
      }
      let hidden = false;
      for (const box of [el.closest(".rows"), el.closest(".lst")]) {  // a row scrolled out of a list can not be hovered or clicked
        if (!box) continue;
        const b = box.getBoundingClientRect();
        if (r.bottom < b.top + 2 || r.top > b.bottom - 2) hidden = true;
      }
      if (hidden) return;
      const row = { i, x: r.x, y: r.y, w: r.width, h: r.height, tip: el.dataset.tip || "", sub: el.dataset.sub || "", tab: el.classList.contains("th") };
      const pic = el.classList.contains("dr") && el.querySelector(".pic, .ft");  // what the row's preview zooms out of
      if (pic) {
        const p = pic.getBoundingClientRect();
        row.from = { id: el.dataset.id, x: p.x, y: p.y, w: p.width, h: p.height };
      }
      rows.push(row);
    });
    rows.sort((a, b) => a.w * a.h - b.w * b.h);  // a tab's icon buttons sit inside its row: the smaller one wins when the pointer is on both
    post({ op: "rects", rects: list, rows });
  }

  // Python found the pointer over item i (-1: none). In the menu, "Summary style" opens its submenu, another menu
  // row closes it, a submenu row (or the gap between the two) leaves it as it is.
  window.__setHoverRow = function (i) {
    if (hov) hov.classList.remove("hov");
    hov = i >= 0 ? wrap.querySelector('[data-hi="' + i + '"]') : null;
    if (hov) {
      hov.classList.add("hov");
      if (spec && spec.kind === "menu" && !hov.closest(".sub")) setSub(hov.dataset.sub ? Number(hov.dataset.sub) : 0);
    }
  };

  wrap.addEventListener("click", (e) => {
    const row = e.target.closest(".row, .b, .x, .tr, .cb, .th, .sp, .ib i, .dr, .dtab");
    if (!row || !spec) return;
    if (spec.kind === "status" && row.dataset.tab) { toggleTab(Number(row.dataset.tab)); return; }
    if (spec.kind === "status" && row.dataset.spt) { toggleSpeakers(Number(row.dataset.spt)); return; }
    if (spec.kind === "status" && row.dataset.local) { window.__local(row, e); return; }
    if (spec.kind === "ctl") {
      const clip = wrap.querySelector(".ctlclip");  // the buttons only respond once the bar has fully slid out (and not while it slides back)
      if (row.dataset.act && clip && clip.classList.contains("ready") && !clip.classList.contains("out")) post({ op: "ctl_" + row.dataset.act });
      return;
    }
    if (spec.kind === "docs") { if (row.dataset.act) post({ op: row.dataset.act, id: row.dataset.id || null }); return; }
    if (row.dataset.sub) { setSub(Number(row.dataset.sub)); return; }
    if (spec.kind === "menu" && row.dataset.id) post({ op: "menu_click", id: row.dataset.id });
    else if (row.dataset.act) post({ op: "status_" + row.dataset.act, id: row.dataset.job ? Number(row.dataset.job) : null, arg: (window.__argFor ? window.__argFor(row, e) : row.dataset.arg) || null });
  });
  wrap.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && (e.target.classList.contains("row") || e.target.classList.contains("th") || e.target.classList.contains("sp"))) { e.preventDefault(); e.target.click(); }
  });

  document.addEventListener("click", (e) => { const b = e.target.closest("button, .row"); if (b) b.blur(); }, true);

  post({ op: "ready" });
