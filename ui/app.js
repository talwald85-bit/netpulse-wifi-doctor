const $ = (id) => document.getElementById(id);

let currentState = null;
let pendingModalAction = null;
let ipAutoFilled = false;
let planSyncedFromServer = false;

async function apiGet(path) {
  const res = await fetch(path, { cache: "no-store" });
  return res.json();
}

async function apiPost(path, body = {}) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json();
}

function showToast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => t.classList.add("hidden"), 3200);
}

function openModal(title, body, onConfirm) {
  $("modalTitle").textContent = title;
  $("modalBody").textContent = body;
  pendingModalAction = onConfirm;
  $("confirmModal").classList.remove("hidden");
}

function closeModal() {
  $("confirmModal").classList.add("hidden");
  pendingModalAction = null;
}

// Tab switching
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-view").forEach((v) => v.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "report") refreshReport();
  });
});

// Theme toggle
$("btnToggleTheme").addEventListener("click", () => {
  const html = document.documentElement;
  const isDark = html.getAttribute("data-theme") === "dark";
  html.setAttribute("data-theme", isDark ? "light" : "dark");
  $("btnToggleTheme").textContent = isDark ? "🌙 מצב כהה" : "☀️ מצב בהיר";
});

// Top & Sidebar actions
$("btnScanLocal").addEventListener("click", () => apiPost("/api/scan/local"));
$("btnSpeedTest").addEventListener("click", () => apiPost("/api/scan/speed"));
$("btnConnectRouter").addEventListener("click", () => {
  const ip = $("routerIpInput").value.trim() || "192.168.1.1";
  const username = $("routerUserInput").value.trim() || "admin";
  const password = $("routerPassInput").value;
  if (!password) {
    showToast("יש להזין את סיסמת הניהול של הנתב");
    return;
  }
  planSyncedFromServer = false;
  apiPost("/api/scan/router", { ip, username, password });
});
$("btnDisconnectRouter").addEventListener("click", async () => {
  $("routerPassInput").value = "";
  await apiPost("/api/router/disconnect");
  showToast("החיבור לנתב נותק והסיסמה נוקתה");
  pollState();
});
$("btnCloseError").addEventListener("click", () => $("errorBar").classList.add("hidden"));
$("btnGoFixes").addEventListener("click", () => document.querySelector('[data-tab="fixes"]').click());
$("btnOpenRouterWeb").addEventListener("click", () => apiPost("/api/tools/open-router"));

// Fix actions (strictly modal-confirmed)
$("btnApplyFixes").addEventListener("click", () => {
  const plan = {
    fix_5ghz: $("chkFix5").checked,
    target_5ghz: parseInt($("selCh5").value, 10),
    fix_24ghz: $("chkFix24").checked,
    target_24ghz: parseInt($("selCh24").value, 10),
    fix_dhcp: $("chkFixDhcp").checked,
    target_dhcp: parseInt($("selDhcp").value, 10),
  };
  if (!plan.fix_5ghz && !plan.fix_24ghz && !plan.fix_dhcp) {
    showToast("לא נבחר אף שינוי לביצוע");
    return;
  }
  const lines = [];
  if (plan.fix_5ghz) lines.push(`• Wi-Fi 5GHz ← ערוץ קבוע ${plan.target_5ghz} (80MHz, ללא DFS)`);
  if (plan.fix_24ghz) lines.push(`• Wi-Fi 2.4GHz ← ערוץ קבוע ${plan.target_24ghz} (20MHz)`);
  if (plan.fix_dhcp) lines.push(`• DHCP Lease Time ← ${plan.target_dhcp} שניות`);
  openModal(
    "אישור החלת שינויים בנתב",
    `השינויים הבאים יוחלו על הנתב:\n\n${lines.join("\n")}\n\nיישמר גיבוי אוטומטי לפני השינוי. שם הרשת והסיסמה לא ישתנו (צפוי ניתוק רגעי של ~10–15 שניות).`,
    () => apiPost("/api/fixes/apply", plan)
  );
});

$("btnRollback").addEventListener("click", () => {
  openModal(
    "שחזור הגדרות הנתב מהגיבוי",
    "הנתב יוחזר בדיוק להגדרות ה-Wi-Fi וה-DHCP שנשמרו לפני ביצוע התיקונים (צפוי ניתוק רגעי של כ-10 שניות).",
    () => apiPost("/api/fixes/rollback")
  );
});

$("btnModalCancel").addEventListener("click", closeModal);
$("btnModalConfirm").addEventListener("click", () => {
  const fn = pendingModalAction;
  closeModal();
  if (fn) fn();
});

// Local OS Tools
$("btnRefreshWifi").addEventListener("click", () => apiPost("/api/tools/refresh-wifi"));
$("btnFlushDns").addEventListener("click", async () => {
  const r = await apiPost("/api/tools/flush-dns");
  showToast(r.ok ? "מטמון ה-DNS נוקה בהצלחה!" : `שגיאה: ${r.error}`);
});
$("btnIpv6Test").addEventListener("click", () => {
  openModal(
    "בדיקת השוואת IPv6 מקומית (הפיכה אוטומטית)",
    "הבדיקה תמדוד מהירות ותגובתיות עם IPv6 דולק מול IPv4 בלבד (רק במחשב שלך, ללא נגיעה בנתב), ובסיום תחזיר אוטומטית להגדרת המקור. נמשך כ-45–70 שניות.",
    () => apiPost("/api/tools/ipv6-test")
  );
});

// Report actions
async function refreshReport() {
  const data = await apiGet("/api/report");
  $("reportPre").textContent = data.report || "";
}
$("btnCopyReport").addEventListener("click", async () => {
  await refreshReport();
  const text = $("reportPre").textContent;
  try {
    await navigator.clipboard.writeText(text);
    showToast("הדוח הועתק ללוח!");
  } catch {
    showToast("סמן והעתק מהחלון");
  }
});
$("btnDownloadReport").addEventListener("click", async () => {
  await refreshReport();
  const blob = new Blob([$("reportPre").textContent], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "netpulse-wifi-report.txt";
  a.click();
  showToast("הדוח נשמר כקובץ TXT");
});

// Rendering helpers
function renderPingSparkline(pings) {
  const box = $("pingChartBox");
  const rS = pings?.router?.samples || [];
  const gS = pings?.google?.samples || [];
  if (!rS.length && !gS.length) {
    box.innerHTML = `<div class="empty-inline">יוצג לאחר הרצת סריקה.</div>`;
    return;
  }
  const all = [...rS, ...gS];
  const maxV = Math.max(25, ...all) * 1.12;
  const W = 460, H = 140, pad = 16;

  const toPoints = (arr) =>
    arr.map((v, i) => {
      const x = pad + (i / Math.max(1, arr.length - 1)) * (W - pad * 2);
      const y = H - pad - (v / maxV) * (H - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(" ");

  box.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      <line x1="${pad}" y1="${H - pad}" x2="${W - pad}" y2="${H - pad}" stroke="rgba(148,163,184,0.22)" stroke-width="1"/>
      <line x1="${pad}" y1="${H / 2}" x2="${W - pad}" y2="${H / 2}" stroke="rgba(148,163,184,0.12)" stroke-dasharray="4 4"/>
      <text x="${pad}" y="12" fill="#94a3b8" font-size="10">${Math.round(maxV)} ms</text>
      <text x="${pad}" y="${H - 3}" fill="#94a3b8" font-size="10">0 ms</text>
      ${gS.length ? `<polyline fill="none" stroke="#a855f7" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" points="${toPoints(gS)}"/>` : ""}
      ${rS.length ? `<polyline fill="none" stroke="#22d3ee" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" points="${toPoints(rS)}"/>` : ""}
    </svg>
  `;
}

function renderDnsBars(dnsBench) {
  const el = $("dnsBars");
  if (!dnsBench || !dnsBench.length) {
    el.innerHTML = `<div class="empty-inline">יוצג לאחר הרצת סריקה.</div>`;
    return;
  }
  const maxMs = Math.max(40, ...dnsBench.map((d) => d.avg_ms || 0));
  el.innerHTML = dnsBench.map((d) => {
    const val = d.avg_ms != null ? `${d.avg_ms} ms` : "ללא תגובה";
    const pct = d.avg_ms != null ? Math.min(100, Math.max(8, (d.avg_ms / maxMs) * 100)) : 0;
    return `
      <div class="dns-row">
        <div class="dns-row-top">
          <span><strong>${d.label}</strong> <span class="mono" style="color:var(--muted)">(${d.ip})</span></span>
          <strong class="mono">${val}</strong>
        </div>
        <div class="dns-track"><div class="dns-fill" style="width:${pct}%"></div></div>
      </div>
    `;
  }).join("");
}

function renderState(s) {
  currentState = s;

  // Busy & status
  $("statusText").textContent = s.status || "";
  $("topSpinner").classList.toggle("hidden", !s.busy);
  $("topShield").classList.toggle("hidden", s.busy);
  ["btnScanLocal", "btnSpeedTest", "btnConnectRouter", "btnApplyFixes", "btnRollback", "btnRefreshWifi", "btnIpv6Test"].forEach((id) => {
    if ($(id)) $(id).disabled = !!s.busy;
  });

  if (s.error) {
    $("errorText").textContent = s.error;
    $("errorBar").classList.remove("hidden");
  } else {
    $("errorBar").classList.add("hidden");
  }

  // OS & Auto-detected env pill
  const osI = s.os_info;
  const ispI = s.isp_info;
  const fp = s.router_fp;
  if (osI) {
    $("osTag").textContent = `${osI.os} ${osI.os_version || ""}`.trim();
    if (!ipAutoFilled && osI.gateway_ip) {
      $("routerIpInput").value = osI.gateway_ip;
      ipAutoFilled = true;
    }
  }
  if (fp) {
    $("envRouterLabel").textContent = `${fp.brand}${fp.model ? " " + fp.model : ""}`;
    $("loginHintText").textContent = fp.login_hint || "";
    $("driverBadge").textContent = fp.supports_auto_fix ? "תיקון אוטומטי נתמך" : "מצב אוניברסלי";
  }
  if (ispI) {
    $("envIspLabel").textContent = `${ispI.isp}${ispI.asn ? " • " + ispI.asn : ""}`;
  }
  $("envDot").className = "dot " + (s.router_connected ? "ok" : "pulse");
  $("btnDisconnectRouter").classList.toggle("hidden", !s.router_connected);
  $("btnConnectRouter").textContent = s.router_connected ? "סרוק שוב" : "התחבר וסרוק";

  // Health Score Gauge
  const score = s.score || 0;
  $("scoreNum").textContent = score > 0 ? score : "—";
  const circ = 364.4;
  $("gaugeFill").style.strokeDashoffset = score > 0 ? circ * (1 - score / 100) : circ;

  if (score > 0) {
    $("heroTitle").textContent =
      score >= 82 ? "הרשת שלך במצב מצוין!" : score >= 58 ? "אותרו מספר גורמים שמאטים את הרשת" : "אותרו בעיות משמעותיות שפוגעות ב-Wi-Fi";
    const chips = [];
    if (ispI?.isp) chips.push(`<span class="chip">ספק: ${ispI.isp}</span>`);
    if (fp?.brand) chips.push(`<span class="chip violet">נתב: ${fp.brand} ${fp.model || ""}</span>`);
    if (ispI?.is_cgnat) chips.push(`<span class="chip amber">CGNAT פעיל</span>`);
    if (s.router_diag?.optical_rx_dbm != null) chips.push(`<span class="chip green">סיב אופטי ${s.router_diag.optical_rx_dbm} dBm</span>`);
    if (osI?.has_global_ipv6) chips.push(`<span class="chip green">IPv6 פעיל</span>`);
    $("identityChips").innerHTML = chips.join("");
  }

  // Topology strip
  if (s.topology && s.topology.length) {
    $("topologyStrip").innerHTML = s.topology
      .map((n, idx) => `
        <div class="topo-node ${n.status}">
          <div class="topo-title">${n.title}</div>
          <div class="topo-sub" title="${n.subtitle}">${n.subtitle}</div>
          <div class="topo-metric">${n.metric}</div>
        </div>
        ${idx < s.topology.length - 1 ? `<div class="topo-arrow">←</div>` : ""}
      `).join("");
  }

  // KPI cards
  if (osI && osI.channel > 0) {
    $("kpiWifiVal").textContent = `${osI.tx_rate_mbps} Mbps`;
    $("kpiWifiSub").textContent = `${osI.band} ערוץ ${osI.channel} (${osI.width_mhz}MHz) • אות ${osI.rssi} / רעש ${osI.noise} dBm`;
    $("kpiWifiBadge").textContent = osI.is_dfs ? "DFS!" : osI.band;
    $("kpiWifiBadge").className = "kpi-badge " + (osI.is_dfs || osI.band === "2.4GHz" ? "warn" : "ok");
  }

  const rp = s.pings?.router;
  if (rp) {
    $("kpiRouterVal").textContent = rp.reachable ? `${rp.avg_ms} ms` : "חסום";
    $("kpiRouterSub").textContent = rp.reachable ? `Jitter ${rp.jitter_ms} ms • שיא ${rp.max_ms} ms • איבוד ${rp.loss_pct}%` : (rp.error || "אין תגובה");
    $("kpiRouterBadge").textContent = !rp.reachable ? "שגיאה" : rp.avg_ms < 7 ? "מצוין" : "שיהוי פנימי";
    $("kpiRouterBadge").className = "kpi-badge " + (!rp.reachable ? "bad" : rp.avg_ms < 7 ? "ok" : "warn");
  }

  const gp = s.pings?.google;
  if (gp && gp.reachable) {
    const v6txt = s.pings?.cf6?.reachable ? ` • IPv6: ${s.pings.cf6.avg_ms} ms` : "";
    $("kpiNetVal").textContent = `${gp.avg_ms} ms`;
    $("kpiNetSub").textContent = `Jitter ${gp.jitter_ms} ms • איבוד ${gp.loss_pct}%${v6txt}`;
    $("kpiNetBadge").textContent = gp.avg_ms < 30 ? "מהיר" : "בינוני";
    $("kpiNetBadge").className = "kpi-badge " + (gp.avg_ms < 30 ? "ok" : "warn");
  }

  const sp = s.speed;
  if (sp && !sp.error) {
    $("kpiSpeedVal").textContent = `↓${sp.downlink_mbps} / ↑${sp.uplink_mbps} Mbps`;
    $("kpiSpeedSub").textContent = `תגובתיות: ${sp.resp_rpm} RPM (${sp.resp_ms} ms) • במנוחה: ${sp.idle_ms} ms`;
    $("kpiSpeedBadge").textContent = sp.rating;
    $("kpiSpeedBadge").className = "kpi-badge " + (sp.rating === "High" ? "ok" : sp.rating === "Medium" ? "warn" : "bad");
  }

  renderPingSparkline(s.pings);
  renderDnsBars(s.dns_bench);

  // Issues list
  const issues = s.issues || [];
  $("issueCount").textContent = issues.length;
  const fixableCount = issues.filter((i) => i.category === "ניתן לתיקון בנתב").length;
  $("fixCountBadge").textContent = fixableCount;
  $("fixCountBadge").classList.toggle("hidden", fixableCount === 0);
  $("btnGoFixes").classList.toggle("hidden", fixableCount === 0);

  if (issues.length) {
    $("issuesList").innerHTML = issues.map((i) => `
      <div class="issue-card ${i.severity}">
        <div class="issue-top">
          <div class="issue-title">${i.title}</div>
          <span class="issue-cat">${i.category}</span>
        </div>
        <div class="issue-det">${i.details}</div>
        ${i.severity !== "ok" ? `<div class="issue-rec">💡 ${i.recommendation}</div>` : ""}
      </div>
    `).join("");
  }

  // Tab 2: Detected Info + Router Details + ARP + Neighbors
  if (fp || ispI) {
    const cells = [
      ["ספק תקשורת שזוהה", `${ispI?.isp || "—"} (${ispI?.asn || "מקומי"})`],
      ["כתובת IP ציבורית / עיר", `${ispI?.public_ip || "—"} ${ispI?.city ? "• " + ispI.city : ""}`],
      ["נתב שזוהה אוטומטית", `${fp?.brand || "—"} ${fp?.model || ""}`],
      ["שער / כתובת MAC", `<span class="mono">${fp?.gateway_ip || "—"} • ${fp?.gateway_mac || "—"}</span>`],
      ["ממשק ניהול נתב", `<span class="mono">${fp?.admin_url || "—"}</span>`],
      ["תמיכה בתיקון אוטומטי", fp?.supports_auto_fix ? "✅ נתמך מלא (Altice FGW)" : "⚙️ אבחון מלא + תיקוני מערכת (שינוי נתב ידני)"],
    ];
    $("detectedInfoGrid").innerHTML = cells.map(([l, v]) => `
      <div class="info-cell"><div class="info-lbl">${l}</div><div class="info-val">${v}</div></div>
    `).join("");
  }

  const rd = s.router_diag;
  $("routerInternalSection").classList.toggle("hidden", !rd);
  if (rd) {
    $("opticalSummary").textContent = rd.optical_rx_dbm != null
      ? `סיב אופטי: ${rd.optical_status} | RX ${rd.optical_rx_dbm} dBm | TX ${rd.optical_tx_dbm} dBm | שגיאות WAN: ${rd.wan_errors}`
      : `קושחה ${rd.sw_version} • זמן פעולה ${rd.uptime}`;

    $("lanPortsGrid").innerHTML = (rd.lan_ports || []).map((p) => `
      <div class="lan-card">
        <div style="display:flex;justify-content:space-between;margin-bottom:6px">
          <strong>LAN ${p.port} (${p.intf})</strong>
          <span class="kpi-badge ${!p.up ? "" : p.speed_mbps >= 1000 ? "ok" : "warn"}">${p.up ? p.speed_mbps + "M" : "מנותק"}</span>
        </div>
        <div class="kpi-sub mono">↓${p.rx_gb}GB  ↑${p.tx_gb}GB</div>
        <div class="kpi-sub">איבודים: RX ${p.rx_drops} / TX ${p.tx_drops}</div>
      </div>
    `).join("");

    const n5 = (rd.noise_5 || []).filter((c) => c.channel <= 64);
    $("spectrum5Grid").innerHTML = n5.map((c) => {
      const isAct = c.channel === rd.active_ch_5;
      const noisePct = Math.min(100, Math.max(10, (100 + c.noise) * 4));
      const color = c.intf >= 4 || c.noise > -88 ? "#ef4444" : c.is_dfs ? "#f59e0b" : "#10b981";
      return `
        <div class="ch-tile ${isAct ? "active-ch" : ""}">
          <div style="display:flex;justify-content:space-between;font-size:12.5px">
            <strong>ערוץ ${c.channel} ${isAct ? "(פעיל)" : ""}</strong>
            <span style="color:${c.is_dfs ? "#f59e0b" : "#10b981"};font-size:11px;font-weight:700">${c.is_dfs ? "DFS" : "נקי"}</span>
          </div>
          <div class="ch-bar-track"><div class="ch-bar-fill" style="width:${noisePct}%;background:${color}"></div></div>
          <div class="kpi-sub">רעש ${c.noise} dBm • הפרעה ${c.intf}</div>
        </div>
      `;
    }).join("");

    const clients = rd.wifi_clients || [];
    $("routerClientsList").innerHTML = clients.length ? clients.map((c) => `
      <div class="list-row ${c.loss_pct >= 5 || c.rssi <= -75 ? "bad-row" : ""}">
        <div>
          <strong class="mono">${c.mac}</strong>
          ${c.is_mesh ? `<span class="chip violet" style="margin-right:6px">יחידת Mesh</span>` : `<span style="color:var(--muted);margin-right:6px">${c.vendor}</span>`}
          <div class="kpi-sub">${c.band} • ערוץ ${c.channel} • אות ${c.rssi} dBm • CNR ${c.cnr} dB • MCS ${c.mcs}</div>
        </div>
        <div style="text-align:left">
          <div class="mono"><strong>PHY ${c.phy_mbps}M / אחרון ${c.last_mbps}M</strong></div>
          <div class="kpi-sub" style="color:${c.loss_pct >= 5 ? "#f87171" : "var(--muted)"}">איבוד: ${c.loss_pct}% (${c.lost}/${c.tx})</div>
        </div>
      </div>
    `).join("") : `<div class="empty-inline">אין לקוחות Wi-Fi מחוברים ישירות לנתב הראשי.</div>`;
  }

  // ARP & Neighbors (Universal)
  const arps = osI?.arp_devices || [];
  $("arpCountLbl").textContent = `${arps.length} מכשירים`;
  if (arps.length) {
    $("arpDevicesList").innerHTML = arps.map((a) => `
      <div class="list-row">
        <div><strong>${a.is_gateway ? "🌐 נתב ראשי — " : ""}${a.vendor}</strong><div class="kpi-sub mono">${a.mac}</div></div>
        <span class="mono">${a.ip}</span>
      </div>
    `).join("");
  }

  const neighs = osI?.other_networks || [];
  $("neighborCountLbl").textContent = `${neighs.length} רשתות`;
  if (neighs.length) {
    $("neighborsList").innerHTML = neighs.map((n) => `
      <div class="list-row">
        <div><strong>${n.band} • ערוץ ${n.channel} (${n.width_mhz}MHz)</strong><div class="kpi-sub">${n.ssid || "רשת מקומית"} • ${n.phy_mode}</div></div>
        <span class="mono">${n.rssi} dBm</span>
      </div>
    `).join("");
  }

  // Tab 3: Fixes
  if (rd && rd.supports_auto_fix) {
    $("fixSupportPill").textContent = `מחובר: ${rd.name}`;
    $("autoFixControls").classList.remove("hidden");
    $("genericRouterGuide").classList.add("hidden");
    $("descFix5").textContent = `כרגע: ערוץ ${rd.active_ch_5} (${rd.radio_5.channel === 0 ? "Auto" : "קבוע"}${rd.active_ch_5 >= 52 ? " — DFS!" : ""})`;
    $("descFix24").textContent = `כרגע: ערוץ ${rd.active_ch_24} (${rd.radio_24.channel === 0 ? "Auto" : "קבוע"})`;
    $("descFixDhcp").textContent = `כרגע: ${rd.dhcp.leaseTime} שניות (${Math.round(rd.dhcp.leaseTime / 3600)} שעות)`;
    if (!planSyncedFromServer && s.fix_plan) {
      $("chkFix5").checked = !!s.fix_plan.fix_5ghz;
      $("selCh5").value = String(s.fix_plan.target_5ghz || 44);
      $("chkFix24").checked = !!s.fix_plan.fix_24ghz;
      $("selCh24").value = String(s.fix_plan.target_24ghz || 11);
      $("chkFixDhcp").checked = !!s.fix_plan.fix_dhcp;
      $("selDhcp").value = String(s.fix_plan.target_dhcp || 86400);
      planSyncedFromServer = true;
    }
    $("btnRollback").classList.toggle("hidden", !s.backup_snapshot);
  } else {
    $("autoFixControls").classList.add("hidden");
    $("genericRouterGuide").classList.remove("hidden");
    if (fp && !fp.supports_auto_fix) {
      $("fixSupportPill").textContent = `נתב זוהה: ${fp.brand}`;
      $("genericRouterGuide").innerHTML = `
        <strong>זוהה נתב ${fp.brand} ${fp.model || ""} (${fp.gateway_ip}):</strong><br/>
        לנתב זה השינויים מתבצעים דרך ממשק הניהול שלו (<span class="mono">${fp.admin_url}</span>):<br/>
        1. העבר את <strong>5GHz</strong> לערוץ נקי שאינו DFS (המלצה אוטומטית: <strong>ערוץ ${s.fix_plan?.target_5ghz || 44}</strong> ברוחב 80MHz).<br/>
        2. קבע את <strong>2.4GHz</strong> לערוץ <strong>${s.fix_plan?.target_24ghz || 11}</strong> (רוחב 20MHz).<br/>
        3. הגדל <strong>DHCP Lease Time</strong> ל-24 שעות (86400 שניות).<br/>
        <em>טיפ התחברות: ${fp.login_hint}</em>
      `;
    } else {
      $("fixSupportPill").textContent = "ממתין להתחברות";
      $("genericRouterGuide").innerHTML = `התחבר לנתב מהתפריט בצד (שם משתמש וסיסמה) כדי להפעיל את התיקונים האוטומטיים וגיבוי השחזור.`;
    }
  }

  // Before/After comparison
  if (s.before_bench && s.after_bench) {
    $("beforeAfterCard").classList.remove("hidden");
    const b = s.before_bench, a = s.after_bench;
    const rows = [
      ["ערוץ Wi-Fi", `${b.band} ערוץ ${b.channel}`, `${a.band} ערוץ ${a.channel}`],
      ["קצב קישור", `${b.tx_rate_mbps} Mbps`, `${a.tx_rate_mbps} Mbps`],
      ["רצפת רעש", `${b.noise} dBm`, `${a.noise} dBm`],
      ["פינג לנתב", b.router_ping_avg ? `${b.router_ping_avg} ms` : "—", a.router_ping_avg ? `${a.router_ping_avg} ms` : "—"],
      ["Jitter לנתב", b.router_jitter ? `${b.router_jitter} ms` : "—", a.router_jitter ? `${a.router_jitter} ms` : "—"],
      ["פינג לגוגל", b.google_ping_avg ? `${b.google_ping_avg} ms` : "—", a.google_ping_avg ? `${a.google_ping_avg} ms` : "—"],
    ];
    $("beforeAfterBody").innerHTML = rows.map(([m, bv, av]) => `
      <div class="ba-row"><strong>${m}</strong><span style="color:var(--muted)">לפני: ${bv}</span><span>←</span><strong style="color:var(--green)">אחרי: ${av}</strong></div>
    `).join("");
  }

  // IPv6 A/B Result
  if (s.ipv6_test_result) {
    const r = s.ipv6_test_result;
    $("ipv6ResultBox").classList.remove("hidden");
    if (r.error) {
      $("ipv6ResultBox").textContent = r.error;
    } else {
      $("ipv6ResultBox").innerHTML = `
        <strong>תוצאות בדיקת IPv6 (המחשב הוחזר אוטומטית למצב המקורי):</strong><br/>
        • <strong>עם IPv6 דולק:</strong> ↓${r.with_v6.downlink_mbps} Mbps | ↑${r.with_v6.uplink_mbps} Mbps | תגובתיות ${r.with_v6.resp_rpm} RPM (${r.with_v6.resp_ms} ms)<br/>
        • <strong>IPv4 בלבד:</strong> ↓${r.v4_only.downlink_mbps} Mbps | ↑${r.v4_only.uplink_mbps} Mbps | תגובתיות ${r.v4_only.resp_rpm} RPM (${r.v4_only.resp_ms} ms)<br/>
        💡 <strong>המלצה:</strong> ${r.recommendation}
      `;
    }
  }

  // Logs
  $("logBox").innerHTML = (s.logs || []).map((l) => `<div>${l}</div>`).join("");
}

async function pollState() {
  try {
    const s = await apiGet("/api/state");
    renderState(s);
  } catch (e) {
    // ignore transient poll errors
  }
}

// Initial poll + automatic smart scan on first launch
pollState().then(() => {
  if (!currentState?.os_info && !currentState?.busy) {
    apiPost("/api/scan/local");
  }
});
setInterval(pollState, 1200);
