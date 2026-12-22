// Folio × Assembly. All artwork uses a 640 × 200 coordinate system.
(() => {
  const root = document.querySelector(".hero-motion");
  const canvas = root.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx?.roundRect) return;
  const button = root.querySelector("button");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let paused = reduced.matches,
    visible = false,
    elapsed = paused ? 3500 : 0,
    previous = null,
    frame;
  let palette;
  function updateColors() {
    const style = getComputedStyle(root);
    const color = (name) => style.getPropertyValue(name).trim();
    palette = { ink: color("--primary"), accent: color("--accent"), paper: color("--panel") };
    draw();
  }
  function draw() {
    ctx.setTransform(2, 0, 0, 2, 0, 0);
    ctx.clearRect(0, 0, 640, 200);
    paint(ctx, elapsed / 1000, palette);
  }
  function tick(now) {
    if (previous !== null) elapsed = (elapsed + now - previous) % 12000;
    previous = now;
    draw();
    frame = requestAnimationFrame(tick);
  }
  function sync() {
    cancelAnimationFrame(frame);
    previous = null;
    if (visible && !paused && !document.hidden) frame = requestAnimationFrame(tick);
    button.setAttribute("aria-label", paused ? "Play animation" : "Pause animation");
    button
      .querySelector("path")
      .setAttribute("d", paused ? "M4 2l10 6-10 6z" : "M3 2h3v12H3zm7 0h3v12h-3z");
  }
  button.addEventListener("click", () => {
    paused = !paused;
    sync();
  });
  reduced.addEventListener("change", () => {
    paused = reduced.matches;
    sync();
  });
  document.addEventListener("visibilitychange", sync);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", updateColors);
  new MutationObserver(updateColors).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  button.hidden = false;
  updateColors();
  sync();
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }).observe(canvas);
  function paint(c, t, { ink, accent, paper }) {
    const pi = Math.PI,
      tau = 2 * pi,
      phase = (t * tau) / 12;
    const sat = (x) => Math.max(0, Math.min(x, 1)),
      mix = (x, y, k) => x + (y - x) * k;
    const ease = (a, b, x) => {
      const u = sat((x - a) / (b - a));
      return u * u * (3 - 2 * u);
    };
    const cross = (a, b, d, e, x) => ease(a, b, x) * (1 - ease(d, e, x));
    const pt = (a, b, k) => a.map((v, i) => mix(v, b[i], k));
    function dot([x, y], r, col, a = 1) {
      c.globalAlpha = a;
      c.fillStyle = col;
      c.beginPath();
      c.arc(x, y, r, 0, tau);
      c.fill();
    }
    function ring([x, y], r, col, a = 1, w = 1.6) {
      c.globalAlpha = a;
      c.strokeStyle = col;
      c.lineWidth = w;
      c.beginPath();
      c.arc(x, y, r, 0, tau);
      c.stroke();
    }
    function box(x, y, w, h, r, col, a = 1, stroke = 0) {
      c.globalAlpha = a;
      c.beginPath();
      c.roundRect(x - w / 2, y - h / 2, w, h, r);
      if (stroke) {
        c.lineWidth = stroke;
        c.strokeStyle = col;
        c.stroke();
      } else {
        c.fillStyle = col;
        c.fill();
      }
    }
    function line(a, b, col, w, alpha) {
      c.globalAlpha = alpha;
      c.lineWidth = w;
      c.strokeStyle = col;
      c.beginPath();
      c.moveTo(...a);
      c.lineTo(...b);
      c.stroke();
    }
    c.lineCap = "round";
    const spark = (pos, k) => {
      dot(pos, 13, accent, 0.13 * k);
      dot(pos, 6, accent, k);
      dot(pos, 2.4, paper, k);
    };
    function arc(a, b, h, k, col, width, alpha) {
      const f = (v) => [mix(a[0], b[0], v), mix(a[1], b[1], v) - 4 * h * v * (1 - v)];
      c.beginPath();
      c.moveTo(...a);
      for (let j = 1; j <= 48; j++) c.lineTo(...f((j * k) / 48));
      c.globalAlpha = alpha;
      c.lineWidth = width;
      c.strokeStyle = col;
      c.stroke();
      return f(k);
    }

    // One permanent index per spine, from left to right, including the return trip.
    const logo = [
      [-19, -10],
      [-18, 10],
      [-6, -19],
      [-6, 19],
      [-5, 0],
      [5, 0],
      [6, 19],
      [6, -19],
      [18, 10],
      [19, -10],
    ];
    const links = [
      [0, 2],
      [0, 1],
      [1, 3],
      [2, 4],
      [4, 3],
      [0, 4],
      [4, 5],
      [5, 7],
      [5, 6],
      [9, 5],
      [7, 9],
      [9, 8],
      [6, 8],
    ];
    const shape = (i) =>
      logo[i].map((v, j) => (j ? 100 : 320) + v * (3.25 + 0.045 * Math.sin(2 * phase)));
    const tone = (i) => (i < 5 ? ink : accent);
    const pulse = (p, start, col) => {
      const k = (t - start) / 1.25;
      if (k > 0 && k < 1) ring(p, 10 + 19 * k, col, 0.57 * (1 - k) ** 2, 2);
    };
    const nodes = [];
    const finish = 7.95;
    function network() {
      links.forEach(([i, j]) => {
        const a = nodes[i],
          b = nodes[j],
          f = Math.min(a.f, b.f);
        const z = ease(0.31, 0.98, f);

        const length = ease(0.04, 0.94, z);
        line(a.p, pt(a.p, b.p, length), tone(i), 1.5 + 6.6 * z, z);
      });
      nodes.forEach(({ p }, i) => {
        const at = finish + 0.22 + (65 + logo[i][0] * 3.25) / 123 + Math.abs(logo[i][1]) * 0.009;
        if (t > finish) pulse(p, at, tone(i));
      });
    }

    // Open two pages and pass a signal between them before the spines lift.
    const src = 2,
      dst = 7;
    const open = logo.map((_, i) =>
      i === src
        ? cross(0.64, 1.51, 3.98, 4.96, t)
        : i === dst
          ? cross(2.42, 3.19, 4.53, 5.43, t)
          : 0,
    );
    const widths = open.map((v) => mix(13, 86, v));
    let x = 320 - (widths.reduce((a, b) => a + b) + 9 * 17) / 2;
    const fade = 1 - cross(5.15, 6.65, 10.65, 12, t);
    for (let i = 0; i < 10; i++) {
      const w = widths[i],
        h = mix([53, 66, 74, 61, 83, 83, 61, 74, 66, 53][i], 88, open[i]);
      const p = [x + w / 2, 172 - h / 2 - 5 * open[i]];
      x += w + 17;
      const d = Math.abs(i - 4.5) * 0.16;
      const f = cross(5.05 + d, 7.12 + d, 9.87 + d * 0.65, 11.3 + d * 0.8, t);
      const end = pt(p, shape(i), f);
      end[1] -= Math.sin(pi * f) * (i % 2 ? 28 : 52);
      nodes.push({ p: end, f, w, h, top: [p[0], p[1] - h / 2 - 5] });
    }
    line([80, 178], [560, 178], ink, 1.3, fade * 0.16);
    const l = [36, 98],
      r = [604, 98];
    ring(l, 13, ink, fade, 2);
    dot(l, 5, ink, fade);
    box(...r, 25, 25, 6, accent, fade, 2);
    box(...r, 9, 9, 2, accent, fade);
    const a = nodes[src].top,
      b = nodes[dst].top;
    for (let [i, j] of [
      [1, 5],
      [3, 8],
      [4, 6],
    ]) {
      c.setLineDash([3, 5]);
      arc(nodes[i].top, nodes[j].top, 38, 1, ink, 1.2, 0.17 * fade);
      c.setLineDash([]);
    }
    function pass(from, to, h, start, end, until) {
      const k = ease(start, end, t),
        v = cross(start, start + 0.18, until, until + 0.5, t) * fade;
      if (!v) return;
      const point = arc(from, to, h, k, accent, 2.4, v);
      spark(point, v * (1 - ease(end, end + 0.28, t)));
      if (k === 1) {
        const g = ease(end, end + 0.75, t);
        ring(to, 7 + 16 * g, accent, 0.65 * (1 - g) * v);
      }
    }
    pass(l, a, 29, 0.02, 1.12, 1.3);
    pass(a, b, 47, 1.63, 2.92, 4.04);
    pass(b, r, 32, 3.54, 4.78, 4.96);
    network();
    nodes.forEach(({ p: [x, y], f, w, h }, i) => {
      const o = open[i],
        d = ease(0, 0.63, f),
        q = ease(0.1, 0.65, o);
      const width = mix(w, 23, d),
        height = mix(h, 23, d),
        rad = mix(4 + o * 4, 11.5, d);
      const col = tone(i);
      box(x, y, width, height, rad, paper);
      box(x, y, width, height, rad, col, 0.035 * q + d);
      box(x, y, width, height, rad, col, 0.7 + 0.3 * q, 2.3);
      box(x, y - height / 2 + 10, 5, 7, 2, col, (1 - d) * (1 - q) * 0.55);
      if (q > 0) {
        const left = x - width / 2 + 10;
        box(left + width * 0.15, y - 29, width * 0.3, 5, 2, col, q);
        dot([x + width / 2 - 13, y - 29], 2.65, col, q);
        line([left, y - 18], [x + width / 2 - 10, y - 18], col, 1, 0.19 * q);
        const when = i === src ? 1 : 2.68;
        for (let j = 0; j < 3; j++) {
          const progress = ease(when + 0.17 * j, when + 0.17 * j + 0.37, t);
          const length = (width - 22) * [0.96, 0.72, 0.84][j] * progress;
          if (length > 0)
            box(
              left + length / 2,
              y - 6 + j * 14,
              length,
              4.4,
              2.2,
              col,
              q * (j === 1 ? 0.96 : 0.63),
            );
        }
      }
    });
  }
})();
