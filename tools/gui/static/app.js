(() => {
  "use strict";

  const VALID_TABS = new Set(["hol", "congestion", "mitm", "playground", "benchmarks"]);
  const initialTabParam = new URLSearchParams(window.location.search).get("tab");

  const state = {
    activeTab: VALID_TABS.has(initialTabParam) ? initialTabParam : "hol",
    theme: localStorage.getItem("quiclite-theme") || "dark",
    mitmMode: "unpinned_attack",
    pgMode: "sim",
    pgInspector: "packets",
    selectedPacketSeq: null,
    hol: null,
    congestion: null,
    mitm: null,
    playground: null,
    benchmarks: null,
  };

  const $ = (id) => document.getElementById(id);

  async function postJson(url, payload = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  }

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function escapeHtml(text) {
    return String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function formatBytes(bytes) {
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${bytes} B`;
  }

  // -------------------------------------------------------------------------
  // Theme & Navigation
  // -------------------------------------------------------------------------

  function applyTheme(theme) {
    state.theme = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", state.theme);
    localStorage.setItem("quiclite-theme", state.theme);
    const meta = $("theme-color-meta");
    if (meta) meta.setAttribute("content", state.theme === "dark" ? "#0d0d0f" : "#ffffff");
    $("theme-label").textContent = state.theme === "dark" ? "Light" : "Dark";
    if (state.hol) drawHolTimeline(state.hol);
    if (state.congestion) drawCongestionCharts(state.congestion);
    if (state.mitm) drawMitmSvg(state.mitm);
  }

  function switchTab(tabName) {
    if (!VALID_TABS.has(tabName)) return;
    state.activeTab = tabName;
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tabName);
    window.history.replaceState(null, "", url.pathname + url.search);
    document.querySelectorAll(".tab").forEach((btn) => {
      const on = btn.dataset.tab === tabName;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", String(on));
    });
    document.querySelectorAll(".view").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${tabName}`);
    });
    if (tabName === "hol" && state.hol) drawHolTimeline(state.hol);
    if (tabName === "congestion") {
      if (state.congestion && !state.congestion.running && state.congestion.samples.length === 0) {
        postJson("/api/congestion/start", { preset: $("cc-preset-select").value || "sawtooth" })
          .then(renderCongestion);
      } else if (state.congestion) {
        drawCongestionCharts(state.congestion);
      }
    }
    if (tabName === "mitm" && state.mitm) drawMitmSvg(state.mitm);
    if (tabName === "playground" && state.playground && !state.playground.running) {
      postJson("/api/playground/start", { mode: state.pgMode }).then(renderPlayground);
    }
    if (tabName === "benchmarks") {
      fetch("/api/benchmarks/overview").then((r) => r.json()).then(renderBenchmarks);
    }
  }

  // -------------------------------------------------------------------------
  // Tab 1: HoL Blocking
  // -------------------------------------------------------------------------

  function renderHol(hol) {
    if (!hol) return;
    state.hol = hol;

    // Populate dropdowns once or when stream count changes
    const targetSel = $("hol-target-select");
    if (targetSel.options.length !== hol.streams) {
      targetSel.innerHTML = "";
      for (let i = 0; i < hol.streams; i++) {
        const opt = document.createElement("option");
        opt.value = String(i);
        opt.textContent = `s${i} (stream ${i * 4})`;
        targetSel.appendChild(opt);
      }
    }
    targetSel.value = String(hol.drop_stream);
    $("hol-drop-label").textContent = String(hol.drop_stream);

    const presetSel = $("hol-preset-select");
    if (presetSel.options.length === 0 && hol.presets) {
      Object.entries(hol.presets).forEach(([key, label]) => {
        const opt = document.createElement("option");
        opt.value = key;
        opt.textContent = label;
        presetSel.appendChild(opt);
      });
    }
    presetSel.value = hol.preset;

    $("hol-toggle-label").textContent = !hol.running
      ? "Start"
      : hol.paused
        ? "Resume"
        : "Pause";
    $("hol-clock").textContent = `${hol.elapsed.toFixed(1)} s / ${hol.duration} s`;
    $("hol-tcp-badge").textContent = hol.tcp_mode_badge;
    $("hol-quic-badge").textContent = hol.quic_mode_badge;

    // KPIs
    const tcpSum = hol.tcp.delivered.reduce((a, b) => a + b, 0);
    const quicSum = hol.quic.delivered.reduce((a, b) => a + b, 0);
    $("kpi-tcp-stalled").textContent = `${hol.tcp.stalled_count} / ${hol.streams}`;
    $("kpi-tcp-delivered").textContent = `${tcpSum} messages delivered`;
    $("kpi-quic-stalled").textContent = `${hol.quic.stalled_count} / ${hol.streams}`;
    $("kpi-quic-delivered").textContent = `${quicSum} messages delivered`;
    $("kpi-tcp-lat").textContent = `${hol.tcp.p50_ms.toFixed(0)} / ${hol.tcp.p99_ms.toFixed(0)} ms`;
    $("kpi-quic-lat").textContent = `${hol.quic.p50_ms.toFixed(0)} / ${hol.quic.p99_ms.toFixed(0)} ms`;
    $("kpi-quic-drop").textContent =
      hol.last_dropped_pn !== null
        ? `Last drop: pn ${hol.last_dropped_pn} (s${hol.drop_stream})`
        : hol.drop_count > 0
          ? `Drop armed on stream s${hol.drop_stream}`
          : "Press D to inject drop";

    renderStreamBars($("hol-tcp-bars"), hol.tcp, hol.expected, hol.drop_stream, "tcp");
    renderStreamBars($("hol-quic-bars"), hol.quic, hol.expected, hol.drop_stream, "quic");

    const evEl = $("hol-events");
    evEl.innerHTML = (hol.events || [])
      .slice(-4)
      .reverse()
      .map(
        (e) =>
          `<div class="event-line ${escapeHtml(e.kind)}">[${e.t.toFixed(2)}s] ${escapeHtml(e.text)}</div>`
      )
      .join("");

    if (state.activeTab === "hol") {
      drawHolTimeline(hol);
    }
  }

  function renderStreamBars(container, side, expected, targetStream, kind) {
    const n = side.delivered.length;
    if (container.children.length !== n) {
      container.innerHTML = "";
      for (let i = 0; i < n; i++) {
        const row = document.createElement("div");
        row.className = "stream-row";
        row.innerHTML =
          `<span class="stream-id mono">s${i}</span>` +
          `<div class="track"><div class="fill fill-${kind}"></div></div>` +
          `<span class="stream-count mono">0/${expected}</span>` +
          `<span class="stream-state">active</span>`;
        container.appendChild(row);
      }
    }
    for (let i = 0; i < n; i++) {
      const row = container.children[i];
      const delivered = side.delivered[i];
      const stalled = Boolean(side.stalled[i]);
      const pct = Math.min(100, (delivered / Math.max(1, expected)) * 100);
      row.classList.toggle("stalled", stalled);
      row.classList.toggle("target", i === targetStream);
      row.querySelector(".fill").style.width = `${pct.toFixed(1)}%`;
      row.querySelector(".stream-count").textContent = `${delivered}/${expected}`;
      row.querySelector(".stream-state").textContent = stalled
        ? "STALLED"
        : i === targetStream
          ? "target"
          : "flowing";
    }
  }

  function setupCanvas(canvas, cssHeight) {
    const dpr = Math.max(1, window.devicePixelRatio || 1);
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(320, Math.floor(rect.width));
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(cssHeight * dpr);
    canvas.style.height = `${cssHeight}px`;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width, height: cssHeight };
  }

  function drawHolTimeline(hol) {
    const canvas = $("hol-timeline-canvas");
    if (!canvas || canvas.getBoundingClientRect().width === 0) return;
    const { ctx, width, height } = setupCanvas(canvas, 220);

    const padL = 56;
    const padR = 14;
    const padT = 26;
    const padB = 22;
    const plotW = width - padL - padR;
    const midY = padT + (height - padT - padB) / 2;
    const bandH = (height - padT - padB - 18) / 2;

    const gridCol = cssVar("--grid-line");
    const inkMuted = cssVar("--ink-muted");
    const tcpCol = cssVar("--tcp");
    const quicCol = cssVar("--quic");
    const lossCol = cssVar("--danger");

    ctx.clearRect(0, 0, width, height);

    const tEnd = Math.max(12, hol.elapsed);
    const tStart = Math.max(0, tEnd - 12);
    const xOf = (t) => padL + ((t - tStart) / 12) * plotW;

    // Vertical time grid
    ctx.strokeStyle = gridCol;
    ctx.lineWidth = 1;
    ctx.fillStyle = inkMuted;
    ctx.font = "11px JetBrains Mono, ui-monospace, monospace";
    for (let s = Math.ceil(tStart); s <= Math.floor(tEnd); s += 2) {
      const x = xOf(s);
      ctx.beginPath();
      ctx.moveTo(x, padT);
      ctx.lineTo(x, height - padB);
      ctx.stroke();
      ctx.fillText(`${s}s`, x - 8, height - 6);
    }

    // Band labels & separator
    ctx.fillStyle = tcpCol;
    ctx.fillText("TCP", 10, padT + bandH / 2 + 4);
    ctx.fillStyle = quicCol;
    ctx.fillText("QUIC", 10, midY + 9 + bandH / 2 + 4);

    ctx.strokeStyle = cssVar("--rule");
    ctx.beginPath();
    ctx.moveTo(padL, midY);
    ctx.lineTo(width - padR, midY);
    ctx.stroke();

    const streams = Math.max(1, hol.streams);
    const drawBand = (points, yTop, color) => {
      ctx.fillStyle = color;
      const laneStep = bandH / streams;
      for (const pt of points) {
        if (pt.t < tStart || pt.t > tEnd) continue;
        const x = xOf(pt.t);
        const y = yTop + pt.s * laneStep + laneStep * 0.5;
        ctx.fillRect(x - 1.5, y - 2, 3.5, 4);
      }
    };

    drawBand(hol.tcp.timeline || [], padT, tcpCol);
    drawBand(hol.quic.timeline || [], midY + 9, quicCol);

    // Drop markers
    ctx.strokeStyle = lossCol;
    ctx.lineWidth = 1.8;
    for (const drop of hol.drops || []) {
      if (drop.t < tStart || drop.t > tEnd) continue;
      const x = xOf(drop.t);
      ctx.beginPath();
      ctx.moveTo(x, padT);
      ctx.lineTo(x, height - padB);
      ctx.stroke();
      ctx.fillStyle = lossCol;
      ctx.fillText(`drop s${drop.stream}`, Math.min(Math.max(x - 18, padL), width - 72), 14);
    }
  }

  // -------------------------------------------------------------------------
  // Tab 2: Congestion Control
  // -------------------------------------------------------------------------

  function renderCongestion(cc) {
    if (!cc) return;
    state.congestion = cc;

    const presetSel = $("cc-preset-select");
    if (presetSel.options.length === 0 && cc.presets) {
      Object.entries(cc.presets).forEach(([k, label]) => {
        const opt = document.createElement("option");
        opt.value = k;
        opt.textContent = label;
        presetSel.appendChild(opt);
      });
    }
    presetSel.value = cc.preset;
    $("cc-speed-select").value = String(cc.speed);

    $("cc-toggle-label").textContent = !cc.running
      ? "Start transfer"
      : cc.paused
        ? "Resume"
        : "Pause";
    $("cc-clock").textContent = `t = ${cc.t.toFixed(2)} s`;

    $("kpi-cc-cwnd").textContent = formatBytes(cc.cwnd);
    $("kpi-cc-inflight").textContent = `${formatBytes(cc.in_flight)} in flight`;
    $("kpi-cc-ssthresh").textContent = cc.ssthresh === null ? "∞" : formatBytes(cc.ssthresh);
    $("kpi-cc-rtt").textContent = `${cc.rtt_ms.toFixed(1)} ms`;
    $("kpi-cc-blackhole").textContent = cc.blackhole_active
      ? "BLACKHOLE ACTIVE (PTO)"
      : `Queue drops: ${cc.queue_drops}`;
    $("kpi-cc-goodput").textContent = `${cc.goodput_mbps.toFixed(2)} Mbit/s`;
    $("kpi-cc-losses").textContent = `${cc.lost_packets} lost / ${cc.sent_packets} sent`;

    $("cc-log").innerHTML = (cc.log || [])
      .slice()
      .reverse()
      .map(
        (row) =>
          `<div class="event-line ${escapeHtml(row.kind)}">[${row.t.toFixed(2)}s] ${escapeHtml(row.text)}</div>`
      )
      .join("");

    if (state.activeTab === "congestion") {
      drawCongestionCharts(cc);
    }
  }

  function drawCongestionCharts(cc) {
    const samples = cc.samples || [];
    const cwndCanvas = $("cc-cwnd-canvas");
    const rttCanvas = $("cc-rtt-canvas");
    if (!cwndCanvas || cwndCanvas.getBoundingClientRect().width === 0) return;

    const gridCol = cssVar("--grid-line");
    const inkMuted = cssVar("--ink-muted");
    const quicCol = cssVar("--quic");
    const quicFill = cssVar("--quic-fill");
    const tcpCol = cssVar("--tcp");
    const lossCol = cssVar("--danger");

    // 1. cwnd / ssthresh / in-flight
    {
      const { ctx, width, height } = setupCanvas(cwndCanvas, 270);
      const padL = 62;
      const padR = 16;
      const padT = 16;
      const padB = 24;
      const plotW = width - padL - padR;
      const plotH = height - padT - padB;
      ctx.clearRect(0, 0, width, height);

      if (samples.length < 2) {
        ctx.fillStyle = inkMuted;
        ctx.font = "13px Space Grotesk, system-ui, sans-serif";
        ctx.fillText("Start the transfer to stream real NewReno qlog telemetry.", padL, padT + 40);
      } else {
        const tMin = samples[0].t;
        const tMax = Math.max(tMin + 0.5, samples[samples.length - 1].t);
        let yMax = 16000;
        for (const s of samples) {
          yMax = Math.max(yMax, s.cwnd, s.in_flight, s.ssthresh && s.ssthresh < 500000 ? s.ssthresh : 0);
        }
        yMax *= 1.15;

        const xOf = (t) => padL + ((t - tMin) / (tMax - tMin)) * plotW;
        const yOf = (v) => padT + plotH - (v / yMax) * plotH;

        ctx.strokeStyle = gridCol;
        ctx.fillStyle = inkMuted;
        ctx.font = "11px JetBrains Mono, ui-monospace, monospace";
        for (let i = 0; i <= 4; i++) {
          const val = (yMax / 4) * i;
          const y = yOf(val);
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(width - padR, y);
          ctx.stroke();
          ctx.fillText(`${(val / 1024).toFixed(0)} KB`, 6, y + 4);
        }

        // bytes_in_flight filled area
        ctx.beginPath();
        ctx.moveTo(xOf(samples[0].t), yOf(0));
        for (const s of samples) ctx.lineTo(xOf(s.t), yOf(s.in_flight));
        ctx.lineTo(xOf(samples[samples.length - 1].t), yOf(0));
        ctx.closePath();
        ctx.fillStyle = quicFill;
        ctx.fill();

        // ssthresh dashed line
        ctx.save();
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = tcpCol;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        let started = false;
        for (const s of samples) {
          if (s.ssthresh !== null && s.ssthresh <= yMax) {
            const x = xOf(s.t);
            const y = yOf(s.ssthresh);
            if (!started) {
              ctx.moveTo(x, y);
              started = true;
            } else {
              ctx.lineTo(x, y);
            }
          }
        }
        ctx.stroke();
        ctx.restore();

        // cwnd solid line
        ctx.strokeStyle = quicCol;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        samples.forEach((s, idx) => {
          const x = xOf(s.t);
          const y = yOf(s.cwnd);
          if (idx === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();

        // Loss event ticks
        ctx.strokeStyle = lossCol;
        ctx.lineWidth = 1.5;
        for (const ev of cc.loss_events || []) {
          if (ev.t < tMin || ev.t > tMax) continue;
          const x = xOf(ev.t);
          ctx.beginPath();
          ctx.moveTo(x, padT + plotH - 18);
          ctx.lineTo(x, padT + plotH);
          ctx.stroke();
        }

        ctx.fillStyle = inkMuted;
        ctx.fillText(`${tMin.toFixed(1)}s`, padL, height - 6);
        ctx.fillText(`${tMax.toFixed(1)}s`, width - padR - 36, height - 6);
      }
    }

    // 2. Smoothed RTT
    {
      const { ctx, width, height } = setupCanvas(rttCanvas, 150);
      const padL = 52;
      const padR = 14;
      const padT = 12;
      const padB = 20;
      const plotW = width - padL - padR;
      const plotH = height - padT - padB;
      ctx.clearRect(0, 0, width, height);
      if (samples.length < 2) return;

      const tMin = samples[0].t;
      const tMax = Math.max(tMin + 0.5, samples[samples.length - 1].t);
      const maxRtt = Math.max(60, ...samples.map((s) => s.rtt_ms)) * 1.15;
      const xOf = (t) => padL + ((t - tMin) / (tMax - tMin)) * plotW;
      const yOf = (v) => padT + plotH - (v / maxRtt) * plotH;

      ctx.strokeStyle = gridCol;
      ctx.fillStyle = inkMuted;
      ctx.font = "11px JetBrains Mono, ui-monospace, monospace";
      for (let i = 0; i <= 3; i++) {
        const val = (maxRtt / 3) * i;
        const y = yOf(val);
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(width - padR, y);
        ctx.stroke();
        ctx.fillText(`${val.toFixed(0)}ms`, 6, y + 4);
      }

      ctx.strokeStyle = tcpCol;
      ctx.lineWidth = 2;
      ctx.beginPath();
      samples.forEach((s, idx) => {
        const x = xOf(s.t);
        const y = yOf(s.rtt_ms);
        if (idx === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
    }
  }

  // -------------------------------------------------------------------------
  // Tab 3: MITM Security
  // -------------------------------------------------------------------------

  function renderMitm(mitm) {
    if (!mitm) return;
    state.mitm = mitm;
    state.mitmMode = mitm.mode;

    document.querySelectorAll("[data-mitm-mode]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mitmMode === mitm.mode);
    });

    const banner = $("mitm-verdict");
    banner.className = `verdict-banner ${mitm.verdict}`;
    $("mitm-headline").textContent = mitm.headline;
    $("mitm-summary").textContent = mitm.summary;
    $("mitm-pill").textContent =
      mitm.verdict === "compromised"
        ? "COMPROMISED"
        : mitm.verdict === "blocked"
          ? "MITM BLOCKED"
          : "VERIFIED";
    $("mitm-elapsed").textContent = `${mitm.elapsed_ms} ms`;

    const k = mitm.keys || {};
    const rows = [
      ["ClientHello pubkey", k.client_hello_pub],
      ["Proxy pubkey", k.proxy_hello_pub],
      ["Client send key", k.client_send_key],
      ["Server recv key", k.server_recv_key],
      ["Proxy / pin state", k.proxy_server_key],
      ["Attacker plaintext", mitm.attacker_saw],
      ["Server received", mitm.server_got],
      ["Client received / error", mitm.client_got],
    ];
    $("mitm-keys").innerHTML = rows
      .map(([dt, dd]) => `<dt>${escapeHtml(dt)}</dt><dd>${escapeHtml(dd ?? "—")}</dd>`)
      .join("");
    $("mitm-transcript").textContent = (mitm.transcript || []).join("\n");

    drawMitmSvg(mitm);
  }

  function drawMitmSvg(mitm) {
    const svg = $("mitm-svg");
    if (!svg) return;
    const showProxy = mitm.mode !== "pinned_direct";
    const xs = { client: 185, proxy: 495, server: 795 };
    const ink = cssVar("--ink-primary");
    const muted = cssVar("--ink-muted");
    const border = cssVar("--rule-strong");
    const surface = cssVar("--bg-surface");
    const quic = cssVar("--quic");
    const tcp = cssVar("--tcp");
    const danger = cssVar("--danger");
    const ok = cssVar("--ok");

    const colorFor = (status) => {
      if (status === "danger") return danger;
      if (status === "blocked") return ok;
      if (status === "intercepted") return tcp;
      return quic;
    };

    const nodes = [
      { id: "client", label: "Real client", sub: mitm.mode.startsWith("pinned") ? "Ed25519 pinned" : "Unpinned X25519", col: quic },
      { id: "proxy", label: "MITM proxy", sub: showProxy ? "Terminates 2 sessions" : "(absent)", col: showProxy ? danger : muted, dim: !showProxy },
      { id: "server", label: "Real server", sub: mitm.mode.startsWith("pinned") ? "Ed25519 signing" : "Bare X25519", col: ok },
    ];

    const steps = mitm.steps || [];
    const height = Math.max(290, 96 + steps.length * 42);
    svg.setAttribute("viewBox", `0 0 920 ${height}`);

    let html = `
      <defs>
        <marker id="arr-quic" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 1 L10 5 L0 9 z" fill="${quic}" />
        </marker>
        <marker id="arr-danger" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 1 L10 5 L0 9 z" fill="${danger}" />
        </marker>
        <marker id="arr-tcp" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 1 L10 5 L0 9 z" fill="${tcp}" />
        </marker>
        <marker id="arr-ok" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 1 L10 5 L0 9 z" fill="${ok}" />
        </marker>
      </defs>
    `;

    // Lifelines & node boxes
    for (const node of nodes) {
      const x = xs[node.id];
      const opacity = node.dim ? 0.3 : 1;
      html += `<g opacity="${opacity}">`;
      html += `<line x1="${x}" y1="64" x2="${x}" y2="${height - 16}" stroke="${border}" stroke-dasharray="4 4" />`;
      html += `<rect x="${x - 88}" y="14" width="176" height="48" rx="4" fill="${surface}" stroke="${node.col}" stroke-width="1.6" />`;
      html += `<text x="${x}" y="35" text-anchor="middle" fill="${ink}" font-size="13.5" font-weight="600">${escapeHtml(node.label)}</text>`;
      html += `<text x="${x}" y="52" text-anchor="middle" fill="${muted}" font-size="11.5">${escapeHtml(node.sub)}</text>`;
      html += `</g>`;
    }

    // Arrows
    steps.forEach((step, idx) => {
      const y = 96 + idx * 42;
      const x1 = xs[step.from];
      const x2 = xs[step.to];
      const col = colorFor(step.status);
      const marker =
        step.status === "danger"
          ? "arr-danger"
          : step.status === "blocked"
            ? "arr-ok"
            : step.status === "intercepted"
              ? "arr-tcp"
              : "arr-quic";

      if (x1 === x2) {
        const pillW = 332;
        const pillX = Math.max(16, x1 - pillW / 2);
        html += `<rect x="${pillX}" y="${y - 15}" width="${pillW}" height="30" rx="4" fill="${surface}" stroke="${col}" stroke-width="1.5" />`;
        html += `<text x="${pillX + pillW / 2}" y="${y + 4}" text-anchor="middle" fill="${col}" font-size="11.5" font-weight="600">${step.n}. ${escapeHtml(step.label)}</text>`;
      } else {
        const dir = x2 > x1 ? 1 : -1;
        html += `<line x1="${x1 + dir * 6}" y1="${y}" x2="${x2 - dir * 10}" y2="${y}" stroke="${col}" stroke-width="2" marker-end="url(#${marker})" />`;
        const mid = (x1 + x2) / 2;
        html += `<text x="${mid}" y="${y - 7}" text-anchor="middle" fill="${ink}" font-size="12" font-weight="600">${step.n}. ${escapeHtml(step.label)}</text>`;
        html += `<text x="${mid}" y="${y + 14}" text-anchor="middle" fill="${muted}" font-size="11" font-family="JetBrains Mono, ui-monospace, monospace">${escapeHtml(step.detail)}</text>`;
      }
    });

    svg.innerHTML = html;
  }

  // -------------------------------------------------------------------------
  // Tab 4: Interactive Playground
  // -------------------------------------------------------------------------

  function renderPlayground(pg) {
    if (!pg) return;
    state.playground = pg;
    state.pgMode = pg.mode;

    document.querySelectorAll("[data-pg-mode]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.pgMode === pg.mode);
    });

    $("pg-cid").textContent = pg.cid;
    $("pg-cwnd").textContent = formatBytes(pg.cwnd);
    $("pg-rtt").textContent = `${pg.rtt_ms.toFixed(1)} ms`;
    $("pg-mode-badge").textContent = pg.running
      ? pg.mode === "udp"
        ? "Real UDP 127.0.0.1"
        : "tools.sim active"
      : "Idle";
    $("pg-start-label").textContent = pg.running ? "Restart session" : "Start session";
    $("pg-stop-btn").classList.toggle("hidden", !pg.running);
    $("pg-drop-btn").classList.toggle("btn-danger", !pg.drop_armed);

    // Messages
    const msgEl = $("pg-messages");
    if (!pg.messages || pg.messages.length === 0) {
      msgEl.innerHTML = '<span class="muted">No stream data delivered yet. Send a message above.</span>';
    } else {
      msgEl.innerHTML = pg.messages
        .slice()
        .reverse()
        .map(
          (m) =>
            `<div>[${m.t.toFixed(2)}s] <strong>s${m.stream}</strong> (${m.bytes} B): ${escapeHtml(m.text)}</div>`
        )
        .join("");
    }

    // Wire packets
    const pkts = pg.packets || [];
    $("pg-pkt-count").textContent = `${pkts.length} packets`;
    const tbody = $("pg-packets-body");
    tbody.innerHTML = pkts
      .slice()
      .reverse()
      .map((p) => {
        const cls = [
          p.dropped ? "dropped" : "",
          state.selectedPacketSeq === p.seq ? "selected" : "",
        ]
          .filter(Boolean)
          .join(" ");
        const frames = p.dropped ? "DROPPED" : (p.frames || []).join(", ");
        return `<tr class="${cls}" data-seq="${p.seq}" tabindex="0">
          <td>${p.seq}</td>
          <td>${p.t.toFixed(2)}s</td>
          <td>${escapeHtml(p.dir)}</td>
          <td>${escapeHtml(p.flags)}</td>
          <td>${p.pn}</td>
          <td>${p.size} B</td>
          <td>${escapeHtml(frames)}</td>
        </tr>`;
      })
      .join("");

    if (state.selectedPacketSeq !== null) {
      const found = pkts.find((p) => p.seq === state.selectedPacketSeq);
      if (found) showPacketHex(found);
    }

    // qlog feed
    $("pg-qlog-body").innerHTML = (pg.qlog || [])
      .slice()
      .reverse()
      .map(
        (q) =>
          `<div>[${q.t.toFixed(3)}s] <strong>${escapeHtml(q.side)}</strong> ${escapeHtml(q.name)} ${escapeHtml(JSON.stringify(q.data))}</div>`
      )
      .join("");
  }

  function showPacketHex(pkt) {
    $("pg-hex-detail").innerHTML =
      `<div><strong>Packet #${pkt.seq}</strong> (${pkt.dir}, ${pkt.flags}, cid=${escapeHtml(pkt.cid)}, pn=${pkt.pn}, ${pkt.size} B${pkt.dropped ? ", DROPPED" : ""})</div>` +
      `<div>Header bytes: ${escapeHtml(pkt.hex)}</div>`;
  }

  // -------------------------------------------------------------------------
  // Tab 5: Benchmarks
  // -------------------------------------------------------------------------

  function renderBenchmarks(bm) {
    if (!bm) return;
    state.benchmarks = bm;

    const realOpt = $("bench-mode-select")?.querySelector('option[value="real"]');
    if (realOpt && bm.real_backend) {
      if (bm.real_backend === "windivert") {
        realOpt.textContent = "Real WinDivert (Admin)";
      } else if (bm.real_backend === "netem") {
        realOpt.textContent = "Real netem (root)";
      }
    }

    const job = bm.job;
    const badge = $("bench-job-badge");
    const stopBtn = $("bench-stop-btn");
    if (!job) {
      badge.className = "meta-tag";
      badge.textContent = "Idle";
      stopBtn.classList.add("hidden");
    } else {
      badge.textContent = `${job.status} (${job.elapsed_s} s)`;
      badge.className = "meta-tag";
      stopBtn.classList.toggle("hidden", job.status !== "running");
      $("bench-job-cmd").textContent = job.cmd;
      const logEl = $("bench-logs");
      logEl.textContent = (job.logs || []).join("\n") || "Waiting for output…";
      logEl.scrollTop = logEl.scrollHeight;
    }

    // Plots gallery
    const plotsEl = $("bench-plots");
    if (!bm.plots || bm.plots.length === 0) {
      plotsEl.innerHTML =
        '<p class="muted">No PNG plots found yet under bench/results/ or /tmp/quiclite-bench-sim/. Run H1 in Simulator mode to generate them.</p>';
    } else {
      plotsEl.innerHTML = bm.plots
        .map((p) => {
          const url = `/api/benchmarks/artifact?path=${encodeURIComponent(p.path)}&v=${p.mtime}`;
          return `<button type="button" class="plot-card" data-plot-url="${escapeHtml(url)}" data-plot-title="${escapeHtml(p.group + " / " + p.name)}">
            <img src="${escapeHtml(url)}" alt="${escapeHtml(p.name)}" width="480" height="320" loading="lazy" />
            <div class="plot-meta mono">
              <span>${escapeHtml(p.name)}</span>
              <span>${escapeHtml(p.group)} · ${p.size_kb} KB</span>
            </div>
          </button>`;
        })
        .join("");
    }

    // Scenarios
    $("bench-scenarios").innerHTML = (bm.scenarios || [])
      .map(
        (s) => `<div class="scenario-item">
          <h3>${escapeHtml(s.id)} — ${(s.transports || []).join(" vs ")}</h3>
          <p>${escapeHtml(s.description)}</p>
        </div>`
      )
      .join("");

    // Summaries
    const sumEl = $("bench-summaries");
    if (!bm.summaries || bm.summaries.length === 0) {
      sumEl.innerHTML = '<p class="muted">No meta.json or summary.json files found yet.</p>';
    } else {
      sumEl.innerHTML = bm.summaries
        .map(
          (s) => `<div class="summary-item">
            <div><strong>${escapeHtml(String(s.scenario))}</strong> (${escapeHtml(s.name)})</div>
            <pre>${escapeHtml(JSON.stringify(s.data, null, 2))}</pre>
          </div>`
        )
        .join("");
    }
  }

  // -------------------------------------------------------------------------
  // Wire UI Events & Keyboard Shortcuts
  // -------------------------------------------------------------------------

  function bindEvents() {
    document.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    $("theme-toggle").addEventListener("click", () => {
      applyTheme(state.theme === "dark" ? "light" : "dark");
    });

    // HoL controls
    $("hol-drop-btn").addEventListener("click", () => {
      const stream = Number($("hol-target-select").value || 0);
      postJson("/api/hol/drop", { stream }).then((r) => r.hol && renderHol(r.hol));
    });
    $("hol-toggle-btn").addEventListener("click", () => {
      if (!state.hol || !state.hol.running) {
        postJson("/api/hol/start", { preset: $("hol-preset-select").value }).then(renderHol);
      } else if (state.hol.paused) {
        postJson("/api/hol/resume").then(renderHol);
      } else {
        postJson("/api/hol/pause").then(renderHol);
      }
    });
    $("hol-reset-btn").addEventListener("click", () => {
      postJson("/api/hol/start", { preset: $("hol-preset-select").value }).then(renderHol);
    });
    $("hol-target-select").addEventListener("change", (e) => {
      postJson("/api/hol/config", { drop_stream: Number(e.target.value) }).then(renderHol);
    });
    $("hol-preset-select").addEventListener("change", (e) => {
      postJson("/api/hol/config", { preset: e.target.value, restart: true }).then(renderHol);
    });

    // Congestion controls
    $("cc-toggle-btn").addEventListener("click", () => {
      if (!state.congestion || !state.congestion.running) {
        postJson("/api/congestion/start", { preset: $("cc-preset-select").value }).then(renderCongestion);
      } else if (state.congestion.paused) {
        postJson("/api/congestion/resume").then(renderCongestion);
      } else {
        postJson("/api/congestion/pause").then(renderCongestion);
      }
    });
    $("cc-reset-btn").addEventListener("click", () => {
      postJson("/api/congestion/start", { preset: $("cc-preset-select").value }).then(renderCongestion);
    });
    $("cc-drop1-btn").addEventListener("click", () => {
      postJson("/api/congestion/drop", { count: 1 }).then((r) => renderCongestion(r.congestion));
    });
    $("cc-drop3-btn").addEventListener("click", () => {
      postJson("/api/congestion/drop", { count: 3 }).then((r) => renderCongestion(r.congestion));
    });
    $("cc-blackhole-btn").addEventListener("click", () => {
      postJson("/api/congestion/blackhole", { seconds: 1.2 }).then((r) =>
        renderCongestion(r.congestion)
      );
    });
    $("cc-preset-select").addEventListener("change", (e) => {
      postJson("/api/congestion/start", { preset: e.target.value }).then(renderCongestion);
    });
    $("cc-speed-select").addEventListener("change", (e) => {
      postJson("/api/congestion/speed", { speed: Number(e.target.value) }).then(renderCongestion);
    });

    // MITM controls
    const runMitmUi = () =>
      postJson("/api/mitm/run", {
        mode: state.mitmMode,
        seed: Number($("mitm-seed-input").value || 42),
        marker: $("mitm-marker-input").value,
      }).then(renderMitm);

    document.querySelectorAll("[data-mitm-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.mitmMode = btn.dataset.mitmMode;
        runMitmUi();
      });
    });
    $("mitm-run-btn").addEventListener("click", runMitmUi);

    // Playground controls
    document.querySelectorAll("[data-pg-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.pgMode = btn.dataset.pgMode;
        postJson("/api/playground/start", { mode: state.pgMode }).then(renderPlayground);
      });
    });
    $("pg-start-btn").addEventListener("click", () => {
      postJson("/api/playground/start", { mode: state.pgMode }).then(renderPlayground);
    });
    $("pg-stop-btn").addEventListener("click", () => {
      postJson("/api/playground/stop").then(renderPlayground);
    });
    $("pg-drop-btn").addEventListener("click", () => {
      postJson("/api/playground/drop").then((r) => renderPlayground(r.playground));
    });
    $("pg-send-btn").addEventListener("click", () => {
      const stream = Number($("pg-stream-select").value || 0);
      const text = $("pg-text-input").value.trim() || `Hello on stream ${stream}`;
      postJson("/api/playground/send", { stream, text }).then((r) => renderPlayground(r.playground));
    });
    document.querySelectorAll("[data-pg-kb]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const stream = Number($("pg-stream-select").value || 0);
        const kb = Number(btn.dataset.pgKb);
        postJson("/api/playground/send", { stream, repeat_kb: kb }).then((r) =>
          renderPlayground(r.playground)
        );
      });
    });
    $("pg-send-multi-btn").addEventListener("click", async () => {
      for (const sid of [0, 4, 8, 12]) {
        await postJson("/api/playground/send", {
          stream: sid,
          text: `Parallel burst on stream ${sid}`,
        });
      }
    });

    const sliderMap = [
      ["pg-rtt-slider", "pg-rtt-val", "rtt_ms", "ms"],
      ["pg-loss-slider", "pg-loss-val", "loss_pct", "%"],
      ["pg-jitter-slider", "pg-jitter-val", "jitter_ms", "ms"],
      ["pg-reorder-slider", "pg-reorder-val", "reorder_pct", "%"],
      ["pg-rate-slider", "pg-rate-val", "rate_mbit", "Mbit/s"],
    ];
    sliderMap.forEach(([sliderId, valId, key, unit]) => {
      const el = $(sliderId);
      el.addEventListener("input", () => {
        $(valId).textContent = `${el.value} ${unit}`;
      });
      el.addEventListener("change", () => {
        postJson("/api/playground/config", { [key]: Number(el.value) }).then(renderPlayground);
      });
    });

    document.querySelectorAll("[data-pg-inspector]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.pgInspector = btn.dataset.pgInspector;
        document.querySelectorAll("[data-pg-inspector]").forEach((b) =>
          b.classList.toggle("active", b.dataset.pgInspector === state.pgInspector)
        );
        $("pg-packets-view").classList.toggle("hidden", state.pgInspector !== "packets");
        $("pg-qlog-view").classList.toggle("hidden", state.pgInspector !== "qlog");
      });
    });

    const selectPacketRow = (target) => {
      const tr = target.closest("tr[data-seq]");
      if (!tr || !state.playground) return;
      state.selectedPacketSeq = Number(tr.dataset.seq);
      const pkt = (state.playground.packets || []).find((p) => p.seq === state.selectedPacketSeq);
      if (pkt) showPacketHex(pkt);
      renderPlayground(state.playground);
    };
    $("pg-packets-body").addEventListener("click", (e) => selectPacketRow(e.target));
    $("pg-packets-body").addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        selectPacketRow(e.target);
      }
    });

    // Benchmark controls
    $("bench-run-btn").addEventListener("click", () => {
      const runsVal = $("bench-runs-input").value.trim();
      postJson("/api/benchmarks/run", {
        scenario: $("bench-scenario-select").value,
        sim: $("bench-mode-select").value === "sim",
        runs: runsVal ? Number(runsVal) : null,
        auto_plot: true,
      }).then((r) => r.benchmarks && renderBenchmarks(r.benchmarks));
    });
    $("bench-plot-btn").addEventListener("click", () => {
      postJson("/api/benchmarks/plot", {
        sim: $("bench-mode-select").value === "sim",
      }).then((r) => r.benchmarks && renderBenchmarks(r.benchmarks));
    });
    $("bench-stop-btn").addEventListener("click", () => {
      postJson("/api/benchmarks/stop").then((r) => r.benchmarks && renderBenchmarks(r.benchmarks));
    });
    $("bench-refresh-btn").addEventListener("click", () => {
      fetch("/api/benchmarks/overview").then((r) => r.json()).then(renderBenchmarks);
    });

    // Plot lightbox
    $("bench-plots").addEventListener("click", (e) => {
      const card = e.target.closest(".plot-card");
      if (!card) return;
      $("lightbox-img").src = card.dataset.plotUrl;
      $("lightbox-title").textContent = card.dataset.plotTitle;
      $("lightbox").classList.remove("hidden");
    });
    $("lightbox-close").addEventListener("click", () => $("lightbox").classList.add("hidden"));
    $("lightbox").addEventListener("click", (e) => {
      if (e.target === $("lightbox")) $("lightbox").classList.add("hidden");
    });

    // Global keyboard shortcuts (disabled while typing in inputs)
    window.addEventListener("keydown", (e) => {
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
        if (e.key === "Escape") e.target.blur();
        return;
      }
      if (e.key === "Escape") {
        $("lightbox").classList.add("hidden");
        return;
      }
      if (e.key === "1") return switchTab("hol");
      if (e.key === "2") return switchTab("congestion");
      if (e.key === "3") return switchTab("mitm");
      if (e.key === "4") return switchTab("playground");
      if (e.key === "5") return switchTab("benchmarks");
      if (e.key.toLowerCase() === "t") {
        applyTheme(state.theme === "dark" ? "light" : "dark");
        return;
      }
      if (e.key.toLowerCase() === "d") {
        if (state.activeTab === "hol") $("hol-drop-btn").click();
        else if (state.activeTab === "congestion") $("cc-drop1-btn").click();
        else if (state.activeTab === "playground") $("pg-drop-btn").click();
        return;
      }
      if (e.key === " ") {
        e.preventDefault();
        if (state.activeTab === "hol") $("hol-toggle-btn").click();
        else if (state.activeTab === "congestion") $("cc-toggle-btn").click();
        return;
      }
      if (e.key.toLowerCase() === "r") {
        if (state.activeTab === "hol") $("hol-reset-btn").click();
        else if (state.activeTab === "congestion") $("cc-reset-btn").click();
        else if (state.activeTab === "mitm") $("mitm-run-btn").click();
        else if (state.activeTab === "playground") $("pg-start-btn").click();
      }
    });

    window.addEventListener("resize", () => {
      if (state.activeTab === "hol" && state.hol) drawHolTimeline(state.hol);
      if (state.activeTab === "congestion" && state.congestion)
        drawCongestionCharts(state.congestion);
    });
  }

  // -------------------------------------------------------------------------
  // SSE Connection
  // -------------------------------------------------------------------------

  function connectSse() {
    const pill = $("sse-pill");
    const label = $("sse-label");
    const es = new EventSource("/api/events");

    es.addEventListener("open", () => {
      pill.className = "live-status live";
      label.textContent = "Live";
    });
    es.addEventListener("init", (ev) => {
      const data = JSON.parse(ev.data);
      renderHol(data.hol);
      renderCongestion(data.congestion);
      renderMitm(data.mitm);
      renderPlayground(data.playground);
      renderBenchmarks(data.benchmarks);
    });
    es.addEventListener("state", (ev) => {
      const data = JSON.parse(ev.data);
      if (data.hol) renderHol(data.hol);
      if (data.congestion) renderCongestion(data.congestion);
      if (data.playground) renderPlayground(data.playground);
      if (data.benchmarks) renderBenchmarks(data.benchmarks);
    });
    es.addEventListener("error", () => {
      pill.className = "live-status error";
      label.textContent = "Reconnecting…";
    });
  }

  applyTheme(state.theme);
  bindEvents();
  if (state.activeTab !== "hol") switchTab(state.activeTab);
  connectSse();
})();
