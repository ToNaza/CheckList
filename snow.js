// ============================================================
// СНІГ: два шари на canvas.
//   • задній шар (80% сніжинок) падає ЗА вікнами й плашками: canvas лежить під усім вмістом сторінки;
//   • передній шар (20%) падає ПОВЕРХ усього, але не перехоплює дотики (pointer-events: none).
// Усе налаштовується тут, нижче.
// ============================================================
(() => {
  const SNOW = {
    enabled: true,
    backShare: 0.8,        // частка сніжинок на задньому шарі (решта — на передньому)
    minTotal: 50,          // скільки сніжинок мінімум (на малих екранах)
    maxTotal: 140,         // і максимум (на великих)
    areaPerFlake: 9000,    // px² екрана на одну сніжинку: чим більше число, тим менше снігу
    back:  { r: [0.8, 1.9], speed: [18, 40], alpha: [0.25, 0.55] },   // дрібні, повільні, тьмяні
    front: { r: [2.2, 4.2], speed: [55, 110], alpha: [0.55, 0.9]  }   // великі, швидкі, яскраві
  };

  if (!SNOW.enabled) return;
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  const rnd = (a, b) => a + Math.random() * (b - a);

  function makeLayer(zIndex) {
    const canvas = document.createElement('canvas');
    canvas.className = 'snow-canvas';
    canvas.setAttribute('aria-hidden', 'true');
    canvas.style.zIndex = String(zIndex);
    return { canvas, ctx: canvas.getContext('2d'), flakes: [] };
  }

  // Задній шар: z-index -1 — над фоном сторінки, але під header / main / footer / вікнами
  const back = makeLayer(-1);
  back.cfg = SNOW.back;
  // Передній шар: над усім, включно з вікнами
  const front = makeLayer(2000);
  front.cfg = SNOW.front;
  const layers = [back, front];

  let W = 0, H = 0, dpr = 1;

  function newFlake(layer, anywhere) {
    const c = layer.cfg;
    return {
      x: rnd(0, W),
      y: anywhere ? rnd(0, H) : rnd(-20, -2),
      r: rnd(c.r[0], c.r[1]),
      v: rnd(c.speed[0], c.speed[1]),        // px/с
      a: rnd(c.alpha[0], c.alpha[1]),
      sway: rnd(8, 26),                      // амплітуда погойдування
      freq: rnd(0.4, 1.2),
      phase: rnd(0, Math.PI * 2)
    };
  }

  function totalFlakes() {
    const n = Math.round((W * H) / SNOW.areaPerFlake);
    return Math.max(SNOW.minTotal, Math.min(SNOW.maxTotal, n));
  }

  function resize() {
    W = window.innerWidth;
    H = window.innerHeight;
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    layers.forEach((l) => {
      l.canvas.width = Math.round(W * dpr);
      l.canvas.height = Math.round(H * dpr);
    });
    const total = totalFlakes();
    const nBack = Math.round(total * SNOW.backShare);
    const target = [nBack, total - nBack];
    layers.forEach((l, i) => {
      while (l.flakes.length < target[i]) l.flakes.push(newFlake(l, true));
      l.flakes.length = target[i];
    });
    window.__snow = { back: back.flakes.length, front: front.flakes.length };
  }

  function draw(layer, t, dt) {
    const { ctx, flakes } = layer;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = '#fff';
    for (const f of flakes) {
      f.y += f.v * dt;
      const x = f.x + Math.sin(t * f.freq + f.phase) * f.sway;
      if (f.y - f.r > H) Object.assign(f, newFlake(layer, false));
      ctx.globalAlpha = f.a;
      ctx.beginPath();
      ctx.arc(x, f.y, f.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  let last = 0, raf = 0;
  function frame(now) {
    raf = requestAnimationFrame(frame);
    const dt = Math.min((now - last) / 1000, 0.05) || 0;   // після паузи не «стрибаємо»
    last = now;
    const t = now / 1000;
    layers.forEach((l) => draw(l, t, dt));
  }

  function start() {
    if (raf) return;
    last = performance.now();
    raf = requestAnimationFrame(frame);
  }
  function stop() {
    cancelAnimationFrame(raf);
    raf = 0;
  }

  function init() {
    document.body.prepend(back.canvas);
    document.body.appendChild(front.canvas);
    resize();
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', () => (document.hidden ? stop() : start()));
    start();
  }

  if (document.body) init();
  else document.addEventListener('DOMContentLoaded', init);
<<<<<<< HEAD
})();
=======
})();
>>>>>>> 27e153e (snow update)
