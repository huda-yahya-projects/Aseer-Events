const $$ = s => document.querySelectorAll(s);
const root = document.documentElement;

document.getElementById('theme').onclick = () => {
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  try { localStorage.theme = root.dataset.theme; } catch (e) {}
};

// Cursor glow
$$('.card').forEach(c => c.addEventListener('pointermove', e => {
  const r = c.getBoundingClientRect();
  c.style.setProperty('--x', `${e.clientX - r.left}px`);
  c.style.setProperty('--y', `${e.clientY - r.top}px`);
}));

// Scroll entrance
if ('IntersectionObserver' in window && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const io = new IntersectionObserver(list => list.forEach(x => {
    if (x.isIntersecting) { x.target.classList.remove('wait'); io.unobserve(x.target); }
  }));
  $$('.card').forEach(c => { c.classList.add('wait'); io.observe(c); });
}

// Live search + city filter
const q = document.getElementById('q');
let city = '';
function filter() {
  let shown = 0;
  $$('.event').forEach(el => {
    const ok = (!city || el.dataset.city === city) &&
      el.dataset.text.toLowerCase().includes(q.value.trim().toLowerCase());
    el.hidden = !ok;
    shown += ok;
  });
  document.getElementById('empty').hidden = shown > 0;
}
if (q) {
  q.oninput = filter;
  $$('[data-city].chip').forEach(b => b.onclick = () => {
    city = b.dataset.city;
    $$('[data-city].chip').forEach(x => x.classList.toggle('on', x === b));
    filter();
  });
}

// Countdown: shown only for events that have a "start" date
function tick() {
  $$('.count').forEach(el => {
    const s = Math.floor((new Date(el.dataset.start) - Date.now()) / 1000);
    el.textContent = !(s > 0) ? 'بدأت الفعالية أو انتهت'
      : `باقي ${Math.floor(s / 86400)} يوم و ${Math.floor(s / 3600) % 24} ساعة و ${Math.floor(s / 60) % 60} دقيقة و ${s % 60} ثانية`;
  });
}
tick();
setInterval(tick, 1000);

// Background video: loads only when it will play
const video = document.querySelector('video.bg-video');
if (video) {
  const btn = document.querySelector('.video-toggle');
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches || navigator.connection?.saveData;
  let wanted = !calm;
  const sync = () => {
    if (wanted && !document.hidden) {
      if (!video.src) video.src = video.dataset.src;
      video.muted = true;
      video.play().catch(() => {});
    } else video.pause();
  };
  const label = () => { btn.textContent = video.paused ? 'تشغيل الفيديو' : 'إيقاف الفيديو'; };
  video.onplay = video.onpause = label;
  btn.onclick = () => { wanted = video.paused; sync(); };
  document.addEventListener('visibilitychange', sync);
  sync();
}
