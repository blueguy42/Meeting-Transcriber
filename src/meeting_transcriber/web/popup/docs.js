  const TRASH = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>';
  const WARN = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/></svg>';
  const KIND = { pdf: "PDF", docx: "DOCX", pptx: "PPTX", xlsx: "XLSX", txt: "TXT", img: "IMG" };

  const EYE = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="2.8"/></svg>';

  const docIcon = (st) => st.k === "ok" ? CHECK_S : st.k === "run" ? '<span class="spin" style="width:11px;height:11px;border-width:2px"></span>' : st.k === "wait" ? "" : WARN;
  const rowOpen = (s, item) => '<div class="dr' + (s.tab === "shots" ? " s" : "") + (s.shown === item.id ? " shown" : "") + (s.tab === "shots" && s.reveal === item.id ? " new" : "") +
    '" data-act="docs_preview" data-id="' + esc(item.id) + '">';
  const bin = (act, item) => '<button class="tr" data-act="' + act + '" data-id="' + esc(item.id) + '" aria-label="Delete ' + esc(item.name) + '">' + TRASH + "</button>";

  function docRow(s, d) {
    const st = d.status;
    const bar = st.k === "run" ? '<div class="pb"><i style="width:' + Math.round((d.pct || 0) * 100) + '%"></i></div>' : "";
    return rowOpen(s, d) + '<div class="ft ' + esc(d.kind) + '">' + (KIND[d.kind] || "") + '<span class="eye">' + EYE + '</span></div><div class="dm"><div class="dn">' + esc(d.name) + '</div><div class="dd">' + esc(d.meta) + "</div>" + bar +
      '</div><div class="ds ' + (st.k === "run" || st.k === "wait" ? "" : st.k) + '">' + docIcon(st) + "<span>" + esc(st.text) + "</span></div>" + bin("docs_delete", d) + "</div>";
  }

  function shotRow(s, p) {
    return rowOpen(s, p) + '<div class="thumb"><div class="pic' + (p.src ? "" : " none") + '">' + (p.src ? '<img src="' + esc(p.src) + '" alt="">' : "") + '<span class="eye">' + EYE + '</span></div></div><div class="dm"><div class="dn">' + esc(p.name) +
      '</div><div class="dd">' + esc(p.meta) + (s.reveal === p.id ? " · just now" : "") + "</div></div>" + bin("docs_delete_shot", p) + "</div>";
  }

  // the numbers on the two tabs: the documents one is amber "read/all" while some are being read
  function tabCounts(s) {
    const ready = s.docs.filter((d) => d.status.k === "ok").length, busy = s.docs.some((d) => d.status.k === "run" || d.status.k === "wait");
    return { docs: { text: busy ? ready + "/" + s.docs.length : String(s.docs.length), busy }, shots: { text: String(s.shots.length), busy: false } };
  }

  function footer(s) {
    const key = (k) => k ? '<span class="k">' + esc(k) + "</span>" : "";
    if (s.tab !== "shots") return '<button class="b" data-act="docs_add">Add documents…' + key(s.addKey) + "</button>";
    if (s.paused) return '<div class="bb off">Paused: resume to take one</div>';
    return '<button class="b" data-act="docs_shot">Take screenshot' + key(s.shotKey) + "</button>";
  }

  function renderDocs(s) {
    const shots = s.tab === "shots", counts = tabCounts(s);
    const tab = (id, name) => '<button class="dtab' + (s.tab === id ? " on" : "") + '" data-act="docs_tab" data-id="' + id + '" role="tab" aria-selected="' + (s.tab === id) + '">' + name +
      '<i class="' + (counts[id].busy ? "busy" : "") + '" data-n="' + id + '">' + counts[id].text + "</i></button>";
    const empty = shots ? '<div class="empty"><b>No screenshots yet</b>Capture a slide or a chart: Claude looks at it when writing the summary.</div>'
      : '<div class="empty"><b>No documents yet</b>Add an agenda, slides or a report to give Claude more context for the summary.</div>';
    const items = shots ? s.shots : s.docs;
    const body = items.length ? items.map((i) => shots ? shotRow(s, i) : docRow(s, i)).join("") : empty;
    wrap.style.flexDirection = s.side === "right" ? "row-reverse" : "row";
    return '<div class="card docs" data-tab="' + s.tab + '" style="max-height:' + Math.max(160, Math.floor(s.maxH || 420)) + 'px"><div class="dh"><div class="dtabs" role="tablist">' + tab("docs", "Documents") + tab("shots", "Screenshots") +
      '</div><button class="x" data-act="docs_close" aria-label="Close the list">' + CLOSE + "</button></div>" +
      '<div class="rows">' + body + '</div><div class="dfoot">' + footer(s) + "</div></div>";
  }

  // The list is refreshed every second while files are being read. Redrawing it would replace the very button the pointer is
  // pressing (a click needs the same element on mouse-down and mouse-up), so rows are updated in place unless what is listed changed.
  function patchDocs(s) {
    const card = wrap.querySelector(".card.docs");
    if (!card || card.dataset.tab !== s.tab || !spec || spec.paused !== s.paused || spec.reveal !== s.reveal || spec.shotKey !== s.shotKey || spec.addKey !== s.addKey) return false;
    const items = s.tab === "shots" ? s.shots : s.docs, rows = [...card.querySelectorAll(".dr")];
    if (rows.length !== items.length || rows.some((r, i) => r.dataset.id !== items[i].id || (s.tab !== "shots" && items[i].status.k === "run" && !r.querySelector(".pb")))) return false;
    rows.forEach((r, i) => {
      r.classList.toggle("shown", s.shown === items[i].id);
      if (s.tab === "shots") return;
      const d = items[i], st = d.status;
      r.querySelector(".dd").textContent = d.meta;
      const ds = r.querySelector(".ds");
      ds.className = "ds " + (st.k === "run" || st.k === "wait" ? "" : st.k);
      const html = docIcon(st) + "<span>" + esc(st.text) + "</span>";
      if (ds.dataset.h !== html) { ds.innerHTML = html; ds.dataset.h = html; }
      const pbox = r.querySelector(".pb"), pb = r.querySelector(".pb i");
      if (st.k !== "run" && pbox) pbox.remove();  // finished: the progress bar goes
      else if (pb) pb.style.width = Math.round((d.pct || 0) * 100) + "%";
    });
    const counts = tabCounts(s);
    card.querySelectorAll(".dtab i").forEach((n) => { n.textContent = counts[n.dataset.n].text; n.className = counts[n.dataset.n].busy ? "busy" : ""; });
    card.style.maxHeight = Math.max(160, Math.floor(s.maxH || 420)) + "px";
    return true;
  }
