"""
app.py - Flask web application for CampusGrid Timetable Scheduling Engine.

Provides role-based web routes & REST APIs for:
  - 4 Roles: Admin, Coordinator, Faculty, Student (with session auth + demo quick-login).
  - Multi-department & multi-semester configuration, rooms, faculty, sections, batches, courses.
  - CSP backtracking generation with faculty availability, workload limits & cross-dept locking.
  - Timetable approval workflow (Draft -> Pending Approval -> Approved/Published).
  - Faculty availability, leave & preference requests -> Coordinator inbox.
  - Student Free Lab Finder (real-time & weekly lab availability).
  - Interactive Drag-and-Drop timetable editor with live conflict checks.
  - CSV / Excel export and utilization analytics.
"""

import os
import io
import csv
import uuid
import threading
from datetime import datetime
from functools import wraps
from flask import Flask, jsonify, request, render_template, send_file, session, Response
from werkzeug.security import generate_password_hash, check_password_hash
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

from models import (
    WorkingConfig, Room, Faculty, Section, Batch, Course, RoomType,
    Department, User, UserRole, TeacherRequest
)
from scheduler import (
    SchedulingEngine, generate_time_slots, validate_timetable,
    check_move_validity, execute_move, get_free_labs
)
from database import (
    load_data, save_data, get_all_users, get_user_by_username,
    get_user_by_id, upsert_user, delete_user,
    add_notification, get_notifications_for_user, mark_notifications_read,
    sync_demo_users,
    save_timetable_version, get_timetable_versions, get_timetable_version, delete_timetable_version
)
from demo_data import get_demo_data
from excel_import import parse_excel, parse_rooms_excel, generate_template

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'campusgrid-warm-espresso-secret-2026')

# Global reentrant lock serializing all state-mutating operations across coordinators
_state_lock = threading.RLock()
_state_version = 1


@app.after_request
def _track_state_mutations(response):
    global _state_version
    if (
        request.method in ('POST', 'PUT', 'DELETE')
        and response.status_code < 400
        and request.path.startswith('/api/')
        and not request.path.startswith('/api/auth')
        and not request.path.startswith('/api/notifications')
    ):
        _state_version += 1
    return response

# Application state in-memory cache (backed by SQLite)
app_data = {
    'config': None,
    'departments': [],
    'rooms': [],
    'faculty': [],
    'sections': [],
    'batches': [],
    'courses': [],
    'teacher_requests': [],
    'approval_status': 'draft',
    'approval_note': '',
    'published_assignments': [],
    'dept_schedules': {},
    'constraint_settings': {
        'enforce_max_daily_hard': False,
        'enforce_max_consecutive_hard': False,
    },
    'engine': None,
    'result': None,
}

# Load saved state from SQLite on startup
load_data(app_data)
sync_demo_users(app_data['faculty'], app_data['sections'])


# ---------------------------------------------------------------------------
# Auth Helpers
# ---------------------------------------------------------------------------
def current_user():
    uid = session.get('user_id')
    if not uid:
        return None
    return get_user_by_id(uid)


def login_required(roles=None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user or not user.is_active:
                return jsonify({'error': 'Authentication required'}), 401
            if roles and user.role not in roles:
                return jsonify({'error': f'Access denied for role: {user.role}'}), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def _all_dept_time_slots() -> dict:
    res = {}
    for d in list(app_data.get('department_schedules', {}).keys()) + [dep.id for dep in app_data.get('departments', [])]:
        if d and d not in res:
            cfg = _get_dept_config(d)
            if cfg:
                res[d] = generate_time_slots(cfg)
    return res


def _sync_engine_to_result():
    engine = app_data.get('engine')
    if engine and app_data.get('result'):
        app_data['result']['assignments'] = engine._format_assignments()
        app_data['result']['total_sessions'] = len(app_data['result']['assignments'])
        save_data(app_data)


def _invalidate_stale_schedule(dept_id: str = None, course_id: str = None,
                               room_id: str = None, section_id: str = None,
                               faculty_id: str = None, allowed_room_depts: set = None):
    """Remove orphaned assignments from engine and revert approved depts to draft when academic data changes."""
    eng = app_data.get('engine')
    affected_depts = {dept_id} if dept_id else set()
    if eng and eng.assignments:
        kept = []
        removed_any = False
        for sess_id, asgn in list(eng.assignments.items()):
            s = eng.sessions_by_id.get(sess_id)
            if not s:
                removed_any = True
                continue
            drop = False
            if course_id and s.course_id == course_id:
                drop = True
            if section_id and s.section_id == section_id:
                drop = True
            if faculty_id and (faculty_id in (s.faculty_ids or []) or faculty_id in (s.assistant_faculty_ids or [])):
                drop = True
            if room_id and asgn.room_id == room_id:
                if allowed_room_depts is None or (s.department_id not in allowed_room_depts):
                    drop = True
            if drop:
                removed_any = True
                if s.department_id:
                    affected_depts.add(s.department_id)
            else:
                kept.append((s, asgn))

        if removed_any:
            if not kept:
                app_data['engine'] = None
                app_data['result'] = None
            else:
                new_eng = SchedulingEngine(
                    config=app_data['config'],
                    courses=app_data['courses'],
                    rooms=app_data['rooms'],
                    faculty_list=app_data['faculty'],
                    sections=app_data['sections'],
                    batches=app_data['batches'],
                    dept_time_slots=_all_dept_time_slots(),
                )
                new_eng._reset_schedules()
                for s, asgn in kept:
                    if s.id in new_eng.sessions_by_id:
                        new_eng._assign(new_eng.sessions_by_id[s.id], asgn.day, asgn.start_slot_index, asgn.room_id)
                app_data['engine'] = new_eng
                _sync_engine_to_result()

    for d in affected_depts:
        if d and _get_dept_state(d).get('approval_status') == 'approved':
            _set_dept_state(d, 'draft', 'Academic data modified — re-generation & HOD re-approval required')


def emit_notif(target_role: str, title: str, message: str, level: str = 'info', target_entity_id: str = None):
    add_notification(
        notif_id=f"NTF_{uuid.uuid4().hex[:8].upper()}",
        target_role=target_role,
        title=title,
        message=message,
        level=level,
        target_entity_id=target_entity_id,
        created_at=datetime.now().isoformat(timespec='seconds')
    )


def _faculty_taught_sections(faculty_id: str) -> set:
    return {
        c.section_id for c in app_data['courses']
        if faculty_id in (c.faculty_ids or []) or faculty_id in (c.assistant_faculty_ids or [])
    }


def _get_dept_state(dept_id: str = None) -> dict:
    ds_map = app_data.setdefault('dept_schedules', {})
    if dept_id and dept_id != 'ALL':
        return ds_map.get(dept_id, {
            'approval_status': 'draft',
            'approval_note': '',
            'published_assignments': []
        })
    return {
        'approval_status': app_data.get('approval_status', 'draft'),
        'approval_note': app_data.get('approval_note', ''),
        'published_assignments': app_data.get('published_assignments') or []
    }


def _set_dept_state(dept_id: str, status: str, note: str = '', published=None):
    ds_map = app_data.setdefault('dept_schedules', {})
    prev = ds_map.get(dept_id, {})
    ds_map[dept_id] = {
        'approval_status': status,
        'approval_note': note,
        'published_assignments': published if published is not None else prev.get('published_assignments', []),
        'config': prev.get('config'),
    }
    if not dept_id or dept_id == 'ALL':
        app_data['approval_status'] = status
    app_data['approval_note'] = note
    if published is not None:
        app_data['published_assignments'] = published


def _get_dept_config(dept_id: str = None):
    """Return department-specific WorkingConfig if configured, else fallback to global config."""
    if dept_id and dept_id != 'ALL':
        cfg_dict = (app_data.get('dept_schedules') or {}).get(dept_id, {}).get('config')
        if cfg_dict:
            return WorkingConfig.from_dict(cfg_dict)
    return app_data.get('config')


def _parse_validate_contact_hours(l_hrs: float, t_hrs: float, raw_ch, p_hrs: float = 0.0) -> int:
    ch = int(raw_ch) if raw_ch not in (None, '') else 1
    if ch < 1 or ch > 4:
        raise ValueError('Contact hours must be an integer between 1 and 4')
    theory_total = l_hrs + t_hrs
    if theory_total > 0 and ch > 1:
        if theory_total != int(theory_total) or int(theory_total) % ch != 0:
            raise ValueError(f'Contact hours ({ch}) must evenly divide lecture+tutorial hours ({theory_total:g})')
    elif theory_total == 0 and p_hrs > 0 and ch > 1:
        if p_hrs != int(p_hrs) or int(p_hrs) % ch != 0:
            raise ValueError(f'Contact hours ({ch}) must evenly divide practical hours ({p_hrs:g})')
    return ch


def _effective_dept(user, query_dept: str = None):
    if user and user.role in (UserRole.COORDINATOR, UserRole.HOD):
        return user.department_id
    if user and user.role in (UserRole.FACULTY, UserRole.STUDENT):
        return query_dept or user.department_id
    return query_dept or None


def _check_view_access(user, dept_id: str = None):
    target_dept = dept_id or (user.department_id if user else None)
    ds = _get_dept_state(target_dept)
    st = ds.get('approval_status', 'draft')
    has_published = bool(ds.get('published_assignments'))
    if user.role in (UserRole.COORDINATOR, UserRole.ADMIN, UserRole.HOD):
        return None
    if st != 'approved' and not has_published:
        return jsonify({'error': 'Timetable is not published yet. Waiting for HOD approval.'}), 403
    return None


def _build_published_engine(dept_id: str = None):
    """Build a read-only SchedulingEngine populated strictly from HOD-published snapshots."""
    from models import ScheduleSession, CourseType
    ds_map = app_data.get('dept_schedules') or {}
    if dept_id and dept_id != 'ALL':
        pub_rows = list(ds_map.get(dept_id, {}).get('published_assignments') or [])
    else:
        pub_rows = []
        for ds in ds_map.values():
            pub_rows.extend(ds.get('published_assignments') or [])
        if not pub_rows:
            pub_rows = list(app_data.get('published_assignments') or [])
    if not pub_rows:
        return None

    cfg = _get_dept_config(dept_id) or app_data.get('config')
    if not cfg:
        return None

    pub_eng = SchedulingEngine(
        config=cfg,
        courses=app_data['courses'],
        rooms=app_data['rooms'],
        faculty_list=app_data['faculty'],
        sections=app_data['sections'],
        batches=app_data['batches'],
        dept_time_slots=_all_dept_time_slots(),
    )
    pub_eng._reset_schedules()
    for r in pub_rows:
        sid = r.get('session_id')
        if not sid:
            continue
        if sid not in pub_eng.sessions_by_id:
            # Reconstruct session from published snapshot even if coordinator edited/removed courses in draft
            sess = ScheduleSession(
                id=sid,
                course_id=r.get('course_code') or sid,
                course_name=r.get('course_name') or '',
                course_code=r.get('course_code') or '',
                course_type=r.get('course_type') or CourseType.THEORY,
                section_id=r.get('section_id') or '',
                faculty_ids=list(r.get('faculty_ids') or []),
                room_type=RoomType.LAB if r.get('course_type') == CourseType.LAB else RoomType.THEORY_ROOM,
                required_room_id=r.get('room_id'),
                session_index=0,
                duration_slots=int(r.get('duration_slots') or 1),
                batch_id=r.get('batch_id') or None,
                department_id=r.get('department_id'),
            )
            pub_eng.sessions.append(sess)
            pub_eng.sessions_by_id[sid] = sess
        pub_eng._assign(
            pub_eng.sessions_by_id[sid],
            r['day'],
            int(r['start_slot_index']),
            r['room_id'],
        )
    return pub_eng


def _get_view_engine(user, dept_id: str = None):
    """Return live draft engine for Coordinator/Admin (and HOD when pending/approved);
    return published-only snapshot engine for Faculty/Student and for HOD when unsubmitted."""
    if not user or user.role in (UserRole.COORDINATOR, UserRole.ADMIN):
        result = app_data.get('result')
        eng = app_data.get('engine')
        return eng if (eng and result and result.get('status') == 'success') else None

    target_dept = dept_id or user.department_id
    if user.role == UserRole.HOD:
        st = _get_dept_state(target_dept).get('approval_status', 'draft')
        if st in ('pending_approval', 'approved'):
            result = app_data.get('result')
            eng = app_data.get('engine')
            if eng and result and result.get('status') == 'success':
                return eng
        return _build_published_engine(target_dept)

    # FACULTY & STUDENT always see only the last HOD-published snapshot
    return _build_published_engine(target_dept)


# ---------------------------------------------------------------------------
# Frontend Route
# ---------------------------------------------------------------------------
@app.route('/')
def index():
    return render_template('index.html')


# ---------------------------------------------------------------------------
# Auth API
# ---------------------------------------------------------------------------
@app.route('/api/auth/login', methods=['POST'])
def auth_login():
    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    user = get_user_by_username(username)
    if not user or not user.is_active or not check_password_hash(user.password_hash, password):
        return jsonify({'error': 'Invalid username or password'}), 401
    session['user_id'] = user.id
    return jsonify({'status': 'ok', 'user': user.to_dict()})


@app.route('/api/auth/quick-login', methods=['POST'])
def auth_quick_login():
    data = request.get_json(silent=True) or {}
    role = data.get('role')
    username = (data.get('username') or '').strip()
    user = get_user_by_username(username) if username else None
    if not user and role:
        users = [u for u in get_all_users() if u.role == role and u.is_active]
        user = users[0] if users else None
    if not user or not user.is_active:
        return jsonify({'error': 'Account not found'}), 404
    session['user_id'] = user.id
    return jsonify({'status': 'ok', 'user': user.to_dict()})


@app.route('/api/auth/logout', methods=['POST'])
def auth_logout():
    session.pop('user_id', None)
    return jsonify({'status': 'ok'})


@app.route('/api/auth/me', methods=['GET'])
def auth_me():
    user = current_user()
    if not user:
        return jsonify({'authenticated': False, 'user': None})
    return jsonify({'authenticated': True, 'user': user.to_dict()})


@app.route('/api/auth/demo-users', methods=['GET'])
def auth_demo_users():
    users = get_all_users()
    return jsonify([
        {
            'username': u.username,
            'full_name': u.full_name,
            'role': u.role,
            'department_id': u.department_id,
            'linked_entity_id': u.linked_entity_id,
        }
        for u in users if u.is_active
    ])


@app.route('/api/notifications', methods=['GET'])
@login_required()
def api_get_notifications():
    user = current_user()
    entity_key = user.department_id if user.role in (UserRole.COORDINATOR, UserRole.HOD) else user.linked_entity_id
    items = get_notifications_for_user(user.role, entity_key, dept_id=user.department_id)
    if user.role in (UserRole.FACULTY, UserRole.STUDENT) and user.department_id:
        allowed_targets = {None, '', user.department_id, user.linked_entity_id}
        items = [i for i in items if i.get('target_entity_id') in allowed_targets]
    unread = sum(1 for i in items if not i['is_read'])
    return jsonify({'items': items, 'unread_count': unread, 'state_version': _state_version})


@app.route('/api/notifications/mark-read', methods=['POST'])
@login_required()
def api_mark_notifications_read():
    user = current_user()
    entity_key = user.department_id if user.role in (UserRole.COORDINATOR, UserRole.HOD) else user.linked_entity_id
    mark_notifications_read(user.role, entity_key, dept_id=user.department_id)
    return jsonify({'status': 'ok'})


# ---------------------------------------------------------------------------
# Admin: Users Management API
# ---------------------------------------------------------------------------
@app.route('/api/users', methods=['GET', 'POST'])
@login_required([UserRole.ADMIN])
def manage_users():
    if request.method == 'GET':
        return jsonify([u.to_dict() for u in get_all_users()])

    data = request.get_json() or {}
    username = (data.get('username') or '').strip()
    if not username or not data.get('full_name') or not data.get('role'):
        return jsonify({'error': 'username, full_name, and role are required'}), 400
    if get_user_by_username(username):
        return jsonify({'error': f"Username '{username}' already exists"}), 400
    dept_id = data.get('department_id') or None
    if dept_id and not any(d.id == dept_id for d in app_data['departments']):
        return jsonify({'error': f"Department '{dept_id}' does not exist"}), 400
    pw = data.get('password') or 'pass123'
    user = User(
        id=data.get('id') or f"U_{uuid.uuid4().hex[:8].upper()}",
        username=username,
        password_hash=generate_password_hash(pw),
        full_name=data['full_name'].strip(),
        role=data['role'],
        department_id=dept_id,
        linked_entity_id=data.get('linked_entity_id') or None,
        is_active=bool(data.get('is_active', True))
    )
    upsert_user(user)
    return jsonify({'status': 'ok', 'user': user.to_dict()})


@app.route('/api/users/<user_id>', methods=['PUT', 'DELETE'])
@login_required([UserRole.ADMIN])
def modify_user(user_id):
    if request.method == 'DELETE':
        me = current_user()
        if me and me.id == user_id:
            return jsonify({'error': 'Cannot delete currently logged-in admin'}), 400
        delete_user(user_id)
        return jsonify({'status': 'ok'})

    existing = get_user_by_id(user_id)
    if not existing:
        return jsonify({'error': 'User not found'}), 404
    data = request.get_json() or {}
    pw_hash = generate_password_hash(data['password']) if data.get('password') else existing.password_hash
    updated = User(
        id=user_id,
        username=data.get('username', existing.username),
        password_hash=pw_hash,
        full_name=data.get('full_name', existing.full_name),
        role=data.get('role', existing.role),
        department_id=data.get('department_id', existing.department_id) or None,
        linked_entity_id=data.get('linked_entity_id', existing.linked_entity_id) or None,
        is_active=bool(data.get('is_active', existing.is_active))
    )
    upsert_user(updated)
    return jsonify({'status': 'ok', 'user': updated.to_dict()})


# ---------------------------------------------------------------------------
# Departments API
# ---------------------------------------------------------------------------
@app.route('/api/departments', methods=['GET', 'POST'])
def manage_departments():
    if request.method == 'GET':
        return jsonify([d.to_dict() for d in app_data['departments']])

    user = current_user()
    if not user or user.role != UserRole.ADMIN:
        return jsonify({'error': 'Only Super Admin can modify departments'}), 403

    data = request.get_json() or {}
    did = (data.get('id') or '').strip().upper()
    if not did or not data.get('name') or not data.get('code'):
        return jsonify({'error': 'id, name, and code are required'}), 400
    if any(d.id == did for d in app_data['departments']):
        return jsonify({'error': f"Department '{did}' already exists"}), 400
    dept = Department(id=did, name=data['name'].strip(), code=data['code'].strip().upper())
    app_data['departments'].append(dept)
    save_data(app_data)
    return jsonify({'status': 'ok', 'department': dept.to_dict()})


@app.route('/api/departments/<dept_id>', methods=['DELETE'])
@login_required([UserRole.ADMIN])
def delete_department(dept_id):
    app_data['departments'] = [d for d in app_data['departments'] if d.id != dept_id]
    save_data(app_data)
    return jsonify({'status': 'ok'})


# ---------------------------------------------------------------------------
# Configuration API
# ---------------------------------------------------------------------------
@app.route('/api/config', methods=['GET', 'POST'])
def manage_config():
    if request.method == 'GET':
        dept = _effective_dept(current_user(), request.args.get('department_id'))
        cfg = _get_dept_config(dept)
        if not cfg:
            return jsonify(None)
        return jsonify(cfg.to_dict())

    user = current_user()
    if not user or user.role not in (UserRole.COORDINATOR, UserRole.ADMIN):
        return jsonify({'error': 'Only Department Coordinator or Super Admin can update working configuration'}), 403

    try:
        data = request.get_json() or {}
        working_days = data.get('working_days') or []
        if not isinstance(working_days, list) or len(working_days) == 0:
            return jsonify({'error': 'At least one working day is required'}), 400
        start_time = str(data.get('start_time') or '').strip()
        end_time = str(data.get('end_time') or '').strip()
        lunch_start = str(data.get('lunch_start') or '').strip()
        lunch_end = str(data.get('lunch_end') or '').strip()
        slot_dur = int(data.get('slot_duration_minutes', 60))
        if slot_dur < 15 or slot_dur > 180:
            return jsonify({'error': 'Slot duration must be between 15 and 180 minutes'}), 400

        def _to_mins(t):
            parts = t.split(':')
            if len(parts) != 2:
                raise ValueError(f'Invalid time format: {t}')
            h, m = int(parts[0]), int(parts[1])
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError(f'Invalid time value: {t}')
            return h * 60 + m

        s_min = _to_mins(start_time)
        e_min = _to_mins(end_time)
        if s_min >= e_min:
            return jsonify({'error': 'End time must be after start time'}), 400
        ls_min = _to_mins(lunch_start)
        le_min = _to_mins(lunch_end)
        if ls_min >= le_min:
            return jsonify({'error': 'Lunch end time must be after lunch start time'}), 400
        breaks = data.get('breaks', []) or []
        for b in breaks:
            bs = _to_mins(str(b.get('start_time') or b.get('start') or '').strip())
            be = _to_mins(str(b.get('end_time') or b.get('end') or '').strip())
            if bs >= be:
                return jsonify({'error': 'Each break end time must be after its start time'}), 400

        config = WorkingConfig(
            working_days=working_days,
            start_time=start_time,
            end_time=end_time,
            slot_duration_minutes=slot_dur,
            breaks=breaks,
            lunch_start=lunch_start,
            lunch_end=lunch_end
        )
        target_dept = user.department_id if user.role == UserRole.COORDINATOR else (data.get('department_id') or None)
        if target_dept:
            ds_map = app_data.setdefault('dept_schedules', {})
            prev = ds_map.get(target_dept, {'approval_status': 'draft', 'approval_note': '', 'published_assignments': []})
            prev['config'] = config.to_dict()
            ds_map[target_dept] = prev
            if not app_data.get('config'):
                app_data['config'] = config
            _invalidate_stale_schedule(dept_id=target_dept)
        else:
            app_data['config'] = config
        save_data(app_data)
        return jsonify({'status': 'ok', 'department_id': target_dept})
    except Exception as e:
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# Rooms API
# ---------------------------------------------------------------------------
@app.route('/api/rooms', methods=['GET', 'POST'])
def manage_rooms():
    if request.method == 'GET':
        user = current_user()
        dept = request.args.get('department_id')
        if user and user.role in (UserRole.COORDINATOR, UserRole.HOD) and user.department_id:
            dept = user.department_id
        rooms = app_data['rooms']
        if dept:
            rooms = [
                r for r in rooms
                if r.is_shared
                or dept in (getattr(r, 'assigned_departments', []) or [])
                or (not getattr(r, 'assigned_departments', None) and r.department_id == dept)
            ]
        return jsonify([r.to_dict() for r in rooms])

    user = current_user()
    if not user or user.role != UserRole.ADMIN:
        return jsonify({'error': 'Only Super Admin can create fixed physical rooms'}), 403

    try:
        data = request.get_json()
        if any(r.id == data['id'] for r in app_data['rooms']):
            return jsonify({'error': f"Room ID '{data['id']}' already exists"}), 400
        cap = int(data['capacity']) if data.get('capacity') not in (None, '') else None
        if cap is not None and cap <= 0:
            return jsonify({'error': 'Room capacity must be greater than 0'}), 400
        assigned = data.get('assigned_departments') or ([data['department_id']] if data.get('department_id') else [])
        room = Room(
            id=data['id'],
            name=data['name'],
            room_type=data.get('room_type', RoomType.THEORY_ROOM),
            capacity=cap,
            category=data.get('category') or None,
            department_id=data.get('department_id') or (assigned[0] if assigned else None),
            is_shared=bool(data.get('is_shared', len(assigned) > 1)),
            assigned_departments=assigned
        )
        app_data['rooms'].append(room)
        save_data(app_data)
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/rooms/<room_id>', methods=['DELETE', 'PUT'])
@login_required([UserRole.ADMIN])
def modify_room(room_id):
    if request.method == 'DELETE':
        app_data['rooms'] = [r for r in app_data['rooms'] if r.id != room_id]
        _invalidate_stale_schedule(room_id=room_id)
        save_data(app_data)
        return jsonify({'status': 'ok'})

    try:
        data = request.get_json()
        for idx, r in enumerate(app_data['rooms']):
            if r.id == room_id:
                cap = int(data['capacity']) if data.get('capacity') not in (None, '') else None
                if cap is not None and cap <= 0:
                    return jsonify({'error': 'Room capacity must be greater than 0'}), 400
                assigned = data.get('assigned_departments', r.assigned_departments)
                is_sh = bool(data.get('is_shared', len(assigned) > 1))
                app_data['rooms'][idx] = Room(
                    id=room_id,
                    name=data['name'],
                    room_type=data.get('room_type', RoomType.THEORY_ROOM),
                    capacity=cap,
                    category=data.get('category') or None,
                    department_id=assigned[0] if assigned else (data.get('department_id') or None),
                    is_shared=is_sh,
                    assigned_departments=assigned
                )
                allowed = None if is_sh else set(assigned or [])
                if allowed is not None:
                    _invalidate_stale_schedule(room_id=room_id, allowed_room_depts=allowed)
                save_data(app_data)
                return jsonify({'status': 'ok'})
        return jsonify({'error': 'Room not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/rooms/<room_id>/departments', methods=['PUT'])
@login_required([UserRole.ADMIN])
def assign_room_departments(room_id):
    data = request.get_json() or {}
    depts = list(data.get('assigned_departments', []))
    for r in app_data['rooms']:
        if r.id == room_id:
            r.assigned_departments = depts
            r.is_shared = bool(data.get('is_shared', len(depts) > 1))
            r.department_id = depts[0] if depts else None
            allowed = None if r.is_shared else set(depts)
            if allowed is not None:
                _invalidate_stale_schedule(room_id=room_id, allowed_room_depts=allowed)
            save_data(app_data)
            return jsonify({'status': 'ok', 'room': r.to_dict()})
    return jsonify({'error': 'Room not found'}), 404


@app.route('/api/rooms/import-excel', methods=['POST'])
@login_required([UserRole.ADMIN])
def import_rooms_excel():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    f = request.files['file']
    if not f.filename or not f.filename.endswith('.xlsx'):
        return jsonify({'error': 'Please upload an Excel .xlsx file'}), 400
    temp_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'temp_rooms_upload.xlsx')
    f.save(temp_path)
    with _state_lock:
        try:
            res = parse_rooms_excel(temp_path, valid_dept_ids=None)
            if res.get('status') == 'error':
                return jsonify({'error': 'Validation failed', 'details': res.get('errors')}), 400
            existing_depts = {d.id for d in app_data.get('departments', [])}
            dept_names = {
                'CS': 'Computer Science & Engineering',
                'AI': 'Artificial Intelligence & Data Science',
                'ECE': 'Electronics & Communication Engineering',
                'EC': 'Electronics & Communication Engineering',
            }
            for r in res['rooms']:
                for did in (getattr(r, 'assigned_departments', []) or []):
                    if did and did not in existing_depts:
                        app_data['departments'].append(Department(id=did, name=dept_names.get(did, did), code=did))
                        existing_depts.add(did)
            room_map = {r.id: r for r in app_data['rooms']}
            for r in res['rooms']:
                room_map[r.id] = r
            app_data['rooms'] = list(room_map.values())
            save_data(app_data)
            return jsonify({'status': 'ok', 'count': len(res['rooms']), 'message': f"Imported {len(res['rooms'])} rooms"})
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Faculty API
# ---------------------------------------------------------------------------
@app.route('/api/faculty', methods=['GET', 'POST'])
def manage_faculty():
    if request.method == 'GET':
        user = current_user()
        dept = _effective_dept(user, request.args.get('department_id'))
        fac_list = app_data['faculty']
        if dept:
            fac_list = [f for f in fac_list if f.department_id == dept or getattr(f, 'is_shared', False)]
        return jsonify([f.to_dict() for f in fac_list])

    user = current_user()
    if not user or user.role not in (UserRole.COORDINATOR, UserRole.ADMIN):
        return jsonify({'error': 'Only Coordinator or Super Admin can add faculty'}), 403

    try:
        data = request.get_json()
        if any(f.id == data['id'] for f in app_data['faculty']):
            return jsonify({'error': f"Faculty ID '{data['id']}' already exists"}), 400
        dept_id = user.department_id if user.role == UserRole.COORDINATOR else (data.get('department_id') or None)
        fac = Faculty(
            id=data['id'],
            name=data['name'],
            department_id=dept_id,
            is_shared=bool(data.get('is_shared', False)),
            max_daily_hours=int(data.get('max_daily_hours', 5) or 5),
            max_consecutive_hours=int(data.get('max_consecutive_hours', 3) or 3),
            unavailable_slots=data.get('unavailable_slots', []),
            preferred_slots=data.get('preferred_slots', [])
        )
        app_data['faculty'].append(fac)
        save_data(app_data)
        sync_demo_users(app_data['faculty'], app_data['sections'])
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/faculty/<faculty_id>', methods=['DELETE', 'PUT'])
@login_required([UserRole.COORDINATOR, UserRole.ADMIN])
def modify_faculty(faculty_id):
    user = current_user()
    existing = next((f for f in app_data['faculty'] if f.id == faculty_id), None)
    if not existing:
        return jsonify({'error': 'Faculty not found'}), 404
    if user.role == UserRole.COORDINATOR and user.department_id and existing.department_id != user.department_id:
        return jsonify({'error': 'You can only modify faculty in your own department'}), 403

    if request.method == 'DELETE':
        app_data['faculty'] = [f for f in app_data['faculty'] if f.id != faculty_id]
        _invalidate_stale_schedule(dept_id=existing.department_id, faculty_id=faculty_id)
        save_data(app_data)
        sync_demo_users(app_data['faculty'], app_data['sections'])
        return jsonify({'status': 'ok'})

    try:
        data = request.get_json()
        for idx, f in enumerate(app_data['faculty']):
            if f.id == faculty_id:
                app_data['faculty'][idx] = Faculty(
                    id=faculty_id,
                    name=data['name'],
                    department_id=f.department_id if user.role == UserRole.COORDINATOR else (data.get('department_id', f.department_id) or None),
                    is_shared=bool(data.get('is_shared', getattr(f, 'is_shared', False))),
                    max_daily_hours=int(data.get('max_daily_hours', f.max_daily_hours) or 5),
                    max_consecutive_hours=int(data.get('max_consecutive_hours', f.max_consecutive_hours) or 3),
                    unavailable_slots=data.get('unavailable_slots', f.unavailable_slots),
                    preferred_slots=data.get('preferred_slots', f.preferred_slots)
                )
                save_data(app_data)
                return jsonify({'status': 'ok'})
        return jsonify({'error': 'Faculty not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/faculty/<faculty_id>/availability', methods=['PUT'])
@login_required([UserRole.ADMIN, UserRole.COORDINATOR, UserRole.FACULTY])
def update_faculty_availability(faculty_id):
    user = current_user()
    if user.role == UserRole.FACULTY and user.linked_entity_id != faculty_id:
        return jsonify({'error': 'You can only update your own availability'}), 403

    data = request.get_json() or {}
    for f in app_data['faculty']:
        if f.id == faculty_id:
            if 'unavailable_slots' in data:
                f.unavailable_slots = list(data['unavailable_slots'])
            if 'preferred_slots' in data:
                f.preferred_slots = list(data['preferred_slots'])
            if 'max_daily_hours' in data:
                f.max_daily_hours = int(data['max_daily_hours'])
            if 'max_consecutive_hours' in data:
                f.max_consecutive_hours = int(data['max_consecutive_hours'])
            save_data(app_data)
            return jsonify({'status': 'ok', 'faculty': f.to_dict()})
    return jsonify({'error': 'Faculty not found'}), 404


# ---------------------------------------------------------------------------
# Sections & Batches API
# ---------------------------------------------------------------------------
@app.route('/api/sections', methods=['GET', 'POST'])
def manage_sections():
    if request.method == 'GET':
        user = current_user()
        dept = _effective_dept(user, request.args.get('department_id'))
        sem = request.args.get('semester')
        result = []
        for s in app_data['sections']:
            if dept and s.department_id != dept:
                continue
            if sem and str(s.semester) != str(sem):
                continue
            d = s.to_dict()
            d['batches'] = [b.to_dict() for b in app_data['batches'] if b.section_id == s.id]
            result.append(d)
        return jsonify(result)

    user = current_user()
    if not user or user.role != UserRole.COORDINATOR:
        return jsonify({'error': 'Only Coordinator can add sections'}), 403

    try:
        data = request.get_json()
        if any(s.id == data['id'] for s in app_data['sections']):
            return jsonify({'error': f"Section ID '{data['id']}' already exists"}), 400
        sem = int(data['semester'])
        if sem <= 0:
            return jsonify({'error': 'Semester must be greater than 0'}), 400
        strength = int(data['strength']) if data.get('strength') not in (None, '') else None
        if strength is not None and strength <= 0:
            return jsonify({'error': 'Section strength must be greater than 0'}), 400
        dept_id = user.department_id or data.get('department_id') or None
        section = Section(
            id=data['id'],
            name=data['name'],
            semester=sem,
            division=data['division'],
            strength=strength,
            home_room_id=data.get('home_room_id') or None,
            department_id=dept_id
        )
        app_data['sections'].append(section)
        save_data(app_data)
        sync_demo_users(app_data['faculty'], app_data['sections'])
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/sections/<section_id>', methods=['DELETE', 'PUT'])
@login_required([UserRole.ADMIN, UserRole.COORDINATOR])
def modify_section(section_id):
    if request.method == 'DELETE':
        sec_obj = next((s for s in app_data['sections'] if s.id == section_id), None)
        app_data['sections'] = [s for s in app_data['sections'] if s.id != section_id]
        app_data['batches'] = [b for b in app_data['batches'] if b.section_id != section_id]
        app_data['courses'] = [c for c in app_data['courses'] if c.section_id != section_id]
        _invalidate_stale_schedule(dept_id=sec_obj.department_id if sec_obj else None, section_id=section_id)
        save_data(app_data)
        sync_demo_users(app_data['faculty'], app_data['sections'])
        return jsonify({'status': 'ok'})

    try:
        data = request.get_json()
        new_strength = int(data['strength']) if data.get('strength') else None
        if new_strength is not None and new_strength <= 0:
            return jsonify({'error': "Section strength must be a positive integer"}), 400
        if new_strength is not None:
            batches_sum = sum(b.strength or 0 for b in app_data['batches'] if b.section_id == section_id)
            if new_strength < batches_sum:
                return jsonify({'error': f"Section strength ({new_strength}) cannot be less than total batch strength ({batches_sum})."}), 400

        for idx, s in enumerate(app_data['sections']):
            if s.id == section_id:
                app_data['sections'][idx] = Section(
                    id=section_id,
                    name=data['name'],
                    semester=int(data['semester']),
                    division=data['division'],
                    strength=new_strength,
                    home_room_id=data.get('home_room_id') or None,
                    department_id=data.get('department_id', s.department_id) or None
                )
                save_data(app_data)
                return jsonify({'status': 'ok'})
        return jsonify({'error': 'Section not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/batches', methods=['GET', 'POST'])
def manage_batches():
    if request.method == 'GET':
        return jsonify([b.to_dict() for b in app_data['batches']])

    user = current_user()
    if not user or user.role not in (UserRole.ADMIN, UserRole.COORDINATOR):
        return jsonify({'error': 'Only Coordinator or Admin can add batches'}), 403

    try:
        data = request.get_json()
        if any(b.id == data['id'] for b in app_data['batches']):
            return jsonify({'error': f"Batch ID '{data['id']}' already exists"}), 400
        sec_id = data.get('section_id')
        section = next((s for s in app_data['sections'] if s.id == sec_id), None)
        if not section:
            return jsonify({'error': f"Section '{sec_id}' does not exist"}), 400

        batch_strn = int(data['strength']) if data.get('strength') else None
        if batch_strn is not None and batch_strn <= 0:
            return jsonify({'error': "Batch strength must be a positive integer"}), 400
        if section.strength is not None and batch_strn is not None:
            existing_batches_sum = sum(b.strength or 0 for b in app_data['batches'] if b.section_id == sec_id)
            if existing_batches_sum + batch_strn > section.strength:
                return jsonify({'error': f"Total batch strength ({existing_batches_sum + batch_strn}) cannot exceed Section '{section.name}' strength ({section.strength})."}), 400

        batch = Batch(id=data['id'], name=data['name'], section_id=sec_id, strength=batch_strn)
        app_data['batches'].append(batch)
        save_data(app_data)
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/batches/<batch_id>', methods=['DELETE', 'PUT'])
@login_required([UserRole.ADMIN, UserRole.COORDINATOR])
def modify_batch(batch_id):
    if request.method == 'DELETE':
        app_data['batches'] = [b for b in app_data['batches'] if b.id != batch_id]
        save_data(app_data)
        return jsonify({'status': 'ok'})

    try:
        data = request.get_json()
        sec_id = data.get('section_id')
        batch_strn = int(data['strength']) if data.get('strength') else None
        for idx, b in enumerate(app_data['batches']):
            if b.id == batch_id:
                app_data['batches'][idx] = Batch(id=batch_id, name=data['name'], section_id=sec_id, strength=batch_strn)
                save_data(app_data)
                return jsonify({'status': 'ok'})
        return jsonify({'error': 'Batch not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# Courses API
# ---------------------------------------------------------------------------
@app.route('/api/courses', methods=['GET', 'POST'])
def manage_courses():
    if request.method == 'GET':
        user = current_user()
        dept = _effective_dept(user, request.args.get('department_id'))
        courses = app_data['courses']
        if dept:
            courses = [c for c in courses if c.department_id == dept]
        return jsonify([c.to_dict() for c in courses])

    user = current_user()
    if not user or user.role != UserRole.COORDINATOR:
        return jsonify({'error': 'Only Coordinator can add courses'}), 403

    try:
        data = request.get_json()
        if any(c.id == data['id'] for c in app_data['courses']):
            return jsonify({'error': f"Course ID '{data['id']}' already exists"}), 400
        l_hrs = float(data.get('l', 0))
        t_hrs = float(data.get('t', 0))
        p_hrs = float(data.get('p', 0))
        if l_hrs < 0 or t_hrs < 0 or p_hrs < 0 or (l_hrs + t_hrs + p_hrs) <= 0:
            return jsonify({'error': 'L, T, P hours must be non-negative and total > 0'}), 400
        ch = _parse_validate_contact_hours(l_hrs, t_hrs, data.get('contact_hours'), p_hrs)
        sec = next((s for s in app_data['sections'] if s.id == data['section_id']), None)
        dept_id = user.department_id or data.get('department_id') or (sec.department_id if sec else None)
        course = Course(
            id=data['id'],
            name=data['name'],
            code=data['code'],
            section_id=data['section_id'],
            l=l_hrs,
            t=t_hrs,
            p=p_hrs,
            faculty_ids=data.get('faculty_ids', []),
            assistant_faculty_ids=data.get('assistant_faculty_ids', []),
            room_type=data.get('room_type', RoomType.THEORY_ROOM),
            required_room_id=data.get('required_room_id') or None,
            lab_batches=data.get('lab_batches', []),
            department_id=dept_id,
            course_category=data.get('course_category', 'REGULAR') or 'REGULAR',
            linked_section_ids=data.get('linked_section_ids') or [data['section_id']],
            sync_group_id=data.get('sync_group_id') or None,
            student_count=int(data['student_count']) if data.get('student_count') else None,
            contact_hours=ch
        )
        app_data['courses'].append(course)
        _invalidate_stale_schedule(dept_id=dept_id)
        save_data(app_data)
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/courses/clone', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def clone_section_courses():
    user = current_user()
    data = request.get_json() or {}
    from_sec = data.get('from_section_id')
    to_sec = data.get('to_section_id')
    if not from_sec or not to_sec or from_sec == to_sec:
        return jsonify({'error': 'Select distinct source and target sections'}), 400
    target_sec_obj = next((s for s in app_data['sections'] if s.id == to_sec), None)
    if not target_sec_obj:
        return jsonify({'error': 'Target section not found'}), 404
    if user.department_id and target_sec_obj.department_id != user.department_id:
        return jsonify({'error': 'Target section belongs to another department'}), 403

    target_batches = [b.id for b in app_data['batches'] if b.section_id == to_sec]
    cloned = 0
    for c in list(app_data['courses']):
        if c.section_id == from_sec:
            new_id = f"{c.code}_{to_sec}_{uuid.uuid4().hex[:4].upper()}"
            app_data['courses'].append(Course(
                id=new_id, name=c.name, code=c.code, section_id=to_sec,
                l=c.l, t=c.t, p=c.p, faculty_ids=list(c.faculty_ids),
                assistant_faculty_ids=list(c.assistant_faculty_ids),
                room_type=c.room_type, required_room_id=c.required_room_id,
                lab_batches=target_batches if c.p > 0 and target_batches else [],
                department_id=target_sec_obj.department_id
            ))
            cloned += 1
    save_data(app_data)
    return jsonify({'status': 'ok', 'cloned': cloned})


@app.route('/api/courses/<course_id>', methods=['DELETE', 'PUT'])
@login_required([UserRole.COORDINATOR])
def modify_course(course_id):
    user = current_user()
    target_course = next((c for c in app_data['courses'] if c.id == course_id), None)
    if not target_course:
        return jsonify({'error': 'Course not found'}), 404
    if user.department_id and target_course.department_id and target_course.department_id != user.department_id:
        return jsonify({'error': 'You can only modify courses in your own department'}), 403

    if request.method == 'DELETE':
        app_data['courses'] = [c for c in app_data['courses'] if c.id != course_id]
        _invalidate_stale_schedule(dept_id=target_course.department_id, course_id=course_id)
        save_data(app_data)
        return jsonify({'status': 'ok'})

    try:
        data = request.get_json()
        l_hrs = float(data.get('l', 0))
        t_hrs = float(data.get('t', 0))
        p_hrs = float(data.get('p', 0))
        if l_hrs < 0 or t_hrs < 0 or p_hrs < 0 or (l_hrs + t_hrs + p_hrs) <= 0:
            return jsonify({'error': 'L, T, P hours must be non-negative and total > 0'}), 400
        ch = _parse_validate_contact_hours(l_hrs, t_hrs, data.get('contact_hours'), p_hrs)
        for idx, c in enumerate(app_data['courses']):
            if c.id == course_id:
                app_data['courses'][idx] = Course(
                    id=course_id,
                    name=data['name'],
                    code=data['code'],
                    section_id=data['section_id'],
                    l=l_hrs,
                    t=t_hrs,
                    p=p_hrs,
                    faculty_ids=data.get('faculty_ids', []),
                    assistant_faculty_ids=data.get('assistant_faculty_ids', []),
                    room_type=data.get('room_type', RoomType.THEORY_ROOM),
                    required_room_id=data.get('required_room_id') or None,
                    lab_batches=data.get('lab_batches', []),
                    department_id=user.department_id or data.get('department_id', c.department_id) or None,
                    course_category=data.get('course_category', getattr(c, 'course_category', 'REGULAR')) or 'REGULAR',
                    linked_section_ids=data.get('linked_section_ids', getattr(c, 'linked_section_ids', [])),
                    sync_group_id=data.get('sync_group_id') if 'sync_group_id' in data else getattr(c, 'sync_group_id', None),
                    student_count=int(data['student_count']) if data.get('student_count') else None,
                    contact_hours=ch
                )
                _invalidate_stale_schedule(dept_id=c.department_id, course_id=course_id)
                save_data(app_data)
                return jsonify({'status': 'ok'})
        return jsonify({'error': 'Course not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/courses/<course_id>/split', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def split_course_into_batches(course_id):
    """Split a high-enrollment elective/bridge course into two half-size offerings."""
    user = current_user()
    c = next((x for x in app_data['courses'] if x.id == course_id), None)
    if not c:
        return jsonify({'error': 'Course not found'}), 404
    if user.department_id and c.department_id and c.department_id != user.department_id:
        return jsonify({'error': 'You can only split courses in your own department'}), 403

    total = int(c.student_count or 100)
    half1 = (total + 1) // 2
    half2 = total - half1
    c.student_count = half1
    if not c.name.endswith('(Batch 1)'):
        c.name = f"{c.name} (Batch 1)"

    new_id = f"{c.id}_B2"
    if any(x.id == new_id for x in app_data['courses']):
        new_id = f"{c.id}_{uuid.uuid4().hex[:4].upper()}"
    b2 = Course(
        id=new_id,
        name=c.name.replace('(Batch 1)', '(Batch 2)'),
        code=c.code,
        section_id=c.section_id,
        l=c.l, t=c.t, p=c.p,
        faculty_ids=list(c.faculty_ids),
        assistant_faculty_ids=list(c.assistant_faculty_ids),
        room_type=c.room_type,
        required_room_id=None,
        lab_batches=list(c.lab_batches),
        department_id=c.department_id,
        course_category=getattr(c, 'course_category', 'ELECTIVE'),
        linked_section_ids=list(getattr(c, 'linked_section_ids', []) or []),
        sync_group_id=f"{c.sync_group_id}_B2" if getattr(c, 'sync_group_id', None) else None,
        student_count=half2
    )
    app_data['courses'].append(b2)
    _invalidate_stale_schedule(dept_id=c.department_id, course_id=c.id)
    save_data(app_data)
    return jsonify({'status': 'ok', 'batch_1': c.to_dict(), 'batch_2': b2.to_dict()})


# ---------------------------------------------------------------------------
# Time Slots & Generate API (with Multi-Department Locking)
# ---------------------------------------------------------------------------
@app.route('/api/time-slots', methods=['GET'])
def get_time_slots():
    dept = _effective_dept(current_user(), request.args.get('department_id'))
    cfg = _get_dept_config(dept)
    if not cfg:
        return jsonify({'error': 'Configuration not set. Please save config first.'}), 400
    slots = generate_time_slots(cfg)
    return jsonify([s.to_dict() for s in slots])


@app.route('/api/generate', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def generate_timetable():
    user = current_user()
    with _state_lock:
        dept_id = user.department_id
        cfg = _get_dept_config(dept_id)
        if not cfg:
            return jsonify({'error': 'Configuration not set. Please save Working Configuration for your department first.'}), 400
        if not app_data['rooms']:
            return jsonify({'error': 'No rooms defined. Super Admin must create rooms and assign them to departments.'}), 400

        dept_courses = [c for c in app_data['courses'] if not dept_id or c.department_id == dept_id]
        if not dept_courses:
            return jsonify({'error': f'No courses defined for department {dept_id or "All"}'}), 400

        try:
            cs = app_data.get('constraint_settings', {})

            # Cross-Department Shared Room & Shared Faculty Locking:
            # Lock all already-scheduled assignments from OTHER departments!
            locked = []
            other_assignments = []
            prev_engine = app_data.get('engine')
            fac_map = {f.id: f for f in app_data['faculty']}
            room_map = {r.id: r for r in app_data['rooms']}
            if dept_id and prev_engine and prev_engine.assignments:
                for sess_id, assign in prev_engine.assignments.items():
                    sess = prev_engine.sessions_by_id.get(sess_id)
                    sec = prev_engine.sections_by_id.get(sess.section_id) if sess else None
                    sess_dept = (sess.department_id if sess else None) or (sec.department_id if sec else None)
                    if sess and sess_dept and sess_dept != dept_id:
                        rm = room_map.get(assign.room_id)
                        rm_shared = bool(rm and (rm.is_shared or dept_id in (rm.assigned_departments or [])))
                        shared_fids = [
                            fid for fid in (sess.faculty_ids or [])
                            if getattr(fac_map.get(fid), 'is_shared', False)
                        ]
                        locked.append({
                            'session_id': sess.id,
                            'day': assign.day,
                            'start_slot_index': assign.start_slot_index,
                            'duration_slots': sess.duration_slots,
                            'room_id': assign.room_id if rm_shared else None,
                            'section_id': sess.section_id,
                            'batch_id': sess.batch_id,
                            'faculty_ids': shared_fids,
                        })
                        other_assignments.append((sess, assign))

            engine = SchedulingEngine(
                config=cfg,
                courses=dept_courses,
                rooms=app_data['rooms'],
                faculty_list=app_data['faculty'],
                sections=app_data['sections'],
                batches=app_data['batches'],
                locked_assignments=locked,
                enforce_max_daily_hard=bool(cs.get('enforce_max_daily_hard', False)),
                enforce_max_consecutive_hard=bool(cs.get('enforce_max_consecutive_hard', False))
            )
            result = engine.solve()

            if result['status'] == 'success':
                # Merge with other departments' locked assignments into unified engine
                full_engine = SchedulingEngine(
                    config=cfg,
                    courses=app_data['courses'],
                    rooms=app_data['rooms'],
                    faculty_list=app_data['faculty'],
                    sections=app_data['sections'],
                    batches=app_data['batches'],
                    enforce_max_daily_hard=bool(cs.get('enforce_max_daily_hard', False)),
                    enforce_max_consecutive_hard=bool(cs.get('enforce_max_consecutive_hard', False)),
                    dept_time_slots=_all_dept_time_slots()
                )
                for sess, assign in other_assignments:
                    if sess.id in full_engine.sessions_by_id:
                        full_engine._assign(full_engine.sessions_by_id[sess.id], assign.day, assign.start_slot_index, assign.room_id)
                for sess_id, assign in engine.assignments.items():
                    if sess_id in full_engine.sessions_by_id:
                        full_engine._assign(full_engine.sessions_by_id[sess_id], assign.day, assign.start_slot_index, assign.room_id)

                all_formatted = full_engine._format_assignments()
                result['assignments'] = [a for a in all_formatted if not dept_id or a.get('department_id') == dept_id]
                app_data['engine'] = full_engine
                app_data['result'] = result
                _set_dept_state(dept_id or 'ALL', 'draft', '')
                save_data(app_data)

                pct = result['soft_score']['percentage']
                save_timetable_version(
                    version_id=f"VER_{uuid.uuid4().hex[:8].upper()}",
                    label=f"[{dept_id or 'ALL'}] Solve ({pct}%)",
                    score_pct=pct,
                    total_sessions=result['stats']['total_sessions'],
                    assignments_data=[a.to_dict() for a in full_engine.assignments.values()],
                    created_at=datetime.now().isoformat(timespec='seconds')
                )
                emit_notif('coordinator', f'{dept_id or "Dept"} Timetable Generated',
                           f"Generated {result['stats']['total_sessions']} sessions ({pct}% quality) with cross-dept lock. Ready for HOD submission.",
                           'success', target_entity_id=dept_id)
            return jsonify(result)
        except Exception as e:
            return jsonify({'error': str(e)}), 500


@app.route('/api/timetable/versions', methods=['GET'])
@login_required([UserRole.COORDINATOR, UserRole.ADMIN])
def list_versions():
    user = current_user()
    vers = get_timetable_versions()
    if user.role == UserRole.COORDINATOR and user.department_id:
        prefix = f"[{user.department_id}]"
        vers = [v for v in vers if v.get('label', '').startswith(prefix)]
    return jsonify(vers)


@app.route('/api/timetable/versions/<version_id>/restore', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def restore_version(version_id):
    user = current_user()
    dept_id = user.department_id
    with _state_lock:
        ver = get_timetable_version(version_id)
        if not ver:
            return jsonify({'error': 'Version not found'}), 404
        cfg = _get_dept_config(dept_id)
        if not cfg:
            return jsonify({'error': 'Configuration not set'}), 400

        engine = SchedulingEngine(
            config=cfg,
            courses=app_data['courses'],
            rooms=app_data['rooms'],
            faculty_list=app_data['faculty'],
            sections=app_data['sections'],
            batches=app_data['batches'],
        )
        engine._reset_schedules()

        # Preserve other departments' active assignments when restoring for a single department
        prev_engine = app_data.get('engine')
        if dept_id and prev_engine and prev_engine.assignments:
            for sess_id, assign in prev_engine.assignments.items():
                sess = engine.sessions_by_id.get(sess_id)
                sec = engine.sections_by_id.get(sess.section_id) if sess else None
                sess_dept = (sess.department_id if sess else None) or (sec.department_id if sec else None)
                if sess and sess_dept and sess_dept != dept_id:
                    engine._assign(sess, assign.day, assign.start_slot_index, assign.room_id)

        restored = 0
        for a in ver['assignments_data']:
            sess = engine.sessions_by_id.get(a['session_id'])
            if not sess:
                continue
            sec = engine.sections_by_id.get(sess.section_id)
            sess_dept = sess.department_id or (sec.department_id if sec else None)
            if dept_id and sess_dept and sess_dept != dept_id:
                continue
            if sess.id not in engine.assignments:
                engine._assign(sess, a['day'], int(a['start_slot_index']), a['room_id'])
                restored += 1

        from scheduler import compute_soft_score
        sc = compute_soft_score(list(engine.assignments.values()), engine.sessions, app_data['config'], engine.time_slots)
        app_data['engine'] = engine
        _set_dept_state(dept_id or 'ALL', 'draft', f"Restored from version: {ver['label']}")
        all_formatted = engine._format_assignments()
        scoped = [a for a in all_formatted if not dept_id or a.get('department_id') == dept_id]
        app_data['result'] = {
            'status': 'success',
            'assignments': scoped,
            'assignments_data': [a.to_dict() for a in engine.assignments.values()],
            'soft_score': sc,
        }
        save_data(app_data)
        return jsonify({'status': 'ok', 'restored_sessions': restored, 'soft_score': sc})


@app.route('/api/timetable/versions/<version_id>', methods=['DELETE'])
@login_required([UserRole.COORDINATOR])
def remove_version(version_id):
    delete_timetable_version(version_id)
    return jsonify({'status': 'ok'})


# ---------------------------------------------------------------------------
# Constraints Catalog & Settings API (Hard vs Soft)
# ---------------------------------------------------------------------------
@app.route('/api/constraints', methods=['GET', 'POST'])
@login_required([UserRole.COORDINATOR, UserRole.ADMIN])
def manage_constraints():
    cs = app_data.setdefault('constraint_settings', {
        'enforce_max_daily_hard': False,
        'enforce_max_consecutive_hard': False,
    })
    if request.method == 'POST':
        user = current_user()
        if user.role != UserRole.COORDINATOR:
            return jsonify({'error': 'Only Coordinator can update constraint settings'}), 403
        data = request.get_json() or {}
        cs['enforce_max_daily_hard'] = bool(data.get('enforce_max_daily_hard', False))
        cs['enforce_max_consecutive_hard'] = bool(data.get('enforce_max_consecutive_hard', False))

    hard_constraints = [
        {'name': 'Section Conflict Prevention', 'status': 'Always Hard', 'description': 'A section cannot have two theory sessions at the same day & slot.'},
        {'name': 'Batch Conflict Prevention', 'status': 'Always Hard', 'description': 'A lab batch cannot be double-booked; separate batches of a section can run labs concurrently.'},
        {'name': 'Faculty Clash Prevention', 'status': 'Always Hard', 'description': 'Primary and assistant faculty cannot teach two classes simultaneously.'},
        {'name': 'Room Clash Prevention', 'status': 'Always Hard', 'description': 'No two sessions can occupy the same room at the same time.'},
        {'name': 'Room Suitability & Capacity', 'status': 'Always Hard', 'description': 'Theory courses use Theory Rooms, Labs use Labs, and room capacity >= section/batch strength.'},
        {'name': 'Home-Room & Required-Room Binding', 'status': 'Always Hard', 'description': 'Respects section home_room_id (for theory) and course required_room_id.'},
        {'name': 'Consecutive Multi-Slot Labs', 'status': 'Always Hard', 'description': 'Multi-hour labs (2h/3h) are scheduled in contiguous slots without crossing lunch.'},
        {'name': 'Faculty Unavailability / Approved Leave', 'status': 'Always Hard', 'description': 'Never schedules a faculty member in slots marked Unavailable or approved Leave.'},
        {'name': 'Faculty Max Daily Hours (Strict)', 'status': 'Hard (Enabled)' if cs['enforce_max_daily_hard'] else 'Soft (Default)', 'toggle_key': 'enforce_max_daily_hard', 'enabled': cs['enforce_max_daily_hard'], 'description': 'When enabled, strictly caps daily hours per faculty; otherwise treated as a soft optimization goal.'},
        {'name': 'Faculty Max Consecutive Hours (Strict)', 'status': 'Hard (Enabled)' if cs['enforce_max_consecutive_hard'] else 'Soft (Default)', 'toggle_key': 'enforce_max_consecutive_hard', 'enabled': cs['enforce_max_consecutive_hard'], 'description': 'When enabled, strictly blocks > max consecutive hours (can block 3h labs + lecture); otherwise soft.'},
    ]
    soft_constraints = [
        {'name': 'Subject Distribution Across Week', 'weight': '20 pts', 'description': 'Spreads lectures of the same subject evenly across different days.'},
        {'name': 'No Same Subject Twice Same Day', 'weight': '15 pts', 'description': 'Avoids scheduling two theory lectures of the same course on the same day.'},
        {'name': 'Minimize Student Idle Gaps', 'weight': '15 pts', 'description': 'Keeps student daily schedules compact without empty periods between classes.'},
        {'name': 'Faculty Weekly Workload Balance', 'weight': '15 pts', 'description': 'Balances total weekly hours across faculty.'},
        {'name': 'Faculty Daily Balance', 'weight': '10 pts', 'description': 'Avoids overloading a faculty member on a single day.'},
        {'name': 'Consecutive Teaching Limit (<=3h)', 'weight': '15 pts', 'description': 'Penalizes >3 consecutive teaching hours when not enforced as a hard limit.'},
        {'name': 'Room Utilization Balance', 'weight': '10 pts', 'description': 'Distributes classes evenly across available rooms.'},
        {'name': 'Faculty Preferred Slots', 'weight': 'Bonus (+3/slot)', 'description': 'Prioritizes slots marked as Preferred in the Faculty Availability Matrix.'},
    ]
    return jsonify({
        'settings': cs,
        'hard_constraints': hard_constraints,
        'soft_constraints': soft_constraints,
    })


# ---------------------------------------------------------------------------
# Summary & Validation API
# ---------------------------------------------------------------------------
@app.route('/api/summary', methods=['GET'])
def get_summary():
    from scheduler import time_to_minutes
    user = current_user()
    dept = _effective_dept(user, request.args.get('department_id'))
    cfg = _get_dept_config(dept)
    courses = app_data['courses']
    sections = app_data['sections']
    batches = app_data['batches']
    faculty = app_data['faculty']
    rooms = app_data['rooms']
    if dept:
        sections = [s for s in sections if s.department_id == dept]
        sec_ids = {s.id for s in sections}
        batches = [b for b in batches if b.section_id in sec_ids]
        courses = [c for c in courses if c.department_id == dept or c.section_id in sec_ids]
        faculty = [f for f in faculty if f.department_id == dept or f.is_shared]
        rooms = [r for r in rooms if r.is_shared or dept in (r.assigned_departments or []) or not r.assigned_departments]

    theory_sessions = 0
    lab_sessions = 0
    lab_slots_needed = 0
    theory_slots_needed = 0
    total_weekly_hours = 0.0
    for c in courses:
        t_hrs = int(round(c.l + c.t))
        theory_sessions += t_hrs
        theory_slots_needed += t_hrs
        lb = len(c.lab_batches) if c.lab_batches else (1 if c.p > 0 else 0)
        if lb > 0 and c.p > 0:
            lab_sessions += lb
            lab_slots_needed += int(round(lb * c.p))
        total_weekly_hours += c.l + c.t + c.p

    slots_per_day = 0
    slots_per_week = 0
    blocks_per_day = 0
    max_run = 0
    if cfg:
        slots = generate_time_slots(cfg)
        slots_per_day = len(slots)
        slots_per_week = slots_per_day * len(cfg.working_days)
        cur_run = 0
        for idx_s, ts in enumerate(slots):
            if idx_s == 0:
                cur_run = 1
            else:
                gap = time_to_minutes(ts.start_time) - time_to_minutes(slots[idx_s - 1].end_time)
                if gap <= 20:
                    cur_run += 1
                else:
                    max_run = max(max_run, cur_run)
                    if cur_run >= 2:
                        blocks_per_day += 1
                    cur_run = 1
        max_run = max(max_run, cur_run)
        if cur_run >= 2:
            blocks_per_day += 1

    lab_rooms_cnt = len([r for r in rooms if r.room_type == RoomType.LAB])
    theory_rooms_cnt = len([r for r in rooms if r.room_type == RoomType.THEORY_ROOM])
    days_cnt = len(cfg.working_days) if cfg else 0
    total_lab_blocks = blocks_per_day * days_cnt * lab_rooms_cnt
    max_lab_slots = max((int(round(c.p * (60.0 / cfg.slot_duration_minutes))) for c in courses if c.p > 0), default=0) if cfg else 0

    warnings = []
    if cfg and max_lab_slots > max_run:
        warnings.append(
            f'Configuration breaks/lunch split the day into max {max_run}-slot blocks, but {max_lab_slots}-slot consecutive labs exist. Remove an afternoon/morning break or Load Sample Data.'
        )
    if cfg and lab_sessions > 0 and lab_rooms_cnt == 0:
        warnings.append('Lab sessions exist but 0 Lab rooms are defined.')
    if cfg and total_lab_blocks > 0 and lab_sessions > total_lab_blocks * 0.65:
        hint = 'Consider enabling Saturday in Configuration or adding a Lab room.' if days_cnt < 6 else 'Consider adding another Lab room.'
        warnings.append(
            f'Tight lab blocks: {lab_sessions} lab sessions ({lab_slots_needed} slots) across {days_cnt} days ({blocks_per_day * days_cnt} half-day blocks/lab room = {total_lab_blocks} total). {hint}'
        )
    if cfg and theory_slots_needed > slots_per_week * max(1, theory_rooms_cnt):
        warnings.append(f'Theory demand ({theory_slots_needed} slots) exceeds available theory room capacity.')

    return jsonify({
        'sections': len(sections),
        'batches': len(batches),
        'faculty': len(faculty),
        'rooms': len(rooms),
        'lab_rooms': lab_rooms_cnt,
        'theory_rooms': theory_rooms_cnt,
        'courses': len(courses),
        'theory_sessions_per_week': theory_sessions,
        'lab_sessions_per_week': lab_sessions,
        'lab_slots_needed': lab_slots_needed,
        'theory_slots_needed': theory_slots_needed,
        'total_weekly_session_hours': round(total_weekly_hours, 1),
        'slots_per_day': slots_per_day,
        'available_slots_per_week': slots_per_week,
        'blocks_per_room': blocks_per_day * days_cnt,
        'total_lab_blocks': total_lab_blocks,
        'working_days': cfg.working_days if cfg else [],
        'config_set': cfg is not None,
        'warnings': warnings,
    })


@app.route('/api/validation', methods=['GET'])
def validate_current_timetable():
    engine = app_data.get('engine')
    result = app_data.get('result')
    if not engine or not result or result.get('status') not in ('success', 'partial'):
        return jsonify({'error': 'No generated timetable to validate'}), 400

    report = validate_timetable(
        assignments=list(engine.assignments.values()),
        sessions_by_id=engine.sessions_by_id,
        sections_by_id=engine.sections_by_id,
        faculty_by_id=engine.faculty_by_id,
        rooms_by_id=engine.rooms_by_id,
        config=app_data['config'],
        time_slots=engine.time_slots,
        batches_by_id=engine.batches_by_id
    )
    return jsonify({'valid': report['is_valid'], 'conflicts': report['conflicts']})


# ---------------------------------------------------------------------------
# Timetable Approval Workflow API (Coordinator -> Admin)
# ---------------------------------------------------------------------------
@app.route('/api/timetable/status', methods=['GET'])
def get_timetable_status():
    user = current_user()
    dept = _effective_dept(user, request.args.get('department_id'))
    ds = _get_dept_state(dept)
    result = app_data.get('result')
    return jsonify({
        'has_timetable': bool(result and result.get('status') == 'success'),
        'department_id': dept,
        'approval_status': ds.get('approval_status', 'draft'),
        'approval_note': ds.get('approval_note', ''),
        'dept_schedules': {
            k: {'approval_status': v.get('approval_status', 'draft'), 'approval_note': v.get('approval_note', '')}
            for k, v in (app_data.get('dept_schedules') or {}).items()
        }
    })


@app.route('/api/timetable/submit-approval', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def submit_for_approval():
    user = current_user()
    dept = user.department_id or 'ALL'
    if not app_data.get('result') or app_data['result'].get('status') != 'success':
        return jsonify({'error': 'Generate a valid timetable before submitting for approval'}), 400
    curr_status = _get_dept_state(dept).get('approval_status', 'draft')
    if curr_status == 'pending_approval':
        return jsonify({'error': 'Timetable is already submitted and awaiting HOD approval.'}), 400
    if curr_status == 'approved':
        return jsonify({'error': 'Timetable is already approved. Edit or regenerate before re-submitting.'}), 400
    _set_dept_state(dept, 'pending_approval', '')
    save_data(app_data)
    emit_notif('hod', f'{dept} Timetable Pending Approval',
               f'{dept} Coordinator submitted a timetable for your HOD review and approval.',
               'warning', target_entity_id=dept)
    return jsonify({'status': 'ok', 'approval_status': 'pending_approval', 'department_id': dept})


@app.route('/api/timetable/approve', methods=['POST'])
@login_required([UserRole.HOD])
def hod_approve_timetable():
    user = current_user()
    data = request.get_json() or {}
    if data.get('department_id') and user.department_id and data.get('department_id') != user.department_id:
        return jsonify({'error': 'HOD can only approve/reject their own department timetable'}), 403
    dept = user.department_id or data.get('department_id') or 'ALL'
    decision = data.get('decision')  # 'approved' or 'rejected'
    note = (data.get('note') or '').strip()
    if decision not in ('approved', 'rejected'):
        return jsonify({'error': "Decision must be 'approved' or 'rejected'"}), 400
    if decision == 'rejected' and not note:
        return jsonify({'error': 'Rejection reason / feedback note is required'}), 400

    published = None
    if decision == 'approved' and app_data.get('engine'):
        all_a = app_data['engine']._format_assignments()
        published = [a for a in all_a if not dept or dept == 'ALL' or a.get('department_id') == dept]
    _set_dept_state(dept, decision, note, published=published)
    save_data(app_data)

    if decision == 'approved':
        emit_notif('coordinator', f'{dept} Timetable Approved & Published',
                   f'HOD approved and published {dept} timetable.{(" Note: " + note) if note else ""}',
                   'success', target_entity_id=dept)
        emit_notif('faculty', f'{dept} Timetable Published',
                   f'The {dept} academic timetable has been approved and published by HOD.', 'success',
                   target_entity_id=dept)
        emit_notif('student', f'{dept} Timetable Published',
                   f'Your {dept} class timetable has been approved and published.', 'success',
                   target_entity_id=dept)
    else:
        emit_notif('coordinator', f'{dept} Timetable Rejected by HOD',
                   f'HOD rejected {dept} timetable.{(" Reason: " + note) if note else " Please review and re-submit."}',
                   'error', target_entity_id=dept)
    return jsonify({'status': 'ok', 'approval_status': decision, 'approval_note': note, 'department_id': dept})


@app.route('/api/timetable/diff', methods=['GET'])
@login_required([UserRole.ADMIN, UserRole.HOD, UserRole.COORDINATOR])
def get_timetable_diff():
    user = current_user()
    dept = _effective_dept(user, request.args.get('department_id'))
    ds = _get_dept_state(dept)
    prev_list = ds.get('published_assignments') or []
    engine = app_data.get('engine')
    curr_list = engine._format_assignments() if engine and app_data.get('result', {}).get('status') == 'success' else []
    if dept:
        curr_list = [a for a in curr_list if a.get('department_id') == dept]

    if not prev_list:
        return jsonify({'has_previous': False, 'changes': []})

    prev_map = {a['session_id']: a for a in prev_list}
    curr_map = {a['session_id']: a for a in curr_list}
    changes = []

    for sid, c_a in curr_map.items():
        p_a = prev_map.get(sid)
        if not p_a:
            changes.append({
                'session_id': sid,
                'course_code': c_a['course_code'],
                'course_name': c_a['course_name'],
                'section_name': c_a['section_name'],
                'batch_name': c_a['batch_name'],
                'faculty_name': c_a['faculty_name'],
                'change_type': 'added',
                'old_slot': 'Not scheduled',
                'new_slot': f"{c_a['day']} {c_a['time_start']}-{c_a['time_end']} ({c_a['room_name']})"
            })
        elif (p_a['day'] != c_a['day'] or p_a['time_start'] != c_a['time_start'] or p_a['room_id'] != c_a['room_id']):
            changes.append({
                'session_id': sid,
                'course_code': c_a['course_code'],
                'course_name': c_a['course_name'],
                'section_name': c_a['section_name'],
                'batch_name': c_a['batch_name'],
                'faculty_name': c_a['faculty_name'],
                'change_type': 'modified',
                'old_slot': f"{p_a['day']} {p_a['time_start']}-{p_a['time_end']} ({p_a['room_name']})",
                'new_slot': f"{c_a['day']} {c_a['time_start']}-{c_a['time_end']} ({c_a['room_name']})"
            })

    for sid, p_a in prev_map.items():
        if sid not in curr_map:
            changes.append({
                'session_id': sid,
                'course_code': p_a['course_code'],
                'course_name': p_a['course_name'],
                'section_name': p_a['section_name'],
                'batch_name': p_a['batch_name'],
                'faculty_name': p_a['faculty_name'],
                'change_type': 'removed',
                'old_slot': f"{p_a['day']} {p_a['time_start']}-{p_a['time_end']} ({p_a['room_name']})",
                'new_slot': 'Removed'
            })

    return jsonify({'has_previous': True, 'changes': changes})


# ---------------------------------------------------------------------------
# Timetable Views API
# ---------------------------------------------------------------------------
@app.route('/api/timetable/master', methods=['GET'])
@login_required([UserRole.ADMIN, UserRole.HOD, UserRole.COORDINATOR])
def get_master_timetable():
    user = current_user()
    dept = _effective_dept(user, request.args.get('department_id'))
    err = _check_view_access(user, dept)
    if err:
        return err
    engine = _get_view_engine(user, dept)
    if not engine or not engine.assignments:
        return jsonify([])
    rows = engine._format_assignments()
    if dept:
        rows = [r for r in rows if r.get('department_id') == dept]
    return jsonify(rows)


@app.route('/api/timetable/master-grid', methods=['GET'])
@login_required([UserRole.ADMIN, UserRole.HOD, UserRole.COORDINATOR])
def get_master_grid():
    user = current_user()
    dept = _effective_dept(user, request.args.get('department_id'))
    err = _check_view_access(user, dept)
    if err:
        return err
    engine = _get_view_engine(user, dept)
    if not engine or not engine.assignments:
        return jsonify({'has_timetable': False, 'days': [], 'slots': [], 'sections': []})
    days = engine.config.working_days
    slots = [{'index': s.index, 'start_time': s.start_time, 'end_time': s.end_time} for s in engine.time_slots]
    sections_data = []
    for sec in app_data['sections']:
        if dept and sec.department_id != dept:
            continue
        sv = engine.get_section_view(sec.id)
        sections_data.append({
            'id': sec.id,
            'name': sec.name,
            'department_id': sec.department_id,
            'grid': sv['grid']
        })
    return jsonify({'days': days, 'slots': slots, 'sections': sections_data})


@app.route('/api/timetable/section/<section_id>', methods=['GET'])
@login_required()
def get_section_timetable(section_id):
    user = current_user()
    resolved_sec = next(
        (s for s in app_data['sections'] if s.id == section_id or s.name.lower() == section_id.lower()),
        None
    )
    target_id = resolved_sec.id if resolved_sec else section_id
    target_dept = resolved_sec.department_id if resolved_sec else user.department_id

    err = _check_view_access(user, target_dept)
    if err:
        return err

    if user.role == UserRole.STUDENT and user.linked_entity_id:
        allowed_sec = next(
            (s for s in app_data['sections'] if s.id == user.linked_entity_id or s.name.lower() == user.linked_entity_id.lower()),
            None
        )
        allowed_id = allowed_sec.id if allowed_sec else user.linked_entity_id
        if target_id != allowed_id:
            return jsonify({'error': f'Students can only view their own section ({user.linked_entity_id})'}), 403

    if user.role == UserRole.FACULTY and user.linked_entity_id:
        taught = _faculty_taught_sections(user.linked_entity_id)
        if target_id not in taught:
            return jsonify({'error': 'You can only view sections you teach'}), 403

    engine = _get_view_engine(user, target_dept)
    if not engine or not engine.assignments:
        return jsonify({'has_timetable': False, 'days': [], 'slots': [], 'grid': {}})
    return jsonify(engine.get_section_view(target_id))


@app.route('/api/timetable/faculty/<faculty_id>', methods=['GET'])
@login_required([UserRole.ADMIN, UserRole.HOD, UserRole.COORDINATOR, UserRole.FACULTY])
def get_faculty_timetable(faculty_id):
    user = current_user()
    fac = next((f for f in app_data['faculty'] if f.id == faculty_id), None)
    target_dept = fac.department_id if fac else user.department_id
    err = _check_view_access(user, target_dept)
    if err:
        return err
    if user.role == UserRole.FACULTY:
        if user.linked_entity_id and user.linked_entity_id != faculty_id:
            return jsonify({'error': 'Faculty can only view their own personal timetable'}), 403
    engine = _get_view_engine(user, target_dept)
    if not engine or not engine.assignments:
        return jsonify({'has_timetable': False, 'days': [], 'slots': [], 'grid': {}})
    return jsonify(engine.get_faculty_view(faculty_id))


@app.route('/api/timetable/room/<room_id>', methods=['GET'])
@login_required([UserRole.ADMIN, UserRole.HOD, UserRole.COORDINATOR, UserRole.FACULTY])
def get_room_timetable(room_id):
    user = current_user()
    err = _check_view_access(user, user.department_id)
    if err:
        return err
    engine = _get_view_engine(user, user.department_id)
    if not engine or not engine.assignments:
        return jsonify({'has_timetable': False, 'days': [], 'slots': [], 'grid': {}})
    return jsonify(engine.get_room_view(room_id))


# ---------------------------------------------------------------------------
# Drag-and-Drop Timetable Editing API
# ---------------------------------------------------------------------------
@app.route('/api/timetable/check-move', methods=['POST'])
@login_required([UserRole.ADMIN, UserRole.COORDINATOR])
def api_check_move():
    engine = app_data.get('engine')
    if not engine:
        return jsonify({'error': 'No active timetable'}), 400
    data = request.get_json() or {}
    res = check_move_validity(
        engine,
        data.get('session_id'),
        data.get('target_day'),
        int(data.get('target_slot_index', 0)),
        data.get('target_room_id') or None
    )
    return jsonify(res)


@app.route('/api/timetable/move', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def api_execute_move():
    with _state_lock:
        engine = app_data.get('engine')
        if not engine:
            return jsonify({'error': 'No active timetable'}), 400
        data = request.get_json() or {}
        res = execute_move(
            engine,
            data.get('session_id'),
            data.get('target_day'),
            int(data.get('target_slot_index', 0)),
            data.get('target_room_id') or None
        )
        if res['status'] == 'error':
            res['error'] = '; '.join(res.get('conflicts', [])) or 'Invalid move'
            return jsonify(res), 400

        user = current_user()
        dept = user.department_id or 'ALL'
        was_approved = _get_dept_state(dept).get('approval_status') == 'approved'
        if was_approved:
            _set_dept_state(dept, 'draft', 'Modified via Drag & Drop — HOD re-approval required')
            emit_notif('coordinator', f'{dept} Re-Approval Required',
                       'You modified an approved timetable. Status reverted to Draft — please re-submit to HOD.',
                       'warning', target_entity_id=dept)
            emit_notif('hod', f'{dept} Published Timetable Modified',
                       f'{dept} Coordinator edited the approved timetable. Awaiting re-submission.',
                       'warning', target_entity_id=dept)
        _sync_engine_to_result()
        res['reapproval_required'] = was_approved
        return jsonify(res)


# ---------------------------------------------------------------------------
# Teacher Requests API (Faculty -> Coordinator)
# ---------------------------------------------------------------------------
@app.route('/api/requests', methods=['GET', 'POST'])
@login_required()
def manage_teacher_requests():
    user = current_user()
    fac_map = {f.id: f.name for f in app_data['faculty']}
    fac_dept = {f.id: f.department_id for f in app_data['faculty']}
    if request.method == 'GET':
        reqs = app_data.get('teacher_requests', [])
        if user.role == UserRole.FACULTY and user.linked_entity_id:
            reqs = [r for r in reqs if r.faculty_id == user.linked_entity_id]
        elif user.role in (UserRole.COORDINATOR, UserRole.HOD) and user.department_id:
            reqs = [r for r in reqs if (r.department_id or fac_dept.get(r.faculty_id)) == user.department_id]
        out = []
        for r in reqs:
            d = r.to_dict()
            d['faculty_name'] = fac_map.get(r.faculty_id, r.faculty_id)
            out.append(d)
        return jsonify(out)

    if user.role not in (UserRole.FACULTY, UserRole.COORDINATOR, UserRole.ADMIN):
        return jsonify({'error': 'Only Faculty or Coordinators can submit requests'}), 403

    data = request.get_json() or {}
    fac_id = user.linked_entity_id if (user.role == UserRole.FACULTY and user.linked_entity_id) else (data.get('faculty_id') or user.linked_entity_id)
    if not fac_id:
        return jsonify({'error': 'faculty_id is required'}), 400
    if not data.get('day') or not data.get('request_type'):
        return jsonify({'error': 'day and request_type are required'}), 400

    slot_idx = data.get('slot_index')
    if slot_idx is not None and slot_idx != '' and slot_idx != 'ALL':
        slot_idx = int(slot_idx)
    else:
        slot_idx = None

    fac_obj = next((f for f in app_data['faculty'] if f.id == fac_id), None)
    dept_id = (fac_obj.department_id if fac_obj else None) or user.department_id
    req_obj = TeacherRequest(
        id=f"REQ_{uuid.uuid4().hex[:8].upper()}",
        faculty_id=fac_id,
        request_type=data['request_type'],
        day=data['day'],
        slot_index=slot_idx,
        reason=data.get('reason', ''),
        status='pending',
        created_at=datetime.now().isoformat(timespec='seconds'),
        department_id=dept_id
    )
    app_data['teacher_requests'].insert(0, req_obj)
    save_data(app_data)
    fname = fac_obj.name if fac_obj else fac_id
    emit_notif('coordinator', 'New Faculty Request',
               f'{fname} requested {req_obj.request_type} for {req_obj.day}.', 'info',
               target_entity_id=dept_id)
    return jsonify({'status': 'ok', 'request': req_obj.to_dict()})


@app.route('/api/requests/<req_id>', methods=['DELETE'])
@login_required([UserRole.FACULTY, UserRole.COORDINATOR])
def delete_teacher_request(req_id):
    user = current_user()
    for idx, req_obj in enumerate(app_data.get('teacher_requests', [])):
        if req_obj.id == req_id:
            if user.role == UserRole.FACULTY and user.linked_entity_id and req_obj.faculty_id != user.linked_entity_id:
                return jsonify({'error': 'You can only delete your own requests'}), 403
            app_data['teacher_requests'].pop(idx)
            save_data(app_data)
            return jsonify({'status': 'ok'})
    return jsonify({'error': 'Request not found'}), 404


@app.route('/api/requests/<req_id>/decision', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def decide_teacher_request(req_id):
    user = current_user()
    data = request.get_json() or {}
    decision = data.get('decision')  # 'approved' or 'rejected'
    note = (data.get('note') or '').strip()
    if decision not in ('approved', 'rejected'):
        return jsonify({'error': "Decision must be 'approved' or 'rejected'"}), 400
    if decision == 'rejected' and not note:
        return jsonify({'error': 'Rejection reason / feedback note is required'}), 400

    for req_obj in app_data.get('teacher_requests', []):
        if req_obj.id == req_id:
            fac = next((f for f in app_data['faculty'] if f.id == req_obj.faculty_id), None)
            req_dept = req_obj.department_id or (fac.department_id if fac else None)
            if user.department_id and req_dept and req_dept != user.department_id:
                return jsonify({'error': 'You can only decide requests for your own department'}), 403
            req_obj.status = decision
            req_obj.coordinator_note = note

            # Apply approved unavailability / leave / preference to Faculty record
            if decision == 'approved':
                fac = next((f for f in app_data['faculty'] if f.id == req_obj.faculty_id), None)
                if fac:
                    slot_key = f"{req_obj.day}|{'ALL' if req_obj.slot_index is None else req_obj.slot_index}"
                    if req_obj.request_type in ('unavailability', 'leave'):
                        if slot_key not in fac.unavailable_slots:
                            fac.unavailable_slots.append(slot_key)
                    elif req_obj.request_type == 'preference':
                        if slot_key not in fac.preferred_slots:
                            fac.preferred_slots.append(slot_key)

            save_data(app_data)
            emit_notif('faculty', f'Request {decision.title()}',
                       f'Coordinator {decision} your {req_obj.request_type} request for {req_obj.day}.',
                       'success' if decision == 'approved' else 'error',
                       target_entity_id=req_obj.faculty_id)
            return jsonify({'status': 'ok', 'request': req_obj.to_dict()})

    return jsonify({'error': 'Request not found'}), 404


# ---------------------------------------------------------------------------
# Student Free Lab Finder API
# ---------------------------------------------------------------------------
@app.route('/api/labs/free', methods=['GET'])
def api_free_labs():
    user = current_user()
    day = request.args.get('day') or None
    slot_raw = request.args.get('slot_index')
    slot_idx = int(slot_raw) if slot_raw not in (None, '') else None
    dept = request.args.get('department_id') or (user.department_id if user and user.role in (UserRole.COORDINATOR, UserRole.HOD, UserRole.STUDENT, UserRole.FACULTY) else None)
    ds = _get_dept_state(dept) if dept else {}
    dept_status = ds.get('approval_status', 'draft') if dept else app_data.get('approval_status', 'draft')
    has_pub = bool(ds.get('published_assignments')) or (dept_status == 'approved')
    eng = _get_view_engine(user, dept)
    cfg = _get_dept_config(dept)
    data = get_free_labs(eng, app_data['rooms'], cfg, day, slot_idx, dept)
    data['published'] = has_pub
    return jsonify(data)


# ---------------------------------------------------------------------------
# Export (CSV & Excel) and Analytics API
# ---------------------------------------------------------------------------
def _get_scoped_export_rows(user):
    """Return timetable rows scoped to the user's role/department after checking approval access."""
    dept = _effective_dept(user, request.args.get('department_id'))
    err = _check_view_access(user, dept)
    if err:
        return None, err
    engine = _get_view_engine(user, dept)
    if not engine or not engine.assignments:
        return None, (jsonify({'error': 'No generated timetable to export'}), 400)
    rows = engine._format_assignments()
    if dept:
        rows = [r for r in rows if r.get('department_id') == dept]
    if user.role == UserRole.FACULTY and user.linked_entity_id:
        rows = [r for r in rows if user.linked_entity_id in (r.get('faculty_ids') or []) or r.get('faculty_id') == user.linked_entity_id]
    elif user.role == UserRole.STUDENT and user.linked_entity_id:
        rows = [r for r in rows if r.get('section_id') == user.linked_entity_id or user.linked_entity_id in (r.get('linked_section_ids') or [])]
    return rows, None


@app.route('/api/timetable/export/csv', methods=['GET'])
@login_required()
def export_timetable_csv():
    rows, err = _get_scoped_export_rows(current_user())
    if err:
        return err
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Day', 'Start', 'End', 'Section', 'Batch', 'Department', 'Course Code', 'Course Name', 'Type', 'Faculty', 'Room'])
    for r in rows:
        writer.writerow([
            r['day'], r['time_start'], r['time_end'], r['section_name'],
            r['batch_name'], r.get('department_id') or '', r['course_code'],
            r['course_name'], r['course_type'], r['faculty_name'], r['room_name']
        ])
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=campusgrid_timetable.csv'}
    )


@app.route('/api/timetable/export/excel', methods=['GET'])
@login_required()
def export_timetable_excel():
    rows, err = _get_scoped_export_rows(current_user())
    if err:
        return err

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Master Timetable'
    headers = ['Day', 'Start', 'End', 'Section', 'Batch', 'Department', 'Course Code', 'Course Name', 'Type', 'Faculty', 'Room']
    ws.append(headers)
    header_fill = PatternFill(start_color='3E2723', end_color='3E2723', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center')

    for r in rows:
        ws.append([
            r['day'], r['time_start'], r['time_end'], r['section_name'],
            r['batch_name'], r.get('department_id') or '', r['course_code'],
            r['course_name'], r['course_type'], r['faculty_name'], r['room_name']
        ])

    for col in ws.columns:
        max_len = max(len(str(c.value or '')) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 36)

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return send_file(
        bio,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='campusgrid_timetable.xlsx'
    )


@app.route('/api/analytics', methods=['GET'])
def get_analytics():
    from scheduler import compute_soft_score
    user = current_user()
    dept = _effective_dept(user, request.args.get('department_id'))
    engine = app_data.get('engine')
    cfg = _get_dept_config(dept)
    total_slots = (len(generate_time_slots(cfg)) * len(cfg.working_days)) if cfg else 0

    rooms_list = app_data['rooms']
    faculty_list = app_data['faculty']
    if dept:
        rooms_list = [r for r in rooms_list if r.is_shared or dept in (r.assigned_departments or []) or not r.assigned_departments]
        faculty_list = [f for f in faculty_list if f.department_id == dept or f.is_shared]

    room_stats = []
    for r in rooms_list:
        used = 0
        if engine:
            for d_sched in engine.room_schedule.get(r.id, {}).values():
                used += len(d_sched)
        pct = round((used / total_slots) * 100, 1) if total_slots > 0 else 0
        room_stats.append({'id': r.id, 'name': r.name, 'type': r.room_type, 'used_slots': used, 'total_slots': total_slots, 'utilization_pct': pct})

    faculty_stats = []
    for f in faculty_list:
        used = 0
        if engine:
            for d_sched in engine.faculty_schedule.get(f.id, {}).values():
                used += len(d_sched)
        faculty_stats.append({'id': f.id, 'name': f.name, 'department_id': f.department_id, 'weekly_hours': used, 'max_daily_hours': f.max_daily_hours})

    soft_score = None
    total_sessions = 0
    theory_sessions = 0
    lab_sessions = 0
    if engine and engine.assignments and cfg:
        dept_assignments = []
        dept_sessions = [s for s in engine.sessions if not dept or s.department_id == dept]
        for sess_id, asgn in engine.assignments.items():
            s = engine.sessions_by_id.get(sess_id)
            if s:
                if dept and s.department_id != dept:
                    continue
                dept_assignments.append(asgn)
                total_sessions += 1
                if s.course_type == 'LAB':
                    lab_sessions += 1
                else:
                    theory_sessions += 1
        if total_sessions > 0:
            soft_score = compute_soft_score(dept_assignments, dept_sessions, cfg, engine.time_slots)

    fac_dept_map = {f.id: f.department_id for f in app_data['faculty']}
    reqs = app_data.get('teacher_requests', [])
    if dept:
        reqs = [r for r in reqs if (r.department_id or fac_dept_map.get(r.faculty_id)) == dept]
    dept_state = _get_dept_state(dept) if dept else {'approval_status': app_data.get('approval_status', 'draft')}
    sections_count = len([s for s in app_data['sections'] if not dept or s.department_id == dept])

    return jsonify({
        'department_id': dept,
        'sections_count': sections_count,
        'approval_status': dept_state.get('approval_status', 'draft'),
        'dept_schedules': app_data.get('dept_schedules', {}),
        'total_slots_per_room': total_slots,
        'total_sessions': total_sessions,
        'theory_sessions': theory_sessions,
        'lab_sessions': lab_sessions,
        'soft_score': soft_score,
        'room_stats': room_stats,
        'faculty_stats': faculty_stats,
        'pending_requests': len([r for r in reqs if r.status == 'pending']),
    })


# ---------------------------------------------------------------------------
# Demo Data and Clear API
# ---------------------------------------------------------------------------
@app.route('/api/load-demo', methods=['POST'])
@login_required([UserRole.ADMIN])
def load_demo():
    with _state_lock:
        try:
            data = request.get_json(silent=True) or {}
            scenario = data.get('scenario', 'standard')
            demo = get_demo_data(scenario)

            app_data['config'] = demo['config']
            app_data['departments'] = demo.get('departments', app_data['departments'])
            app_data['rooms'] = demo['rooms']
            app_data['faculty'] = demo['faculty']
            app_data['sections'] = demo['sections']
            app_data['batches'] = demo.get('batches', [])
            app_data['courses'] = demo['courses']
            app_data['teacher_requests'] = demo.get('teacher_requests', [])
            app_data['published_assignments'] = []
            app_data['dept_schedules'] = {}
            app_data['approval_status'] = 'draft'
            app_data['approval_note'] = ''
            app_data['engine'] = None
            app_data['result'] = None

            save_data(app_data)
            from database import get_connection
            conn = get_connection()
            try:
                with conn:
                    conn.execute("DELETE FROM timetable_versions")
                    conn.execute("DELETE FROM notifications")
            finally:
                conn.close()
            sync_demo_users(app_data['faculty'], app_data['sections'])
            return jsonify({'status': 'ok', 'scenario': scenario, 'message': f'Demo dataset ({scenario}) loaded successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500


@app.route('/api/clear', methods=['POST'])
@login_required([UserRole.ADMIN, UserRole.COORDINATOR])
def clear_data():
    with _state_lock:
        user = current_user()
        from database import get_connection
        if user.role == UserRole.COORDINATOR and user.department_id:
            dept = user.department_id
            removed_sec_ids = {s.id for s in app_data['sections'] if s.department_id == dept}
            app_data['sections'] = [s for s in app_data['sections'] if s.department_id != dept]
            app_data['batches'] = [b for b in app_data['batches'] if b.section_id not in removed_sec_ids]
            app_data['courses'] = [c for c in app_data['courses'] if c.department_id != dept and c.section_id not in removed_sec_ids]
            app_data['faculty'] = [f for f in app_data['faculty'] if f.department_id != dept or getattr(f, 'is_shared', False)]
            app_data['teacher_requests'] = [r for r in app_data.get('teacher_requests', []) if r.department_id != dept]
            app_data.setdefault('dept_schedules', {}).pop(dept, None)

            eng = app_data.get('engine')
            if eng and eng.assignments:
                kept = []
                for sess_id, asgn in eng.assignments.items():
                    s = eng.sessions_by_id.get(sess_id)
                    if s and s.department_id != dept:
                        kept.append((s, asgn))
                if not kept:
                    app_data['engine'] = None
                    app_data['result'] = None
                else:
                    new_eng = SchedulingEngine(
                        config=app_data['config'],
                        courses=app_data['courses'],
                        rooms=app_data['rooms'],
                        faculty_list=app_data['faculty'],
                        sections=app_data['sections'],
                        batches=app_data['batches'],
                        dept_time_slots=_all_dept_time_slots(),
                    )
                    new_eng._reset_schedules()
                    for s, asgn in kept:
                        if s.id in new_eng.sessions_by_id:
                            new_eng._assign(new_eng.sessions_by_id[s.id], asgn.day, asgn.start_slot_index, asgn.room_id)
                    app_data['engine'] = new_eng
                    _sync_engine_to_result()
            else:
                app_data['engine'] = None
                app_data['result'] = None

            save_data(app_data)
            conn = get_connection()
            try:
                with conn:
                    conn.execute("DELETE FROM timetable_versions WHERE label LIKE ?", (f"[{dept}]%",))
                    conn.execute("DELETE FROM notifications WHERE target_entity_id = ?", (dept,))
            finally:
                conn.close()
            sync_demo_users(app_data['faculty'], app_data['sections'])
            return jsonify({'status': 'ok', 'department_id': dept})

        for key in app_data:
            if key in ('config', 'engine', 'result'):
                app_data[key] = None
            elif key == 'approval_status':
                app_data[key] = 'draft'
            elif key == 'approval_note':
                app_data[key] = ''
            elif key == 'dept_schedules':
                app_data[key] = {}
            elif key == 'constraint_settings':
                app_data[key] = {'enforce_max_daily_hard': False, 'enforce_max_consecutive_hard': False}
            else:
                app_data[key] = []
        save_data(app_data)
        conn = get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM timetable_versions")
                conn.execute("DELETE FROM notifications")
        finally:
            conn.close()
        sync_demo_users([], [])
        return jsonify({'status': 'ok'})


# ---------------------------------------------------------------------------
# Excel Import & Template API
# ---------------------------------------------------------------------------
@app.route('/api/import-excel', methods=['POST'])
@login_required([UserRole.COORDINATOR])
def import_excel():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    file = request.files['file']
    if not file.filename or not file.filename.endswith('.xlsx'):
        return jsonify({'error': 'Please upload an Excel .xlsx file'}), 400

    temp_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'temp_upload.xlsx')
    file.save(temp_path)
    try:
        res = parse_excel(temp_path, existing_rooms=app_data['rooms'], existing_faculty=app_data['faculty'])
        if res.get('status') == 'error':
            return jsonify({'error': 'Validation failed', 'details': res.get('errors')}), 400

        data = res['data']
        if request.args.get('preview') == 'true':
            return jsonify({
                'status': 'ok',
                'counts': {
                    'faculty': len(data['faculty']),
                    'rooms': len(data['rooms']),
                    'sections': len(data['sections']),
                    'batches': len(data['batches']),
                    'courses': len(data['courses'])
                }
            })

        if not app_data.get('config'):
            app_data['config'] = WorkingConfig(
                working_days=['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'],
                start_time='09:00',
                end_time='17:00',
                slot_duration_minutes=60,
                breaks=[],
                lunch_start='13:00',
                lunch_end='14:00'
            )
        # Per-department non-destructive upsert when Coordinator belongs to a department
        with _state_lock:
            user = current_user()
            dept_id = user.department_id
            if dept_id:
                other_sec_ids = {s.id for s in app_data['sections'] if s.department_id and s.department_id != dept_id}
                sec_collisions = [s.id for s in data['sections'] if s.id in other_sec_ids]
                if sec_collisions:
                    return jsonify({'error': f"Section ID(s) {sec_collisions[:5]} already belong to another department."}), 400
                other_course_ids = {c.id for c in app_data['courses'] if c.department_id and c.department_id != dept_id}
                course_collisions = [c.id for c in data['courses'] if c.id in other_course_ids]
                if course_collisions:
                    return jsonify({'error': f"Course ID(s) {course_collisions[:5]} already belong to another department. Prefix course IDs with '{dept_id}_'."}), 400
                dept_sec_ids = {s.id for s in app_data['sections'] if s.department_id == dept_id} | {s.id for s in data['sections']}
                other_batch_sec = {b.id: b.section_id for b in app_data['batches'] if b.section_id not in dept_sec_ids}
                batch_collisions = [b.id for b in data['batches'] if b.id in other_batch_sec]
                if batch_collisions:
                    return jsonify({'error': f"Batch ID(s) {batch_collisions[:5]} already belong to another department. Prefix batch IDs with '{dept_id}_'."}), 400

                fac_map = {f.id: f for f in app_data['faculty']}
                for f in data['faculty']:
                    f.department_id = dept_id
                    fac_map[f.id] = f
                app_data['faculty'] = list(fac_map.values())

                sec_map = {s.id: s for s in app_data['sections']}
                for s in data['sections']:
                    s.department_id = dept_id
                    sec_map[s.id] = s
                app_data['sections'] = list(sec_map.values())

                batch_map = {b.id: b for b in app_data['batches']}
                for b in data['batches']:
                    batch_map[b.id] = b
                app_data['batches'] = list(batch_map.values())

                course_map = {c.id: c for c in app_data['courses']}
                for c in data['courses']:
                    c.department_id = dept_id
                    course_map[c.id] = c
                app_data['courses'] = list(course_map.values())

                _set_dept_state(dept_id, 'draft', '')
                _invalidate_stale_schedule(dept_id=dept_id)
            else:
                app_data['faculty'] = data['faculty']
                app_data['rooms'] = data['rooms']
                app_data['sections'] = data['sections']
                app_data['batches'] = data['batches']
                app_data['courses'] = data['courses']
                app_data['published_assignments'] = []
                app_data['approval_status'] = 'draft'
                app_data['approval_note'] = ''
                app_data['engine'] = None
                app_data['result'] = None

            save_data(app_data)
            sync_demo_users(app_data['faculty'], app_data['sections'])

        return jsonify({
            'status': 'ok',
            'message': 'Dataset successfully imported and persisted to SQLite',
            'counts': {
                'faculty': len(data['faculty']),
                'rooms': len(data['rooms']),
                'sections': len(data['sections']),
                'batches': len(data['batches']),
                'courses': len(data['courses'])
            }
        })
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass


@app.route('/api/download-template', methods=['GET'])
def download_template():
    tmpl_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'timetable_import_template.xlsx')
    if not os.path.exists(tmpl_path):
        generate_template(tmpl_path, prefill_user_data=True)
    return send_file(tmpl_path, as_attachment=True, download_name='timetable_import_template.xlsx')


# ---------------------------------------------------------------------------
# Server Entry Point
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    print("=" * 60)
    print("  CampusGrid — Academic Timetable & Resource Suite")
    print("  Open http://127.0.0.1:5000 in your browser")
    print("=" * 60)
    app.run(debug=True, port=5000)
