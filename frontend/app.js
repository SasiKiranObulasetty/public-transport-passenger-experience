const state = {
  stops: [],
  routes: [],
  tags: [],
  preference: "balanced",
  selectedRating: 3,
  selectedTags: new Set(["crowding"]),
  routeStopsCache: {},
};

const TAG_LABELS = {
  crowding: "Crowding",
  delay: "Delay",
  missed_transfer: "Missed Transfer",
  info_accuracy: "Info Accuracy",
  cleanliness: "Cleanliness",
  ac_ventilation: "AC / Ventilation",
  accessibility: "Accessibility",
};

function formatTag(tag) {
  return TAG_LABELS[tag] || tag.replace(/_/g, " ");
}

async function fetchJson(url, options = {}) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg).join("; ")
      : data.detail || `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data;
}

function crowdBadge(label, value) {
  return `<span class="crowd-badge crowd-${label}">${label} (${Number(value).toFixed(0)}%)</span>`;
}

function setupTabs() {
  const tabs = document.querySelectorAll(".nav-tab");
  const panels = document.querySelectorAll(".tab-panel");
  tabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      tabs.forEach((t) => t.classList.remove("active"));
      panels.forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });
}

async function loadHealth() {
  const pill = document.getElementById("health-pill");
  try {
    const data = await fetchJson("/health");
    pill.textContent = `Live: ${data.routes_count} Routes • ${data.telemetry_count} Telemetry Obs`;
    pill.className = "health-pill health-ok";
  } catch (err) {
    pill.textContent = "System Offline";
    pill.className = "health-pill health-err";
  }
}

async function loadMetadataAndNetwork() {
  const [meta, stops, routes] = await Promise.all([
    fetchJson("/api/meta"),
    fetchJson("/api/stops"),
    fetchJson("/api/routes"),
  ]);

  state.tags = meta.feedback_tags;
  state.stops = stops;
  state.routes = routes;

  populateStopSelectors();
  populateRouteSelectors();
  renderTagPickers();
}

function populateStopSelectors() {
  const originSel = document.getElementById("origin-select");
  const destSel = document.getElementById("destination-select");
  const prevOrigin = originSel.value || "S02";
  const prevDest = destSel.value || "S06";

  const optionsHtml = state.stops
    .map((s) => `<option value="${s.stop_id}">${s.name} (${s.stop_id} • ${s.zone})</option>`)
    .join("");

  originSel.innerHTML = optionsHtml;
  destSel.innerHTML = optionsHtml;

  originSel.value = state.stops.some((s) => s.stop_id === prevOrigin) ? prevOrigin : state.stops[0]?.stop_id || "";
  destSel.value = state.stops.some((s) => s.stop_id === prevDest) ? prevDest : state.stops[1]?.stop_id || "";
}

function populateRouteSelectors() {
  const telRouteSel = document.getElementById("telemetry-route-select");
  const ingestRouteSel = document.getElementById("ingest-route");
  const kpiRouteSel = document.getElementById("kpi-route-filter");
  const fbRouteSel = document.getElementById("feedback-route");
  const fbFilterRouteSel = document.getElementById("feedback-filter-route");

  const prevTel = telRouteSel.value || "B12";
  const prevIngest = ingestRouteSel.value || "B12";
  const prevFb = fbRouteSel.value || "B12";

  const routeOptions = state.routes
    .map((r) => `<option value="${r.route_id}">${r.route_id} — ${r.name} (${r.mode.toUpperCase()})</option>`)
    .join("");

  telRouteSel.innerHTML = routeOptions;
  ingestRouteSel.innerHTML = routeOptions;
  fbRouteSel.innerHTML = routeOptions;

  telRouteSel.value = state.routes.some((r) => r.route_id === prevTel) ? prevTel : state.routes[0]?.route_id || "";
  ingestRouteSel.value = state.routes.some((r) => r.route_id === prevIngest) ? prevIngest : state.routes[0]?.route_id || "";
  fbRouteSel.value = state.routes.some((r) => r.route_id === prevFb) ? prevFb : state.routes[0]?.route_id || "";

  const prevKpi = kpiRouteSel.value;
  kpiRouteSel.innerHTML = `<option value="">All Routes</option>${routeOptions}`;
  kpiRouteSel.value = prevKpi;

  const prevFbFilter = fbFilterRouteSel.value;
  fbFilterRouteSel.innerHTML = `<option value="">All Routes</option>${routeOptions}`;
  fbFilterRouteSel.value = prevFbFilter;
}

function renderTagPickers() {
  const picker = document.getElementById("feedback-tags-picker");
  const filterTag = document.getElementById("feedback-filter-tag");

  picker.innerHTML = state.tags
    .map((tag) => {
      const selected = state.selectedTags.has(tag) ? "selected" : "";
      return `<button type="button" class="tag-chip ${selected}" data-tag="${tag}">${formatTag(tag)}</button>`;
    })
    .join("");

  picker.querySelectorAll(".tag-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tag = btn.dataset.tag;
      if (state.selectedTags.has(tag)) {
        if (state.selectedTags.size > 1) {
          state.selectedTags.delete(tag);
          btn.classList.remove("selected");
        }
      } else if (state.selectedTags.size < 5) {
        state.selectedTags.add(tag);
        btn.classList.add("selected");
      }
    });
  });

  const prevTag = filterTag.value;
  filterTag.innerHTML =
    `<option value="">All Tags</option>` +
    state.tags.map((t) => `<option value="${t}">${formatTag(t)}</option>`).join("");
  filterTag.value = prevTag;
}

async function loadRecommendations() {
  const origin = document.getElementById("origin-select").value;
  const destination = document.getElementById("destination-select").value;
  const errBox = document.getElementById("recommender-error");
  const listEl = document.getElementById("recommendations-list");

  errBox.classList.add("hidden");
  if (!origin || !destination) return;

  try {
    const data = await fetchJson(
      `/api/recommendations?origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}&preference=${encodeURIComponent(state.preference)}`
    );

    if (data.count === 0) {
      listEl.innerHTML = `<p class="muted">No direct or 1-transfer routes found between these stops.</p>`;
      return;
    }

    listEl.innerHTML = data.recommendations
      .map((rec) => {
        const typeLabel =
          rec.itinerary_type === "direct"
            ? "Direct"
            : `1 Transfer @ ${rec.transfer_stop_name} (${rec.transfer_wait_min.toFixed(1)}m wait)`;
        const legsHtml = rec.legs
          .map(
            (leg) => `
              <div class="leg-item">
                <div>
                  <span class="route-dot" style="background:${leg.color}"></span>
                  <strong>${leg.route_id}</strong> ${leg.route_name}
                  <span class="mode-badge">${leg.mode}</span>
                  <span>(${leg.from_stop_name} &rarr; ${leg.to_stop_name})</span>
                </div>
                <div>
                  ${leg.eta_min.toFixed(1)} min (+${leg.delay_min.toFixed(1)}m delay) &bull;
                  ${crowdBadge(leg.crowding_label, leg.crowding_index)}
                </div>
              </div>
            `
          )
          .join("");

        return `
          <div class="rec-card ${rec.rank === 1 ? "rank-1" : ""}">
            <div class="rec-top">
              <div class="rec-title">
                <span class="rank-badge">#${rec.rank}</span>
                <span>${typeLabel}</span>
                ${crowdBadge(rec.crowding_label, rec.avg_crowding_index)}
              </div>
              <div class="eta-pill">${rec.total_eta_min.toFixed(1)} min ETA</div>
            </div>
            <div class="rec-metrics">
              <span>Scheduled: ${rec.total_scheduled_min.toFixed(1)} min</span>
              <span>Delay Impact: +${rec.delay_delta_min.toFixed(1)} min</span>
              <span>Reliability: ${rec.reliability_score.toFixed(1)}% OTP</span>
              <span>Score: ${rec.composite_score.toFixed(1)}</span>
            </div>
            <p class="rec-rationale">${rec.rationale}</p>
            <div class="legs-list">${legsHtml}</div>
          </div>
        `;
      })
      .join("");
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
    listEl.innerHTML = "";
  }
}

async function loadRouteTelemetry(routeId) {
  if (!routeId) return;
  const detail = await fetchJson(`/api/routes/${encodeURIComponent(routeId)}/telemetry`);
  state.routeStopsCache[routeId] = detail.stops;

  const metaStrip = document.getElementById("route-telemetry-meta");
  metaStrip.innerHTML = `
    <span class="meta-chip"><span class="route-dot" style="background:${detail.color}"></span><strong>${detail.route_name}</strong> (${detail.mode.toUpperCase()})</span>
    <span class="meta-chip">Capacity: <strong>${detail.vehicle_capacity}</strong> pax</span>
    <span class="meta-chip">Sched. Headway: <strong>${detail.scheduled_headway_min}</strong> min</span>
  `;

  const tbody = document.getElementById("telemetry-stops-tbody");
  tbody.innerHTML = detail.stops
    .map(
      (s) => `
      <tr>
        <td>${s.stop_order}</td>
        <td><strong>${s.stop_name}</strong> <span class="muted">(${s.stop_id})</span></td>
        <td>${s.latest_delay_min >= 0 ? "+" : ""}${s.latest_delay_min.toFixed(1)} min</td>
        <td>${s.estimated_arrival_offset_min.toFixed(1)} min</td>
        <td>${s.actual_headway_min.toFixed(1)} / ${s.scheduled_headway_min.toFixed(1)}m</td>
        <td>${crowdBadge(s.crowding_label, s.crowding_index)}</td>
      </tr>
    `
    )
    .join("");
}

async function syncIngestStopsForRoute(routeId) {
  if (!routeId) return;
  let stops = state.routeStopsCache[routeId];
  if (!stops) {
    const detail = await fetchJson(`/api/routes/${encodeURIComponent(routeId)}/telemetry`);
    stops = detail.stops;
    state.routeStopsCache[routeId] = stops;
  }
  const routeObj = state.routes.find((r) => r.route_id === routeId);
  const stopSel = document.getElementById("ingest-stop");
  stopSel.innerHTML = stops
    .map((s) => `<option value="${s.stop_id}">${s.stop_name} (${s.stop_id})</option>`)
    .join("");

  if (routeObj) {
    document.getElementById("ingest-sched-hw").value = routeObj.scheduled_headway_min;
    document.getElementById("ingest-capacity").value = routeObj.vehicle_capacity;
  }
}

async function loadKpiScorecard() {
  const mode = document.getElementById("kpi-mode-filter").value;
  const routeId = document.getElementById("kpi-route-filter").value;
  const params = new URLSearchParams();
  if (mode) params.set("mode", mode);
  if (routeId) params.set("route_id", routeId);

  const qs = params.toString() ? `?${params.toString()}` : "";
  const data = await fetchJson(`/api/kpis${qs}`);

  const cards = document.getElementById("kpi-summary-cards");
  cards.innerHTML = `
    <div class="kpi-card north-star">
      <div class="kpi-label">North-Star Comfort-OTP</div>
      <div class="kpi-value">${data.comfort_ontime_pct.toFixed(1)}%</div>
      <div class="kpi-sub">On-time AND &lt;75% load (${data.total_observations} obs)</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">On-Time Performance</div>
      <div class="kpi-value">${data.otp_pct.toFixed(1)}%</div>
      <div class="kpi-sub">Within -1.0 to +3.0 min window</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Mean Delay</div>
      <div class="kpi-value">${data.mean_delay_min.toFixed(2)}m</div>
      <div class="kpi-sub">Schedule deviation average</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Headway Irregularity</div>
      <div class="kpi-value">${data.headway_irregularity_min.toFixed(2)}m</div>
      <div class="kpi-sub">Mean absolute spacing drift</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Network Crowding</div>
      <div class="kpi-value">${data.crowding_index.toFixed(1)}%</div>
      <div class="kpi-sub">${crowdBadge(data.crowding_label, data.crowding_index)}</div>
    </div>
  `;

  const tbody = document.getElementById("kpi-routes-tbody");
  tbody.innerHTML = data.routes
    .map(
      (r) => `
      <tr>
        <td><span class="route-dot" style="background:${r.color}"></span><strong>${r.route_id}</strong> ${r.route_name}</td>
        <td><span class="mode-badge">${r.mode}</span></td>
        <td>${r.observations}</td>
        <td>
          <span class="mini-bar-wrap"><span class="mini-bar-fill" style="width:${Math.min(100, r.otp_pct)}%; background:#16a34a"></span></span>
          ${r.otp_pct.toFixed(1)}%
        </td>
        <td>${r.mean_delay_min.toFixed(2)} min</td>
        <td>${r.headway_irregularity_min.toFixed(2)} min</td>
        <td>${crowdBadge(r.crowding_label, r.crowding_index)}</td>
        <td><strong>${r.comfort_ontime_pct.toFixed(1)}%</strong></td>
      </tr>
    `
    )
    .join("");
}

async function loadFeedback() {
  const routeFilter = document.getElementById("feedback-filter-route").value;
  const tagFilter = document.getElementById("feedback-filter-tag").value;
  const params = new URLSearchParams();
  if (routeFilter) params.set("route_id", routeFilter);
  if (tagFilter) params.set("tag", tagFilter);

  const qs = params.toString() ? `?${params.toString()}` : "";
  const data = await fetchJson(`/api/feedback${qs}`);

  document.getElementById("feedback-kpi-summary").textContent =
    `${data.total_feedback} reports • Avg Rating: ${data.avg_rating.toFixed(2)} / 5.0`;

  const aggEl = document.getElementById("tag-aggregations-list");
  if (data.tag_aggregations.length === 0) {
    aggEl.innerHTML = `<p class="muted">No tagged feedback matches the current filter.</p>`;
  } else {
    aggEl.innerHTML = data.tag_aggregations
      .map(
        (agg) => `
        <div class="tag-agg-row">
          <strong>${formatTag(agg.tag)}</strong>
          <div class="tag-agg-bar-bg">
            <div class="tag-agg-bar-fill" style="width:${Math.min(100, agg.share_pct)}%"></div>
          </div>
          <span>${agg.count} (${agg.share_pct.toFixed(0)}%) &bull; ${agg.avg_rating.toFixed(1)}&#9733;</span>
        </div>
      `
      )
      .join("");
  }

  const streamEl = document.getElementById("feedback-stream");
  if (data.items.length === 0) {
    streamEl.innerHTML = `<p class="muted">No commuter feedback entries yet.</p>`;
  } else {
    streamEl.innerHTML = data.items
      .map(
        (item) => `
        <div class="fb-item">
          <div class="fb-item-top">
            <div><strong>${item.route_id}</strong> ${item.route_name} <span class="mode-badge">${item.mode}</span></div>
            <div><strong>${"★".repeat(item.rating)}${"☆".repeat(5 - item.rating)}</strong> (${item.rating}/5)</div>
          </div>
          <div>${item.comment}</div>
          <div class="fb-tags">
            ${item.tags.map((t) => `<span class="fb-tag-pill">${formatTag(t)}</span>`).join("")}
          </div>
        </div>
      `
      )
      .join("");
  }
}

function wireEvents() {
  document.querySelectorAll(".pref-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".pref-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.preference = btn.dataset.pref;
      loadRecommendations();
    });
  });

  document.getElementById("swap-stops-btn").addEventListener("click", () => {
    const o = document.getElementById("origin-select");
    const d = document.getElementById("destination-select");
    const temp = o.value;
    o.value = d.value;
    d.value = temp;
    loadRecommendations();
  });

  document.getElementById("recommender-form").addEventListener("submit", (e) => {
    e.preventDefault();
    loadRecommendations();
  });

  document.getElementById("telemetry-route-select").addEventListener("change", (e) => {
    loadRouteTelemetry(e.target.value);
  });

  document.getElementById("ingest-route").addEventListener("change", (e) => {
    syncIngestStopsForRoute(e.target.value);
  });

  document.getElementById("telemetry-ingest-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const statusEl = document.getElementById("ingest-status");
    statusEl.textContent = "Saving...";
    try {
      const payload = {
        route_id: document.getElementById("ingest-route").value,
        stop_id: document.getElementById("ingest-stop").value,
        vehicle_id: document.getElementById("ingest-vehicle").value,
        scheduled_time: document.getElementById("ingest-sched-time").value,
        delay_min: Number(document.getElementById("ingest-delay").value),
        actual_headway_min: Number(document.getElementById("ingest-actual-hw").value),
        scheduled_headway_min: Number(document.getElementById("ingest-sched-hw").value),
        passenger_load: Number(document.getElementById("ingest-load").value),
        vehicle_capacity: Number(document.getElementById("ingest-capacity").value),
      };
      const saved = await fetchJson("/api/telemetry", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      statusEl.textContent = `Recorded (${saved.crowding_label}, ${saved.crowding_index}%)`;
      document.getElementById("telemetry-route-select").value = saved.route_id;
      await Promise.all([
        loadHealth(),
        loadRouteTelemetry(saved.route_id),
        loadKpiScorecard(),
        loadRecommendations(),
      ]);
    } catch (err) {
      statusEl.textContent = `Error: ${err.message}`;
    }
  });

  document.getElementById("kpi-mode-filter").addEventListener("change", loadKpiScorecard);
  document.getElementById("kpi-route-filter").addEventListener("change", loadKpiScorecard);

  document.querySelectorAll(".star-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".star-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.selectedRating = Number(btn.dataset.rating);
    });
  });

  document.getElementById("feedback-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msgBox = document.getElementById("feedback-form-msg");
    msgBox.classList.add("hidden");
    try {
      const payload = {
        route_id: document.getElementById("feedback-route").value,
        rating: state.selectedRating,
        tags: Array.from(state.selectedTags),
        comment: document.getElementById("feedback-comment").value,
      };
      await fetchJson("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      document.getElementById("feedback-comment").value = "";
      msgBox.textContent = "Feedback submitted and pain-point metrics updated.";
      msgBox.className = "alert alert-success";
      msgBox.classList.remove("hidden");
      await Promise.all([loadHealth(), loadFeedback()]);
    } catch (err) {
      msgBox.textContent = err.message;
      msgBox.className = "alert alert-error";
      msgBox.classList.remove("hidden");
    }
  });

  document.getElementById("feedback-filter-route").addEventListener("change", loadFeedback);
  document.getElementById("feedback-filter-tag").addEventListener("change", loadFeedback);

  document.getElementById("refresh-all-btn").addEventListener("click", refreshDashboard);
}

async function refreshDashboard() {
  await loadHealth();
  await loadMetadataAndNetwork();
  const activeRoute = document.getElementById("telemetry-route-select").value;
  const ingestRoute = document.getElementById("ingest-route").value;
  await Promise.all([
    loadRecommendations(),
    loadRouteTelemetry(activeRoute),
    syncIngestStopsForRoute(ingestRoute),
    loadKpiScorecard(),
    loadFeedback(),
  ]);
}

document.addEventListener("DOMContentLoaded", async () => {
  setupTabs();
  wireEvents();
  await refreshDashboard();
});
