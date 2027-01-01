import { uiText, locale } from "./language.js";
import { researchText } from "./research-text.js";
const actionNames = {
  defer: uiText("Defer trade"),
  cash: uiText("Stay in cash"),
  hold: uiText("Hold position"),
  buy: uiText("Buy"),
  increase: uiText("Increase position"),
  reduce: uiText("Reduce position"),
  exit: uiText("Exit"),
  rebalance: uiText("Rebalance"),
};
const labels = {
  missing: uiText("Insufficient data"),
  review: uiText("Review needed"),
  challenge: uiText("Models disagree"),
  stale: uiText("Expired"),
  illiquid: uiText("Insufficient liquidity"),
  risk_exit: uiText("Risk exit"),
  abstain: uiText("No probability estimate"),
  eligible: uiText("Eligible"),
  below_hurdle: uiText("Below threshold"),
  neutral: uiText("Not triggered"),
  awaiting_filing: uiText("Awaiting new filing"),
  insufficient: uiText("Insufficient evidence"),
  conflict: uiText("Conflicting sources"),
  applied: uiText("Operating hypothesis active"),
  expired: uiText("Due"),
  superseded: uiText("Superseded by a later decision"),
  rejected: uiText("Rejected"),
  approved: uiText("Approved"),
  pending: uiText("Pending validation"),
  partial: uiText("Partially complete"),
  done: uiText("Complete"),
  completed: uiText("Complete"),
  failed: uiText("Failed"),
  queued: uiText("Queued"),
  running: uiText("In progress"),
  cancelled: uiText("Cancelled"),
  active: uiText("Active"),
  shadow: uiText("Shadow validation"),
  proposed: uiText("Awaiting test"),
  champion: uiText("Shadow benchmark"),
  retired: uiText("Retired"),
  withdrawn: uiText("Withdrawn"),
  confirmed: uiText("Supported"),
  refuted: uiText("Refuted"),
  contradicted: uiText("Refuted"),
  unscorable: uiText("Unscorable"),
  ready: uiText("Ready"),
  configured: uiText("Configured"),
  unconfigured: uiText("Setup required"),
  computed: uiText("Calculated"),
  notice_coverage_missing: uiText("Filing pending review"),
  quarantined: uiText("Suspended"),
  observing: uiText("Unverified"),
  waiting: uiText("Awaiting observation"),
  complete: uiText("Complete"),
  observed: uiText("Observed"),
  standing: uiText("Standing control"),
  fixed_control: uiText("Frozen control"),
  collecting: uiText("Collecting observations"),
  challenger: uiText("Method under review"),
  selected: uiText("Selected"),
  reference: uiText("Reference method"),
  unavailable: uiText("Not retrieved"),
  unidentified: uiText("Unidentified"),
  incomplete: uiText("Partial"),
  settled: uiText("Filled"),
  filled: uiText("Filled"),
};
const seriesNames = {
  full: uiText("System strategy"),
  spy_70: uiText("70% SPY / 30% cash"),
  spy_100: '100% SPY',
  no_evidence: uiText("Exclude operating evidence"),
  no_learning: uiText("Disable learning"),
  cash: uiText("Cash"),
};
const colors = {
  full: '#285942',
  spy_70: '#a66946',
  spy_100: '#677d96',
  cash: '#9e9e85',
  no_learning: '#7c7394',
  no_evidence: '#527877',
};
const e = (value) => escapeRaw(researchText(value));
const escapeRaw = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const arr = (value) => (Array.isArray(value) ? value : []);
const finite = (n) => typeof n === 'number' && Number.isFinite(n);
const num = (n, precision = 2) =>
  finite(n) ? n.toLocaleString(locale, { maximumFractionDigits: precision }) : '—';
const pct = (n, precision = 2) => (finite(n) ? num(n * 100, precision) + '%' : '—');
const signed = (n) => (finite(n) ? (n > 0 ? '+' : '') + pct(n) : '—');
const when = (value) =>
  !value
    ? uiText("Unrecorded")
    : String(value).slice(0, 19).replace('T', ' ') + (String(value).includes('T') ? ' UTC' : '');
const date = (v) => (v ? String(v).slice(0, 10) : uiText("Unverified"));
const word = (k) => labels[k] || k || uiText("Unverified");
const safe = (raw) => {
  try {
    const u = new URL(raw);
    if (u.protocol === 'https:' && !u.username && !u.password) {
      return u.href;
    }
    return '';
  } catch {
    return '';
  }
};
const link = (url, title) =>
  safe(url)
    ? `<a class="iw-source" href="${e(safe(url))}" target="_blank" rel="noopener noreferrer">${e(title)} ↗</a>`
    : '';
const go = (destination, text) =>
  `<a class="iw-link" href="#${e(destination)}">${e(text)} <span aria-hidden="true">↗</span></a>`;
const btn = (action, text, id = '', kind = '') =>
  `<button type="button" class="iw-btn ${e(kind)}" data-act="${e(action)}" data-id="${e(id)}">${e(text)}</button>`;
const tag = (name, tone = '') => `<span class="iw-tag ${e(tone)}">${e(name)}</span>`;
const empty = (title, text = '') =>
  `<div class="iw-empty"><strong>${e(title)}</strong>${text ? `<p>${e(text)}</p>` : ''}</div>`;
const details = (title, body) =>
  `<details class="iw-details"><summary>${e(title)}</summary><div>${body}</div></details>`;
const block = (title, body, note = '', action = '') =>
  `<section class="iw-card"><div class="iw-cardhead"><h2>${e(title)}</h2>${action}</div>${note ? `<p class="iw-caption">${e(note)}</p>` : ''}${body}</section>`;
const sub = (label, value) => `<div><dt>${e(label)}</dt><dd>${e(value)}</dd></div>`;
const dl = (values) => '<dl class="iw-dl">' + values.map(([key, v]) => sub(key, v)).join('') + '</dl>';
const table = (headers, rows) =>
  `<div class="iw-table-wrap" tabindex="0" aria-label="${uiText("Scrollable data table")}"><table><thead><tr>${headers.map((h) => `<th scope="col">${e(h)}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => '<tr>' + row.map((v) => '<td>' + v + '</td>').join('') + '</tr>').join('')}</tbody></table></div>`;
const gauge = (value, max = 1, tone = '') =>
  `<meter class="iw-meter ${tone}" min="0" max="${max}" value="${Math.min(max, Math.max(0, value))}"></meter>`;
const group = (values) =>
  `<div class="iw-metrics">${values.map(([k, v, d]) => `<div><span>${e(k)}</span><strong>${e(v)}</strong>${d ? `<small>${e(d)}</small>` : ''}</div>`).join('')}</div>`;
const head = (ctx, title, desc, actions = '') =>
  `<div class="iw-title"><div><h1>${title}</h1><p>${e(desc)}</p></div><div class="iw-actions">${actions}</div></div>`;
const foot = (s) => `<p class="iw-footnote">${e(s)}</p>`;

function ring(book) {
  const equity = book.equity,
    parts = [
      { name: uiText("Cash"), value: book.cash, color: '#82a58b' },
      ...arr(book.positions).map((p, i) => ({
        name: p.symbol,
        value: p.value,
        color: ['#356954', '#ad805b', '#7188a0', '#93849d', '#a7a16d'][i % 5],
      })),
    ];
  if (!finite(equity) || equity <= 0 || parts.some((p) => !finite(p.value)))
    return empty(uiText("Position prices unverified"), uiText("Allocation appears once every position has a valuation."));
  let offset = 0;
  const arcs = parts
    .filter((p) => p.value > 0)
    .map((p) => {
      const share = (100 * p.value) / equity,
        start = offset;
      offset += share;
      return `<circle cx="52" cy="52" r="43" fill="none" stroke="${p.color}" stroke-width="8" pathLength="100" stroke-dasharray="${share} ${100 - share}" stroke-dashoffset="${-start}" transform="rotate(-90 52 52)"><title>${e(p.name)} · ${pct(share / 100)}</title></circle>`;
    })
    .join('');
  return `<div class="iw-ring"><svg viewBox="0 0 104 104" role="img" aria-label="${uiText("Cash share")} ${pct(book.cash / equity)}">${arcs}<text x="52" y="50" text-anchor="middle" class="iw-ring-number">${pct(book.cash / equity, 0)}</text><text x="52" y="66" text-anchor="middle" class="iw-ring-caption">${uiText("Cash")}</text></svg><div><span>${uiText("Simulated net assets · USD")}</span><b>${num(equity)}</b><small>${num(book.positions.length, 0)} ${uiText("positions ·")} ${num(book.order_count, 0)} ${uiText("orders")}</small></div></div>`;
}

function overview(ctx) {
  const s = ctx.state,
    p = s.latest,
    b = s.book,
    f = s.forward,
    c = s.calibration,
    methods = s.methods;
  const op = s.opportunities.items,
    selected = op.map((i) => i.symbol).join('、');
  const pieces = [
    [
      uiText("Research"),
      uiText("New discoveries"),
      selected || uiText("No new securities in this batch"),
      selected
        ? `${uiText("Verified")} ${s.opportunities.coverage.verified_filings ?? '—'} ${uiText("original disclosures")}`
        : uiText("Awaiting qualifying public filings"),
      'cognition',
    ],
    [
      uiText("Decisions"),
      uiText("Candidate assessment"),
      `${arr(p.candidates).length} ${uiText("companies compared")}`,
      `${p.candidates.filter((x) => finite(x.probability_forecast?.probability)).length} ${uiText("with calibrated probabilities")}`,
      'decision',
    ],
    [
      uiText("Learning"),
      uiText("Shadow tracking"),
      `${num(methods.counts?.cases, 0)} ${uiText("candidate observations")}`,
      `${num(methods.counts?.matured, 0)} ${uiText("with market outcomes")}`,
      'learning',
    ],
    [
      uiText("Validation"),
      uiText("Forward performance"),
      f.sessions ? signed(f.portfolio.total) : uiText("Awaiting first close"),
      `${num(f.sessions, 0)} ${uiText("trading days · same basis as SPY")}`,
      'validation',
    ],
  ];
  const findings = op
    .slice(0, 3)
    .map(
      (o) =>
        `<li><button data-act="candidate" data-id="${e(o.symbol)}"><b>${e(o.symbol)}</b> ${e(o.name || '')}</button><span>${e(o.hypothesis || o.reason || uiText("Unverified"))}</span></li>`,
    )
    .join('');
  const tasks = arr(s.jobs)
    .slice(0, 3)
    .map(
      (j) =>
        `<li><button data-act="job" data-id="${escapeRaw(j.id)}">${escapeRaw(j.query)}</button><span>${e(word(j.status))} · ${e(when(j.updated_at))}</span></li>`,
    )
    .join('');
  return (
    head(ctx, uiText("Overview"), `${uiText("As of")} ` + when(s.as_of) + ` ${uiText("· Simulated USD account")}`, btn('settings', uiText("Run settings"))) +
    `<div class="iw-hero"><section class="iw-decision-hero"><span class="iw-label">${uiText("Current simulated decision")}</span><h2>${e(actionNames[p.action] || uiText("Pending decision"))}</h2><p>${e(p.summary)}</p>${go('decision', uiText("View rationale and positions"))}<small>${uiText("As of")} ${e(date(p.as_of))} ${uiText("Close")}</small></section><section class="iw-account">${ring(b)}<div class="iw-account-foot"><span>${uiText("Forward return")} <b>${signed(f.portfolio.total)}</b></span><span>${uiText("Maximum drawdown")} <b>${pct(f.portfolio.drawdown)}</b></span></div></section></div>` +
    `<div class="iw-loop">${pieces.map(([, k, v, destDescription, dest]) => `<a href="#${dest}"><small>${e(k)}</small><strong>${e(v)}</strong><span>${e(destDescription)} <i>→</i></span></a>`).join('')}</div>` +
    `<div class="iw-grid">${block(uiText("Latest filings"), findings ? '<ul class="iw-list">' + findings + '</ul>' : empty(uiText("No verifiable events in this batch")), '', go('cognition', uiText("Research graph")))}${block(
      uiText("Hypotheses under review"),
      dl([
        [uiText("Awaiting next filing"), num(c.operating.pending, 0) + ` ${uiText("items")}`],
        [uiText("Refuted by filings"), num(c.operating.contradicted, 0) + ` ${uiText("items")}`],
        [uiText("Price probability calibration"), word(c.status)],
      ]),
      uiText("Live research · Freeze each assessment before observing outcomes"),
      go('learning', uiText("View learning")),
    )}</div>` +
    block(
      uiText("Run status"),
      `<div class="iw-health"><span>${uiText("Worker")} ${tag(s.runtime.worker === 'ready' ? uiText("Active now") : word(s.runtime.worker))}</span><span>${uiText("Automatic monitoring")} ${tag(s.settings.enabled ? uiText("Enabled") : uiText("Paused"))}</span><span>${uiText("Today’s tasks")} ${e(s.settings.used_today)} / ${e(s.settings.daily_limit)}</span><span>${uiText("Language model")} ${tag(word(s.runtime.model))}</span></div>` +
        details(
          uiText("Tasks, sources and latest heartbeat"),
          dl([
            [uiText("Heartbeat"), when(s.runtime.heartbeat)],
            [uiText("Batch data"), when(p.coverage.updated_at)],
            [
              uiText("Directory status"),
              p.coverage.directory_stale
                ? `${uiText("Using")} ` + date(p.coverage.directory_as_of) + ` ${uiText("snapshot")}`
                : uiText("Verified online"),
            ],
          ]) +
            `<ul class="iw-list">${tasks}</ul>` +
            arr(p.warnings).map(foot).join(''),
        ),
      '',
      btn('refresh', uiText("Refresh data")),
    )
  );
}

function operatingCard(item) {
  const q = item.proof || {},
    m = q.actual || {};
  return `<article class="iw-event"><div>${tag(uiText("Verified disclosures"))} <span>${e(date(q.period_end))}</span></div><h3>${e(item.symbol)} <small>${e(item.name)}</small></h3><p>${e(item.hypothesis || item.reason)}</p><div class="iw-pair"><span>${uiText("Revenue growth YoY")}<b>${signed(m.revenue_growth)}</b></span><span>${uiText("Change in operating margin")}<b>${finite(m.margin_change) ? num(m.margin_change * 100) + ` ${uiText("percentage points")}` : '—'}</b></span></div>${link(q.source_url, uiText("Original filing"))} ${btn('candidate', uiText("Rationale"), item.symbol)}</article>`;
}

function cognition(ctx) {
  const s = ctx.state,
    w = s.world,
    items = s.opportunities.items,
    hs = arr(w.hypotheses),
    qs = arr(w.rows);
  const selectList = [
    ...new Set([...hs.map((x) => x.symbol), ...qs.map((x) => x.symbol), ...items.map((x) => x.symbol)]),
  ].filter(Boolean);
  return (
    head(ctx, uiText("Research"), uiText("Trace observable changes to business drivers, counterevidence and the next check."), btn('research', uiText("Research a company or topic"))) +
    block(
      uiText("How changes affect businesses"),
      selectList.length
        ? `<label class="iw-inline">${uiText("Companies to watch")} <select data-filter="world">${selectList.map((x) => `<option>${e(x)}</option>`).join('')}</select></label><div data-world-graph></div>`
        : empty(uiText("No documented relationships in this batch")),
      uiText("Select a step to check sources and invalidation criteria."),
      go('cognition/industry', uiText("Apple industry relationships")),
    ) +
    block(
      uiText("Operating disclosure"),
      items.length
        ? `<div class="iw-events">${items.map(operatingCard).join('')}</div>`
        : empty(uiText("No disclosures met the threshold for operating changes")),
      `${uiText("This batch")} ${s.opportunities.coverage.index_hits ?? '—'} ${uiText("search results ·")} ${s.opportunities.coverage.verified_filings ?? '—'} ${uiText("filings verified")}`,
    ) +
    block(
      uiText("Observations and counterevidence"),
      `<div data-world-list></div>`,
      uiText("Supply, demand, inputs and relative prices each use their own observation periods."),
      go('cognition/company', uiText("Financials and evidence")),
    ) +
    details(
      uiText("Research notes and original records"),
      `<div class="iw-actions">${btn('note', uiText("Record sources and notes"))}${btn('hypothesis', uiText("Add a falsifiable hypothesis"))}${btn('research-records', uiText("View saved research"))}</div>`,
    )
  );
}

function worldSelection(ctx, symbol, selectedId) {
  const s = ctx.state,
    w = s.world,
    observations = arr(w.rows).filter((r) => r.symbol === symbol),
    hypotheses = arr(w.hypotheses).filter((r) => r.symbol === symbol),
    item = s.opportunities.items.find((i) => i.symbol === symbol);
  const list = ctx.root.querySelector('[data-world-list]'),
    graph = ctx.root.querySelector('[data-world-graph]');
  if (!graph || !list) return;
  const paths = arr(w.graph?.paths).filter((path) => path.symbol === symbol);
  const currentPath = paths.find((path) => path.id === selectedId) || paths[0];
  const hyp = hypotheses.find((h) => h.id === currentPath?.hypothesis_id);
  const nodeMap = new Map(arr(w.graph?.nodes).map((n) => [n.id, n]));
  let edges = currentPath ? arr(w.graph?.edges).filter((v) => v.path_id === currentPath.id) : [],
    nodes = edges.length ? [nodeMap.get(edges[0].from), ...edges.map((v) => nodeMap.get(v.to))] : [];
  if (!nodes.length && item?.hypothesis) {
    const proof = item.proof || {},
      h = s.latest.candidates.find((c) => c.symbol === symbol)?.chain || {};
    nodes = [
      [uiText("Public disclosure"), date(proof.period_end) + ` ${uiText("Operating disclosure")}`],
      [uiText("Possible mechanism"), item.hypothesis],
      [uiText("Business"), symbol],
      [uiText("Next comparable filing"), h.observable || uiText("Changes in revenue growth and operating margin")],
    ].map(([stage, label]) => ({
      stage,
      label,
      detail: stage === uiText("Next comparable filing") ? uiText("Awaiting comparable operating results for the next period") : item.reason,
      evidence: stage === uiText("Next comparable filing") ? [] : [{ text: item.reason, source_url: proof.source_url }],
      source_url: stage === uiText("Next comparable filing") ? null : proof.source_url,
      condition: h.invalidation,
      counterevidence: [uiText("Pricing, volume, acquisitions and exchange rates can all affect revenue.")],
    }));
    edges = nodes.slice(1).map((n, i) => ({ ...n, label: [uiText("Propose hypothesis"), uiText("Link company"), uiText("Test outcome")][i] }));
  }
  const pick =
    paths.length > 1
      ? `<label class="iw-inline">${uiText("Observations and hypotheses")} <select data-hyp-pick>${paths.map((p) => `<option value="${escapeRaw(p.id)}" ${p === currentPath ? 'selected' : ''}>${e(p.label)} · ${p.hypothesis_id ? uiText("Recorded") : uiText("Monitoring")}</option>`).join('')}</select></label>`
      : '';
  graph.innerHTML =
    pick +
    (nodes.length
      ? `<div class="iw-node-path">${nodes.map((n, i) => `${i ? `<button class="iw-edge" aria-label="${uiText("View relationship —")}${e(edges[i - 1].label)}" data-edge="${i - 1}" title="${e(edges[i - 1].label)}">→</button>` : ''}<button class="iw-node" data-node="${i}"><small>${e(n.stage)}</small><b>${e(n.label)}</b></button>`).join('')}</div>`
      : empty(
          uiText("No transmission hypothesis is ready to freeze for this company"),
          observations[0]?.window_reason || observations[0]?.reason || uiText("Awaiting comparable data."),
        ));
  if (nodes.length)
    graph.insertAdjacentHTML(
      'beforeend',
      foot(
        hyp
          ? uiText("Shadow hypothesis · Cannot affect positions")
          : currentPath
            ? uiText("Observation only · No forecast recorded")
            : item?.model_status || uiText("Awaiting validation."),
      ),
    );
  graph
    .querySelector('[data-hyp-pick]')
    ?.addEventListener('change', (ev) => worldSelection(ctx, symbol, ev.target.value));
  graph.querySelectorAll('[data-node],[data-edge]').forEach(
    (button) =>
      (button.onclick = () => {
        const onEdge = button.hasAttribute('data-edge'),
          element = onEdge ? edges[Number(button.dataset.edge)] : nodes[Number(button.dataset.node)];
        ctx.openDetail(
          onEdge ? uiText("Relationship evidence") : uiText("Supporting observations"),
          `<h3>${e(element.label)}</h3><p>${e(element.detail)}</p>${dl([
            [uiText("Company"), symbol],
            [
              uiText("Evidence"),
              arr(element.evidence)
                .map((x) => x.text)
                .join('、') || uiText("Next original filing unavailable"),
            ],
            [uiText("Counterevidence"), arr(element.counterevidence).join('、') || uiText("Unverified")],
            [uiText("Invalidation criteria"), element.condition || uiText("Unregistered")],
          ])}${link(element.source_url || element.evidence?.[0]?.source_url, uiText("Check original sources"))}`,
        );
      }),
  );
  const cells = observations.map((o) => {
    const h = hypotheses.find((x) => x.signal_id === o.id),
      fmt = o.unit === 'ratio' ? pct : num;
    return [
      btn('measure', o.title || o.kind, o.id),
      e(date(o.period_end)),
      e(fmt(o.previous)),
      e(fmt(o.current)),
      e(o.unit === 'ratio' ? '%' : o.unit || '—'),
      e(h?.claim || o.window_reason || o.reason || word(o.status)),
      link(o.source_url, uiText("Source document")),
    ];
  });
  list.innerHTML =
    (cells.length
      ? table([uiText("Observation"), uiText("Period"), uiText("Prior period or baseline"), uiText("Current period"), uiText("Unit"), uiText("Hypothesis or verification status"), uiText("Source")], cells)
      : empty(uiText("No comparable figures in this batch"), item?.reason || uiText("Awaiting primary sources."))) +
    hypotheses
      .map((h) =>
        details(
          h.claim || h.title || uiText("Operating hypothesis"),
          dl([
            [uiText("Driver"), h.mechanism],
            [uiText("Counterevidence"), arr(h.counterevidence).join('、')],
            [uiText("Test metric"), h.indicator],
            [uiText("Invalidation criteria"), h.invalidation],
            [uiText("Review deadline"), date(h.deadline)],
            [uiText("Status"), word(h.state)],
          ]),
        ),
      )
      .join('');
}

function worldExperiments(ctx) {
  const r = ctx.state.world.retrospective,
    groups = arr(r?.groups);
  if (!groups.length) return empty(uiText("No reproducible historical operating tests in this batch"));
  return (
    table(
      [uiText("Predefined rule"), uiText("Mature outcomes"), uiText("Supported / refuted"), uiText("Original hypothesis error"), uiText("No-change baseline error"), uiText("Evidence by filing")],
      groups.map((g, i) => [
        e(g.title),
        num(g.matured, 0),
        num(g.confirmed, 0) + ' / ' + num(g.refuted, 0),
        pct(g.signal_mae),
        pct(g.baseline_mae),
        btn('world-example', uiText("Evidence for and against"), String(i)),
      ]),
    ) + foot(uiText("Historical reconstruction · Mean absolute error in the target operating ratio or relative price change. Smaller values indicate less error."))
  );
}

function candidateBody(c, plan) {
  const h = c.chain || {},
    proof = h.proof || {},
    pr = c.probability_forecast || {},
    m = proof.actual || {};
  const models = arr(c.models).map((v, i) => [
    e(v.name),
    e(num(c.baseline_values?.[i])),
    e(num(v.price)),
    e(v.note),
  ]);
  const facts = Object.entries(proof.inputs || {}).map(([name, row]) => [
    e(
      {
        revenue: uiText("Operating revenue"),
        operating_income: uiText("Operating income"),
        gross_profit: uiText("Gross profit"),
        research_spending: uiText("R&D expenses"),
      }[name] || name,
    ),
    e(num(row.previous)),
    e(num(row.current)),
    e(row.unit),
    e(row.tag),
  ]);
  const limits = arr(c.challenge)
    .concat(arr(c.evidence))
    .map((v) => (typeof v === 'string' ? v : v.detail || v.title))
    .filter(Boolean);
  return (
    `<div class="iw-detail-intro">${tag(word(c.status))}<h3>${e(c.name || c.symbol)}</h3><p>${e(c.reason)}</p></div>` +
    group([
      [uiText("Reference · USD"), num(c.price), date(c.dates?.quote_date)],
      [uiText("63-day outperformance probability"), pct(pr.probability), uiText("More than 13 bp above SPY")],
      [
        uiText("Target weight"),
        plan.action === 'defer' ? '—' : pct(c.weight),
        plan.action === 'defer' ? uiText("No rebalance proposed") : uiText("Frozen proposal"),
      ],
    ]) +
    `<h3>${uiText("How this evidence affects the assessment")}</h3>${dl([
      [uiText("Operating hypothesis"), h.hypothesis || h.reason || uiText("Unverified")],
      [uiText("Evidence period"), date(proof.period_end)],
      [uiText("Revenue growth YoY"), signed(m.revenue_growth)],
      [uiText("Change in operating margin"), finite(m.margin_change) ? num(m.margin_change * 100) + ` ${uiText("percentage points")}` : '—'],
      [uiText("63-day excess return score from valuation inputs"), signed(c.baseline_score63) + ' → ' + signed(c.forecast63)],
      [
        uiText("Probability range"),
        finite(pr.lower) && finite(pr.upper) ? pct(pr.lower) + ` ${uiText("to")} ` + pct(pr.upper) : uiText("Too few samples to estimate a range"),
      ],
      [uiText("Next metric"), h.observable || uiText("Unregistered")],
      [uiText("Invalidation criteria"), h.invalidation || uiText("Unregistered")],
      [uiText("Verification deadline"), date(h.deadline)],
    ])}${link(proof.source_url || c.source_url, uiText("Original SEC filing"))} ${link(h.notice?.source_url, uiText("Newer earnings release"))} ${link(c.price_url, uiText("Market data source"))}` +
    details(
      uiText("Valuation, raw figures and methodology"),
      (models.length
        ? table([uiText("Model"), uiText("Original assumption · USD/share"), uiText("Current · USD/share"), uiText("Basis")], models)
        : empty(uiText("Insufficient valuation inputs"), c.reason)) +
        (facts.length ? table([uiText("Original metric"), uiText("Same period last year"), uiText("Current period"), uiText("Original unit"), uiText("Tag")], facts) : '') +
        dl([
          [uiText("Filing published"), when(proof.available_at || c.dates?.published_at)],
          [uiText("First retrieved"), when(proof.observed_at)],
          [uiText("Worked example"), when(c.dates?.valuation_at)],
          [uiText("Annualised volatility"), pct(c.volatility)],
          [uiText("Risk sample"), num(c.risk_days, 0) + ` ${uiText("trading days")}`],
        ]) +
        limits.map(foot).join(''),
    )
  );
}
function candidateTable(candidates) {
  if (!candidates.length) return empty(uiText("No companies match the filters"));
  return table(
    [uiText("Company"), uiText("Assessment"), uiText("Reference price · USD"), uiText("Two-model valuation · USD/share"), uiText("63-day outperformance probability")],
    candidates.map((c) => [
      `<button class="iw-symbol" data-act="candidate" data-id="${e(c.symbol)}">${e(c.symbol)}<small>${e(c.name)}</small></button>`,
      tag(word(c.status), c.status === 'eligible' ? 'green' : ''),
      e(num(c.price)),
      e(finite(c.fair_low) && finite(c.fair_high) ? num(c.fair_low) + ' – ' + num(c.fair_high) : '—'),
      finite(c.probability_forecast?.probability)
        ? e(pct(c.probability_forecast.probability))
        : `<span class="iw-muted">${uiText("Abstain")}</span>`,
    ]),
  );
}
function positionsTable(items) {
  return items.length
    ? table(
        [uiText("Business"), uiText("Action"), uiText("Current weight"), uiText("Target weight"), uiText("Share change"), uiText("Reason")],
        items.map((p) => [
          e(p.symbol),
          e(actionNames[p.action] || word(p.action)),
          pct(p.current_weight),
          pct(p.target_weight),
          num(p.quantity),
          e(p.reason),
        ]),
      )
    : empty(uiText("No changes to positions"), uiText("The account keeps its current allocation."));
}
function decision(ctx) {
  const s = ctx.state,
    p = s.latest,
    b = s.book,
    q = p.policy,
    weight = b.equity > 0 && finite(b.cash) ? 1 - b.cash / b.equity : null;
  const risk = [
    [uiText("Total equity exposure"), weight, q.max_exposure],
    [
      uiText("Largest position"),
      b.positions.every((x) => finite(x.weight)) ? Math.max(0, ...b.positions.map((x) => x.weight)) : null,
      q.max_weight,
    ],
    [uiText("Proposed annualised volatility"), p.risk?.volatility, q.max_volatility],
  ];
  const bars = risk
    .map(
      ([k, v, max]) =>
        `<div class="iw-bound"><div><span>${e(k)}</span><b>${pct(v)} <small>/ ${pct(max)} ${uiText("Limit")}</small></b></div>${finite(v) ? gauge(v, max) : `<div class="iw-no-meter">${uiText("No measurable rebalance proposed")}</div>`}</div>`,
    )
    .join('');
  return (
    head(
      ctx,
      uiText("Decisions"),
      uiText("Compare opportunities, cash, risk and transaction costs on the same basis. Simulated orders require manual approval."),
      go('decision/valuation', uiText("Interactive valuation")),
    ) +
    `<div class="iw-grid uneven">${block(actionNames[p.action] || uiText("Review pending"), `<p class="iw-lead">${e(p.summary)}</p><div class="iw-actions">${p.can_approve ? btn('approve', uiText("Review and approve"), p.id, 'primary') : ''}${p.can_reject ? btn('reject', uiText("Record reason for rejection"), p.id) : ''}${btn('snapshot', uiText("View frozen decision"), p.id)}${btn('generate', uiText("Reassess"))}</div>`, date(p.as_of) + ` ${uiText("Close ·")} ` + when(p.created_at) + ` ${uiText("Issued")}`)}${block(uiText("Portfolio risk limits"), bars, `${uiText("Sector cap")} ${pct(q.max_sector, 0)} ${uiText("· No leverage")}`)}</div>` +
    block(
      uiText("Companies in the comparison"),
      `<div class="iw-filter"><label>${uiText("Search")} <input type="search" data-find placeholder="${uiText("Ticker or company")}"></label><label>${uiText("Assessment")} <select data-status><option value="">${uiText("All")}</option>${[...new Set(p.candidates.map((c) => c.status))].map((k) => `<option value="${e(k)}">${e(word(k))}</option>`).join('')}</select></label></div><div data-candidate-table>${candidateTable(p.candidates)}</div>`,
      date(p.as_of) + ` ${uiText("Close · Select a company to check filings, valuation and reasons for abstaining")}`,
    ) +
    block(
      uiText("Target positions and orders"),
      positionsTable(p.positions) +
        details(
          uiText("Simulated ledger and fills"),
          ring(b) +
            (b.orders.length
              ? table(
                  [uiText("Company"), uiText("Submitted"), uiText("Side"), uiText("Shares"), uiText("Status"), uiText("Trade date"), uiText("Fees · USD")],
                  b.orders.map((o) => [
                    e(o.symbol),
                    e(when(o.requested_at)),
                    o.side === 'buy' ? uiText("Buy") : uiText("Sell"),
                    num(o.quantity),
                    e(word(o.status)),
                    e(date(o.execution_day)),
                    num(o.fee),
                  ]),
                )
              : empty(uiText("No orders recorded"))) +
            foot(
              `${uiText("One-way slippage")} ` +
                num(q.slippage_bps) +
                ` ${uiText("bp, order fee")} ` +
                num(q.fee_fixed) +
                ` ${uiText("USD plus")} ` +
                num(q.fee_bps) +
                ` ${uiText("bp of trade value.")}`,
            ),
        ),
    ) +
    details(
      uiText("Research snapshots and decisions"),
      table(
        [uiText("Generated"), uiText("Decisions"), uiText("Review status"), uiText("Frozen record")],
        s.history.map((o) => [
          e(when(o.created)),
          e(actionNames[o.action]),
          e(o.status === 'pending' ? uiText("Ready for review") : word(o.status)),
          btn('snapshot', uiText("View"), o.id),
        ]),
      ) + btn('research-records', uiText("View manual research snapshot")),
    )
  );
}

function learning(ctx) {
  const s = ctx.state,
    m = s.methods,
    c = s.calibration,
    k = m.counts || {},
    comp = m.competition || {},
    oper = c.operating;
  const methods = arr(m.methods),
    attr = arr(m.attributions),
    log = [
      ...arr(c.audit).map((x) => ({ at: x.at, title: word(x.kind), reason: x.reason })),
      ...arr(m.audit).map((x) => ({
        at: x.at || x.created_at,
        title: x.title || word(x.kind || x.status),
        reason: x.reason || x.detail,
      })),
    ].sort((a, b) => String(b.at).localeCompare(String(a.at)));
  const metric = group([
    [uiText("Frozen observations"), num(k.cases, 0), uiText("Includes candidates without a position")],
    [uiText("Market outcomes due"), num(k.matured, 0), uiText("Unique securities and trading dates")],
    [uiText("Independent periods"), num(k.independent_periods, 0), uiText("Overlapping periods assessed separately")],
    [uiText("Trade calibration"), word(c.status), uiText("Tested separately from shadow comparisons")],
  ]);
  const bins = [
    [uiText("Substantiated"), oper.confirmed, 'green'],
    [uiText("Refuted by later filings"), oper.contradicted, 'clay'],
    [uiText("Awaiting next release"), oper.pending, 'gold'],
    [uiText("Data timing invalid"), oper.unscorable, 'gray'],
  ];
  const total = bins.reduce((a, [, n]) => a + n, 0);
  const hist = arr(s.validation.prior)[0]?.operating_validation;
  return (
    head(ctx, uiText("Learning"), uiText("Examine forecast errors, evidence for explanations and whether corrections hold in later samples.")) +
    metric +
    `<div class="iw-grid">${block(uiText("Testing operating hypotheses"), total ? bins.map(([name, n, t]) => `<div class="iw-count"><span>${e(name)}</span>${gauge(n, total || 1, t)}<b>${n}</b></div>`).join('') : empty(uiText("No frozen operating hypotheses")), uiText("Live research · Check the next original filing at the same frequency for the same company"))}${block(
      uiText("Identifiable errors"),
      attr.length
        ? attr
            .slice(0, 3)
            .map(
              (a, i) =>
                `<button class="iw-row-btn" data-act="attribution" data-id="${i}"><b>${e(a.symbol)}</b><span>${e(date(a.as_of))} ${uiText("· Error")} ${signed(a.magnitude_error)}</span></button>`,
            )
            .join('')
        : empty(
            uiText("No shadow forecasts due"),
            uiText("Each observation preserves the initial forecast. Once the outcome is available, check direction, magnitude, benchmark movements and later filings separately."),
          ),
      '',
      hist ? go('validation', uiText("Historical counterexamples")) : '',
    )}</div>` +
    block(
      uiText("How methods compete"),
      `<div class="iw-contest">${[uiText("Propose method"), uiText("Freeze forecast"), uiText("Compare independent periods"), uiText("Retain or retire")].map((t) => `<span>${e(t)}</span>`).join('')}</div>` +
        (methods.length
          ? table(
              [uiText("Shadow method"), uiText("Role or status"), uiText("Frozen count"), uiText("Matured"), uiText("Directional accuracy"), uiText("Mean absolute error")],
              methods.map((a, i) => [
                btn('method', a.name || uiText("Method"), String(i)),
                e(word(a.status)),
                num(a.published, 0),
                num(a.matured, 0),
                pct(a.direction_rate),
                pct(a.mae),
              ]),
            )
          : empty(uiText("Awaiting first eligible method"))) +
        shadowObservations(ctx) +
        details(
          uiText("Evaluation rules and progress"),
          dl([
            [uiText("Current comparison"), m.summary || word(m.status)],
            [
              uiText("Method origin"),
              uiText("Eight fixed controls. If at least six out of eight matured forecasts err in the same direction, the median error can suggest a correction."),
            ],
            ...(comp.training?.synthesis
              ? [
                  [uiText("Bias at proposal"), signed(comp.training.synthesis.raw_median)],
                  [uiText("Fixed controls locked in advance"), comp.fixed_control_name],
                  [uiText("Frozen adjustment"), num(comp.training.synthesis.offset_bp, 0) + ` ${uiText("basis points")}`],
                  [uiText("Training periods with same-direction errors"), num(comp.training.synthesis.same_direction_periods, 0) + ' / 8'],
                ]
              : []),
            [uiText("Training period"), num(comp.training_periods, 0)],
            [uiText("Subsequent validation period"), num(comp.validation_periods, 0)],
            [uiText("Trading authority"), uiText("Shadow methods compete for research use. Position increases still require probability and magnitude checks, portfolio risk controls and manual approval.")],
          ]),
        ),
      uiText("All methods use the same subject, start date, horizon and fees."),
    ) +
    block(uiText("Do the observation rules improve forecasts?"), worldExperiments(ctx), uiText("Reconstructed from historical filings and daily prices. Forward observations are counted separately.")) +
    block(
      uiText("Corrections, withdrawals and research notes"),
      (log.length
        ? `<ol class="iw-timeline">${log
            .slice(0, 18)
            .map(
              (x) =>
                `<li><time>${e(when(x.at))}</time><b>${escapeRaw(x.title)}</b><p>${e(typeof x.reason === 'string' ? x.reason : uiText("Record frozen"))}</p></li>`,
            )
            .join('')}</ol>`
        : empty(uiText("No model changes recorded"))) +
        details(
          uiText("Trade probabilities and drift monitoring"),
          arr(c.rows)
            .map(
              (r) =>
                `<div class="iw-reason"><b>${e(r.name)}</b><span>${e(r.value)}</span><p>${e(r.detail)}</p></div>`,
            )
            .join(''),
        ),
      c.summary,
      c.can_withdraw ? btn('withdraw', uiText("Withdraw calibration model")) : '',
    )
  );
}

function validation(ctx) {
  const s = ctx.state,
    hold = s.validation.holdout,
    groups = arr(hold.cohorts);
  const first = groups[0]?.id || 'prior';
  const tabs = [
    ...groups.map((v) => [v.id, v.name || v.id]),
    ...(s.validation.prior.length ? [['prior', uiText("2024 historical control")]] : []),
    ['forward', uiText("Forward observations")],
  ];
  return (
    head(ctx, uiText("Validation"), uiText("Compare forecasts, portfolios and benchmarks using the information available at the time.")) +
    block(
      uiText("Does the strategy beat the benchmark?"),
      `<div class="iw-filter"><label>${uiText("Validation sample")} <select data-cohort>${tabs.map(([id, name]) => `<option value="${e(id)}" ${id === first ? 'selected' : ''}>${e(name)}</option>`).join('')}</select></label></div><div data-verification></div>`,
      uiText("Actual closes, simulated costs and comparable benchmarks"),
    ) +
    block(
      uiText("Evidence and limitations"),
      (hold.conclusion
        ? foot(
            typeof hold.conclusion === 'string'
              ? hold.conclusion
              : hold.conclusion.detail || hold.conclusion.summary || uiText("See the results for each cohort."),
          )
        : '') +
        details(
          uiText("Sample sources, limitations and cost assumptions"),
          [...new Set([...arr(hold.limitations), ...arr(s.validation.prior_limits)])]
            .map((v) => foot(typeof v === 'string' ? v : v.detail || ''))
            .join('') +
            [
              ...new Set(
                [...arr(hold.sources), ...arr(s.validation.prior_sources)]
                  .map((x) => (typeof x === 'string' ? x : x?.url))
                  .filter(Boolean),
              ),
            ]
              .map((u, i) => link(u, `${uiText("Data source")} ` + (i + 1)))
              .join(' · '),
        ) +
        details(uiText("Check real positive and negative examples"), `<div data-study-examples></div>`),
      uiText("A single historical cohort, uncertain proceeds from delisted rights and later revisions limit the conclusions."),
    )
  );
}

function forwardVariants(s) {
  const f = s.forward;
  return [
    ['full', f.portfolio],
    ['spy_70', f.limited],
    ['spy_100', f.benchmark],
  ].map(([id, m]) => ({
    id,
    name: seriesNames[id],
    return_pct: m.total,
    max_drawdown: m.drawdown,
    sharpe: m.sharpe,
    trades:
      id === 'full'
        ? s.book.orders.filter((o) => ['filled', 'executed', 'settled'].includes(o.status)).length
        : null,
  }));
}

function lineChart(host, rows, initial, source) {
  if (!rows.length || !finite(initial) || initial <= 0) {
    host.innerHTML = empty(
      uiText("No comparable equity curves"),
      uiText("Awaiting actual closing prices or resolution of pricing gaps."),
    );
    return;
  }
  const keys = ['full', 'spy_70', 'spy_100'];
  const selected = new Set(keys);
  let selectedIndex = rows.length - 1;
  host.innerHTML =
    '<div class="iw-legend">' +
    keys
      .map(
        (key) =>
          `<label><input type="checkbox" value="${key}" checked>` +
          `<i style="background:${colors[key]}"></i>${e(seriesNames[key])}</label>`,
      )
      .join('') +
    '</div><div data-plot></div>' +
    `<label class="iw-range">${uiText("Observation date")} ` +
    `<input type="range" min="0" max="${rows.length - 1}" value="${selectedIndex}"></label>` +
    '<div data-reading class="iw-readout" aria-live="polite"></div>' +
    foot(source) +
    details(
      uiText("View daily values · USD"),
      table(
        [uiText("Closing date"), ...keys.map((key) => seriesNames[key])],
        rows.map((row) => [e(row.date), ...keys.map((key) => num(row[key]))]),
      ),
    );
  const range = host.querySelector('input[type=range]');

  function draw() {
    const returns = rows
      .flatMap((row) => [...selected].map((key) => row[key]).filter(finite))
      .map((equity) => equity / initial - 1);
    const box = host.querySelector('[data-plot]');
    const readout = host.querySelector('[data-reading]');
    range.value = selectedIndex;
    const current = rows[selectedIndex];
    readout.textContent =
      date(current.date) +
      '  ' +
      [...selected]
        .map(
          (key) =>
            seriesNames[key] +
            ' ' +
            (finite(current[key]) ? signed(current[key] / initial - 1) : uiText("Data gap")),
        )
        .join('  ·  ');
    if (!returns.length) {
      box.innerHTML = empty(uiText("No comparable observations in this selection"));
      return;
    }

    const minReturn = Math.min(0, ...returns);
    const maxReturn = Math.max(0, ...returns);
    const padding = Math.max((maxReturn - minReturn) * 0.08, 0.005);
    const low = minReturn - padding;
    const high = maxReturn + padding;
    const width = Math.max(300, Math.min(960, Math.round(box.getBoundingClientRect().width || 700)));
    const height = 202;
    const left = 48;
    const right = width - 12;
    const top = 16;
    const bottom = height - 27;
    const x = (index) => left + ((right - left) * index) / Math.max(1, rows.length - 1);
    const y = (equity) => bottom - ((equity / initial - 1 - low) / (high - low)) * (bottom - top);

    const guides = Array.from({ length: 4 }, (_, i) => {
      const rate = low + ((high - low) * i) / 3;
      const guideY = y((1 + rate) * initial);
      return (
        `<path d="M${left} ${guideY}H${right}" class="iw-gridline"/>` +
        `<text x="${left - 6}" y="${guideY + 4}" text-anchor="end">${e(pct(rate, 1))}</text>`
      );
    }).join('');
    const paths = [...selected]
      .map((key) => {
        let path = '';
        let startSegment = true;
        rows.forEach((row, index) => {
          if (!finite(row[key])) {
            // Start a new segment after a gap instead of joining across missing prices.
            startSegment = true;
            return;
          }
          path += (startSegment ? ' M' : ' L') + x(index).toFixed(2) + ' ' + y(row[key]).toFixed(2);
          startSegment = false;
        });
        return (
          `<path d="${path}" stroke="${colors[key]}" stroke-width="2.4" fill="none" stroke-linejoin="round"/>` +
          (finite(current[key])
            ? `<circle cx="${x(selectedIndex)}" cy="${y(current[key])}" r="3.6" fill="${colors[key]}">` +
              `<title>${e(seriesNames[key])} ${num(current[key])} USD</title></circle>`
            : '')
        );
      })
      .join('');
    box.innerHTML =
      `<svg class="iw-chart" viewBox="0 0 ${width} ${height}" role="img" ` +
      `aria-label="${uiText("Cumulative net price return from equal starting capital")}">` +
      guides +
      `<path d="M${left} ${y(initial)}H${right}" class="iw-zero"/>` +
      `<path d="M${x(selectedIndex)} ${top}V${bottom}" class="iw-cursor"/>` +
      paths +
      `<text x="${left}" y="${height - 6}">${e(rows[0].date)}</text>` +
      `<text x="${right}" y="${height - 6}" text-anchor="end">${e(rows.at(-1).date)}</text></svg>`;

    box.onpointerdown = (event) => {
      const rect = box.getBoundingClientRect();
      selectedIndex = Math.min(
        rows.length - 1,
        Math.max(
          0,
          Math.round(
            ((((event.clientX - rect.left) / rect.width) * width - left) / (right - left)) *
              (rows.length - 1),
          ),
        ),
      );
      draw();
    };
  }

  host.querySelectorAll('input[type=checkbox]').forEach(
    (checkbox) =>
      (checkbox.onchange = () => {
        if (checkbox.checked) selected.add(checkbox.value);
        else selected.delete(checkbox.value);
        draw();
      }),
  );
  range.oninput = () => {
    selectedIndex = Number(range.value);
    draw();
  };
  draw();
}

async function comparison(ctx, key) {
  const s = ctx.state,
    host = ctx.root.querySelector('[data-verification]');
  const archive = s.validation.holdout,
    group = key === 'prior' ? s.validation.prior[0] : arr(archive.cohorts).find((v) => v.id === key);
  const f = key === 'forward',
    variants = f ? forwardVariants(s) : arr(group?.variants),
    cal = group?.calibration || {},
    ab = group?.ablation || {};
  function variantName(r) {
    return seriesNames[r.id] || r.name || r.id;
  }
  const rows = variants.map((r) => [
    e(variantName(r)),
    e(signed(r.return_pct)),
    e(pct(r.max_drawdown)),
    e(finite(r.sharpe) ? num(r.sharpe, 3) : '—'),
    e(num(r.trades, 0)),
  ]);
  const time = f
    ? `${date(s.forward.started)} ${uiText("onward ·")} ${num(s.forward.sessions, 0)} ${uiText("closes")}`
    : `${date(group?.start)} ${uiText("to")} ${date(group?.end)} · ${num(group?.session_count, 0)} ${uiText("trading days")}`;
  host.innerHTML =
    `<p class="iw-chart-title">${uiText("Cumulative net price return")} <span>${e(time)}</span></p><div class="iw-plot-box" data-series><p class="iw-caption" role="status">${uiText("Loading trading day…")}</p></div>` +
    (rows.length
      ? table([uiText("Portfolio or ablation"), uiText("Net return"), uiText("Maximum drawdown"), uiText("Annualised Sharpe ratio"), uiText("Fills")], rows)
      : empty(uiText("No verified results in this batch"))) +
    (!f
      ? details(
          uiText("Samples, abstentions and incremental effects"),
          dl([
            [uiText("Members"), arr(group?.symbols).join('、') || uiText("See frozen universe")],
            [uiText("Decision count"), num(group?.decision_count, 0)],
            [uiText("With valuation scores"), num(cal.forecast_count, 0)],
            [uiText("Verifiable outcomes"), num(cal.observed_labels, 0)],
            [uiText("Maximum non-overlapping windows"), num(cal.max_nonoverlapping_windows, 0)],
            [
              uiText("Issuer distribution of scores"),
              Object.entries(cal.scored_by_symbol || {})
                .map(([k, n]) => k + ' ' + n + ` ${uiText("in total")}`)
                .join('、') || uiText("See archived segment results"),
            ],
            [uiText("Cross-period exclusions"), num(cal.purged, 0)],
            [uiText("Published probabilities"), num(cal.probability_count, 0)],
            [uiText("Brier score"), num(cal.brier, 4)],
            [uiText("Valuation scores changed by ablation"), num(ab.changed_score_count, 0)],
            [uiText("Conclusion"), ab.detail || group?.detail || uiText("Test out-of-sample returns and method attribution separately.")],
          ]) +
            arr(group?.limitations || group?.coverage?.limitations)
              .map(foot)
              .join(''),
        )
      : foot(uiText("Forward results use shared closes after the first issued decision. Return and risk stay blank without valid observations.")));
  if (!f && group?.status === 'unidentified')
    host.insertAdjacentHTML(
      'afterbegin',
      empty(uiText("Could not fully verify performance for this strategy group"), group.coverage?.reason || uiText("Members retained. Missing market values are blank.")),
    );
  const box = host.querySelector('[data-series]');
  try {
    const data = await ctx.api('/api/validation/curve/' + encodeURIComponent(key));
    if (!box.isConnected) return;
    const base = f ? s.book.initial_cash : archive.initial_cash || s.book.initial_cash;
    lineChart(
      box,
      arr(data.rows),
      base,
      f
        ? uiText("Based on the simulated ledger and matching SPY daily prices. Amounts in USD.")
        : uiText("Based on frozen historical prices and the cost ledger. Curves show cumulative price returns."),
    );
  } catch (error) {
    if (box.isConnected) box.innerHTML = empty(uiText("Equity series temporarily unavailable"), error.message);
  }
}
function snapshot(ctx, id) {
  return ctx.api('/api/decisions/' + encodeURIComponent(id)).then((p) => {
    ctx.openDetail(
      uiText("Frozen decision"),
      `<h3>${e(actionNames[p.action] || p.action)}</h3><p>${e(p.summary)}</p>${dl([
        [uiText("Generated at"), when(p.created_at)],
        [uiText("Reference prices"), date(p.as_of)],
        [uiText("Approval deadline"), when(p.expires_at)],
        [uiText("Record checksum"), p.edition],
        [uiText("Approval status"), p.status === 'pending' ? uiText("Awaiting review") : word(p.status)],
        [uiText("Review rationale"), p.review_reason || uiText("None yet")],
      ])}${positionsTable(p.positions)}${details(
        uiText("Candidates at decision time"),
        table(
          [uiText("Business"), uiText("Original evidence"), uiText("63-day excess return score"), uiText("Probability of outperformance")],
          arr(p.candidates).map((c) => [
            e(c.symbol),
            e(c.reason),
            signed(c.forecast63),
            pct(c.probability_forecast?.probability),
          ]),
        ),
      )}`,
    );
  });
}
const field = (name, title, type = 'text', value = '') =>
  `<label class="form-field">${e(title)}<input name="${e(name)}" type="${e(type)}" value="${e(value)}" required></label>`;
function form(ctx, title, intro, fields, save, submit = uiText("Save")) {
  const b = ctx.openDetail(
    title,
    `<p>${e(intro)}</p><form class="wb-form">${fields}<p class="form-msg" role="alert"></p><button class="btn btn-primary">${e(submit)}</button></form>`,
  );
  ctx.bindForm(b.querySelector('form'), async (v, f) => {
    await save(v, f);
    ctx.closeDetail();
    await ctx.reload();
    ctx.notify(uiText("Saved"));
  });
}
function settings(ctx) {
  const s = ctx.state,
    q = s.research_settings,
    b = ctx.openDetail(
      uiText("Run settings"),
      `<h3>${uiText("System decisions and shadow observations")}</h3>${dl([
        [uiText("Current status"), s.settings.enabled ? uiText("Automatic runs") : uiText("Automatic research paused")],
        [uiText("Run time"), s.settings.frequency],
        [uiText("Today’s tasks"), s.settings.used_today + ' / ' + s.settings.daily_limit],
      ])}${btn('toggle', s.settings.enabled ? uiText("Pause automatic research") : uiText("Enable automatic research"))}<hr><h3>${uiText("Company and topic research")}</h3><form class="wb-form"><label><input name="enabled" type="checkbox" ${q.enabled ? 'checked' : ''}> ${uiText("Refresh the research universe periodically")}</label>${field('scope', uiText("Companies or topics, separated by commas"), 'text', q.scope)}${field('interval_hours', uiText("Interval · hours"), 'number', q.interval_hours)}${field('daily_limit', uiText("Daily task limit"), 'number', q.daily_limit)}${field('model_daily_limit', uiText("Daily model call limit"), 'number', q.model_daily_limit)}<p class="form-msg" role="alert"></p><button class="btn btn-primary">${uiText("Save research settings")}</button></form>`,
    );
  b.querySelector('[data-act=toggle]').onclick = async (ev) => {
    const button = ev.currentTarget;
    button.disabled = true;
    try {
      await ctx.api('/api/decisions/settings', { enabled: !s.settings.enabled });
      ctx.closeDetail();
      await ctx.reload();
    } catch (error) {
      button.disabled = false;
      ctx.notify(error.message);
    }
  };
  ctx.bindForm(b.querySelector('form'), async (v, f) => {
    await ctx.api('/api/settings', {
      enabled: f.elements.enabled.checked,
      scope: v.scope,
      interval_hours: +v.interval_hours,
      daily_limit: +v.daily_limit,
      model_daily_limit: +v.model_daily_limit,
    });
    ctx.closeDetail();
    await ctx.reload();
    ctx.notify(uiText("Settings updated"));
  });
}
async function records(ctx) {
  const s = await ctx.api('/api/state');
  const b = ctx.openDetail(
    uiText("Research records"),
    details(
      `${uiText("Frozen research snapshot ·")} ` + s.snapshots.length,
      s.snapshots
        .map(
          (x) =>
            `<button class="iw-row-btn" data-record="${escapeRaw(x.id)}"><b>${escapeRaw(x.title)}</b><span>${e(date(x.created_at))}</span></button>`,
        )
        .join('') || empty(uiText("No research snapshots yet")),
    ) +
      details(
        `${uiText("Notes and sources ·")} ` + s.notes.length,
        s.notes
          .map(
            (n) =>
              `<div class="iw-reason"><b>${escapeRaw(n.query)}</b><p>${escapeRaw(n.text)}</p>${link(n.source_url, uiText("Original source"))}</div>`,
          )
          .join('') || empty(uiText("No manual notes yet")),
      ) +
      details(
        uiText("Archived manual simulation ledger"),
        foot(uiText("New orders use the system decision approval process.")) +
          table(
            [uiText("Security"), uiText("Date"), uiText("Side"), uiText("Status")],
            arr(s.portfolio.trades).map((t) => [
              e(t.symbol || t.ticker),
              e(date(t.requested_at || t.created_at)),
              t.side === 'buy' ? uiText("Buy") : uiText("Sell"),
              e(word(t.status)),
            ]),
          ),
      ) +
      go('decision/valuation', uiText("Compare valuation snapshots")),
  );
  b.querySelectorAll('[data-record]').forEach(
    (n) =>
      (n.onclick = async () => {
        try {
          const [a, obs] = await Promise.all([
            ctx.api('/api/snapshots/' + n.dataset.record),
            ctx.api('/api/snapshots/' + n.dataset.record + '/observations'),
          ]);
          ctx.openDetail(
            a.title,
            dl([
              [uiText("Generated"), when(a.created_at)],
              [uiText("Share price · USD"), num(a.price)],
              [uiText("Original assessment"), a.judgment || uiText("Not supplied")],
            ]) +
              table(
                [uiText("Forecast or metric"), uiText("Status"), uiText("Actual")],
                arr(obs.rows).map((v) => [
                  e(v.indicator || v.name || v.title || uiText("Operating metric")),
                  e(word(v.status)),
                  e(finite(v.actual) ? num(v.actual) : (v.actual?.value ?? '—')),
                ]),
              ),
          );
        } catch (error) {
          ctx.notify(error.message);
        }
      }),
  );
}
export async function renderWorkbench(ctx, key) {
  const root = ctx.root,
    s = ctx.state;
  root.innerHTML =
    '<div class="iw-workspace">' +
    { overview, cognition, decision, learning, validation }[key](ctx) +
    '</div>';
  const cSelect = root.querySelector('[data-filter=world]');
  if (cSelect) {
    cSelect.onchange = () => worldSelection(ctx, cSelect.value);
    worldSelection(ctx, cSelect.value);
  }
  const selector = root.querySelector('[data-cohort]');
  if (selector) {
    selector.onchange = () => comparison(ctx, selector.value);
    await comparison(ctx, selector.value);
    const target = root.querySelector('[data-study-examples]');
    if (target) {
      const list = s.validation.holdout.examples;
      const examples = Array.isArray(list)
        ? list
        : Object.values(list || {}).flatMap((x) => (Array.isArray(x) ? x : [x]));
      target.innerHTML = examples.length
        ? examples
            .slice(0, 8)
            .map(
              (r) =>
                `<div class="iw-reason"><b>${e(r.symbol || r.name || r.title || uiText("Historical observation"))}</b><p>${e(r.detail || r.reason || r.description || (finite(r.gross_excess) ? date(r.entry) + ` ${uiText("to")} ` + date(r.target) + `${uiText(", actual return relative to SPY")} ` + signed(r.gross_excess) + `${uiText(", original valuation score")} ` + signed(r.forecast63) + '。' : uiText("Reconstructed from information available at the time")))}</p>${link(r.filing_url || r.url || r.source_url || r.operating_facts?.url, uiText("Source material"))}</div>`,
            )
            .join('')
        : foot(uiText("Check samples and original sources in the cohort table."));
    }
  }
  const find = root.querySelector('[data-find]'),
    status = root.querySelector('[data-status]');
  if (find && status) {
    const update = () => {
      const probe = find.value.trim().toLowerCase();
      root.querySelector('[data-candidate-table]').innerHTML = candidateTable(
        s.latest.candidates.filter(
          (c) =>
            (!status.value || c.status === status.value) &&
            (!probe || (c.symbol + ' ' + c.name).toLowerCase().includes(probe)),
        ),
      );
    };
    find.oninput = update;
    status.onchange = update;
  }
  root.onclick = async (ev) => {
    const node = ev.target.closest('[data-act]');
    if (!node || !root.contains(node)) return;
    const a = node.dataset.act,
      id = node.dataset.id;
    try {
      if (a === 'measure') measurement(ctx, id);
      if (a === 'world-example') reconstruct(ctx, Number(id));
      if (a === 'candidate') {
        const c = s.latest.candidates.find((v) => v.symbol === id);
        if (c) ctx.openDetail(c.symbol + ` ${uiText("· Rationale")}`, candidateBody(c, s.latest));
      }
      if (a === 'snapshot') await snapshot(ctx, id);
      if (a === 'settings') settings(ctx);
      if (a === 'job') ctx.showJob(id);
      if (a === 'hypothesis') ctx.showHypothesisForm();
      if (a === 'note')
        form(
          ctx,
          uiText("Add research note"),
          uiText("Record sources, facts and your interpretation."),
          field('query', uiText("Company or topic")) +
            `<label class="form-field">${uiText("Research note")}<textarea name="text" maxlength="8000" required></textarea></label><label class="form-field">${uiText("Source link")}<input type="url" name="source_url"></label>`,
          (v) => ctx.api('/api/notes', v),
        );
      if (a === 'research')
        form(
          ctx,
          uiText("Research a company or topic"),
          uiText("Tickers are matched to issuers. Topic material can be saved as unverified leads."),
          field('query', uiText("Company, ticker or topic")),
          (v) => ctx.api('/api/jobs', v),
          uiText("Start research"),
        );
      if (a === 'research-records') await records(ctx);
      if (a === 'refresh' || a === 'generate') {
        node.disabled = true;
        try {
          await ctx.api(
            a === 'refresh' ? '/api/jobs' : '/api/decisions/generate',
            a === 'refresh' ? { kind: 'strategy', query: uiText("Verify disclosures, prices and portfolio") } : {},
          );
          await ctx.reload();
          ctx.notify(a === 'refresh' ? uiText("Queued for collection") : uiText("Current proposal checked"));
        } finally {
          node.disabled = false;
        }
      }
      if (a === 'withdraw')
        form(
          ctx,
          uiText("Withdraw calibration model"),
          uiText("Explain why the evidence no longer holds. Pending position increases will be rechecked."),
          field('reason', uiText("Reason for withdrawal")),
          (v) =>
            ctx.api('/api/decisions/model/rollback', {
              reason: v.reason,
              expected: s.calibration.review_token,
            }),
          uiText("Confirm withdrawal"),
        );
      if (a === 'reject' || a === 'approve') {
        const approve = a === 'approve',
          b = ctx.openDetail(
            approve ? uiText("Approve simulation") : uiText("Reject simulation"),
            `<p>${e(s.latest.summary)}</p>${positionsTable(s.latest.positions)}<form class="wb-form">${approve ? `<label><input type="checkbox" required> ${uiText("I checked the research snapshot, positions and simulated costs")}</label>` : field('reason', uiText("Reason for rejection"))}<p class="form-msg" role="alert"></p><button class="btn btn-primary">${approve ? uiText("Confirm simulation approval") : uiText("Confirm rejection")}</button></form>`,
          );
        ctx.bindForm(b.querySelector('form'), async (v) => {
          await ctx.api(
            '/api/decisions/' + encodeURIComponent(id) + '/' + a,
            approve ? {} : { reason: v.reason },
          );
          ctx.closeDetail();
          await ctx.reload();
        });
      }
      if (a === 'method') {
        const m = s.methods.methods[Number(id)];
        ctx.openDetail(
          m.name,
          dl([
            [uiText("Method"), m.formula || m.description],
            [uiText("Competition status"), word(m.status)],
            [uiText("Frozen"), num(m.published, 0)],
            [uiText("Due"), num(m.matured, 0)],
            [uiText("Mean absolute error"), pct(m.mae)],
            [uiText("Directional accuracy"), pct(m.direction_rate)],
          ]),
        );
      }
      if (a === 'attribution') {
        const m = s.methods.attributions[Number(id)];
        ctx.openDetail(
          `${uiText("Error attribution ·")} ` + m.symbol,
          dl([
            [uiText("Reference date"), date(m.as_of)],
            [uiText("Predicted excess return"), signed(m.predicted_excess)],
            [uiText("Actual excess return"), signed(m.actual_excess)],
            [uiText("Magnitude error"), pct(m.magnitude_error)],
            [uiText("Benchmark surprise"), signed(m.benchmark_surprise)],
            [uiText("Operating check for the same period"), word(m.operating_status)],
            [uiText("Unexplained"), m.unknown_reason || uiText("A single price outcome cannot identify every cause.")],
          ]),
        );
      }
    } catch (error) {
      ctx.notify(error.message || uiText("Operation incomplete"));
    }
  };
}

function measurement(ctx, id) {
  const row = ctx.state.world.rows.find((o) => o.id === id);
  if (!row) return;
  const format = row.unit === 'ratio' ? pct : num;
  ctx.openDetail(
    row.title,
    dl([
      [uiText("Company"), row.symbol],
      [uiText("Period"), date(row.period_start) + ` ${uiText("to")} ` + date(row.period_end)],
      [uiText("Current period"), format(row.current)],
      [uiText("Prior period or baseline"), format(row.previous)],
      [uiText("Calculation method"), row.method],
      [uiText("Available at"), when(row.available_at)],
      [uiText("Actual retrieval"), when(row.observed_at)],
      [uiText("Evidence status"), row.window_reason || row.reason],
    ]) +
      arr(row.limitations).map(foot).join('') +
      link(row.source_url, uiText("Source material")) +
      details(
        uiText("Originals by period"),
        arr(row.sources)
          .map((o) => link(o.source_url || o.url, o.accession || o.end || uiText("Source document")))
          .join(' · ') +
          arr(row.newer_sources)
            .map(
              (o) =>
                '<p>' +
                e(
                  (o.form || uiText("Disclosure")) +
                    ' · ' +
                    (o.period_end || uiText("Period pending review")) +
                    ` ${uiText("· Published")} ` +
                    date(o.available_at),
                ) +
                ' ' +
                link(o.source_url, o.role === 'newer_periodic_filing' ? uiText("Newer periodic filing") : uiText("Newer earnings release")) +
                '</p>',
            )
            .join(''),
      ),
  );
}
function reconstruct(ctx, index) {
  const g = ctx.state.world.retrospective.groups[index];
  const pairs = [
    ['confirmed', uiText("Confirmed")],
    ['refuted', uiText("Refuted by later data")],
    ['insufficient', uiText("Insufficient inputs")],
  ];
  ctx.openDetail(
    g.title + ` ${uiText("· Historical check")}`,
    pairs
      .map(([k, name]) => {
        const a = g.examples?.[k];
        if (!a) return '';
        const c = a.check || {};
        return `<section class="iw-example"><h3>${e(name)} · ${e(a.symbol)}</h3>${dl([
          [uiText("Original period end"), date(a.period_end)],
          [uiText("Original hypothesis"), a.hypothesis?.claim || a.reason || uiText("More data needed")],
          [uiText("Forecast target"), pct(c.target)],
          [uiText("Actual"), pct(c.actual)],
          [uiText("No-change baseline"), pct(c.baseline)],
          [uiText("Next period end"), date(c.period_end)],
        ])}${link(a.source_url, uiText("Original data"))} ${link(c.source_url, uiText("Subsequent source"))}</section>`;
      })
      .join(''),
  );
}

function shadowObservations(ctx) {
  const m = ctx.state.methods,
    rows = arr(m.pending_forecasts),
    names = new Map(arr(m.methods).map((x) => [x.id, x.name]));
  return details(
    `${uiText("View frozen shadow assessments · Latest")} ` + rows.length + ` ${uiText("items")}`,
    rows.length
      ? table(
          [uiText("Business"), uiText("Reference date"), uiText("Method"), uiText("Frozen excess estimate"), uiText("Actual outcome")],
          rows.map((x) => [
            e(x.symbol),
            e(date(x.as_of)),
            e(names.get(x.method_id) || x.method_name || uiText("Shadow method")),
            signed(x.predicted_excess),
            e(x.missing_reason || uiText("Awaiting maturity")),
          ]),
        )
      : empty(uiText("No pending records")),
  );
}
