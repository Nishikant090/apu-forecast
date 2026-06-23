/*
  app.js
  ------
  Frontend logic for the APU Grid Forecast Console.
  Plain JS + Chart.js, no build step required (per assignment's "minimal
  single-page web application" requirement).

  Fetches three endpoints from the FastAPI backend:
    /api/forecast   -> 24hr load forecast for all 3 feeders
    /api/weather    -> weather for the forecast window (temp/humidity/cloud)
    /api/holidays   -> localized Dhanbad/Jharkhand holiday calendar

  The API base URL is configurable in the UI (defaults to localhost:8000)
  so this static file can be served separately from the backend (e.g. via
  `npx serve` or nginx in the Docker setup) and still reach it.
*/

const FEEDER_COLORS = {
  'F1_132KV_PowerConsumption': getCss('--f1'),
  'F2_132KV_PowerConsumption': getCss('--f2'),
  'F3_132KV_PowerConsumption': getCss('--f3'),
};
const FEEDER_LABELS = {
  'F1_132KV_PowerConsumption': 'Feeder F1 · 132kV',
  'F2_132KV_PowerConsumption': 'Feeder F2 · 132kV',
  'F3_132KV_PowerConsumption': 'Feeder F3 · 132kV',
};

let forecastChart, weatherChart;

function getCss(varName) {
  return getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
}

function apiBase() {
  return document.getElementById('apiBaseInput').value.replace(/\/$/, '');
}

function setStatus(state, text) {
  const dot = document.getElementById('statusDot');
  const label = document.getElementById('statusText');
  dot.className = 'dot' + (state === 'bad' ? ' bad' : state === 'warn' ? ' warn' : '');
  label.textContent = text;
}

function fmtNum(n, decimals = 0) {
  if (n === null || n === undefined || isNaN(n)) return '—';
  return Number(n).toLocaleString('en-IN', { maximumFractionDigits: decimals, minimumFractionDigits: decimals });
}

function fmtTime(iso) {
  const d = new Date(iso);
  return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false });
}

function fmtDateShort(iso) {
  const d = new Date(iso + 'T00:00:00');
  return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short' });
}

// ---------- Forecast ----------
async function loadForecast() {
  const res = await fetch(`${apiBase()}/api/forecast?horizons=96`);
  if (!res.ok) throw new Error(`forecast endpoint returned ${res.status}`);
  const data = await res.json();
  renderHero(data);
  renderForecastChart(data);
  renderFeederTable(data);
}

function renderHero(data) {
  const origin = new Date(data.origin_datetime);
  const blockOfDay = origin.getHours() * 6 + Math.floor(origin.getMinutes() / 10);
  document.getElementById('blockDigits').textContent = String(blockOfDay).padStart(3, '0');
  document.getElementById('originText').textContent =
    `origin: ${data.origin_datetime.replace('T', ' ')}`;

  // block track: 144 ticks, mark "now"
  const track = document.getElementById('blockTrack');
  track.innerHTML = '';
  for (let i = 0; i < 144; i++) {
    const tick = document.createElement('div');
    tick.className = 'block-tick' + (i < blockOfDay ? ' past' : '') + (i === blockOfDay ? ' now' : '');
    track.appendChild(tick);
  }

  const firstTotal = data.total_predicted_load_kw && data.total_predicted_load_kw[0];
  document.getElementById('totalNow').textContent = firstTotal ? fmtNum(firstTotal.total_load_kw) : '—';
}

function renderForecastChart(data) {
  const labels = data.forecast.map(r => fmtTime(r.datetime));
  const datasets = data.feeders.map(feeder => ({
    label: FEEDER_LABELS[feeder] || feeder,
    data: data.forecast.map(r => r[feeder]),
    borderColor: FEEDER_COLORS[feeder] || '#888',
    backgroundColor: (FEEDER_COLORS[feeder] || '#888') + '22',
    borderWidth: 2,
    pointRadius: 0,
    tension: 0.3,
    fill: false,
  }));

  const ctx = document.getElementById('forecastChart').getContext('2d');
  if (forecastChart) forecastChart.destroy();
  forecastChart = new Chart(ctx, {
    type: 'line',
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#171C24',
          borderColor: '#3A4250',
          borderWidth: 1,
          titleColor: '#EDEFF2',
          bodyColor: '#9AA3B2',
          padding: 10,
        },
      },
      scales: {
        x: {
          ticks: { color: '#5C6473', maxTicksLimit: 12, font: { family: 'JetBrains Mono', size: 10 } },
          grid: { color: '#1E232C' },
        },
        y: {
          ticks: { color: '#5C6473', font: { family: 'JetBrains Mono', size: 10 } },
          grid: { color: '#1E232C' },
          title: { display: true, text: 'Load (kW)', color: '#5C6473', font: { size: 11 } },
        },
      },
    },
  });

  // legend
  const legendRow = document.getElementById('legendRow');
  legendRow.innerHTML = data.feeders.map(f => `
    <div class="legend-item">
      <span class="legend-swatch" style="background:${FEEDER_COLORS[f] || '#888'}"></span>
      ${FEEDER_LABELS[f] || f}
    </div>`).join('');
}

function renderFeederTable(data) {
  const firstBlock = data.forecast[0];
  const body = document.getElementById('feederTableBody');
  body.innerHTML = data.feeders.map(f => `
    <tr>
      <td><div class="feeder-name"><span class="feeder-swatch" style="background:${FEEDER_COLORS[f] || '#888'}"></span>${FEEDER_LABELS[f] || f}</div></td>
      <td class="feeder-val">${fmtNum(firstBlock[f])}</td>
    </tr>`).join('');
}

// ---------- Weather ----------
async function loadWeather() {
  const res = await fetch(`${apiBase()}/api/weather?days=2`);
  if (!res.ok) throw new Error(`weather endpoint returned ${res.status}`);
  const data = await res.json();
  renderWeatherGrid(data);
  renderWeatherChart(data);
}

function renderWeatherGrid(data) {
  const current = data.weather[0];
  const grid = document.getElementById('weatherGrid');
  grid.innerHTML = `
    <div class="weather-cell"><div class="v">${fmtNum(current.temperature, 1)}°</div><div class="l">Temperature C</div></div>
    <div class="weather-cell"><div class="v">${fmtNum(current.humidity, 0)}%</div><div class="l">Humidity</div></div>
    <div class="weather-cell"><div class="v">${fmtNum(current.cloud_cover, 0)}%</div><div class="l">Cloud Cover</div></div>
    <div class="weather-cell"><div class="v">${fmtNum(current.wind_speed, 1)}</div><div class="l">Wind km/h</div></div>
  `;
  const sourceEl = document.getElementById('weatherSource');
  if (data.source === 'open-meteo-live') {
    sourceEl.textContent = '● LIVE — Open-Meteo';
    sourceEl.className = 'weather-source live';
  } else {
    sourceEl.textContent = '● SYNTHETIC FALLBACK — live API unreachable, using climatology-calibrated estimate';
    sourceEl.className = 'weather-source synth';
  }
}

function renderWeatherChart(data) {
  const sample = data.weather.slice(0, 48); // first 48 hours
  const labels = sample.map(r => fmtTime(r.datetime));
  const ctx = document.getElementById('weatherChart').getContext('2d');
  if (weatherChart) weatherChart.destroy();
  weatherChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: 'Temperature (°C)',
          data: sample.map(r => r.temperature),
          borderColor: getCss('--amber'),
          backgroundColor: getCss('--amber') + '22',
          pointRadius: 0, borderWidth: 2, tension: 0.3, yAxisID: 'y',
        },
        {
          label: 'Cloud Cover (%)',
          data: sample.map(r => r.cloud_cover),
          borderColor: getCss('--f1'),
          pointRadius: 0, borderWidth: 1.5, borderDash: [3, 3], tension: 0.3, yAxisID: 'y1',
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: '#9AA3B2', font: { size: 10 } }, position: 'bottom' },
      },
      scales: {
        x: { ticks: { color: '#5C6473', maxTicksLimit: 8, font: { size: 9 } }, grid: { display: false } },
        y: { position: 'left', ticks: { color: '#5C6473', font: { size: 9 } }, grid: { color: '#1E232C' } },
        y1: { position: 'right', ticks: { color: '#5C6473', font: { size: 9 } }, grid: { display: false }, min: 0, max: 100 },
      },
    },
  });
}

// ---------- Holidays ----------
async function loadHolidays() {
  const res = await fetch(`${apiBase()}/api/holidays`);
  if (!res.ok) throw new Error(`holidays endpoint returned ${res.status}`);
  const data = await res.json();
  renderHolidayList(data);
}

function renderHolidayList(data) {
  const list = document.getElementById('holidayList');
  if (!data.holidays || data.holidays.length === 0) {
    list.innerHTML = '<div class="holiday-empty">No holidays found in the sourced calendar.</div>';
    return;
  }
  const sorted = [...data.holidays].sort((a, b) => a.date.localeCompare(b.date));
  list.innerHTML = sorted.map(h => `
    <div class="holiday-item ${h.category === 'jharkhand_local' ? 'local' : ''}">
      <div class="holiday-date">${fmtDateShort(h.date)}</div>
      <div>
        <div class="holiday-name">${h.holiday_name}</div>
        ${h.category === 'jharkhand_local' ? '<span class="holiday-tag">Jharkhand Local</span>' : ''}
      </div>
    </div>
  `).join('');
}

// ---------- Orchestration ----------
async function reloadAll() {
  setStatus('warn', 'Connecting…');
  try {
    await Promise.all([loadForecast(), loadWeather(), loadHolidays()]);
    setStatus('ok', `Connected · ${apiBase()}`);
  } catch (err) {
    console.error(err);
    setStatus('bad', `Connection failed — check API base & CORS (${err.message})`);
  }
}

// Run immediately if the DOM is already parsed (e.g. script loaded late/async),
// otherwise wait for DOMContentLoaded. This avoids a race where the listener
// is registered after the event has already fired, which would silently
// prevent the dashboard from ever loading data.
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', reloadAll);
} else {
  reloadAll();
}
