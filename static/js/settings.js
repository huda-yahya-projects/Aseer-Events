(() => {
  const form = document.getElementById('site-settings');
  const {kind, background} = form.elements;
  const box = document.getElementById('hero-preview');
  const image = box.querySelector('img');
  const video = box.querySelector('video');
  const play = document.getElementById('preview-play');
  const note = document.getElementById('file-note');
  let temporary;

  for (const node of box.querySelectorAll('[data-field]')) {
    const input = form.elements.namedItem(node.dataset.field);
    input.addEventListener('input', () => { node.textContent = input.value; });
  }

  function refresh() {
    video.pause();
    if (temporary) URL.revokeObjectURL(temporary);
    temporary = null;
    const movie = kind.value === 'video';
    const file = background.files[0];
    background.accept = movie ? '.mp4' : '.jpg,.jpeg,.webp,.png';
    background.required = !movie && !image.dataset.saved;
    let message = '';
    if (file) {
      const allowed = movie ? /\.mp4$/i : /\.(jpe?g|png|webp)$/i;
      if (!allowed.test(file.name)) message = 'اختر ملفًا يطابق نوع الخلفية.';
      else if (!file.size || file.size > 4000000) message = 'اختر ملفًا غير فارغ لا يتجاوز ٤ ميغابايت.';
      else temporary = URL.createObjectURL(file);
    }
    background.setCustomValidity(message);
    note.textContent = message || (background.required && !file ? 'اختر صورة للمعاينة والحفظ.' : '');
    video.hidden = play.hidden = !movie;
    image.hidden = movie || !(temporary || image.dataset.saved);
    if (movie) {
      video.preload = temporary ? 'auto' : 'none';
      if (temporary) video.removeAttribute('poster');
      else video.poster = video.dataset.cover;
      video.src = temporary || video.dataset.saved;
    } else if (!image.hidden) image.src = temporary || image.dataset.saved;
  }

  kind.onchange = () => { background.value = ''; refresh(); };
  background.onchange = refresh;
  video.onloadedmetadata = () => {
    if (temporary && kind.value === 'video' && video.duration > 30) {
      note.textContent = 'اختر مقطعًا لا يتجاوز ٣٠ ثانية.';
      background.setCustomValidity(note.textContent);
    }
  };
  play.onclick = () => {
    if (video.paused) video.play().catch(() => { note.textContent = 'تعذّر تشغيل المعاينة.'; });
    else video.pause();
  };
  video.onplay = () => { play.textContent = 'إيقاف الفيديو'; };
  video.onpause = () => { play.textContent = 'تشغيل الفيديو'; };
  form.onsubmit = () => { form.querySelector('[type=submit]').disabled = true; };
  refresh();
})();
