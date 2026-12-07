/* Subjects page: the list, its per-trial progress, and the two folders.
 *
 * There is no Sync button any more.  Scanning the folders is not a
 * decision anybody makes -- it is what the page is for -- so it happens
 * on load and again whenever a folder changes.  The filename is the
 * record, so a rescan is the only way a video becomes a subject. */

const subjectsPage = (() => {
    let subjects = [];

    async function load({ rescan = false } = {}) {
        const status = document.getElementById('syncStatus');
        if (rescan) {
            status.textContent = 'Scanning…';
            try {
                await post('/api/subjects/sync');
                status.textContent = '';
            } catch (e) {
                status.textContent = 'Could not scan the folders — see the server log';
            }
        }
        showDirs();
        subjects = await (await fetch('/api/subjects')).json();
        render();
        // Per-trial detail is one request per subject, so fetch it after the
        // table is already on screen rather than making the page wait.
        for (const s of subjects) loadTrialStatus(s.id);
    }

    function render() {
        const table = document.getElementById('subjectTable');
        const hint = document.getElementById('emptyHint');
        const body = document.getElementById('subjectBody');

        if (!subjects.length) {
            table.style.display = 'none';
            hint.style.display = 'block';
            return;
        }

        hint.style.display = 'none';
        table.style.display = '';
        body.innerHTML = subjects.map(s => `
            <tr data-id="${s.id}">
                <td class="name-col"><a href="/label?subject=${s.id}"
                    style="color:var(--text);text-decoration:none;">${s.name}</a>
                    ${packageBadge(s)}</td>
                <td><span class="badge badge-${s.stage}">${s.stage}</span></td>
                <td>${s.is_package ? `${s.package.image_count} frames` : s.video_count}</td>
                <td>${s.labeled_frame_count || 0}</td>
                <td class="prog-col"><div class="trial-chips" id="chips-${s.id}">
                    <span style="font-size:10px;color:var(--text-muted);">…</span>
                </div></td>
                <td style="text-align:right;white-space:nowrap;">
                    <a class="btn btn-sm" href="/label?subject=${s.id}">Label</a>
                    ${s.is_package
                        ? `<button class="btn btn-sm" data-import="${s.name}"
                             title="Map these labels back onto ${s.package.subject
                                 || 'their subject'}'s video frames">Import labels</button>`
                        : ''}
                </td>
            </tr>
        `).join('');

        document.querySelectorAll('[data-import]').forEach(b =>
            b.addEventListener('click', () => importLabels(b, b.dataset.import)));
    }

    /* A received package is not a recording; saying so on the row is what
     * stops it reading as a subject whose videos have gone missing. */
    function packageBadge(s) {
        if (!s.is_package) return '';
        const from = s.package.subject ? ` from ${s.package.subject}` : '';
        return `<span class="badge" style="background:var(--surface);`
            + `border:1px solid var(--border);color:var(--text-muted);`
            + `margin-left:6px;" title="A labeling package${from}, `
            + `${s.package.image_count} frames to label">package</span>`;
    }

    /* Bringing a labeled package home.  Always a dry run first: the
     * person deserves to see how many frames land, and what collides
     * with labels already there, before anything is written. */
    async function importLabels(btn, packageName) {
        const label = btn.textContent;
        btn.disabled = true;
        btn.textContent = 'Checking…';
        try {
            const plan = await post(
                `/api/packages/${encodeURIComponent(packageName)}/import?dry_run=true`);
            const lines = [
                `${plan.imported} frame(s) would be added to ${plan.subject}.`,
                `${plan.labeled_images} of the package's images are labeled; `
                    + `${plan.unlabeled} are not.`,
            ];
            if (plan.conflicts.length) {
                lines.push('', `${plan.conflicts.length} frame(s) are already `
                    + 'labeled differently. Press OK to import everything else '
                    + 'and leave those alone.');
            }
            if (plan.missing_images.length) {
                lines.push('', `${plan.missing_images.length} image(s) were `
                    + 'deleted from the package and cannot be labeled.');
            }
            if (plan.unknown_trial.length) {
                lines.push('', `${plan.unknown_trial.length} image(s) do not `
                    + 'match any trial of this subject and will be skipped.');
            }
            if (plan.unknown_bodyparts.length) {
                lines.push('', 'Bodyparts this project does not have: '
                    + plan.unknown_bodyparts.join(', '));
            }
            if (!plan.imported && !plan.conflicts.length) {
                alert(lines.join('\n') + '\n\nNothing to import.');
                return;
            }
            if (!confirm(lines.join('\n'))) return;

            btn.textContent = 'Importing…';
            const done = await post(
                `/api/packages/${encodeURIComponent(packageName)}/import`);
            let msg = `Imported ${done.imported} frame(s) into ${done.subject}.`;
            if (done.conflicts.length) {
                msg += `\n\n${done.conflicts.length} frame(s) were left alone `
                    + 'because they are already labeled differently. Overwrite '
                    + 'them with the package\u2019s version?';
                if (confirm(msg)) {
                    const forced = await post(
                        `/api/packages/${encodeURIComponent(packageName)}`
                        + '/import?overwrite=true');
                    alert(`Overwrote ${forced.imported} frame(s).`);
                    return;
                }
            }
            alert(msg);
        } catch (e) {
            alert(`Could not import: ${e.message}`);
        } finally {
            btn.disabled = false;
            btn.textContent = label;
        }
    }

    async function post(url) {
        const r = await fetch(url, { method: 'POST' });
        if (!r.ok) {
            let detail = r.statusText;
            try { detail = (await r.json()).detail || detail; } catch (e) { /* not JSON */ }
            throw new Error(detail);
        }
        return r.json();
    }

    async function loadTrialStatus(subjectId) {
        const box = document.getElementById(`chips-${subjectId}`);
        if (!box) return;
        try {
            const d = await (await fetch(`/api/subjects/${subjectId}`)).json();
            const rows = d.trial_status || [];
            if (!rows.length) {
                box.innerHTML = '<span style="font-size:10px;color:var(--text-muted);">no trials found</span>';
                return;
            }
            box.innerHTML = rows.map(t => {
                const st = t.status || {};
                // One chip per trial, coloured by the furthest stage it has
                // reached — the quickest read of "what still needs doing".
                const cls = st.corrections ? 'corr'
                    : st.analysis ? 'pred'
                    : (st.mp_forward || st.mp_reverse || st.mp_static) ? 'mp' : '';
                const passes = ['mp_forward', 'mp_reverse', 'mp_static']
                    .filter(k => st[k]).length;
                const short = t.name.includes('_')
                    ? t.name.split('_').slice(1).join('_') : t.name;
                const title = [
                    `${t.name} (${t.frame_count} frames)`,
                    `MediaPipe passes: ${passes || 'none'}`,
                    st.mp_best ? 'best-per-frame fusion: yes' : 'best-per-frame fusion: no',
                    st.analysis ? 'analyzed: yes' : 'analyzed: no',
                    st.corrections ? 'corrections saved: yes' : 'corrections saved: no',
                ].join('\n');
                return `<span class="trial-chip ${cls}" title="${title}">${short}</span>`;
            }).join('');
        } catch (e) {
            box.innerHTML = '<span style="font-size:10px;color:var(--red);">failed to load</span>';
        }
    }

    /* Which folders the app is reading, said plainly and always: aimed
     * at the wrong one looks exactly like having no data. */
    async function showDirs() {
        try {
            const st = await (await fetch('/api/settings/status')).json();
            for (const [id, val] of [['videoDirNow', st.video_dir],
                                     ['dataDirNow', st.dlc_dir],
                                     ['videoDirHint', st.video_dir]]) {
                const el = document.getElementById(id);
                if (el && val) el.textContent = val;
            }
        } catch (e) { /* the bar keeps its placeholder */ }
    }

    /* ---- the folder picker ------------------------------------------
     *
     * The app lists the folders, not the browser: a directory input
     * returns file contents rather than a location, and the Mac app
     * draws the page in a WKWebView with no file dialog at all.  The
     * server is on the machine that holds the folders anyway. */
    let picking = null;          // "video" | "data"
    let pickPath = '';

    const PICK_TITLES = {
        video: 'Choose the folder holding the trial videos',
        data: 'Choose the data folder — labels, frame selections, MediaPipe',
    };

    function openPicker(which) {
        picking = which;
        document.getElementById('fmTitle').textContent = PICK_TITLES[which];
        document.getElementById('folderModal').classList.add('on');
        browse('');              // the server starts at the home folder
    }

    function closePicker() {
        document.getElementById('folderModal').classList.remove('on');
        picking = null;
    }

    async function browse(path) {
        const list = document.getElementById('fmList');
        list.innerHTML = '<div class="fm-empty">Reading…</div>';
        let d;
        try {
            d = await (await fetch(`/api/settings/browse?path=${encodeURIComponent(path)}`)).json();
        } catch (e) {
            list.innerHTML = '<div class="fm-empty">Could not read that folder.</div>';
            return;
        }
        if (d.detail) {           // the server refused it
            list.innerHTML = `<div class="fm-empty">${d.detail}</div>`;
            return;
        }
        pickPath = d.path;
        document.getElementById('fmPath').textContent = d.path;
        document.getElementById('fmType').value = '';
        document.getElementById('fmCounts').textContent = describe(d.counts);
        document.getElementById('fmUp').disabled = !d.parent;
        list.innerHTML = d.dirs.length
            ? d.dirs.map(x => `<button data-go="${encodeURIComponent(x.path)}">${x.name}/</button>`).join('')
            : '<div class="fm-empty">No folders in here.</div>';
        list.querySelectorAll('[data-go]').forEach(b =>
            b.addEventListener('click', () => browse(decodeURIComponent(b.dataset.go))));
        document.getElementById('fmUp').onclick = () => d.parent && browse(d.parent);
        document.getElementById('fmHome').onclick = () => browse(d.home);
    }

    /* What this folder looks like it holds.  "Is this the right one?" is
     * the question a list of names cannot answer, and the folder people
     * mean is usually the one with the files in it. */
    function describe(counts) {
        if (!counts) return '';
        const bits = [];
        if (counts.videos) bits.push(`${counts.videos} video(s)`);
        if (counts.mediapipe) bits.push(`${counts.mediapipe} MediaPipe file(s)`);
        if (counts.selections) bits.push(`${counts.selections} frame selection(s)`);
        if (counts.labels) bits.push(`${counts.labels} label file(s)`);
        return bits.length ? `Here: ${bits.join(' · ')}` : 'Nothing this app reads in here.';
    }

    function goTyped() {
        const typed = document.getElementById('fmType').value.trim();
        if (typed) browse(typed);
    }

    async function choosePicked() {
        const which = picking;
        const btn = document.getElementById('fmChoose');
        btn.disabled = true;
        try {
            const r = await postJSON('/api/settings/dir', { which, path: pickPath });
            closePicker();
            document.getElementById('syncStatus').textContent =
                `${which === 'video' ? 'Video' : 'Data'} dir set · `
                + `${r.synced.total} subject(s)`;
            await load();
        } catch (e) {
            alert(`Could not use that folder: ${e.message}`);
        } finally {
            btn.disabled = false;
        }
    }

    async function postJSON(url, body) {
        const r = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        if (!r.ok) {
            let detail = r.statusText;
            try { detail = (await r.json()).detail || detail; } catch (e) { /* not JSON */ }
            throw new Error(detail);
        }
        return r.json();
    }

    document.addEventListener('DOMContentLoaded', () => {
        document.getElementById('setVideoDirBtn')
            .addEventListener('click', () => openPicker('video'));
        document.getElementById('setDataDirBtn')
            .addEventListener('click', () => openPicker('data'));
        document.getElementById('emptySetVideoDir')
            .addEventListener('click', () => openPicker('video'));
        document.getElementById('fmGo').addEventListener('click', goTyped);
        document.getElementById('fmType').addEventListener('keydown', e => {
            if (e.key === 'Enter') goTyped();
        });
        document.getElementById('fmCancel').addEventListener('click', closePicker);
        document.getElementById('fmChoose').addEventListener('click', choosePicked);
        document.getElementById('folderModal').addEventListener('click', e => {
            if (e.target.id === 'folderModal') closePicker();
        });
        load({ rescan: true });
    });

    return { load };
})();
