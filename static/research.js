const pageSessions = new WeakMap();
const money = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 });
const priceFormat = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percentage = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 2 });
const stages = ['变化', '稀缺资源', '利润机制', '企业'];
const seriesColours = ['#31644f', '#b57156', '#617d8b'];
const seriesLabels = {
  revenue: '营业收入',
  operating_income: '营业利润',
  operating_cashflow: '经营现金流',
  capex: '资本开支',
  fcf: '自由现金流代理',
  services_revenue: '服务收入',
  cash: '现金及等价物',
  marketable_securities: '有价证券',
  debt: '有息债务',
  shares: '期末股数',
};
const parameterInfo = {
  growth: ['收入年增长率', -30, 50, '五个预测年度使用同一增长率。'],
  margin: ['营业利润率', 1, 80, '营业利润占当年收入的比例。'],
  tax: ['经营所得税率', 0, 60, '用于把营业利润换算为税后经营利润。'],
  reinvest: ['再投资率', 0, 95, '从税后经营利润中扣除的再投资比例。'],
  wacc: ['加权平均资本成本', 1.5, 35, '用于折现企业自由现金流。'],
  terminal: ['永续增长率', -5, 10, '显性预测期后现金流的固定增长率，须低于折现率。'],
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
  return String(value ?? '').replace(
    /[&<>"']/g,
    (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]
  );
}
function finite(value) {
  return typeof value === 'number' && Number.isFinite(value);
}
function num(value) {
  return finite(value) ? money.format(value) : '缺失';
}
function price(value) {
  return finite(value) ? priceFormat.format(value) : '缺失';
}
function pct(value) {
  return finite(value) ? percentage.format(value) : '缺失';
}
function yi(value) {
  return finite(value) ? num(value / 100) : '缺失';
}
function delta(value, formatter) {
  return finite(value) ? (value > 0 ? '+' : '') + formatter(value) : '不可比';
}
function date(value) {
  return typeof value === 'string' && value.length ? value.slice(0, 10) : '日期待核验';
}
function timestamp(value) {
  if (typeof value !== 'string' || !value) return '时间待核验';
  return value.replace('T', ' ').replace(/(?:\.\d+)?Z$/, ' UTC');
}
function safeUrl(raw) {
  try {
    const url = new URL(raw);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : '';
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
  if (!entry) return '<span class="rs-muted">未关联原文</span>';
  const primary = safeUrl(entry.url),
    ir = safeUrl(entry.ir_url);
  return (
    link(primary || ir, text || entry.title || id) +
    (primary && ir && ir !== primary ? ' ' + link(ir, '投资者关系备援') : '')
  );
}
function factsSource(company, rows) {
  const ids = [...new Set(rows.map((row) => row?.source_id).filter(Boolean))];
  if (!ids.length) return '<span>原始来源待核验</span>';
  const newest = ids[ids.length - 1];
  return (
    source(company, newest, ids.length === 1 ? '财报原文' : '最近财报') +
    (ids.length > 1 ? '<span>逐项来源见数值表</span>' : '')
  );
}
function label(company, key) {
  return company.definitions?.[key]?.label || seriesLabels[key] || key;
}
function dateRange(years) {
  return years.length > 1
    ? years[0].year + '–' + years[years.length - 1].year + ' 财年'
    : years.length
      ? years[0].year + ' 财年'
      : '期间待核验';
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
    stale: '部分财报已过期',
    failed: '最近一次财报刷新失败',
    partial: '财报部分可用',
    missing: '财报来源待补充',
  };
  if (!financial || !labels[financial.status]) return '';
  return (
    '<aside class="rs-data-status" role="status">' +
    icon('time', 16) +
    '<div><strong>' +
    h(labels[financial.status]) +
    '</strong><p>' +
    h(financial.detail || '正在展示最近一次取得的资料。') +
    ' · 上次核对 ' +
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
    mainHead('研究工作区', title, '尚无核验通过的公司资料。') +
    empty('在研究总览获取财报后，这里会显示可检查的资料。', button('前往研究总览', 'overview')) +
    '</div>';
  action(app, (act) => {
    if (act === 'overview') app.ctx.navigate('overview');
  });
}
function sourceDrawer(ctx, company) {
  const entries = Object.entries(company.sources || {});
  ctx.openDetail(
    '原始资料',
    '<div class="rs-drawer"><p>所有金额和判断均可回到对应期间的原文。</p>' +
      (entries.length
        ? entries
            .map(
              ([id, s]) =>
                '<article><strong>' +
                h(s.title || id) +
                '</strong><p>' +
                h([s.period, s.filed_at && '备案 ' + date(s.filed_at)].filter(Boolean).join(' · ')) +
                '</p>' +
                source(company, id, '查看原文') +
                '</article>'
            )
            .join('')
        : note('当前资料尚未关联原文。')) +
      '<p class="rs-foot">资料取回 ' +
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
        const text = typeof item === 'string' ? item : item?.text || item?.claim || '说明待补充。';
        const sources = Array.isArray(item?.source_ids) ? item.source_ids : item?.source_id ? [item.source_id] : [];
        const metadata = typeof item === 'object' && item ? [item.kind, item.locator].filter(Boolean).join(' · ') : '';
        return (
          '<li>' +
          h(text) +
          (metadata ? '<small class="rs-evidence-meta">' + h(metadata) + '</small>' : '') +
          (sources.length
            ? '<div class="rs-evidence-links">' +
              sources.map((id) => source(company, id, '查看依据')).join('') +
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
  if (!data) return empty('选择一个节点或关系可查看研究依据。');
  return (
    '<div class="rs-detail-heading"><div class="rs-chip rs-chip-sage">' +
    h(kind) +
    '</div><h3>' +
    h(data.label || data.title || '研究依据') +
    '</h3>' +
    (data.detail ? '<p>' + h(data.detail) + '</p>' : '') +
    '</div><div class="rs-evidence-grid"><section><h4><i class="rs-square rs-pos"></i>支持依据</h4>' +
    evidenceRows(company, data.evidence, '尚未记录支持依据。') +
    '</section><section><h4><i class="rs-square rs-neg"></i>反证与风险</h4>' +
    evidenceRows(company, data.counterevidence, '尚未记录可核验反证。') +
    '</section></div><div class="rs-condition">' +
    icon('scope', 17) +
    '<div><strong>成立条件</strong><p>' +
    h(data.condition || '成立条件待补充。') +
    '</p></div></div>'
  );
}
function tableWrap(headings, body, caption = '') {
  return (
    '<div class="rs-table-wrap" tabindex="0" role="region" aria-label="' +
    h(caption || '数值表') +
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
  if (!company) return missingCompany(app, '机会地图');
  const nodes = company.graph?.nodes || [],
    edges = company.graph?.edges || [];
  const stageIcons = ['branch', 'stack', 'cycle', 'firm'];
  const byId = new Map(nodes.map((n, i) => [String(n.id), i]));
  const main = primaryPath(nodes, edges);
  let simple = window.matchMedia('(max-width: 730px)').matches && main.size > 0 && main.size < nodes.length,
    selected = { kind: 'n', ix: 0 };
  const count = nodes.length + ' 个节点 · ' + edges.length + ' 条关系';
  const period = dateRange(company.years || []);
  ctx.root.innerHTML =
    '<div class="rs" data-rs-page="map">' +
    mainHead(
      '机制研究 · ' + company.ticker,
      '机会地图',
      '沿着因果关系检查一项变化如何影响企业利润。',
      button('原始资料', 'sources', 'book')
    ) +
    sourceStatus(ctx) +
    '<section class="rs-card rs-map-card">' +
    cardHead(
      company.graph?.title || '哪些变化会传导到企业利润？',
      company.name + ' · ' + count,
      nodes.length > main.size
        ? '<div class="rs-segment" role="group" aria-label="关系图范围"><button type="button" data-rs-act="full" aria-pressed="true">完整图</button><button type="button" data-rs-act="simple" aria-pressed="false">主路径</button></div>'
        : '<span class="rs-chip">定性关系</span>'
    ) +
    '<div class="rs-map-host"></div><span class="rs-sr rs-map-announcement" role="status" aria-live="polite"></span><div class="rs-chart-foot"><span>箭头表示待验证的影响方向 · ' +
    h(company.graph?.period || period) +
    '</span>' +
    factsSource(company, (company.years || []).slice(-1)) +
    '<span>各条关系的来源见下方依据</span></div></section>' +
    '<section id="rs-map-detail" class="rs-card rs-map-detail" aria-label="所选节点或关系的依据"></section></div>';
  const host = ctx.root.querySelector('.rs-map-host'),
    detail = ctx.root.querySelector('.rs-map-detail');
  function drawNetwork() {
    if (!nodes.length) {
      host.innerHTML = empty('暂无已关联的企业机制。');
      detail.innerHTML = '';
      return;
    }
    const indices = nodes.map((_, i) => i).filter((i) => !simple || main.has(i));
    const grouped = stages.map((s) => indices.filter((i) => nodes[i].stage === s));
    const others = indices.filter((i) => !stages.includes(nodes[i].stage));
    if (others.length) grouped.push(others);
    const names = [...stages, ...(others.length ? ['其他'] : [])],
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
          h('关系，' + nodes[from].label + ' 至 ' + nodes[to].label + '，' + edge.label) +
          '" aria-pressed="false"><title>' +
          h(edge.label) +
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
                    h(edge.label) +
                    '<small>' +
                    h(nodes[from].label + ' → ' + nodes[to].label) +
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
      '"><svg aria-label="因果关系连线" class="rs-network-lines" width="100%" height="100%" viewBox="0 0 1000 ' +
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
        ? item.stage + ' · 节点依据'
        : '关系依据 · ' +
          (nodes[byId.get(String(item.from))]?.label || '') +
          ' → ' +
          (nodes[byId.get(String(item.to))]?.label || '');
    detail.innerHTML = evidencePanel(company, item, kind) + button('返回关系图', 'mapback', 'branch', 'rs-map-back');
    if (announce)
      ctx.root.querySelector('.rs-map-announcement').textContent =
        '已展开' + (selected.kind === 'n' ? '节点' : '关系') + '「' + item.label + '」的依据、反证与成立条件。';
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
  const rough = span / 4,
    mag = 10 ** Math.floor(Math.log10(rough));
  const unit = rough / mag;
  return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 2.5 ? 2.5 : unit <= 5 ? 5 : 10) * mag;
}
function plottedSeries(spec, containerWidth) {
  const width = Math.max(260, Math.floor(containerWidth || 640));
  const height = width < 430 ? 222 : 242;
  const list = spec.series.flatMap((s) => s.values.filter(finite));
  if (!list.length) return empty('这一期间没有可绘制的数据。');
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
      h(tip + '，查看口径') +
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
    h(spec.question + '，单位' + spec.unit) +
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
    (finite(value) ? '<small>亿美元</small>' : '') +
    '</span><span class="rs-metric-context">' +
    (finite(change) ? '同比 ' + delta(change, pct) : '年度变动待核验') +
    '</span></button>'
  );
}
function hypothesisText(item) {
  if (item === null || item === undefined) return '';
  return typeof item === 'string' ? item : item.text || item.claim || '';
}
function hypothesisDetails(company, hyp) {
  return (
    '<div class="rs-drawer"><span class="rs-chip rs-chip-sage">' +
    h((hyp.kind || '研究假设') + ' · ' + (hyp.status || '待验证')) +
    '</span><h3>' +
    h(hyp.claim || hyp.title) +
    '</h3><article><h4>支持依据</h4>' +
    evidenceRows(company, hyp.evidence, '支持依据待补充。') +
    '</article><article><h4>反证与限制</h4>' +
    evidenceRows(company, hyp.counterevidence, '反证待补充。') +
    '</article><dl class="rs-definition"><div><dt>可观察指标</dt><dd>' +
    h(hyp.indicator || '待设定') +
    '</dd></div><div><dt>验证期限</dt><dd>' +
    h(hyp.deadline || '待设定') +
    '</dd></div><div><dt>失效条件</dt><dd>' +
    h(hyp.invalidation || '待补充') +
    '</dd></div></dl></div>'
  );
}
export function renderCompany(ctx) {
  const app = mount(ctx, 'company'),
    company = ctx.state.company;
  if (!company) return missingCompany(app, '公司研究');
  const years = company.years || [],
    latest = years[years.length - 1],
    hypotheses = company.hypotheses || [];
  const period = dateRange(years),
    modes = [
      { name: '收入与利润', question: '收入和营业利润如何变化？', keys: ['revenue', 'operating_income'] },
      { name: '现金兑现', question: '经营利润能否转化为现金？', keys: ['operating_cashflow', 'operating_income'] },
      { name: '资本投入', question: '资本开支后还剩多少现金？', keys: ['fcf', 'capex'] },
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
  const stageSummary = hypotheses.length ? '可展开每项假设，核对原文、反证和失效条件。' : '尚未形成已存档的核心假设。';
  const matrix = hypotheses
    .map(
      (hyp, i) =>
        '<button type="button" class="rs-matrix-row" data-rs-act="hyp" data-rs-i="' +
        i +
        '"><span class="rs-hyp-title">' +
        h(hyp.title || hyp.claim) +
        '</span><span class="rs-matrix-text"><small>支持依据</small>' +
        h(hypothesisText(hyp.evidence?.[0]) || '待补充') +
        '</span><span class="rs-matrix-text"><small>反证与限制</small>' +
        h(hypothesisText(hyp.counterevidence?.[0]) || '待补充') +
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
        h(hyp.deadline || '期限待设定') +
        '</span><button type="button" data-rs-act="hyp" data-rs-i="' +
        i +
        '">' +
        h(hyp.title || hyp.claim) +
        '</button><p>' +
        h(hyp.indicator || '可观察指标待设定。') +
        '</p></div></li>'
    )
    .join('');
  ctx.root.innerHTML =
    '<div class="rs" data-rs-page="company">' +
    mainHead(
      (company.name || '企业档案') + ' · ' + company.ticker,
      '公司研究',
      '对照财报、商业机制与反证，记录可以继续检验的判断。',
      button('原始资料', 'sources', 'book')
    ) +
    sourceStatus(ctx) +
    '<section class="rs-card rs-company-brief"><div class="rs-brief-top"><div><div class="rs-issuer">' +
    icon('firm', 17) +
    h(company.ticker || '证券代码待核验') +
    '</div><h2>' +
    h(company.name) +
    '</h2></div><span class="rs-chip rs-chip-sage">' +
    (years.length ? '已取得财报' : '披露待补充') +
    '</span></div>' +
    (business
      ? '<p class="rs-business-summary"><strong>商业模式</strong> ' +
        h(business) +
        (company.business?.source_id ? ' ' + source(company, company.business.source_id, '业务披露') : '') +
        '</p>'
      : note('商业模式说明待补充。')) +
    (latest
      ? '<div class="rs-company-metrics">' +
        ['revenue', 'operating_income', 'operating_cashflow'].map((k) => companyMetric(ctx, years, k)).join('') +
        '</div><div class="rs-chart-foot"><span>' +
        h(latest.year) +
        ' 财年 · 截至 ' +
        h(latest.end || company.as_of) +
        ' · 原表单位为百万美元</span>' +
        factsSource(company, [latest]) +
        '</div>'
      : '') +
    '</section>' +
    '<section class="rs-card rs-financial-card"><div class="rs-card-head"><div><h2 class="rs-chart-question"></h2><p>' +
    h(period) +
    ' · 亿美元</p></div><div class="rs-segment" role="group" aria-label="财务分析视角">' +
    modes
      .map((item, i) => '<button type="button" data-rs-act="mode" data-rs-i="' + i + '">' + h(item.name) + '</button>')
      .join('') +
    '</div></div><div class="rs-financial-inner"><div class="rs-fin-legend"></div><div class="rs-plot rs-fin-plot"></div></div><div class="rs-chart-foot"><span>各点按财年末标示，金额按原报表换算</span>' +
    factsSource(company, years) +
    '</div><div class="rs-fin-table"></div></section>' +
    '<section class="rs-card">' +
    cardHead('正反证据矩阵', stageSummary, '<span class="rs-chip">' + hypotheses.length + ' 项假设</span>') +
    (matrix
      ? '<div class="rs-matrix"><div class="rs-matrix-head"><span>核心假设</span><span>支持依据</span><span>反证与限制</span><span></span></div>' +
        matrix +
        '</div>'
      : empty('暂无可比较的假设与反证。')) +
    '</section>' +
    '<section class="rs-card">' +
    cardHead('假设验证时间线', '按验证期限排列，可查看可观察指标和失效条件。') +
    (timeline ? '<ol class="rs-timeline">' + timeline + '</ol>' : empty('设置可观察指标和期限后会在这里显示。')) +
    '</section></div>';
  function spec() {
    const item = modes[mode];
    return {
      question: item.question,
      years: years.map((r) => r.year),
      unit: '亿美元',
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
      '查看数值与逐项来源',
      tableWrap(['财年', ...data.series.map((s) => s.label + '（亿美元）')], body, '财报期间与来源')
    );
  }
  draw();
  chartTips(app);
  action(app, (act, el) => {
    const i = Number(el.dataset.rsI);
    if (act === 'sources') return sourceDrawer(ctx, company);
    if (act === 'number' && years[i]) return ctx.showNumber(years[i], el.dataset.rsKey);
    if (act === 'hyp' && hypotheses[i])
      return ctx.openDetail(hypotheses[i].title || '研究假设', hypothesisDetails(company, hypotheses[i]));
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
  return '第 ' + (index + 1) + ' 年';
}
function valuationBasis(company, v) {
  const basis = v.basis || {};
  const row =
    (company.years || []).find((y) => String(y.year) === String(basis.year)) ||
    company.years?.[company.years.length - 1];
  return { basis, row, text: (basis.year || row?.year || '待核验') + ' 财年基期' };
}
function valuationDetails(company, v) {
  const r = v.base || {},
    { basis, row, text } = valuationBasis(company, v);
  return (
    '<div class="rs-drawer"><span class="rs-chip rs-chip-sage">确定性模型 · 用户假设</span><h3>每股价值 ' +
    price(r.price) +
    ' 美元</h3><p>逐年预测收入，以营业利润率及经营税率求得税后经营利润。扣除再投资后得到企业自由现金流，按加权资本成本折现。</p><dl class="rs-definition">' +
    [
      ['基期收入', yi(basis.revenue) + ' 亿美元'],
      ['显性期现金流现值', yi(r.pv_explicit) + ' 亿美元'],
      ['终值现值', yi(r.pv_terminal) + ' 亿美元'],
      ['企业价值', yi(r.enterprise) + ' 亿美元'],
      ['加回现金及等价物', yi(r.cash) + ' 亿美元'],
      ['加回有价证券', yi(r.securities) + ' 亿美元'],
      ['扣除有息债务', yi(r.debt) + ' 亿美元'],
      ['股权价值', yi(r.equity) + ' 亿美元'],
      ['期末实际股数', yi(basis.shares) + ' 亿股'],
    ]
      .map(([name, value]) => '<div><dt>' + h(name) + '</dt><dd>' + h(value) + '</dd></div>')
      .join('') +
    '</dl><p>每股价值等于股权价值除以期末实际股数。折现基准日为财年末 ' +
    h(row?.end || company.as_of || '日期待核验') +
    '。模型直接将财年末估值与参照日价格比较，二者之间的现金流与折现时间差尚待桥接。价差仅供该组情景参考。</p><p>五年预测和永续增长假设来自当前参数，未来回购、股权激励稀释与经营结构变化会影响结果。</p><div class="rs-foot">' +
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
    h(key === 'wacc' ? '折现率 WACC' : title) +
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
    { label: '显性期现值', key: 'pv_explicit', value: r.pv_explicit, type: 'add' },
    { label: '终值现值', key: 'pv_terminal', value: r.pv_terminal, type: 'add' },
    { label: '企业价值', key: 'enterprise', value: r.enterprise, type: 'total' },
    { label: '现金及等价物', key: 'cash', value: r.cash, type: 'add' },
    { label: '有价证券', key: 'securities', value: r.securities, type: 'add' },
    { label: '有息债务', key: 'debt', value: finite(r.debt) ? -r.debt : null, type: 'subtract' },
    { label: '股权价值', key: 'equity', value: r.equity, type: 'total' },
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
    item.end = item.type === 'total' ? item.value : finite(cumulative) ? cumulative + item.value : null;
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
  if (max === min) return empty('价值桥接数据不足。');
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
        h(item.label) +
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
    cardHead('企业价值如何桥接到股权价值？', '亿美元 · 增减项按价值规模绘制') +
    '<div class="rs-bridge">' +
    rows +
    '</div><div class="rs-chart-foot"><span>' +
    h(text) +
    ' · 财报与当前参数</span>' +
    factsSource(company, row ? [row] : []) +
    '</div></section>'
  );
}
function scenarioComparison(v) {
  const alternatives = v.scenarios || [],
    sizes = alternatives.map((s) => s.result?.price).filter(finite);
  if (!alternatives.length) return empty('暂缺可比较的完整情景。');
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
        h(available ? '载入' + s.name + '情景，' + price(value) + '美元每股' : s.name + '情景的假设超出可计算范围') +
        '"' +
        (available ? '' : ' disabled title="该组假设无法产生有效值"') +
        '><span>' +
        h(s.name) +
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
        h(s.name) +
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
      '比较情景参数',
      tableWrap(['情景', '收入增长', '营业利润率', '折现率', '永续增长', '美元/股'], table, '情景假设比较')
    )
  );
}
function sensitivity(v) {
  const heat = v.heatmap,
    rates = heat?.wacc || [],
    growths = heat?.growth || [],
    values = heat?.values || [];
  if (!rates.length || !growths.length) return empty('暂无可计算的敏感性矩阵。');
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
            if (!finite(value)) return '<td class="rs-heat-na" title="当前组合不可计算">—</td>';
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
              h('折现率 ' + pct(wacc) + '，永续增长率 ' + pct(growth) + '，每股价值 ' + price(value) + ' 美元') +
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
    '<div class="rs-heat-intro"><span>行 · 折现率</span><span>列 · 永续增长率</span></div><div class="rs-heat-scroll" tabindex="0" role="region" aria-label="每股估值敏感性表"><table class="rs-heat-table"><thead><tr><th scope="col">折现率</th>' +
    growths.map((g) => '<th scope="col">' + pct(g) + '</th>').join('') +
    '</tr></thead><tbody>' +
    cells +
    '</tbody></table></div><div class="rs-heat-legend"><span>低值</span><i></i><span>高值</span><span>边框标示当前参数</span></div>'
  );
}
function forecastSpec(v) {
  const flows = v.base?.flows || [],
    year = v.basis?.year;
  return {
    years: flows.map((f, i) => forecastYear(f, i, year)),
    unit: '亿美元',
    question: '现金流如何转成现值？',
    action: 'forecast',
    series: [
      {
        key: 'fcff',
        type: 'bar',
        colour: seriesColours[0],
        label: '企业自由现金流',
        values: flows.map((f) => (finite(f.fcff) ? f.fcff / 100 : null)),
      },
      {
        key: 'pv',
        type: 'line',
        colour: seriesColours[1],
        label: '折现现值',
        values: flows.map((f) => (finite(f.pv) ? f.pv / 100 : null)),
      },
    ],
  };
}
function challengeHistory(company, challenge) {
  const years = company.years || [];
  const start = years.find((row) => String(row.year) === String(challenge.history_start));
  const end = years.find((row) => String(row.year) === String(challenge.history_end));
  return { start, end, period: start && end ? 'FY' + start.year + '–FY' + end.year : '历史期间待核验' };
}

function challengeCaseTable(challenge, key) {
  const discount = key === 'discount';
  const cases = discount ? challenge.implied_by_discount : challenge.implied_by_margin;
  const dimension = discount ? '折现率' : '营业利润率';
  const title = '改变' + dimension + '时，要多快增长？';
  if (!Array.isArray(cases) || !cases.length)
    return (
      '<details class="rs-check-disclosure"><summary>' +
      title +
      '</summary>' +
      note('本次没有可用条件结果。') +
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
          : '无可用解') +
        '</td></tr>',
    )
    .join('');
  return (
    '<details class="rs-check-disclosure"><summary>' +
    title +
    '</summary><div class="rs-check-table">' +
    tableWrap([dimension, '所需年收入增速'], body, dimension + '与五年收入隐含增长') +
    '</div></details>'
  );
}

function challengeCard(company, v, quote) {
  const c = v.challenge;
  const title = cardHead('隐含增速与历史相差多少？', '比较实际收入增长、当前假设与参照价隐含的五年增速。');
  if (!c)
    return (
      '<section class="rs-card rs-challenge">' + title + note('这次估值没有可核验的历史和条件对照资料。') + '</section>'
    );
  const { period } = challengeHistory(company, c);
  const current = v.reverse?.growth;
  const rows = [
    {
      name: '历史收入复合增速',
      caption: period + ' · 财报事实',
      rate: c.history_cagr,
      action: 'challenge-history',
      tone: 'history',
    },
    {
      name: '当前收入增长假设',
      caption: '未来五年 · 模型输入',
      rate: c.assumption_growth,
      action: 'challenge-assumption',
      tone: 'assumption',
    },
    { name: '参照价隐含增速', caption: '未来五年 · 条件反求', rate: current, action: 'reverse', tone: 'implied' },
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
            ? '无可用解'
            : '待输入'
          : '缺失';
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
          : '缺失') +
        '</td></tr>',
    )
    .join('');
  const actualQuote =
    finite(v.inputs?.reference_price) && quote && !quote.stale && quote.price === v.inputs.reference_price;
  const quoteText = actualQuote ? '参考收盘价' : '用户参照价';
  const quoteDate = actualQuote ? c.reference_date || quote.date : '';
  const premise = finite(v.inputs?.reference_price)
    ? quoteText + ' ' + price(v.inputs.reference_price) + ' 美元/股'
    : '参照价待输入';
  const gap = finite(current) && finite(c.history_cagr) ? current - c.history_cagr : null;
  const comparison = finite(gap)
    ? Math.abs(gap) < 0.00005
      ? '隐含增速接近历史复合增速。'
      : '隐含增速' + (gap > 0 ? '高于' : '低于') + '历史复合增速 ' + num(Math.abs(gap) * 100) + ' 个百分点。'
    : v.reverse?.note || '缺少参照价格或可比历史，暂不能判断增速差距。';
  const scale = finite(current) ? '按这一增速，第五年收入约为基期的 ' + num((1 + current) ** 5) + ' 倍。' : '';
  const filing = [
    c.filed_at ? link(c.source_url, '申报日 ' + date(c.filed_at)) : '',
    c.filing_accepted_at ? link(c.filing_source || c.source_url, '接收 ' + timestamp(c.filing_accepted_at)) : '',
  ].filter(Boolean);
  const earningsSource = Object.values(company.sources || {}).find(
    (s) => s.kind === '管理层公告' && (!c.earnings_at || s.filed_at === date(c.earnings_at)),
  );
  const dates = [
    ['财年截止', c.period_end ? date(c.period_end) : '待核验', c.source_url],
    ['业绩公告', c.earnings_at ? timestamp(c.earnings_at) : '待核验', c.earnings_source || earningsSource?.url],
    ['监管申报', '待核验', null, filing],
    [
      '参考价格',
      quoteDate
        ? date(quoteDate) + ' · 收盘'
        : finite(v.inputs?.reference_price)
          ? '用户输入 · 未指定行情日'
          : '待输入',
      actualQuote ? quote.source_url : null,
    ],
    ['研究核验', c.research_at ? timestamp(c.research_at) : '待核验', null],
  ]
    .map(([label, value, url, parts]) => {
      const detail = parts?.length
        ? parts.map((part) => '<span class="rs-check-date-item">' + part + '</span>').join(' ')
        : link(url, value);
      return '<dt>' + h(label) + '</dt><dd>' + detail + '</dd>';
    })
    .join('');
  const inverseRate = finite(c.implied_discount_at_growth)
    ? '<button type="button" class="rs-check-inverse rs-number-link" data-rs-act="challenge-inverse">固定年增长 ' +
      h(pct(c.assumption_growth)) +
      ' 时，匹配同一价格的折现率为 ' +
      h(pct(c.implied_discount_at_growth)) +
      '</button>'
    : '<p class="rs-check-inverse">固定当前收入增长时，尚无可用的隐含折现率。</p>';
  return (
    '<section class="rs-card rs-challenge" id="reverse-challenge">' +
    title +
    '<div class="rs-check-core"><p class="rs-check-premise">' +
    h(premise) +
    (quoteDate ? '<time datetime="' + h(date(quoteDate)) + '">（' + h(date(quoteDate)) + '）</time>' : '') +
    ' · 折现率 ' +
    h(pct(v.inputs?.wacc)) +
    ' · 营业利润率 ' +
    h(pct(v.inputs?.margin)) +
    '</p><div class="rs-check-bars">' +
    summary +
    '</div><p class="rs-check-insight">' +
    h(comparison + scale) +
    '</p>' +
    inverseRate +
    '</div>' +
    '<details class="rs-check-disclosure"><summary>逐年收入同比与财报依据</summary>' +
    (historicalRows
      ? '<div class="rs-check-table">' +
        tableWrap(['财年', '已实现收入同比'], historicalRows, '历史收入同比') +
        '</div>'
      : note('没有可比年度记录。')) +
    '</details>' +
    challengeCaseTable(c, 'discount') +
    challengeCaseTable(c, 'margin') +
    '<details class="rs-check-disclosure"><summary>模型和市场分别可能忽略什么？</summary><div class="rs-check-questions">' +
    '<article><h3>模型可能漏项</h3><p>合并收入与固定利润率可能低估或高估服务占比变化。可逐年核对设备收入、服务收入与服务毛利。</p>' +
    '<p>固定再投资率及期末股数也可能偏离后续路径。可对照现金流、股权激励和回购支出，连同股数一起检查。</p></article>' +
    '<article><h3>市场可能偏差</h3><p>若价格依赖近期高增速持续，设备更新周期或服务增速放缓会削弱这一假设。</p>' +
    '<p>若价格依赖长期高利润率或较低风险补偿，可检验分发规则、服务成本及较高折现率下所需的增速。</p></article></div></details>' +
    '<details class="rs-check-disclosure"><summary>这些资料在什么时候可见？</summary><dl class="rs-check-dates">' +
    dates +
    '</dl><p class="rs-check-timing">估值折现至财年末。经营结果在业绩公告及监管申报时陆续可见，参考收盘与研究核验各有自己的日期。</p></details>' +
    '<div class="rs-chart-foot"><span>单位 % · ' +
    h(period) +
    ' 与未来五年</span>' +
    link(c.source_url || company.sources?.[company.years?.at(-1)?.source_id]?.url, '原始年报') +
    (actualQuote ? ' ' + link(quote.source_url, '收盘行情') : '') +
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
          ' 营业收入 ' +
          h(num(r.values?.revenue)) +
          ' 百万美元 · ' +
          link(r.provenance?.revenue?.url || company.sources?.[r.source_id]?.url, '该期原文') +
          '</p>',
      )
      .join('');
    return ctx.openDetail(
      annual ? '已实现收入同比' : '历史收入复合增速',
      '<div class="rs-drawer"><strong>' +
        h(pct(value)) +
        '</strong><p>' +
        (annual
          ? '年度同比等于本财年营业收入除以上年营业收入，再减一。'
          : '财报期间为 ' + h(period) + '。把期初至期末的收入变化折算为每年的复合增速。') +
        '</p>' +
        formula +
        facts +
        '</div>',
    );
  }
  if (act === 'challenge-inverse')
    return ctx.openDetail(
      '固定增长时的隐含折现率',
      '<div class="rs-drawer"><strong>' +
        h(pct(c.implied_discount_at_growth)) +
        '</strong><p>收入每年增长 ' +
        h(pct(c.assumption_growth)) +
        '，其余经营和永续参数保持原值，求使每股模型值等于 ' +
        h(price(v.inputs?.reference_price)) +
        ' 美元的 WACC。当前情景采用的 WACC 为 ' +
        h(pct(c.assumption_discount)) +
        '。</p></div>',
    );
  if (act === 'challenge-assumption')
    return ctx.openDetail(
      '当前收入增长假设',
      '<div class="rs-drawer"><strong>' +
        h(pct(c.assumption_growth)) +
        '</strong><p>这是当前情景输入的五年恒定收入年增速。调整收入增长输入，现金流、每股价值与当前对照将同步重算。</p></div>',
    );
  const discount = el.dataset.rsKey === 'discount',
    row = (discount ? c.implied_by_discount : c.implied_by_margin)?.[Number(el.dataset.rsI)];
  if (!row) return;
  ctx.openDetail(
    '条件变化下的隐含增速',
    '<div class="rs-drawer"><strong>' +
      h(pct(row.growth)) +
      '</strong><p>把' +
      (discount ? '折现率' : '营业利润率') +
      '设为 ' +
      h(pct(discount ? row.discount : row.margin)) +
      '，其余参数固定，反求与 ' +
      h(price(v.inputs?.reference_price)) +
      ' 美元/股相符的五年恒定收入年增速。</p></div>',
  );
}

function labResults(company, v, quote) {
  const r = v.base || {},
    flows = r.flows || [],
    { row, text } = valuationBasis(company, v);
  const limit = finite(r.terminal_share) ? '终值贡献 ' + pct(r.terminal_share) : '终值贡献待计算';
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
    '当前情景 · 每股估值</span><button type="button" data-rs-act="value" class="rs-price">' +
    price(r.price) +
    '<small>美元/股</small></button><p>' +
    h(text) +
    ' · 五年显性期 FCFF</p></div><div class="rs-hero-facts"><span>企业价值</span><button type="button" data-rs-act="value">' +
    yi(r.enterprise) +
    ' <small>亿美元</small></button><span>' +
    h(limit) +
    '</span></div></div>' +
    '<section class="rs-card rs-scenario-card">' +
    cardHead('不同情景对应多少每股价值？', '美元/股 · 相对当前基准调整假设，点选可将该情景设为新基准。') +
    scenarioComparison(v) +
    '<div class="rs-chart-foot"><span>' +
    h(text) +
    ' · 情景假设与确定性模型</span>' +
    factsSource(company, row ? [row] : []) +
    '</div></section>' +
    challengeCard(company, v, quote) +
    '<section class="rs-card">' +
    cardHead('现金流如何转成现值？', '五年显性预测 · 亿美元') +
    '<div class="rs-financial-inner">' +
    legend(forecastSpec(v).series) +
    '<div class="rs-plot rs-flow-plot"></div></div><div class="rs-chart-foot"><span>' +
    h(text) +
    ' · 当前模型参数</span>' +
    factsSource(company, row ? [row] : []) +
    '</div>' +
    expandTable(
      '查看现金流明细',
      tableWrap(['预测财年', '收入', '税后经营利润', '再投资', '自由现金流', '现值'], table, '预测明细，亿美元')
    ) +
    '</section>' +
    bridgeChart(company, v) +
    '<section class="rs-card">' +
    cardHead('折现率与永续增长如何影响估值？', '敏感性热图 · 美元/股') +
    sensitivity(v) +
    '<div class="rs-chart-foot"><span>' +
    h(text) +
    ' · 其余模型假设固定</span>' +
    factsSource(company, row ? [row] : []) +
    '</div></section>'
  );
}
function snapshotComparison(snapshots, v, pair, company) {
  if (!snapshots.length) return empty('尚未保存研究版本。保存第一个快照后，可与当前参数比较。');
  const currentVersion = {
    title: '当前未保存情景',
    inputs: v.inputs,
    price: v.base?.price,
    reason: '尚未保存',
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
    const change = missing
      ? '不可比'
      : perShare
        ? delta(second - first, price)
        : delta((second - first) * 100, num) + ' 个百分点';
    const formatter = perShare ? price : pct;
    const name =
      key === 'price' ? '每股价值（美元）' : key === 'reference_price' ? '参照价格（美元）' : parameterInfo[key][0];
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
      '</strong><p>记录原因 · ' +
      h(s.reason || '未记录') +
      '</p>' +
      (s.judgment ? '<p>当时判断 · ' + h(s.judgment) + '</p>' : '') +
      (s.id
        ? '<button type="button" class="rs-number-link" data-rs-act="archived" data-rs-id="' +
          h(s.id) +
          '">查看封存资料</button>'
        : '') +
      '</div>'
    );
  }
  const sameSource =
    a.dataset_id && b.dataset_id
      ? a.dataset_id === b.dataset_id
        ? '两个版本使用同一批核验资料。'
        : '两个版本使用的资料批次不同，可在封存资料中核对原文与取回时间。'
      : '财报版本标识待核验。';
  return (
    '<div class="rs-version-picks">' +
    selector('a', '起始版本', pair[0]) +
    icon('compare', 18) +
    selector('b', '对照版本', pair[1]) +
    '</div>' +
    tableWrap(['指标', '起始版本', '对照版本', '变动'], differences.join(''), '两个研究版本的差异') +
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
  if (!hasPrice) return '<p class="rs-soft-note">输入参照价格后可反推出与该价格相符的五年收入增长率。</p>';
  if (!solved) return '<p class="rs-info-note">' + h(reverse.note || '在模型允许的收入增长区间内未找到解。') + '</p>';
  return (
    '<div class="rs-reverse-result"><span>价格隐含的年收入增长率</span><button type="button" class="rs-number-link" data-rs-act="reverse">' +
    pct(reverse.growth) +
    '</button><p>使用上方其余参数，按五年等速增长求解。</p></div>'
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
  if (!company) return missingCompany(app, '估值实验室');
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
      mainHead('估值研究 · ' + company.ticker, '估值实验室', '现金流与资产负债口径完整后可建立估值情景。') +
      '<section class="rs-card">' +
      cardHead('当前模型暂不可用', '模型需要基期收入、适用的经营假设、非经营资产、债务及实际股数。') +
      empty(
        value?.reason || value?.error || '可用输入不足，暂不展示每股价值。',
        button('核对公司财报', 'company', 'book')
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
      '估值研究 · ' + company.ticker,
      '估值实验室',
      company.name + ' · 以企业自由现金流建立、调整并保存估值情景。',
      button('保存研究快照', 'save', 'pin', 'rs-btn-primary')
    ) +
    sourceStatus(ctx) +
    '<details class="rs-model-note"><summary>' +
    icon('book', 16) +
    '<strong>模型与口径</strong><span>' +
    h(basisText) +
    ' · 企业自由现金流折现</span>' +
    icon('expand', 16) +
    '</summary><div>折现基准日为财年末 ' +
    h(row?.end || company.as_of || '日期待核验') +
    '。与参照行情日期之间的时间价值、现金流及净债务变化尚待桥接，价差仅供所选情景参考。基期收入乘以收入增长因子和营业利润率得到预测营业利润，再扣除所得税与再投资。终值按永续增长折现，企业价值加回现金、有价证券并扣除有息债务，除以财年末股数。估值依赖经营稳定与资本结构假设，金融机构、负经营利润及大幅重组企业需要另选模型。' +
    (value.limitation ? '<p>' + h(value.limitation) + '</p>' : '') +
    (row ? '<p>' + factsSource(company, [row]) + '</p>' : '') +
    '</div></details>' +
    '<div class="rs-lab-layout"><aside class="rs-lab-aside"><section class="rs-card rs-parameters">' +
    cardHead('估值假设', '默认值与所有调整均为模型假设。', icon('sliders', 19)) +
    '<div class="rs-param-controls">' +
    ['growth', 'margin', 'tax', 'reinvest', 'wacc', 'terminal'].map((k) => parameterControl(k, inputs[k])).join('') +
    '</div><details class="rs-params-help"><summary>各项假设的口径</summary><p>默认营业利润率取基期营业利润除以营业收入，将此比率延续到预测期属于假设。</p>' +
    (row ? source(company, row.source_id, '核对基期财报') : '') +
    '<dl>' +
    Object.values(parameterInfo)
      .map(([name, , , description]) => '<div><dt>' + h(name) + '</dt><dd>' + h(description) + '</dd></div>')
      .join('') +
    '</dl></details><div class="rs-params-footer">' +
    button('恢复默认参数', 'reset') +
    '</div></section><section class="rs-card rs-reverse">' +
    cardHead('市场价格隐含怎样的增长？', '反向估值 · 五年年收入增长率') +
    '<div class="rs-reverse-body"><label for="rs-reference">参照价格（美元/股）</label><input type="number" step="any" min="0.000001" inputmode="decimal" id="rs-reference" placeholder="输入参照价格" value="' +
    (finite(inputs.reference_price) ? inputs.reference_price : '') +
    '"><small class="rs-reference-origin"></small><div class="rs-reverse-output"></div></div><div class="rs-chart-foot"><span>' +
    h(basisText) +
    ' · 当前模型与输入价格</span></div></section></aside>' +
    '<div class="rs-lab-output"><div class="rs-lab-status" role="status" aria-live="polite" hidden></div><div class="rs-results" aria-busy="false"></div></div></div>' +
    '<section class="rs-card rs-versions">' +
    cardHead('研究版本比较', '比对当时保存的估值、参数与判断，变更项以底色标出。', icon('compare', 20)) +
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
        'AAPL 纽约交易日收盘 · ' +
        h(quote.date) +
        ' · ' +
        link(quote.source_url, 'Yahoo Finance') +
        ' · 抓取 ' +
        h(timestamp(quote.retrieved_at))
      );
    if (!finite(value)) return '可使用已核对的美元收盘价，或输入自选价格。';
    return '用户输入的价格假设 · 美元/股';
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
    if (state === 'error') reverseBox.innerHTML = note('先修正参数，再计算反向估值。');
    if (state === 'busy') reverseBox.innerHTML = note('正在按当前参数重算。');
  }
  function validate() {
    for (const [key, [title, min, max]] of Object.entries(parameterInfo)) {
      const n = inputs[key];
      if (!finite(n) || n * 100 < min - 0.000001 || n * 100 > max + 0.000001)
        return title + '需介于 ' + num(min) + '% 与 ' + num(max) + '% 之间。';
    }
    if (inputs.terminal >= inputs.wacc) return '永续增长率须低于加权平均资本成本，当前组合无法折现。';
    if (inputs.reference_price != null && (!finite(inputs.reference_price) || inputs.reference_price <= 0))
      return '参照价格须为大于零的美元金额，也可以留空。';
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
    statusSet('正在重算，以下保留上次得到的结果。', 'busy');
    const submitted = { ...inputs };
    timer = setTimeout(
      async () => {
        try {
          const result = await ctx.api('/api/valuation', { inputs: submitted, ...researchVersion(ctx, submitted) });
          if (seq !== sequence || !current(app)) return;
          if (!result?.base || !finite(result.base.price))
            throw new Error(result?.reason || '当前假设没有得到可用估值。');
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
          statusSet(err?.message || '估值请求失败，请调整参数后重试。', 'error');
          const retry = document.createElement('button');
          retry.type = 'button';
          retry.className = 'rs-inline-retry';
          retry.dataset.rsAct = 'retry';
          retry.textContent = '重试';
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
      year + ' 财年预测',
      '<div class="rs-drawer"><span class="rs-chip rs-chip-sage">用户假设 · 确定性计算</span><p>各项金额均为亿美元。自由现金流由税后经营利润减去再投资得到，现值按当期资本成本折现。</p><dl class="rs-definition">' +
        [
          ['收入', 'revenue'],
          ['税后经营利润', 'nopat'],
          ['再投资', 'reinvestment'],
          ['企业自由现金流', 'fcff'],
          ['折现现值', 'pv'],
        ]
          .map(([l, k]) => '<div><dt>' + l + '</dt><dd>' + yi(f[k]) + '</dd></div>')
          .join('') +
        '</dl><p>' +
        h(basisText) +
        ' · 折现率 ' +
        pct(value.inputs.wacc) +
        '</p>' +
        (row ? factsSource(company, [row]) : '') +
        '</div>'
    );
  }
  async function openArchived(id) {
    const info = snapshots.find((snapshot) => String(snapshot.id) === id);
    if (!info) return;
    const drawer = ctx.openDetail(info.title, '<div data-rs-archive role="status">正在读取保存时的原始资料…</div>');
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
        ? '<p>参照价 ' +
          price(ref.price) +
          ' 美元/股 · ' +
          (ref.date ? h(ref.date) + ' ' + link(ref.source_url, '收盘来源') : h(ref.kind || '用户假设')) +
          '</p>'
        : '';
      host.innerHTML =
        '<div class="rs-drawer"><span class="rs-chip rs-chip-sage">已封存版本</span><p>' +
        h(archived.created_at || info.created_at) +
        ' · ' +
        h(archived.model_version || '模型版本待核验') +
        '</p><article><strong>当时判断</strong><p>' +
        h(archived.judgment || info.judgment || '未记录') +
        '</p><p>保存原因 · ' +
        h(archived.reason || info.reason || '未记录') +
        '</p></article>' +
        reference +
        valuationDetails(c, v) +
        '<article><strong>封存的核心假设</strong>' +
        (evidence || note('当时未记录核心假设。')) +
        '</article></div>';
    } catch (err) {
      if (host.isConnected) host.textContent = err?.message || '未能读取封存资料。';
    }
  }
  function refreshButton(form = null) {
    const control = document.createElement('button');
    control.type = 'button';
    control.className = 'rs-inline-retry';
    control.textContent = '重新读取资料';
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
        ctx.notify?.('已读取最新资料，请核对估值后保存。');
      } catch (err) {
        control.disabled = false;
        ctx.notify?.(err?.message || '暂时无法更新资料。');
      }
    });
    return control;
  }
  function openSave() {
    if (busy || !valid) return;
    const savedValue = value,
      name = snapshotDraft?.title || company.ticker + ' · ' + (savedValue.basis?.year || '') + ' 财年估值';
    const drawer = ctx.openDetail(
      '保存研究快照',
      '<form class="rs-snapshot-form" data-rs-save-form><p>保存当前资料、假设与每股估值 ' +
        price(savedValue.base.price) +
        ' 美元，保留此时的研究判断。</p><label>版本名称<input name="title" maxlength="100" value="' +
        h(name) +
        '" required></label><label>保存原因<textarea name="reason" rows="2" maxlength="1500" required placeholder="哪项证据或假设促成了这次判断？">' +
        h(snapshotDraft?.reason || '') +
        '</textarea></label><label>当前判断<textarea name="judgment" rows="3" maxlength="2400" required placeholder="写下经营判断、价格吸引力和仍待验证的问题。">' +
        h(snapshotDraft?.judgment || '') +
        '</textarea></label><p class="rs-save-status" role="status"></p><button class="rs-btn rs-btn-primary" type="submit">' +
        icon('pin', 16) +
        '保存快照</button></form>'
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
        feedback.textContent = '请填写版本名称、保存原因与当前判断。';
        return;
      }
      btn.disabled = true;
      feedback.textContent = '正在保存研究版本。';
      try {
        await ctx.api('/api/snapshots', body);
      } catch (err) {
        btn.disabled = false;
        snapshotDraft = body;
        feedback.textContent = err?.message || '保存失败，请重试。';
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
      ctx.notify?.('研究快照已保存');
      try {
        await ctx.reload();
      } catch {
        ctx.notify?.('快照已保存，版本列表待刷新。');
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
    if (act === 'value') return ctx.openDetail('每股价值的计算口径', valuationDetails(company, value));
    if (act === 'forecast') return showForecast(el);
    if (act === 'bridge') {
      const keyMap = { securities: 'marketable_securities', cash: 'cash', debt: 'debt' };
      if (keyMap[el.dataset.rsKey] && row) return ctx.showNumber(row, keyMap[el.dataset.rsKey]);
      return ctx.openDetail('企业与股权价值桥接', valuationDetails(company, value));
    }
    if (act === 'reverse')
      return ctx.openDetail(
        '反向估值的求解口径',
        '<div class="rs-drawer"><span class="rs-chip rs-chip-sage">模型反推</span><h3>隐含增长率 ' +
          pct(value.reverse?.growth) +
          '</h3><p>保持营业利润率、税、再投资率、折现率与永续增长率固定，求出使每股价值等于参照价 ' +
          price(value.inputs.reference_price) +
          ' 美元的五年收入年增长率。增长率可解的区间为 −30% 至 50%。</p>' +
          (value.reverse?.note ? note(value.reverse.note) : '') +
          '<p>折现至财年末 ' +
          h(row?.end || company.as_of) +
          '，参照行情日与该日期间的时间价值及现金流变化尚待桥接。</p><p>' +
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
        '敏感性单元格',
        '<div class="rs-drawer"><span class="rs-chip rs-chip-sage">情景测算</span><h3>' +
          price(amount) +
          ' 美元/股</h3><p>使用折现率 ' +
          pct(wacc) +
          ' 与永续增长率 ' +
          pct(terminal) +
          ' 重新折现，其余假设与当前情景一致。</p><p>' +
          h(basisText) +
          ' · 五年显性期 FCFF</p>' +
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
