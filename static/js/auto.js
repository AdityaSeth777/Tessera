// Auto post: point Tessera at a folder, look at the carousel it worked out, change any slide,
// then write them all. The server does the sorting; this is the part you look at.
//
// It borrows the editor rather than growing one of its own: "Edit" loads a slide as an ordinary
// collage, and saving hands the result back to the post. Everything here talks to /api/auto.

let ctx = null;           // the editor's helpers, handed over by app.js
let post = null;          // the open post, as the server last described it
let editing = null;       // { index } while one of its slides is on the canvas
let closeOverlay = null;

const SHAPES = [
  { id: '0.75', label: '3:4', sub: 'tallest Instagram allows' },
  { id: '0.8', label: '4:5', sub: 'the classic feed shape' },
  { id: '1', label: '1:1', sub: 'square' },
  { id: 'auto', label: 'Auto', sub: 'whatever suits the folder' },
  { id: 'mixed', label: 'Mixed', sub: 'each slide shaped to its own photos' },
  { id: 'status', label: 'Status / Story', sub: '9:16, fills a phone screen' },
];

const api = async (method, url, body) => {
  const r = await fetch(url, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `${method} ${url} failed`);
  return data;
};

// The post's library, served whichever library the editor is pointed at.
const thumbOf = (id) => `/api/auto/media/${id}/thumb.jpg`;

export function mount(editorCtx) {
  ctx = editorCtx;
  return { open, resume, editingIndex: () => editing?.index || null };
}

/** Pick the post up again on a reload -- the server, not the browser, knows what is open. */
async function resume() {
  try {
    const st = await api('GET', '/api/auto/state');
    post = st.post;
  } catch { /* an older server, or none */ }
  return post;
}

// ---------------------------------------------------------------- the overlay

async function open() {
  const { h } = ctx;
  const body = h('div', { class: 'auto-body' });
  const wrap = h('div', { class: 'modal auto' },
    h('h1', {}, 'Auto post'),
    h('p', { class: 'sub' },
      'Point Tessera at a folder of photos and clips. It sorts them into one carousel, puts the ',
      'ones that belong together on a slide, and shapes each slide so nothing has to be cropped, unless you ask for a status or story. ',
      'The folder is only read.'),
    body);
  closeOverlay = ctx.modal(wrap, { onClose: () => { closeOverlay = null; } });

  const st = await api('GET', '/api/auto/state').catch((e) => ({ available: false, why: String(e) }));
  post = st.post;
  if (!st.available) {
    body.append(h('div', { class: 'err-box' }, st.why));
    return;
  }
  draw(body, st);
}

function draw(body, st) {
  const { h } = ctx;
  body.innerHTML = '';
  body.append(post ? postView(st) : setupView(st));
}

async function refresh(body) {
  const st = await api('GET', '/api/auto/state');
  post = st.post;
  draw(body, st);
}

// ---------------------------------------------------------------- choosing a folder

function setupView(st) {
  const { h } = ctx;
  const folder = h('input', { class: 'wide', placeholder: '~/Pictures/Trip', spellcheck: 'false' });
  const opts = { shape: '0.75', tight: 0.55, keepJunk: false, keepDuplicates: false, rescan: false, oneSlide: false };

  const chips = h('div', { class: 'chips' });
  const shapeHint = h('p', { class: 'hint' });
  const drawChips = () => {
    shapeHint.textContent = opts.shape === 'status'
      ? 'For a WhatsApp status or an Instagram story. Slides fill the phone screen, so photos are trimmed by up to a third, keeping faces and the main subject. A photo that would lose more is shown whole over blur.'
      : opts.shape === 'mixed' ? 'Each slide gets the shape that suits its own photos. Best for posting them separately: Instagram shows a carousel at one shape.'
      : 'Every slide in a carousel shares one shape, which is what lets Instagram keep the HDR.';
    chips.innerHTML = '';
    for (const s of SHAPES) {
      chips.append(h('button', {
        class: 'chip' + (opts.shape === s.id ? ' on' : ''), title: s.sub,
        onclick: () => { opts.shape = s.id; drawChips(); },
      }, s.label));
    }
  };
  drawChips();

  const tight = ctx.slider({
    label: 'How alike photos must be to share a slide', min: 0.3, max: 0.8, step: 0.05,
    value: opts.tight, fmt: (v) => (v <= 0.4 ? 'strict' : v >= 0.7 ? 'loose' : 'balanced'),
    onInput: (v) => { opts.tight = v; },
    onBegin: () => {}, onEnd: () => {},   // not an edit to the collage: nothing to undo
  });

  // One slide has no neighbours to match, so it starts from the shape its photos want.
  const oneSlide = check('Put every photo on one slide (up to 10, clips left out)', (v) => {
    opts.oneSlide = v;
    if (opts.shape !== 'status') opts.shape = v ? 'auto' : '0.75';
    drawChips();
  });

  const advanced = h('details', { class: 'auto-advanced' },
    h('summary', {}, 'More'),
    check('Keep screenshots, scans and receipts', (v) => { opts.keepJunk = v; }),
    check('Keep near-identical shots instead of one of each', (v) => { opts.keepDuplicates = v; }),
    check('Look at every file again, ignoring what was worked out last time', (v) => { opts.rescan = v; }));

  const status = h('div', { class: 'auto-status' });
  const go = h('button', { class: 'primary', onclick: () => start() }, 'Sort this folder');

  const pick = ctx.caps.canPickFolder === false ? null : h('button', {
    class: 'ghost', onclick: async () => {
      const r = await api('POST', '/api/auto/pick-folder').catch(() => null);
      if (r?.path) folder.value = r.path;
    },
  }, 'Choose…');

  async function start() {
    if (!folder.value.trim()) return ctx.toast('Choose a folder first', true);
    go.disabled = true;
    status.innerHTML = '';
    const bar = h('div', { class: 'progress' }, h('div'));
    const label = h('p', { class: 'hint' }, 'Starting…');
    status.append(bar, label);
    try {
      const { id } = await api('POST', '/api/auto/scan', { folder: folder.value.trim(), ...opts });
      await watch(id, (job) => {
        bar.firstChild.style.width = Math.round(job.progress * 100) + '%';
        label.textContent = job.message || '';
      });
      await refresh(status.closest('.auto-body'));
    } catch (e) {
      status.innerHTML = '';
      status.append(h('div', { class: 'err-box' }, String(e.message || e)));
      go.disabled = false;
    }
  }

  const kept = h('div');
  showKept(kept, (f) => { folder.value = f; });

  return h('div', {},
    h('div', { class: 'row' }, folder, pick),
    h('h3', {}, 'Slide shape'),
    shapeHint, chips, oneSlide, tight, advanced,
    h('div', { class: 'modal-foot' }, go),
    status, kept);
}

// ---------------------------------------------------------------- what is kept on disk

const mb = (bytes) => (bytes >= 1048576 * 999 ? `${(bytes / 1073741824).toFixed(1)} GB`
  : `${Math.max(1, Math.round(bytes / 1048576))} MB`);

/** The libraries Tessera is holding for folders you have sorted, and what they cost. */
async function showKept(box, onPick, opened = false) {
  const { h } = ctx;
  const { libraries } = await api('GET', '/api/auto/libraries').catch(() => ({ libraries: [] }));
  box.innerHTML = '';
  if (!libraries.length) return;

  const total = libraries.reduce((n, lib) => n + lib.bytes, 0);
  const rows = libraries.map((lib) => h('div', { class: 'auto-kept-row' },
    h('div', {},
      h('b', {}, lib.name),
      h('div', { class: 'hint auto-path' },
        lib.missing ? 'that folder has gone' : h('bdi', {}, lib.folder))),
    h('span', { class: 'hint auto-size' }, mb(lib.bytes)),
    lib.missing ? null : h('button', {
      class: 'ghost small', title: 'Put this folder in the box above',
      onclick: () => onPick(lib.folder),
    }, 'Sort again'),
    h('button', {
      class: 'ghost small', title: 'Delete what Tessera kept for this folder',
      onclick: async (e) => {
        e.target.disabled = true;
        const r = await api('POST', '/api/auto/forget', { home: lib.home })
          .catch((err) => { ctx.toast(String(err.message || err), true); });
        if (r) {
          ctx.toast(`Freed ${mb(r.freed)}`);
          showKept(box, onPick, true);
        }
      },
    }, 'Delete')));

  box.append(h('details', { class: 'auto-advanced', open: opened },
    h('summary', {}, `Folders Tessera is keeping something for (${libraries.length}, ${mb(total)})`),
    h('p', { class: 'hint' },
      'Sorting a folder keeps copies of its photos, so a slide can be reopened and changed '
      + 'later without reading the whole folder again. Deleting one frees the space; your '
      + 'photos and any slides already written stay where they are.'),
    h('div', { class: 'auto-kept' }, rows)));
}

function check(label, onChange) {
  const { h } = ctx;
  const input = h('input', { type: 'checkbox', onchange: () => onChange(input.checked) });
  return h('label', { class: 'check' }, input, ' ', label);
}

async function watch(id, onTick) {
  for (;;) {
    await new Promise((r) => setTimeout(r, 400));
    const job = await api('GET', '/api/auto/job/' + id);
    onTick(job);
    if (job.status === 'done') return job;
    if (job.status === 'error') throw new Error(job.error);
  }
}

// ---------------------------------------------------------------- the post

function postView() {
  const { h } = ctx;
  const n = post.slides.length;
  const collages = post.slides.filter((s) => s.members.length > 1).length;
  const edited = post.slides.filter((s) => s.edited).length;
  const strip = h('div', { class: 'auto-strip' },
    post.slides.map((s) => slideCard(s)));

  const status = h('div', { class: 'auto-status' });
  const exportBtn = h('button', { class: 'primary' }, post.rendered.length ? 'Write them again' : 'Write the slides');
  exportBtn.addEventListener('click', async () => {
    exportBtn.disabled = true;
    status.innerHTML = '';
    const bar = h('div', { class: 'progress' }, h('div'));
    const label = h('p', { class: 'hint' }, 'Starting…');
    status.append(bar, label);
    try {
      const { id } = await api('POST', '/api/auto/export', {});
      const job = await watch(id, (j) => {
        bar.firstChild.style.width = Math.round(j.progress * 100) + '%';
        label.textContent = j.message || '';
      });
      status.innerHTML = '';
      status.append(h('div', { class: 'done-box' },
        h('b', {}, `${n} slide${n === 1 ? '' : 's'} written in ${job.elapsed.toFixed(0)}s`),
        h('p', { class: 'hint' }, post.status
          ? 'Post each one as its own status or story, in filename order. Clips have no sound, so add music when you post.'
          : 'Post them in filename order. Clips have no sound, so add music in Instagram.'),
        h('p', { class: 'hint' }, 'Saved to:'), h('code', {}, job.folderDisplay || job.folder),
        ctx.caps.canReveal ? h('div', { class: 'row' },
          h('button', { class: 'ghost small', onclick: () => api('POST', '/api/auto/reveal') }, 'Show in Finder')) : null));
    } catch (e) {
      status.innerHTML = '';
      status.append(h('div', { class: 'err-box' }, String(e.message || e)));
    }
    exportBtn.disabled = false;
  });

  const notes = [];
  if (post.skipped.length) notes.push(note('Left out', post.skipped.map((s) => `${s.name} — ${s.why}`)));
  if (post.twins.length) notes.push(note('Same shot twice, kept one', post.twins.map((t) => `${t.name} = ${t.same}`)));
  if (post.broken.length) notes.push(note('Could not be read', post.broken.map((b) => `${b.name} — ${b.why}`)));

  return h('div', {},
    h('div', { class: 'auto-head' },
      h('div', {},
        h('b', {}, post.folderName),
        h('div', { class: 'hint' },
          `${n} slide${n === 1 ? '' : 's'} · ${collages} collage${collages === 1 ? '' : 's'}`
          + ` · ${post.mixed ? 'mixed shapes' : `all ${ratioLabel(post.shape)}`}${edited ? ` · ${edited} edited` : ''}`)),
      h('button', {
        class: 'ghost small', onclick: async () => {
          await api('POST', '/api/auto/close');
          post = null;
          closeOverlay?.();
        },
      }, 'Close this post')),
    strip,
    h('div', { class: 'modal-foot' },
      h('button', {
        class: 'ghost small auto-out', title: 'Choose where the slides are written',
        style: { marginRight: 'auto' },
        onclick: async () => {
          const st = await api('POST', '/api/auto/out', {}).catch((e) => { ctx.toast(String(e.message || e), true); });
          if (st) { post = st.post; draw(document.querySelector('.auto-body'), st); }
        },
      }, 'Saves to ', h('code', {}, post.outDisplay)),
      exportBtn),
    status, ...notes);
}

function note(title, lines) {
  const { h } = ctx;
  return h('details', { class: 'auto-advanced' }, h('summary', {}, `${title} (${lines.length})`),
    h('ul', { class: 'hint' }, lines.map((l) => h('li', {}, l))));
}

function ratioLabel(a) {
  const near = [[9 / 16, '9:16'], [0.75, '3:4'], [0.8, '4:5'], [1, '1:1'], [4 / 3, '4:3'], [1.91, '1.91:1']];
  for (const [v, l] of near) if (Math.abs(a - v) < 0.01) return l;
  return `${a.toFixed(2)}:1`;
}

function slideCard(slide) {
  const { h } = ctx;
  return h('div', { class: 'auto-slide' + (slide.edited ? ' edited' : '') },
    h('div', { class: 'auto-num' }, String(slide.index)),
    slideThumb(slide),
    h('div', { class: 'auto-about' },
      h('b', {}, `${slide.members.length} ${slide.kind === 'video' ? 'clip' : 'photo'}${slide.members.length > 1 ? 's' : ''}`),
      h('span', { class: 'hint' }, slide.about)),
    h('div', { class: 'row' },
      h('button', { class: 'ghost small grow', onclick: () => edit(slide.index) }, 'Edit'),
      slide.edited ? h('button', {
        class: 'ghost small', title: 'Put this slide back the way it was arranged',
        onclick: async () => {
          await api('DELETE', '/api/auto/slide/' + slide.index);
          await refresh(document.querySelector('.auto-body'));
        },
      }, 'Undo edit') : null));
}

/** The slide drawn from its own payload: the same rectangles the renderer will use. */
function slideThumb(slide) {
  const { h } = ctx;
  const [aw, ah] = slide.payload.canvas.aspect;
  const box = h('div', {
    class: 'auto-thumb',
    style: { aspectRatio: `${aw} / ${ah}`, background: slide.payload.canvas.bg || '#000' },
  });
  for (const t of slide.payload.tiles) {
    box.append(h('img', {
      src: thumbOf(t.mediaId), loading: 'lazy', draggable: 'false',
      style: {
        left: t.x * 100 + '%', top: t.y * 100 + '%',
        width: t.w * 100 + '%', height: t.h * 100 + '%',
        objectFit: t.fit === 'cover' ? 'cover' : 'contain',
        objectPosition: `${50 - 50 * (t.panX || 0)}% ${50 - 50 * (t.panY || 0)}%`,
      },
    }));
  }
  return box;
}

// ---------------------------------------------------------------- editing a slide

async function edit(index) {
  try {
    const doc = await api('GET', '/api/auto/slide/' + index);
    await ctx.reloadLibrary();          // the post's library, so the tiles resolve
    ctx.loadBorrowed(doc.state);
    editing = { index };
    closeOverlay?.();
    showEditBanner();
  } catch (e) {
    ctx.toast(String(e.message || e), true);
  }
}

function showEditBanner() {
  const { h } = ctx;
  ctx.showBanner(
    () => finishEditing(true),
    h('span', {}, h('b', {}, `Editing slide ${editing.index} of ${post.folderName}`),
      ' — your own collage is kept and comes back when you finish.'),
    h('button', { class: 'primary small', onclick: saveEdit }, 'Save to the post'),
    h('button', { class: 'ghost small', onclick: () => finishEditing(true) }, 'Discard'));
}

async function saveEdit() {
  try {
    await api('PUT', '/api/auto/slide/' + editing.index,
      { payload: ctx.currentPayload(), state: ctx.currentState() });
    ctx.toast(`Slide ${editing.index} saved to the post`);
    finishEditing();
  } catch (e) {
    ctx.toast(String(e.message || e), true);
  }
}

async function finishEditing(discard = false) {
  editing = null;
  ctx.hideBanner();
  ctx.releaseBorrowed();
  await api('POST', '/api/auto/release').catch(() => {});
  await ctx.reloadLibrary();
  if (!discard) await open();
}

export const _test = { ratioLabel };
