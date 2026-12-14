/* ============================================================
   CampusGrid — Production Sidebar & Live-Status Controller
   ============================================================ */

let state = {
    user: null,
    config: null,
    departments: [],
    rooms: [],
    faculty: [],
    sections: [],
    courses: [],
    timeSlots: [],
    workingDays: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'],
    currentView: 'master',
    masterAssignments: [],
    draggedSession: null,
    availMatrix: {}
};

// ── Live Status & Toast Notifications ───────────────────────
function setLiveStatus(text, mode = '') {
    const pill = document.getElementById('live-status-pill');
    const txt = document.getElementById('live-status-text');
    pill.className = `live-status-pill ${mode}`;
    txt.textContent = text;
}

function notify(msg, type = 'success') {
    const el = document.getElementById('notification');
    el.textContent = msg;
    el.className = `notification ${type}`;
    setTimeout(() => el.classList.add('hidden'), 3500);
}

async function api(url, opts = {}) {
    const res = await fetch(url, {
        headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
        ...opts
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        const msg = data.conflicts ? `${data.error}: ${data.conflicts.join('; ')}` : (data.error || 'Request failed');
        throw new Error(msg);
    }
    return data;
}

// ── Theme Toggle ────────────────────────────────────────────
function toggleTheme() {
    const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    document.documentElement.setAttribute('data-theme', isDark ? 'light' : 'dark');
    const label = isDark ? 'Dark Mode' : 'Cream Mode';
    document.getElementById('btn-theme-toggle').textContent = label;
    const loginBtn = document.getElementById('btn-login-theme');
    if (loginBtn) loginBtn.textContent = label;
}
document.getElementById('btn-theme-toggle').addEventListener('click', toggleTheme);

// ── Notifications Bell & Feed ───────────────────────────────
async function loadNotifications() {
    if (!state.user) return;
    try {
        const data = await api('/api/notifications');
        const badge = document.getElementById('notif-badge');
        if (data.unread_count > 0) {
            badge.style.display = 'inline-block';
            badge.textContent = data.unread_count;
        } else {
            badge.style.display = 'none';
        }
        document.getElementById('notif-list').innerHTML = (data.items || []).map(n => `
            <div class="notif-item ${n.is_read ? '' : 'unread'} level-${n.level}">
                <strong>${n.title}</strong>
                <div>${n.message}</div>
                <div class="notif-item-time">${n.created_at.replace('T', ' ')}</div>
            </div>
        `).join('') || '<div style="color:var(--text-muted);font-size:12px;padding:8px;">No notifications yet.</div>';

        if (data.state_version !== undefined) {
            if (state.lastStateVersion && state.lastStateVersion !== data.state_version && !state.isSyncing) {
                state.lastStateVersion = data.state_version;
                await refreshAllData();
                const activeTab = document.querySelector('.tab-content.active')?.id;
                if (activeTab === 'dashboard') loadDashboard();
                else if (activeTab === 'generate') { loadGenSummary(); loadVersionHistory(); }
                else if (activeTab === 'views') { populateViewSelector(); renderCurrentView(); }
                else if (activeTab === 'freelabs') loadFreeLabs();
            } else {
                state.lastStateVersion = data.state_version;
            }
        }
    } catch { /* ignore */ }
}

setInterval(() => {
    if (state.user && !document.hidden) loadNotifications();
}, 4000);

function toggleNotifPanel() {
    const p = document.getElementById('notif-panel');
    p.classList.toggle('hidden');
    if (!p.classList.contains('hidden')) loadNotifications();
}

document.addEventListener('click', (e) => {
    const p = document.getElementById('notif-panel');
    const btn = document.getElementById('notif-btn');
    if (p && !p.classList.contains('hidden') && !p.contains(e.target) && btn && !btn.contains(e.target)) {
        p.classList.add('hidden');
    }
});

async function markAllNotifsRead() {
    await api('/api/notifications/mark-read', { method: 'POST' });
    loadNotifications();
}

async function loadDemoAccountList() {
    try {
        const users = await api('/api/auth/demo-users');
        const sel = document.getElementById('demo-account-select');
        if (!sel) return;
        const filtered = users.filter(u => u.role === 'faculty' || u.role === 'student');
        sel.innerHTML = filtered.map(u =>
            `<option value="${u.username}" data-role="${u.role}">${u.role.toUpperCase()}: ${u.full_name} (${u.username})</option>`
        ).join('');
    } catch { /* ignore */ }
}

async function quickRoleLogin(roleOrUser, username = '') {
    const payload = username ? { role: roleOrUser, username } : { username: roleOrUser };
    setLiveStatus(`Signing in as ${username || roleOrUser}...`, 'busy');
    try {
        const res = await api('/api/auth/quick-login', {
            method: 'POST',
            body: JSON.stringify(payload)
        });
        onLoggedIn(res.user);
        notify(`Signed in as ${res.user.full_name} (${res.user.role})`);
        setLiveStatus(`Signed in (${res.user.role})`, 'ok');
    } catch (e) {
        notify(e.message, 'error');
        setLiveStatus('Sign-in failed', 'err');
    }
}

async function quickLoginSelected() {
    const sel = document.getElementById('demo-account-select');
    const opt = sel?.selectedOptions?.[0];
    if (!opt) return;
    await quickRoleLogin(opt.dataset.role, opt.value);
}

// ── Auth & Strict Role-Based Navigation ─────────────────────
async function checkAuth() {
    setLiveStatus('Checking session...', 'busy');
    loadDemoAccountList();
    try {
        const data = await api('/api/auth/me');
        if (data.authenticated && data.user) {
            onLoggedIn(data.user);
        } else {
            document.getElementById('login-overlay').classList.remove('hidden');
            setLiveStatus('Awaiting sign-in');
        }
    } catch {
        setLiveStatus('Ready');
    }
}

async function quickLogin(username, password) {
    setLiveStatus(`Signing in as ${username}...`, 'busy');
    try {
        const res = await api('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({ username, password })
        });
        onLoggedIn(res.user);
        notify(`Signed in as ${res.user.full_name} (${res.user.role})`);
        setLiveStatus(`Signed in (${res.user.role})`, 'ok');
    } catch (e) {
        notify(e.message, 'error');
        setLiveStatus('Sign-in failed', 'err');
    }
}

document.getElementById('form-login').addEventListener('submit', async (e) => {
    e.preventDefault();
    await quickLogin(
        document.getElementById('login-username').value,
        document.getElementById('login-password').value
    );
});

document.getElementById('btn-logout').addEventListener('click', async () => {
    await api('/api/auth/logout', { method: 'POST' });
    state.user = null;
    state.masterAssignments = [];
    resetAllUiPanels();
    document.getElementById('sidebar-user-name').textContent = 'Not Signed In';
    document.getElementById('sidebar-user-role').textContent = 'Guest';
    const badge = document.getElementById('header-approval-badge');
    if (badge) { badge.className = 'approval-pill approval-draft'; badge.textContent = 'Draft'; }
    document.getElementById('form-login').reset();
    loadDemoAccountList();
    document.getElementById('login-overlay').classList.remove('hidden');
    setLiveStatus('Signed out');
});

function onLoggedIn(user) {
    state.user = user;
    state.masterAssignments = [];
    resetAllUiPanels();
    document.getElementById('login-overlay').classList.add('hidden');
    document.getElementById('sidebar-user-name').textContent = user.full_name;
    document.getElementById('sidebar-user-role').textContent = user.role.toUpperCase() +
        (user.department_id ? ` · ${user.department_id}` : '') +
        (user.linked_entity_id ? ` · ${user.linked_entity_id}` : '');

    const wsLabel = document.getElementById('nav-label-workspace');
    if (wsLabel) wsLabel.style.display = user.role === 'student' ? 'none' : 'block';

    // Strict sidebar tab visibility
    const tabs = document.querySelectorAll('#main-tabs .tab-btn');
    let firstVisible = null;
    tabs.forEach(btn => {
        const allowed = (btn.dataset.roles || '').split(',');
        if (allowed.includes(user.role)) {
            btn.classList.remove('hidden');
            if (!firstVisible) firstVisible = btn.dataset.target;
        } else {
            btn.classList.add('hidden');
        }
    });

    // Strict Timetable Views controls per role
    const isCoord = user.role === 'coordinator';
    const isStudent = user.role === 'student';
    const isFaculty = user.role === 'faculty';
    document.getElementById('dnd-toggle-wrap').style.display = isCoord ? 'inline-flex' : 'none';
    const coordResetBtn = document.getElementById('btn-coord-clear-data');
    if (coordResetBtn) coordResetBtn.style.display = isCoord ? 'inline-flex' : 'none';
    const adminDemoControls = document.getElementById('admin-demo-controls');
    if (adminDemoControls) adminDemoControls.style.display = user.role === 'admin' ? 'inline-flex' : 'none';
    document.getElementById('view-mode-tabs').style.display = isStudent ? 'none' : 'flex';
    document.getElementById('btn-export-csv').style.display = isStudent ? 'none' : 'inline-flex';
    document.getElementById('btn-export-excel').style.display = isStudent ? 'none' : 'inline-flex';

    // Hide Master View for faculty; rename By Faculty -> My Timetable
    const masterBtn = document.querySelector('.view-btn[data-view="master"]');
    const facBtn = document.querySelector('.view-btn[data-view="faculty"]');
    if (masterBtn) masterBtn.style.display = isFaculty ? 'none' : 'inline-block';
    if (facBtn) facBtn.textContent = isFaculty ? 'My Timetable' : 'By Faculty';

    if (isStudent) {
        state.currentView = 'section';
        document.getElementById('views-subtitle').textContent = `Showing your assigned section (${user.linked_entity_id || 'N/A'}) timetable.`;
    } else if (isFaculty) {
        state.currentView = 'faculty';
        document.getElementById('views-subtitle').textContent = 'View your personal timetable, sections you teach, and room schedules.';
    } else {
        state.currentView = 'master';
        document.getElementById('views-subtitle').textContent = isCoord
            ? 'Browse schedules or enable Drag & Drop Edit mode.'
            : 'Read-only monitoring of Master, Section, Faculty, and Room schedules.';
    }

    const defaultTab = {
        admin: 'dashboard',
        hod: 'dashboard',
        coordinator: 'dashboard',
        faculty: 'views',
        student: 'views'
    }[user.role] || firstVisible;

    const viewsDeptFilter = document.getElementById('views-dept-filter');
    if (viewsDeptFilter) {
        viewsDeptFilter.style.display = user.role === 'admin' ? 'inline-block' : 'none';
        if (user.role === 'admin') loadViewsDeptFilter();
    }

    switchTab(defaultTab);
    refreshAllData().then(() => {
        loadNotifications();
        if (defaultTab === 'dashboard') loadDashboard();
        else if (defaultTab === 'views') { populateViewSelector(); renderCurrentView(); }
        else if (defaultTab === 'freelabs') loadFreeLabs();
    });
}

function switchTab(target) {
    const np = document.getElementById('notif-panel');
    if (np) np.classList.add('hidden');
    document.querySelectorAll('#main-tabs .tab-btn').forEach(b => {
        const active = b.dataset.target === target;
        b.classList.toggle('active', active);
        if (active) document.getElementById('topbar-title').textContent = b.textContent.trim();
    });
    document.querySelectorAll('.tab-content').forEach(sec => {
        sec.classList.toggle('active', sec.id === target);
    });
    if (target === 'dashboard') loadDashboard();
    if (target === 'users') loadUsers();
    if (target === 'departments') loadDepartments();
    if (target === 'constraints') loadConstraintsTab();
    if (target === 'generate') { loadGenSummary(); loadVersionHistory(); }
    if (target === 'requests') loadRequestsTab();
    if (target === 'freelabs') loadFreeLabs();
    if (target === 'views') {
        document.querySelectorAll('.view-btn').forEach(b => b.classList.toggle('active', b.dataset.view === state.currentView));
        populateViewSelector();
        renderCurrentView();
    }
}

document.querySelectorAll('#main-tabs .tab-btn').forEach(btn => {
    btn.addEventListener('click', () => switchTab(btn.dataset.target));
});

// ── Refresh Core Data ───────────────────────────────────────
async function refreshAllData() {
    if (!state.user) return;
    state.isSyncing = true;
    setLiveStatus('Syncing with SQLite...', 'busy');
    try {
        const [cfg, depts, rooms, fac, secs, courses, ttStatus] = await Promise.all([
            api('/api/config'),
            api('/api/departments'),
            api('/api/rooms'),
            api('/api/faculty'),
            api('/api/sections'),
            api('/api/courses'),
            api('/api/timetable/status')
        ]);
        state.departments = depts || [];
        state.rooms = rooms;
        state.faculty = fac;
        state.sections = secs;
        state.courses = courses;

        const deptFilter = document.getElementById('dash-dept-filter');
        if (deptFilter) {
            const cur = deptFilter.value;
            deptFilter.innerHTML = '<option value="">All Departments</option>' +
                state.departments.map(d => `<option value="${d.id}">${d.name} (${d.code})</option>`).join('');
            deptFilter.value = cur;
            deptFilter.style.display = state.user?.role === 'admin' ? 'inline-block' : 'none';
        }
        const roomDeptBox = document.getElementById('room-depts-checkboxes');
        if (roomDeptBox) {
            roomDeptBox.innerHTML = state.departments.map(d =>
                `<label class="checkbox-pill"><input type="checkbox" name="room_depts" value="${d.id}"> ${d.code}</label>`
            ).join('');
        }

        if (cfg) {
            state.config = cfg;
            state.workingDays = cfg.working_days || state.workingDays;
            populateConfigForm(cfg);
            try { state.timeSlots = await api('/api/time-slots'); } catch { state.timeSlots = []; }
            renderTimeSlots();
        } else {
            state.config = null;
            state.workingDays = [];
            state.timeSlots = [];
            renderTimeSlots();
        }

        updateApprovalBadge(ttStatus);
        const genSubmitBtn = document.getElementById('btn-gen-submit');
        if (genSubmitBtn) {
            genSubmitBtn.disabled = !(ttStatus.has_timetable && ['draft', 'rejected'].includes(ttStatus.approval_status));
        }
        if (!ttStatus.has_timetable) {
            const genStatusEl = document.getElementById('generate-status');
            if (genStatusEl && !document.querySelector('#generate-status .reason-list')) {
                genStatusEl.style.display = 'none';
                const bp = document.getElementById('gen-breakdown-panel');
                if (bp) bp.style.display = 'none';
                const pl = document.getElementById('gen-progress-log');
                if (pl) pl.style.display = 'none';
            }
        }
        renderRooms();
        renderFaculty();
        renderSections();
        renderCourses();
        populateEntitySelects();

        if (ttStatus.has_timetable && ['admin', 'hod', 'coordinator'].includes(state.user?.role)) {
            try { state.masterAssignments = await api('/api/timetable/master'); } catch { state.masterAssignments = []; }
        } else {
            state.masterAssignments = [];
        }
        setLiveStatus('Synced · Ready', 'ok');
    } catch (e) {
        setLiveStatus('Sync warning', 'err');
    } finally {
        state.isSyncing = false;
    }
}

function updateApprovalBadge(ttStatus) {
    const badge = document.getElementById('header-approval-badge');
    const st = ttStatus.approval_status || 'draft';
    badge.className = `approval-pill approval-${st}`;
    badge.textContent = st.replace('_', ' ');

    // Guard Coordinator Submit buttons when already pending_approval or approved (or no timetable)
    const canSubmit = Boolean(ttStatus.has_timetable && (st === 'draft' || st === 'rejected'));
    const genSubBtn = document.getElementById('btn-gen-submit');
    if (genSubBtn) {
        genSubBtn.disabled = !canSubmit;
        genSubBtn.textContent = st === 'pending_approval'
            ? 'Submitted (Awaiting HOD)'
            : st === 'approved'
                ? 'Approved & Published'
                : 'Submit to HOD for Approval';
    }
    const coordActions = document.getElementById('coord-approval-actions');
    if (coordActions && state.user?.role === 'coordinator') {
        coordActions.style.display = canSubmit ? 'flex' : 'none';
    }
}

// ── Admin / HOD / Coordinator: Dashboard & Approval ─────────
async function loadDashboard() {
    setLiveStatus('Loading analytics...', 'busy');
    try {
        const deptFilter = document.getElementById('dash-dept-filter')?.value || '';
        const q = deptFilter ? `?department_id=${encodeURIComponent(deptFilter)}` : '';
        const [analytics, ttStatus] = await Promise.all([
            api(`/api/analytics${q}`),
            api(`/api/timetable/status${q}`)
        ]);
        updateApprovalBadge(ttStatus);

        document.getElementById('dash-stats').innerHTML = `
            <div class="stat-box"><div class="stat-val">${analytics.room_stats.length}</div><div class="stat-lbl">Rooms &amp; Labs</div></div>
            <div class="stat-box"><div class="stat-val">${analytics.faculty_stats.length}</div><div class="stat-lbl">Faculty</div></div>
            <div class="stat-box"><div class="stat-val">${analytics.sections_count ?? state.sections.length}</div><div class="stat-lbl">Sections</div></div>
            <div class="stat-box"><div class="stat-val">${analytics.total_sessions || 0}</div><div class="stat-lbl">Scheduled Sessions (${analytics.theory_sessions || 0}T / ${analytics.lab_sessions || 0}L)</div></div>
            <div class="stat-box"><div class="stat-val">${analytics.pending_requests}</div><div class="stat-lbl">Pending Requests</div></div>
        `;

        const qCard = document.getElementById('dash-quality-card');
        if (analytics.soft_score) {
            qCard.style.display = 'block';
            document.getElementById('dash-quality-content').innerHTML =
                `<div style="margin-bottom:10px;"><strong>Overall Quality Score: ${analytics.soft_score.total_score}/${analytics.soft_score.max_possible} (${analytics.soft_score.percentage}%)</strong></div>` +
                renderSoftScoreBars(analytics.soft_score);
        } else {
            qCard.style.display = 'none';
        }

        // Load diff since last approved timetable
        const diffCard = document.getElementById('admin-diff-card');
        const diff = await api(`/api/timetable/diff${q}`);
        if (diff.has_previous && (ttStatus.approval_status === 'pending_approval' || ['coordinator', 'hod'].includes(state.user?.role))) {
            diffCard.style.display = 'block';
            if (!diff.changes.length) {
                document.getElementById('admin-diff-content').innerHTML = '<span class="badge badge-approved">No slot changes compared to last approved timetable.</span>';
            } else {
                document.getElementById('admin-diff-content').innerHTML = `
                    <table>
                        <thead><tr><th>Course</th><th>Section / Batch</th><th>Faculty</th><th>Previous Slot</th><th>New Slot</th></tr></thead>
                        <tbody>${diff.changes.map(ch => `
                            <tr>
                                <td><strong>${ch.course_code}</strong> ${ch.course_name}</td>
                                <td>${ch.section_name} (${ch.batch_name})</td>
                                <td>${ch.faculty_name}</td>
                                <td style="color:var(--danger);">${ch.old_slot}</td>
                                <td style="color:var(--success);font-weight:600;">${ch.new_slot}</td>
                            </tr>
                        `).join('')}</tbody>
                    </table>`;
            }
        } else {
            diffCard.style.display = 'none';
        }

        document.getElementById('dash-subtitle').textContent = state.user?.role === 'admin'
            ? 'College-wide resource utilization and cross-department monitoring (read-only).'
            : state.user?.role === 'hod'
                ? `Review ${state.user.department_id} department timetable changes and approve or reject.`
                : 'Monitor schedule status, HOD feedback, pending requests, and resource utilization.';

        document.getElementById('approval-status-desc').innerHTML =
            `Current Timetable Status: <strong style="text-transform:uppercase;">${ttStatus.approval_status.replace('_', ' ')}</strong>` +
            (ttStatus.approval_note ? ` — <span style="color:${ttStatus.approval_status === 'rejected' ? 'var(--danger)' : 'var(--text-secondary)'};font-weight:600;">Note: ${ttStatus.approval_note}</span>` : '');

        const hodCanDecide = Boolean(state.user?.role === 'hod' && ttStatus.has_timetable && ttStatus.approval_status === 'pending_approval');
        const adminAppEl = document.getElementById('admin-approval-actions');
        adminAppEl.style.display = state.user?.role === 'hod' ? 'flex' : 'none';
        adminAppEl.querySelectorAll('button').forEach(b => { b.disabled = !hodCanDecide; });
        const canCoordSubmit = Boolean(ttStatus.has_timetable && ['draft', 'rejected'].includes(ttStatus.approval_status));
        document.getElementById('coord-approval-actions').style.display =
            (state.user?.role === 'coordinator' && canCoordSubmit) ? 'flex' : 'none';

        document.getElementById('room-util-list').innerHTML = analytics.room_stats.map(r => `
            <div style="margin-bottom:10px;">
                <div style="display:flex;justify-content:space-between;font-size:12.5px;">
                    <strong>${r.name}</strong><span>${r.used_slots}/${r.total_slots} slots (${r.utilization_pct}%)</span>
                </div>
                <div class="progress-bar"><div class="progress-fill" style="width:${r.utilization_pct}%;"></div></div>
            </div>
        `).join('') || '<p style="color:var(--text-muted);">No rooms defined.</p>';

        document.getElementById('faculty-util-list').innerHTML = analytics.faculty_stats.map(f => {
            const maxW = f.max_daily_hours * (state.workingDays.length || 5);
            const pct = maxW ? Math.min(100, Math.round((f.weekly_hours / maxW) * 100)) : 0;
            return `
            <div style="margin-bottom:10px;">
                <div style="display:flex;justify-content:space-between;font-size:12.5px;">
                    <strong>${f.name}</strong><span>${f.weekly_hours} hrs/wk</span>
                </div>
                <div class="progress-bar"><div class="progress-fill" style="width:${pct}%;"></div></div>
            </div>`;
        }).join('') || '<p style="color:var(--text-muted);">No faculty defined.</p>';
        setLiveStatus('Analytics updated', 'ok');
    } catch (e) {
        notify(e.message, 'error');
        setLiveStatus('Error loading analytics', 'err');
    }
}

async function adminDecideTimetable(decision) {
    const note = (document.getElementById('approval-note-input').value || '').trim();
    if (decision === 'rejected' && !note) {
        notify('Please enter a rejection reason / feedback note first', 'error');
        document.getElementById('approval-note-input').focus();
        return;
    }
    setLiveStatus(`Updating approval (${decision})...`, 'busy');
    try {
        await api('/api/timetable/approve', { method: 'POST', body: JSON.stringify({ decision, note }) });
        notify(`Timetable ${decision}`);
        await refreshAllData();
        loadDashboard();
    } catch (e) { notify(e.message, 'error'); setLiveStatus('Error', 'err'); }
}

async function coordinatorSubmitApproval() {
    setLiveStatus('Submitting to HOD...', 'busy');
    try {
        await api('/api/timetable/submit-approval', { method: 'POST' });
        notify('Submitted timetable to HOD for approval');
        await refreshAllData();
        loadDashboard();
    } catch (e) { notify(e.message, 'error'); setLiveStatus('Submit failed', 'err'); }
}

async function clearDepartmentData() {
    if (!confirm('Reset all sections, batches, courses, faculty, and generated timetable for your department?')) return;
    setLiveStatus('Resetting department data...', 'busy');
    try {
        await api('/api/clear', { method: 'POST' });
        resetAllUiPanels();
        await refreshAllData();
        loadDashboard();
        loadGenSummary();
        loadVersionHistory();
        loadDemoAccountList();
        notify('Department data reset');
        setLiveStatus('Department data cleared', 'ok');
    } catch (e) { notify(e.message, 'error'); setLiveStatus('Reset failed', 'err'); }
}

// ── Admin: Users & Departments ──────────────────────────────
async function loadUsers() {
    try {
        const users = await api('/api/users');
        document.querySelector('#table-users tbody').innerHTML = users.map(u => `
            <tr>
                <td><strong>${u.username}</strong></td>
                <td>${u.full_name}</td>
                <td><span class="badge badge-theory">${u.role}</span></td>
                <td>${u.department_id || '-'}</td>
                <td>${u.linked_entity_id || '-'}</td>
                <td>${u.id === state.user?.id
                    ? '<span class="badge badge-approved">Current User</span>'
                    : `<button class="btn btn-sm danger" onclick="deleteUser('${u.id}')">Delete</button>`}</td>
            </tr>
        `).join('');
    } catch (e) { notify(e.message, 'error'); }
}

document.getElementById('form-user').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
        await api('/api/users', {
            method: 'POST',
            body: JSON.stringify({
                username: document.getElementById('user_username').value,
                full_name: document.getElementById('user_fullname').value,
                password: document.getElementById('user_password').value,
                role: document.getElementById('user_role').value,
                department_id: document.getElementById('user_dept').value.trim().toUpperCase() || null,
                linked_entity_id: document.getElementById('user_linked').value
            })
        });
        e.target.reset();
        notify('User created');
        loadUsers();
    } catch (err) { notify(err.message, 'error'); }
});

async function loadDepartments() {
    try {
        const depts = await api('/api/departments');
        state.departments = depts;
        document.querySelector('#table-departments tbody').innerHTML = depts.map(d => `
            <tr>
                <td><strong>${d.id}</strong></td>
                <td>${d.code}</td>
                <td>${d.name}</td>
                <td><button class="btn btn-sm danger" onclick="deleteDepartment('${d.id}')">Delete</button></td>
            </tr>
        `).join('');
    } catch (e) { notify(e.message, 'error'); }
}

document.getElementById('form-department').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
        await api('/api/departments', {
            method: 'POST',
            body: JSON.stringify({
                id: document.getElementById('dept_id').value.trim().toUpperCase(),
                name: document.getElementById('dept_name').value.trim(),
                code: document.getElementById('dept_code').value.trim().toUpperCase()
            })
        });
        e.target.reset();
        notify('Department added');
        loadDepartments();
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); }
});

async function deleteDepartment(id) {
    try {
        await api(`/api/departments/${id}`, { method: 'DELETE' });
        notify('Department deleted');
        loadDepartments();
        refreshAllData();
    } catch (e) { notify(e.message, 'error'); }
}

async function deleteUser(id) {
    try {
        await api(`/api/users/${id}`, { method: 'DELETE' });
        notify('User deleted');
        loadUsers();
    } catch (e) { notify(e.message, 'error'); }
}

// ── Coordinator: Config, Demo, CRUD ─────────────────────────
function populateConfigForm(cfg) {
    document.querySelectorAll('input[name="working_days"]').forEach(cb => {
        cb.checked = (cfg.working_days || []).includes(cb.value);
    });
    document.getElementById('start_time').value = cfg.start_time || '09:00';
    document.getElementById('end_time').value = cfg.end_time || '17:00';
    document.getElementById('slot_duration_minutes').value = cfg.slot_duration_minutes || 60;
    document.getElementById('lunch_start').value = cfg.lunch_start || '13:00';
    document.getElementById('lunch_end').value = cfg.lunch_end || '14:00';
    const bc = document.getElementById('breaks-container');
    bc.innerHTML = '';
    (cfg.breaks || []).forEach(b => addBreakRow(b.start_time, b.end_time));
}

function addBreakRow(start = '10:30', end = '10:45') {
    const div = document.createElement('div');
    div.className = 'form-row';
    div.style.marginBottom = '6px';
    div.innerHTML = `
        <input type="time" class="brk-start" value="${start}">
        <input type="time" class="brk-end" value="${end}">
        <button type="button" class="btn btn-sm danger" onclick="this.parentElement.remove()">Remove</button>
    `;
    document.getElementById('breaks-container').appendChild(div);
}
document.getElementById('btn-add-break').addEventListener('click', () => addBreakRow());

document.getElementById('form-config').addEventListener('submit', async (e) => {
    e.preventDefault();
    setLiveStatus('Saving configuration...', 'busy');
    const days = Array.from(document.querySelectorAll('input[name="working_days"]:checked')).map(c => c.value);
    const breaks = Array.from(document.querySelectorAll('#breaks-container .form-row')).map(row => ({
        start_time: row.querySelector('.brk-start').value,
        end_time: row.querySelector('.brk-end').value
    }));
    try {
        await api('/api/config', {
            method: 'POST',
            body: JSON.stringify({
                working_days: days,
                start_time: document.getElementById('start_time').value,
                end_time: document.getElementById('end_time').value,
                slot_duration_minutes: parseInt(document.getElementById('slot_duration_minutes').value),
                lunch_start: document.getElementById('lunch_start').value,
                lunch_end: document.getElementById('lunch_end').value,
                breaks
            })
        });
        notify('Configuration saved');
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); setLiveStatus('Error', 'err'); }
});

function renderTimeSlots() {
    document.getElementById('time-slots-list').innerHTML = state.timeSlots.map(s =>
        `<li>Slot ${s.index + 1}: ${s.start_time} – ${s.end_time}</li>`
    ).join('');
}

function resetAllUiPanels() {
    const hideIds = ['generate-status', 'gen-breakdown-panel', 'validation-report', 'gen-progress-log', 'admin-diff-card', 'dash-quality-card', 'import-preview', 'import-progress'];
    hideIds.forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
    });
    ['gen-progress-log', 'gen-diagnostics', 'gen-score', 'gen-soft-bars', 'gen-how-it-worked', 'val-content', 'admin-diff-content', 'dash-quality-content', 'notif-list'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.innerHTML = '';
    });
    const noteIn = document.getElementById('approval-note-input');
    if (noteIn) noteIn.value = '';
    const dndToggle = document.getElementById('toggle-dnd');
    if (dndToggle) dndToggle.checked = false;
    const deptFilter = document.getElementById('dash-dept-filter');
    if (deptFilter) deptFilter.value = '';
    const nBadge = document.getElementById('notif-badge');
    if (nBadge) { nBadge.style.display = 'none'; nBadge.textContent = '0'; }
    ['excel-file', 'rooms-excel-file'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    const vc = document.getElementById('view-content');
    if (vc) vc.innerHTML = '<div class="empty-state">No timetable generated yet.</div>';
    const flc = document.getElementById('free-labs-cards');
    if (flc) flc.innerHTML = '';
    const flm = document.getElementById('free-labs-matrix');
    if (flm) flm.innerHTML = '';
    const tv = document.querySelector('#table-versions tbody');
    if (tv) tv.innerHTML = '<tr><td colspan="5">No saved versions yet.</td></tr>';
}

document.getElementById('btn-load-demo').addEventListener('click', async () => {
    const scenario = document.getElementById('demo-scenario-select').value;
    setLiveStatus(`Loading '${scenario}' dataset...`, 'busy');
    try {
        await api('/api/load-demo', { method: 'POST', body: JSON.stringify({ scenario }) });
        resetAllUiPanels();
        await refreshAllData();
        loadGenSummary();
        loadDemoAccountList();
        notify(`Loaded '${scenario}' demo dataset`);
    } catch (e) { notify(e.message, 'error'); setLiveStatus('Load failed', 'err'); }
});

document.getElementById('btn-clear-data').addEventListener('click', async () => {
    if (!confirm('Reset all academic data and generated timetables?')) return;
    setLiveStatus('Resetting database...', 'busy');
    try {
        await api('/api/clear', { method: 'POST' });
        state.masterAssignments = [];
        state.timeSlots = [];
        state.config = null;
        document.getElementById('time-slots-list').innerHTML = '';
        resetAllUiPanels();
        await refreshAllData();
        loadGenSummary();
        loadVersionHistory();
        loadDemoAccountList();
        notify('All data cleared');
    } catch (e) { notify(e.message, 'error'); }
});

let editingRoomId = null;

function renderRooms() {
    document.querySelector('#table-rooms tbody').innerHTML = state.rooms.map(r => {
        const deptsBadge = r.is_shared
            ? '<span class="badge badge-approved">Shared (All)</span>'
            : ((r.assigned_departments || []).map(d => `<span class="badge badge-theory">${d}</span>`).join(' ') || '<span style="color:var(--text-muted);">Unassigned</span>');
        return `
        <tr>
            <td><strong>${r.id}</strong></td><td>${r.name}</td>
            <td><span class="badge ${r.room_type === 'LAB' ? 'badge-lab' : 'badge-theory'}">${r.room_type}</span></td>
            <td>${r.capacity || '-'}</td><td>${deptsBadge}</td>
            <td class="actions">
                <button class="btn btn-sm" onclick="editRoom('${r.id}')">Edit</button>
                <button class="btn btn-sm danger" onclick="delEntity('/api/rooms/${r.id}')">Delete</button>
            </td>
        </tr>`;
    }).join('');
}

function editRoom(id) {
    const r = state.rooms.find(x => x.id === id);
    if (!r) return;
    editingRoomId = id;
    document.getElementById('room_id').value = r.id;
    document.getElementById('room_id').disabled = true;
    document.getElementById('room_name').value = r.name;
    document.getElementById('room_type').value = r.room_type;
    document.getElementById('room_capacity').value = r.capacity || '';
    document.getElementById('room_category').value = r.category || '';
    document.getElementById('room_is_shared').checked = Boolean(r.is_shared);
    document.querySelectorAll('input[name="room_depts"]').forEach(cb => {
        cb.checked = (r.assigned_departments || []).includes(cb.value);
    });
    document.getElementById('room-form-title').textContent = `Edit Room (${r.id})`;
    document.getElementById('btn-room-submit').textContent = 'Save Room';
    document.getElementById('btn-room-cancel').style.display = 'inline-flex';
}

function cancelRoomEdit() {
    editingRoomId = null;
    document.getElementById('form-room').reset();
    document.getElementById('room_id').disabled = false;
    document.getElementById('room-form-title').textContent = 'Add Room';
    document.getElementById('btn-room-submit').textContent = 'Add Room';
    document.getElementById('btn-room-cancel').style.display = 'none';
}

document.getElementById('form-room').addEventListener('submit', async (e) => {
    e.preventDefault();
    const assignedDepts = Array.from(document.querySelectorAll('input[name="room_depts"]:checked')).map(cb => cb.value);
    const payload = {
        id: document.getElementById('room_id').value,
        name: document.getElementById('room_name').value,
        room_type: document.getElementById('room_type').value,
        capacity: document.getElementById('room_capacity').value || null,
        category: document.getElementById('room_category').value || null,
        is_shared: document.getElementById('room_is_shared').checked,
        assigned_departments: assignedDepts
    };
    try {
        if (editingRoomId) {
            await api(`/api/rooms/${editingRoomId}`, { method: 'PUT', body: JSON.stringify(payload) });
            notify('Room updated');
            cancelRoomEdit();
        } else {
            await api('/api/rooms', { method: 'POST', body: JSON.stringify(payload) });
            e.target.reset();
            notify('Room added');
        }
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); }
});

async function importRoomsExcel() {
    const inp = document.getElementById('rooms-excel-file');
    const file = inp?.files?.[0];
    if (!file) return notify('Select a Rooms .xlsx file first', 'error');
    const fd = new FormData();
    fd.append('file', file);
    setLiveStatus('Importing rooms...', 'busy');
    try {
        const res = await fetch('/api/rooms/import-excel', { method: 'POST', body: fd });
        const data = await res.json();
        if (!res.ok) {
            const msg = data.details ? `${data.error}: ${data.details.join('; ')}` : (data.error || 'Import failed');
            throw new Error(msg);
        }
        inp.value = '';
        notify(data.message || `Imported ${data.count} rooms`);
        await refreshAllData();
        setLiveStatus('Rooms imported', 'ok');
    } catch (e) {
        notify(e.message, 'error');
        setLiveStatus('Rooms import failed', 'err');
    }
}

function renderFaculty() {
    document.querySelector('#table-faculty tbody').innerHTML = state.faculty.map(f => `
        <tr>
            <td><strong>${f.id}</strong></td><td>${f.name}</td>
            <td>${f.department_id || '-'} ${f.is_shared ? '<span class="badge badge-approved">Shared</span>' : ''}</td>
            <td>${f.max_daily_hours}h / ${f.max_consecutive_hours}h</td>
            <td>${(f.unavailable_slots || []).length} blocked</td>
            <td>${(f.preferred_slots || []).length} preferred</td>
            <td><button class="btn btn-sm danger" onclick="delEntity('/api/faculty/${f.id}')">Delete</button></td>
        </tr>
    `).join('');
}

document.getElementById('form-faculty').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
        await api('/api/faculty', {
            method: 'POST',
            body: JSON.stringify({
                id: document.getElementById('faculty_id').value,
                name: document.getElementById('faculty_name').value,
                max_daily_hours: parseInt(document.getElementById('faculty_max_daily').value || 5),
                max_consecutive_hours: parseInt(document.getElementById('faculty_max_cons').value || 3),
                is_shared: document.getElementById('faculty_is_shared').checked
            })
        });
        e.target.reset();
        notify('Faculty added');
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); }
});

function renderSections() {
    document.querySelector('#table-sections tbody').innerHTML = state.sections.map(s => `
        <tr>
            <td><strong>${s.id}</strong></td><td>${s.name}</td><td>Sem ${s.semester}</td><td>${s.division}</td>
            <td>${s.strength || '-'}</td><td>${s.home_room_id || '-'}</td>
            <td>${(s.batches || []).map(b => `<span class="badge badge-lab">${b.name}</span>`).join(' ')}</td>
            <td><button class="btn btn-sm danger" onclick="delEntity('/api/sections/${s.id}')">Delete</button></td>
        </tr>
    `).join('');
}

document.getElementById('form-section').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
        await api('/api/sections', {
            method: 'POST',
            body: JSON.stringify({
                id: document.getElementById('section_id').value,
                name: document.getElementById('section_name').value,
                semester: parseInt(document.getElementById('section_semester').value),
                division: document.getElementById('section_division').value,
                strength: document.getElementById('section_strength').value || null,
                home_room_id: document.getElementById('section_home_room_id').value || null
            })
        });
        e.target.reset();
        notify('Section added');
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); }
});

document.getElementById('form-batch').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
        await api('/api/batches', {
            method: 'POST',
            body: JSON.stringify({
                id: document.getElementById('batch_id').value,
                name: document.getElementById('batch_name').value,
                section_id: document.getElementById('batch_section').value,
                strength: document.getElementById('batch_strength').value
            })
        });
        e.target.reset();
        notify('Batch added');
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); }
});

let editingCourseId = null;

function renderCourses() {
    const facMap = Object.fromEntries(state.faculty.map(f => [f.id, f.name]));
    document.querySelector('#table-courses tbody').innerHTML = state.courses.map(c => {
        const cat = c.course_category || 'REGULAR';
        const catTag = cat === 'DIPLOMA_BRIDGE'
            ? `<span class="badge badge-pending">DIP</span>`
            : cat === 'ELECTIVE'
                ? `<span class="badge badge-approved">ELEC${c.sync_group_id ? ':' + c.sync_group_id : ''}</span>`
                : '';
        const secDisplay = (cat !== 'REGULAR' && (c.linked_section_ids || []).length > 1)
            ? `${c.linked_section_ids.join(', ')}${c.student_count ? ` (${c.student_count})` : ''}`
            : `${c.section_id}${c.student_count ? ` (${c.student_count})` : ''}`;
        const splitBtn = (cat !== 'REGULAR' && (c.student_count || 0) > 60)
            ? `<button class="btn btn-sm" onclick="splitCourse('${c.id}')" title="Split into 2 batches">Split</button>`
            : '';
        const priFac = (c.faculty_ids || []).map(id => facMap[id] || id).join(', ');
        const asstFac = (c.assistant_faculty_ids || []).map(id => facMap[id] || id).join(', ');
        const facDisplay = asstFac ? `${priFac} <small style="color:var(--text-muted);">(+ ${asstFac})</small>` : priFac;
        return `
        <tr>
            <td title="${c.id}"><strong>${c.code}</strong> ${catTag}</td><td>${c.name}</td><td>${secDisplay}</td>
            <td>${c.l}-${c.t}-${c.p}</td>
            <td>${c.contact_hours || 1}h</td>
            <td>${(c.lab_batches || []).join(', ') || 'ALL'}</td>
            <td>${facDisplay}</td>
            <td><span class="badge ${c.room_type === 'LAB' ? 'badge-lab' : 'badge-theory'}">${c.room_type === 'LAB' ? 'LAB' : 'THEORY'}</span></td>
            <td class="actions">
                ${splitBtn}
                <button class="btn btn-sm" onclick="editCourse('${c.id}')">Edit</button>
                <button class="btn btn-sm danger" onclick="delEntity('/api/courses/${c.id}')">Delete</button>
            </td>
        </tr>`;
    }).join('');
}

function toggleCourseCategoryFields() {
    const cat = document.getElementById('course_category')?.value || 'REGULAR';
    const showCohort = cat !== 'REGULAR';
    const sgWrap = document.getElementById('wrap-sync-group');
    if (sgWrap) sgWrap.style.display = cat === 'ELECTIVE' ? 'block' : 'none';
    ['wrap-student-count', 'wrap-linked-sections'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = showCohort ? 'block' : 'none';
    });
}
document.getElementById('course_category')?.addEventListener('change', toggleCourseCategoryFields);

async function splitCourse(id) {
    try {
        await api(`/api/courses/${id}/split`, { method: 'POST' });
        notify('Course split into 2 batches');
        refreshAllData();
    } catch (e) { notify(e.message, 'error'); }
}

function editCourse(id) {
    const c = state.courses.find(x => x.id === id);
    if (!c) return;
    editingCourseId = id;
    document.getElementById('course_id').value = c.id;
    document.getElementById('course_id').disabled = true;
    document.getElementById('course_name').value = c.name;
    document.getElementById('course_code').value = c.code;
    document.getElementById('course_section').value = c.section_id;
    document.getElementById('course_section').dispatchEvent(new Event('change'));
    document.getElementById('course_l').value = c.l;
    document.getElementById('course_t').value = c.t;
    document.getElementById('course_p').value = c.p;
    const chEl = document.getElementById('course_contact_hours');
    if (chEl) chEl.value = c.contact_hours || 1;
    document.getElementById('course_faculty').value = (c.faculty_ids || [])[0] || '';
    const asstSel = document.getElementById('course_asst_faculty');
    if (asstSel) {
        Array.from(asstSel.options).forEach(o => {
            o.selected = (c.assistant_faculty_ids || []).includes(o.value);
        });
    }
    document.getElementById('course_room_type').value = c.room_type;
    document.getElementById('course_room_type').dispatchEvent(new Event('change'));
    document.getElementById('course_required_room').value = c.required_room_id || '';
    document.getElementById('course_category').value = c.course_category || 'REGULAR';
    toggleCourseCategoryFields();
    document.getElementById('course_sync_group').value = c.sync_group_id || '';
    document.getElementById('course_student_count').value = c.student_count || '';
    Array.from(document.getElementById('course_linked_sections').options).forEach(o => {
        o.selected = (c.linked_section_ids || []).includes(o.value);
    });
    Array.from(document.getElementById('course_lab_batches').options).forEach(o => {
        o.selected = (c.lab_batches || []).includes(o.value);
    });
    document.getElementById('btn-course-submit').textContent = 'Save Course';
    document.getElementById('btn-course-cancel').style.display = 'inline-flex';
}

function cancelCourseEdit() {
    editingCourseId = null;
    document.getElementById('form-course').reset();
    toggleCourseCategoryFields();
    document.getElementById('course_id').disabled = false;
    document.getElementById('btn-course-submit').textContent = 'Add Course';
    document.getElementById('btn-course-cancel').style.display = 'none';
}

async function cloneSectionCourses() {
    const from_section_id = document.getElementById('clone_from_section').value;
    const to_section_id = document.getElementById('clone_to_section').value;
    if (!from_section_id || !to_section_id || from_section_id === to_section_id) {
        return notify('Select two distinct sections to clone courses', 'error');
    }
    try {
        const res = await api('/api/courses/clone', {
            method: 'POST',
            body: JSON.stringify({ from_section_id, to_section_id })
        });
        notify(`Cloned ${res.cloned} courses from ${from_section_id} to ${to_section_id}`);
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); }
}

document.getElementById('course_room_type').addEventListener('change', (e) => {
    document.getElementById('course_lab_batches').style.display = e.target.value === 'LAB' ? 'block' : 'none';
});
document.getElementById('course_section').addEventListener('change', (e) => {
    const sec = state.sections.find(s => s.id === e.target.value);
    document.getElementById('course_lab_batches').innerHTML =
        (sec?.batches || []).map(b => `<option value="${b.id}">${b.name}</option>`).join('');
});

document.getElementById('form-course').addEventListener('submit', async (e) => {
    e.preventDefault();
    const batches = Array.from(document.getElementById('course_lab_batches').selectedOptions).map(o => o.value);
    const asstFacs = Array.from(document.getElementById('course_asst_faculty')?.selectedOptions || []).map(o => o.value);
    const cat = document.getElementById('course_category')?.value || 'REGULAR';
    const linkedSecs = Array.from(document.getElementById('course_linked_sections')?.selectedOptions || []).map(o => o.value);
    const syncGrp = document.getElementById('course_sync_group')?.value.trim() || null;
    const stuCnt = document.getElementById('course_student_count')?.value;
    const contactHrs = parseInt(document.getElementById('course_contact_hours')?.value || '1', 10);
    const lVal = parseFloat(document.getElementById('course_l').value || 0);
    const tVal = parseFloat(document.getElementById('course_t').value || 0);
    const pVal = parseFloat(document.getElementById('course_p').value || 0);
    if ((lVal + tVal) > 0 && contactHrs > 1 && ((lVal + tVal) % contactHrs !== 0)) {
        return notify(`Contact hours (${contactHrs}) must evenly divide L+T (${lVal + tVal})`, 'error');
    }
    if ((lVal + tVal) === 0 && pVal > 0 && contactHrs > 1 && (pVal % contactHrs !== 0)) {
        return notify(`Contact hours (${contactHrs}) must evenly divide P (${pVal})`, 'error');
    }
    const payload = {
        id: document.getElementById('course_id').value,
        name: document.getElementById('course_name').value,
        code: document.getElementById('course_code').value,
        section_id: document.getElementById('course_section').value,
        l: lVal,
        t: tVal,
        p: pVal,
        contact_hours: contactHrs,
        faculty_ids: [document.getElementById('course_faculty').value],
        assistant_faculty_ids: asstFacs,
        room_type: document.getElementById('course_room_type').value,
        required_room_id: document.getElementById('course_required_room').value || null,
        lab_batches: batches,
        course_category: cat,
        linked_section_ids: linkedSecs.length ? linkedSecs : [document.getElementById('course_section').value],
        sync_group_id: syncGrp,
        student_count: stuCnt ? parseInt(stuCnt) : null
    };
    try {
        if (editingCourseId) {
            await api(`/api/courses/${editingCourseId}`, { method: 'PUT', body: JSON.stringify(payload) });
            notify('Course updated');
            cancelCourseEdit();
        } else {
            await api('/api/courses', { method: 'POST', body: JSON.stringify(payload) });
            e.target.reset();
            notify('Course added');
        }
        refreshAllData();
    } catch (err) { notify(err.message, 'error'); }
});

async function delEntity(url) {
    try {
        await api(url, { method: 'DELETE' });
        notify('Deleted');
        refreshAllData();
    } catch (e) { notify(e.message, 'error'); }
}

function populateEntitySelects() {
    const roomOpts = state.rooms.map(r => `<option value="${r.id}">${r.name} (${r.room_type})</option>`).join('');
    document.getElementById('section_home_room_id').innerHTML = '<option value="">Home Room (Optional)</option>' + roomOpts;
    document.getElementById('course_required_room').innerHTML = '<option value="">Required Room (Opt)</option>' + roomOpts;

    const secOpts = state.sections.map(s => `<option value="${s.id}">${s.name} (Sem ${s.semester})</option>`).join('');
    document.getElementById('batch_section').innerHTML = '<option value="">Select Section</option>' + secOpts;
    document.getElementById('course_section').innerHTML = '<option value="">Select Section</option>' + secOpts;
    const linkedSel = document.getElementById('course_linked_sections');
    if (linkedSel) linkedSel.innerHTML = secOpts;
    const cloneFrom = document.getElementById('clone_from_section');
    const cloneTo = document.getElementById('clone_to_section');
    if (cloneFrom) cloneFrom.innerHTML = '<option value="">From Section</option>' + secOpts;
    if (cloneTo) cloneTo.innerHTML = '<option value="">To Section</option>' + secOpts;

    const facOpts = state.faculty.map(f => `<option value="${f.id}">${f.name} (${f.id})</option>`).join('');
    document.getElementById('course_faculty').innerHTML = '<option value="">Primary Faculty</option>' + facOpts;
    const asstFacSel = document.getElementById('course_asst_faculty');
    if (asstFacSel) asstFacSel.innerHTML = facOpts;
    document.getElementById('avail-faculty-select').innerHTML = facOpts;
    document.getElementById('req_faculty_id').innerHTML = facOpts;
}

// ── Excel Import with Live Progress ─────────────────────────
function addLogStep(container, text, cls = 'active') {
    const div = document.createElement('div');
    div.className = `progress-step ${cls}`;
    const clean = text.replace(/^\s*•\s*/, '');
    div.textContent = cls === 'active' ? `• ${clean}` : clean;
    container.appendChild(div);
    return div;
}

document.getElementById('btn-preview-import').addEventListener('click', async () => {
    const file = document.getElementById('excel-file').files[0];
    if (!file) {
        document.getElementById('import-preview').style.display = 'block';
        document.getElementById('preview-errors').innerHTML =
            '<ul class="reason-list"><li>Please select an Excel (.xlsx) file first.</li></ul>';
        document.getElementById('btn-import-excel').style.display = 'none';
        return notify('Select an .xlsx file first', 'error');
    }
    const prog = document.getElementById('import-progress');
    prog.style.display = 'block';
    prog.innerHTML = '';
    setLiveStatus('Validating Excel workbook...', 'busy');
    const s1 = addLogStep(prog, 'Reading & validating sheets (Faculty, Rooms, Sections, Batches, Courses)...');

    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch('/api/import-excel?preview=true', { method: 'POST', body: fd });
    const data = await res.json();
    document.getElementById('import-preview').style.display = 'block';
    if (!res.ok) {
        s1.className = 'progress-step error';
        s1.textContent = '✗ Excel validation failed';
        document.getElementById('preview-errors').innerHTML =
            `<ul class="reason-list">${(data.details || [data.error]).map(e => `<li>${e}</li>`).join('')}</ul>`;
        document.getElementById('btn-import-excel').style.display = 'none';
        setLiveStatus('Excel validation error', 'err');
    } else {
        s1.className = 'progress-step done';
        s1.textContent = '✓ Excel workbook validated cleanly';
        document.getElementById('preview-errors').textContent = '';
        document.getElementById('preview-counts').innerHTML = Object.entries(data.counts).map(([k, v]) => `<span class="badge badge-lab">${k}: ${v}</span>`).join(' ');
        document.getElementById('btn-import-excel').style.display = 'inline-flex';
        setLiveStatus('Excel validated · Ready to import', 'ok');
    }
});

document.getElementById('btn-import-excel').addEventListener('click', async () => {
    const file = document.getElementById('excel-file').files[0];
    const prog = document.getElementById('import-progress');
    setLiveStatus('Importing Excel into SQLite...', 'busy');
    const s2 = addLogStep(prog, 'Writing validated entities to SQLite...');
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch('/api/import-excel', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) {
        s2.className = 'progress-step error';
        s2.textContent = `✗ Import failed: ${data.error}`;
        setLiveStatus('Import failed', 'err');
        return notify(data.error, 'error');
    }
    s2.className = 'progress-step done';
    s2.textContent = '✓ Imported to SQLite! You can now go to Generate Timetable.';
    notify('Excel imported to SQLite');
    resetAllUiPanels();
    await refreshAllData();
    loadGenSummary();
    loadDemoAccountList();
});

function renderSoftScoreBars(softScore) {
    if (!softScore || !softScore.details) return '';
    return Object.entries(softScore.details).map(([k, v]) => {
        const pct = v.max ? Math.round((v.score / v.max) * 100) : 0;
        const label = k.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
        return `
        <div style="margin-bottom:8px;">
            <div style="display:flex;justify-content:space-between;font-size:12px;">
                <strong>${label}</strong><span>${v.score}/${v.max} (${pct}%)</span>
            </div>
            <div class="progress-bar"><div class="progress-fill" style="width:${pct}%;"></div></div>
            <div style="font-size:11px;color:var(--text-muted);">${v.description}</div>
        </div>`;
    }).join('');
}

function renderGenerationBreakdown(softScore, stats) {
    const panel = document.getElementById('gen-breakdown-panel');
    if (!panel) return;
    panel.style.display = 'grid';
    document.getElementById('gen-soft-bars').innerHTML = renderSoftScoreBars(softScore);
    const total = stats?.total_sessions ?? state.masterAssignments.length;
    const labs = state.masterAssignments.filter(a => a.course_type === 'LAB').length;
    const theory = total - labs;
    document.getElementById('gen-how-it-worked').innerHTML = `
        <div class="progress-step done">1. Decomposed ${state.courses.length} courses into ${total} sessions (${theory} Theory, ${labs} Lab).</div>
        <div class="progress-step done">2. Sorted multi-slot Labs first, then applied Minimum Remaining Values (MRV) ordering.</div>
        <div class="progress-step done">3. Pruned invalid slots via Forward Checking (Room, Faculty, Section, Batch, Unavailability).</div>
        <div class="progress-step done">4. Ranked candidate slots using soft-constraint heuristics (gaps, spread, preferences).</div>
        <div style="margin-top:10px;padding:10px;background:var(--surface-alt);border-radius:6px;font-size:12.5px;">
            <strong>Solver Stats:</strong> ${stats ? `${stats.time_ms}ms · ${stats.backtracks} backtracks · Evaluated ${stats.candidates_evaluated || 1} candidate schedule(s) for max quality` : 'Restored from SQLite'} · <strong>0 Hard Conflicts</strong>
        </div>
    `;
}

// ── Generate Timetable (Best vs Multiple Top-5) & Version History ──
async function loadGenSummary() {
    try {
        const s = await api('/api/summary');
        const statsEl = document.getElementById('gen-summary-stats');
        const warnEl = document.getElementById('gen-summary-warnings');
        if (!statsEl) return;
        statsEl.innerHTML = `
            <div class="stat-box"><div class="stat-val">${s.working_days.length}d · ${s.slots_per_day}/d</div><div class="stat-lbl">${s.working_days.join(', ') || 'No days'}</div></div>
            <div class="stat-box"><div class="stat-val">${s.sections} / ${s.batches}</div><div class="stat-lbl">Sections / Batches</div></div>
            <div class="stat-box"><div class="stat-val">${s.theory_rooms}T · ${s.lab_rooms}L</div><div class="stat-lbl">Theory / Lab Rooms</div></div>
            <div class="stat-box"><div class="stat-val">${s.theory_slots_needed} slots</div><div class="stat-lbl">Theory Demand (${s.theory_sessions_per_week} sess)</div></div>
            <div class="stat-box"><div class="stat-val">${s.lab_sessions_per_week} labs</div><div class="stat-lbl">${s.lab_slots_needed} slots · ${s.total_lab_blocks} half-day blocks (${s.blocks_per_room}/lab)</div></div>
        `;
        warnEl.innerHTML = (s.warnings && s.warnings.length)
            ? `<div style="padding:10px 12px;background:var(--warning-light);border:1px solid var(--warning-border);border-radius:6px;color:var(--warning);font-size:12.5px;">
                <strong>Pre-Check Warnings:</strong><ul style="margin:4px 0 0 18px;">${s.warnings.map(w => `<li>${w}</li>`).join('')}</ul>
               </div>`
            : (!s.working_days.length || s.slots_per_day === 0)
                ? `<span class="badge badge-pending">Configure Working Hours or Load Sample Data to begin.</span>`
                : `<span class="badge badge-approved">Capacity looks healthy (${s.working_days.length} working days, ${s.total_lab_blocks} lab blocks)</span>`;
    } catch { /* ignore */ }
}

async function runGenerate() {
    const btnBest = document.getElementById('btn-generate');
    const log = document.getElementById('gen-progress-log');
    const card = document.getElementById('generate-status');
    btnBest.disabled = true;
    card.style.display = 'none';
    log.style.display = 'block';
    log.innerHTML = '';

    setLiveStatus('Generating best timetable...', 'busy');
    const st1 = addLogStep(log, 'Step 1/4: Checking configuration & time slots...');
    await new Promise(r => setTimeout(r, 120));
    st1.className = 'progress-step done'; st1.textContent = '✓ Step 1/4: Configuration & time slots verified';

    const st2 = addLogStep(log, `Step 2/4: Loading ${state.rooms.length} rooms, ${state.faculty.length} faculty, ${state.sections.length} sections, ${state.courses.length} courses & custom rules...`);
    await new Promise(r => setTimeout(r, 120));
    st2.className = 'progress-step done'; st2.textContent = `✓ Step 2/4: Loaded ${state.courses.length} courses & constraints`;

    const st3 = addLogStep(log, 'Step 3/4: Running Multi-Start CSP Solver for Highest Quality Score...');

    try {
        const res = await api('/api/generate', { method: 'POST', body: JSON.stringify({}) });
        card.style.display = 'block';

        if (res.status === 'success') {
            st3.className = 'progress-step done';
            st3.textContent = `✓ Step 3/4: Solved ${res.stats.total_sessions} sessions in ${res.stats.time_ms}ms (Best of ${res.stats.candidates_evaluated || 1} candidate(s))`;
            addLogStep(log, '✓ Step 4/4: Saved active schedule & version snapshot to SQLite', 'done');

            document.getElementById('gen-status-text').textContent = `Schedule Generated (${res.stats.total_sessions} sessions · ${res.stats.time_ms}ms)`;
            document.getElementById('gen-score').innerHTML = res.soft_score
                ? `<strong>Active Quality Score:</strong> ${res.soft_score.total_score}/${res.soft_score.max_possible} (${res.soft_score.percentage}%)`
                : '';
            document.getElementById('gen-diagnostics').innerHTML = '<span class="badge badge-approved">0 Hard Conflicts</span>';
            notify('Best timetable generated');
            setLiveStatus('Timetable generated', 'ok');
            await refreshAllData();
            renderGenerationBreakdown(res.soft_score, res.stats);
            loadVersionHistory();
        } else {
            const genSubmitBtn = document.getElementById('btn-gen-submit');
            if (genSubmitBtn) genSubmitBtn.disabled = true;
            document.getElementById('gen-breakdown-panel').style.display = 'none';
            st3.className = 'progress-step error';
            st3.textContent = '✗ Step 3/4: No feasible conflict-free schedule found';
            document.getElementById('gen-status-text').textContent = 'Generation Failed — Detailed Reasons';
            document.getElementById('gen-score').textContent = '';
            const reasons = res.reasons && res.reasons.length ? res.reasons : [res.diagnostics || res.message];
            document.getElementById('gen-diagnostics').innerHTML = `
                <p style="margin:0 0 6px 0;font-weight:600;">Fix the following issue(s) and try again:</p>
                <ul class="reason-list">${reasons.map(r => `<li>${r}</li>`).join('')}</ul>
            `;
            notify('Timetable generation infeasible — see detailed reasons', 'error');
            setLiveStatus('Generation failed', 'err');
        }
    } catch (e) {
        const genSubmitBtn = document.getElementById('btn-gen-submit');
        if (genSubmitBtn) genSubmitBtn.disabled = true;
        st3.className = 'progress-step error';
        st3.textContent = `✗ Error: ${e.message}`;
        notify(e.message, 'error');
        setLiveStatus('Generation error', 'err');
    } finally {
        btnBest.disabled = false;
    }
}

async function loadVersionHistory() {
    if (!['coordinator', 'admin'].includes(state.user?.role)) return;
    try {
        const vers = await api('/api/timetable/versions');
        document.querySelector('#table-versions tbody').innerHTML = vers.map(v => `
            <tr>
                <td><strong>${v.label}</strong></td>
                <td><span class="badge badge-lab">${v.score_pct}%</span></td>
                <td>${v.total_sessions}</td>
                <td>${v.created_at.replace('T', ' ')}</td>
                <td class="actions">
                    <button class="btn btn-sm primary" onclick="restoreVersion('${v.id}')">Restore</button>
                    <button class="btn btn-sm danger" onclick="deleteVersion('${v.id}')">Delete</button>
                </td>
            </tr>
        `).join('') || '<tr><td colspan="5">No saved versions yet.</td></tr>';
    } catch { /* ignore */ }
}

async function restoreVersion(vid) {
    setLiveStatus('Restoring version...', 'busy');
    try {
        const res = await api(`/api/timetable/versions/${vid}/restore`, { method: 'POST' });
        notify(`Restored version (${res.soft_score.percentage}%)`);
        await refreshAllData();
        renderGenerationBreakdown(res.soft_score, null);
    } catch (e) { notify(e.message, 'error'); }
}

async function deleteVersion(vid) {
    try {
        await api(`/api/timetable/versions/${vid}`, { method: 'DELETE' });
        notify('Version removed');
        loadVersionHistory();
    } catch (e) { notify(e.message, 'error'); }
}

document.getElementById('btn-validate').addEventListener('click', async () => {
    try {
        const res = await api('/api/validation');
        document.getElementById('validation-report').style.display = 'block';
        document.getElementById('val-content').innerHTML = res.valid
            ? '<span class="badge badge-approved">0 Conflicts — Valid Schedule</span>'
            : res.conflicts.map(c => `<div style="color:var(--danger);">${c}</div>`).join('');
    } catch (e) { notify(e.message, 'error'); }
});

// ── Coordinator: Constraints (Hard vs Soft) ─────────────────
async function loadConstraintsTab() {
    setLiveStatus('Loading constraints...', 'busy');
    try {
        const data = await api('/api/constraints');
        document.querySelector('#table-hard-constraints tbody').innerHTML = data.hard_constraints.map(c => {
            const isHard = c.status.startsWith('Always') || c.status.startsWith('Hard');
            const toggleHtml = c.toggle_key
                ? `<label class="checkbox-pill"><input type="checkbox" ${c.enabled ? 'checked' : ''} onchange="toggleConstraint('${c.toggle_key}', this.checked)"> Enforce Hard</label>`
                : '<span style="color:var(--text-muted);font-size:12px;">Mandatory</span>';
            return `
            <tr>
                <td><strong>${c.name}</strong></td>
                <td><span class="badge ${isHard ? 'badge-rejected' : 'badge-pending'}">${c.status}</span></td>
                <td>${c.description}</td>
                <td>${toggleHtml}</td>
            </tr>`;
        }).join('');

        document.querySelector('#table-soft-constraints tbody').innerHTML = data.soft_constraints.map(c => `
            <tr>
                <td><strong>${c.name}</strong></td>
                <td><span class="badge badge-lab">${c.weight}</span></td>
                <td>${c.description}</td>
            </tr>
        `).join('');
        setLiveStatus('Constraints loaded', 'ok');
    } catch (e) { notify(e.message, 'error'); setLiveStatus('Error', 'err'); }
}

async function toggleConstraint(key, val) {
    try {
        const current = await api('/api/constraints');
        const settings = { ...current.settings, [key]: val };
        await api('/api/constraints', { method: 'POST', body: JSON.stringify(settings) });
        notify('Constraint mode updated');
        loadConstraintsTab();
    } catch (e) { notify(e.message, 'error'); }
}

// ── Availability & Teacher Requests ─────────────────────────
async function loadRequestsTab() {
    const isFaculty = state.user?.role === 'faculty';
    const isCoord = state.user?.role === 'coordinator';
    document.getElementById('submit-request-card').style.display = isFaculty ? 'block' : 'none';
    const reqSub = document.getElementById('requests-subtitle');
    if (reqSub) {
        reqSub.textContent = isCoord
            ? 'Manage faculty availability matrices and approve or reject incoming teacher requests.'
            : 'Click slots to mark Unavailable/Preferred or send schedule requests to the Coordinator.';
    }

    const availSel = document.getElementById('avail-faculty-select');
    const reqSel = document.getElementById('req_faculty_id');
    if (isFaculty && state.user.linked_entity_id) {
        const selfFac = state.faculty.find(f => f.id === state.user.linked_entity_id);
        const selfOpt = `<option value="${state.user.linked_entity_id}">${selfFac ? selfFac.name : state.user.full_name} (${state.user.linked_entity_id})</option>`;
        availSel.innerHTML = selfOpt;
        reqSel.innerHTML = selfOpt;
        availSel.value = state.user.linked_entity_id;
        reqSel.value = state.user.linked_entity_id;
        availSel.disabled = true;
        reqSel.disabled = true;
    } else {
        const facOpts = state.faculty.map(f => `<option value="${f.id}">${f.name} (${f.id})</option>`).join('');
        availSel.innerHTML = facOpts;
        reqSel.innerHTML = facOpts;
        availSel.disabled = false;
        reqSel.disabled = false;
    }

    document.getElementById('req_slot').innerHTML = '<option value="ALL">All Day</option>' +
        state.timeSlots.map(s => `<option value="${s.index}">Slot ${s.index + 1} (${s.start_time}-${s.end_time})</option>`).join('');

    renderAvailabilityMatrix();
    const reqs = await api('/api/requests');
    document.querySelector('#table-requests tbody').innerHTML = reqs.map(r => {
        let act = r.coordinator_note || '-';
        if (isCoord && r.status === 'pending') {
            act = `
                <button class="btn btn-sm success" onclick="decideRequest('${r.id}','approved')">Approve</button>
                <button class="btn btn-sm danger" onclick="decideRequest('${r.id}','rejected')">Reject</button>
            `;
        } else if (isFaculty) {
            act = `<button class="btn btn-sm danger" onclick="deleteTeacherRequest('${r.id}')">Delete</button>`;
        }
        return `
        <tr>
            <td><strong>${r.faculty_name}</strong></td>
            <td>${r.request_type}</td>
            <td>${r.day} ${r.slot_index === null ? '(All Day)' : `Slot ${r.slot_index + 1}`}</td>
            <td>${r.reason}</td>
            <td><span class="badge badge-${r.status}">${r.status}</span></td>
            <td>${act}</td>
        </tr>`;
    }).join('') || '<tr><td colspan="6">No requests yet.</td></tr>';
}

async function deleteTeacherRequest(id) {
    try {
        await api(`/api/requests/${id}`, { method: 'DELETE' });
        notify('Request deleted');
        loadRequestsTab();
    } catch (e) { notify(e.message, 'error'); }
}

document.getElementById('avail-faculty-select').addEventListener('change', renderAvailabilityMatrix);

function renderAvailabilityMatrix() {
    const fid = document.getElementById('avail-faculty-select').value;
    const fac = state.faculty.find(f => f.id === fid);
    state.availMatrix = {};
    if (fac) {
        (fac.unavailable_slots || []).forEach(k => state.availMatrix[k] = 'unavail');
        (fac.preferred_slots || []).forEach(k => state.availMatrix[k] = 'pref');
    }
    const days = state.workingDays;
    let html = `<table class="timetable-grid"><thead><tr><th>Time Slot</th>${days.map(d => `<th>${d}</th>`).join('')}</tr></thead><tbody>`;
    state.timeSlots.forEach(s => {
        html += `<tr><td><strong>Slot ${s.index + 1}</strong><br><small>${s.start_time}-${s.end_time}</small></td>`;
        days.forEach(d => {
            const key = `${d}|${s.index}`;
            const st = state.availMatrix[key] || state.availMatrix[`${d}|ALL`] || 'open';
            const label = st === 'unavail' ? 'Unavailable' : st === 'pref' ? 'Preferred' : 'Open';
            html += `<td class="avail-cell avail-${st}" onclick="cycleAvail('${key}', this)">${label}</td>`;
        });
        html += '</tr>';
    });
    html += '</tbody></table>';
    document.getElementById('avail-matrix-wrap').innerHTML = html;
}

function cycleAvail(key, cell) {
    const order = ['open', 'unavail', 'pref'];
    const next = order[(order.indexOf(state.availMatrix[key] || 'open') + 1) % 3];
    state.availMatrix[key] = next;
    cell.className = `avail-cell avail-${next}`;
    cell.textContent = next === 'unavail' ? 'Unavailable' : next === 'pref' ? 'Preferred' : 'Open';
}

async function saveFacultyAvailability() {
    const fid = document.getElementById('avail-faculty-select').value;
    const unavailable_slots = Object.entries(state.availMatrix).filter(([, v]) => v === 'unavail').map(([k]) => k);
    const preferred_slots = Object.entries(state.availMatrix).filter(([, v]) => v === 'pref').map(([k]) => k);
    try {
        await api(`/api/faculty/${fid}/availability`, {
            method: 'PUT',
            body: JSON.stringify({ unavailable_slots, preferred_slots })
        });
        notify('Availability saved to SQLite');
        refreshAllData();
    } catch (e) { notify(e.message, 'error'); }
}

document.getElementById('form-teacher-request').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
        await api('/api/requests', {
            method: 'POST',
            body: JSON.stringify({
                faculty_id: document.getElementById('req_faculty_id').value,
                request_type: document.getElementById('req_type').value,
                day: document.getElementById('req_day').value,
                slot_index: document.getElementById('req_slot').value,
                reason: document.getElementById('req_reason').value
            })
        });
        e.target.reset();
        notify('Request sent to Coordinator');
        loadRequestsTab();
    } catch (err) { notify(err.message, 'error'); }
});

async function decideRequest(id, decision) {
    try {
        await api(`/api/requests/${id}/decision`, { method: 'POST', body: JSON.stringify({ decision }) });
        notify(`Request ${decision}`);
        await refreshAllData();
        loadRequestsTab();
    } catch (e) { notify(e.message, 'error'); }
}

// ── Student Free Lab Finder ─────────────────────────────────
async function loadFreeLabs() {
    const daySel = document.getElementById('lab-filter-day');
    const slotSel = document.getElementById('lab-filter-slot');
    if (!daySel.options.length && state.workingDays.length) {
        daySel.innerHTML = state.workingDays.map(d => `<option value="${d}">${d}</option>`).join('');
    }
    if (!slotSel.options.length && state.timeSlots.length) {
        slotSel.innerHTML = state.timeSlots.map(s => `<option value="${s.index}">Slot ${s.index + 1} (${s.start_time}-${s.end_time})</option>`).join('');
    }
    let day = daySel.value;
    let slot = slotSel.value;

    let data = await api(`/api/labs/free?day=${encodeURIComponent(day)}&slot_index=${encodeURIComponent(slot)}`);
    if ((!daySel.options.length && data.days?.length) || (!slotSel.options.length && data.slots?.length)) {
        if (!daySel.options.length && data.days?.length) {
            daySel.innerHTML = data.days.map(d => `<option value="${d}">${d}</option>`).join('');
            day = daySel.value;
        }
        if (!slotSel.options.length && data.slots?.length) {
            slotSel.innerHTML = data.slots.map(s => `<option value="${s.index}">Slot ${s.index + 1} (${s.start_time}-${s.end_time})</option>`).join('');
            slot = slotSel.value;
        }
        if (day && slot !== '') {
            data = await api(`/api/labs/free?day=${encodeURIComponent(day)}&slot_index=${encodeURIComponent(slot)}`);
        }
    }
    document.getElementById('free-labs-cards').innerHTML = data.labs.map(lab => `
        <div class="lab-card ${lab.is_free_selected ? 'free' : 'busy'}">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                <strong>${lab.name}</strong>
                <span class="badge ${lab.is_free_selected ? 'badge-approved' : 'badge-rejected'}">
                    ${lab.is_free_selected ? 'FREE NOW' : 'OCCUPIED'}
                </span>
            </div>
            <div style="font-size:12px;color:var(--text-secondary);">Capacity: ${lab.capacity || 'N/A'} · ${lab.category}</div>
            <div style="font-size:12px;margin-top:6px;">
                ${lab.is_free_selected ? `Available for student self-work (${lab.free_slots_count}/${lab.total_slots_count} free slots/wk)` : `In use: <strong>${lab.occupied_by}</strong>`}
            </div>
        </div>
    `).join('') || '<div class="empty-state">No lab rooms configured.</div>';

    if (data.labs.length && data.slots.length) {
        let m = `<table class="timetable-grid"><thead><tr><th>Lab</th>${data.days.map(d => `<th>${d}</th>`).join('')}</tr></thead><tbody>`;
        data.labs.forEach(lab => {
            m += `<tr><td><strong>${lab.name}</strong></td>`;
            data.days.forEach(d => {
                const freeSlots = data.slots.filter(s => lab.weekly[d]?.[String(s.index)]?.free);
                m += `<td>${freeSlots.map(s => `<span class="badge badge-lab" style="margin:2px;">${s.start_time}-${s.end_time}</span>`).join('') || '<small style="color:var(--text-muted);">Full</small>'}</td>`;
            });
            m += '</tr>';
        });
        m += '</tbody></table>';
        document.getElementById('free-labs-matrix').innerHTML = m;
    } else {
        document.getElementById('free-labs-matrix').innerHTML = '';
    }
}

// ── Timetable Views & Drag-and-Drop ─────────────────────────
document.querySelectorAll('.view-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        document.querySelectorAll('.view-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        state.currentView = btn.dataset.view;
        populateViewSelector();
        renderCurrentView();
    });
});

document.getElementById('view-selector').addEventListener('change', renderCurrentView);

async function loadViewsDeptFilter() {
    const sel = document.getElementById('views-dept-filter');
    if (!sel) return;
    try {
        const depts = await api('/api/departments');
        const prev = sel.value;
        sel.innerHTML = '<option value="">All Departments</option>' +
            depts.map(d => `<option value="${d.id}">${d.name} (${d.id})</option>`).join('');
        if (prev && [...sel.options].some(o => o.value === prev)) sel.value = prev;
    } catch (e) {}
}

function onViewsDeptChange() {
    const sel = document.getElementById('views-dept-filter');
    const dept = sel ? sel.value : '';
    const q = dept ? `?department_id=${encodeURIComponent(dept)}` : '';
    const csvBtn = document.getElementById('btn-export-csv');
    const xlBtn = document.getElementById('btn-export-excel');
    if (csvBtn) csvBtn.href = `/api/timetable/export/csv${q}`;
    if (xlBtn) xlBtn.href = `/api/timetable/export/excel${q}`;
    populateViewSelector();
    renderCurrentView();
}

function populateViewSelector() {
    const sel = document.getElementById('view-selector');
    const adminDept = state.user?.role === 'admin' ? (document.getElementById('views-dept-filter')?.value || '') : '';
    if (state.currentView === 'master' || state.user?.role === 'student') {
        sel.style.display = 'none';
        return;
    }
    if (state.user?.role === 'faculty' && state.currentView === 'faculty') {
        // Faculty sees only their own timetable directly
        sel.style.display = 'none';
        return;
    }
    sel.style.display = 'inline-block';
    if (state.currentView === 'section') {
        let secs = adminDept ? state.sections.filter(s => s.department_id === adminDept) : state.sections;
        if (state.user?.role === 'faculty' && state.user.linked_entity_id) {
            const fid = state.user.linked_entity_id;
            const taughtIds = new Set(
                state.courses
                    .filter(c => (c.faculty_ids || []).includes(fid) || (c.assistant_faculty_ids || []).includes(fid))
                    .map(c => c.section_id)
            );
            secs = secs.filter(s => taughtIds.has(s.id));
        }
        sel.innerHTML = secs.map(s => `<option value="${s.id}">${s.name} (Sem ${s.semester})</option>`).join('') ||
            '<option value="">No taught sections</option>';
    } else if (state.currentView === 'faculty') {
        const facs = adminDept ? state.faculty.filter(f => f.department_id === adminDept || f.is_shared) : state.faculty;
        sel.innerHTML = facs.map(f => `<option value="${f.id}">${f.name}</option>`).join('');
    } else if (state.currentView === 'room') {
        const rms = adminDept
            ? state.rooms.filter(r => r.is_shared || (r.assigned_departments || []).includes(adminDept) || r.department_id === adminDept)
            : state.rooms;
        sel.innerHTML = rms.map(r => `<option value="${r.id}">${r.name} (${r.room_type})</option>`).join('');
    }
}

function buildTimeline(slots) {
    const items = [];
    slots.forEach(s => items.push({ type: 'slot', index: s.index, start_time: s.start_time, end_time: s.end_time }));
    const cfg = state.config;
    if (cfg) {
        if (cfg.lunch_start && cfg.lunch_end) {
            items.push({ type: 'lunch', label: 'LUNCH', start_time: cfg.lunch_start, end_time: cfg.lunch_end });
        }
        (cfg.breaks || []).forEach(b => {
            if (b.start_time && b.end_time) {
                items.push({ type: 'break', label: 'BREAK', start_time: b.start_time, end_time: b.end_time });
            }
        });
    }
    items.sort((a, b) => a.start_time.localeCompare(b.start_time));
    return items;
}

function renderTimelineHeaders(timeline, includeSectionCol = false) {
    return `<thead><tr>
        <th>DAY</th>
        ${includeSectionCol ? '<th>SECTION</th>' : ''}
        ${timeline.map(col => {
            if (col.type === 'lunch') return `<th class="lunch-col">LUNCH<br><small>${col.start_time} - ${col.end_time}</small></th>`;
            if (col.type === 'break') return `<th class="break-col">BREAK<br><small>${col.start_time} - ${col.end_time}</small></th>`;
            return `<th>${col.start_time} - ${col.end_time}</th>`;
        }).join('')}
    </tr></thead>`;
}

function renderCardHtml(item, dndEnabled) {
    const batchBadge = item.batch && item.batch !== 'ALL' ? ` <span class="badge badge-lab">${item.batch}</span>` : '';
    const subParts = [];
    if (item.faculty) subParts.push(`Faculty: ${item.faculty}`);
    if (item.section) subParts.push(`Section: ${item.section}`);
    if (item.room) subParts.push(`Room: ${item.room}`);
    return `
        <div class="slot-card ${item.type === 'LAB' ? 'lab' : 'theory'} ${dndEnabled ? 'draggable' : ''}"
             draggable="${dndEnabled}" data-session-id="${item.session_id || ''}">
            <strong>${item.subject}</strong>${batchBadge}
            <div class="slot-meta">${subParts.join(' | ')}</div>
        </div>
    `;
}

function renderDayTimelineCells(day, gridForDay, timeline, dndEnabled) {
    let html = '';
    let i = 0;
    while (i < timeline.length) {
        const col = timeline[i];
        if (col.type === 'lunch') {
            html += `<td class="lunch-cell"><span class="vertical-label">LUNCH</span></td>`;
            i++;
            continue;
        }
        if (col.type === 'break') {
            html += `<td class="break-cell"><span class="vertical-label">BREAK</span></td>`;
            i++;
            continue;
        }

        const raw = gridForDay?.[String(col.index)];
        const items = !raw ? [] : (Array.isArray(raw) ? raw : [raw]);

        // Check if a multi-slot session (LAB or multi-hour THEORY) starts at this slot
        const maxDur = items.length ? Math.max(...items.map(it => it.duration_slots || 1)) : 1;
        const isMultiStart = items.length > 0 && items.every(it => (it.start_slot_index ?? col.index) === col.index) && maxDur > 1;

        if (isMultiStart) {
            // Merge across covered slots and any BREAK columns between them (stop before LUNCH)
            let slotsCovered = 1;
            let spanCols = 1;
            let j = i + 1;
            while (j < timeline.length && slotsCovered < maxDur) {
                if (timeline[j].type === 'lunch') break;
                spanCols++;
                if (timeline[j].type === 'slot') slotsCovered++;
                j++;
            }
            const inner = items.map(it => renderCardHtml(it, dndEnabled)).join('<div class="slot-card-divider"></div>');
            const hasLab = items.some(it => it.type === 'LAB');
            html += `<td class="drop-cell ${hasLab ? 'lab-merged' : 'theory-merged'}" colspan="${spanCols}" data-day="${day}" data-slot="${col.index}">${inner}</td>`;
            i += spanCols;
            continue;
        }

        // Skip continuation slots of an already-merged multi-slot session
        const isMultiCont = items.length > 0 && items.every(it => (it.start_slot_index ?? col.index) < col.index && ((it.start_slot_index ?? col.index) + (it.duration_slots || 1)) > col.index);
        if (isMultiCont) {
            i++;
            continue;
        }

        const inner = items.map(it => renderCardHtml(it, dndEnabled)).join('<div class="slot-card-divider"></div>');
        const hasLab = items.some(it => it.type === 'LAB');
        html += `<td class="drop-cell ${hasLab ? 'lab-merged' : ''}" data-day="${day}" data-slot="${col.index}">${inner}</td>`;
        i++;
    }
    return html;
}

async function renderCurrentView() {
    if (!state.user) return;
    const container = document.getElementById('view-content');
    const dndEnabled = state.user?.role === 'coordinator' && document.getElementById('toggle-dnd').checked;
    const adminDept = state.user?.role === 'admin' ? (document.getElementById('views-dept-filter')?.value || '') : '';
    const isFaculty = state.user?.role === 'faculty';
    const isStudent = state.user?.role === 'student';
    const setExportVisible = (visible) => {
        const csvBtn = document.getElementById('btn-export-csv');
        const xlBtn = document.getElementById('btn-export-excel');
        if (csvBtn) csvBtn.style.display = (!isStudent && visible) ? 'inline-flex' : 'none';
        if (xlBtn) xlBtn.style.display = (!isStudent && visible) ? 'inline-flex' : 'none';
    };

    try {
        if (state.currentView === 'master' && state.user?.role !== 'student') {
            const pTitle = document.getElementById('print-title');
            const pMeta = document.getElementById('print-meta');
            if (pTitle && pMeta) {
                pTitle.textContent = `CampusGrid — Master Timetable (${adminDept || 'All Sections'})`;
                pMeta.textContent = `Printed ${new Date().toLocaleDateString()}`;
            }
            const q = adminDept ? `?department_id=${encodeURIComponent(adminDept)}` : '';
            const data = await api(`/api/timetable/master-grid${q}`);
            if (data.has_timetable === false || !data.sections || !data.sections.length) {
                setExportVisible(!isFaculty);
                container.innerHTML = '<div class="empty-state">No timetable generated yet.</div>';
                return;
            }
            setExportVisible(true);
            const timeline = buildTimeline(data.slots);
            let html = `<table class="timetable-grid">${renderTimelineHeaders(timeline, true)}<tbody>`;
            data.days.forEach(day => {
                data.sections.forEach((sec, idx) => {
                    html += `<tr>`;
                    if (idx === 0) {
                        html += `<td class="day-cell" rowspan="${data.sections.length}">${day.toUpperCase()}</td>`;
                    }
                    html += `<td class="section-cell">${sec.name}</td>`;
                    html += renderDayTimelineCells(day, sec.grid[day], timeline, dndEnabled);
                    html += `</tr>`;
                });
            });
            html += `</tbody></table>`;
            container.innerHTML = html;
            if (dndEnabled) attachDnDHandlers();
            return;
        }

        let id = document.getElementById('view-selector').value;
        if (state.user?.role === 'student') {
            const linked = state.user.linked_entity_id;
            const matched = state.sections.find(s => s.id === linked || s.name.toLowerCase() === (linked || '').toLowerCase());
            id = matched ? matched.id : (state.sections[0]?.id || linked);
        } else if (state.user?.role === 'faculty' && state.currentView === 'faculty') {
            id = state.user.linked_entity_id;
        }
        if (!id) { container.innerHTML = '<div class="empty-state">No section/entity selected.</div>'; return; }

        const viewType = state.user?.role === 'student' ? 'section' : state.currentView;
        const pTitle = document.getElementById('print-title');
        const pMeta = document.getElementById('print-meta');
        if (pTitle && pMeta) {
            const label = document.getElementById('view-selector').selectedOptions?.[0]?.textContent || id;
            pTitle.textContent = `CampusGrid — ${viewType.toUpperCase()} Timetable (${label})`;
            pMeta.textContent = `Printed ${new Date().toLocaleDateString()}`;
        }
        const data = await api(`/api/timetable/${viewType}/${id}`);
        if (data.has_timetable === false || !data.days || !data.days.length) {
            setExportVisible(!isFaculty);
            container.innerHTML = '<div class="empty-state">No timetable generated yet.</div>';
            return;
        }
        setExportVisible(true);
        const timeline = buildTimeline(data.slots);
        let html = `<table class="timetable-grid">${renderTimelineHeaders(timeline, false)}<tbody>`;
        data.days.forEach(day => {
            html += `<tr><td class="day-cell">${day.toUpperCase()}</td>`;
            html += renderDayTimelineCells(day, data.grid[day], timeline, dndEnabled);
            html += `</tr>`;
        });
        html += '</tbody></table>';
        container.innerHTML = html;

        if (dndEnabled) attachDnDHandlers();
    } catch (e) {
        if (isFaculty) setExportVisible(false);
        container.innerHTML = `<div class="empty-state">${e.message}</div>`;
    }
}

function attachDnDHandlers() {
    document.querySelectorAll('.slot-card.draggable').forEach(card => {
        card.addEventListener('dragstart', (e) => {
            state.draggedSession = card.dataset.sessionId;
            e.dataTransfer.effectAllowed = 'move';
        });
    });

    document.querySelectorAll('.drop-cell').forEach(cell => {
        cell.addEventListener('dragover', (e) => { e.preventDefault(); cell.classList.add('drop-valid'); });
        cell.addEventListener('dragleave', () => cell.classList.remove('drop-valid'));
        cell.addEventListener('drop', async (e) => {
            e.preventDefault();
            cell.classList.remove('drop-valid');
            if (!state.draggedSession) return;
            setLiveStatus('Moving session...', 'busy');
            try {
                const res = await api('/api/timetable/move', {
                    method: 'POST',
                    body: JSON.stringify({
                        session_id: state.draggedSession,
                        target_day: cell.dataset.day,
                        target_slot_index: parseInt(cell.dataset.slot)
                    })
                });
                notify(res.reapproval_required
                    ? 'Session moved! Re-approval required — status reset to Draft.'
                    : 'Session moved & saved to SQLite');
                setLiveStatus(res.reapproval_required ? 'Re-approval required' : 'Move saved', res.reapproval_required ? 'busy' : 'ok');
                await refreshAllData();
                renderCurrentView();
            } catch (err) {
                notify(err.message, 'error');
                setLiveStatus('Move conflict', 'err');
            }
        });
    });
}

// ── Boot ────────────────────────────────────────────────────
checkAuth();
