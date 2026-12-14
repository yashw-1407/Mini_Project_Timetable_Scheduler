"""
database.py - SQLite database persistence for CampusGrid.

Stores:
- Working configuration (working days, times, breaks)
- Departments, Users (Admin, Coordinator, Faculty, Student)
- Rooms, Faculty (with availability & workload limits), Sections, Batches, Courses
- Course-to-Faculty and Course-to-Batch relations
- Teacher Requests (unavailability, leave & slot preferences)
- Generated timetable assignments and approval metadata
"""

import os
import json
import sqlite3
import threading
from typing import Dict, Any, Optional, List
from werkzeug.security import generate_password_hash
from models import (
    WorkingConfig, Room, Faculty, Section, Batch, Course, RoomType,
    Department, User, UserRole, TeacherRequest
)

DB_FILE = os.environ.get(
    'DB_FILE',
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'autoschedule.db')
)
_lock = threading.RLock()


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or DB_FILE
    conn = sqlite3.connect(path, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
    cur = conn.execute(f"PRAGMA table_info({table})")
    existing = {row[1] for row in cur.fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db(db_path: Optional[str] = None) -> None:
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                conn.executescript("""
                CREATE TABLE IF NOT EXISTS departments (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    code TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    department_id TEXT,
                    linked_entity_id TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    slot_duration_minutes INTEGER NOT NULL,
                    lunch_start TEXT NOT NULL,
                    lunch_end TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS config_working_days (
                    day_order INTEGER PRIMARY KEY,
                    day_name TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS config_breaks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    break_order INTEGER NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rooms (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    room_type TEXT NOT NULL,
                    capacity INTEGER,
                    category TEXT,
                    department_id TEXT,
                    is_shared INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS faculty (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    department_id TEXT,
                    max_daily_hours INTEGER NOT NULL DEFAULT 4,
                    max_consecutive_hours INTEGER NOT NULL DEFAULT 3,
                    unavailable_slots TEXT NOT NULL DEFAULT '[]',
                    preferred_slots TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS sections (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    division TEXT NOT NULL,
                    strength INTEGER,
                    home_room_id TEXT,
                    department_id TEXT
                );

                CREATE TABLE IF NOT EXISTS batches (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    strength INTEGER,
                    home_room_id TEXT,
                    FOREIGN KEY (section_id) REFERENCES sections(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS courses (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    code TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    l REAL NOT NULL DEFAULT 0.0,
                    t REAL NOT NULL DEFAULT 0.0,
                    p REAL NOT NULL DEFAULT 0.0,
                    room_type TEXT NOT NULL DEFAULT 'THEORY_ROOM',
                    required_room_id TEXT,
                    department_id TEXT,
                    FOREIGN KEY (section_id) REFERENCES sections(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS course_faculty (
                    course_id TEXT NOT NULL,
                    faculty_id TEXT NOT NULL,
                    faculty_order INTEGER NOT NULL DEFAULT 0,
                    is_assistant INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (course_id, faculty_id, is_assistant),
                    FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE,
                    FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS course_lab_batches (
                    course_id TEXT NOT NULL,
                    batch_id TEXT NOT NULL,
                    batch_order INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (course_id, batch_id),
                    FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE,
                    FOREIGN KEY (batch_id) REFERENCES batches(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS timetable_assignments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    day TEXT NOT NULL,
                    start_slot_index INTEGER NOT NULL,
                    room_id TEXT NOT NULL,
                    course_name TEXT,
                    course_code TEXT,
                    section_name TEXT,
                    faculty_name TEXT,
                    room_name TEXT,
                    time_start TEXT,
                    time_end TEXT,
                    batch_name TEXT
                );

                CREATE TABLE IF NOT EXISTS timetable_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TABLE IF NOT EXISTS teacher_requests (
                    id TEXT PRIMARY KEY,
                    faculty_id TEXT NOT NULL,
                    request_type TEXT NOT NULL,
                    day TEXT NOT NULL,
                    slot_index INTEGER,
                    reason TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    coordinator_note TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    target_role TEXT NOT NULL,
                    target_entity_id TEXT,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    level TEXT NOT NULL DEFAULT 'info',
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS timetable_versions (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    score_pct REAL NOT NULL DEFAULT 0.0,
                    total_sessions INTEGER NOT NULL DEFAULT 0,
                    assignments_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS room_departments (
                    room_id TEXT NOT NULL,
                    department_id TEXT NOT NULL,
                    PRIMARY KEY (room_id, department_id),
                    FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE,
                    FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS department_schedules (
                    department_id TEXT PRIMARY KEY,
                    approval_status TEXT NOT NULL DEFAULT 'draft',
                    approval_note TEXT NOT NULL DEFAULT '',
                    published_assignments_json TEXT NOT NULL DEFAULT '[]'
                );
                """)

                # Safe schema migrations for existing DBs
                _ensure_column(conn, 'rooms', 'department_id', 'TEXT')
                _ensure_column(conn, 'rooms', 'is_shared', 'INTEGER NOT NULL DEFAULT 0')
                _ensure_column(conn, 'faculty', 'department_id', 'TEXT')
                _ensure_column(conn, 'faculty', 'is_shared', 'INTEGER NOT NULL DEFAULT 0')
                _ensure_column(conn, 'faculty', 'max_daily_hours', 'INTEGER NOT NULL DEFAULT 5')
                _ensure_column(conn, 'faculty', 'max_consecutive_hours', 'INTEGER NOT NULL DEFAULT 3')
                _ensure_column(conn, 'faculty', 'unavailable_slots', "TEXT NOT NULL DEFAULT '[]'")
                _ensure_column(conn, 'faculty', 'preferred_slots', "TEXT NOT NULL DEFAULT '[]'")
                _ensure_column(conn, 'sections', 'department_id', 'TEXT')
                _ensure_column(conn, 'courses', 'department_id', 'TEXT')
                _ensure_column(conn, 'courses', 'course_category', "TEXT NOT NULL DEFAULT 'REGULAR'")
                _ensure_column(conn, 'courses', 'linked_section_ids', "TEXT NOT NULL DEFAULT '[]'")
                _ensure_column(conn, 'courses', 'sync_group_id', 'TEXT')
                _ensure_column(conn, 'courses', 'student_count', 'INTEGER')
                _ensure_column(conn, 'courses', 'contact_hours', 'INTEGER NOT NULL DEFAULT 1')
                _ensure_column(conn, 'department_schedules', 'config_json', 'TEXT')
                _ensure_column(conn, 'teacher_requests', 'department_id', 'TEXT')
                _ensure_column(conn, 'timetable_versions', 'department_id', 'TEXT')

                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM config")
                if cur.fetchone()[0] == 0:
                    cur.execute("""
                        INSERT INTO config (id, start_time, end_time, slot_duration_minutes, lunch_start, lunch_end)
                        VALUES (1, '09:00', '17:00', 60, '13:00', '14:00')
                    """)
                    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
                    for idx, day in enumerate(days):
                        cur.execute("INSERT INTO config_working_days (day_order, day_name) VALUES (?, ?)", (idx, day))

                # Seed default departments if empty
                cur.execute("SELECT COUNT(*) FROM departments")
                if cur.fetchone()[0] == 0:
                    cur.execute("INSERT INTO departments (id, name, code) VALUES ('CS', 'Computer Science & Engineering', 'CSE')")
                    cur.execute("INSERT INTO departments (id, name, code) VALUES ('EC', 'Electronics & Communication', 'ECE')")

                # Seed default 5-role users if empty
                cur.execute("SELECT COUNT(*) FROM users")
                if cur.fetchone()[0] == 0:
                    default_users = [
                        ('U_ADMIN', 'admin', generate_password_hash('admin123'), 'Dr. A. Mehta (Super Admin)', UserRole.ADMIN, None, None),
                        ('U_HOD_CS', 'hod_cse', generate_password_hash('hod123'), 'Dr. R. Rao (CSE HOD)', UserRole.HOD, 'CS', None),
                        ('U_HOD_EC', 'hod_ece', generate_password_hash('hod123'), 'Dr. S. Iyer (ECE HOD)', UserRole.HOD, 'EC', None),
                        ('U_COORD_CS', 'coord_cse', generate_password_hash('coord123'), 'Prof. Kulkarni (CSE Coordinator)', UserRole.COORDINATOR, 'CS', None),
                        ('U_COORD_EC', 'coord_ece', generate_password_hash('coord123'), 'Prof. Nair (ECE Coordinator)', UserRole.COORDINATOR, 'EC', None),
                    ]
                    for uid, uname, phash, fname, role, dept, linked in default_users:
                        cur.execute(
                            """
                            INSERT INTO users (id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active)
                            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                            """,
                            (uid, uname, phash, fname, role, dept, linked)
                        )
        finally:
            conn.close()


def save_data(app_data: Dict[str, Any], db_path: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                cur = conn.cursor()
                cur.execute("DELETE FROM course_faculty")
                cur.execute("DELETE FROM course_lab_batches")
                cur.execute("DELETE FROM courses")
                cur.execute("DELETE FROM batches")
                cur.execute("DELETE FROM sections")
                cur.execute("DELETE FROM faculty")
                cur.execute("DELETE FROM rooms")
                cur.execute("DELETE FROM config_breaks")
                cur.execute("DELETE FROM config_working_days")
                cur.execute("DELETE FROM config")
                cur.execute("DELETE FROM timetable_assignments")
                cur.execute("DELETE FROM timetable_metadata")

                # Departments (only replace if provided in app_data)
                if app_data.get('departments') is not None:
                    cur.execute("DELETE FROM departments")
                    for d in app_data.get('departments', []):
                        cur.execute(
                            "INSERT INTO departments (id, name, code) VALUES (?, ?, ?)",
                            (d.id, d.name, d.code)
                        )

                # 1. Config
                cfg = app_data.get('config')
                if cfg:
                    cur.execute(
                        """
                        INSERT INTO config (id, start_time, end_time, slot_duration_minutes, lunch_start, lunch_end)
                        VALUES (1, ?, ?, ?, ?, ?)
                        """,
                        (cfg.start_time, cfg.end_time, int(cfg.slot_duration_minutes), cfg.lunch_start, cfg.lunch_end)
                    )
                    for idx, day in enumerate(cfg.working_days):
                        cur.execute("INSERT INTO config_working_days (day_order, day_name) VALUES (?, ?)", (idx, day))
                    for idx, brk in enumerate(cfg.breaks or []):
                        cur.execute(
                            "INSERT INTO config_breaks (break_order, start_time, end_time) VALUES (?, ?, ?)",
                            (idx, brk['start_time'], brk['end_time'])
                        )

                # 2. Rooms & Room-Department Mappings
                cur.execute("DELETE FROM room_departments")
                dept_ids_existing = {row[0] for row in cur.execute("SELECT id FROM departments").fetchall()}
                for r in app_data.get('rooms', []):
                    cur.execute(
                        "INSERT INTO rooms (id, name, room_type, capacity, category, department_id, is_shared) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (r.id, r.name, r.room_type, r.capacity, r.category, r.department_id, 1 if r.is_shared else 0)
                    )
                    assigned = getattr(r, 'assigned_departments', None) or ([r.department_id] if r.department_id else [])
                    for did in assigned:
                        if did in dept_ids_existing:
                            cur.execute(
                                "INSERT OR IGNORE INTO room_departments (room_id, department_id) VALUES (?, ?)",
                                (r.id, did)
                            )

                # 3. Faculty
                for f in app_data.get('faculty', []):
                    cur.execute(
                        """
                        INSERT INTO faculty (id, name, department_id, is_shared, max_daily_hours, max_consecutive_hours, unavailable_slots, preferred_slots)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f.id, f.name, f.department_id,
                            1 if getattr(f, 'is_shared', False) else 0,
                            int(getattr(f, 'max_daily_hours', 5) or 5),
                            int(getattr(f, 'max_consecutive_hours', 3) or 3),
                            json.dumps(getattr(f, 'unavailable_slots', []) or []),
                            json.dumps(getattr(f, 'preferred_slots', []) or [])
                        )
                    )

                # 4. Sections
                for s in app_data.get('sections', []):
                    cur.execute(
                        "INSERT INTO sections (id, name, semester, division, strength, home_room_id, department_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (s.id, s.name, int(s.semester), s.division, s.strength, s.home_room_id, s.department_id)
                    )

                # 5. Batches
                for b in app_data.get('batches', []):
                    cur.execute(
                        "INSERT INTO batches (id, name, section_id, strength, home_room_id) VALUES (?, ?, ?, ?, ?)",
                        (b.id, b.name, b.section_id, b.strength, b.home_room_id)
                    )

                # 6. Courses
                for c in app_data.get('courses', []):
                    cur.execute(
                        """
                        INSERT INTO courses (id, name, code, section_id, l, t, p, room_type, required_room_id, department_id, course_category, linked_section_ids, sync_group_id, student_count, contact_hours)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            c.id, c.name, c.code, c.section_id, float(c.l), float(c.t), float(c.p),
                            c.room_type, c.required_room_id, c.department_id,
                            getattr(c, 'course_category', 'REGULAR') or 'REGULAR',
                            json.dumps(getattr(c, 'linked_section_ids', []) or []),
                            getattr(c, 'sync_group_id', None) or None,
                            int(c.student_count) if getattr(c, 'student_count', None) else None,
                            max(1, int(getattr(c, 'contact_hours', 1) or 1)),
                        )
                    )
                    for f_idx, fid in enumerate(c.faculty_ids or []):
                        cur.execute(
                            "INSERT OR IGNORE INTO course_faculty (course_id, faculty_id, faculty_order, is_assistant) VALUES (?, ?, ?, 0)",
                            (c.id, fid, f_idx)
                        )
                    for f_idx, fid in enumerate(c.assistant_faculty_ids or []):
                        cur.execute(
                            "INSERT OR IGNORE INTO course_faculty (course_id, faculty_id, faculty_order, is_assistant) VALUES (?, ?, ?, 1)",
                            (c.id, fid, f_idx)
                        )
                    for b_idx, bid in enumerate(c.lab_batches or []):
                        cur.execute(
                            "INSERT OR IGNORE INTO course_lab_batches (course_id, batch_id, batch_order) VALUES (?, ?, ?)",
                            (c.id, bid, b_idx)
                        )

                # 7. Timetable Result & Approval Metadata
                approval_status = app_data.get('approval_status', 'draft')
                approval_note = app_data.get('approval_note', '')
                published_snap = app_data.get('published_assignments') or []
                cur.execute("INSERT OR REPLACE INTO timetable_metadata (key, value) VALUES ('approval_status', ?)", (str(approval_status),))
                cur.execute("INSERT OR REPLACE INTO timetable_metadata (key, value) VALUES ('approval_note', ?)", (str(approval_note),))
                cur.execute("INSERT OR REPLACE INTO timetable_metadata (key, value) VALUES ('published_assignments', ?)", (json.dumps(published_snap),))

                result = app_data.get('result')
                if result and isinstance(result, dict):
                    status = result.get('status', '')
                    cur.execute("INSERT OR REPLACE INTO timetable_metadata (key, value) VALUES ('status', ?)", (str(status),))
                    assignments = result.get('assignments', [])
                    for a in assignments:
                        cur.execute(
                            """
                            INSERT INTO timetable_assignments
                            (session_id, day, start_slot_index, room_id, course_name, course_code, section_name, faculty_name, room_name, time_start, time_end, batch_name)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                a.get('session_id', ''),
                                a.get('day', ''),
                                int(a.get('slot_index', a.get('start_slot_index', 0))),
                                a.get('room_id', ''),
                                a.get('course_name', ''),
                                a.get('course_code', ''),
                                a.get('section_name', ''),
                                a.get('faculty_name', ''),
                                a.get('room_name', ''),
                                a.get('time_start', ''),
                                a.get('time_end', ''),
                                a.get('batch_name', '')
                            )
                        )

                # 7b. Per-Department Schedule Approval States
                if app_data.get('dept_schedules') is not None:
                    cur.execute("DELETE FROM department_schedules")
                    for did, ds in app_data['dept_schedules'].items():
                        cur.execute(
                            """
                            INSERT INTO department_schedules (department_id, approval_status, approval_note, published_assignments_json, config_json)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (
                                did,
                                ds.get('approval_status', 'draft'),
                                ds.get('approval_note', ''),
                                json.dumps(ds.get('published_assignments') or []),
                                json.dumps(ds.get('config')) if ds.get('config') else None,
                            )
                        )

                # 8. Teacher Requests (if present in app_data)
                if app_data.get('teacher_requests') is not None:
                    cur.execute("DELETE FROM teacher_requests")
                    for tr in app_data['teacher_requests']:
                        cur.execute(
                            """
                            INSERT INTO teacher_requests (id, faculty_id, request_type, day, slot_index, reason, status, coordinator_note, created_at, department_id)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (tr.id, tr.faculty_id, tr.request_type, tr.day, tr.slot_index, tr.reason, tr.status, tr.coordinator_note, tr.created_at, getattr(tr, 'department_id', None))
                        )
        finally:
            conn.close()


def load_data(app_data: Dict[str, Any], db_path: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            cur = conn.cursor()

            # 0. Departments
            cur.execute("SELECT id, name, code FROM departments ORDER BY id")
            app_data['departments'] = [
                Department(id=r[0], name=r[1], code=r[2]) for r in cur.fetchall()
            ]

            # 1. Config
            cur.execute("SELECT start_time, end_time, slot_duration_minutes, lunch_start, lunch_end FROM config WHERE id = 1")
            cfg_row = cur.fetchone()
            if cfg_row:
                cur.execute("SELECT day_name FROM config_working_days ORDER BY day_order ASC")
                days = [r[0] for r in cur.fetchall()]
                cur.execute("SELECT start_time, end_time FROM config_breaks ORDER BY break_order ASC")
                breaks = [{'start_time': r[0], 'end_time': r[1]} for r in cur.fetchall()]
                app_data['config'] = WorkingConfig(
                    working_days=days,
                    start_time=cfg_row[0],
                    end_time=cfg_row[1],
                    slot_duration_minutes=int(cfg_row[2]),
                    breaks=breaks,
                    lunch_start=cfg_row[3],
                    lunch_end=cfg_row[4]
                )
            else:
                app_data['config'] = None

            # 2. Rooms & Room-Department Mappings
            cur.execute("SELECT id, name, room_type, capacity, category, department_id, is_shared FROM rooms ORDER BY id")
            room_rows = cur.fetchall()
            rd_map = {}
            for r_id, d_id in cur.execute("SELECT room_id, department_id FROM room_departments").fetchall():
                rd_map.setdefault(r_id, []).append(d_id)
            app_data['rooms'] = [
                Room(
                    id=r[0], name=r[1], room_type=r[2], capacity=r[3], category=r[4],
                    department_id=r[5], is_shared=bool(r[6]),
                    assigned_departments=rd_map.get(r[0], [r[5]] if r[5] else [])
                )
                for r in room_rows
            ]

            # 3. Faculty
            cur.execute("SELECT id, name, department_id, is_shared, max_daily_hours, max_consecutive_hours, unavailable_slots, preferred_slots FROM faculty ORDER BY id")
            app_data['faculty'] = [
                Faculty(
                    id=r[0], name=r[1], department_id=r[2], is_shared=bool(r[3]),
                    max_daily_hours=int(r[4] or 5),
                    max_consecutive_hours=int(r[5] or 3),
                    unavailable_slots=json.loads(r[6] or '[]'),
                    preferred_slots=json.loads(r[7] or '[]')
                )
                for r in cur.fetchall()
            ]

            # 4. Sections
            cur.execute("SELECT id, name, semester, division, strength, home_room_id, department_id FROM sections ORDER BY id")
            app_data['sections'] = [
                Section(id=r[0], name=r[1], semester=int(r[2]), division=r[3], strength=r[4], home_room_id=r[5], department_id=r[6])
                for r in cur.fetchall()
            ]

            # 5. Batches
            cur.execute("SELECT id, name, section_id, strength, home_room_id FROM batches ORDER BY id")
            app_data['batches'] = [
                Batch(id=r[0], name=r[1], section_id=r[2], strength=r[3], home_room_id=r[4])
                for r in cur.fetchall()
            ]

            # 6. Courses
            cur.execute("SELECT id, name, code, section_id, l, t, p, room_type, required_room_id, department_id, course_category, linked_section_ids, sync_group_id, student_count, contact_hours FROM courses ORDER BY id")
            course_rows = cur.fetchall()
            courses = []
            for r in course_rows:
                cid = r[0]
                cur.execute("SELECT faculty_id FROM course_faculty WHERE course_id = ? AND is_assistant = 0 ORDER BY faculty_order ASC", (cid,))
                fac_ids = [row[0] for row in cur.fetchall()]
                cur.execute("SELECT faculty_id FROM course_faculty WHERE course_id = ? AND is_assistant = 1 ORDER BY faculty_order ASC", (cid,))
                asst_fac_ids = [row[0] for row in cur.fetchall()]
                cur.execute("SELECT batch_id FROM course_lab_batches WHERE course_id = ? ORDER BY batch_order ASC", (cid,))
                lab_batches = [row[0] for row in cur.fetchall()]

                courses.append(Course(
                    id=r[0],
                    name=r[1],
                    code=r[2],
                    section_id=r[3],
                    l=float(r[4]),
                    t=float(r[5]),
                    p=float(r[6]),
                    faculty_ids=fac_ids,
                    assistant_faculty_ids=asst_fac_ids,
                    room_type=r[7] or RoomType.THEORY_ROOM,
                    required_room_id=r[8],
                    lab_batches=lab_batches,
                    department_id=r[9],
                    course_category=r[10] or 'REGULAR',
                    linked_section_ids=json.loads(r[11] or '[]'),
                    sync_group_id=r[12],
                    student_count=r[13],
                    contact_hours=max(1, int(r[14] or 1)) if len(r) > 14 else 1,
                ))
            app_data['courses'] = courses

            # 7. Teacher Requests
            cur.execute("SELECT id, faculty_id, request_type, day, slot_index, reason, status, coordinator_note, created_at, department_id FROM teacher_requests ORDER BY created_at DESC")
            app_data['teacher_requests'] = [
                TeacherRequest(
                    id=r[0], faculty_id=r[1], request_type=r[2], day=r[3],
                    slot_index=r[4], reason=r[5] or '', status=r[6],
                    coordinator_note=r[7] or '', created_at=r[8], department_id=r[9]
                )
                for r in cur.fetchall()
            ]

            # 7b. Per-Department Schedule Approval States & Configs
            dept_scheds = {}
            for row in cur.execute("SELECT department_id, approval_status, approval_note, published_assignments_json, config_json FROM department_schedules").fetchall():
                dept_scheds[row[0]] = {
                    'approval_status': row[1],
                    'approval_note': row[2],
                    'published_assignments': json.loads(row[3] or '[]'),
                    'config': json.loads(row[4]) if len(row) > 4 and row[4] else None,
                }
            app_data['dept_schedules'] = dept_scheds

            # 8. Approval Metadata
            cur.execute("SELECT key, value FROM timetable_metadata")
            meta = {r[0]: r[1] for r in cur.fetchall()}
            app_data['approval_status'] = meta.get('approval_status', 'draft')
            app_data['approval_note'] = meta.get('approval_note', '')
            try:
                app_data['published_assignments'] = json.loads(meta.get('published_assignments') or '[]')
            except Exception:
                app_data['published_assignments'] = []

            # 9. Restore previously generated timetable if present
            status_val = meta.get('status')
            if status_val in ('success', 'partial'):
                cur.execute("SELECT session_id, day, start_slot_index, room_id, course_name, course_code, section_name, faculty_name, room_name, time_start, time_end, batch_name FROM timetable_assignments")
                rows = cur.fetchall()
                if rows and app_data.get('config'):
                    from scheduler import SchedulingEngine
                    engine = SchedulingEngine(
                        config=app_data['config'],
                        courses=app_data['courses'],
                        rooms=app_data['rooms'],
                        faculty_list=app_data['faculty'],
                        sections=app_data['sections'],
                        batches=app_data['batches']
                    )
                    assignments = []
                    for row in rows:
                        sess = engine.sessions_by_id.get(row[0])
                        if sess:
                            engine._assign(sess, row[1], int(row[2]), row[3])
                        assignments.append({
                            'session_id': row[0],
                            'day': row[1],
                            'start_slot_index': row[2],
                            'room_id': row[3],
                            'course_name': row[4],
                            'course_code': row[5],
                            'section_name': row[6],
                            'faculty_name': row[7],
                            'room_name': row[8],
                            'time_start': row[9],
                            'time_end': row[10],
                            'batch_name': row[11],
                        })
                    app_data['engine'] = engine
                    app_data['result'] = {
                        'status': status_val,
                        'assignments': assignments
                    }
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# User Management Helpers (stored directly in SQLite)
# ---------------------------------------------------------------------------
def get_all_users(db_path: Optional[str] = None) -> List[User]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active FROM users ORDER BY role, username"
        )
        return [
            User(
                id=r[0], username=r[1], password_hash=r[2], full_name=r[3],
                role=r[4], department_id=r[5], linked_entity_id=r[6], is_active=bool(r[7])
            )
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def get_user_by_username(username: str, db_path: Optional[str] = None) -> Optional[User]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active FROM users WHERE username = ?",
            (username,)
        )
        r = cur.fetchone()
        if not r:
            return None
        return User(
            id=r[0], username=r[1], password_hash=r[2], full_name=r[3],
            role=r[4], department_id=r[5], linked_entity_id=r[6], is_active=bool(r[7])
        )
    finally:
        conn.close()


def get_user_by_id(user_id: str, db_path: Optional[str] = None) -> Optional[User]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active FROM users WHERE id = ?",
            (user_id,)
        )
        r = cur.fetchone()
        if not r:
            return None
        return User(
            id=r[0], username=r[1], password_hash=r[2], full_name=r[3],
            role=r[4], department_id=r[5], linked_entity_id=r[6], is_active=bool(r[7])
        )
    finally:
        conn.close()


def upsert_user(user: User, db_path: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO users (id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        username = excluded.username,
                        password_hash = excluded.password_hash,
                        full_name = excluded.full_name,
                        role = excluded.role,
                        department_id = excluded.department_id,
                        linked_entity_id = excluded.linked_entity_id,
                        is_active = excluded.is_active
                    """,
                    (
                        user.id, user.username, user.password_hash, user.full_name,
                        user.role, user.department_id, user.linked_entity_id, 1 if user.is_active else 0
                    )
                )
        finally:
            conn.close()


def delete_user(user_id: str, db_path: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Notifications Helpers (stored directly in SQLite)
# ---------------------------------------------------------------------------
def add_notification(notif_id: str, target_role: str, title: str, message: str,
                     level: str = 'info', target_entity_id: Optional[str] = None,
                     created_at: str = '', db_path: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO notifications (id, target_role, target_entity_id, title, message, level, is_read, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (notif_id, target_role, target_entity_id, title, message, level, created_at)
                )
        finally:
            conn.close()


def get_notifications_for_user(role: str, linked_entity_id: Optional[str] = None,
                               limit: int = 30, db_path: Optional[str] = None,
                               dept_id: Optional[str] = None) -> List[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            SELECT id, target_role, target_entity_id, title, message, level, is_read, created_at
            FROM notifications
            WHERE target_role = ? AND (
                target_entity_id IS NULL OR target_entity_id = ''
                OR target_entity_id = ?
                OR (? != '' AND target_entity_id = ?)
            )
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (role, linked_entity_id or '', dept_id or '', dept_id or '', limit)
        )
        return [
            {
                'id': r[0], 'target_role': r[1], 'target_entity_id': r[2],
                'title': r[3], 'message': r[4], 'level': r[5],
                'is_read': bool(r[6]), 'created_at': r[7]
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def mark_notifications_read(role: str, linked_entity_id: Optional[str] = None,
                            db_path: Optional[str] = None,
                            dept_id: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                conn.execute(
                    """
                    UPDATE notifications SET is_read = 1
                    WHERE target_role = ? AND (
                        target_entity_id IS NULL OR target_entity_id = ''
                        OR target_entity_id = ?
                        OR (? != '' AND target_entity_id = ?)
                    )
                    """,
                    (role, linked_entity_id or '', dept_id or '', dept_id or '')
                )
        finally:
            conn.close()


def sync_demo_users(faculty_list: List[Faculty], sections_list: List[Section],
                    db_path: Optional[str] = None) -> None:
    """Automatically create simple demo login accounts for active Faculty and Student Sections, removing stale ones."""
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                # Ensure core 5-role demo accounts exist even on pre-existing DBs
                core_accounts = [
                    ('U_ADMIN', 'admin', generate_password_hash('admin123'), 'College Super Admin', 'admin', None, None),
                    ('U_HOD_CS', 'hod_cse', generate_password_hash('hod123'), 'CSE HOD', 'hod', 'CS', None),
                    ('U_HOD_EC', 'hod_ece', generate_password_hash('hod123'), 'ECE HOD', 'hod', 'EC', None),
                    ('U_HOD_AI', 'hod_ai', generate_password_hash('hod123'), 'AI HOD', 'hod', 'AI', None),
                    ('U_COORD_CS', 'coord_cse', generate_password_hash('coord123'), 'CSE Coordinator', 'coordinator', 'CS', None),
                    ('U_COORD_EC', 'coord_ece', generate_password_hash('coord123'), 'ECE Coordinator', 'coordinator', 'EC', None),
                    ('U_COORD_AI', 'coord_ai', generate_password_hash('coord123'), 'AI Coordinator', 'coordinator', 'AI', None),
                ]
                for uid, uname, pw, fname, role, dept, linked in core_accounts:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO users (id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                        """,
                        (uid, uname, pw, fname, role, dept, linked)
                    )
                # Clean up legacy/orphan seed accounts
                conn.execute("DELETE FROM users WHERE username IN ('coord_csi', 'coordinator') OR username LIKE 'stud_ai_%'")

                fac_hash = generate_password_hash('faculty123')
                stu_hash = generate_password_hash('student123')

                active_fac_ids = {f.id for f in faculty_list}
                active_sec_ids = {s.id for s in sections_list}

                # Remove stale auto-generated or legacy seed accounts that don't match active entities
                for row in conn.execute("SELECT id, role, linked_entity_id FROM users WHERE role IN ('faculty', 'student')").fetchall():
                    uid, role, linked = row[0], row[1], row[2]
                    if uid.startswith('U_FAC_') and linked not in active_fac_ids:
                        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
                    elif uid.startswith('U_STU_') and linked not in active_sec_ids:
                        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
                    elif uid in ('U_FAC1', 'U_FAC2', 'U_STU1') and (active_fac_ids or active_sec_ids) and linked not in active_fac_ids and linked not in active_sec_ids:
                        conn.execute("DELETE FROM users WHERE id = ?", (uid,))

                for f in faculty_list:
                    uname = f"fac_{f.id.lower()}"
                    conn.execute(
                        """
                        INSERT INTO users (id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active)
                        VALUES (?, ?, ?, ?, 'faculty', ?, ?, 1)
                        ON CONFLICT(id) DO UPDATE SET full_name = excluded.full_name, department_id = excluded.department_id, linked_entity_id = excluded.linked_entity_id
                        """,
                        (f"U_FAC_{f.id}", uname, fac_hash, f.name, f.department_id, f.id)
                    )
                for s in sections_list:
                    uname = f"stu_{s.id.lower()}"
                    conn.execute(
                        """
                        INSERT INTO users (id, username, password_hash, full_name, role, department_id, linked_entity_id, is_active)
                        VALUES (?, ?, ?, ?, 'student', ?, ?, 1)
                        ON CONFLICT(id) DO UPDATE SET full_name = excluded.full_name, department_id = excluded.department_id, linked_entity_id = excluded.linked_entity_id
                        """,
                        (f"U_STU_{s.id}", uname, stu_hash, f"Student ({s.name})", s.department_id, s.id)
                    )
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Timetable Version History Helpers
# ---------------------------------------------------------------------------
def save_timetable_version(version_id: str, label: str, score_pct: float,
                           total_sessions: int, assignments_data: List[dict],
                           created_at: str, db_path: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO timetable_versions (id, label, score_pct, total_sessions, assignments_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (version_id, label, float(score_pct), int(total_sessions), json.dumps(assignments_data), created_at)
                )
        finally:
            conn.close()


def get_timetable_versions(limit: int = 20, db_path: Optional[str] = None) -> List[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT id, label, score_pct, total_sessions, created_at FROM timetable_versions ORDER BY created_at DESC LIMIT ?",
            (limit,)
        )
        return [
            {
                'id': r[0], 'label': r[1], 'score_pct': r[2],
                'total_sessions': r[3], 'created_at': r[4]
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def get_timetable_version(version_id: str, db_path: Optional[str] = None) -> Optional[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT id, label, score_pct, total_sessions, assignments_json, created_at FROM timetable_versions WHERE id = ?",
            (version_id,)
        )
        r = cur.fetchone()
        if not r:
            return None
        return {
            'id': r[0], 'label': r[1], 'score_pct': r[2],
            'total_sessions': r[3], 'assignments_data': json.loads(r[4] or '[]'),
            'created_at': r[5]
        }
    finally:
        conn.close()


def delete_timetable_version(version_id: str, db_path: Optional[str] = None) -> None:
    init_db(db_path)
    with _lock:
        conn = get_connection(db_path)
        try:
            with conn:
                conn.execute("DELETE FROM timetable_versions WHERE id = ?", (version_id,))
        finally:
            conn.close()

