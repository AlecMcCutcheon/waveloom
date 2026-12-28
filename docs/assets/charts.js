/* WaveLoom charts: tiny SVG/canvas-free renderer using local JSON only. */
(function () {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';
  var cache = {};

  var COLORS = {
    teal: '#34d399', blue: '#60a5fa', amber: '#fbbf24', red: '#f87171',
    violet: '#c084fc', muted: '#93a4b8', line: '#223044', grid: '#1a2637',
    text: '#dce7f3', panel: '#0f1722'
  };
  var STATUS = {
    'kept baseline': COLORS.teal, 'kept': COLORS.teal, 'shipped': COLORS.teal,
    'raw copy': COLORS.blue, 'baseline method': '#93c5fd', 'study tool': COLORS.blue,
    'shelved': COLORS.violet, 'exploratory': COLORS.amber, 'negative': COLORS.red
  };

  function loadJSON(src) {
    if (!cache[src]) {
      cache[src] = fetch(src).then(function (r) {
        if (!r.ok) { throw new Error('HTTP ' + r.status); }
        return r.json();
      });
    }
    return cache[src];
  }

  function svg(w, h, label) {
    var s = document.createElementNS(NS, 'svg');
    s.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    s.setAttribute('role', 'img');
    s.setAttribute('aria-label', label);
    s.setAttribute('focusable', 'false');
    return s;
  }

  function add(parent, tag, attrs) {
    var n = document.createElementNS(NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    }
    parent.appendChild(n);
    return n;
  }

  function text(parent, x, y, str, cls, anchor) {
    var t = add(parent, 'text', { x: x, y: y });
    if (cls) { t.setAttribute('class', cls); }
    if (anchor) { t.setAttribute('text-anchor', anchor); }
    t.textContent = str;
    return t;
  }

  function tip(node, str) {
    var t = add(node, 'title', null);
    t.textContent = str;
  }

  function fmt(v, digits) {
    if (v === null || v === undefined || isNaN(v)) { return '—'; }
    return Number(v).toFixed(digits === undefined ? 2 : digits);
  }

  function signed(v, digits) {
    if (v === null || v === undefined || isNaN(v)) { return '—'; }
    var s = Number(v).toFixed(digits === undefined ? 2 : digits);
    return v > 0 ? '+' + s : s;
  }

  function scale(d0, d1, r0, r1) {
    return function (v) { return r0 + (v - d0) / (d1 - d0) * (r1 - r0); };
  }

  function line(parent, x1, y1, x2, y2, cls) {
    return add(parent, 'line', { x1: x1, y1: y1, x2: x2, y2: y2, 'class': cls || 'grid' });
  }

  // ------------------------------------------------------------ progression
  function progression(container, data) {
    var rows = data.progression.slice();
    var W = 760, H = 440, L = 58, R = 26, T = 22, B = 56;
    var PW = W - L - R, PH = H - T - B;
    var xMin = 17, xMax = 22, yMin = 0.35, yMax = 3.12;
    var x = scale(xMin, xMax, L, L + PW);
    // logarithmic EW-LSD axis: spreads the tight 0.46-0.71 dB cluster; low values at top = better
    var y = scale(Math.log(yMin), Math.log(yMax), T, T + PH);
    function yv(v) { return y(Math.log(v)); }
    var s = svg(W, H, 'Scatter chart: mean SNR gain versus EW-LSD (log scale) for method generations. Up and right is better.');
    container.appendChild(s);

    // grid + ticks
    [17, 18, 19, 20, 21, 22].forEach(function (v) {
      line(s, x(v), T, x(v), T + PH, 'grid');
      text(s, x(v), T + PH + 20, String(v), 'tick', 'middle');
    });
    [0.5, 0.7, 1.0, 1.5, 2.0, 3.0].forEach(function (v) {
      line(s, L, yv(v), L + PW, yv(v), 'grid');
      text(s, L - 9, yv(v) + 3.5, v.toFixed(1), 'tick', 'end');
    });
    add(s, 'line', { x1: L, y1: T, x2: L, y2: T + PH, 'class': 'axis-line' });
    add(s, 'line', { x1: L, y1: T + PH, x2: L + PW, y2: T + PH, 'class': 'axis-line' });
    text(s, L + PW / 2, H - 10, 'Mean SNR gain over reference (dB)  →  higher is better', 'axis-title', 'middle');
    text(s, 16, T + PH / 2, 'EW-LSD ≤20 kHz (dB)  ↑ lower is better', 'axis-title', 'middle')
      .setAttribute('transform', 'rotate(-90 16 ' + (T + PH / 2) + ')');

    // baseline cross
    var base = data.baseline;
    add(s, 'line', { x1: x(base.snr_db), y1: T, x2: x(base.snr_db), y2: T + PH, 'stroke': COLORS.teal, 'stroke-opacity': 0.35, 'stroke-dasharray': '3 5', 'stroke-width': 1 });
    add(s, 'line', { x1: L, y1: yv(base.lsd_ew20_db), x2: L + PW, y2: yv(base.lsd_ew20_db), 'stroke': COLORS.teal, 'stroke-opacity': 0.35, 'stroke-dasharray': '3 5', 'stroke-width': 1 });
    text(s, L + 4, yv(base.lsd_ew20_db) - 6, 'rule baseline', 'tick', 'start').setAttribute('fill', COLORS.teal);

    // label placement: [dx, dy, anchor]; only key points get direct labels (tooltips + table cover the rest)
    var labels = {
      'raw-aac': [10, 15, 'start'],
      'raw-opus': [10, -8, 'start'],
      'rule-blend': [-10, 16, 'end'],
      'avg-rule-pair': [10, 14, 'start'],
      'all5-spectral': [10, 16, 'start'],
      'uncodec-model-opus-raw-aac': [-10, -11, 'end'],
      'raw-aac-low1000': [10, -9, 'start'],
      'refblend-real': [-10, -10, 'end']
    };

    rows.forEach(function (p) {
      var color = STATUS[p.status] || COLORS.muted;
      var px = x(p.snr_db), py = yv(p.lsd_ew20_db);
      var shape;
      if (p.window && p.window.indexOf('clip') === 0) {
        // hollow diamond = different clip window
        shape = add(s, 'path', {
          d: 'M ' + px + ' ' + (py - 7) + ' L ' + (px + 7) + ' ' + py + ' L ' + px + ' ' + (py + 7) + ' L ' + (px - 7) + ' ' + py + ' Z',
          fill: '#0b1220', stroke: color, 'stroke-width': 2.4
        });
      } else {
        shape = add(s, 'circle', { cx: px, cy: py, r: 6.2, fill: color, stroke: '#0b1220', 'stroke-width': 1.6 });
      }
      tip(shape, p.label + ' — SNR ' + fmt(p.snr_db) + ' dB, EW-LSD ' + fmt(p.lsd_ew20_db, 3) + ' dB [' + p.status + ', ' + p.window + '] ' + p.note);
      if (labels[p.id]) {
        var lb = labels[p.id];
        var t = text(s, px + lb[0], py + lb[1], p.short, 'point-label', lb[2]);
        t.setAttribute('fill', '#dce7f3');
      }
    });
  }

  // ---------------------------------------------------------------- sweep
  function sweep(container, data) {
    var rows = data.variants.filter(function (v) { return /^rawlow_\d+$/.test(v.id); })
      .sort(function (a, b) { return parseInt(a.id.split('_')[1], 10) - parseInt(b.id.split('_')[1], 10); });
    var W = 760, H = 486, L = 64, R = 22, T = 26, B = 58;
    var PW = W - L - R;
    var s = svg(W, H, 'Two-panel bar chart of raw AAC low-band cutoff sweep: SNR gain and tone improvement versus cutoff in Hz.');
    container.appendChild(s);
    var slot = PW / rows.length;
    var bw = Math.min(46, slot * 0.6);
    var xAt = function (i) { return L + slot * (i + 0.5); };

    // Panel 1: delta SNR, 0..0.6
    var p1Top = T, p1Bot = T + 172, p1H = p1Bot - p1Top;
    var y1 = scale(0, 0.62, p1Bot, p1Top);
    text(s, L, p1Top - 9, 'Δ SNR vs rule (dB)  ↑ better', 'axis-title', 'start');
    [0, 0.2, 0.4, 0.6].forEach(function (v) {
      line(s, L, y1(v), L + PW, y1(v), v === 0 ? 'zero' : 'grid');
      text(s, L - 9, y1(v) + 3.5, v.toFixed(1), 'tick', 'end');
    });
    rows.forEach(function (v, i) {
      var val = v.delta_snr_db;
      var top = y1(Math.max(0, val)), bottom = y1(0);
      var rect = add(s, 'rect', {
        x: xAt(i) - bw / 2, y: top, width: bw, height: Math.max(1, bottom - top), rx: 4,
        fill: v.id === 'rawlow_1000' ? COLORS.teal : '#3f8ee8', stroke: v.id === 'rawlow_1000' ? '#d1fae5' : 'none', 'stroke-width': 1.5
      });
      tip(rect, 'Cutoff ' + v.id.split('_')[1] + ' Hz: ΔSNR ' + signed(val, 3) + ' dB, ΔLSD ' + signed(v.delta_lsd_db, 4) + ' dB, ' + v.both_metric_wins + '/6 both wins');
      text(s, xAt(i), top - 6, signed(val, 3), 'bar-label', 'middle');
    });

    // Panel 2: tone improvement = -delta LSD, negative is better
    var p2Top = T + 224, p2Bot = T + 224 + 158, p2H = p2Bot - p2Top;
    var y2 = scale(-0.010, 0.018, p2Bot, p2Top);
    text(s, L, p2Top - 9, 'Tone improvement: −Δ EW-LSD vs rule (dB)  ↑ better', 'axis-title', 'start');
    [-0.005, 0, 0.005, 0.010, 0.015].forEach(function (v) {
      line(s, L, y2(v), L + PW, y2(v), v === 0 ? 'zero' : 'grid');
      text(s, L - 9, y2(v) + 3.5, (v > 0 ? '+' : '') + v.toFixed(3), 'tick', 'end');
    });
    rows.forEach(function (v, i) {
      var imp = -v.delta_lsd_db;
      var zero = y2(0);
      var yv = y2(imp);
      var rect = add(s, 'rect', {
        x: xAt(i) - bw / 2, y: Math.min(zero, yv), width: bw, height: Math.max(1, Math.abs(zero - yv)), rx: 4,
        fill: imp >= 0 ? (v.id === 'rawlow_1000' ? COLORS.teal : '#2aa889') : COLORS.red,
        stroke: v.id === 'rawlow_1000' ? '#d1fae5' : 'none', 'stroke-width': 1.5
      });
      tip(rect, 'Cutoff ' + v.id.split('_')[1] + ' Hz: tone improvement ' + signed(imp, 4) + ' dB (ΔLSD ' + signed(v.delta_lsd_db, 4) + ')');
      var ty = imp >= 0 ? yv - 6 : yv + 14;
      text(s, xAt(i), ty, signed(imp, 4), 'bar-label', 'middle');
      text(s, xAt(i), p2Bot + 20, v.id.split('_')[1], 'tick', 'middle');
    });
    text(s, L + PW / 2, H - 10, 'Raw AAC low-band cutoff (Hz)', 'axis-title', 'middle');
  }

  // ---------------------------------------------------------- song deltas
  function songDeltas(container, data) {
    var v = data.variants.filter(function (x) { return x.id === 'rawlow_1000'; })[0];
    var names = {
      '9f0iRfOBb6A': ['Solo Dolo', '9f0iRfOBb6A'], 'OrhLn2XjMa8': ['Bully', 'OrhLn2XjMa8'],
      'RJzS9DuzalA': ['Kaancepts 2', 'RJzS9DuzalA'], 'U0jcdVHbgcM': ['American Kids', 'U0jcdVHbgcM'],
      'V2uscv1zIds': ['Water', 'V2uscv1zIds'], 'Y9CSY2Yu94Q': ['Emergence', 'Y9CSY2Yu94Q']
    };
    var order = ['9f0iRfOBb6A', 'OrhLn2XjMa8', 'RJzS9DuzalA', 'U0jcdVHbgcM', 'V2uscv1zIds', 'Y9CSY2Yu94Q'];
    var W = 760, H = 536, L = 138, R = 22, T = 26;
    var PW = W - L - R;
    var s = svg(W, H, 'Horizontal bar panels: per-song SNR change and tone improvement for raw AAC below 1000 Hz versus the rule blend.');
    container.appendChild(s);

    function panel(top, title, accessor, domain, ticks, digits) {
      var rowH = 34, ph = rowH * order.length;
      var x = scale(domain[0], domain[1], L, L + PW);
      var zero = x(0);
      text(s, 8, top - 9, title, 'axis-title', 'start');
      ticks.forEach(function (tv) {
        line(s, x(tv), top, x(tv), top + ph, tv === 0 ? 'zero' : 'grid');
        text(s, x(tv), top + ph + 16, (tv > 0 ? '+' : '') + tv.toFixed(digits), 'tick', 'middle');
      });
      order.forEach(function (id, i) {
        var sv = v.per_song[id];
        var val = accessor(sv);
        var yy = top + i * rowH + 4;
        text(s, L - 10, yy + 8, names[id][0], 'bar-label', 'end');
        text(s, L - 10, yy + 22, names[id][1], 'tick', 'end');
        var xv = x(val);
        var rect = add(s, 'rect', {
          x: Math.min(zero, xv), y: yy, width: Math.max(2, Math.abs(xv - zero)), height: 18, rx: 4,
          fill: val >= 0 ? COLORS.teal : COLORS.red
        });
        tip(rect, names[id][0] + ': ΔSNR ' + signed(sv.delta_snr_db, 3) + ' dB, ΔLSD ' + signed(sv.delta_lsd_db, 4) + ' dB' + (sv.both_win ? ' — both metrics improve' : ' — SNR loss, not a both-metric win'));
        var lx = val >= 0 ? xv + 6 : xv - 6;
        var t = text(s, lx, yy + 13, signed(val, digits), 'bar-label', val >= 0 ? 'start' : 'end');
        if (val < 0) { t.setAttribute('fill', '#fca5a5'); }
      });
      return top + ph + 34;
    }

    var next = panel(T, 'Δ SNR vs rule (dB)  → better', function (sv) { return sv.delta_snr_db; }, [-0.4, 1.4], [-0.4, 0, 0.4, 0.8, 1.2], 2);
    panel(next + 14, 'Tone improvement: −Δ EW-LSD (dB)  → better', function (sv) { return -sv.delta_lsd_db; }, [-0.002, 0.024], [0, 0.005, 0.010, 0.015, 0.020], 3);
  }

  // ------------------------------------------------------------- heatmap
  function hexToRgb(h) {
    var n = parseInt(h.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function mixHex(a, b, t) {
    var A = hexToRgb(a), B = hexToRgb(b);
    var c = A.map(function (v, i) { return Math.round(v + (B[i] - v) * t); });
    return 'rgb(' + c.join(',') + ')';
  }
  function heatColor(val, lo, hi) {
    var t = Math.max(0, Math.min(1, (val - lo) / (hi - lo)));
    var stops = [[0, '#12263f'], [0.28, '#1d5b8a'], [0.52, '#17998a'], [0.78, '#9fd66b'], [1, '#ffe066']];
    for (var i = 1; i < stops.length; i++) {
      if (t <= stops[i][0]) {
        var f = (t - stops[i - 1][0]) / (stops[i][0] - stops[i - 1][0]);
        return mixHex(stops[i - 1][1], stops[i][1], f);
      }
    }
    return stops[stops.length - 1][1];
  }
  var HEAT_ROWS = {
    real: [['raw_aac_fmt140', 'Raw AAC fmt140'], ['raw_opus_fmt251', 'Raw Opus fmt251'], ['rule_blend', 'Rule blend'], ['rule_average', 'Rule blend, plain average'], ['raw_aac_low1000', 'Raw AAC <1000 Hz blend']],
    controlled: [['aac_ff_128', 'AAC ffmpeg 128'], ['aac_fdk_128', 'AAC FDK 128'], ['mp3_128', 'MP3 128'], ['opus_128', 'Opus 128'], ['vorbis_128', 'Vorbis 128']]
  };
  function heatmap(container, data) {
    var group = container.getAttribute('data-group') || 'real';
    var metric = container.getAttribute('data-metric') || 'snr';
    var source = group === 'real' ? data.real : data.controlled_128;
    var rows = HEAT_ROWS[group];
    var lo = metric === 'snr' ? (group === 'real' ? -2 : -3) : 0;
    var hi = metric === 'snr' ? (group === 'real' ? 34 : 36) : (group === 'real' ? 8 : 3);
    var bandNames = source[rows[0][0]].bands.map(function (b) { return b.name; });
    var table = document.createElement('table');
    table.className = 'heatmap';
    table.setAttribute('aria-label', (metric === 'snr' ? 'Per-band SNR in dB' : 'Per-band EW-LSD in dB') + ' — ' + (group === 'real' ? 'six real songs' : '30 controlled tracks at 128 kbps'));
    var thead = document.createElement('thead');
    var hr = document.createElement('tr');
    var th0 = document.createElement('th');
    th0.textContent = metric === 'snr' ? 'Source / band SNR (dB)' : 'Source / band EW-LSD (dB)';
    th0.className = 'rowhead';
    hr.appendChild(th0);
    bandNames.forEach(function (n) {
      var th = document.createElement('th');
      th.textContent = n.replace(' ', '\u00a0');
      th.scope = 'col';
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = document.createElement('tbody');
    rows.forEach(function (pair) {
      var tr = document.createElement('tr');
      var rh = document.createElement('th');
      rh.className = 'rowhead';
      rh.scope = 'row';
      rh.textContent = pair[1];
      tr.appendChild(rh);
      var byName = {};
      source[pair[0]].bands.forEach(function (b) { byName[b.name] = b; });
      bandNames.forEach(function (bn) {
        var b = byName[bn];
        var td = document.createElement('td');
        var val = b ? (metric === 'snr' ? b.snr_db : b.lsd_ew_db) : null;
        if (val === null || val === undefined) {
          td.textContent = '—';
        } else {
          var col = heatColor(val, lo, hi);
          td.style.background = col;
          td.style.color = val > (lo + (hi - lo) * 0.62) ? '#08131e' : '#f2f8ff';
          td.textContent = metric === 'snr' ? val.toFixed(1) : val.toFixed(2);
          td.title = pair[1] + ', ' + bn + ': ' + (metric === 'snr' ? 'SNR ' + val.toFixed(2) + ' dB' : 'EW-LSD ' + val.toFixed(3) + ' dB');
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    container.appendChild(table);
    var legend = document.createElement('div');
    legend.className = 'heat-legend';
    legend.innerHTML = '<span>' + fmt(lo) + ' dB</span><span class="heat-bar" aria-hidden="true"></span><span>' + fmt(hi) + ' dB</span><span class="muted">' +
      (metric === 'snr' ? 'higher is better' : 'lower is better') + ' · numbers in every cell</span>';
    container.appendChild(legend);
  }

  // ------------------------------------------------------------ codec128
  function codecBars(container, data) {
    var ids = ['aac_ff_128', 'aac_fdk_128', 'mp3_128', 'opus_128', 'vorbis_128'];
    var names = { aac_ff_128: 'AAC (ffmpeg)', aac_fdk_128: 'AAC (FDK)', mp3_128: 'MP3', opus_128: 'Opus', vorbis_128: 'Vorbis' };
    var rows = ids.map(function (id) { return data.controlled.filter(function (c) { return c.encode_id === id; })[0]; }).filter(Boolean);
    var W = 760, H = 444, L = 122, R = 56, T = 28;
    var PW = W - L - R;
    var s = svg(W, H, 'Horizontal bar panels comparing five codec families at nominal 128 kbps: SNR gain and EW-LSD.');
    container.appendChild(s);
    function panel(top, title, key, maxV, digits, lowerBetter) {
      var rowH = 27, ph = rowH * rows.length;
      var x = scale(0, maxV, L, L + PW);
      var best = lowerBetter
        ? Math.min.apply(null, rows.map(function (r) { return r[key]; }))
        : Math.max.apply(null, rows.map(function (r) { return r[key]; }));
      text(s, 8, top - 9, title, 'axis-title', 'start');
      for (var t = 0; t <= maxV; t += (maxV / 4)) {
        line(s, x(t), top, x(t), top + ph, t === 0 ? 'zero' : 'grid');
        text(s, x(t), top + ph + 15, t.toFixed(digits === 2 ? 0 : 1), 'tick', 'middle');
      }
      rows.forEach(function (r, i) {
        var yy = top + i * rowH + 4;
        text(s, L - 10, yy + 12, names[r.encode_id], 'bar-label', 'end');
        var val = r[key];
        var isBest = Math.abs(val - best) < 1e-9;
        var rect = add(s, 'rect', { x: L, y: yy, width: Math.max(2, x(val) - L), height: 16, rx: 4, fill: isBest ? COLORS.teal : '#3f8ee8' });
        tip(rect, names[r.encode_id] + ' at ' + fmt(r.file_bitrate_kbps, 1) + ' kbps actual: ' + (key === 'snr_db' ? 'SNR ' + fmt(val) + ' dB' : 'EW-LSD ' + fmt(val) + ' dB') + ' — ' + (lowerBetter ? 'lower' : 'higher') + ' is better');
        text(s, x(val) + 6, yy + 12, fmt(val, digits), 'bar-label', 'start');
      });
      return top + ph + 32;
    }
    var next = panel(T, 'SNR gain (dB)  → better', 'snr_db', 30, 1, false);
    panel(next + 14, 'EW-LSD ≤20 kHz (dB)  ← better', 'lsd_ew20_db', 1.5, 2, true);
  }

  // ------------------------------------------------------------- uncodec
  function uncodec(container, data) {
    var all = data.uncodec.variants;
    var ids = ['uncodec_fmt140', 'uncodec_fmt251', 'uncodec_rule_opus', 'uncodec_rule_aac', 'blend_uncodec_both', 'blend_uncodec251_raw140', 'blend_raw251_uncodec140'];
    var names = {
      uncodec_fmt140: ['UnCodec on raw AAC'], uncodec_fmt251: ['UnCodec on raw Opus'],
      uncodec_rule_opus: ['Rule → UnCodec (Opus)'], uncodec_rule_aac: ['Rule → UnCodec (AAC)'],
      blend_uncodec_both: ['Both model outputs → blend'], blend_uncodec251_raw140: ['Model Opus + raw AAC → blend'],
      blend_raw251_uncodec140: ['Raw Opus + model AAC → blend']
    };
    var rows = ids.map(function (id) { return all.filter(function (v) { return v.id === id; })[0]; }).filter(Boolean);
    var W = 760, H = 588, L = 206, R = 26, T = 28;
    var PW = W - L - R;
    var s = svg(W, H, 'Horizontal bar panels: UnCodec variants compared with the frozen rule blend on SNR change and tone improvement.');
    container.appendChild(s);
    function panel(top, title, accessor, domain, ticks, digits) {
      var rowH = 34, ph = rowH * rows.length;
      var x = scale(domain[0], domain[1], L, L + PW);
      var zero = x(0);
      text(s, 8, top - 9, title, 'axis-title', 'start');
      ticks.forEach(function (tv) {
        line(s, x(tv), top, x(tv), top + ph, tv === 0 ? 'zero' : 'grid');
        text(s, x(tv), top + ph + 16, (tv > 0 ? '+' : '') + tv.toFixed(digits), 'tick', 'middle');
      });
      rows.forEach(function (r, i) {
        var yy = top + i * rowH + 4;
        text(s, L - 10, yy + 8, names[r.id][0], 'bar-label', 'end');
        text(s, L - 10, yy + 22, 'both-metric wins ' + r.wins_both + '/6', 'tick', 'end');
        var val = accessor(r);
        var xv = x(val);
        var rect = add(s, 'rect', {
          x: Math.min(zero, xv), y: yy, width: Math.max(2, Math.abs(xv - zero)), height: 18, rx: 4,
          fill: r.wins_both >= 4 ? COLORS.amber : COLORS.violet,
          stroke: r.wins_both >= 4 ? '#fde68a' : 'none', 'stroke-width': 1.2
        });
        tip(rect, names[r.id][0] + ': mean SNR ' + fmt(r.mean_snr_gain_db) + ' dB, EW-LSD ' + fmt(r.mean_lsd_ew20_db, 3) + ' dB; ΔSNR ' + signed(r.delta_snr_db, 3) + ', ΔLSD ' + signed(r.delta_lsd_db, 3) + '; ' + r.wins_both + '/6 both wins');
        text(s, val >= 0 ? xv + 6 : xv - 6, yy + 13, signed(val, digits), 'bar-label', val >= 0 ? 'start' : 'end');
      });
      return top + ph + 34;
    }
    var next = panel(T, 'Δ SNR vs rule (dB)  → better', function (r) { return r.delta_snr_db; }, [-2.4, 0.4], [-2.4, -1.6, -0.8, 0, 0.4], 2);
    panel(next + 12, 'Tone improvement: −Δ EW-LSD (dB)  → better', function (r) { return -r.delta_lsd_db; }, [-0.52, 0.06], [-0.5, -0.4, -0.3, -0.2, -0.1, 0], 2);
  }

  // ------------------------------------------------- 3D TVLocal views
  function clearNode(node) {
    while (node.firstChild) { node.removeChild(node.firstChild); }
  }

  function makeControls(items, onChange) {
    var row = document.createElement('div');
    row.className = 'chart-3d-controls';
    items.forEach(function (it) {
      var lab = document.createElement('label');
      lab.textContent = it.label + ' ';
      var sel = document.createElement('select');
      sel.setAttribute('aria-label', it.label);
      it.options.forEach(function (o) {
        var opt = document.createElement('option');
        opt.value = o.value; opt.textContent = o.text;
        sel.appendChild(opt);
      });
      sel.value = it.value;
      sel.addEventListener('change', function () { onChange(it.key, sel.value); });
      lab.appendChild(sel);
      row.appendChild(lab);
    });
    return row;
  }

  function extentVals(vals, includeZero) {
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    if (includeZero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    var pad = (hi - lo || 1) * 0.08;
    return [lo - pad, hi + pad];
  }

  function tvlocalScatter(container, data) {
    var T = data.test_scatter;
    var keys = Object.keys(T.methods);
    var state = { method: T.default_method || keys[0], yaw: -0.65, pitch: 0.38 };
    var wrap = document.createElement('div'); wrap.className = 'chart-3d';
    var summary = document.createElement('span'); summary.className = 'chart-3d-summary';
    var controls = makeControls([{
      key: 'method', label: 'Method', value: state.method,
      options: keys.map(function (k) { return { value: k, text: T.methods[k].label || k }; })
    }], function (key, value) { state.method = value; draw(); updateSummary(); });
    controls.appendChild(summary);
    wrap.appendChild(controls);
    var svgHost = document.createElement('div'); wrap.appendChild(svgHost);
    container.appendChild(wrap);
    var W = 760, H = 548, cx = W / 2, cy = H / 2 + 8, S = 132;
    var s = svg(W, H, 'Rotatable 3D scatter of 30 locked-test tracks: frozen-rule SNR, SNR change and tone-error change against the rule, for one method at a time.');
    svgHost.appendChild(s);
    var allRows = [];
    keys.forEach(function (k) { T.methods[k].rows.forEach(function (r) { allRows.push(r); }); });
    var xr = extentVals(allRows.map(function (r) { return r.base_snr; }), false);
    var yr = extentVals(allRows.map(function (r) { return r.d_snr; }), true);
    var zr = extentVals(allRows.map(function (r) { return r.d_lsd; }), true);
    function nrm(v, lo, hi) { return (v - lo) / (hi - lo) * 2 - 1; }
    function project(nx, ny, nz) {
      var cyw = Math.cos(state.yaw), syw = Math.sin(state.yaw);
      var cp = Math.cos(state.pitch), sp = Math.sin(state.pitch);
      var x1 = nx * cyw - ny * syw;
      var y1 = nx * syw + ny * cyw;
      return { x: cx + x1 * S, y: cy - (y1 * sp + nz * cp) * S, d: y1 * cp - nz * sp };
    }
    function p3(x, y, z) { return project(x, y, z); }
    function edge(a, b, cls) {
      var pa = p3(a[0], a[1], a[2]), pb = p3(b[0], b[1], b[2]);
      return add(s, 'line', { x1: pa.x, y1: pa.y, x2: pb.x, y2: pb.y, 'class': cls || 'grid' });
    }
    function poly(pts, fill, opacity) {
      var d = pts.map(function (p, i) {
        var pr = p3(p[0], p[1], p[2]);
        return (i ? 'L ' : 'M ') + pr.x + ' ' + pr.y;
      }).join(' ') + ' Z';
      return add(s, 'path', { d: d, fill: fill, 'fill-opacity': opacity, stroke: 'none' });
    }
    function linspace(lo, hi, n) {
      var a = []; for (var i = 0; i < n; i++) { a.push(lo + (hi - lo) * i / (n - 1)); } return a;
    }
    function draw() {
      clearNode(s);
      // reference planes: dSNR=0 (blue) and dEW-LSD=0 (teal)
      poly([[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1]], COLORS.blue, 0.055);
      poly([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], COLORS.teal, 0.055);
      // box wireframe
      var corners = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]];
      [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]].forEach(function (e) {
        edge(corners[e[0]], corners[e[1]], 'grid');
      });
      // colored axes through the center
      [[[-1, 0, 0], [1, 0, 0], COLORS.blue], [[0, -1, 0], [0, 1, 0], COLORS.violet], [[0, 0, -1], [0, 0, 1], COLORS.teal]].forEach(function (ax) {
        var pa = p3(ax[0][0], ax[0][1], ax[0][2]), pb = p3(ax[1][0], ax[1][1], ax[1][2]);
        add(s, 'line', { x1: pa.x, y1: pa.y, x2: pb.x, y2: pb.y, stroke: ax[2], 'stroke-width': 1.4, 'stroke-opacity': 0.7 });
      });
      // tick labels on three front edges
      linspace(xr[0], xr[1], 5).forEach(function (v) {
        var p = p3(nrm(v, xr[0], xr[1]), -1, -1);
        text(s, p.x, p.y + 14, fmt(v, 1), 'tick', 'middle');
      });
      linspace(yr[0], yr[1], 4).forEach(function (v) {
        var p = p3(-1, nrm(v, yr[0], yr[1]), -1);
        text(s, p.x - 5, p.y + 10, signed(v, 1), 'tick', 'end');
      });
      linspace(zr[0], zr[1], 5).forEach(function (v) {
        var p = p3(-1, -1, nrm(v, zr[0], zr[1]));
        text(s, p.x - 7, p.y + 3, fmt(v, 3), 'tick', 'end');
      });
      // endpoint axis names
      var ex = p3(1.12, 0, 0), ey = p3(0, 1.18, 0), ez = p3(0, 0, 1.14);
      text(s, ex.x, ex.y + 3, 'rule SNR', 'tick', 'start').setAttribute('style', 'fill:' + COLORS.blue);
      text(s, ey.x, ey.y + 3, 'ΔSNR', 'tick', 'middle').setAttribute('style', 'fill:' + COLORS.violet);
      text(s, ez.x, ez.y, 'ΔEW-LSD', 'tick', 'start').setAttribute('style', 'fill:' + COLORS.teal);
      // points
      var rows = T.methods[state.method].rows;
      var pts = rows.map(function (r) {
        var pr = p3(nrm(r.base_snr, xr[0], xr[1]), nrm(r.d_snr, yr[0], yr[1]), nrm(r.d_lsd, zr[0], zr[1]));
        return { r: r, p: pr };
      });
      pts.sort(function (a, b) { return b.p.d - a.p.d; });
      pts.forEach(function (item) {
        var r = item.r;
        var color = (r.d_snr > 0 && r.d_lsd < 0) ? COLORS.teal
          : (r.d_snr > 0) ? COLORS.blue
          : (r.d_lsd < 0) ? COLORS.amber : COLORS.red;
        var c = add(s, 'circle', { cx: item.p.x, cy: item.p.y, r: 5.3, fill: color, stroke: '#0b1220', 'stroke-width': 1.3, 'fill-opacity': 0.94 });
        tip(c, r.id + ' · ' + r.group + ' — rule SNR ' + fmt(r.base_snr) + ' dB, ΔSNR ' + signed(r.d_snr) + ' dB, ΔEW-LSD ' + signed(r.d_lsd, 4) + ' dB');
      });
      text(s, W / 2, H - 27, 'Drag to rotate · dots are 30 U_direct test tracks · planes mark zero change vs the frozen rule', 'tick', 'middle');
      text(s, W / 2, H - 11, 'X (blue axis): frozen-rule SNR · Y (violet): ΔSNR vs rule (higher better) · Z (teal): ΔEW-LSD vs rule (lower better)', 'tick', 'middle');
    }
    function updateSummary() {
      var sm = T.methods[state.method].summary;
      summary.textContent = 'Mean ΔSNR ' + signed(sm.mean_d_snr) + ' dB [' + signed(sm.snr_ci[0]) + ', ' + signed(sm.snr_ci[1]) + '] · mean ΔEW-LSD ' + signed(sm.mean_d_lsd, 3) + ' dB [' + signed(sm.lsd_ci[0], 3) + ', ' + signed(sm.lsd_ci[1], 3) + '] · both wins ' + sm.both_wins + '/' + sm.n;
    }
    var drag = null;
    s.addEventListener('pointerdown', function (ev) {
      drag = { x: ev.clientX, y: ev.clientY };
      if (s.setPointerCapture) { try { s.setPointerCapture(ev.pointerId); } catch (e) {} }
      ev.preventDefault();
    });
    s.addEventListener('pointermove', function (ev) {
      if (!drag) { return; }
      state.yaw += (ev.clientX - drag.x) * 0.01;
      state.pitch = Math.max(-0.15, Math.min(1.25, state.pitch + (ev.clientY - drag.y) * 0.008));
      drag.x = ev.clientX; drag.y = ev.clientY;
      draw();
    });
    function endDrag() { drag = null; }
    s.addEventListener('pointerup', endDrag);
    s.addEventListener('pointercancel', endDrag);
    s.addEventListener('dblclick', function () { state.yaw = -0.65; state.pitch = 0.38; draw(); });
    draw();
    updateSummary();
  }

  function tvlocalSurface(container, data) {
    var Sd = data.validation_surface;
    var mkeys = Object.keys(Sd.methods);
    var metricKeys = Object.keys(Sd.metric_labels || { snr: 'snr', lsd: 'lsd' });
    var state = { method: Sd.default_method || mkeys[0], metric: Sd.default_metric || 'snr', yaw: -0.78, pitch: 0.56 };
    var wrap = document.createElement('div'); wrap.className = 'chart-3d';
    var summary = document.createElement('span'); summary.className = 'chart-3d-summary';
    var controls = makeControls([{
      key: 'method', label: 'Method', value: state.method,
      options: mkeys.map(function (k) { return { value: k, text: (Sd.labels && Sd.labels[k]) || k }; })
    }, {
      key: 'metric', label: 'Metric', value: state.metric,
      options: metricKeys.map(function (k) { return { value: k, text: (Sd.metric_labels && Sd.metric_labels[k]) || k }; })
    }], function (key, value) { state[key] = value; draw(); updateSummary(); });
    controls.appendChild(summary);
    wrap.appendChild(controls);
    var svgHost = document.createElement('div'); wrap.appendChild(svgHost);
    container.appendChild(wrap);
    var W = 760, H = 584, cx = W / 2, cy = H / 2 - 6, S = 122;
    var s = svg(W, H, 'Rotatable 3D surface of local reference-informed metric improvement over 20 seconds of a validation clip and 32 log frequency bands, for one method versus the frozen rule.');
    svgHost.appendChild(s);
    var nb = 20, nf = 32;
    function nrm(v, lo, hi) { return (v - lo) / (hi - lo) * 2 - 1; }
    function project(nx, ny, nz) {
      var cyw = Math.cos(state.yaw), syw = Math.sin(state.yaw);
      var cp = Math.cos(state.pitch), sp = Math.sin(state.pitch);
      var x1 = nx * cyw - ny * syw;
      var y1 = nx * syw + ny * cyw;
      return { x: cx + x1 * S, y: cy - (y1 * sp + nz * cp) * S, d: y1 * cp - nz * sp };
    }
    function p3(x, y, z) { return project(x, y, z); }
    function zExtent(metric) {
      var vals = [];
      mkeys.forEach(function (k) {
        var g = Sd.methods[k][metric + '_grid'];
        g.forEach(function (row) { row.forEach(function (v) { vals.push(v); }); });
      });
      return extentVals(vals, true);
    }
    function colorFor(v, lo, hi) {
      function lerp(a, b, t) { return Math.round(a + (b - a) * t); }
      if (v >= 0) {
        var t = hi > 0 ? Math.min(1, v / hi) : 0;
        return 'rgb(' + lerp(22, 52, t) + ',' + lerp(40, 211, t) + ',' + lerp(58, 153, t) + ')';
      }
      var u = lo < 0 ? Math.min(1, v / lo) : 0;
      return 'rgb(' + lerp(22, 96, u) + ',' + lerp(40, 165, u) + ',' + lerp(58, 250, u) + ')';
    }
    function fmtHz(v) {
      return v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 0 : 1) + ' kHz' : Math.round(v) + ' Hz';
    }
    function bandLabel(b) {
      var c = Sd.band_centers_hz[Math.max(0, Math.min(nf - 1, b))];
      return fmtHz(c);
    }
    function linspace(lo, hi, n) {
      var a = []; for (var i = 0; i < n; i++) { a.push(lo + (hi - lo) * i / (n - 1)); } return a;
    }
    var dragging = false;
    var rafPending = false;
    function scheduleDraw() {
      if (rafPending) { return; }
      rafPending = true;
      var fn = function () { rafPending = false; draw(); };
      if (window.requestAnimationFrame) { window.requestAnimationFrame(fn); } else { fn(); }
    }
    function draw() {
      clearNode(s);
      var grid = Sd.methods[state.method][state.metric + '_grid'];
      var zr = zExtent(state.metric);
      // base box
      var corners = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]];
      [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]].forEach(function (e) {
        var pa = p3(corners[e[0]][0], corners[e[0]][1], corners[e[0]][2]);
        var pb = p3(corners[e[1]][0], corners[e[1]][1], corners[e[1]][2]);
        add(s, 'line', { x1: pa.x, y1: pa.y, x2: pb.x, y2: pb.y, 'class': 'grid' });
      });
      // zero plane if inside range
      if (zr[0] < 0 && zr[1] > 0) {
        var z0 = nrm(0, zr[0], zr[1]);
        var q = [[-1, -1, z0], [1, -1, z0], [1, 1, z0], [-1, 1, z0]].map(function (p, i) {
          var pr = p3(p[0], p[1], p[2]);
          return (i ? 'L ' : 'M ') + pr.x + ' ' + pr.y;
        }).join(' ') + ' Z';
        add(s, 'path', { d: q, fill: '#dce7f3', 'fill-opacity': 0.06, stroke: 'none' });
      }
      // tick labels
      linspace(0, 20, 5).forEach(function (sec) {
        var p = p3(nrm(sec, 0, 20), -1, -1);
        text(s, p.x, p.y + 14, sec + ' s', 'tick', 'middle');
      });
      [0, 10, 20, 31].forEach(function (b) {
        var ny = -1 + 2 * (b + 0.5) / nf;
        var p = p3(-1, ny, -1);
        text(s, p.x - 5, p.y + 8, bandLabel(b), 'tick', 'end');
      });
      linspace(zr[0], zr[1], 5).forEach(function (v) {
        var p = p3(-1, -1, nrm(v, zr[0], zr[1]));
        text(s, p.x - 7, p.y + 3, signed(v, 1), 'tick', 'end');
      });
      // surface cells, painter-sorted
      var cells = [];
      for (var t = 0; t < nb; t++) {
        for (var b = 0; b < nf; b++) {
          var v = grid[t][b];
          var x0 = -1 + 2 * t / nb, x1 = -1 + 2 * (t + 1) / nb;
          var y0 = -1 + 2 * b / nf, y1 = -1 + 2 * (b + 1) / nf;
          var nz = nrm(v, zr[0], zr[1]);
          var prs = [p3(x0, y0, nz), p3(x1, y0, nz), p3(x1, y1, nz), p3(x0, y1, nz)];
          var d = (prs[0].d + prs[1].d + prs[2].d + prs[3].d) / 4;
          cells.push({ t: t, b: b, v: v, prs: prs, d: d });
        }
      }
      cells.sort(function (a, b) { return b.d - a.d; });
      cells.forEach(function (c) {
        var dstr = c.prs.map(function (p, i) { return (i ? 'L ' : 'M ') + p.x + ' ' + p.y; }).join(' ') + ' Z';
        var node = add(s, 'path', { d: dstr, fill: colorFor(c.v, zr[0], zr[1]), stroke: '#0b1220', 'stroke-width': 0.35, 'fill-opacity': 0.95 });
        if (!dragging) {
          tip(node, c.t + '–' + (c.t + 1) + ' s, ' + bandLabel(c.b) + ': ' + signed(c.v, 2) + ' dB');
        }
      });
      text(s, W / 2, H - 27, 'Drag to rotate · validation clips only (not the locked test) · reference-informed local diagnostic', 'tick', 'middle');
      text(s, W / 2, H - 11, 'X: time in clip (s) · Y: frequency band (log) · Z (and color): local improvement vs frozen rule (dB)', 'tick', 'middle');
    }
    function updateSummary() {
      var grid = Sd.methods[state.method][state.metric + '_grid'];
      var sum = 0, n = 0;
      grid.forEach(function (row) { row.forEach(function (v) { sum += v; n += 1; }); });
      summary.textContent = (Sd.labels && Sd.labels[state.method] ? Sd.labels[state.method] + ' · ' : '') + 'mean local improvement ' + signed(sum / n, 2) + ' dB (25 validation clips)'; 
    }
    s.addEventListener('pointerdown', function (ev) {
      dragging = true;
      s._drag = { x: ev.clientX, y: ev.clientY };
      if (s.setPointerCapture) { try { s.setPointerCapture(ev.pointerId); } catch (e) {} }
      ev.preventDefault();
    });
    s.addEventListener('pointermove', function (ev) {
      if (!dragging || !s._drag) { return; }
      state.yaw += (ev.clientX - s._drag.x) * 0.01;
      state.pitch = Math.max(-0.15, Math.min(1.25, state.pitch + (ev.clientY - s._drag.y) * 0.008));
      s._drag.x = ev.clientX; s._drag.y = ev.clientY;
      scheduleDraw();
    });
    function endDrag() {
      if (!dragging) { return; }
      dragging = false; s._drag = null; draw();
    }
    s.addEventListener('pointerup', endDrag);
    s.addEventListener('pointercancel', endDrag);
    s.addEventListener('dblclick', function () { state.yaw = -0.78; state.pitch = 0.56; draw(); });
    draw();
    updateSummary();
  }

  var RENDERERS = {
    progression: progression, sweep: sweep, 'song-deltas': songDeltas, heatmap: heatmap,
    'codec-bars': codecBars, uncodec: uncodec,
    'tvlocal-scatter': tvlocalScatter, 'tvlocal-surface': tvlocalSurface
  };

  function renderAll() {
    var nodes = Array.prototype.slice.call(document.querySelectorAll('[data-chart]'));
    nodes.forEach(function (node) {
      var kind = node.getAttribute('data-chart');
      var src = node.getAttribute('data-src');
      var fn = RENDERERS[kind];
      if (!fn || !src) { return; }
      var fallback = node.innerHTML;
      node.setAttribute('aria-busy', 'true');
      loadJSON(src).then(function (data) {
        try {
          node.innerHTML = '';
          fn(node, data);
          node.removeAttribute('aria-busy');
          // If the chart is wider than its box (small screens), tell touch users it scrolls.
          var next = node.nextElementSibling;
          var scrolls = node.scrollWidth > node.clientWidth + 8;
          if (scrolls && !(next && next.classList.contains('chart-scroll-hint'))) {
            var hint = document.createElement('p');
            hint.className = 'chart-scroll-hint';
            hint.textContent = 'Swipe sideways to see the whole chart.';
            node.insertAdjacentElement('afterend', hint);
          }
        } catch (err) {
          node.innerHTML = fallback;
          node.removeAttribute('aria-busy');
          if (window.console) { console.error('Chart failed:', kind, err); }
        }
      }).catch(function () {
        node.removeAttribute('aria-busy');
        node.innerHTML = '<p class="chart-fallback">Chart could not load. The table below has the same numbers.</p>';
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', renderAll);
  } else {
    renderAll();
  }
})();
