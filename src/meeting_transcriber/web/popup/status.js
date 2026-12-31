  function icon(state) {
    return state === "done" ? CHECK : state === "now" ? '<span class="spin"></span>' : state === "paused" ? PAUSE_S : state === "cancelled" ? X_S : '<span class="ring"></span>';
  }

  function renderSteps(job) {
    return job.steps.map((st) => {
      const kids = (st.children || []).map((c) =>
        '<div class="kid ' + c.state + '">' + (c.state === "done" ? CHECK_S : c.state === "now" ? '<span class="spin" style="width:11px;height:11px;border-width:2px"></span>' : c.state === "paused" ? PAUSE_S : c.state === "cancelled" ? X_S : '<span class="ring" style="width:11px;height:11px"></span>') +
        "<span>" + esc(c.label) + '</span><span class="r">' + esc(c.sub || "") + "</span></div>").join("");
      return '<div class="step ' + st.state + '"><span class="ic">' + icon(st.state) + "</span><div>" + esc(st.label) + (st.sub ? "<small>" + esc(st.sub) + "</small>" : st.detail && st.state !== "done" ? "<small>" + esc(st.detail).replace(/\n/g, "<br>") + "</small>" : "") + "</div></div>" + kids;
    }).join("");
  }

  // ---- the processing panel: one tab per meeting, newest first. Clicking a tab's row opens or closes it (one open at a time,
  // none is allowed); the icon buttons on its right act without opening it. Until you open or close a tab yourself the
  // meeting being processed is open; after that your choice stays.
  let openJob = null, touched = false;
  const IC = (path, fill) => '<svg width="16" height="16" viewBox="0 0 24 24" fill="' + (fill ? "currentColor" : "none") + '" stroke="' + (fill ? "none" : "currentColor") + '" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + path + "</svg>";
  const I_PAUSE = IC('<rect x="6" y="5" width="4" height="14" rx="1.2"/><rect x="14" y="5" width="4" height="14" rx="1.2"/>', true);
  const I_PLAY = IC('<path d="M8 5.5v13l11-6.5z"/>', true);
  const I_X = IC('<path d="M6 6l12 12M18 6L6 18"/>').replace('stroke-width="1.9"', 'stroke-width="2.4"');
  const I_DOC = IC('<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4"/><path d="M9 12h7M9 16h5"/>');
  const I_FOLDER = IC('<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>');
  const I_AGAIN = IC('<path d="M20 12a8 8 0 1 1-2.5-5.8"/><path d="M20 4v5h-5"/>');
  const CHEV_C = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';
  const CHEV_O = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>';
  const S_FAIL = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#ff453a" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M12 5v9M12 18v1"/></svg>';
  const hhmm = (t) => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };

  function tabInfo(j) {  // the status icon, the one-line status and the icon buttons of a meeting's tab
    const cur = j.steps.find((st) => st.state === "now" || st.state === "paused");
    const btn = (act, tip, icon, cls) => ({ act, tip, icon, cls: cls || "" });
    if (j.state === "queued") return { si: '<span class="ring"></span>', line: j.stopping ? "Cancelling…" : "Waiting for the meeting before it", cls: "", btns: j.stopping ? [] : [btn("cancel", "Cancel", I_X, "red")] };
    if (j.state === "paused") return { si: PAUSE_S, line: "Paused at " + (cur ? cur.label : "…"), cls: "amb", btns: [btn("resume", "Resume", I_PLAY, "amb"), btn("cancel", "Cancel", I_X, "red")] };
    if (j.state === "done") return { si: CHECK, line: "Done" + (j.finished ? " · " + hhmm(j.finished) : ""), cls: "grn", btns: [btn("summary", j.mode === "name" ? "Open transcript" : "Open summary", I_DOC), btn("folder", "Show folder", I_FOLDER), btn("dismiss", "Dismiss", I_X)] };
    if (j.state === "failed") return { si: S_FAIL, line: "Failed · " + (j.error || "see the folder"), cls: "red", btns: [btn("again", "Process again", I_AGAIN), btn("folder", "Show folder", I_FOLDER), btn("dismiss", "Dismiss", I_X)] };
    if (j.state === "cancelled") return { si: X_S, line: "Cancelled · the recording is kept", cls: "red", btns: [btn("again", "Process again", I_AGAIN), btn("dismiss", "Dismiss", I_X)] };
    let line = cur ? cur.label : "Working";  // running
    const kid = cur && (cur.children || []).find((c) => c.state === "now" && c.sub);
    if (kid) line += " · " + kid.sub; else if (cur && cur.sub) line += " · " + cur.sub;
    if (j.stopping) return { si: '<span class="spin"></span>', line: j.stopping === "cancel" ? "Stopping…" : "Pausing…", cls: "", btns: [] };
    return { si: '<span class="spin"></span>', line, cls: "", btns: [btn("pause", "Pause", I_PAUSE), btn("cancel", "Cancel", I_X, "red")] };
  }

  // ---- a finished meeting's speakers: who the other people are, to fix a name or fill a blank (see meetings/speakers.py). Each person
  // folds open to hear every one of their lines (see app/speaker_controller.py for what the buttons do); one person is open at a time.
  const spOpen = new Set();
  let quoteMore = false;  // the whole line shown instead of two lines (kept as you move between samples and people)
  let orderMenu = null;  // "job|label" whose "Clearest / Chronological" menu is showing
  const PIC = (path, n, w, fill) => '<svg width="' + n + '" height="' + n + '" viewBox="0 0 24 24" fill="' + (fill ? "currentColor" : "none") + '" stroke="' + (fill ? "none" : "currentColor") + '" stroke-width="' + (w || 2.2) + '" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + path + '"/></svg>';
  const P_PLAY = PIC("M7 4l13 8-13 8z", 11, 0, true), P_PLAY_L = PIC("M8 5.5v13l11-6.5z", 13, 0, true), P_PAUSE_L = PIC("M7 5h3.5v14H7zM13.5 5H17v14h-3.5z", 13, 0, true);
  const P_WAVE = PIC("M6 10v4M10 6v12M14 9v6M18 11v2", 13, 2.6), P_PAUSED = PIC("M7 5h3.5v14H7zM13.5 5H17v14h-3.5z", 11, 0, true);
  const P_LEFT = PIC("M15 6l-6 6 6 6", 13), P_RIGHT = PIC("M9 6l6 6-6 6", 13), P_DOWN = PIC("M6 9l6 6 6-6", 10), P_DOWN_C = PIC("M6 9l6 6 6-6", 13), P_UP_C = PIC("M6 15l6-6 6 6", 13);
  const P_LEFT_S = PIC("M15 6l-6 6 6 6", 11), P_RIGHT_S = PIC("M9 6l6 6-6 6", 11);
  const mmss = (t) => String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(Math.floor(t % 60)).padStart(2, "0");
  const argOf = (label, v) => esc(label) + (v === undefined ? "" : "&#9;" + esc(v));

  const aboutText = (elapsed, secs, rest) => (elapsed === null ? "" : Math.min(elapsed, secs).toFixed(1) + " / ") + secs.toFixed(1) + "s · " + rest;
  function waveBars(o) {  // the sound of the stretch: the bars are drawn from the recording; the dimmer ones are the extra seconds before and after
    const n = 135, secs = o.secs || 1, lead = Math.min(n, Math.round(n * o.lead / secs)), tail = Math.min(n - lead, Math.round(n * o.tail / secs));
    let out = "";
    for (let k = 0; k < n; k++) {
      const h = o.peaks ? 5 + o.peaks[k] * 26 : 8;
      out += '<i class="' + (k < lead || k >= n - tail ? "x" : "") + '" style="height:' + h.toFixed(0) + 'px"></i>';
    }
    const f = o.at ? Math.min(1, o.at / secs) : 0;  // how far it has got: the blue is the same bars cut at the marker, not whole bars turned blue
    return '<div class="bs">' + out + '</div><div class="bs bl" style="clip-path:inset(0 ' + ((1 - f) * 100).toFixed(2) + '% 0 0)">' + out + '</div><span class="ph" style="left:' + (f * 100).toFixed(2) + '%"></span>';
  }

  function renderOpen(j, r) {
    const o = r.open, label = r.label, id = j.id, many = o.count > 1, can = j.canPlay;
    const A = (act, v, extra) => 'data-act="' + act + '" data-job="' + id + '" data-arg="' + argOf(label, v) + '"' + (extra || "");
    const first = o.pos === 0, last = o.pos === o.count - 1;
    const arrow = (act, icon, off) => '<span class="sp ib2' + (off ? " off" : "") + '" ' + (off ? "" : A(act)) + ' role="button" aria-label="' + (act === "prev" ? "Previous sample" : "Next sample") + '">' + icon + "</span>";
    const menu = orderMenu === id + "|" + label ? '<div class="menu"><div class="sp mi' + (o.order === "clear" ? " on" : "") + '" data-local="ord" data-job="' + id + '" data-arg="' + esc(label) + '" data-v="clear" role="button"><span class="ck">' + (o.order === "clear" ? "✓" : "") + '</span><span>Clearest</span></div>' +
      '<div class="sp mi' + (o.order === "time" ? " on" : "") + '" data-local="ord" data-job="' + id + '" data-arg="' + esc(label) + '" data-v="time" role="button"><span class="ck">' + (o.order === "time" ? "✓" : "") + '</span><span>Chronological</span></div></div>' : "";
    const rest = o.now.clear ? "only this voice" : "someone else talks too", secs = o.secs || 1;
    const about = aboutText(r.playing ? o.at || 0 : null, secs, rest);  // how long, and how far it has got while it plays (with a strip it is shown on it, in the middle)
    const quote = '<div><div class="qbox"><div class="quote' + (quoteMore ? "" : " clamp") + '">“' + esc(o.now.text) + "”</div></div></div>";
    const playing = r.playing && !r.paused;
    const pb = '<span class="sp pb' + (r.playing && !r.paused ? " on" : "") + (can ? "" : " off") + '" ' + A("play") + ' data-tip="' + esc(can ? (playing ? "Pause" : "Play") : "No recording") + '" role="button" aria-label="' + (playing ? "Pause" : "Play") + '">' + (playing ? P_PAUSE_L : P_PLAY_L) + "</span>";
    const player = '<div class="pl"><div class="sp wv' + (can ? "" : " off") + (r.playing ? " live" : "") + '" ' + (can ? A("seek", "0", ' data-seek="1"') : "") + ' role="slider" aria-label="Position in the sample">' + waveBars(o) + "</div></div>";
    const nav = '<div class="nav">' + arrow("prev", P_LEFT, !many || first) + '<div class="mid">Sample ' + (o.pos + 1) + "/" + o.count +
      (many ? '<span class="sp srt" data-local="menu" data-job="' + id + '" data-arg="' + esc(label) + '" role="button">' + (o.order === "clear" ? "Clearest" : "Chronological") + " " + P_DOWN + "</span>" : "") + "</div>" + arrow("next", P_RIGHT, !many || last) + menu + "</div>";
    const tipFor = (side) => (o[side] >= 3 ? "9s " + side + " (most)" : "+3s " + side);
    const chip = (side, icon) => '<span data-tip="' + tipFor(side) + '" class="sp cp' + (o[side] ? " on" : "") + (o[side] >= 3 ? " off" : "") + '" ' + (o[side] >= 3 ? "" : A("more", side)) + ' role="button" aria-label="' + tipFor(side) + '">' + icon + "</span>";
    const more = '<div class="chips">' + (can ? chip("before", P_LEFT_S) : "") + pb + (can ? chip("after", P_RIGHT_S) : "") +
      (can && (o.before || o.after) ? '<span class="sp cp rs" data-tip="Reset" ' + A("more", "reset") + ' role="button">Reset</span>' : "") + "</div>";
    let strip = "";
    {
      const ticks = o.samples.map((s, i) => '<i class="' + (i === o.pos ? "c " : "") + (s.clear ? "" : "o") + '" style="left:' + (s.start / o.total * 100).toFixed(2) + '%"></i>').join("");
      const here = o.samples[o.pos].start;
      strip = '<div><div class="mapn"><span style="left:clamp(14px, ' + (here / o.total * 100).toFixed(2) + '%, calc(100% - 14px))">' + mmss(here) + '</span></div><div class="' + (many ? "sp " : "") + 'map" ' + (many ? A("map", "0", ' data-map="1"') + ' role="button" aria-label="Pick a sample by where it is in the meeting"' : "") + '>' + ticks + '</div><div class="mapl"><span>00:00</span><span class="ab" data-rest="' + rest + '">' + about + '</span><span>' + mmss(o.total) + "</span></div></div>";
    }
    let list = "";
    if (many) {
      const rows = o.listOpen ? '<div class="lst" data-key="' + esc(label) + "|" + o.pos + '">' + o.samples.map((s, i) => '<div class="sp rl' + (i === o.pos ? " cur" : "") + '" ' + A("pick", String(i)) + ' role="button"><span class="t">' + esc(s.at) + '</span><span class="s">' + esc(s.text) + '</span><span class="g">' + (i === o.pos && r.playing && !r.paused ? P_WAVE : "") + '</span><span class="d' + (s.clear ? "" : " o") + '"></span></div>').join("") + "</div>" : "";
      list = '<div class="sp lh" ' + A("list") + ' role="button" aria-expanded="' + o.listOpen + '"><span class="chev">' + (o.listOpen ? CHEV_O : CHEV_C) + "</span>All (" + o.count + ')<span class="r">Auto-play <span class="sp sw' + (o.through ? " on" : "") + '" ' + A("through") + ' role="switch" aria-checked="' + o.through + '"></span></span></div>' + rows;
    }
    const name = '<button class="b" ' + A("rename") + ">" + (r.name ? "Rename…" : "Name…") + "</button>";
    return '<div class="lis">' + nav + strip + player + more + quote + list + name + "</div>";
  }

  function renderSpeakers(j) {
    const list = j.speakers || [];
    if (!list.length) return "";
    const open = spOpen.has(j.id), named = list.filter((r) => r.name).length;
    const head = '<div class="sp sph" tabindex="0" role="button" aria-expanded="' + open + '" data-spt="' + j.id + '"><span class="chev">' + (open ? CHEV_O : CHEV_C) + "</span><b>Speakers</b><span class=\"r\">" + named + "/" + list.length + " named</span></div>";
    if (!open) return '<div class="spw">' + head + "</div>";
    const rows = list.map((r) => {
      const label = esc(r.label);
      const chip = r.name ? '<span class="sp nm ' + (r.by === "user" ? "usr" : "auto") + '" data-act="rename" data-job="' + j.id + '" data-arg="' + label + '" data-tip="' + esc(r.by === "user" ? "Set by you" : "From the transcript") + '" role="button">' + esc(r.name) + "</span>"
        : '<span class="sp nm ask" data-act="rename" data-job="' + j.id + '" data-arg="' + label + '" data-tip="Add a name" role="button">Who is this?</span>';
      const has = r.count > 0, isOpen = !!r.open;
      const play = has ? '<span class="sp pl' + (r.playing && !r.paused ? " on" : "") + (j.canPlay ? "" : " off") + '" data-act="play" data-job="' + j.id + '" data-arg="' + label + '" data-tip="' + esc(!j.canPlay ? "No recording" : r.playing && !r.paused ? "Pause" : r.paused ? "Play on" : "Play") + '" role="button" aria-label="Play a sample of ' + label + '">' + (r.paused ? P_PAUSED : r.playing ? P_WAVE : P_PLAY) + "</span>" : "";
      const fold = has ? '<span class="sp cv" data-act="open" data-job="' + j.id + '" data-arg="' + label + '" data-tip="' + (isOpen ? "Hide samples" : "Show " + (r.count === 1 ? "1 sample" : r.count + " samples")) + '" role="button" aria-expanded="' + isOpen + '" aria-label="' + (isOpen ? "Close" : "Open") + " the samples of " + label + '">' + (isOpen ? P_UP_C : P_DOWN_C) + "</span>" : "";
      return '<div class="' + (has ? "sp " : "") + 'srow' + (isOpen ? " openrow" : "") + '"' + (has ? ' data-act="open" data-job="' + j.id + '" data-arg="' + label + '" role="button" aria-expanded="' + isOpen + '"' : "") + '><span class="sl">' + label + '</span><span class="ar">→</span>' + chip + '<span class="end">' + play + fold + "</span></div>" + (isOpen ? renderOpen(j, r) : "");
    }).join("");
    let extra = "";
    if (j.speakersStale) extra += '<div class="snote">The summary still uses the old names.</div><div class="btns"><button class="b main" data-act="resummarize" data-job="' + j.id + '">Update summary</button></div>';
    else if (!j.speakersChecked && j.canName) extra += '<div class="btns"><button class="b" data-act="namespeakers" data-job="' + j.id + '">Name speakers</button></div><div class="snote">The transcript is read and people it proves are there get their names.</div>';
    return '<div class="spw">' + head + rows + extra + "</div>";
  }

  function redraw() {  // draw again, keeping where the lists are scrolled to
    const scroll = wrap.querySelector(".rows"), keep = scroll ? scroll.scrollTop : 0, lst = wrap.querySelector(".lst"), keepList = lst ? lst.scrollTop : 0;
    hov = null;
    wrap.innerHTML = renderStatus(spec);
    window.__fitQuote();
    const again = wrap.querySelector(".rows");
    if (again) again.scrollTop = keep;
    const l2 = wrap.querySelector(".lst");
    if (l2) l2.scrollTop = keepList;
    window.__fitList();
    lastJson = specKey(spec);  // what is on screen is what this spec draws: the next push of the same thing changes nothing
    report();
  }
  function toggleSpeakers(id) {
    if (spOpen.has(id)) { spOpen.delete(id); post({ op: "status_stopsound" }); } else spOpen.add(id);
    redraw();
  }

  // A line longer than two lines is cut with a "show more" under it (and "Show Less" once opened).
  window.__fitQuote = function (tries) {
    const q = wrap.querySelector(".lis .quote");
    if (!q) return;
    if (!q.offsetWidth) {  // not laid out yet (the panel is still opening): look again on the next frame
      if ((tries || 0) < 30) requestAnimationFrame(() => window.__fitQuote((tries || 0) + 1));
      return;
    }
    const lh = parseFloat(getComputedStyle(q).lineHeight) || 18;
    // How tall the whole line is, measured without the cut, in layout pixels (not the scaled ones of an animation in progress).
    const cut = q.classList.contains("clamp");
    q.classList.remove("clamp");
    const long = q.offsetHeight > lh * 2.5;
    if (cut) q.classList.add("clamp");
    const box = q.parentNode;  // the whole box is the button; the link only says what it does
    const had = box.querySelector(".qm");
    if (had) had.remove();
    if (!long) return;
    box.classList.add("sp", "long");
    box.classList.toggle("cut", !quoteMore);
    box.dataset.local = "quote";
    box.setAttribute("role", "button");
    box.setAttribute("aria-expanded", String(quoteMore));
    const m = document.createElement("span");
    m.className = "qm";
    m.textContent = quoteMore ? "Show Less" : "…Show More";
    box.appendChild(m);
    if (tries) window.dispatchEvent(new Event("resize"));  // found late: the places of the buttons are measured again
  };

  // When another sample becomes the current one (or the list is opened), the list scrolls just enough to show its row.
  let listSeen = "";
  window.__fitList = function () {
    const l = wrap.querySelector(".lst"), c = l && l.querySelector(".rl.cur");
    if (!c) { listSeen = ""; return; }
    if (l.dataset.key === listSeen) return;
    listSeen = l.dataset.key;
    if (c.offsetTop < l.scrollTop) l.scrollTop = c.offsetTop;
    else if (c.offsetTop + c.offsetHeight > l.scrollTop + l.clientHeight) l.scrollTop = c.offsetTop + c.offsetHeight - l.clientHeight;
  };

  // The sound's progress: a few times a second Python says how far the sample has got. Only the bars and the time move; the panel is not drawn again.
  window.__prog = function (elapsed, secs, label) {
    const w = wrap.querySelector(".wv"), o = openRow();
    if (!w || !secs || !o || o.r.label !== label) return;  // (another person's sample is playing: this person's player stays where it is)
    w.classList.add("live");
    o.r.open.at = elapsed;  // remembered, so a redraw (Show More, folding the list...) lands where the sound is and not where the last full update left it
    const f = Math.min(1, elapsed / secs), blue = w.querySelector(".bs.bl"), ph = w.querySelector(".ph");
    if (blue) blue.style.clipPath = "inset(0 " + ((1 - f) * 100).toFixed(2) + "% 0 0)";
    if (ph) ph.style.left = (f * 100).toFixed(2) + "%";
    const ab = wrap.querySelector(".lis .ab");
    if (ab) ab.textContent = aboutText(elapsed, secs, ab.dataset.rest);
  };

  // What a click on the waveform or the strip means: how far along the sample, or which sample is nearest in time.
  window.__argFor = function (row, e) {
    const a = row.dataset.arg || "";
    if (row.dataset.seek || row.dataset.map) {
      const box = row.getBoundingClientRect(), f = Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)), label = a.split("\t")[0];
      if (row.dataset.seek) return label + "\t" + f.toFixed(3);
      const o = openRow() && openRow().r.open;
      if (!o) return a;
      let best = 0;
      o.samples.forEach((s, i) => { if (Math.abs(s.start / o.total - f) < Math.abs(o.samples[best].start / o.total - f)) best = i; });
      return label + "\t" + best;
    }
    return a;
  };
  // Buttons that only change what is drawn (the order menu), or that need the menu closed once used.
  window.__local = function (row) {
    const key = row.dataset.job + "|" + row.dataset.arg;
    if (row.dataset.local === "quote") { quoteMore = !quoteMore; redraw(); return; }
    if (row.dataset.local === "menu") { orderMenu = orderMenu === key ? null : key; redraw(); return; }
    orderMenu = null;
    post({ op: "status_order", id: Number(row.dataset.job), arg: row.dataset.arg + "\t" + row.dataset.v });
    redraw();
  };

  // The person whose samples are open in the tab on show: {j, r, list, at}.
  function openRow() {
    if (!spec || spec.kind !== "status") return null;
    const id = openOf(spec.jobs), j = spec.jobs.find((x) => x.id === id);
    if (!j || j.state !== "done" || !spOpen.has(j.id)) return null;
    const list = (j.speakers || []).filter((r) => r.count > 0), at = list.findIndex((r) => r.open);
    return at < 0 ? null : { j, r: list[at], list, at };
  }
  // Keys, once a person is open (the panel gets the keyboard when one opens, see StatusPopup.take_keys).
  document.addEventListener("keydown", (e) => {
    const o = openRow();
    if (!o || e.metaKey || e.ctrlKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
    const send = (act, label) => post({ op: "status_" + act, id: o.j.id, arg: label || o.r.label });
    const other = (d) => o.list[o.at + d];
    if (e.key === "ArrowLeft") send("prev");
    else if (e.key === "ArrowRight") send("next");
    else if (e.key === " ") send("play");
    else if (e.key === "Enter") send("rename");
    else if (e.key === "Escape") { if (orderMenu) { orderMenu = null; redraw(); } else send("open"); }
    else if (e.key === "ArrowUp" && other(-1)) send("open", other(-1).label);
    else if (e.key === "ArrowDown" && other(1)) send("open", other(1).label);
    else return;
    e.preventDefault();
    e.stopPropagation();
  }, true);

  function openOf(jobs) {
    if (touched) return jobs.some((j) => j.id === openJob) ? openJob : null;
    if (jobs.length === 1) return jobs[0].id;
    const run = jobs.find((j) => j.state === "active");
    return run ? run.id : null;
  }

  const JOB_ACTS = ["pause", "resume", "cancel", "again"];  // these send the state the job was drawn in (app/bar_presenter.py checks it)

  function renderStatus(s) {
    const open = openOf(s.jobs);
    const tabs = s.jobs.slice().reverse().map((j) => {
      const t = tabInfo(j), isOpen = j.id === open;
      const buttons = t.btns.length ? '<div class="ib">' + t.btns.map((b) => '<i class="' + b.cls + '" data-act="' + b.act + '" data-job="' + j.id + '"' + (JOB_ACTS.includes(b.act) ? ' data-arg="' + esc(j.state) + '"' : "") + ' data-tip="' + esc(b.tip) + '" role="button" aria-label="' + esc(b.tip) + '">' + b.icon + "</i>").join("") + "</div>" : "";
      const head = '<div class="th" tabindex="0" role="button" aria-expanded="' + isOpen + '" data-tab="' + j.id + '" data-tip="' + esc(j.name) + '" data-sub="' + esc(j.when || "") + '"><span class="chev">' + (isOpen ? CHEV_O : CHEV_C) + '</span><span class="si">' + t.si + '</span><div class="tt"><b>' + esc(j.name) + '</b><small class="' + t.cls + '">' + esc(t.line) + "</small></div>" + buttons + "</div>";
      let body = "";
      if (isOpen) {
        if (j.state === "failed") body = '<div class="err">' + esc(j.error || "Processing failed.") + "</div>";
        else body = renderSteps(j) + (j.state === "paused" && j.note ? '<div class="snote">' + esc(j.note) + "</div>" : "") + (j.state === "done" ? renderSpeakers(j) : "");
      }
      return '<div class="tb2" data-job="' + j.id + '">' + head + (body ? '<div class="tbody">' + body + "</div>" : "") + "</div>";
    }).join("");
    const foot = s.canRecord ? '<div class="btns"><button class="b" data-act="record">Start a new recording</button></div>' : "";
    const max = s.maxH ? "max-height:" + Math.max(160, Math.floor(s.maxH)) + "px" : "";
    return '<div class="card status" style="' + max + '"><div class="hd"><span>' + (s.jobs.length > 1 ? s.jobs.length + " meetings" : "Processing") + '</span><button class="x" data-act="close" aria-label="Close status">' + CLOSE + "</button></div>" +
      '<div class="rows">' + tabs + '</div><div class="tfoot">' + foot + '<div class="note">Meetings are processed one at a time. You can record while they run.</div></div></div>';
  }

  function toggleTab(id) {
    const wasOpen = openOf(spec.jobs) === id;  // (before your choice starts to count)
    touched = true;
    openJob = wasOpen ? null : id;
    post({ op: "status_stopsound" });  // another tab on show: the sound of this one stops
    const scroll = wrap.querySelector(".rows"), keep = scroll ? scroll.scrollTop : 0;
    hov = null;
    wrap.innerHTML = renderStatus(spec);
    window.__fitQuote();
    const again = wrap.querySelector(".rows");
    if (again) { again.scrollTop = keep; const t = again.querySelector('.tb2[data-job="' + openJob + '"]'); if (t) t.scrollIntoView({ block: "nearest" }); }
    lastJson = "";
    report();
  }
