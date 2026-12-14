"use strict";

const byId = id => document.getElementById(id);
const escapeHtml = value => String(value).replace(/[&<>"]/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const count = n => n.toLocaleString("en-US");
const percent = n => n == null ? "—" : n.toFixed(1).replace("-", "−") + "%";
const timestamp = iso => new Date(iso).toUTCString().slice(5, -4) + " UTC";
const checks = ["1h", "6h", "24h"];
const ages = { "1h": "one hour", "6h": "six hours", "24h": "24 hours" };
const MIN_N = 20; // smaller groups are shown as "too few" rather than as a precise percentage

function render(data) {
  const { horizons, launchpads, pools } = data;
  const pads = Object.keys(launchpads);
  const available = checks.filter(h => horizons[h]?.all?.n);
  const pending = checks.filter(h => !available.includes(h));
  const latest = available.filter(h => (horizons[h].all.n_trading || 0) >= 50).at(-1);

  byId("updated").dateTime = data.generated_at;
  byId("updated").textContent = "Updated " + timestamp(data.generated_at);
  byId("window").textContent = pools
    ? timestamp(data.window.from) + " to " + timestamp(data.window.to) + "."
    : "No pools recorded yet.";

  if (latest) {
    const { trading_pct, trading_ci, n_trading } = horizons[latest].all;
    byId("headline").innerHTML = `<strong>${percent(100 - trading_pct)}</strong>
      <span>of new Solana pools had no trades in the half hour before they turned ${ages[latest]} old.</span>`;
    byId("lede").innerHTML = `Of the <b>${count(pools)}</b> pools recorded so far, <b>${count(n_trading)}</b> have reached the ${latest} check with trade counts.
      <b>${percent(trading_pct)}</b> of them were still trading (95% interval ${percent(trading_ci[0])}–${percent(trading_ci[1])}). Results are preliminary until the collection window closes.`;
  } else {
    byId("lede").textContent = `${count(pools)} pools recorded. The headline will update once 50 pools have been checked at the same age.`;
  }

  function table(activity) {
    const title = activity ? "Trading activity" : "Price returns";
    const sub = activity ? "Active / checked" : "Median / up";
    const waiting = pending.map(h => `<span>Waiting for the ${h} check</span>`).join("");
    const status = waiting ? `<div class="pending">${waiting}</div>` : "";
    if (!available.length) return status;

    const headers = available.map(h => `<th scope="col">${h}<small>${sub}</small></th>`).join("");
    const rows = ["all", ...pads].map(key => {
      const label = key === "all" ? "All pools" : escapeHtml(launchpads[key].name);
      const cells = available.map(h => {
        const r = horizons[h][key];
        if (!r?.n) return '<td class="missing">No checks</td>';
        if ((activity ? r.n_trading : r.n) < MIN_N) return `<td class="missing">Too few (n=${count(activity ? r.n_trading : r.n)})</td>`;
        if (!activity) {
          return `<td><div>${r.median_return_pct > 0 ? "+" : ""}${percent(r.median_return_pct)}
            <small>${percent(r.up_pct)} up</small></div></td>`;
        }
        return `<td><div><i aria-hidden="true" style="--share:${r.trading_pct}%"></i>
          <b title="95% interval ${percent(r.trading_ci[0])}–${percent(r.trading_ci[1])}">${percent(r.trading_pct)}</b><small>±${((r.trading_ci[1] - r.trading_ci[0]) / 2).toFixed(0)} · n=${count(r.n_trading)}</small></div></td>`;
      }).join("");
      return `<tr><th scope="row">${label}</th>${cells}</tr>`;
    }).join("");

    return `<table aria-label="${title} by launchpad" class="cols-${available.length}">
      <thead><tr><th scope="col">Launchpad</th>${headers}</tr></thead>
      <tbody>${rows}</tbody></table>${status}`;
  }
  byId("survival").innerHTML = table(true);
  byId("returns").innerHTML = table(false);

  const totals = data.hourly.map(row => pads.reduce((sum, key) => sum + (row[key] || 0), 0));
  const peak = Math.max(1, ...totals);
  const colors = ["#00634e", "#c64a22", "#36589c", "#986310", "#525756", "#862b55"];
  const color = i => colors[i] || `hsl(${i * 137.5} 50% 32%)`;
  const legend = pads.map((key, i) => `<span><i style="background:${color(i)}"></i>${escapeHtml(launchpads[key].name)} <b>${count(launchpads[key].launches)}</b></span>`).join("");
  const bars = data.hourly.map((row, index) => {
    const segments = pads.map((key, i) => `<i style="background:${color(i)};flex:${row[key] || 0}"></i>`).join("");
    const breakdown = pads.map(key => `<span>${escapeHtml(launchpads[key].name)} <b>${count(row[key] || 0)}</b></span>`).join("");
    const hour = new Date(row.hour).toUTCString();
    return `<details><summary>${hour.slice(5, 11)} ${hour.slice(17, 22)}
      <span class="track"><span style="width:${100 * totals[index] / peak}%">${segments}</span></span>
      <b>${count(totals[index])}</b></summary><div class="breakdown">${breakdown}</div></details>`;
  }).join("");
  byId("hourly").innerHTML = bars
    ? `<div class="legend">${legend}</div><div class="hint">Select an hour for launchpad counts</div>${bars}`
    : "Waiting for the first pool.";
}

async function loadReport() {
  const response = await fetch("data.json", { cache: "no-cache" });
  if (!response.ok) throw new Error(response.statusText);
  render(await response.json());
}

loadReport().catch(error => {
  console.error(error);
  byId("lede").innerHTML = 'Could not load the report. Reload the page or <a href="data.json">open the data</a>.';
});
