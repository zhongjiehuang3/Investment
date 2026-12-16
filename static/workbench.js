const actionNames = {
  defer: '暂缓交易',
  cash: '保持现金',
  hold: '继续持有',
  buy: '买入',
  increase: '增持',
  reduce: '减仓',
  exit: '退出',
  rebalance: '调整仓位',
};
const labels = {
  missing: '资料不足',
  review: '需要复核',
  challenge: '模型分歧',
  stale: '已过期',
  illiquid: '流动性不足',
  risk_exit: '风险退出',
  abstain: '概率弃答',
  eligible: '可配置',
  below_hurdle: '低于门槛',
  neutral: '未触发',
  awaiting_filing: '待核对新财报',
  insufficient: '证据不足',
  conflict: '来源冲突',
  applied: '经营假设生效',
  expired: '已到期',
  superseded: '已被后续决策替代',
  rejected: '已拒绝',
  approved: '已批准',
  pending: '待验证',
  partial: '部分完成',
  done: '已完成',
  completed: '已完成',
  failed: '失败',
  queued: '排队中',
  running: '进行中',
  cancelled: '已取消',
  active: '使用中',
  shadow: '影子验证',
  proposed: '待检验',
  champion: '影子基准',
  retired: '已退出',
  withdrawn: '已撤回',
  confirmed: '获支持',
  refuted: '被反驳',
  contradicted: '被反驳',
  unscorable: '无法计分',
  ready: '已就绪',
  configured: '已配置',
  unconfigured: '待配置',
  computed: '已计算',
  notice_coverage_missing: '公告待核',
  quarantined: '暂停使用',
  observing: '待核验',
  waiting: '待观察',
  complete: '已完成',
  observed: '已观测',
  standing: '常设对照',
  fixed_control: '冻结对照',
  collecting: '收集观察',
  challenger: '待验证方法',
  selected: '已选入',
  reference: '参照方法',
  unavailable: '未取得',
  unidentified: '不可识别',
  incomplete: '不完整',
  settled: '已成交',
  filled: '已成交',
};
const seriesNames = {
  full: '系统策略',
  spy_70: '70% SPY / 30% 现金',
  spy_100: '100% SPY',
  no_evidence: '关闭经营证据',
  no_learning: '关闭学习',
  cash: '现金',
};
const colors = {
  full: '#285942',
  spy_70: '#a66946',
  spy_100: '#677d96',
  cash: '#9e9e85',
  no_learning: '#7c7394',
  no_evidence: '#527877',
};
const e = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const arr = (value) => (Array.isArray(value) ? value : []);
const finite = (n) => typeof n === 'number' && Number.isFinite(n);
const num = (n, precision = 2) =>
  finite(n) ? n.toLocaleString('zh-CN', { maximumFractionDigits: precision }) : '—';
const pct = (n, precision = 2) => (finite(n) ? num(n * 100, precision) + '%' : '—');
const signed = (n) => (finite(n) ? (n > 0 ? '+' : '') + pct(n) : '—');
const when = (value) =>
  !value
    ? '未记录'
    : String(value).slice(0, 19).replace('T', ' ') + (String(value).includes('T') ? ' UTC' : '');
const date = (v) => (v ? String(v).slice(0, 10) : '待核验');
const word = (k) => labels[k] || k || '待核验';
const safe = (raw) => {
  try {
    const u = new URL(raw);
    return u.protocol === 'https:' && !u.username && !u.password ? u.href : '';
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
  `<div class="iw-table-wrap" tabindex="0" aria-label="可横向浏览的数值表"><table><thead><tr>${headers.map((h) => `<th scope="col">${e(h)}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => '<tr>' + row.map((v) => '<td>' + v + '</td>').join('') + '</tr>').join('')}</tbody></table></div>`;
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
      { name: '现金', value: book.cash, color: '#82a58b' },
      ...arr(book.positions).map((p, i) => ({
        name: p.symbol,
        value: p.value,
        color: ['#356954', '#ad805b', '#7188a0', '#93849d', '#a7a16d'][i % 5],
      })),
    ];
  if (!finite(equity) || equity <= 0 || parts.some((p) => !finite(p.value)))
    return empty('持仓价格待核验', '资产分布将在持仓估值齐备后显示。');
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
  return `<div class="iw-ring"><svg viewBox="0 0 104 104" role="img" aria-label="现金占比 ${pct(book.cash / equity)}">${arcs}<text x="52" y="50" text-anchor="middle" class="iw-ring-number">${pct(book.cash / equity, 0)}</text><text x="52" y="66" text-anchor="middle" class="iw-ring-caption">现金</text></svg><div><span>模拟净资产 · 美元</span><b>${num(equity)}</b><small>${num(book.positions.length, 0)} 个持仓 · ${num(book.order_count, 0)} 笔委托</small></div></div>`;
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
      '认知',
      '本批发现',
      selected || '本批暂无新标的',
      selected
        ? `核验 ${s.opportunities.coverage.verified_filings ?? '—'} 份原始披露`
        : '等待满足条件的公开披露',
      'cognition',
    ],
    [
      '决策',
      '候选判断',
      `${arr(p.candidates).length} 家纳入比较`,
      `${p.candidates.filter((x) => finite(x.probability_forecast?.probability)).length} 家有已校准概率`,
      'decision',
    ],
    [
      '学习',
      '影子观察',
      `${num(methods.counts?.cases, 0)} 个候选观察`,
      `${num(methods.counts?.matured, 0)} 个已取得市场结果`,
      'learning',
    ],
    [
      '验证',
      '前瞻表现',
      f.sessions ? signed(f.portfolio.total) : '等待首个收盘',
      `${num(f.sessions, 0)} 个交易日 · 与 SPY 同口径`,
      'validation',
    ],
  ];
  const findings = op
    .slice(0, 3)
    .map(
      (o) =>
        `<li><button data-act="candidate" data-id="${e(o.symbol)}"><b>${e(o.symbol)}</b> ${e(o.name || '')}</button><span>${e(o.hypothesis || o.reason || '待核验')}</span></li>`,
    )
    .join('');
  const tasks = arr(s.jobs)
    .slice(0, 3)
    .map(
      (j) =>
        `<li><button data-act="job" data-id="${e(j.id)}">${e(j.query)}</button><span>${e(word(j.status))} · ${e(when(j.updated_at))}</span></li>`,
    )
    .join('');
  return (
    head(ctx, '总览', '截至 ' + when(s.as_of) + ' · 美元模拟账户', btn('settings', '运行设置')) +
    `<div class="iw-hero"><section class="iw-decision-hero"><span class="iw-label">当前模拟决策</span><h2>${e(actionNames[p.action] || '尚待判断')}</h2><p>${e(p.summary)}</p>${go('decision', '查看依据与仓位')}<small>截至 ${e(date(p.as_of))} 收盘</small></section><section class="iw-account">${ring(b)}<div class="iw-account-foot"><span>前瞻收益 <b>${signed(f.portfolio.total)}</b></span><span>最大回撤 <b>${pct(f.portfolio.drawdown)}</b></span></div></section></div>` +
    `<div class="iw-loop">${pieces.map(([, k, v, destDescription, dest]) => `<a href="#${dest}"><small>${e(k)}</small><strong>${e(v)}</strong><span>${e(destDescription)} <i>→</i></span></a>`).join('')}</div>` +
    `<div class="iw-grid">${block('最新披露', findings ? '<ul class="iw-list">' + findings + '</ul>' : empty('本批没有可核验事件'), '', go('cognition', '认知图'))}${block(
      '验证中的判断',
      dl([
        ['待下一期财报', num(c.operating.pending, 0) + ' 条'],
        ['已被财报反驳', num(c.operating.contradicted, 0) + ' 条'],
        ['价格概率校准', word(c.status)],
      ]),
      '生产 · 冻结判断后，再等待可观察结果',
      go('learning', '查看学习'),
    )}</div>` +
    block(
      '运行状态',
      `<div class="iw-health"><span>任务进程 ${tag(s.runtime.worker === 'ready' ? '运行中' : word(s.runtime.worker))}</span><span>自动观察 ${tag(s.settings.enabled ? '已启用' : '已暂停')}</span><span>今日任务 ${e(s.settings.used_today)} / ${e(s.settings.daily_limit)}</span><span>语言模型 ${tag(word(s.runtime.model))}</span></div>` +
        details(
          '任务、来源与最近心跳',
          dl([
            ['心跳', when(s.runtime.heartbeat)],
            ['本批资料', when(p.coverage.updated_at)],
            [
              '目录状态',
              p.coverage.directory_stale
                ? '采用 ' + date(p.coverage.directory_as_of) + ' 的快照'
                : '已在线核验',
            ],
          ]) +
            `<ul class="iw-list">${tasks}</ul>` +
            arr(p.warnings).map(foot).join(''),
        ),
      '',
      btn('refresh', '刷新资料'),
    )
  );
}

function operatingCard(item) {
  const q = item.proof || {},
    m = q.actual || {};
  return `<article class="iw-event"><div>${tag('已核验披露')} <span>${e(date(q.period_end))}</span></div><h3>${e(item.symbol)} <small>${e(item.name)}</small></h3><p>${e(item.hypothesis || item.reason)}</p><div class="iw-pair"><span>营收同比<b>${signed(m.revenue_growth)}</b></span><span>经营利润率变化<b>${finite(m.margin_change) ? num(m.margin_change * 100) + ' 个百分点' : '—'}</b></span></div>${link(q.source_url, '原始披露')} ${btn('candidate', '判断依据', item.symbol)}</article>`;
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
    head(ctx, '认知', '从可观察变化，追到企业机制、反证和下一次核验。', btn('research', '研究公司或主题')) +
    block(
      '变化如何影响企业',
      selectList.length
        ? `<label class="iw-inline">观察企业 <select data-filter="world">${selectList.map((x) => `<option>${e(x)}</option>`).join('')}</select></label><div data-world-graph></div>`
        : empty('这一批还没有有据可查的关系'),
      '选择一个环节可检查来源与失效条件。',
      go('cognition/industry', 'Apple 产业关系'),
    ) +
    block(
      '经营披露',
      items.length
        ? `<div class="iw-events">${items.map(operatingCard).join('')}</div>`
        : empty('没有达到经营变化门槛的披露'),
      `本批 ${s.opportunities.coverage.index_hits ?? '—'} 项检索结果 · ${s.opportunities.coverage.verified_filings ?? '—'} 份披露完成核验`,
    ) +
    block(
      '观察与反证',
      `<div data-world-list></div>`,
      '供需、投入和相对价格按各自的观察期验证。',
      go('cognition/company', '公司财务与证据'),
    ) +
    details(
      '研究笔记与原始记录',
      `<div class="iw-actions">${btn('note', '记录来源与笔记')}${btn('hypothesis', '添加可证伪假设')}${btn('research-records', '查看已存研究')}</div>`,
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
      ['公开披露', date(proof.period_end) + ' 经营披露'],
      ['可能机制', item.hypothesis],
      ['企业', symbol],
      ['下一同频财报', h.observable || '营收增速和经营利润率变化'],
    ].map(([stage, label]) => ({
      stage,
      label,
      detail: stage === '下一同频财报' ? '等待下一期同口径经营结果' : item.reason,
      evidence: stage === '下一同频财报' ? [] : [{ text: item.reason, source_url: proof.source_url }],
      source_url: stage === '下一同频财报' ? null : proof.source_url,
      condition: h.invalidation,
      counterevidence: ['收入同时受价格、销量、并购与汇率影响。'],
    }));
    edges = nodes.slice(1).map((n, i) => ({ ...n, label: ['提出假设', '关联企业', '检验结果'][i] }));
  }
  const pick =
    paths.length > 1
      ? `<label class="iw-inline">观察与假设 <select data-hyp-pick>${paths.map((p) => `<option value="${e(p.id)}" ${p === currentPath ? 'selected' : ''}>${e(p.label)} · ${p.hypothesis_id ? '已登记' : '观察中'}</option>`).join('')}</select></label>`
      : '';
  graph.innerHTML =
    pick +
    (nodes.length
      ? `<div class="iw-node-path">${nodes.map((n, i) => `${i ? `<button class="iw-edge" aria-label="查看关系：${e(edges[i - 1].label)}" data-edge="${i - 1}" title="${e(edges[i - 1].label)}">→</button>` : ''}<button class="iw-node" data-node="${i}"><small>${e(n.stage)}</small><b>${e(n.label)}</b></button>`).join('')}</div>`
      : empty(
          '该公司尚无可冻结的传导假设',
          observations[0]?.window_reason || observations[0]?.reason || '等待同口径资料。',
        ));
  if (nodes.length)
    graph.insertAdjacentHTML(
      'beforeend',
      foot(
        hyp
          ? '影子假设 · 尚无仓位权限'
          : currentPath
            ? '仅观察 · 尚未登记预测'
            : item?.model_status || '等待验证。',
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
          onEdge ? '关系依据' : '观察依据',
          `<h3>${e(element.label)}</h3><p>${e(element.detail)}</p>${dl([
            ['公司', symbol],
            [
              '依据',
              arr(element.evidence)
                .map((x) => x.text)
                .join('、') || '尚无下一期核验原件',
            ],
            ['反证', arr(element.counterevidence).join('、') || '待核验'],
            ['失效条件', element.condition || '尚未登记'],
          ])}${link(element.source_url || element.evidence?.[0]?.source_url, '核对原始资料')}`,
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
      link(o.source_url, '原件'),
    ];
  });
  list.innerHTML =
    (cells.length
      ? table(['观测', '期间', '上期或基线', '本期', '单位', '假设或核验状态', '来源'], cells)
      : empty('本批没有同口径数值', item?.reason || '继续等待原始资料。')) +
    hypotheses
      .map((h) =>
        details(
          h.claim || h.title || '经营假设',
          dl([
            ['机制', h.mechanism],
            ['反证', arr(h.counterevidence).join('、')],
            ['核验指标', h.indicator],
            ['失效条件', h.invalidation],
            ['验证期限', date(h.deadline)],
            ['状态', word(h.state)],
          ]),
        ),
      )
      .join('');
}

function worldExperiments(ctx) {
  const r = ctx.state.world.retrospective,
    groups = arr(r?.groups);
  if (!groups.length) return empty('这一批没有可复算的历史经营检验');
  return (
    table(
      ['事先规则', '成熟结果', '获支持 / 被反驳', '原假设误差', '无变化基线误差', '逐份依据'],
      groups.map((g, i) => [
        e(g.title),
        num(g.matured, 0),
        num(g.confirmed, 0) + ' / ' + num(g.refuted, 0),
        pct(g.signal_mae),
        pct(g.baseline_mae),
        btn('world-example', '支持与反证', String(i)),
      ]),
    ) + foot('历史重建 · 误差为目标经营比率或相对价格变化的平均绝对误差。较小的值表示误差较小。')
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
        revenue: '营业收入',
        operating_income: '经营利润',
        gross_profit: '毛利',
        research_spending: '研发费用',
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
      ['参考价 · 美元', num(c.price), date(c.dates?.quote_date)],
      ['63 日跑赢概率', pct(pr.probability), '相对 SPY，超过 13 基点'],
      [
        '目标权重',
        plan.action === 'defer' ? '—' : pct(c.weight),
        plan.action === 'defer' ? '未提议调仓' : '冻结方案',
      ],
    ]) +
    `<h3>这条依据如何影响判断</h3>${dl([
      ['经营假设', h.hypothesis || h.reason || '待核验'],
      ['证据期间', date(proof.period_end)],
      ['营收同比', signed(m.revenue_growth)],
      ['经营利润率变化', finite(m.margin_change) ? num(m.margin_change * 100) + ' 个百分点' : '—'],
      ['估值输入的 63 日超额分数', signed(c.baseline_score63) + ' → ' + signed(c.forecast63)],
      [
        '概率区间',
        finite(pr.lower) && finite(pr.upper) ? pct(pr.lower) + ' 至 ' + pct(pr.upper) : '样本尚未支持区间',
      ],
      ['下一期指标', h.observable || '尚未登记'],
      ['失效条件', h.invalidation || '尚未登记'],
      ['核验期限', date(h.deadline)],
    ])}${link(proof.source_url || c.source_url, 'SEC 原始申报')} ${link(h.notice?.source_url, '较新业绩公告')} ${link(c.price_url, '行情来源')}` +
    details(
      '估值、原始数值与计算口径',
      (models.length
        ? table(['模型', '原假设 USD/股', '本期 USD/股', '口径'], models)
        : empty('估值输入不足', c.reason)) +
        (facts.length ? table(['原始指标', '上年同期', '本期', '原始单位', '标签'], facts) : '') +
        dl([
          ['财报公开', when(proof.available_at || c.dates?.published_at)],
          ['初次取得', when(proof.observed_at)],
          ['案例计算', when(c.dates?.valuation_at)],
          ['年化波动率', pct(c.volatility)],
          ['风险样本', num(c.risk_days, 0) + ' 个交易日'],
        ]) +
        limits.map(foot).join(''),
    )
  );
}
function candidateTable(candidates) {
  if (!candidates.length) return empty('没有符合筛选条件的企业');
  return table(
    ['公司', '判断', '参考价 · USD', '双模型估值 · USD/股', '63 日跑赢概率'],
    candidates.map((c) => [
      `<button class="iw-symbol" data-act="candidate" data-id="${e(c.symbol)}">${e(c.symbol)}<small>${e(c.name)}</small></button>`,
      tag(word(c.status), c.status === 'eligible' ? 'green' : ''),
      e(num(c.price)),
      e(finite(c.fair_low) && finite(c.fair_high) ? num(c.fair_low) + ' – ' + num(c.fair_high) : '—'),
      finite(c.probability_forecast?.probability)
        ? e(pct(c.probability_forecast.probability))
        : '<span class="iw-muted">弃答</span>',
    ]),
  );
}
function positionsTable(items) {
  return items.length
    ? table(
        ['企业', '动作', '当前权重', '目标权重', '增减股数', '理由'],
        items.map((p) => [
          e(p.symbol),
          e(actionNames[p.action] || word(p.action)),
          pct(p.current_weight),
          pct(p.target_weight),
          num(p.quantity),
          e(p.reason),
        ]),
      )
    : empty('本次没有调仓项目', '账户资金继续按现有配置持有。');
}
function decision(ctx) {
  const s = ctx.state,
    p = s.latest,
    b = s.book,
    q = p.policy,
    weight = b.equity > 0 && finite(b.cash) ? 1 - b.cash / b.equity : null;
  const risk = [
    ['股票总敞口', weight, q.max_exposure],
    [
      '最大单一持仓',
      b.positions.every((x) => finite(x.weight)) ? Math.max(0, ...b.positions.map((x) => x.weight)) : null,
      q.max_weight,
    ],
    ['拟议组合年化波动', p.risk?.volatility, q.max_volatility],
  ];
  const bars = risk
    .map(
      ([k, v, max]) =>
        `<div class="iw-bound"><div><span>${e(k)}</span><b>${pct(v)} <small>/ ${pct(max)} 上限</small></b></div>${finite(v) ? gauge(v, max) : '<div class="iw-no-meter">本次没有可计量的调仓提议</div>'}</div>`,
    )
    .join('');
  return (
    head(
      ctx,
      '决策',
      '统一比较机会、现金、风险和交易成本。模拟委托需要人工审批。',
      go('decision/valuation', '交互估值'),
    ) +
    `<div class="iw-grid uneven">${block(actionNames[p.action] || '判断待核对', `<p class="iw-lead">${e(p.summary)}</p><div class="iw-actions">${p.can_approve ? btn('approve', '复核并批准', p.id, 'primary') : ''}${p.can_reject ? btn('reject', '记录拒绝理由', p.id) : ''}${btn('snapshot', '查看冻结决策', p.id)}${btn('generate', '重新评估')}</div>`, date(p.as_of) + ' 收盘 · ' + when(p.created_at) + ' 签发')}${block('组合风险约束', bars, `行业上限 ${pct(q.max_sector, 0)} · 不使用杠杆`)}</div>` +
    block(
      '哪些公司进入比较',
      `<div class="iw-filter"><label>搜索 <input type="search" data-find placeholder="代码或公司名"></label><label>判断 <select data-status><option value="">全部</option>${[...new Set(p.candidates.map((c) => c.status))].map((k) => `<option value="${e(k)}">${e(word(k))}</option>`).join('')}</select></label></div><div data-candidate-table>${candidateTable(p.candidates)}</div>`,
      date(p.as_of) + ' 收盘 · 点击公司可核对财报、估值与弃答原因',
    ) +
    block(
      '目标仓位与委托',
      positionsTable(p.positions) +
        details(
          '模拟账本与成交',
          ring(b) +
            (b.orders.length
              ? table(
                  ['公司', '提交时间', '方向', '股数', '状态', '成交日', '费用 USD'],
                  b.orders.map((o) => [
                    e(o.symbol),
                    e(when(o.requested_at)),
                    o.side === 'buy' ? '买入' : '卖出',
                    num(o.quantity),
                    e(word(o.status)),
                    e(date(o.execution_day)),
                    num(o.fee),
                  ]),
                )
              : empty('账本没有委托')) +
            foot(
              '单向滑点 ' +
                num(q.slippage_bps) +
                ' 基点，每单费用 ' +
                num(q.fee_fixed) +
                ' 美元加成交额 ' +
                num(q.fee_bps) +
                ' 基点。',
            ),
        ),
    ) +
    details(
      '研究快照与决策记录',
      table(
        ['生成时间', '决策', '审阅状态', '冻结记录'],
        s.history.map((o) => [
          e(when(o.created)),
          e(actionNames[o.action]),
          e(o.status === 'pending' ? '可审阅' : word(o.status)),
          btn('snapshot', '查看', o.id),
        ]),
      ) + btn('research-records', '查看人工研究快照'),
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
    ['已冻结观察', num(k.cases, 0), '包含未获仓位的候选'],
    ['市场结果到期', num(k.matured, 0), '证券与行情日去重'],
    ['独立期间', num(k.independent_periods, 0), '时间重叠单独处理'],
    ['交易校准', word(c.status), '与影子比较分别检验'],
  ]);
  const bins = [
    ['已获支持', oper.confirmed, 'green'],
    ['被后续财报反驳', oper.contradicted, 'clay'],
    ['等待新财报', oper.pending, 'gold'],
    ['资料时序不合格', oper.unscorable, 'gray'],
  ];
  const total = bins.reduce((a, [, n]) => a + n, 0);
  const hist = arr(s.validation.prior)[0]?.operating_validation;
  return (
    head(ctx, '学习', '检查预测错在哪里，哪些解释有证据，以及修正能否在之后的样本上成立。') +
    metric +
    `<div class="iw-grid">${block('经营假设的验证', total ? bins.map(([name, n, t]) => `<div class="iw-count"><span>${e(name)}</span>${gauge(n, total || 1, t)}<b>${n}</b></div>`).join('') : empty('还没有已冻结的经营假设'), '生产 · 以同一公司下一份同频原始财报核验')}${block(
      '可识别的错误',
      attr.length
        ? attr
            .slice(0, 3)
            .map(
              (a, i) =>
                `<button class="iw-row-btn" data-act="attribution" data-id="${i}"><b>${e(a.symbol)}</b><span>${e(date(a.as_of))} · 误差 ${signed(a.magnitude_error)}</span></button>`,
            )
            .join('')
        : empty(
            '尚无到期的影子预测',
            '每条观察都会保留事前判断。市场结果到期后，分别核对方向、幅度、基准变化与后续财报。',
          ),
      '',
      hist ? go('validation', '历史反例') : '',
    )}</div>` +
    block(
      '方法之间怎样竞争',
      `<div class="iw-contest">${['提出方法', '冻结预测', '独立期间对照', '保留或淘汰'].map((t) => `<span>${e(t)}</span>`).join('')}</div>` +
        (methods.length
          ? table(
              ['影子方法', '角色或状态', '冻结数', '到期数', '方向正确率', '平均绝对误差'],
              methods.map((a, i) => [
                btn('method', a.name || '方法', String(i)),
                e(word(a.status)),
                num(a.published, 0),
                num(a.matured, 0),
                pct(a.direction_rate),
                pct(a.mae),
              ]),
            )
          : empty('等待首个可登记的方法')) +
        shadowObservations(ctx) +
        details(
          '竞赛口径和当前进度',
          dl([
            ['当前比较', m.summary || word(m.status)],
            [
              '方法来源',
              '八个固定对照。八期已到期的预测若有至少六期同向偏差，还可根据误差中位数提出一条修正式。',
            ],
            ...(comp.training?.synthesis
              ? [
                  ['提议时的偏差', signed(comp.training.synthesis.raw_median)],
                  ['事前锁定的固定对照', comp.fixed_control_name],
                  ['冻结修正量', num(comp.training.synthesis.offset_bp, 0) + ' 基点'],
                  ['偏差同向的训练期', num(comp.training.synthesis.same_direction_periods, 0) + ' / 8'],
                ]
              : []),
            ['训练期间', num(comp.training_periods, 0)],
            ['随后验证期间', num(comp.validation_periods, 0)],
            ['交易权限', '影子方法仅竞争研究资格。增仓仍须通过概率和幅度检验、组合风控与人工审批。'],
          ]),
        ),
      '全部方法使用同一观察对象、起点、期限及费用。',
    ) +
    block('观测规则能否改善预测', worldExperiments(ctx), '真实历史披露与日线重建，和生产前瞻单独计数。') +
    block(
      '修正、撤回与知识记录',
      (log.length
        ? `<ol class="iw-timeline">${log
            .slice(0, 18)
            .map(
              (x) =>
                `<li><time>${e(when(x.at))}</time><b>${e(x.title)}</b><p>${e(typeof x.reason === 'string' ? x.reason : '记录已冻结')}</p></li>`,
            )
            .join('')}</ol>`
        : empty('暂无模型变更记录')) +
        details(
          '交易概率与漂移监测',
          arr(c.rows)
            .map(
              (r) =>
                `<div class="iw-reason"><b>${e(r.name)}</b><span>${e(r.value)}</span><p>${e(r.detail)}</p></div>`,
            )
            .join(''),
        ),
      c.summary,
      c.can_withdraw ? btn('withdraw', '撤回校准模型') : '',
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
    ...(s.validation.prior.length ? [['prior', '2024 历史对照']] : []),
    ['forward', '生产前瞻'],
  ];
  return (
    head(ctx, '验证', '在当时可见的信息上比较预测、组合及基准。') +
    block(
      '策略能否跑赢基准',
      `<div class="iw-filter"><label>验证样本 <select data-cohort>${tabs.map(([id, name]) => `<option value="${e(id)}" ${id === first ? 'selected' : ''}>${e(name)}</option>`).join('')}</select></label></div><div data-verification></div>`,
      '真实收盘价、模拟成本与同口径基准',
    ) +
    block(
      '证据与适用边界',
      (hold.conclusion
        ? foot(
            typeof hold.conclusion === 'string'
              ? hold.conclusion
              : hold.conclusion.detail || hold.conclusion.summary || '详见各队列的结果。',
          )
        : '') +
        details(
          '样本来源、局限与成本口径',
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
              .map((u, i) => link(u, '资料来源 ' + (i + 1)))
              .join(' · '),
        ) +
        details('核对真实正例与反例', `<div data-study-examples></div>`),
      '单一历史队列、收益不明的退市权利及事后修订会限制结论。',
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
    host.innerHTML = empty('暂无可比较的净值路径', '等待取得真实收盘或解决样本的定价缺口。');
    return;
  }
  const keys = ['full', 'spy_70', 'spy_100'],
    selected = new Set(keys);
  let idx = rows.length - 1;
  host.innerHTML = `<div class="iw-legend">${keys.map((k) => `<label><input type="checkbox" value="${k}" checked><i style="background:${colors[k]}"></i>${e(seriesNames[k])}</label>`).join('')}</div><div data-plot></div><label class="iw-range">观察日 <input type="range" min="0" max="${rows.length - 1}" value="${idx}"></label><div data-reading class="iw-readout" aria-live="polite"></div>${foot(source)}${details(
    '查看逐日数值 · 美元',
    table(
      ['收盘日', ...keys.map((k) => seriesNames[k])],
      rows.map((r) => [e(r.date), ...keys.map((k) => num(r[k]))]),
    ),
  )}`;
  const range = host.querySelector('input[type=range]');
  function draw() {
    const vals = rows
      .flatMap((r) => [...selected].map((k) => r[k]).filter(finite))
      .map((n) => n / initial - 1);
    const box = host.querySelector('[data-plot]'),
      out = host.querySelector('[data-reading]');
    range.value = idx;
    const current = rows[idx];
    out.textContent =
      date(current.date) +
      '  ' +
      [...selected]
        .map((k) => seriesNames[k] + ' ' + (finite(current[k]) ? signed(current[k] / initial - 1) : '缺数'))
        .join('  ·  ');
    if (!vals.length) {
      box.innerHTML = empty('当前选择没有可比较的观测');
      return;
    }
    const lo = Math.min(0, ...vals),
      hi = Math.max(0, ...vals),
      pad = Math.max((hi - lo) * 0.08, 0.005);
    const low = lo - pad,
      high = hi + pad,
      w = Math.max(300, Math.min(960, Math.round(box.getBoundingClientRect().width || 700))),
      h = 202,
      left = 48,
      right = w - 12,
      top = 16,
      bot = h - 27;
    const x = (i) => left + ((right - left) * i) / Math.max(1, rows.length - 1),
      y = (v) => bot - ((v / initial - 1 - low) / (high - low)) * (bot - top);
    const guides = Array.from({ length: 4 }, (_, i) => {
      const v = low + ((high - low) * i) / 3,
        yy = y((1 + v) * initial);
      return `<path d="M${left} ${yy}H${right}" class="iw-gridline"/><text x="${left - 6}" y="${yy + 4}" text-anchor="end">${e(pct(v, 1))}</text>`;
    }).join('');
    const paths = [...selected]
      .map((k) => {
        let d = '',
          start = true;
        rows.forEach((r, i) => {
          if (!finite(r[k])) {
            start = true;
            return;
          }
          d += (start ? ' M' : ' L') + x(i).toFixed(2) + ' ' + y(r[k]).toFixed(2);
          start = false;
        });
        return `<path d="${d}" stroke="${colors[k]}" stroke-width="2.4" fill="none" stroke-linejoin="round"/>${finite(current[k]) ? `<circle cx="${x(idx)}" cy="${y(current[k])}" r="3.6" fill="${colors[k]}"><title>${e(seriesNames[k])} ${num(current[k])} USD</title></circle>` : ''}`;
      })
      .join('');
    box.innerHTML = `<svg class="iw-chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="从同一资金起点的累计价格净收益">${guides}<path d="M${left} ${y(initial)}H${right}" class="iw-zero"/><path d="M${x(idx)} ${top}V${bot}" class="iw-cursor"/>${paths}<text x="${left}" y="${h - 6}">${e(rows[0].date)}</text><text x="${right}" y="${h - 6}" text-anchor="end">${e(rows.at(-1).date)}</text></svg>`;
    box.onpointerdown = (ev) => {
      const rect = box.getBoundingClientRect();
      idx = Math.min(
        rows.length - 1,
        Math.max(
          0,
          Math.round(
            ((((ev.clientX - rect.left) / rect.width) * w - left) / (right - left)) * (rows.length - 1),
          ),
        ),
      );
      draw();
    };
  }
  host.querySelectorAll('input[type=checkbox]').forEach(
    (n) =>
      (n.onchange = () => {
        if (n.checked) selected.add(n.value);
        else selected.delete(n.value);
        draw();
      }),
  );
  range.oninput = () => {
    idx = Number(range.value);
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
    ? `${date(s.forward.started)} 起 · ${num(s.forward.sessions, 0)} 次收盘`
    : `${date(group?.start)} 至 ${date(group?.end)} · ${num(group?.session_count, 0)} 个交易日`;
  host.innerHTML =
    `<p class="iw-chart-title">累计价格净收益 <span>${e(time)}</span></p><div class="iw-plot-box" data-series><p class="iw-caption" role="status">正在读取对应交易日…</p></div>` +
    (rows.length
      ? table(['组合或消融', '净收益', '最大回撤', '年化夏普', '成交笔数'], rows)
      : empty('这一批没有已核验结果')) +
    (!f
      ? details(
          '样本、弃答与增量',
          dl([
            ['成员', arr(group?.symbols).join('、') || '参见冻结范围'],
            ['决策次数', num(group?.decision_count, 0)],
            ['有估值分数', num(cal.forecast_count, 0)],
            ['可核验结果', num(cal.observed_labels, 0)],
            ['最多互不重叠的观察窗', num(cal.max_nonoverlapping_windows, 0)],
            [
              '分数的发行人分布',
              Object.entries(cal.scored_by_symbol || {})
                .map(([k, n]) => k + ' ' + n + ' 个')
                .join('、') || '见已归档分段结果',
            ],
            ['跨期剔除', num(cal.purged, 0)],
            ['已发布概率', num(cal.probability_count, 0)],
            ['Brier 误差', num(cal.brier, 4)],
            ['消融改变的估值分数', num(ab.changed_score_count, 0)],
            ['结论', ab.detail || group?.detail || '样本外收益与方法归因须分别检验。'],
          ]) +
            arr(group?.limitations || group?.coverage?.limitations)
              .map(foot)
              .join(''),
        )
      : foot('生产前瞻只使用首次实际签发后的共同收盘。无有效观察时，收益与风险保留空值。'));
  if (!f && group?.status === 'unidentified')
    host.insertAdjacentHTML(
      'afterbegin',
      empty('这一组策略绩效无法完整核验', group.coverage?.reason || '成员已保留，缺失市值留空。'),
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
        ? '来源为生产模拟账本与 SPY 共同日线。金额单位为美元。'
        : '来源为冻结的历史日线与成本账本。曲线单位为累计价格回报。',
    );
  } catch (error) {
    if (box.isConnected) box.innerHTML = empty('净值序列暂时无法读取', error.message);
  }
}
function snapshot(ctx, id) {
  return ctx.api('/api/decisions/' + encodeURIComponent(id)).then((p) => {
    ctx.openDetail(
      '冻结决策',
      `<h3>${e(actionNames[p.action] || p.action)}</h3><p>${e(p.summary)}</p>${dl([
        ['生成', when(p.created_at)],
        ['参考行情', date(p.as_of)],
        ['审批截至', when(p.expires_at)],
        ['记录指纹', p.edition],
        ['审批状态', p.status === 'pending' ? '待审阅' : word(p.status)],
        ['审阅理由', p.review_reason || '尚无'],
      ])}${positionsTable(p.positions)}${details(
        '当时冻结的候选',
        table(
          ['企业', '当时依据', '63 日超额分数', '跑赢概率'],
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
function form(ctx, title, intro, fields, save, submit = '保存') {
  const b = ctx.openDetail(
    title,
    `<p>${e(intro)}</p><form class="wb-form">${fields}<p class="form-msg" role="alert"></p><button class="btn btn-primary">${e(submit)}</button></form>`,
  );
  ctx.bindForm(b.querySelector('form'), async (v, f) => {
    await save(v, f);
    ctx.closeDetail();
    await ctx.reload();
    ctx.notify('已保存');
  });
}
function settings(ctx) {
  const s = ctx.state,
    q = s.research_settings,
    b = ctx.openDetail(
      '运行设置',
      `<h3>系统决策与影子观察</h3>${dl([
        ['当前状态', s.settings.enabled ? '自动运行' : '已暂停自动研究'],
        ['运行时间', s.settings.frequency],
        ['今日任务', s.settings.used_today + ' / ' + s.settings.daily_limit],
      ])}${btn('toggle', s.settings.enabled ? '暂停自动研究' : '启用自动研究')}<hr><h3>公司与主题研究</h3><form class="wb-form"><label><input name="enabled" type="checkbox" ${q.enabled ? 'checked' : ''}> 定期刷新研究范围</label>${field('scope', '公司或主题，用逗号分隔', 'text', q.scope)}${field('interval_hours', '执行间隔 · 小时', 'number', q.interval_hours)}${field('daily_limit', '每日任务上限', 'number', q.daily_limit)}${field('model_daily_limit', '每日模型调用上限', 'number', q.model_daily_limit)}<p class="form-msg" role="alert"></p><button class="btn btn-primary">保存研究设置</button></form>`,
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
    ctx.notify('设置已更新');
  });
}
async function records(ctx) {
  const s = await ctx.api('/api/state');
  const b = ctx.openDetail(
    '研究记录',
    details(
      '冻结的研究快照 · ' + s.snapshots.length,
      s.snapshots
        .map(
          (x) =>
            `<button class="iw-row-btn" data-record="${e(x.id)}"><b>${e(x.title)}</b><span>${e(date(x.created_at))}</span></button>`,
        )
        .join('') || empty('尚无研究快照'),
    ) +
      details(
        '笔记与来源 · ' + s.notes.length,
        s.notes
          .map(
            (n) =>
              `<div class="iw-reason"><b>${e(n.query)}</b><p>${e(n.text)}</p>${link(n.source_url, '原始来源')}</div>`,
          )
          .join('') || empty('尚无人工笔记'),
      ) +
      details(
        '已归档人工模拟账本',
        foot('新委托统一使用系统决策审批。') +
          table(
            ['证券', '日期', '方向', '状态'],
            arr(s.portfolio.trades).map((t) => [
              e(t.symbol || t.ticker),
              e(date(t.requested_at || t.created_at)),
              t.side === 'buy' ? '买入' : '卖出',
              e(word(t.status)),
            ]),
          ),
      ) +
      go('decision/valuation', '比较估值研究快照'),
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
              ['生成时间', when(a.created_at)],
              ['参考股价 USD', num(a.price)],
              ['当时判断', a.judgment || '未填写'],
            ]) +
              table(
                ['预测或指标', '状态', '实际'],
                arr(obs.rows).map((v) => [
                  e(v.indicator || v.name || v.title || '经营指标'),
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
                `<div class="iw-reason"><b>${e(r.symbol || r.name || r.title || '历史观察')}</b><p>${e(r.detail || r.reason || r.description || (finite(r.gross_excess) ? date(r.entry) + ' 至 ' + date(r.target) + '，相对 SPY 的实际价格收益 ' + signed(r.gross_excess) + '，当时估值分数 ' + signed(r.forecast63) + '。' : '按当时资料重建'))}</p>${link(r.filing_url || r.url || r.source_url || r.operating_facts?.url, '原始资料')}</div>`,
            )
            .join('')
        : foot('样本与原始来源可在对应队列的数值表核对。');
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
        if (c) ctx.openDetail(c.symbol + ' · 判断依据', candidateBody(c, s.latest));
      }
      if (a === 'snapshot') await snapshot(ctx, id);
      if (a === 'settings') settings(ctx);
      if (a === 'job') ctx.showJob(id);
      if (a === 'hypothesis') ctx.showHypothesisForm();
      if (a === 'note')
        form(
          ctx,
          '记录研究笔记',
          '记录来源、事实和自己的解释。',
          field('query', '公司或主题') +
            '<label class="form-field">研究笔记<textarea name="text" maxlength="8000" required></textarea></label><label class="form-field">来源链接<input type="url" name="source_url"></label>',
          (v) => ctx.api('/api/notes', v),
        );
      if (a === 'research')
        form(
          ctx,
          '研究公司或主题',
          '公司代码将匹配发行人。主题材料可保存为待核验线索。',
          field('query', '公司、代码或主题'),
          (v) => ctx.api('/api/jobs', v),
          '开始研究',
        );
      if (a === 'research-records') await records(ctx);
      if (a === 'refresh' || a === 'generate') {
        node.disabled = true;
        try {
          await ctx.api(
            a === 'refresh' ? '/api/jobs' : '/api/decisions/generate',
            a === 'refresh' ? { kind: 'strategy', query: '核验披露、行情与组合' } : {},
          );
          await ctx.reload();
          ctx.notify(a === 'refresh' ? '已加入采集队列' : '已核对当前方案');
        } finally {
          node.disabled = false;
        }
      }
      if (a === 'withdraw')
        form(
          ctx,
          '撤回校准模型',
          '写明失效依据。待执行的相关增仓委托将重新接受核验。',
          field('reason', '撤回依据'),
          (v) =>
            ctx.api('/api/decisions/model/rollback', {
              reason: v.reason,
              expected: s.calibration.review_token,
            }),
          '确认撤回',
        );
      if (a === 'reject' || a === 'approve') {
        const approve = a === 'approve',
          b = ctx.openDetail(
            approve ? '批准模拟方案' : '拒绝模拟方案',
            `<p>${e(s.latest.summary)}</p>${positionsTable(s.latest.positions)}<form class="wb-form">${approve ? '<label><input type="checkbox" required> 已核对研究快照、仓位及模拟成本</label>' : field('reason', '拒绝理由')}<p class="form-msg" role="alert"></p><button class="btn btn-primary">${approve ? '确认批准模拟方案' : '确认拒绝'}</button></form>`,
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
            ['方法', m.formula || m.description],
            ['竞赛状态', word(m.status)],
            ['已冻结', num(m.published, 0)],
            ['已到期', num(m.matured, 0)],
            ['平均绝对误差', pct(m.mae)],
            ['方向正确率', pct(m.direction_rate)],
          ]),
        );
      }
      if (a === 'attribution') {
        const m = s.methods.attributions[Number(id)];
        ctx.openDetail(
          '误差归因 · ' + m.symbol,
          dl([
            ['参考日', date(m.as_of)],
            ['预测超额', signed(m.predicted_excess)],
            ['实际超额', signed(m.actual_excess)],
            ['幅度误差', pct(m.magnitude_error)],
            ['基准意外', signed(m.benchmark_surprise)],
            ['同期经营核验', word(m.operating_status)],
            ['仍不可解释', m.unknown_reason || '单次价格结果无法识别全部原因。'],
          ]),
        );
      }
    } catch (error) {
      ctx.notify(error.message || '操作暂未完成');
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
      ['公司', row.symbol],
      ['期间', date(row.period_start) + ' 至 ' + date(row.period_end)],
      ['本期', format(row.current)],
      ['上期或基线', format(row.previous)],
      ['计算方法', row.method],
      ['可用时间', when(row.available_at)],
      ['实际获取', when(row.observed_at)],
      ['证据状态', row.window_reason || row.reason],
    ]) +
      arr(row.limitations).map(foot).join('') +
      link(row.source_url, '原始资料') +
      details(
        '各期原件',
        arr(row.sources)
          .map((o) => link(o.source_url || o.url, o.accession || o.end || '原件'))
          .join(' · ') +
          arr(row.newer_sources)
            .map(
              (o) =>
                '<p>' +
                e(
                  (o.form || '披露') +
                    ' · ' +
                    (o.period_end || '期间待核对') +
                    ' · 公开于 ' +
                    date(o.available_at),
                ) +
                ' ' +
                link(o.source_url, o.role === 'newer_periodic_filing' ? '较新定期报告' : '较新业绩公告') +
                '</p>',
            )
            .join(''),
      ),
  );
}
function reconstruct(ctx, index) {
  const g = ctx.state.world.retrospective.groups[index];
  const pairs = [
    ['confirmed', '得到支持'],
    ['refuted', '被后续资料反驳'],
    ['insufficient', '输入不足'],
  ];
  ctx.openDetail(
    g.title + ' · 历史核对',
    pairs
      .map(([k, name]) => {
        const a = g.examples?.[k];
        if (!a) return '';
        const c = a.check || {};
        return `<section class="iw-example"><h3>${e(name)} · ${e(a.symbol)}</h3>${dl([
          ['原观察期末', date(a.period_end)],
          ['当时假设', a.hypothesis?.claim || a.reason || '资料待补'],
          ['预测目标', pct(c.target)],
          ['实际', pct(c.actual)],
          ['无变化基线', pct(c.baseline)],
          ['后续观察期末', date(c.period_end)],
        ])}${link(a.source_url, '当时资料')} ${link(c.source_url, '后续原件')}</section>`;
      })
      .join(''),
  );
}

function shadowObservations(ctx) {
  const m = ctx.state.methods,
    rows = arr(m.pending_forecasts),
    names = new Map(arr(m.methods).map((x) => [x.id, x.name]));
  return details(
    '查看已冻结的影子判断 · 最近 ' + rows.length + ' 条',
    rows.length
      ? table(
          ['企业', '参考日', '方法', '冻结超额估计', '实际结果'],
          rows.map((x) => [
            e(x.symbol),
            e(date(x.as_of)),
            e(names.get(x.method_id) || x.method_name || '影子方法'),
            signed(x.predicted_excess),
            e(x.missing_reason || '等待到期'),
          ]),
        )
      : empty('暂时没有待验记录'),
  );
}
