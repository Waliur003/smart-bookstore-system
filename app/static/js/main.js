/* Everything here enhances pages that already work as plain links and forms. */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const money = cents => '$' + (cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const parse = html => new DOMParser().parseFromString(html, 'text/html');
  const csrf = () => ($('input[name=_csrf]') || {}).value || '';
  const reveal = root => $$('[data-js]', root).forEach(el => { el.hidden = false; });
  reveal(document);

  /* Messages */
  const toasts = $('[data-toasts]');
  function drop(t) { t.classList.add('is-out'); setTimeout(() => t.remove(), 260); }
  function arm(t) { if (!t.classList.contains('toast--error')) setTimeout(() => drop(t), 6000); }
  function toast(text, kind) {
    const t = document.createElement('div');
    t.className = 'toast toast--' + kind;
    t.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    const s = document.createElement('span'); s.textContent = text;
    const b = document.createElement('button'); b.type = 'button'; b.dataset.dismiss = ''; b.setAttribute('aria-label', 'Dismiss'); b.textContent = '×';
    t.append(s, b); toasts.append(t); arm(t);
  }
  $$('[data-toast]').forEach(arm);
  document.addEventListener('click', e => { const b = e.target.closest('[data-dismiss]'); if (b) drop(b.closest('.toast')); });

  /* Requests: the server answers with a whole page, and we take the parts we need. */
  async function send(url, data) {
    const r = await fetch(url, { method: 'POST', body: new URLSearchParams(data), credentials: 'same-origin' });
    if (r.status === 400) throw new Error('Your session expired. Refresh the page and try again.');
    if (r.status === 404) throw new Error('That book is no longer available to order.');
    if (!r.ok) throw new Error('That did not work. Refresh the page and try again.');
    return parse(await r.text());
  }
  const flashes = doc => $$('[data-toast]', doc).map(t => ({ bad: t.classList.contains('toast--error'), text: t.textContent.trim() }));

  /* Cart */
  const drawer = $('#cart-drawer'), drawerBody = $('[data-drawer-body]');
  async function cartDoc(doc) {
    if (doc && $('#cart-root', doc)) return doc;
    return parse(await (await fetch('/cart', { credentials: 'same-origin' })).text());
  }
  function paintCart(doc) {
    const from = $('[data-cart-count]', doc), to = $('[data-cart-count]');
    if (from && to) {
      if (from.textContent !== to.textContent) { to.classList.remove('is-bump'); void to.offsetWidth; to.classList.add('is-bump'); }
      to.textContent = from.textContent; to.hidden = from.hidden;
    }
    const lines = $('[data-cart-lines]', doc);
    if (lines && drawerBody) { drawerBody.replaceChildren(document.importNode(lines, true)); reveal(drawerBody); }
    const page = $('#cart-root'), fresh = $('#cart-root', doc);
    if (page && fresh) { page.replaceWith(document.importNode(fresh, true)); reveal($('#cart-root')); }
  }
  async function openCart() {
    paintCart(await cartDoc());
    if (drawer && !drawer.open) drawer.showModal();
  }
  const opener = $('[data-cart-open]');
  if (opener && !$('#cart-root')) opener.addEventListener('click', e => {
    if (e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault(); openCart().catch(() => { location.href = opener.href; });
  });
  document.addEventListener('submit', async e => {
    const f = e.target.closest('form[data-add], form[data-remove]'); if (!f) return;
    e.preventDefault();
    const btn = $('button:not([type=button])', f), adding = f.hasAttribute('data-add');
    if (btn) btn.disabled = true;
    try {
      const doc = await send(f.action, Object.fromEntries(new FormData(f)));
      const bad = flashes(doc).find(x => x.bad);
      if (bad) toast(bad.text, 'error');
      paintCart(await cartDoc(doc));
      if (adding && !bad) {
        const was = btn.textContent; btn.textContent = 'Added'; btn.classList.add('is-done');
        setTimeout(() => { btn.textContent = was; btn.classList.remove('is-done'); }, 1600);
        if (drawer && !$('#cart-root') && !drawer.open) drawer.showModal();
      }
    } catch (err) { toast(err.message, 'error'); }
    if (btn) btn.disabled = false;
  });
  document.addEventListener('click', async e => {
    const b = e.target.closest('[data-cart-by]'); if (!b) return;
    const box = b.closest('[data-cart-step]'), qty = +box.dataset.qty, by = +b.dataset.cartBy, area = b.closest('[data-cart-lines]');
    area.classList.add('is-busy');
    try {
      let doc;
      if (by > 0) doc = await send(box.dataset.addUrl, { _csrf: csrf(), quantity: 1 });
      else { await send(box.dataset.removeUrl, { _csrf: csrf() }); doc = await send(box.dataset.addUrl, { _csrf: csrf(), quantity: qty - 1 }); }
      const bad = flashes(doc).find(x => x.bad); if (bad) toast(bad.text, 'error');
      paintCart(await cartDoc(doc));
    } catch (err) { toast(err.message, 'error'); paintCart(await cartDoc()); }
  });

  /* Dialogs */
  document.addEventListener('click', e => {
    const open = e.target.closest('[data-open]'); if (open) document.getElementById(open.dataset.open).showModal();
    if (e.target.closest('[data-close]')) e.target.closest('dialog').close();
    if (e.target.tagName === 'DIALOG') {
      const r = e.target.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) e.target.close();
    }
    const menu = $('.menu[open]'); if (menu && !menu.contains(e.target)) menu.open = false;
  });
  document.addEventListener('keydown', e => { const m = $('.menu[open]'); if (e.key === 'Escape' && m) { m.open = false; $('summary', m).focus(); } });

  /* Quantity */
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-step-by]'); if (!b) return;
    const i = $('input', b.parentElement), n = (parseInt(i.value, 10) || 1) + +b.dataset.stepBy;
    i.value = Math.min(+i.max, Math.max(1, n));
  });

  /* Search suggestions */
  const find = $('[data-find]'), list = $('[data-suggest]'), input = find && $('.find__input', find);
  const covers = JSON.parse($('#cover-map').textContent || '{}');
  if (find) {
    let timer, at = -1, seq = 0;
    input.setAttribute('role', 'combobox'); input.setAttribute('aria-controls', 'suggest'); input.setAttribute('aria-expanded', 'false'); input.setAttribute('aria-autocomplete', 'list');
    const close = () => { list.hidden = true; at = -1; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
    const marked = (text, q) => {
      const out = document.createDocumentFragment(), i = text.toLowerCase().indexOf(q.toLowerCase());
      if (i < 0) { out.append(text); return out; }
      const m = document.createElement('mark'); m.textContent = text.slice(i, i + q.length);
      out.append(text.slice(0, i), m, text.slice(i + q.length)); return out;
    };
    async function suggest() {
      const q = input.value.trim(), mine = ++seq;
      if (q.length < 2) return close();
      let books;
      try { books = await (await fetch('/api/books?q=' + encodeURIComponent(q))).json(); } catch (_) { return close(); }
      if (mine !== seq) return;
      list.replaceChildren(); at = -1;
      books.slice(0, 5).forEach((b, i) => {
        const a = document.createElement('a'); a.href = '/book/' + encodeURIComponent(b.id); a.id = 'sg-' + i; a.setAttribute('role', 'option'); a.setAttribute('aria-selected', 'false'); a.tabIndex = -1;
        const art = document.createElement('span'); art.className = 'suggest__art'; const c = covers[b.id] || {};
        art.style.cssText = c.style || ''; if (c.art) art.style.backgroundImage = 'url(' + JSON.stringify(c.art) + ')';
        const t = document.createElement('span'), n = document.createElement('b'), by = document.createElement('small');
        n.append(marked(b.title, q)); by.append(marked(b.author, q)); t.append(n, by);
        const p = document.createElement('span'); p.textContent = money(b.price_cents);
        a.append(art, t, p); list.append(a);
      });
      if (!books.length) { const p = document.createElement('p'); p.className = 'muted'; p.textContent = 'No books match “' + q + '”.'; list.append(p); }
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
    }
    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(suggest, 160); });
    input.addEventListener('focus', () => { if (input.value.trim().length > 1) suggest(); });
    input.addEventListener('keydown', e => {
      const opts = $$('a', list);
      if (e.key === 'Escape') return close();
      if (list.hidden || !opts.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); at = (at + (e.key === 'ArrowDown' ? 1 : -1) + opts.length + (at < 0 && e.key === 'ArrowUp' ? 1 : 0)) % opts.length;
        opts.forEach((o, i) => o.setAttribute('aria-selected', String(i === at)));
        input.setAttribute('aria-activedescendant', opts[at].id); opts[at].scrollIntoView({ block: 'nearest' });
      } else if (e.key === 'Enter' && at >= 0) { e.preventDefault(); location.href = opts[at].href; }
    });
    document.addEventListener('click', e => { if (!find.contains(e.target)) close(); });
    find.addEventListener('focusout', e => { if (e.relatedTarget && !find.contains(e.relatedTarget)) close(); });
  }

  /* Front table */
  const table = $('[data-table]');
  if (table) {
    const tabs = $$('[data-tab]', table), panels = $$('[data-panel]', table);
    const pick = (i, focus) => {
      tabs.forEach((t, n) => { t.setAttribute('aria-selected', String(n === i)); t.tabIndex = n === i ? 0 : -1; });
      panels.forEach((p, n) => { p.hidden = n !== i; p.classList.toggle('is-in', n === i); });
      table.style.cssText = panels[i].dataset.tone;
      if (focus) tabs[i].focus();
    };
    tabs.forEach((t, i) => t.addEventListener('click', () => pick(i)));
    $('[role=tablist]', table).addEventListener('keydown', e => {
      const i = tabs.indexOf(document.activeElement), to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
      if (i < 0 || to === undefined) return;
      e.preventDefault(); pick((to + tabs.length) % tabs.length, true);
    });
  }

  /* Tilt a book under the pointer */
  if (!calm && matchMedia('(hover: hover)').matches) $$('[data-tilt]').forEach(el => {
    const zone = el.closest('.table__panel, .detail__stage') || el;
    zone.addEventListener('pointermove', e => {
      const r = el.getBoundingClientRect(), x = Math.max(-1, Math.min(1, (e.clientX - r.left) / r.width - .5)), y = Math.max(-1, Math.min(1, (e.clientY - r.top) / r.height - .5));
      el.classList.add('is-live'); el.style.setProperty('--rx', x * 22 + 'deg'); el.style.setProperty('--ry', y * -12 + 'deg');
    });
    zone.addEventListener('pointerleave', () => { el.classList.remove('is-live'); el.style.removeProperty('--rx'); el.style.removeProperty('--ry'); });
  });

  /* Carry the chosen cover across to the book page */
  document.addEventListener('click', e => {
    const a = e.target.closest('a[data-morph]'); if (!a) return;
    const scope = a.closest('.card, .pick, .table__panel') || a, c = $('.cover', scope);
    $$('.is-morph').forEach(x => x.classList.remove('is-morph')); if (c) c.classList.add('is-morph');
  });
  addEventListener('pageshow', e => { if (e.persisted && !$('.detail')) $$('.is-morph').forEach(x => x.classList.remove('is-morph')); });

  /* Sort and filter */
  const grid = $('[data-grid]');
  if (grid && $('[data-sort]')) {
    const cards = $$('[data-card]', grid), sort = $('[data-sort]'), price = $('[data-filter-price]'), stock = $('[data-filter-stock]'), count = $('[data-count]'), empty = $('[data-empty]');
    const apply = () => {
      const [key, dir] = sort.value.split('-');
      const sorted = cards.slice().sort((a, b) => {
        const d = key === 'title' ? a.dataset.title.localeCompare(b.dataset.title) : a.dataset[key] - b.dataset[key];
        return (dir ? -d : d) || a.dataset.title.localeCompare(b.dataset.title);
      });
      let n = 0;
      sorted.forEach(c => { const ok = (price.value === price.max || +c.dataset.price <= +price.value) && (!stock.checked || c.dataset.available); c.hidden = !ok; if (ok) n++; grid.append(c); });
      count.textContent = n + (n === 1 ? ' book' : ' books'); empty.hidden = n > 0;
    };
    const run = () => {
      if (calm || !document.startViewTransition) return apply();
      cards.forEach(c => { c.style.viewTransitionName = 'card-' + c.dataset.id; });
      const t = document.startViewTransition(apply);
      t.ready.catch(() => {}); t.finished.finally(() => cards.forEach(c => { c.style.viewTransitionName = ''; }));
    };
    const out = $('[data-price-out]');
    price.addEventListener('input', () => { out.textContent = money(+price.value); });
    price.addEventListener('change', run); sort.addEventListener('change', run); stock.addEventListener('change', run);
    if (sort.value !== 'title' || price.value !== price.max || stock.checked) { out.textContent = money(+price.value); apply(); }
  }

  /* Tabs on the staff dashboard, remembered after saving */
  const bar = $('[data-tabs]');
  if (bar) {
    const tabs = $$('[role=tab]', bar);
    const show = (t, focus) => {
      tabs.forEach(x => { const on = x === t; x.setAttribute('aria-selected', String(on)); x.tabIndex = on ? 0 : -1; document.getElementById(x.getAttribute('aria-controls')).hidden = !on; });
      try { sessionStorage.setItem('staff-tab', t.id); } catch (_) { /* storage is optional */ }
      if (focus) t.focus();
    };
    let saved = null; try { saved = sessionStorage.getItem('staff-tab'); } catch (_) { /* storage is optional */ }
    show(tabs.find(t => t.id === saved) || tabs[0]);
    tabs.forEach(t => t.addEventListener('click', () => show(t)));
    bar.addEventListener('keydown', e => { const i = tabs.indexOf(document.activeElement), to = { ArrowRight: i + 1, ArrowLeft: i - 1 }[e.key]; if (to !== undefined) { e.preventDefault(); show(tabs[(to + tabs.length) % tabs.length], true); } });
  }
  $$('form[data-dirty]').forEach(f => {
    const btn = $('button', f); btn.disabled = true;
    f.ownerDocument.querySelectorAll('input[form="' + f.id + '"]').forEach(i => i.addEventListener('input', () => { btn.disabled = false; }));
  });

  /* Picture upload with a preview (search by picture) */
  const zone = $('[data-drop]');
  if (zone) {
    const file = $('input', zone), title = $('[data-drop-title]', zone), hint = $('[data-drop-hint]', zone), img = $('[data-drop-preview]', zone);
    const firstTitle = title.textContent, firstHint = hint.textContent;
    const setup = () => {
      const method = $('[data-method]:checked');
      if (!method) { title.textContent = firstTitle; hint.textContent = firstHint; img.hidden = true; return; }
      const voice = method.value === 'voice';
      file.accept = voice ? 'audio/*' : 'image/*'; file.value = ''; img.hidden = true;
      title.textContent = voice ? 'Choose a voice clip' : 'Choose a photo of your face';
      hint.textContent = voice ? 'Use a short clip recorded just now.' : 'Use a photo taken just now, with one face in it.';
    };
    $$('[data-method]').forEach(r => r.addEventListener('change', setup)); setup();
    file.addEventListener('change', () => {
      const f = file.files[0]; if (!f) return setup();
      title.textContent = f.name; hint.textContent = 'Choose again to replace it.';
      img.hidden = !f.type.startsWith('image/'); if (!img.hidden) { img.src = URL.createObjectURL(f); img.onload = () => URL.revokeObjectURL(img.src); }
    });
    ['dragenter', 'dragover'].forEach(n => zone.addEventListener(n, () => zone.classList.add('is-over')));
    ['dragleave', 'drop'].forEach(n => zone.addEventListener(n, () => zone.classList.remove('is-over')));
  }

  /* Live face or voice capture: sign-in, sign-up and new staff accounts */
  $$('[data-capture]').forEach(box => {
    const form = box.closest('form');
    const file = $('[data-capture-file]', box), methods = $$('[data-capture-method]', box);
    const video = $('[data-capture-video]', box), shot = $('[data-capture-shot]', box), clip = $('[data-capture-clip]', box);
    const meter = $('[data-capture-meter]', box), count = $('[data-capture-count]', box), msg = $('[data-capture-msg]', box);
    const start = $('[data-capture-start]', box), take = $('[data-capture-take]', box), retake = $('[data-capture-retake]', box);
    const submits = $$('button:not([type=button])', form);
    const SECONDS = 4;
    const copy = {
      face: { device: 'camera', start: 'Turn on camera', take: 'Take photo',
        idle: 'Turn on the camera, look straight at it, and take a photo with only one face in view.',
        live: 'Center the face in good light, then take the photo.',
        done: 'Photo ready. Retake it if the face is not clear.' },
      voice: { device: 'microphone', start: 'Turn on microphone', take: 'Record ' + SECONDS + ' seconds',
        idle: 'Turn on the microphone, then speak for ' + SECONDS + ' seconds. For example: “My name is Sam and I am signing in to Smart Bookstore.”',
        live: 'When you are ready, start recording and keep speaking until the countdown ends.',
        done: 'Clip ready. Play it back, or record again.' }
    };
    let stream = null, recorder = null, timer = null, preview = null, attempt = 0;
    const kind = () => (methods.find(m => m.checked) || methods[0]).value;
    const say = text => { msg.textContent = text; };
    const ready = () => submits.forEach(b => { b.disabled = !(file.files && file.files.length); });
    const stopStream = () => { if (stream) stream.getTracks().forEach(t => t.stop()); stream = null; video.srcObject = null; };
    const forget = () => { if (preview) URL.revokeObjectURL(preview); preview = null; };
    const blocked = k => {
      if (!window.isSecureContext || !(navigator.mediaDevices && navigator.mediaDevices.getUserMedia))
        return 'Browsers only allow the camera and microphone on a secure page. Open this site at http://localhost' + (location.port ? ':' + location.port : '') + ' or over HTTPS.';
      if (k === 'voice' && !window.MediaRecorder) return 'This browser cannot record audio. Use Chrome, or choose Face.';
      try { new DataTransfer(); } catch (_) { return 'This browser cannot attach a photo or recording to the form. Use Chrome.'; }
      return '';
    };
    const failure = (err, k) => {
      const device = copy[k].device;
      switch (err && err.name) {
        case 'NotAllowedError': case 'SecurityError':
          return 'Access to your ' + device + ' was blocked. Allow it in your browser’s site settings, next to the address bar, then try again.';
        case 'NotFoundError': case 'OverconstrainedError':
          return 'No ' + device + ' was found. Connect one, then try again.';
        case 'NotReadableError': case 'AbortError':
          return 'Your ' + device + ' is in use by another app or tab. Close it, then try again.';
        default:
          return 'Your ' + device + ' could not start. Try again.';
      }
    };
    const attach = (blob, name) => {
      const files = new DataTransfer();
      files.items.add(new File([blob], name, { type: blob.type }));
      file.files = files.files;
      ready();
    };
    const finish = (el, k) => {
      [take, meter, video].forEach(x => { x.hidden = true; });
      el.hidden = false; retake.hidden = false; say(copy[k].done); retake.focus();
    };
    function halt() {
      attempt += 1; clearInterval(timer);
      if (recorder && recorder.state !== 'inactive') { recorder.onstop = null; recorder.stop(); }
      recorder = null; stopStream();
    }
    function reset(message) {
      halt(); forget(); file.value = '';
      const k = kind();
      [video, shot, clip, meter, take, retake].forEach(x => { x.hidden = true; });
      start.hidden = false; start.disabled = false; start.textContent = copy[k].start;
      if (!file.hidden) file.accept = k === 'voice' ? 'audio/*' : 'image/*';
      const problem = blocked(k);
      start.disabled = Boolean(problem);
      say(problem || message || copy[k].idle); ready();
    }
    start.addEventListener('click', async () => {
      const k = kind(), mine = ++attempt;
      start.disabled = true; say('Waiting for permission to use your ' + copy[k].device + '…');
      let media;
      try {
        media = await navigator.mediaDevices.getUserMedia(k === 'voice'
          ? { audio: { echoCancellation: true, noiseSuppression: true } }
          : { video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } } });
      } catch (err) {
        if (mine === attempt) { start.disabled = false; say(failure(err, k)); }
        return;
      }
      if (mine !== attempt) { media.getTracks().forEach(t => t.stop()); return; }  // switched or left meanwhile
      stream = media; start.hidden = true;
      take.hidden = false; take.disabled = false; take.textContent = copy[k].take;
      if (k === 'face') { video.srcObject = stream; video.hidden = false; video.play().catch(() => {}); }
      else { meter.hidden = false; count.textContent = ''; }
      say(copy[k].live); take.focus();
    });
    take.addEventListener('click', () => {
      const k = kind();
      if (!stream) return reset();
      if (k === 'face') {
        if (!video.videoWidth) return say('The camera is still starting. Try again in a moment.');
        const canvas = document.createElement('canvas');
        canvas.width = video.videoWidth; canvas.height = video.videoHeight;
        canvas.getContext('2d').drawImage(video, 0, 0);
        canvas.toBlob(blob => {
          if (!blob) return say('The photo could not be taken. Try again.');
          stopStream(); forget(); preview = URL.createObjectURL(blob); shot.src = preview;
          attach(blob, 'face.jpg'); finish(shot, 'face');
        }, 'image/jpeg', 0.9);
        return;
      }
      // Chrome records webm; Safari records mp4. The server converts either with ffmpeg.
      const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']
        .find(t => MediaRecorder.isTypeSupported(t)) || '';
      let rec;
      try { rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined); }
      catch (_) { return reset('This browser cannot record from your microphone. Use Chrome, or choose Face.'); }
      const chunks = [];
      rec.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
      rec.onstop = () => {
        clearInterval(timer); stopStream(); recorder = null; meter.classList.remove('is-live');
        if (!chunks.length) return reset('Nothing was recorded. Try again.');
        const blob = new Blob(chunks, { type: rec.mimeType || type || 'audio/webm' });
        const ext = /mp4/.test(blob.type) ? 'm4a' : /ogg/.test(blob.type) ? 'ogg' : 'webm';
        forget(); preview = URL.createObjectURL(blob); clip.src = preview;
        attach(blob, 'voice.' + ext); finish(clip, 'voice');
      };
      recorder = rec;
      let left = SECONDS;
      take.disabled = true; take.textContent = 'Recording…'; count.textContent = left;
      meter.classList.add('is-live'); say('Recording. Keep speaking until the countdown ends.');
      rec.start();
      timer = setInterval(() => {
        left -= 1; count.textContent = Math.max(left, 0);
        if (left <= 0) { clearInterval(timer); if (rec.state === 'recording') rec.stop(); }
      }, 1000);
    });
    retake.addEventListener('click', () => { reset(); start.click(); });
    methods.forEach(m => m.addEventListener('change', () => reset()));
    file.addEventListener('change', () => {  // demo mode: a file chosen by hand replaces any capture
      halt(); forget();
      [video, shot, clip, meter, take, retake].forEach(x => { x.hidden = true; });
      start.hidden = false; start.disabled = Boolean(blocked(kind())); start.textContent = copy[kind()].start;
      say(file.files.length ? 'Using the file you chose: ' + file.files[0].name : copy[kind()].idle); ready();
    });
    form.addEventListener('submit', halt);
    window.addEventListener('pagehide', halt);
    const dialog = box.closest('dialog');
    if (dialog) dialog.addEventListener('close', () => reset());  // turn the camera or mic off when the dialog closes
    reset();
  });

  /* Assistant */
  const ask = $('[data-ask]');
  if (ask) {
    const chat = $('[data-chat]'), box = $('textarea', ask), go = $('.composer__go', ask);
    const bubble = (cls, text) => { const d = document.createElement('div'); d.className = 'msg ' + cls; if (text) { const p = document.createElement('p'); p.className = 'preserve'; p.textContent = text; d.append(p); } chat.append(d); d.scrollIntoView({ block: 'nearest' }); return d; };
    ask.addEventListener('submit', async e => {
      e.preventDefault();
      const q = box.value.trim(); if (!q || go.disabled) return;
      bubble('msg--you', q); box.value = ''; go.disabled = true;
      const wait = bubble('msg--it'); wait.classList.add('typing'); wait.setAttribute('aria-label', 'Thinking'); wait.append(...[1, 2, 3].map(() => document.createElement('i')));
      try {
        const a = $('[data-answer]', await send('/assistant', { _csrf: csrf(), question: q }));
        if (!a) throw new Error('No answer came back. Try asking again.');
        wait.replaceWith(document.importNode(a, true));
      } catch (err) { wait.remove(); bubble('msg--it msg--err', err.message); }
      go.disabled = false; box.focus(); chat.lastElementChild.scrollIntoView({ block: 'nearest' });
    });
    box.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask.requestSubmit(); } });
    $$('[data-chip]').forEach(c => c.addEventListener('click', () => { box.value = c.textContent; ask.requestSubmit(); }));
  }

  /* Voice */
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const status = $('#voice-status');
  function listen(btn) {
    const say = t => { if (status) status.textContent = t; else if (t !== 'Listening...') toast(t, 'success'); };
    if (!Recognition) return say('Speech recognition is not available in this browser. Use the search box instead.');
    const r = new Recognition(); r.lang = 'en-US'; r.interimResults = false; r.maxAlternatives = 1;
    r.onresult = e => { const q = e.results[0][0].transcript; say('Searching for: ' + q); location.href = '/?q=' + encodeURIComponent(q); };
    r.onerror = () => say('We could not hear you. Use the search box instead.');
    r.onend = () => btn.classList.remove('is-on');
    r.start(); btn.classList.add('is-on'); say('Listening...');
  }
  const big = $('#voice-start'), small = $('[data-voice]');
  if (small && Recognition) { small.hidden = false; small.addEventListener('click', () => listen(small)); }

  if (big) {
    const useLocalSpeech = big.closest('[data-local-speech]')?.dataset.localSpeech === '1';
    const form = $('#voice-command-form'), commandInput = $('#voice-command');
    let results = [], selected = null, reviewedOrder = null, busy = false;
    let lastResponse = status.textContent;

    async function speak(text) {
      if (useLocalSpeech) {
        try {
          const response = await fetch('/api/voice/speak', {
            method: 'POST', credentials: 'same-origin',
            body: new URLSearchParams({ _csrf: csrf(), text: text.slice(0, 700) })
          });
          if (!response.ok) throw new Error('Local text-to-speech unavailable.');
          const blob = await response.blob();
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audio.onended = () => URL.revokeObjectURL(url);
          await audio.play();
          return;
        } catch (err) { /* Stay offline; the written response remains available. */ return; }
      }
      if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) return;
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
    }

    function respond(text) {
      lastResponse = text;
      status.textContent = text;
      speak(text);
    }

    async function readCart() {
      const response = await fetch('/cart', { credentials: 'same-origin' });
      if (!response.ok) throw new Error('Unable to load your cart.');
      const doc = parse(await response.text());
      const root = $('#cart-root', doc);
      const items = $$('.line', root).map(line => {
        const quantity = $('[data-cart-step]', line).dataset.qty;
        return quantity + ' × ' + $('h2', line).textContent.trim();
      });
      const total = $('.sum__total dd', root)?.textContent.trim();
      const checkout = $('form[action="/checkout"]', root);
      const warning = $('.sum .warn', root)?.textContent.trim() || '';
      return {
        summary: items.length ? items.join('. ') + '. Total ' + total + '. ' + warning : 'Your cart is empty.',
        signature: JSON.stringify([items, total, warning]),
        checkout: Boolean(checkout)
      };
    }

    async function runCommand(raw) {
      if (busy) return;
      busy = true;
      const rawCommand = raw.trim();
      const command = rawCommand.toLowerCase().replace(/[.!?]+$/, '');
      const priorOrder = reviewedOrder;
      reviewedOrder = null;
      try {
        if (command.startsWith('search ')) {
          selected = null;
          results = [];
          const query = rawCommand.slice(7).trim();
          const response = await fetch('/api/books?q=' + encodeURIComponent(query));
          if (!response.ok) throw new Error('Search failed. Please try again.');
          results = (await response.json()).slice(0, 10);
          respond(results.length
            ? results.map((book, i) => (i + 1) + '. ' + book.title + ' by ' + book.author).join('. ') + '. Say book followed by its number.'
            : 'No matching books found.');
        } else if (/^book (\d+|one|two|three|four|five|six|seven|eight|nine|ten)$/.test(command)) {
          const value = command.slice(5);
          const words = ['one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'];
          const index = /^\d+$/.test(value) ? Number(value) - 1 : words.indexOf(value);
          selected = results[index] || null;
          if (!selected) return respond('That result is unavailable. Search for a book first.');
          const availability = selected.stock > 0 && selected.order_flag !== 'no-order' ? 'Available to order.' : 'Unavailable to order.';
          respond(selected.title + ' by ' + selected.author + '. ' + selected.description + '. Price ' + money(selected.price_cents) + '. ' + availability);
        } else if (command === 'add to cart') {
          if (!selected) return respond('Choose a book from the search results first.');
          const doc = await send('/cart/add/' + encodeURIComponent(selected.id), { _csrf: csrf(), quantity: '1' });
          const messages = flashes(doc);
          const error = messages.find(message => message.bad);
          if (error) return respond(error.text);
          const cartSummary = await readCart();
          respond('Added to cart. ' + cartSummary.summary);
        } else if (command === 'show cart') {
          const order = await readCart();
          if (order.checkout) reviewedOrder = order.signature;
          respond(order.summary + (order.checkout ? ' Say confirm purchase to place this simulated order, or cancel.' : ''));
        } else if (command === 'confirm purchase') {
          if (!priorOrder) return respond('Say show cart to review your order first.');
          const order = await readCart();
          if (!order.checkout || order.signature !== priorOrder) return respond('Your cart or account changed. Say show cart to review it again.');
          const doc = await send('/checkout', { _csrf: csrf() });
          const messages = flashes(doc);
          const receipt = messages.find(message => message.text.includes('Purchase completed'));
          respond(receipt ? messages.map(message => message.text).join(' ') : 'Purchase was not completed. ' + messages.map(message => message.text).join(' '));
        } else if (command === 'cancel') {
          respond('Purchase confirmation cancelled.');
        } else {
          respond('Command not recognized. Try search, book number, add to cart, or show cart.');
        }
      } catch (error) {
        respond(error.message || 'This command could not be completed.');
      } finally {
        busy = false;
      }
    }

    form.addEventListener('submit', event => {
      event.preventDefault();
      runCommand(commandInput.value);
    });
    $('#voice-repeat').addEventListener('click', () => speak(lastResponse));
    let localRecorder = null;
    async function recordLocalCommand() {
      if (localRecorder?.state === 'recording') {
        localRecorder.stop();
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        return respond('Microphone recording is not supported. Type a command instead.');
      }
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const parts = [];
        const recorder = new MediaRecorder(stream);
        localRecorder = recorder;
        recorder.ondataavailable = event => { if (event.data.size) parts.push(event.data); };
        recorder.onstop = async () => {
          stream.getTracks().forEach(track => track.stop());
          big.classList.remove('is-on');
          status.textContent = 'Transcribing on this computer...';
          try {
            const clip = new Blob(parts, { type: recorder.mimeType || 'audio/webm' });
            const payload = new FormData();
            payload.append('_csrf', csrf());
            payload.append('audio', clip, 'command.webm');
            const reply = await fetch('/api/voice/transcribe', {
              method: 'POST', credentials: 'same-origin', body: payload
            });
            const data = await reply.json();
            if (!reply.ok) throw new Error(data.error || 'Transcription failed.');
            if (!data.text) return respond('No speech recognized. Try again or type the command.');
            commandInput.value = data.text;
            await runCommand(data.text);
          } catch (err) { respond(err.message || 'Could not process local audio.'); }
          finally { localRecorder = null; }
        };
        recorder.start();
        big.classList.add('is-on');
        status.textContent = 'Recording locally. Press again to stop (max 7 seconds).';
        setTimeout(() => { if (recorder.state === 'recording') recorder.stop(); }, 7000);
      } catch (err) {
        if (stream) stream.getTracks().forEach(track => track.stop());
        respond('Microphone unavailable. Allow access or type a command.');
      }
    }

    big.addEventListener('click', () => {
      if (useLocalSpeech) {
        if (!busy) recordLocalCommand();
        return;
      }
      if (busy || big.disabled) return;
      if (!Recognition) return respond('Speech recognition is unavailable. Use the typed command box.');
      if (window.speechSynthesis) window.speechSynthesis.cancel();
      const recognition = new Recognition();
      recognition.lang = 'en-US';
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;
      recognition.onresult = event => runCommand(event.results[0][0].transcript);
      recognition.onerror = () => respond('Unable to recognize speech. Try again or type a command.');
      recognition.onend = () => {
        big.disabled = false;
        big.classList.remove('is-on');
      };
      try {
        recognition.start();
        big.disabled = true;
        big.classList.add('is-on');
        status.textContent = 'Listening...';
      } catch (error) {
        respond('Microphone unavailable. Type a command instead.');
      }
    });
  }
})();
