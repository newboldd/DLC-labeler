/* Shared header: nav links, subject selector, trial buttons, job dot.
 *
 * Every page gets the same header markup from here rather than copying it
 * into four HTML files, so adding a page or renaming a link is one edit.
 * Pages that work on one subject at a time opt into the subject/trial
 * controls by setting `data-subject-nav` on <body>. */

const NAV_LINKS = [
    { href: '/subjects', label: 'Subjects' },
    { href: '/label', label: 'Label' },
    { href: '/settings', label: 'Settings' },
];

/* ── Cross-page position memory ───────────────────────────────────
 * Which subject you were on belongs to the browser (localStorage, so it
 * survives a restart); which trial and frame belongs to the visit
 * (sessionStorage).  Together they mean switching pages puts you back
 * where you were instead of at subject one, frame zero. */
function setNavState(state) {
    try {
        if (state.subjectId) localStorage.setItem('dlc_lastSubjectId', String(state.subjectId));
        if (state.trialIdx != null) sessionStorage.setItem('dlc_trialIdx', String(state.trialIdx));
        if (state.frame != null) sessionStorage.setItem('dlc_frame', String(state.frame));
        if (state.side) sessionStorage.setItem('dlc_side', state.side);
    } catch (e) { /* private browsing — position memory is a nicety */ }
}

function getNavState() {
    const intOrNull = (v) => {
        const n = parseInt(v, 10);
        return Number.isFinite(n) ? n : null;
    };
    try {
        return {
            subjectId: intOrNull(localStorage.getItem('dlc_lastSubjectId')),
            trialIdx: intOrNull(sessionStorage.getItem('dlc_trialIdx')),
            frame: intOrNull(sessionStorage.getItem('dlc_frame')),
            side: sessionStorage.getItem('dlc_side') || null,
        };
    } catch (e) {
        return { subjectId: null, trialIdx: null, frame: null, side: null };
    }
}

function buildHeader() {
    const header = document.querySelector('.header');
    if (!header) return;

    const path = window.location.pathname;
    const links = NAV_LINKS.map(l => {
        const active = (l.href === path) || (path === '/' && l.href === '/subjects');
        return `<a href="${l.href}"${active ? ' class="active"' : ''}>${l.label}</a>`;
    }).join('');

    header.innerHTML = `
        <h1><a href="/subjects">DLC Labeler</a></h1>
        <div id="navSubjectBar" style="display:none;align-items:center;gap:6px;margin-left:12px;">
            <select id="navSubjectSelect" title="Subject"></select>
            <button class="btn btn-sm" id="navPrevSubject" title="Previous subject">&larr;</button>
            <button class="btn btn-sm" id="navNextSubject" title="Next subject">&rarr;</button>
            <div id="navTrialBtns" style="display:flex;gap:3px;margin-left:8px;"></div>
        </div>
        <div id="navPageSlot" style="display:flex;align-items:center;gap:8px;margin-left:auto;"></div>
        <nav>${links}</nav>
        <button class="btn btn-sm" id="navUpdateBtn" style="display:none;"
                title="Pull the latest version and restart if needed">Update</button>
    `;

    header.style.display = 'flex';
    header.style.alignItems = 'center';
    header.style.gap = '10px';

    const sel = document.getElementById('navSubjectSelect');
    if (sel) {
        sel.style.cssText = 'padding:3px 6px;background:var(--bg);border:1px solid var(--border);'
            + 'border-radius:var(--radius);color:var(--text);font-size:12px;max-width:180px;';
    }

    if (document.body.hasAttribute('data-subject-nav')) {
        document.getElementById('navSubjectBar').style.display = 'flex';
    }

    initUpdateButton();

    const style = document.createElement('style');
    style.textContent = `
        .nav-trial-btn {
            padding: 1px 7px; font-size: 11px; border: 1px solid var(--border);
            border-radius: var(--radius); background: var(--bg);
            color: var(--text-muted); cursor: pointer; white-space: nowrap;
            font-family: inherit;
        }
        .nav-trial-btn:hover:not(.active) { background: var(--bg-hover); color: var(--text); }
        .nav-trial-btn.active {
            background: var(--blue); border-color: var(--blue); color: #1f0f3a;
            font-weight: 600;
        }
        .nav-trial-btn.has-data::after { content: ' •'; color: var(--green); }
    `;
    document.head.appendChild(style);
}

/* Something to say without a dialog.
 *
 * The update flow used alert(), which is the wrong shape even where it
 * works: the reload waits for somebody to press OK, and in the Mac
 * app -- a WKWebView -- a modal while the server underneath is
 * restarting is the one thing you cannot depend on.  A line at the top
 * of the page says it and gets on with the work. */
let navNoteTimer = null;

function navNote(text, kind = '') {
    let note = document.getElementById('navNote');
    if (!note) {
        note = document.createElement('div');
        note.id = 'navNote';
        // Floating and no wider than its text: a full-width bar pinned to
        // the top covered the header, and one that waits to be clicked is
        // a dialog by another name.
        note.style.cssText = 'position:fixed;top:14px;left:50%;z-index:200;'
            + 'transform:translateX(-50%);max-width:min(520px,calc(100vw - 32px));'
            + 'padding:9px 14px;border-radius:var(--radius);font-size:13px;'
            + 'text-align:center;white-space:pre-wrap;color:#fff;cursor:pointer;'
            + 'box-shadow:0 4px 14px rgba(0,0,0,.45);transition:opacity .3s;';
        note.title = 'Click to dismiss';
        note.addEventListener('click', () => note.remove());
        document.body.appendChild(note);
    }
    note.style.background = kind === 'err' ? 'var(--red)' : 'var(--accent)';
    note.style.opacity = '1';
    note.textContent = text;

    // Goes on its own. Longer for a failure, which is worth reading
    // twice; nothing here is so important that it should sit there.
    clearTimeout(navNoteTimer);
    navNoteTimer = setTimeout(() => {
        note.style.opacity = '0';
        setTimeout(() => note.remove(), 300);
    }, kind === 'err' ? 12000 : 6000);
    return note;
}

/* ── Updating the app ─────────────────────────────────────────────
 * These machines are run by people who install by cloning and launch by
 * double-clicking, so "git pull" is the step that never happens and the
 * bug report is about a version fixed weeks ago.  The button only
 * appears where it can actually work — a git checkout with a remote —
 * because a button that always fails is worse than no button. */
async function initUpdateButton() {
    const btn = document.getElementById('navUpdateBtn');
    if (!btn) return;
    let state;
    try {
        state = await (await fetch('/api/settings/update/status')).json();
    } catch (e) { return; }
    if (!state.available) return;

    btn.style.display = '';
    btn.title = `Pull the latest version and restart if needed `
        + `(on ${state.branch} at ${state.commit})`;
    btn.addEventListener('click', () => runUpdate(btn));
}

async function runUpdate(btn) {
    const original = btn.textContent;
    btn.disabled = true;
    btn.textContent = 'Updating…';

    let r;
    try {
        const res = await fetch('/api/settings/update', { method: 'POST' });
        r = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(r.detail || res.statusText);
    } catch (e) {
        btn.disabled = false;
        btn.textContent = original;
        navNote(`Could not update: ${e.message}`, 'err');
        return;
    }

    if (!r.updated) {
        btn.disabled = false;
        btn.textContent = original;
        navNote(r.message || 'Already up to date.');
        return;
    }

    let note = r.message;
    if (r.deps_changed && r.deps_changed.length) {
        note += `\n\nThis update changed ${r.deps_changed.join(' and ')}. `
            + 'Close the app and run setup.sh (or run.bat) once to install '
            + 'the new requirements.';
    }

    if (!r.restarting) {
        // Only pages and assets changed, and nothing here is cached, so a
        // reload is the whole update.
        navNote(note);
        location.reload();
        return;
    }

    btn.textContent = 'Restarting…';
    // Said, not asked: waiting on a click here is what left the window
    // with a dialog it could not dismiss and a reload that never came.
    navNote(`${note}\n\nRestarting — this page will reload when the app is `
          + `back. If the window changed anything about itself, it relaunches.`);
    await waitForServer();
    location.reload();
}

/* Poll until the restarted server answers again.  Gives up after a
 * minute rather than reloading into a dead port, because a blank page is
 * a worse place to be stuck than this one. */
async function waitForServer(timeoutMs = 60000) {
    const deadline = Date.now() + timeoutMs;
    // It has not gone down yet when this starts, so wait before the first
    // probe or the old process answers and we reload too early.
    await new Promise(res => setTimeout(res, 1500));
    while (Date.now() < deadline) {
        try {
            const res = await fetch('/api/settings/update/status',
                                    { cache: 'no-store' });
            if (res.ok) return true;
        } catch (e) { /* still down */ }
        await new Promise(res => setTimeout(res, 1000));
    }
    // A dialog is the last thing to reach for here: the server being
    // gone is exactly when the window cannot be relied on to show one.
    navNote('The server has not come back. Close the app and start it '
          + 'again — setup.sh on a Mac, run.bat on Windows.', 'err');
    return false;
}

/* Fill the subject selector and wire prev/next.
 * `onChange(subjectId)` runs on every selection, including the first. */
async function initSubjectNav(onChange) {
    const sel = document.getElementById('navSubjectSelect');
    if (!sel) return [];

    let subjects = [];
    try {
        subjects = await (await fetch('/api/subjects')).json();
    } catch (e) {
        console.error('Could not load subjects', e);
        return [];
    }

    sel.innerHTML = subjects.map(s =>
        `<option value="${s.id}">${s.name}</option>`).join('');

    const urlId = parseInt(new URLSearchParams(location.search).get('subject'), 10);
    const remembered = getNavState().subjectId;
    const initial = [urlId, remembered].find(
        id => Number.isFinite(id) && subjects.some(s => s.id === id));
    if (initial != null) sel.value = String(initial);

    const fire = () => {
        const id = parseInt(sel.value, 10);
        if (!Number.isFinite(id)) return;
        setNavState({ subjectId: id });
        onChange(id);
    };

    sel.addEventListener('change', fire);
    const step = (delta) => {
        const idx = subjects.findIndex(s => s.id === parseInt(sel.value, 10));
        const next = subjects[idx + delta];
        if (next) { sel.value = String(next.id); fire(); }
    };
    document.getElementById('navPrevSubject')?.addEventListener('click', () => step(-1));
    document.getElementById('navNextSubject')?.addEventListener('click', () => step(1));

    if (subjects.length) fire();
    return subjects;
}

/* Render the trial buttons. `trials` comes from the session info payload. */
function renderTrialButtons(trials, activeIdx, onPick) {
    const box = document.getElementById('navTrialBtns');
    if (!box) return;
    box.innerHTML = '';
    trials.forEach((t, i) => {
        const btn = document.createElement('button');
        btn.className = 'nav-trial-btn' + (i === activeIdx ? ' active' : '');
        // Trials are named {Subject}_{Trial}; the subject part is already
        // in the selector next to it, so show just the trial.
        btn.textContent = t.trial_name.includes('_')
            ? t.trial_name.split('_').slice(1).join('_')
            : t.trial_name;
        btn.title = `${t.trial_name} — ${t.frame_count} frames`;
        btn.addEventListener('click', () => onPick(i));
        box.appendChild(btn);
    });
}

document.addEventListener('DOMContentLoaded', buildHeader);
