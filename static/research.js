import { uiText, locale } from "./language.js";
import { researchText } from "./research-text.js";
const pageSessions = new WeakMap();
const money = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 });
const priceFormat = new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percentage = new Intl.NumberFormat(locale, { style: 'percent', maximumFractionDigits: 2 });
const stages = ['变化', '稀缺资源', '利润机制', '企业'];
const seriesColours = ['#31644f', '#b57156', '#617d8b'];
const seriesLabels = {
  revenue: uiText("Operating revenue"),
  operating_income: uiText("Operating profit"),
  operating_cashflow: uiText("Operating cash flow"),
  capex: uiText("Capital expenditure"),
  fcf: uiText("Free cash flow proxy"),
  services_revenue: uiText("Services revenue"),
  cash: uiText("Cash and equivalents"),
  marketable_securities: uiText("Marketable securities"),
  debt: uiText("Interest-bearing debt"),
  shares: uiText("Shares at period end"),
};
const parameterInfo = {
  growth: [uiText("Annual revenue growth"), -30, 50, uiText("All five forecast years use the same growth rate.")],
  margin: [uiText("Operating margin"), 1, 80, uiText("Operating profit as a share of annual revenue.")],
  tax: [uiText("Operating tax rate"), 0, 60, uiText("Converts operating profit to after-tax operating profit.")],
  reinvest: [uiText("Reinvestment rate"), 0, 95, uiText("Share of after-tax operating profit reinvested.")],
  wacc: [uiText("Weighted average cost of capital"), 1.5, 35, uiText("Discounts free cash flow to the firm.")],
  terminal: [uiText("Perpetual growth rate"), -5, 10, uiText("Constant cash flow growth after the explicit forecast. Must be below the discount rate.")],
};

const iconPaths = {
  branch:
    '<path d="M8 5v12a3 3 0 0 0 3 3h5M8 10h3a5 5 0 0 0 5-5"/><circle cx="8" cy="4" r="2"/><circle cx="17" cy="4" r="2"/><circle cx="18" cy="20" r="2"/>',
  stack: '<path d="m3 8 9-5 9 5-9 5-9-5Zm0 4 9 5 9-5M3 16l9 5 9-5"/>',
  cycle: '<path d="M4 10a8 8 0 0 1 14-4l2 2m0-4v4h-4M20 14a8 8 0 0 1-14 4l-2-2m0 4v-4h4"/>',
  firm: '<path d="M5 21V6l10-3v18m0-11h4v11M3 21h18M8 8h1m2-1h1m-4 5h1m2-1h1m-4 5h1m2-1h1"/>',
  link: '<path d="m10 13 4-4m-6 2-2 2a3.5 3.5 0 0 0 5 5l3-3m-4-6 3-3a3.5 3.5 0 0 1 5 5l-2 2"/>',
  book: '<path d="M4 4h11a4 4 0 0 1 4 4v12H7a3 3 0 0 1-3-3V4Zm0 12a3 3 0 0 1 3-3h12M8 7h6"/>',
  sliders:
    '<path d="M4 6h4m4 0h8M4 12h9m4 0h3M4 18h2m4 0h10"/><circle cx="10" cy="6" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="8" cy="18" r="2"/>',
  pin: '<path d="M6 4h12v17l-6-4-6 4V4Z"/>',
  time: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
  table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M10 10v10"/>',
  source: '<path d="M12 6H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5m-7 0 8-8m-5 0h5v5"/>',
  expand: '<path d="m8 10 4 4 4-4"/>',
  chart: '<path d="M4 4v16h16M7 15l4-5 3 2 5-7"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  scope: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/>',
  file: '<path d="M5 3h9l5 5v13H5Zm9 0v5h5M8 12h8m-8 4h7"/>',
  compare: '<path d="M4 7h14l-3-3m3 3-3 3M20 17H6l3-3m-3 3 3 3"/>',
  forecast: '<path d="M3 17h5l3-8 4 11 3-15h3"/>',
};
function icon(name, size = 18) {
  return (
    '<svg class="rs-icon" aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">' +
    (iconPaths[name] || '') +
    '</svg>'
  );
}
function h(value) {
  return String(researchText(value) ?? '').replace(
    /[&<>"']/g,
    (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]
  );
}
function finite(value) {
  return typeof value === 'number' && Number.isFinite(value);
}
function num(value) {
  if (finite(value)) {
    return money.format(value);
  }
  return uiText("Missing");
}
function price(value) {
  if (finite(value)) {
    return priceFormat.format(value);
  }
  return uiText("Missing");
}
function pct(value) {
  if (finite(value)) {
    return percentage.format(value);
  }
  return uiText("Missing");
}
function yi(value) {
  if (finite(value)) {
    return num(value / 100);
  }
  return uiText("Missing");
}
function delta(value, formatter) {
  return finite(value) ? (value > 0 ? '+' : '') + formatter(value) : uiText("Not comparable");
}
function date(value) {
  if (typeof value === 'string' && value.length) {
    return value.slice(0, 10);
  }
  return uiText("Date unverified");
}
function timestamp(value) {
  if (typeof value !== 'string' || !value) return uiText("Time unverified");
  return value.replace('T', ' ').replace(/(?:\.\d+)?Z$/, ' UTC');
}
function safeUrl(raw) {
  try {
    const url = new URL(raw);
    if (url.protocol === 'https:' && !url.username && !url.password) {
      return url.href;
    }
    return '';
  } catch {
    return '';
  }
}
function link(raw, title) {
  const url = safeUrl(raw);
  return url
    ? '<a class="rs-link" href="' +
        h(url) +
        '" target="_blank" rel="noopener noreferrer">' +
        h(title) +
        icon('source', 14) +
        '</a>'
    : h(title);
}
function source(company, id, text) {
  const entry = company.sources?.[id];
  if (!entry) return `<span class="rs-muted">${uiText("No original linked")}</span>`;
  const primary = safeUrl(entry.url),
    ir = safeUrl(entry.ir_url);
  return (
    link(primary || ir, text || entry.title || id) +
    (primary && ir && ir !== primary ? ' ' + link(ir, uiText("Investor relations fallback")) : '')
  );
}
function factsSource(company, rows) {
  const ids = [...new Set(rows.map((row) => row?.source_id).filter(Boolean))];
  if (!ids.length) return `<span>${uiText("Original source unverified")}</span>`;
  const newest = ids[ids.length - 1];
  return (
    source(company, newest, ids.length === 1 ? uiText("Source filing") : uiText("Latest filing")) +
    (ids.length > 1 ? `<span>${uiText("See the table for itemised sources")}</span>` : '')
  );
}
function label(company, key) {
  return company.definitions?.[key]?.label || seriesLabels[key] || key;
}
function dateRange(years) {
  return years.length > 1
    ? years[0].year + '–' + years[years.length - 1].year + ` ${uiText("Fiscal year")}`
    : years.length
      ? years[0].year + ` ${uiText("Fiscal year")}`
      : uiText("Period unverified");
}
function mainHead(kicker, title, sub, actions = '') {
  return (
    '<header class="rs-page-head"><div><div class="rs-kicker"><span class="rs-kicker-rule"></span>' +
    h(kicker) +
    '</div><h1>' +
    h(title) +
    '</h1><p>' +
    h(sub) +
    '</p></div>' +
    (actions ? '<div class="rs-page-actions">' + actions + '</div>' : '') +
    '</header>'
  );
}
function sourceStatus(ctx) {
  const financial = ctx.state.connections?.financial;
  const labels = {
    stale: uiText("Some filings are stale"),
    failed: uiText("Latest filing refresh failed"),
    partial: uiText("Partial filing coverage"),
    missing: uiText("Filing sources pending"),
  };
  if (!financial || !labels[financial.status]) return '';
  return (
    '<aside class="rs-data-status" role="status">' +
    icon('time', 16) +
    '<div><strong>' +
    h(labels[financial.status]) +
    '</strong><p>' +
    h(financial.detail || uiText("Showing the most recently retrieved data.")) +
    ` ${uiText("· Last checked")} ` +
    h(date(ctx.state.company?.retrieved_at)) +
    '</p></div></aside>'
  );
}
function button(text, action, glyph, shade = '') {
  return (
    '<button type="button" class="rs-btn ' +
    shade +
    '" data-rs-act="' +
    h(action) +
    '">' +
    (glyph ? icon(glyph, 16) : '') +
    h(text) +
    '</button>'
  );
}
function cardHead(title, small, right = '') {
  return (
    '<div class="rs-card-head"><div><h2>' +
    h(title) +
    '</h2>' +
    (small ? '<p>' + h(small) + '</p>' : '') +
    '</div>' +
    right +
    '</div>'
  );
}
function note(text) {
  return '<p class="rs-soft-note">' + h(text) + '</p>';
}
function empty(text, action = '') {
  return (
    '<div class="rs-blank"><span class="rs-empty-icon">' +
    icon('scope', 23) +
    '</span><div>' +
    h(text) +
    '</div>' +
    action +
    '</div>'
  );
}
function mount(ctx, page) {
  const previous = pageSessions.get(ctx.root);
  previous?.controller.abort();
  const controller = new AbortController();
  const app = { ctx, page, controller, signal: controller.signal };
  pageSessions.set(ctx.root, app);
  return app;
}
function current(app) {
  return (
    pageSessions.get(app.ctx.root) === app && app.ctx.root.querySelector('[data-rs-page="' + app.page + '"]') !== null
  );
}
function on(app, event, handler) {
  app.ctx.root.addEventListener(event, handler, { signal: app.signal });
}
function action(app, fn) {
  on(app, 'click', (e) => {
    const item = e.target.closest?.('[data-rs-act]');
    if (item && app.ctx.root.contains(item)) fn(item.dataset.rsAct, item, e);
  });
  on(app, 'keydown', (e) => {
    const el = e.target.closest?.('svg [data-rs-act]');
    if (el && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      fn(el.dataset.rsAct, el, e);
    }
  });
}
function chartTips(app) {
  function show(e) {
    const mark = e.target.closest?.('[data-rs-tip]');
    if (!mark) return;
    const plot = mark.closest('.rs-plot');
    const tip = plot?.querySelector('.rs-tooltip');
    if (!tip) return;
    tip.textContent = mark.getAttribute('data-rs-tip');
    tip.hidden = false;
    const bounds = plot.getBoundingClientRect(),
      point = mark.getBoundingClientRect();
    const center = point.left + point.width / 2 - bounds.left;
    const pointerX = e.clientX ? e.clientX - bounds.left : center;
    tip.style.left = Math.max(3, Math.min(bounds.width - tip.offsetWidth - 3, pointerX - tip.offsetWidth / 2)) + 'px';
    const top = point.top - bounds.top;
    tip.style.top =
      (top > tip.offsetHeight + 8 ? top - tip.offsetHeight - 7 : Math.min(bounds.height - tip.offsetHeight, top + 16)) +
      'px';
  }
  function hide(e) {
    const tip = e.target.closest?.('.rs-plot')?.querySelector('.rs-tooltip');
    if (tip && !e.relatedTarget?.closest?.('[data-rs-tip]')) tip.hidden = true;
  }
  ['pointerover', 'focusin'].forEach((type) => on(app, type, show));
  ['pointerout', 'focusout'].forEach((type) => on(app, type, hide));
}
function missingCompany(app, title) {
  app.ctx.root.innerHTML =
    '<div class="rs" data-rs-page="' +
    app.page +
    '">' +
    mainHead(uiText("Research workspace"), title, uiText("No verified company data yet.")) +
    empty(uiText("Fetch filings from Overview to inspect them here."), button(uiText("Go to overview"), 'overview')) +
    '</div>';
  action(app, (act) => {
    if (act === 'overview') app.ctx.navigate('overview');
  });
}
function sourceDrawer(ctx, company) {
  const entries = Object.entries(company.sources || {});
  ctx.openDetail(
    uiText("Source material"),
    `<div class="rs-drawer"><p>${uiText("Trace each amount and assessment to the filing for the relevant period.")}</p>` +
      (entries.length
        ? entries
            .map(
              ([id, s]) =>
                '<article><strong>' +
                h(s.title || id) +
                '</strong><p>' +
                h([s.period, s.filed_at && `${uiText("Filing")} ` + date(s.filed_at)].filter(Boolean).join(' · ')) +
                '</p>' +
                source(company, id, uiText("View original")) +
                '</article>'
            )
            .join('')
        : note(uiText("No original document linked yet."))) +
      `<p class="rs-foot">${uiText("Retrieved")} ` +
      h(timestamp(company.retrieved_at)) +
      '</p></div>'
  );
}
function evidenceRows(company, items, emptyText) {
  if (!Array.isArray(items) || !items.length) return note(emptyText);
  return (
    '<ul class="rs-evidence-list">' +
    items
      .map((item) => {
        const text = typeof item === 'string' ? item : item?.text || item?.claim || uiText("Description pending.");
        let sources;
        if (Array.isArray(item?.source_ids)) {
          sources = item.source_ids;
        } else if (item?.source_id) {
          sources = [item.source_id];
        } else {
          sources = [];
        }
        const metadata = typeof item === 'object' && item ? [item.kind, item.locator].filter(Boolean).join(' · ') : '';
        return (
          '<li>' +
          h(text) +
          (metadata ? '<small class="rs-evidence-meta">' + h(metadata) + '</small>' : '') +
          (sources.length
            ? '<div class="rs-evidence-links">' +
              sources.map((id) => source(company, id, uiText("View evidence"))).join('') +
              '</div>'
            : '') +
          '</li>'
        );
      })
      .join('') +
    '</ul>'
  );
}
function evidencePanel(company, data, kind) {
  if (!data) return empty(uiText("Select a node or link to inspect the evidence."));
  return (
    '<div class="rs-detail-heading"><div class="rs-chip rs-chip-sage">' +
    h(kind) +
    '</div><h3>' +
    h(data.label || data.title || uiText("Research evidence")) +
    '</h3>' +
    (data.detail ? '<p>' + h(data.detail) + '</p>' : '') +
    `</div><div class="rs-evidence-grid"><section><h4><i class="rs-square rs-pos"></i>${uiText("Supporting evidence")}</h4>` +
    evidenceRows(company, data.evidence, uiText("No supporting evidence recorded.")) +
    `</section><section><h4><i class="rs-square rs-neg"></i>${uiText("Counterevidence and risks")}</h4>` +
    evidenceRows(company, data.counterevidence, uiText("No verifiable counterevidence recorded.")) +
    '</section></div><div class="rs-condition">' +
    icon('scope', 17) +
    `<div><strong>${uiText("Conditions")}</strong><p>` +
    h(data.condition || uiText("Conditions pending.")) +
    '</p></div></div>'
  );
}
function tableWrap(headings, body, caption = '') {
  return (
    '<div class="rs-table-wrap" tabindex="0" role="region" aria-label="' +
    h(caption || uiText("Data table")) +
    '"><table>' +
    (caption ? '<caption class="rs-sr">' + h(caption) + '</caption>' : '') +
    '<thead><tr>' +
    headings.map((x) => '<th scope="col">' + h(x) + '</th>').join('') +
    '</tr></thead><tbody>' +
    body +
    '</tbody></table></div>'
  );
}
function expandTable(title, body) {
  return (
    '<details class="rs-table-disclosure"><summary>' +
    icon('table', 15) +
    h(title) +
    icon('expand', 16) +
    '</summary>' +
    body +
    '</details>'
  );
}
function primaryPath(nodes, edges) {
  const byId = new Map(nodes.map((n, i) => [String(n.id), i]));
  const scores = new Map();
  function pathFrom(ix, visited) {
    if (visited.has(ix)) return [];
    if (scores.has(ix)) return scores.get(ix);
    const onward = edges.filter((e) => String(e.from) === String(nodes[ix].id) && byId.has(String(e.to)));
    const nextVisited = new Set(visited).add(ix);
    const continuations = onward.map((edge) => pathFrom(byId.get(String(edge.to)), nextVisited));
    const longest = continuations.sort((a, b) => b.length - a.length)[0] || [];
    const path = [ix, ...longest];
    scores.set(ix, path);
    return path;
  }
  return new Set(nodes.map((_, i) => pathFrom(i, new Set())).sort((a, b) => b.length - a.length)[0] || []);
}
export function renderMap(ctx) {
  const app = mount(ctx, 'map'),
    company = ctx.state.company;
  if (!company) return missingCompany(app, uiText("Opportunity map"));
  const nodes = company.graph?.nodes || [],
    edges = company.graph?.edges || [];
  const stageIcons = ['branch', 'stack', 'cycle', 'firm'];
  const byId = new Map(nodes.map((n, i) => [String(n.id), i]));
  const main = primaryPath(nodes, edges);
  let simple = window.matchMedia('(max-width: 730px)').matches && main.size > 0 && main.size < nodes.length,
    selected = { kind: 'n', ix: 0 };
  const count = nodes.length + ` ${uiText("nodes ·")} ` + edges.length + ` ${uiText("links")}`;
  const period = dateRange(company.years || []);
  ctx.root.innerHTML =
    '<div class="rs" data-rs-page="map">' +
    mainHead(
      `${uiText("Driver analysis ·")} ` + company.ticker,
      uiText("Opportunity map"),
      uiText("Follow the causal links to examine how a change affects profits."),
      button(uiText("Source material"), 'sources', 'book')
    ) +
    sourceStatus(ctx) +
    '<section class="rs-card rs-map-card">' +
    cardHead(
      company.graph?.title || uiText("Which changes affect business profits?"),
      researchText(company.name) + ' · ' + count,
      nodes.length > main.size
        ? `<div class="rs-segment" role="group" aria-label="${uiText("Graph scope")}"><button type="button" data-rs-act="full" aria-pressed="true">${uiText("Full graph")}</button><button type="button" data-rs-act="simple" aria-pressed="false">${uiText("Main path")}</button></div>`
        : `<span class="rs-chip">${uiText("Qualitative link")}</span>`
    ) +
    `<div class="rs-map-host"></div><span class="rs-sr rs-map-announcement" role="status" aria-live="polite"></span><div class="rs-chart-foot"><span>${uiText("Arrows indicate hypothesised effects ·")} ` +
    h(company.graph?.period || period) +
    '</span>' +
    factsSource(company, (company.years || []).slice(-1)) +
    `<span>${uiText("See the evidence below for sources")}</span></div></section>` +
    `<section id="rs-map-detail" class="rs-card rs-map-detail" aria-label="${uiText("Evidence for the selected node or link")}"></section></div>`;
  const host = ctx.root.querySelector('.rs-map-host'),
    detail = ctx.root.querySelector('.rs-map-detail');
  function drawNetwork() {
    if (!nodes.length) {
      host.innerHTML = empty(uiText("No linked business drivers yet."));
      detail.innerHTML = '';
      return;
    }
    const indices = nodes.map((_, i) => i).filter((i) => !simple || main.has(i));
    const grouped = stages.map((s) => indices.filter((i) => nodes[i].stage === s));
    const others = indices.filter((i) => !stages.includes(nodes[i].stage));
    if (others.length) grouped.push(others);
    const names = [...stages.map(researchText), ...(others.length ? [uiText("Other")] : [])],
      lanes = grouped.length;
    const visibleEdges = edges
      .map((e, i) => [e, i, byId.get(String(e.from)), byId.get(String(e.to))])
      .filter(([, , a, b]) => indices.includes(a) && indices.includes(b));
    const maxRows = Math.max(1, ...grouped.map((g) => g.length)),
      height = Math.max(164, maxRows * 108 + 20);
    const positions = new Map(),
      boxWidth = (1000 / lanes) * 0.8;
    grouped.forEach((group, stage) =>
      group.forEach((idx, row) => {
        positions.set(idx, {
          x: ((stage + 0.5) * 1000) / lanes,
          y: height / 2 + (row - (group.length - 1) / 2) * 108,
          stage,
        });
      })
    );
    const visibleEdge = new Set(visibleEdges.map((e) => e[1]));
    if (
      (selected.kind === 'n' && !positions.has(selected.ix)) ||
      (selected.kind === 'e' && !visibleEdge.has(selected.ix))
    )
      selected = { kind: 'n', ix: indices[0] };
    function nodeButton(ix, stage, style = '') {
      const node = nodes[ix];
      return (
        '<button type="button" class="rs-network-node rs-stage-' +
        stage +
        '" data-rs-act="choose" aria-controls="rs-map-detail" data-rs-token="n' +
        ix +
        '" aria-pressed="false"' +
        (style ? ' style="' + style + '"' : '') +
        '>' +
        icon(stageIcons[stage] || 'scope', 19) +
        '<span>' +
        h(node.label) +
        '</span></button>'
      );
    }
    const columns = names
      .map((name, stage) => '<div class="rs-stage-title rs-stage-' + stage + '"><i></i>' + h(name) + '</div>')
      .join('');
    const paths = visibleEdges
      .map(([edge, ix, from, to]) => {
        const a = positions.get(from),
          b = positions.get(to),
          forward = b.x >= a.x ? 1 : -1;
        const x1 = a.x + (forward * boxWidth) / 2,
          x2 = b.x - (forward * boxWidth) / 2,
          mid = (x1 + x2) / 2;
        const d = 'M ' + x1 + ' ' + a.y + ' C ' + mid + ' ' + a.y + ' ' + mid + ' ' + b.y + ' ' + x2 + ' ' + b.y;
        return (
          '<g class="rs-network-edge" role="button" tabindex="0" data-rs-act="choose" aria-controls="rs-map-detail" data-rs-token="e' +
          ix +
          '" data-from="n' +
          from +
          '" data-to="n' +
          to +
          '" aria-label="' +
          h(uiText("links,") + researchText(nodes[from].label) + ` ${uiText("to")} ` + researchText(nodes[to].label) + (locale === 'zh-CN' ? '，' : ', ') + researchText(edge.label)) +
          '" aria-pressed="false"><title>' +
          h(researchText(edge.label)) +
          '</title><path class="rs-edge-hit" d="' +
          d +
          '"/><path class="rs-edge-line" d="' +
          d +
          '"/><circle class="rs-edge-mid" cx="' +
          mid +
          '" cy="' +
          (a.y + b.y) / 2 +
          '" r="3.6"/></g>'
        );
      })
      .join('');
    const buttons = indices
      .map((ix) => {
        const p = positions.get(ix);
        return nodeButton(
          ix,
          p.stage,
          'left:' + (p.x - boxWidth / 2) / 10 + '%;top:' + p.y + 'px;width:' + boxWidth / 10 + '%'
        );
      })
      .join('');
    const mobile = grouped
      .map((group, stage) => {
        if (!group.length) return '';
        const connections = visibleEdges.filter(([, , from]) => group.includes(from));
        return (
          '<div class="rs-mobile-stage"><div class="rs-stage-title rs-stage-' +
          stage +
          '"><i></i>' +
          h(names[stage]) +
          '</div><div class="rs-mobile-nodes">' +
          group.map((ix) => nodeButton(ix, stage)).join('') +
          '</div>' +
          (connections.length
            ? '<div class="rs-mobile-edges">' +
              connections
                .map(
                  ([edge, ix, from, to]) =>
                    '<button type="button" class="rs-mobile-edge" data-rs-act="choose" aria-controls="rs-map-detail" data-rs-token="e' +
                    ix +
                    '" data-from="n' +
                    from +
                    '" data-to="n' +
                    to +
                    '" aria-pressed="false">' +
                    icon('link', 14) +
                    '<span>' +
                    h(researchText(edge.label)) +
                    '<small>' +
                    h(researchText(nodes[from].label) + ' → ' + researchText(nodes[to].label)) +
                    '</small></span></button>'
                )
                .join('') +
              '</div>'
            : '') +
          '</div>'
        );
      })
      .join('');
    host.innerHTML =
      '<div class="rs-network-outer"><div class="rs-stage-titles" style="--rs-count:' +
      lanes +
      '">' +
      columns +
      '</div><div class="rs-network-board" style="height:' +
      height +
      'px;--rs-count:' +
      lanes +
      `"><svg aria-label="${uiText("Causal link")}" class="rs-network-lines" width="100%" height="100%" viewBox="0 0 1000 ` +
      height +
      '" preserveAspectRatio="none"><defs><marker id="rs-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="m2 2 6 3-6 3" fill="none" stroke="#738d79" stroke-linecap="round"/></marker></defs>' +
      paths +
      '</svg>' +
      buttons +
      '</div></div><div class="rs-mobile-map">' +
      mobile +
      '</div>';
    if (ctx.root.querySelector('[data-rs-act="full"]')) {
      ctx.root.querySelector('[data-rs-act="full"]').setAttribute('aria-pressed', String(!simple));
      ctx.root.querySelector('[data-rs-act="simple"]').setAttribute('aria-pressed', String(simple));
    }
    showSelected(false);
  }
  function showSelected(announce) {
    const token = selected.kind + selected.ix;
    const item = selected.kind === 'n' ? nodes[selected.ix] : edges[selected.ix];
    if (!item) return;
    for (const el of host.querySelectorAll('[data-rs-token]')) {
      el.setAttribute('aria-pressed', String(el.dataset.rsToken === token));
      el.classList.toggle('rs-connected', el.dataset.from === token || el.dataset.to === token);
    }
    const kind =
      selected.kind === 'n'
        ? researchText(item.stage) + ` ${uiText("· Node evidence")}`
        : `${uiText("Link evidence ·")} ` +
          (nodes[byId.get(String(item.from))]?.label || '') +
          ' → ' +
          (nodes[byId.get(String(item.to))]?.label || '');
    detail.innerHTML = evidencePanel(company, item, kind) + button(uiText("Back to graph"), 'mapback', 'branch', 'rs-map-back');
    if (announce)
      ctx.root.querySelector('.rs-map-announcement').textContent =
        uiText("Expanded") + " " + (selected.kind === 'n' ? uiText("Node") : uiText("Link")) + ' “' + researchText(item.label) + uiText("” — evidence, counterevidence and conditions.");
    if (announce && window.matchMedia('(max-width: 730px)').matches) {
      detail.setAttribute('tabindex', '-1');
      detail.focus({ preventScroll: true });
      detail.scrollIntoView({ behavior: 'instant', block: 'start' });
    }
  }
  drawNetwork();
  action(app, (act, el) => {
    if (act === 'sources') return sourceDrawer(ctx, company);
    if (act === 'mapback') {
      const active = [...host.querySelectorAll('[aria-pressed="true"]')].find((node) => node.getClientRects().length);
      active?.focus({ preventScroll: true });
      active?.scrollIntoView({ block: 'center' });
      return;
    }
    if (act === 'full' || act === 'simple') {
      simple = act === 'simple';
      drawNetwork();
    }
    if (act === 'choose') {
      const token = el.dataset.rsToken;
      selected = { kind: token[0], ix: Number(token.slice(1)) };
      showSelected(true);
    }
  });
}

function tickSize(span) {
  if (!(span > 0)) return 1;

  const roughStep = span / 4;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const normalizedStep = roughStep / magnitude;

  let multiple;
  if (normalizedStep <= 1) multiple = 1;
  else if (normalizedStep <= 2) multiple = 2;
  else if (normalizedStep <= 2.5) multiple = 2.5;
  else if (normalizedStep <= 5) multiple = 5;
  else multiple = 10;
  return multiple * magnitude;
}

function plottedSeries(spec, containerWidth) {
  const width = Math.max(260, Math.floor(containerWidth || 640));
  const height = width < 430 ? 222 : 242;
  const list = spec.series.flatMap((s) => s.values.filter(finite));
  if (!list.length) return empty(uiText("No chart data for this period."));
  const rawMax = Math.max(0, ...list),
    rawMin = Math.min(0, ...list);
  const step = tickSize(rawMax - rawMin),
    min = Math.floor(rawMin / step) * step,
    max = Math.max(min + step, Math.ceil(rawMax / step) * step);
  const pad = { l: Math.max(41, String(Math.round(Math.abs(max))).length * 7 + 14), r: 18, t: 20, b: 30 };
  const chartW = width - pad.l - pad.r,
    chartH = height - pad.t - pad.b;
  const x = (i) => pad.l + ((i + 0.5) * chartW) / spec.years.length;
  const y = (v) => pad.t + ((max - v) / (max - min)) * chartH;
  const baseline = y(0),
    barWidth = Math.min(48, (chartW / spec.years.length) * 0.5);
  let grid = '';
  for (let value = min, i = 0; value <= max + step * 0.0001 && i < 12; value += step, i++) {
    grid +=
      '<line x1="' +
      pad.l +
      '" y1="' +
      y(value) +
      '" x2="' +
      (width - pad.r) +
      '" y2="' +
      y(value) +
      '" class="' +
      (Math.abs(value) < step * 0.001 ? 'rs-zero' : 'rs-gridline') +
      '"/><text x="' +
      (pad.l - 8) +
      '" y="' +
      (y(value) + 4) +
      '" text-anchor="end">' +
      h(num(value)) +
      '</text>';
  }
  const yearLabels = spec.years
    .map((yr, i) => {
      const stride = Math.max(1, Math.ceil(spec.years.length / Math.max(3, Math.floor(chartW / 45))));
      return i === 0 || i === spec.years.length - 1 || i % stride === 0
        ? '<text x="' + x(i) + '" y="' + (height - 5) + '" text-anchor="middle">' + h(yr) + '</text>'
        : '';
    })
    .join('');
  function markAttrs(series, index, value) {
    const tip = spec.years[index] + ' · ' + series.label + ' ' + num(value) + ' ' + spec.unit;
    return (
      ' tabindex="0" role="button" aria-label="' +
      h(tip + uiText(", view methodology")) +
      '" data-rs-act="' +
      h(spec.action) +
      '" data-rs-i="' +
      index +
      '" data-rs-key="' +
      h(series.key) +
      '" data-rs-tip="' +
      h(tip) +
      '"><title>' +
      h(tip) +
      '</title>'
    );
  }
  const art = spec.series
    .map((s, si) => {
      const colour = s.colour || seriesColours[si % seriesColours.length];
      if (s.type === 'bar') {
        return s.values
          .map((v, i) =>
            !finite(v)
              ? ''
              : '<g class="rs-chart-point"' +
                markAttrs(s, i, v) +
                '<rect x="' +
                (x(i) - barWidth / 2) +
                '" y="' +
                Math.min(baseline, y(v)) +
                '" width="' +
                barWidth +
                '" height="' +
                Math.max(v === 0 ? 1 : 0, Math.abs(y(v) - baseline)) +
                '" rx="3" fill="' +
                colour +
                '" opacity=".81"/><rect x="' +
                (x(i) - barWidth / 2 - 2) +
                '" y="' +
                (Math.min(baseline, y(v)) - 4) +
                '" width="' +
                (barWidth + 4) +
                '" height="' +
                Math.max(12, Math.abs(y(v) - baseline) + 8) +
                '" fill="transparent"/></g>'
          )
          .join('');
      }
      let draw = '',
        previous = false;
      s.values.forEach((v, i) => {
        if (!finite(v)) {
          previous = false;
          return;
        }
        draw += (previous ? ' L' : ' M') + x(i) + ',' + y(v);
        previous = true;
      });
      return (
        '<path d="' +
        draw +
        '" fill="none" stroke="' +
        colour +
        '" stroke-linejoin="round" stroke-width="2.4"/>' +
        s.values
          .map((v, i) =>
            !finite(v)
              ? ''
              : '<g class="rs-chart-point"' +
                markAttrs(s, i, v) +
                '<circle cx="' +
                x(i) +
                '" cy="' +
                y(v) +
                '" r="4" fill="#fffefa" stroke="' +
                colour +
                '" stroke-width="2.2"/><circle cx="' +
                x(i) +
                '" cy="' +
                y(v) +
                '" r="12" fill="transparent"/></g>'
          )
          .join('')
      );
    })
    .join('');
  return (
    '<svg class="rs-series-svg" viewBox="0 0 ' +
    width +
    ' ' +
    height +
    '" width="100%" height="' +
    height +
    '" role="group" aria-label="' +
    h(spec.question + uiText(", unit") + spec.unit) +
    '">' +
    grid +
    yearLabels +
    art +
    '</svg><div role="tooltip" class="rs-tooltip" hidden></div>'
  );
}
function watchPlot(app, container, specFn) {
  if (!container) return;
  let last = -1;
  function update() {
    if (!container.isConnected) {
      observer?.disconnect();
      return;
    }
    const width = Math.round(container.getBoundingClientRect().width);
    if (width > 0 && width !== last) {
      last = width;
      container.innerHTML = plottedSeries(specFn(), width);
    }
  }
  const observer = 'ResizeObserver' in window ? new ResizeObserver(update) : null;
  observer?.observe(container);
  app.signal.addEventListener('abort', () => observer?.disconnect(), { once: true });
  update();
  return () => {
    last = -1;
    update();
  };
}
function legend(series) {
  return (
    '<div class="rs-legend">' +
    series
      .map(
        (s, i) =>
          '<span><i class="' +
          (s.type === 'bar' ? 'rs-legend-block' : 'rs-legend-line') +
          '" style="--rs-series:' +
          (s.colour || seriesColours[i % seriesColours.length]) +
          '"></i>' +
          h(s.label) +
          '</span>'
      )
      .join('') +
    '</div>'
  );
}
function companyMetric(ctx, years, key) {
  const company = ctx.state.company,
    row = years[years.length - 1],
    previous = years[years.length - 2];
  const value = row?.values?.[key],
    before = previous?.values?.[key];
  const change = finite(value) && finite(before) && before !== 0 ? (value - before) / Math.abs(before) : null;
  return (
    '<button type="button" class="rs-company-metric" data-rs-act="number" data-rs-i="' +
    (years.length - 1) +
    '" data-rs-key="' +
    h(key) +
    '"><span class="rs-metric-label">' +
    h(label(company, key)) +
    icon('source', 14) +
    '</span><span class="rs-metric-number">' +
    yi(value) +
    (finite(value) ? `<small>${uiText("USD 100m")}</small>` : '') +
    '</span><span class="rs-metric-context">' +
    (finite(change) ? `${uiText("YoY")} ` + delta(change, pct) : uiText("Annual change unverified")) +
    '</span></button>'
  );
}
function hypothesisText(item) {
  if (item === null || item === undefined) return '';
  if (typeof item === 'string') {
    return item;
  }
  return item.text || item.claim || '';
}
function hypothesisDetails(company, hyp) {
  return (
    '<div class="rs-drawer"><span class="rs-chip rs-chip-sage">' +
    h((hyp.kind || uiText("Research hypothesis")) + ' · ' + (hyp.status || uiText("Pending validation"))) +
    '</span><h3>' +
    h(hyp.claim || hyp.title) +
    `</h3><article><h4>${uiText("Supporting evidence")}</h4>` +
    evidenceRows(company, hyp.evidence, uiText("Supporting evidence pending.")) +
    `</article><article><h4>${uiText("Counterevidence and limitations")}</h4>` +
    evidenceRows(company, hyp.counterevidence, uiText("Counterevidence pending.")) +
    `</article><dl class="rs-definition"><div><dt>${uiText("Observable metric")}</dt><dd>` +
    h(hyp.indicator || uiText("Not set")) +
    `</dd></div><div><dt>${uiText("Review deadline")}</dt><dd>` +
    h(hyp.deadline || uiText("Not set")) +
    `</dd></div><div><dt>${uiText("Invalidation criteria")}</dt><dd>` +
    h(hyp.invalidation || uiText("Incomplete")) +
    '</dd></div></dl></div>'
  );
}
export function renderCompany(ctx) {
  const app = mount(ctx, 'company'),
    company = ctx.state.company;
  if (!company) return missingCompany(app, uiText("Company research"));
  const years = company.years || [],
    latest = years[years.length - 1],
    hypotheses = company.hypotheses || [];
  const period = dateRange(years),
    modes = [
      { name: uiText("Revenue and profit"), question: uiText("How have revenue and operating profit changed?"), keys: ['revenue', 'operating_income'] },
      { name: uiText("Cash conversion"), question: uiText("Does operating profit translate into cash?"), keys: ['operating_cashflow', 'operating_income'] },
      { name: uiText("Capital investment"), question: uiText("How much cash remains after capital expenditure?"), keys: ['fcf', 'capex'] },
    ];
  let mode = 0;
  let summary =
    typeof company.business_model === 'string'
      ? company.business_model
      : company.business?.summary || company.business_model?.summary || company.summary;
  if (summary && typeof summary !== 'string') summary = '';
  const firm = company.graph?.nodes?.find((n) => n.stage === '企业');
  const mechanism = company.graph?.nodes?.find((n) => n.stage === '利润机制');
  const business = summary || firm?.detail || mechanism?.detail;
  const stageSummary = hypotheses.length ? uiText("Expand any hypothesis to review the original source, counterevidence and invalidation criteria.") : uiText("No core hypotheses saved yet.");
  const matrix = hypotheses
    .map(
      (hyp, i) =>
        '<button type="button" class="rs-matrix-row" data-rs-act="hyp" data-rs-i="' +
        i +
        '"><span class="rs-hyp-title">' +
        h(hyp.title || hyp.claim) +
        `</span><span class="rs-matrix-text"><small>${uiText("Supporting evidence")}</small>` +
        h(hypothesisText(hyp.evidence?.[0]) || uiText("Incomplete")) +
        `</span><span class="rs-matrix-text"><small>${uiText("Counterevidence and limitations")}</small>` +
        h(hypothesisText(hyp.counterevidence?.[0]) || uiText("Incomplete")) +
        '</span><span class="rs-inspect-mark" aria-hidden="true">' +
        icon('book', 16) +
        '</span></button>'
    )
    .join('');
  const timeline = hypotheses
    .map((hyp, i) => ({ hyp, i }))
    .sort((a, b) => String(a.hyp.deadline || '9999').localeCompare(String(b.hyp.deadline || '9999')))
    .map(
      ({ hyp, i }) =>
        '<li><span class="rs-timeline-dot"></span><div><span class="rs-timeline-date">' +
        h(hyp.deadline || uiText("Deadline not set")) +
        '</span><button type="button" data-rs-act="hyp" data-rs-i="' +
        i +
        '">' +
        h(hyp.title || hyp.claim) +
        '</button><p>' +
        h(hyp.indicator || uiText("Observable metric not set.")) +
        '</p></div></li>'
    )
    .join('');
  ctx.root.innerHTML =
    '<div class="rs" data-rs-page="company">' +
    mainHead(
      (researchText(company.name) || uiText("Company profile")) + ' · ' + company.ticker,
      uiText("Company research"),
      uiText("Compare filings, business drivers and counterevidence to record testable assessments."),
      button(uiText("Source material"), 'sources', 'book')
    ) +
    sourceStatus(ctx) +
    '<section class="rs-card rs-company-brief"><div class="rs-brief-top"><div><div class="rs-issuer">' +
    icon('firm', 17) +
    h(company.ticker || uiText("Ticker unverified")) +
    '</div><h2>' +
    h(researchText(company.name)) +
    '</h2></div><span class="rs-chip rs-chip-sage">' +
    (years.length ? uiText("Filings retrieved") : uiText("Disclosures pending")) +
    '</span></div>' +
    (business
      ? `<p class="rs-business-summary"><strong>${uiText("Business model")}</strong> ` +
        h(business) +
        (company.business?.source_id ? ' ' + source(company, company.business.source_id, uiText("Business disclosures")) : '') +
        '</p>'
      : note(uiText("Business model description pending."))) +
    (latest
      ? '<div class="rs-company-metrics">' +
        ['revenue', 'operating_income', 'operating_cashflow'].map((k) => companyMetric(ctx, years, k)).join('') +
        '</div><div class="rs-chart-foot"><span>' +
        h(latest.year) +
        ` ${uiText("Fiscal year · Ended")} ` +
        h(latest.end || company.as_of) +
        ` ${uiText("· Original figures in USD millions")}</span>` +
        factsSource(company, [latest]) +
        '</div>'
      : '') +
    '</section>' +
    '<section class="rs-card rs-financial-card"><div class="rs-card-head"><div><h2 class="rs-chart-question"></h2><p>' +
    h(period) +
    ` ${uiText("· USD 100m")}</p></div><div class="rs-segment" role="group" aria-label="${uiText("Financial perspective")}">` +
    modes
      .map((item, i) => '<button type="button" data-rs-act="mode" data-rs-i="' + i + '">' + h(item.name) + '</button>')
      .join('') +
    `</div></div><div class="rs-financial-inner"><div class="rs-fin-legend"></div><div class="rs-plot rs-fin-plot"></div></div><div class="rs-chart-foot"><span>${uiText("Values use fiscal year ends and converted filing amounts")}</span>` +
    factsSource(company, years) +
    '</div><div class="rs-fin-table"></div></section>' +
    '<section class="rs-card">' +
    cardHead(uiText("Evidence matrix"), stageSummary, '<span class="rs-chip">' + hypotheses.length + ` ${uiText("hypotheses")}</span>`) +
    (matrix
      ? `<div class="rs-matrix"><div class="rs-matrix-head"><span>${uiText("Core hypotheses")}</span><span>${uiText("Supporting evidence")}</span><span>${uiText("Counterevidence and limitations")}</span><span></span></div>` +
        matrix +
        '</div>'
      : empty(uiText("No comparable hypotheses or counterevidence."))) +
    '</section>' +
    '<section class="rs-card">' +
    cardHead(uiText("Hypothesis review timeline"), uiText("Ordered by deadline. Check observable metrics and invalidation criteria.")) +
    (timeline ? '<ol class="rs-timeline">' + timeline + '</ol>' : empty(uiText("Set a metric and deadline to display it here."))) +
    '</section></div>';
  function spec() {
    const item = modes[mode];
    return {
      question: item.question,
      years: years.map((r) => r.year),
      unit: uiText("USD 100m"),
      action: 'number',
      series: item.keys.map((key, i) => ({
        key,
        label: label(company, key),
        type: i ? 'line' : 'bar',
        colour: seriesColours[i],
        values: years.map((r) => (finite(r.values?.[key]) ? r.values[key] / 100 : null)),
      })),
    };
  }
  const redraw = watchPlot(app, ctx.root.querySelector('.rs-fin-plot'), spec);
  function draw() {
    const data = spec();
    ctx.root.querySelector('.rs-chart-question').textContent = data.question;
    ctx.root.querySelector('.rs-fin-legend').innerHTML = legend(data.series);
    for (const el of ctx.root.querySelectorAll('[data-rs-act="mode"]'))
      el.setAttribute('aria-pressed', String(Number(el.dataset.rsI) === mode));
    redraw?.();
    const body = years
      .map(
        (row, i) =>
          '<tr><th scope="row">' +
          h(row.year) +
          '</th>' +
          data.series
            .map(
              (s) =>
                '<td><button type="button" class="rs-number-link" data-rs-act="number" data-rs-i="' +
                i +
                '" data-rs-key="' +
                h(s.key) +
                '">' +
                yi(row.values?.[s.key]) +
                '</button></td>'
            )
            .join('') +
          '</tr>'
      )
      .join('');
    ctx.root.querySelector('.rs-fin-table').innerHTML = expandTable(
      uiText("View values and itemised sources"),
      tableWrap([uiText("Fiscal year"), ...data.series.map((s) => s.label + uiText("(USD 100m)"))], body, uiText("Reporting periods and sources"))
    );
  }
  draw();
  chartTips(app);
  action(app, (act, el) => {
    const i = Number(el.dataset.rsI);
    if (act === 'sources') return sourceDrawer(ctx, company);
    if (act === 'number' && years[i]) return ctx.showNumber(years[i], el.dataset.rsKey);
    if (act === 'hyp' && hypotheses[i])
      return ctx.openDetail(hypotheses[i].title || uiText("Research hypothesis"), hypothesisDetails(company, hypotheses[i]));
    if (act === 'mode') {
      mode = i;
      draw();
    }
  });
}
function forecastYear(flow, index, year) {
  const value = Number(flow?.year);
  if (Number.isInteger(value) && value >= 1900 && value <= 2300) return value;
  if (Number.isInteger(Number(year)) && Number(year) >= 1900) return Number(year) + index + 1;
  return `${uiText("Year")} ` + (index + 1) + ` ${uiText("yr")}`;
}
function valuationBasis(company, v) {
  const basis = v.basis || {};
  const row =
    (company.years || []).find((y) => String(y.year) === String(basis.year)) ||
    company.years?.[company.years.length - 1];
  return { basis, row, text: (basis.year || row?.year || uiText("Unverified")) + ` ${uiText("Base fiscal year")}` };
}
function valuationDetails(company, v) {
  const r = v.base || {},
    { basis, row, text } = valuationBasis(company, v);
  return (
    `<div class="rs-drawer"><span class="rs-chip rs-chip-sage">${uiText("Deterministic model · User assumptions")}</span><h3>${uiText("Value per share")} ` +
    price(r.price) +
    ` ${uiText("USD")}</h3><p>${uiText("Project annual revenue, apply operating margin and tax, then subtract reinvestment to get free cash flow to the firm. Discount at the weighted average cost of capital.")}</p><dl class="rs-definition">` +
    [
      [uiText("Base revenue"), yi(basis.revenue) + ` ${uiText("USD 100m")}`],
      [uiText("PV of forecast cash flows"), yi(r.pv_explicit) + ` ${uiText("USD 100m")}`],
      [uiText("PV of terminal value"), yi(r.pv_terminal) + ` ${uiText("USD 100m")}`],
      [uiText("Enterprise value"), yi(r.enterprise) + ` ${uiText("USD 100m")}`],
      [uiText("Add cash and equivalents"), yi(r.cash) + ` ${uiText("USD 100m")}`],
      [uiText("Add marketable securities"), yi(r.securities) + ` ${uiText("USD 100m")}`],
      [uiText("Subtract interest-bearing debt"), yi(r.debt) + ` ${uiText("USD 100m")}`],
      [uiText("Equity value"), yi(r.equity) + ` ${uiText("USD 100m")}`],
      [uiText("Actual shares at period end"), yi(basis.shares) + ` ${uiText("100m shares")}`],
    ]
      .map(([name, value]) => '<div><dt>' + h(name) + '</dt><dd>' + h(value) + '</dd></div>')
      .join('') +
    `</dl><p>${uiText("Divide equity value by actual shares outstanding. Valuation date is fiscal year end")} ` +
    h(row?.end || company.as_of || uiText("Date unverified")) +
    `${uiText(". The comparison with the reference price omits interim cash flows and discounting. Use the gap only for this scenario.")}</p><p>${uiText("Five-year forecasts and perpetual growth reflect current inputs. Buybacks, dilution from share awards and business changes can affect results.")}</p><div class="rs-foot">` +
    h(text) +
    ' · ' +
    factsSource(company, row ? [row] : []) +
    '</div></div>'
  );
}
function parameterControl(key, input) {
  const [title, min, max, description] = parameterInfo[key];
  const value = finite(input) ? Number((input * 100).toFixed(4)) : '';
  const fill = finite(input) ? Math.max(0, Math.min(100, (100 * (value - min)) / (max - min))) : 0;
  return (
    '<div class="rs-input-block"><div class="rs-input-top"><label for="rs-num-' +
    key +
    '">' +
    h(key === 'wacc' ? uiText("Discount rate (WACC)") : title) +
    '</label><div class="rs-input-number"><input id="rs-num-' +
    key +
    '" aria-describedby="rs-note-' +
    key +
    '" type="number" inputmode="decimal" step="any" min="' +
    min +
    '" max="' +
    max +
    '" value="' +
    value +
    '" data-rs-param="' +
    key +
    '" data-rs-control="number"><span>%</span></div></div><input class="rs-range" type="range" min="' +
    min +
    '" max="' +
    max +
    '" step="0.1" value="' +
    value +
    '" aria-label="' +
    h(title) +
    '" data-rs-param="' +
    key +
    '" data-rs-control="range" style="--rs-fill:' +
    fill +
    '%"><span id="rs-note-' +
    key +
    '" class="rs-sr">' +
    h(description) +
    '</span></div>'
  );
}
function bridgeRows(r) {
  const entries = [
    { label: uiText("PV of explicit forecast"), key: 'pv_explicit', value: r.pv_explicit, type: 'add' },
    { label: uiText("PV of terminal value"), key: 'pv_terminal', value: r.pv_terminal, type: 'add' },
    { label: uiText("Enterprise value"), key: 'enterprise', value: r.enterprise, type: 'total' },
    { label: uiText("Cash and equivalents"), key: 'cash', value: r.cash, type: 'add' },
    { label: uiText("Marketable securities"), key: 'securities', value: r.securities, type: 'add' },
    { label: uiText("Interest-bearing debt"), key: 'debt', value: finite(r.debt) ? -r.debt : null, type: 'subtract' },
    { label: uiText("Equity value"), key: 'equity', value: r.equity, type: 'total' },
  ];
  let cumulative = 0;
  for (const item of entries) {
    if (!finite(item.value)) {
      item.start = null;
      item.end = null;
      cumulative = null;
      continue;
    }
    item.start = item.type === 'total' ? 0 : cumulative;
    // A reported total starts a new running balance after a missing component.
    if (item.type === 'total') {
      item.end = item.value;
    } else if (finite(cumulative)) {
      item.end = cumulative + item.value;
    } else {
      item.end = null;
    }
    cumulative = item.end;
  }
  return entries;
}
function bridgeChart(company, v) {
  const { row, text } = valuationBasis(company, v),
    items = bridgeRows(v.base || {});
  const ends = items.flatMap((item) => [item.start, item.end]).filter(finite),
    min = Math.min(0, ...ends),
    max = Math.max(0, ...ends);
  if (max === min) return empty(uiText("Insufficient data to reconcile values."));
  const rows = items
    .map((item) => {
      const left =
        finite(item.start) && finite(item.end) ? (100 * (Math.min(item.start, item.end) - min)) / (max - min) : null;
      const width = finite(left) ? (100 * Math.abs(item.end - item.start)) / (max - min) : 0;
      return (
        '<button type="button" class="rs-bridge-row rs-bridge-' +
        item.type +
        '" data-rs-act="bridge" data-rs-key="' +
        item.key +
        '"><span>' +
        h(researchText(item.label)) +
        '</span><span class="rs-bridge-track" aria-hidden="true">' +
        (finite(left) ? '<i style="left:' + left + '%;width:' + width + '%"></i>' : '') +
        '</span><strong>' +
        (item.type === 'add' && item.value > 0 ? '+' : '') +
        yi(item.value) +
        '</strong></button>'
      );
    })
    .join('');
  return (
    '<section class="rs-card">' +
    cardHead(uiText("How does enterprise value reconcile to equity value?"), uiText("USD 100m · Adjustments drawn to scale")) +
    '<div class="rs-bridge">' +
    rows +
    '</div><div class="rs-chart-foot"><span>' +
    h(text) +
    ` ${uiText("· Filings and current inputs")}</span>` +
    factsSource(company, row ? [row] : []) +
    '</div></section>'
  );
}
function scenarioComparison(v) {
  const alternatives = v.scenarios || [],
    sizes = alternatives.map((s) => s.result?.price).filter(finite);
  if (!alternatives.length) return empty(uiText("No complete scenarios to compare."));
  const top = Math.max(0, ...sizes),
    bottom = Math.min(0, ...sizes),
    span = Math.max(0.01, top - bottom);
  const rows = alternatives
    .map((s, i) => {
      const value = s.result?.price,
        available = finite(value),
        left = finite(value) ? (100 * (Math.min(0, value) - bottom)) / span : 0,
        width = finite(value) ? (Math.abs(value) / span) * 100 : 0;
      return (
        '<button type="button" class="rs-scenario-row" data-rs-act="preset" data-rs-i="' +
        i +
        '" aria-label="' +
        h(available ? [uiText("Load"), researchText(s.name), uiText("scenario,"), price(value), uiText("USD per share")].join(" ") : researchText(s.name) + uiText("Scenario inputs outside the supported range")) +
        '"' +
        (available ? '' : ` disabled title="${uiText("No valid result for these assumptions")}"`) +
        '><span>' +
        h(researchText(s.name)) +
        '</span><span class="rs-scenario-track" aria-hidden="true"><i class="rs-scenario-' +
        (i % 3) +
        '" style="left:' +
        left +
        '%;width:' +
        width +
        '%"></i></span><strong>' +
        price(value) +
        '</strong></button>'
      );
    })
    .join('');
  const table = alternatives
    .map(
      (s, i) =>
        '<tr><th scope="row"><button type="button" class="rs-number-link" data-rs-act="preset" data-rs-i="' +
        i +
        '"' +
        (finite(s.result?.price) ? '' : ' disabled') +
        '>' +
        h(researchText(s.name)) +
        '</button></th>' +
        ['growth', 'margin', 'wacc', 'terminal'].map((key) => '<td>' + pct(s.inputs?.[key]) + '</td>').join('') +
        '<td>' +
        price(s.result?.price) +
        '</td></tr>'
    )
    .join('');
  return (
    '<div class="rs-scenarios">' +
    rows +
    '</div>' +
    expandTable(
      uiText("Compare scenario inputs"),
      tableWrap([uiText("Scenario"), uiText("Revenue growth"), uiText("Operating margin"), uiText("Discount rate"), uiText("Perpetual growth"), uiText("USD/share")], table, uiText("Compare scenario assumptions"))
    )
  );
}
function sensitivity(v) {
  const heat = v.heatmap,
    rates = heat?.wacc || [],
    growths = heat?.growth || [],
    values = heat?.values || [];
  if (!rates.length || !growths.length) return empty(uiText("No sensitivity matrix available."));
  const numbers = values.flat().filter(finite),
    min = Math.min(...numbers),
    max = Math.max(...numbers);
  const cells = rates
    .map(
      (wacc, i) =>
        '<tr><th scope="row">' +
        pct(wacc) +
        '</th>' +
        growths
          .map((growth, j) => {
            const value = values[i]?.[j];
            if (!finite(value)) return `<td class="rs-heat-na" title="${uiText("Cannot calculate this combination")}">—</td>`;
            const shade = max > min ? Math.max(0, Math.min(1, (value - min) / (max - min))) : 0.5;
            const bg =
              'rgb(' +
              [0, 1, 2]
                .map((k) => Math.round([236, 242, 233][k] + ([44, 94, 72][k] - [236, 242, 233][k]) * shade))
                .join(',') +
              ')';
            const active =
              Math.abs((v.inputs.wacc ?? -10) - wacc) < 0.000001 &&
              Math.abs((v.inputs.terminal ?? -10) - growth) < 0.000001;
            return (
              '<td><button type="button" data-rs-act="heat" data-rs-i="' +
              i +
              '" data-rs-j="' +
              j +
              '" class="rs-heat-cell' +
              (active ? ' rs-heat-active' : '') +
              '" style="background:' +
              bg +
              ';color:' +
              (shade >= 0.64 ? '#fff' : '#142d21') +
              '" aria-label="' +
              h(`${uiText("Discount rate")} ` + pct(wacc) + `${uiText(", perpetual growth")} ` + pct(growth) + `${uiText(", value per share")} ` + price(value) + ` ${uiText("USD")}`) +
              '">' +
              price(value) +
              '</button></td>'
            );
          })
          .join('') +
        '</tr>'
    )
    .join('');
  return (
    `<div class="rs-heat-intro"><span>${uiText("Rows · Discount rate")}</span><span>${uiText("Columns · Perpetual growth")}</span></div><div class="rs-heat-scroll" tabindex="0" role="region" aria-label="${uiText("Per-share valuation sensitivity")}"><table class="rs-heat-table"><thead><tr><th scope="col">${uiText("Discount rate")}</th>` +
    growths.map((g) => '<th scope="col">' + pct(g) + '</th>').join('') +
    '</tr></thead><tbody>' +
    cells +
    `</tbody></table></div><div class="rs-heat-legend"><span>${uiText("Low")}</span><i></i><span>${uiText("High")}</span><span>${uiText("Border indicates current inputs")}</span></div>`
  );
}
function forecastSpec(v) {
  const flows = v.base?.flows || [],
    year = v.basis?.year;
  return {
    years: flows.map((f, i) => forecastYear(f, i, year)),
    unit: uiText("USD 100m"),
    question: uiText("How are cash flows discounted?"),
    action: 'forecast',
    series: [
      {
        key: 'fcff',
        type: 'bar',
        colour: seriesColours[0],
        label: uiText("Free cash flow to the firm"),
        values: flows.map((f) => (finite(f.fcff) ? f.fcff / 100 : null)),
      },
      {
        key: 'pv',
        type: 'line',
        colour: seriesColours[1],
        label: uiText("Discounted value"),
        values: flows.map((f) => (finite(f.pv) ? f.pv / 100 : null)),
      },
    ],
  };
}
function challengeHistory(company, challenge) {
  const years = company.years || [];
  const start = years.find((row) => String(row.year) === String(challenge.history_start));
  const end = years.find((row) => String(row.year) === String(challenge.history_end));
  return { start, end, period: start && end ? 'FY' + start.year + '–FY' + end.year : uiText("Historical period unverified") };
}

function challengeCaseTable(challenge, key) {
  const discount = key === 'discount';
  const cases = discount ? challenge.implied_by_discount : challenge.implied_by_margin;
  const dimension = discount ? uiText("Discount rate") : uiText("Operating margin");
  const title = uiText("Adjust") + dimension + uiText("— what growth is required?");
  if (!Array.isArray(cases) || !cases.length)
    return (
      '<details class="rs-check-disclosure"><summary>' +
      title +
      '</summary>' +
      note(uiText("No conditional results available.")) +
      '</details>'
    );
  const body = cases
    .map(
      (item, i) =>
        '<tr><th scope="row">' +
        h(pct(item?.[key])) +
        '</th><td>' +
        (finite(item?.growth)
          ? '<button class="rs-number-link" data-rs-act="challenge-case" data-rs-key="' +
            key +
            '" data-rs-i="' +
            i +
            '" type="button">' +
            h(pct(item.growth)) +
            '</button>'
          : uiText("No solution")) +
        '</td></tr>',
    )
    .join('');
  return (
    '<details class="rs-check-disclosure"><summary>' +
    title +
    '</summary><div class="rs-check-table">' +
    tableWrap([dimension, uiText("Required annual revenue growth")], body, dimension + uiText("and implied five-year revenue growth")) +
    '</div></details>'
  );
}

function challengeCard(company, v, quote) {
  const c = v.challenge;
  const title = cardHead(uiText("How does implied growth compare with historical growth?"), uiText("Compare realised growth, the current assumption and five-year growth implied by the reference price."));
  if (!c)
    return (
      '<section class="rs-card rs-challenge">' + title + note(uiText("No verified historical or conditional comparisons for this valuation.")) + '</section>'
    );
  const { period } = challengeHistory(company, c);
  const current = v.reverse?.growth;
  const rows = [
    {
      name: uiText("Historical revenue CAGR"),
      caption: period + ` ${uiText("· Reported figures")}`,
      rate: c.history_cagr,
      action: 'challenge-history',
      tone: 'history',
    },
    {
      name: uiText("Current revenue growth assumption"),
      caption: uiText("Next five years · Model input"),
      rate: c.assumption_growth,
      action: 'challenge-assumption',
      tone: 'assumption',
    },
    { name: uiText("Growth implied by reference price"), caption: uiText("Next five years · Reverse calculation"), rate: current, action: 'reverse', tone: 'implied' },
  ];
  const rates = rows.map((row) => row.rate).filter(finite);
  const low = Math.min(0, ...rates),
    high = Math.max(0, ...rates),
    width = high - low || 1;
  const zero = (100 * -low) / width;
  const summary = rows
    .map((row) => {
      const start = finite(row.rate) ? (100 * (Math.min(row.rate, 0) - low)) / width : 0;
      const length = finite(row.rate) ? (100 * Math.abs(row.rate)) / width : 0;
      const display = finite(row.rate)
        ? pct(row.rate)
        : row.tone === 'implied'
          ? finite(v.inputs?.reference_price)
            ? uiText("No solution")
            : uiText("Awaiting input")
          : uiText("Missing");
      return (
        '<button type="button" class="rs-check-bar rs-check-' +
        row.tone +
        '" data-rs-act="' +
        row.action +
        '"><span class="rs-check-caption"><b>' +
        row.name +
        '</b><small>' +
        h(row.caption) +
        '</small></span><span class="rs-check-track" aria-hidden="true"><i style="left:' +
        start +
        '%;width:' +
        length +
        '%"></i><u style="left:' +
        zero +
        '%"></u></span><strong>' +
        h(display) +
        '</strong></button>'
      );
    })
    .join('');
  const observed = Array.isArray(c.annual_growth) ? c.annual_growth : [];
  const historicalRows = observed
    .map(
      (r, i) =>
        '<tr><th scope="row">FY' +
        h(r.year) +
        '</th><td>' +
        (finite(r.growth)
          ? '<button type="button" class="rs-number-link" data-rs-act="challenge-year" data-rs-i="' +
            i +
            '">' +
            h(pct(r.growth)) +
            '</button>'
          : uiText("Missing")) +
        '</td></tr>',
    )
    .join('');
  const actualQuote =
    finite(v.inputs?.reference_price) && quote && !quote.stale && quote.price === v.inputs.reference_price;
  const quoteText = actualQuote ? uiText("Reference close") : uiText("User reference price");
  const quoteDate = actualQuote ? c.reference_date || quote.date : '';
  const premise = finite(v.inputs?.reference_price)
    ? quoteText + ' ' + price(v.inputs.reference_price) + ` ${uiText("USD/share")}`
    : uiText("Reference price needed");
  const gap = finite(current) && finite(c.history_cagr) ? current - c.history_cagr : null;
  const comparison = finite(gap)
    ? Math.abs(gap) < 0.00005
      ? uiText("Implied growth is close to historical CAGR.")
      : uiText("Implied growth") + (gap > 0 ? uiText("above") : uiText("below")) + `${uiText("historical CAGR")} ` + num(Math.abs(gap) * 100) + ` ${uiText("percentage points.")}`
    : v.reverse?.note || uiText("Reference price or comparable history missing. The growth gap is unknown.");
  const scale = finite(current) ? `${uiText("At this rate, year-five revenue would be about")} ` + num((1 + current) ** 5) + ` ${uiText("times base revenue.")}` : '';
  const filing = [
    c.filed_at ? link(c.source_url, `${uiText("Filing date")} ` + date(c.filed_at)) : '',
    c.filing_accepted_at ? link(c.filing_source || c.source_url, `${uiText("Accepted")} ` + timestamp(c.filing_accepted_at)) : '',
  ].filter(Boolean);
  const earningsSource = Object.values(company.sources || {}).find(
    (s) => s.kind === '管理层公告' && (!c.earnings_at || s.filed_at === date(c.earnings_at)),
  );
  const dates = [
    [uiText("Year ended"), c.period_end ? date(c.period_end) : uiText("Unverified"), c.source_url],
    [uiText("Earnings release"), c.earnings_at ? timestamp(c.earnings_at) : uiText("Unverified"), c.earnings_source || earningsSource?.url],
    [uiText("Regulatory filing"), uiText("Unverified"), null, filing],
    [
      uiText("Reference price"),
      quoteDate
        ? date(quoteDate) + ` ${uiText("· Close")}`
        : finite(v.inputs?.reference_price)
          ? uiText("User input · No trading date specified")
          : uiText("Awaiting input"),
      actualQuote ? quote.source_url : null,
    ],
    [uiText("Research check"), c.research_at ? timestamp(c.research_at) : uiText("Unverified"), null],
  ]
    .map(([label, value, url, parts]) => {
      const detail = parts?.length
        ? parts.map((part) => '<span class="rs-check-date-item">' + part + '</span>').join(' ')
        : link(url, value);
      return '<dt>' + h(label) + '</dt><dd>' + detail + '</dd>';
    })
    .join('');
  const inverseRate = finite(c.implied_discount_at_growth)
    ? `<button type="button" class="rs-check-inverse rs-number-link" data-rs-act="challenge-inverse">${uiText("At fixed annual growth of")} ` +
      h(pct(c.assumption_growth)) +
      ` ${uiText(", the discount rate matching this price is")} ` +
      h(pct(c.implied_discount_at_growth)) +
      '</button>'
    : `<p class="rs-check-inverse">${uiText("No implied discount rate at current revenue growth.")}</p>`;
  return (
    '<section class="rs-card rs-challenge" id="reverse-challenge">' +
    title +
    '<div class="rs-check-core"><p class="rs-check-premise">' +
    h(premise) +
    (quoteDate ? '<time datetime="' + h(date(quoteDate)) + '">（' + h(date(quoteDate)) + '）</time>' : '') +
    ` ${uiText("· Discount rate")} ` +
    h(pct(v.inputs?.wacc)) +
    ` ${uiText("· Operating margin")} ` +
    h(pct(v.inputs?.margin)) +
    '</p><div class="rs-check-bars">' +
    summary +
    '</div><p class="rs-check-insight">' +
    h(comparison + scale) +
    '</p>' +
    inverseRate +
    '</div>' +
    `<details class="rs-check-disclosure"><summary>${uiText("Annual revenue growth and filing evidence")}</summary>` +
    (historicalRows
      ? '<div class="rs-check-table">' +
        tableWrap([uiText("Fiscal year"), uiText("Realised revenue growth YoY")], historicalRows, uiText("Historical revenue growth YoY")) +
        '</div>'
      : note(uiText("No comparable annual records."))) +
    '</details>' +
    challengeCaseTable(c, 'discount') +
    challengeCaseTable(c, 'margin') +
    `<details class="rs-check-disclosure"><summary>${uiText("What might the model and the market miss?")}</summary><div class="rs-check-questions">` +
    `<article><h3>${uiText("Model limitations")}</h3><p>${uiText("Consolidated revenue and fixed margins may misstate the effect of the services mix. Check annual device revenue, services revenue and services gross profit.")}</p>` +
    `<p>${uiText("Reinvestment rates and share counts may change. Compare cash flow, equity compensation and buybacks with shares outstanding.")}</p></article>` +
    `<article><h3>${uiText("Potential market bias")}</h3><p>${uiText("If the price relies on sustained recent growth, longer device replacement cycles or slower services growth could undermine that assumption.")}</p>` +
    `<p>${uiText("If the price relies on high long-term margins or a lower risk premium, test distribution rules, service costs and growth required at higher discount rates.")}</p></article></div></details>` +
    `<details class="rs-check-disclosure"><summary>${uiText("When was this information available?")}</summary><dl class="rs-check-dates">` +
    dates +
    `</dl><p class="rs-check-timing">${uiText("Discounted to fiscal year end. Operating results appear in earnings releases and filings. The reference close and research review each have their own dates.")}</p></details>` +
    `<div class="rs-chart-foot"><span>${uiText("Unit % ·")} ` +
    h(period) +
    ` ${uiText("and next five years")}</span>` +
    link(c.source_url || company.sources?.[company.years?.at(-1)?.source_id]?.url, uiText("Original annual report")) +
    (actualQuote ? ' ' + link(quote.source_url, uiText("Closing price")) : '') +
    '</div></section>'
  );
}

function explainChallenge(ctx, company, v, act, el) {
  const c = v.challenge;
  if (!c) return;
  const { start, end, period } = challengeHistory(company, c);
  if (act === 'challenge-history' || act === 'challenge-year') {
    const annual = act === 'challenge-year';
    const record = annual ? c.annual_growth?.[Number(el.dataset.rsI)] : null;
    const first = annual ? company.years?.find((r) => r.year === Number(record?.year) - 1) : start;
    const last = annual ? company.years?.find((r) => r.year === Number(record?.year)) : end;
    const value = annual ? record?.growth : c.history_cagr;
    const intervals = last?.year - first?.year;
    const formula =
      finite(value) && finite(first?.values?.revenue) && finite(last?.values?.revenue) && intervals > 0
        ? '<p>（' + h(num(last.values.revenue)) + ' ÷ ' + h(num(first.values.revenue)) + '）' +
          (annual ? '' : '<sup>1/' + h(intervals) + '</sup>') + ' − 1 = ' + h(pct(value)) + '</p>'
        : '';
    const facts = [first, last]
      .filter(Boolean)
      .map(
        (r) =>
          '<p>FY' +
          h(r.year) +
          ` ${uiText("Operating revenue")} ` +
          h(num(r.values?.revenue)) +
          ` ${uiText("USD millions ·")} ` +
          link(r.provenance?.revenue?.url || company.sources?.[r.source_id]?.url, uiText("Source for this period")) +
          '</p>',
      )
      .join('');
    return ctx.openDetail(
      annual ? uiText("Realised revenue growth YoY") : uiText("Historical revenue CAGR"),
      '<div class="rs-drawer"><strong>' +
        h(pct(value)) +
        '</strong><p>' +
        (annual
          ? uiText("Annual growth equals this fiscal year’s revenue divided by last year’s revenue, minus one.")
          : `${uiText("Filing period")} ` + h(period) + uiText(". Convert revenue growth over the period to an annual compound rate.")) +
        '</p>' +
        formula +
        facts +
        '</div>',
    );
  }
  if (act === 'challenge-inverse')
    return ctx.openDetail(
      uiText("Implied discount rate at fixed growth"),
      '<div class="rs-drawer"><strong>' +
        h(pct(c.implied_discount_at_growth)) +
        `</strong><p>${uiText("Revenue grows annually by")} ` +
        h(pct(c.assumption_growth)) +
        `${uiText(". Hold other operating and perpetual assumptions constant. Find the WACC that yields")} ` +
        h(price(v.inputs?.reference_price)) +
        ` ${uiText("USD per share. Current scenario WACC")} ` +
        h(pct(c.assumption_discount)) +
        '。</p></div>',
    );
  if (act === 'challenge-assumption')
    return ctx.openDetail(
      uiText("Current revenue growth assumption"),
      '<div class="rs-drawer"><strong>' +
        h(pct(c.assumption_growth)) +
        `</strong><p>${uiText("This is the assumed constant annual growth over five years. Changing it recalculates cash flows, per-share value and the comparison.")}</p></div>`,
    );
  const discount = el.dataset.rsKey === 'discount',
    row = (discount ? c.implied_by_discount : c.implied_by_margin)?.[Number(el.dataset.rsI)];
  if (!row) return;
  ctx.openDetail(
    uiText("Implied growth under different conditions"),
    '<div class="rs-drawer"><strong>' +
      h(pct(row.growth)) +
      `</strong><p>${uiText("Set")}` +
      (discount ? uiText("Discount rate") : uiText("Operating margin")) +
      `${uiText("at")} ` +
      h(pct(discount ? row.discount : row.margin)) +
      `${uiText("and hold other inputs constant. Solve for the growth rate matching")} ` +
      h(price(v.inputs?.reference_price)) +
      ` ${uiText("USD/share over five years.")}</p></div>`,
  );
}

function labResults(company, v, quote) {
  const r = v.base || {},
    flows = r.flows || [],
    { row, text } = valuationBasis(company, v);
  const limit = finite(r.terminal_share) ? `${uiText("Terminal value contribution")} ` + pct(r.terminal_share) : uiText("Terminal contribution pending");
  const table = flows
    .map(
      (f, i) =>
        '<tr><th scope="row">' +
        h(forecastYear(f, i, v.basis?.year)) +
        '</th>' +
        ['revenue', 'nopat', 'reinvestment', 'fcff', 'pv']
          .map(
            (key) =>
              '<td><button type="button" class="rs-number-link" data-rs-act="forecast" data-rs-i="' +
              i +
              '" data-rs-key="' +
              key +
              '">' +
              yi(f[key]) +
              '</button></td>'
          )
          .join('') +
        '</tr>'
    )
    .join('');
  return (
    '<div class="rs-valued-hero"><div><span class="rs-v-hero-label">' +
    icon('scope', 16) +
    `${uiText("Current scenario · Value per share")}</span><button type="button" data-rs-act="value" class="rs-price">` +
    price(r.price) +
    `<small>${uiText("USD/share")}</small></button><p>` +
    h(text) +
    ` ${uiText("· Five-year FCFF forecast")}</p></div><div class="rs-hero-facts"><span>${uiText("Enterprise value")}</span><button type="button" data-rs-act="value">` +
    yi(r.enterprise) +
    ` <small>${uiText("USD 100m")}</small></button><span>` +
    h(limit) +
    '</span></div></div>' +
    '<section class="rs-card rs-scenario-card">' +
    cardHead(uiText("What is each scenario worth per share?"), uiText("USD/share · Assumptions relative to the baseline. Select a scenario to make it the new baseline.")) +
    scenarioComparison(v) +
    '<div class="rs-chart-foot"><span>' +
    h(text) +
    ` ${uiText("· Scenario assumptions and deterministic model")}</span>` +
    factsSource(company, row ? [row] : []) +
    '</div></section>' +
    challengeCard(company, v, quote) +
    '<section class="rs-card">' +
    cardHead(uiText("How are cash flows discounted?"), uiText("Five-year forecast · USD 100m")) +
    '<div class="rs-financial-inner">' +
    legend(forecastSpec(v).series) +
    '<div class="rs-plot rs-flow-plot"></div></div><div class="rs-chart-foot"><span>' +
    h(text) +
    ` ${uiText("· Current model inputs")}</span>` +
    factsSource(company, row ? [row] : []) +
    '</div>' +
    expandTable(
      uiText("View cash flows"),
      tableWrap([uiText("Forecast fiscal year"), uiText("Revenue"), uiText("After-tax operating profit"), uiText("Reinvestment"), uiText("Free cash flow"), uiText("Present value")], table, uiText("Forecast details, USD 100m"))
    ) +
    '</section>' +
    bridgeChart(company, v) +
    '<section class="rs-card">' +
    cardHead(uiText("How do discount rates and perpetual growth affect value?"), uiText("Sensitivity heatmap · USD/share")) +
    sensitivity(v) +
    '<div class="rs-chart-foot"><span>' +
    h(text) +
    ` ${uiText("· Other assumptions fixed")}</span>` +
    factsSource(company, row ? [row] : []) +
    '</div></section>'
  );
}
function snapshotComparison(snapshots, v, pair, company) {
  if (!snapshots.length) return empty(uiText("No saved research yet. Save a snapshot to compare it with current inputs."));
  const currentVersion = {
    title: uiText("Current unsaved scenario"),
    inputs: v.inputs,
    price: v.base?.price,
    reason: uiText("Unsaved"),
    judgment: '',
    created_at: '',
    dataset_id: company.dataset_id || company.source_fingerprint,
  };
  const versions = [currentVersion, ...snapshots],
    a = versions[pair[0]] || currentVersion,
    b = versions[pair[1]] || currentVersion;
  function selector(id, name, selected) {
    return (
      '<label>' +
      h(name) +
      '<select data-rs-version="' +
      id +
      '">' +
      versions
        .map(
          (s, i) =>
            '<option value="' +
            i +
            '"' +
            (i === selected ? ' selected' : '') +
            '>' +
            h(s.title + (s.created_at ? ' · ' + date(s.created_at) : '')) +
            '</option>'
        )
        .join('') +
      '</select></label>'
    );
  }
  const differences = [];
  for (const key of ['price', ...Object.keys(parameterInfo), 'reference_price']) {
    const perShare = key === 'price' || key === 'reference_price';
    const first = key === 'price' ? a.price : a.inputs?.[key],
      second = key === 'price' ? b.price : b.inputs?.[key];
    const missing = !finite(first) || !finite(second),
      changed = missing ? finite(first) !== finite(second) : Math.abs(second - first) > 0.0000001;
    let change;
    if (missing) {
      change = uiText("Not comparable");
    } else if (perShare) {
      change = delta(second - first, price);
    } else {
      change = delta((second - first) * 100, num) + ` ${uiText("percentage points")}`;
    }
    const formatter = perShare ? price : pct;
    let name;
    if (key === 'price') {
      name = uiText("Value per share (USD)");
    } else if (key === 'reference_price') {
      name = uiText("Reference price (USD)");
    } else {
      name = parameterInfo[key][0];
    }
    differences.push(
      '<tr' +
        (changed ? ' class="rs-changed"' : '') +
        '><th scope="row">' +
        h(name) +
        '</th><td>' +
        formatter(first) +
        '</td><td>' +
        formatter(second) +
        '</td><td>' +
        h(change) +
        '</td></tr>'
    );
  }
  function reason(s) {
    return (
      '<div><strong>' +
      h(s.title) +
      `</strong><p>${uiText("Reason ·")} ` +
      h(s.reason || uiText("Unrecorded")) +
      '</p>' +
      (s.judgment ? `<p>${uiText("Assessment at the time ·")} ` + h(s.judgment) + '</p>' : '') +
      (s.id
        ? '<button type="button" class="rs-number-link" data-rs-act="archived" data-rs-id="' +
          h(s.id) +
          `">${uiText("View archived sources")}</button>`
        : '') +
      '</div>'
    );
  }
  const sameSource =
    a.dataset_id && b.dataset_id
      ? a.dataset_id === b.dataset_id
        ? uiText("Both versions use the same verified data.")
        : uiText("The versions use different data. Check the archived sources and retrieval times.")
      : uiText("Filing version unverified.");
  return (
    '<div class="rs-version-picks">' +
    selector('a', uiText("Starting version"), pair[0]) +
    icon('compare', 18) +
    selector('b', uiText("Comparison version"), pair[1]) +
    '</div>' +
    tableWrap([uiText("Metric"), uiText("Starting version"), uiText("Comparison version"), uiText("Movement")], differences.join(''), uiText("Differences between research versions")) +
    '<p class="rs-version-origin">' +
    h(sameSource) +
    '</p><div class="rs-version-notes">' +
    reason(a) +
    reason(b) +
    '</div>'
  );
}
function reverseResult(v) {
  const reverse = v.reverse || {},
    hasPrice = finite(v.inputs?.reference_price),
    solved = finite(reverse.growth);
  if (!hasPrice) return `<p class="rs-soft-note">${uiText("Enter a reference price to calculate the implied five-year revenue growth rate.")}</p>`;
  if (!solved) return '<p class="rs-info-note">' + h(reverse.note || uiText("No solution in the permitted growth range.")) + '</p>';
  return (
    `<div class="rs-reverse-result"><span>${uiText("Annual revenue growth implied by price")}</span><button type="button" class="rs-number-link" data-rs-act="reverse">` +
    pct(reverse.growth) +
    `</button><p>${uiText("Assume constant growth over five years and hold the other inputs fixed.")}</p></div>`
  );
}
function valuesDiffers(a, b) {
  return (
    Object.keys(parameterInfo).some((k) => !finite(a[k]) || !finite(b[k]) || Math.abs(a[k] - b[k]) > 0.0000001) ||
    a.reference_price !== b.reference_price
  );
}
const restoreAfterSave = new WeakMap();
const draftAfterRefresh = new WeakMap();
function researchVersion(ctx, inputs) {
  const company = ctx.state.company,
    quote = ctx.state.portfolio?.quote;
  const version = {
    expected_dataset: company.dataset_id || company.source_fingerprint,
    expected_hypotheses: (company.hypotheses || []).map((hyp) => hyp.id),
  };
  if (quote?.id && !quote.stale && finite(quote.price) && inputs.reference_price === quote.price)
    version.expected_quote_id = quote.id;
  return version;
}
export function renderLab(ctx) {
  const app = mount(ctx, 'lab'),
    company = ctx.state.company;
  if (!company) return missingCompany(app, uiText("Valuation lab"));
  const initial = ctx.state.valuation;
  const pending = restoreAfterSave.get(ctx.root);
  if (pending) restoreAfterSave.delete(ctx.root);
  let value =
    pending?.ticker === company.ticker && pending?.asOf === company.as_of && pending?.retrieved === company.retrieved_at
      ? pending.value
      : initial;
  if (!value?.base || !value?.inputs || !Object.keys(parameterInfo).every((k) => finite(value.inputs[k]))) {
    ctx.root.innerHTML =
      '<div class="rs" data-rs-page="lab">' +
      mainHead(`${uiText("Valuation research ·")} ` + company.ticker, uiText("Valuation lab"), uiText("Complete cash flow and balance sheet inputs to create valuation scenarios.")) +
      '<section class="rs-card">' +
      cardHead(uiText("Model temporarily unavailable"), uiText("The model needs base revenue, operating assumptions, non-operating assets, debt and actual shares outstanding.")) +
      empty(
        value?.reason || value?.error || uiText("Too few inputs to show a per-share value."),
        button(uiText("Check company filings"), 'company', 'book')
      ) +
      '</section></div>';
    action(app, (act) => {
      if (act === 'company') ctx.navigate('company');
    });
    return;
  }
  const carry = draftAfterRefresh.get(ctx.root);
  draftAfterRefresh.delete(ctx.root);
  const resume = carry?.ticker === company.ticker ? carry : null;
  let inputs = { ...value.inputs, ...(resume?.inputs || {}) },
    busy = false,
    valid = true,
    sequence = 0,
    timer;
  if (resume?.referenceWasQuote) inputs.reference_price = initial.inputs.reference_price;
  let snapshotDraft = resume?.form || null;
  const snapshots = (ctx.state.snapshots || []).filter((s) => !s.company_ticker || s.company_ticker === company.ticker);
  let pair = [snapshots.length ? 1 : 0, 0];
  const { text: basisText, row } = valuationBasis(company, value);
  ctx.root.innerHTML =
    '<div class="rs" data-rs-page="lab">' +
    mainHead(
      `${uiText("Valuation research ·")} ` + company.ticker,
      uiText("Valuation lab"),
      researchText(company.name) + ` ${uiText("· Create, adjust and save valuations based on free cash flow to the firm.")}`,
      button(uiText("Save research snapshot"), 'save', 'pin', 'rs-btn-primary')
    ) +
    sourceStatus(ctx) +
    '<details class="rs-model-note"><summary>' +
    icon('book', 16) +
    `<strong>${uiText("Model and methodology")}</strong><span>` +
    h(basisText) +
    ` ${uiText("· Discounted FCFF")}</span>` +
    icon('expand', 16) +
    `</summary><div>${uiText("Valuation date is fiscal year end")} ` +
    h(row?.end || company.as_of || uiText("Date unverified")) +
    uiText(". The price gap omits changes in time value, cash flows and net debt to the reference date. Apply revenue growth and operating margin to base revenue, then subtract tax and reinvestment. Discount terminal value using perpetual growth. Add cash and securities, subtract interest-bearing debt and divide by year-end shares. The model assumes stable operations and capital structure. Use another model for financial institutions, operating losses or material restructuring.") +
    (value.limitation ? '<p>' + h(value.limitation) + '</p>' : '') +
    (row ? '<p>' + factsSource(company, [row]) + '</p>' : '') +
    '</div></details>' +
    '<div class="rs-lab-layout"><aside class="rs-lab-aside"><section class="rs-card rs-parameters">' +
    cardHead(uiText("Valuation assumptions"), uiText("Defaults and adjustments are model assumptions."), icon('sliders', 19)) +
    '<div class="rs-param-controls">' +
    ['growth', 'margin', 'tax', 'reinvest', 'wacc', 'terminal'].map((k) => parameterControl(k, inputs[k])).join('') +
    `</div><details class="rs-params-help"><summary>${uiText("Assumption definitions")}</summary><p>${uiText("Default operating margin equals base operating profit divided by revenue. Applying it to future years is an assumption.")}</p>` +
    (row ? source(company, row.source_id, uiText("Check base filing")) : '') +
    '<dl>' +
    Object.values(parameterInfo)
      .map(([name, , , description]) => '<div><dt>' + h(name) + '</dt><dd>' + h(description) + '</dd></div>')
      .join('') +
    '</dl></details><div class="rs-params-footer">' +
    button(uiText("Restore defaults"), 'reset') +
    '</div></section><section class="rs-card rs-reverse">' +
    cardHead(uiText("What growth does the market price imply?"), uiText("Reverse valuation · Annual revenue growth over five years")) +
    `<div class="rs-reverse-body"><label for="rs-reference">${uiText("Reference price (USD/share)")}</label><input type="number" step="any" min="0.000001" inputmode="decimal" id="rs-reference" placeholder="${uiText("Enter reference price")}" value="` +
    (finite(inputs.reference_price) ? inputs.reference_price : '') +
    '"><small class="rs-reference-origin"></small><div class="rs-reverse-output"></div></div><div class="rs-chart-foot"><span>' +
    h(basisText) +
    ` ${uiText("· Current model and price input")}</span></div></section></aside>` +
    '<div class="rs-lab-output"><div class="rs-lab-status" role="status" aria-live="polite" hidden></div><div class="rs-results" aria-busy="false"></div></div></div>' +
    '<section class="rs-card rs-versions">' +
    cardHead(uiText("Compare research versions"), uiText("Compare saved valuations, assumptions and assessments. Highlighted values have changed."), icon('compare', 20)) +
    '<div class="rs-comparison"></div></section></div>';
  const inputArea = ctx.root.querySelector('.rs-param-controls'),
    output = ctx.root.querySelector('.rs-results'),
    status = ctx.root.querySelector('.rs-lab-status');
  const reference = ctx.root.querySelector('#rs-reference'),
    reverseBox = ctx.root.querySelector('.rs-reverse-output'),
    comparison = ctx.root.querySelector('.rs-comparison');
  let plotObserver;
  const aside = ctx.root.querySelector('.rs-lab-aside');
  const asideObserver =
    'ResizeObserver' in window
      ? new ResizeObserver(() => {
          if (!aside.isConnected) {
            asideObserver.disconnect();
            return;
          }
          if (aside.offsetHeight) aside.style.setProperty('--rs-aside-height', aside.offsetHeight + 'px');
        })
      : null;
  asideObserver?.observe(aside);
  function drawResult() {
    const previousDetails = new Set([...output.querySelectorAll('details[open] summary')].map((s) => s.textContent));
    plotObserver?.disconnect();
    output.innerHTML = labResults(company, value, ctx.state.portfolio?.quote);
    for (const s of output.querySelectorAll('details summary'))
      if (previousDetails.has(s.textContent)) s.parentElement.open = true;
    reverseBox.innerHTML = reverseResult(value);
    comparison.innerHTML = snapshotComparison(snapshots, value, pair, company);
    const plot = output.querySelector('.rs-flow-plot');
    function renderPlot() {
      if (!plot.isConnected) {
        plotObserver?.disconnect();
        return;
      }
      plot.innerHTML = plottedSeries(forecastSpec(value), Math.round(plot.getBoundingClientRect().width));
    }
    renderPlot();
    plotObserver = 'ResizeObserver' in window ? new ResizeObserver(renderPlot) : null;
    plotObserver?.observe(plot);
  }
  app.signal.addEventListener(
    'abort',
    () => {
      clearTimeout(timer);
      plotObserver?.disconnect();
      asideObserver?.disconnect();
    },
    { once: true }
  );
  function referenceOrigin(value) {
    const quote = ctx.state.portfolio?.quote;
    if (finite(value) && quote && !quote.stale && quote.price === value)
      return (
        `${uiText("AAPL close in New York ·")} ` +
        h(quote.date) +
        ' · ' +
        link(quote.source_url, 'Yahoo Finance') +
        ` ${uiText("· Retrieved")} ` +
        h(timestamp(quote.retrieved_at))
      );
    if (!finite(value)) return uiText("Use the verified USD close or enter your own price.");
    return uiText("User price assumption · USD/share");
  }
  function syncControls(except) {
    for (const field of inputArea.querySelectorAll('[data-rs-param]')) {
      const key = field.dataset.rsParam,
        actual = finite(inputs[key]) ? Number((inputs[key] * 100).toFixed(4)) : '';
      if (field !== except && (field.dataset.rsControl !== 'range' || actual !== '')) field.value = actual;
      if (field.dataset.rsControl === 'range' && actual !== '') {
        const fill = Math.max(
          0,
          Math.min(100, (100 * (actual - Number(field.min))) / (Number(field.max) - Number(field.min)))
        );
        field.style.setProperty('--rs-fill', fill + '%');
        field.setAttribute('aria-valuetext', num(actual) + '%');
      }
    }
    if (reference !== except) reference.value = finite(inputs.reference_price) ? inputs.reference_price : '';
    ctx.root.querySelector('.rs-reference-origin').innerHTML = referenceOrigin(inputs.reference_price);
  }
  function statusSet(message, state) {
    status.hidden = !message;
    status.textContent = message || '';
    status.classList.toggle('rs-error', state === 'error');
    output.hidden = state === 'error';
    output.setAttribute('aria-busy', String(state === 'busy'));
    output.classList.toggle('rs-refreshing', state === 'busy');
    ctx.root.querySelector('[data-rs-act="save"]').disabled = state === 'error' || state === 'busy';
    ctx.root.querySelector('.rs-versions').hidden = state === 'error';
    if (state === 'error') reverseBox.innerHTML = note(uiText("Correct the inputs before calculating reverse valuation."));
    if (state === 'busy') reverseBox.innerHTML = note(uiText("Recalculating with current inputs."));
  }
  function validate() {
    for (const [key, [title, min, max]] of Object.entries(parameterInfo)) {
      const n = inputs[key];
      if (!finite(n) || n * 100 < min - 0.000001 || n * 100 > max + 0.000001)
        return title + `${uiText("must be between")} ` + num(min) + `${uiText("% and")} ` + num(max) + uiText("%.");
    }
    if (inputs.terminal >= inputs.wacc) return uiText("Perpetual growth must be below WACC to discount cash flows.");
    if (inputs.reference_price != null && (!finite(inputs.reference_price) || inputs.reference_price <= 0))
      return uiText("Enter a positive USD reference price or leave it blank.");
    return '';
  }
  function recalc(immediate = false) {
    clearTimeout(timer);
    const seq = ++sequence,
      error = validate();
    if (error) {
      valid = false;
      busy = false;
      statusSet(error, 'error');
      return;
    }
    if (!valuesDiffers(inputs, value.inputs)) {
      busy = false;
      valid = true;
      statusSet('', 'ok');
      reverseBox.innerHTML = reverseResult(value);
      return;
    }
    busy = true;
    valid = false;
    statusSet(uiText("Recalculating. Previous results remain visible."), 'busy');
    const submitted = { ...inputs };
    timer = setTimeout(
      async () => {
        try {
          const result = await ctx.api('/api/valuation', { inputs: submitted, ...researchVersion(ctx, submitted) });
          if (seq !== sequence || !current(app)) return;
          if (!result?.base || !finite(result.base.price))
            throw new Error(result?.reason || uiText("No valuation for these assumptions."));
          value = result;
          inputs = { ...value.inputs };
          valid = true;
          busy = false;
          statusSet('', 'ok');
          drawResult();
          syncControls(document.activeElement);
        } catch (err) {
          if (seq !== sequence || !current(app)) return;
          valid = false;
          busy = false;
          statusSet(err?.message || uiText("Valuation request failed. Adjust inputs and retry."), 'error');
          const retry = document.createElement('button');
          retry.type = 'button';
          retry.className = 'rs-inline-retry';
          retry.dataset.rsAct = 'retry';
          retry.textContent = uiText("Retry");
          status.append(' ', retry, ' ', refreshButton());
        }
      },
      immediate ? 0 : 180
    );
  }
  function showForecast(el) {
    const i = Number(el.dataset.rsI),
      f = value.base.flows?.[i];
    if (!f) return;
    const year = forecastYear(f, i, value.basis?.year);
    ctx.openDetail(
      year + ` ${uiText("Fiscal year forecast")}`,
      `<div class="rs-drawer"><span class="rs-chip rs-chip-sage">${uiText("User assumptions · Deterministic calculation")}</span><p>${uiText("Amounts in USD 100m. Subtract reinvestment from after-tax operating profit, then discount cash flow at the cost of capital.")}</p><dl class="rs-definition">` +
        [
          [uiText("Revenue"), 'revenue'],
          [uiText("After-tax operating profit"), 'nopat'],
          [uiText("Reinvestment"), 'reinvestment'],
          [uiText("Free cash flow to the firm"), 'fcff'],
          [uiText("Discounted value"), 'pv'],
        ]
          .map(([l, k]) => '<div><dt>' + l + '</dt><dd>' + yi(f[k]) + '</dd></div>')
          .join('') +
        '</dl><p>' +
        h(basisText) +
        ` ${uiText("· Discount rate")} ` +
        pct(value.inputs.wacc) +
        '</p>' +
        (row ? factsSource(company, [row]) : '') +
        '</div>'
    );
  }
  async function openArchived(id) {
    const info = snapshots.find((snapshot) => String(snapshot.id) === id);
    if (!info) return;
    const drawer = ctx.openDetail(info.title, `<div data-rs-archive role="status">${uiText("Loading original sources from this snapshot…")}</div>`);
    const host = drawer?.querySelector('[data-rs-archive]');
    if (!host) return;
    try {
      const archived = await ctx.api('/api/snapshots/' + encodeURIComponent(id));
      if (!host.isConnected) return;
      const c = archived.company || {},
        v = archived.valuation || {},
        ref = archived.reference;
      const hyps = Array.isArray(c.hypotheses) ? c.hypotheses : [];
      let evidence = '';
      for (const hyp of hyps)
        evidence +=
          '<details class="rs-archive-details"><summary>' +
          h(hyp.title || hyp.claim) +
          '</summary>' +
          hypothesisDetails(c, hyp) +
          '</details>';
      const reference = finite(ref?.price)
        ? `<p>${uiText("Reference")} ` +
          price(ref.price) +
          ` ${uiText("USD/share ·")} ` +
          (ref.date ? h(ref.date) + ' ' + link(ref.source_url, uiText("Closing price source")) : h(ref.kind || uiText("User assumptions"))) +
          '</p>'
        : '';
      host.innerHTML =
        `<div class="rs-drawer"><span class="rs-chip rs-chip-sage">${uiText("Archived version")}</span><p>` +
        h(archived.created_at || info.created_at) +
        ' · ' +
        h(archived.model_version || uiText("Model version unverified")) +
        `</p><article><strong>${uiText("Original assessment")}</strong><p>` +
        h(archived.judgment || info.judgment || uiText("Unrecorded")) +
        `</p><p>${uiText("Reason saved ·")} ` +
        h(archived.reason || info.reason || uiText("Unrecorded")) +
        '</p></article>' +
        reference +
        valuationDetails(c, v) +
        `<article><strong>${uiText("Archived core hypotheses")}</strong>` +
        (evidence || note(uiText("No core hypothesis was recorded."))) +
        '</article></div>';
    } catch (err) {
      if (host.isConnected) host.textContent = err?.message || uiText("Could not load archived sources.");
    }
  }
  function refreshButton(form = null) {
    const control = document.createElement('button');
    control.type = 'button';
    control.className = 'rs-inline-retry';
    control.textContent = uiText("Reload sources");
    control.addEventListener('click', async () => {
      control.disabled = true;
      const savedInputs = form?.inputs || inputs;
      draftAfterRefresh.set(ctx.root, {
        ticker: company.ticker,
        inputs: { ...savedInputs },
        referenceWasQuote: !!researchVersion(ctx, savedInputs).expected_quote_id,
        form,
      });
      try {
        await ctx.reload();
        ctx.closeDetail?.();
        ctx.notify?.(uiText("Latest data loaded. Review the valuation before saving."));
      } catch (err) {
        control.disabled = false;
        ctx.notify?.(err?.message || uiText("Could not refresh data."));
      }
    });
    return control;
  }
  function openSave() {
    if (busy || !valid) return;
    const savedValue = value,
      name = snapshotDraft?.title || company.ticker + ' · ' + (savedValue.basis?.year || '') + ` ${uiText("Fiscal year valuation")}`;
    const drawer = ctx.openDetail(
      uiText("Save research snapshot"),
      `<form class="rs-snapshot-form" data-rs-save-form><p>${uiText("Save data, assumptions and value per share of")} ` +
        price(savedValue.base.price) +
        ` ${uiText("USD with the current research assessment.")}</p><label>${uiText("Version name")}<input name="title" maxlength="100" value="` +
        h(name) +
        `" required></label><label>${uiText("Reason for saving")}<textarea name="reason" rows="2" maxlength="1500" required placeholder="${uiText("Which evidence or assumption led to this assessment?")}">` +
        h(snapshotDraft?.reason || '') +
        `</textarea></label><label>${uiText("Current assessment")}<textarea name="judgment" rows="3" maxlength="2400" required placeholder="${uiText("Describe business prospects, price attractiveness and remaining questions.")}">` +
        h(snapshotDraft?.judgment || '') +
        '</textarea></label><p class="rs-save-status" role="status"></p><button class="rs-btn rs-btn-primary" type="submit">' +
        icon('pin', 16) +
        `${uiText("Save snapshot")}</button></form>`
    );
    const form = drawer?.querySelector?.('[data-rs-save-form]') || document.querySelector('[data-rs-save-form]');
    if (!form) return;
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const btn = form.querySelector('[type="submit"]'),
        feedback = form.querySelector('.rs-save-status');
      if (btn.disabled) return;
      const data = new FormData(form);
      const body = {
        title: String(data.get('title') || '').trim(),
        reason: String(data.get('reason') || '').trim(),
        judgment: String(data.get('judgment') || '').trim(),
        inputs: { ...savedValue.inputs },
        ...researchVersion(ctx, savedValue.inputs),
      };
      if (!body.title || !body.reason || !body.judgment) {
        feedback.textContent = uiText("Enter a version name, reason and current assessment.");
        return;
      }
      btn.disabled = true;
      feedback.textContent = uiText("Saving research version.");
      try {
        await ctx.api('/api/snapshots', body);
      } catch (err) {
        btn.disabled = false;
        snapshotDraft = body;
        feedback.textContent = err?.message || uiText("Could not save. Please retry.");
        feedback.append(' ', refreshButton(body));
        return;
      }
      restoreAfterSave.set(ctx.root, {
        ticker: company.ticker,
        asOf: company.as_of,
        retrieved: company.retrieved_at,
        value: savedValue,
      });
      ctx.closeDetail?.();
      ctx.notify?.(uiText("Research snapshot saved"));
      try {
        await ctx.reload();
      } catch {
        ctx.notify?.(uiText("Snapshot saved. Version list pending refresh."));
      }
    });
  }
  on(app, 'input', (e) => {
    const field = e.target;
    if (field.dataset?.rsParam)
      inputs[field.dataset.rsParam] =
        field.value !== '' && Number.isFinite(field.valueAsNumber) ? field.valueAsNumber / 100 : null;
    else if (field === reference)
      inputs.reference_price = field.value === '' && !field.validity.badInput ? null : field.valueAsNumber;
    else return;
    syncControls(field);
    recalc();
  });
  on(app, 'change', (e) => {
    if (e.target.matches('[data-rs-version]')) {
      const ix = e.target.dataset.rsVersion === 'a' ? 0 : 1;
      pair[ix] = Number(e.target.value);
      comparison.innerHTML = snapshotComparison(snapshots, value, pair, company);
      comparison.querySelector('[data-rs-version="' + e.target.dataset.rsVersion + '"]')?.focus();
    }
  });
  action(app, (act, el) => {
    if (act.startsWith('challenge-')) return explainChallenge(ctx, company, value, act, el);
    if (act === 'save') return openSave();
    if (act === 'archived') return openArchived(el.dataset.rsId);
    if (act === 'value') return ctx.openDetail(uiText("How value per share is calculated"), valuationDetails(company, value));
    if (act === 'forecast') return showForecast(el);
    if (act === 'bridge') {
      const keyMap = { securities: 'marketable_securities', cash: 'cash', debt: 'debt' };
      if (keyMap[el.dataset.rsKey] && row) return ctx.showNumber(row, keyMap[el.dataset.rsKey]);
      return ctx.openDetail(uiText("Enterprise to equity value"), valuationDetails(company, value));
    }
    if (act === 'reverse')
      return ctx.openDetail(
        uiText("Reverse valuation method"),
        `<div class="rs-drawer"><span class="rs-chip rs-chip-sage">${uiText("Reverse calculation")}</span><h3>${uiText("Implied growth rate")} ` +
          pct(value.reverse?.growth) +
          `</h3><p>${uiText("Hold margins, taxes, reinvestment, discount rate and perpetual growth fixed. Find the annual revenue growth required to match")} ` +
          price(value.inputs.reference_price) +
          ` ${uiText("USD per share over five years. Permitted growth ranges from −30% to 50%.")}</p>` +
          (value.reverse?.note ? note(value.reverse.note) : '') +
          `<p>${uiText("Discounted to fiscal year end")} ` +
          h(row?.end || company.as_of) +
          `${uiText(". The time value and cash flows to the reference date are excluded.")}</p><p>` +
          h(basisText) +
          ' · ' +
          referenceOrigin(value.inputs.reference_price) +
          '</p></div>'
      );
    if (act === 'heat') {
      const i = Number(el.dataset.rsI),
        j = Number(el.dataset.rsJ),
        heat = value.heatmap;
      const wacc = heat.wacc[i],
        terminal = heat.growth[j],
        amount = heat.values[i]?.[j];
      return ctx.openDetail(
        uiText("Sensitivity cell"),
        `<div class="rs-drawer"><span class="rs-chip rs-chip-sage">${uiText("Scenario estimate")}</span><h3>` +
          price(amount) +
          ` ${uiText("USD/share")}</h3><p>${uiText("Discount again using")} ` +
          pct(wacc) +
          ` ${uiText("and perpetual growth of")} ` +
          pct(terminal) +
          ` ${uiText("with the remaining assumptions unchanged.")}</p><p>` +
          h(basisText) +
          ` ${uiText("· Five-year FCFF forecast")}</p>` +
          (row ? factsSource(company, [row]) : '') +
          '</div>'
      );
    }
    if (act === 'preset') {
      const preset = value.scenarios?.[Number(el.dataset.rsI)];
      if (preset?.inputs) {
        inputs = { ...inputs, ...preset.inputs };
        syncControls();
        recalc(true);
      }
    }
    if (act === 'reset') {
      inputs = { ...initial.inputs };
      syncControls();
      recalc(true);
    }
    if (act === 'retry') recalc(true);
  });
  syncControls();
  drawResult();
  chartTips(app);
  if (resume) recalc(true);
}
