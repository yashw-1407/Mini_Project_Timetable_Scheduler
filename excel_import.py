"""
excel_import.py - Excel workbook parser and template generator.

Handles:
- Robust parsing of sheets: Faculty, Rooms, Sections, Batches, Courses.
- Normalizes column names (handles casing, spaces, underscores, aliases).
- Validates referential integrity (sections, faculty, rooms, batches).
- Exports starter template timetable_import_template.xlsx.
"""

from typing import Dict, Any, List, Optional
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from models import Faculty, Room, Section, Batch, Course, RoomType


def normalize_key(k: str, sheet: str) -> str:
    """Normalize Excel column headers across variations."""
    k = str(k).strip().lower()
    sheet = sheet.lower()

    if sheet == 'courses':
        if k in ('faculty_id', 'faculty', 'faculty_ids', 'faculty id', 'fac_id'):
            return 'faculty_ids'
        if k in ('asst faculty', 'asst_faculty', 'assistant faculty', 'assistant_faculty',
                 'assistant_faculty_ids', 'asst faculty ids', 'asst_faculty_ids', 'asst'):
            return 'assistant_faculty_ids'
        if k in ('required_room', 'required room', 'required_room_id', 'req_room', 'req room', 'req_room_id'):
            return 'required_room_id'
        if k in ('batches', 'lab batches', 'lab_batches', 'lab batch', 'lab_batch', 'batch_ids'):
            return 'lab_batches'
        if k in ('course_id', 'id'):
            return 'id'
        if k in ('course_name', 'name'):
            return 'name'
        if k in ('course_code', 'code'):
            return 'code'
        if k in ('section_ids', 'sections', 'section'):
            return 'section_id'
        if k in ('type', 'room type', 'room_type'):
            return 'room_type'
        if k in ('course_category', 'course category', 'category'):
            return 'course_category'
        if k in ('linked_section_ids', 'linked_sections', 'linked sections', 'linked'):
            return 'linked_section_ids'
        if k in ('sync_group_id', 'sync_group', 'sync group', 'elective_bucket', 'bucket'):
            return 'sync_group_id'
        if k in ('student_count', 'student count', 'students', 'count', 'enrollment'):
            return 'student_count'
        if k in ('contact_hours', 'contact hours', 'contact_hr', 'session_hours', 'session hours', 'block_hours'):
            return 'contact_hours'

    elif sheet == 'batches':
        if k in ('batch_id', 'id'):
            return 'id'
        if k in ('batch_name', 'name'):
            return 'name'
        if k in ('home_room', 'home room', 'home_room_id', 'homeroom', 'homeroom_id'):
            return 'home_room_id'

    elif sheet == 'sections':
        if k in ('section_id', 'id'):
            return 'id'
        if k in ('section_name', 'name'):
            return 'name'
        if k in ('home_room', 'home room', 'home_room_id', 'homeroom', 'homeroom_id'):
            return 'home_room_id'

    elif sheet == 'rooms':
        if k in ('room_id', 'id'):
            return 'id'
        if k in ('room_name', 'name'):
            return 'name'
        if k in ('type', 'room type', 'room_type'):
            return 'room_type'
        if k in ('assigned_departments', 'assigned departments', 'departments', 'dept', 'department'):
            return 'assigned_departments'
        if k in ('is_shared', 'shared'):
            return 'is_shared'

    elif sheet == 'faculty':
        if k in ('faculty_id', 'id', 'fac_id', 'fid'):
            return 'id'
        if k in ('faculty_name', 'name'):
            return 'name'
        if k in ('max_daily_hours', 'max daily hours', 'max_daily'):
            return 'max_daily_hours'
        if k in ('max_consecutive_hours', 'max consecutive hours', 'max_consecutive'):
            return 'max_consecutive_hours'
        if k in ('is_shared', 'shared'):
            return 'is_shared'

    return k


def parse_excel(filepath: str, existing_rooms: Optional[List[Room]] = None,
                existing_faculty: Optional[List[Faculty]] = None) -> Dict[str, Any]:
    """Parse an .xlsx workbook into structured domain models with validation."""
    wb = openpyxl.load_workbook(filepath, data_only=True)
    sheet_names_lower = {s.lower(): s for s in wb.sheetnames}

    data = {
        'faculty': [],
        'rooms': [],
        'sections': [],
        'batches': [],
        'courses': []
    }
    errors: List[str] = []

    def get_rows(sheet_key: str):
        actual_name = sheet_names_lower.get(sheet_key.lower())
        if not actual_name:
            return None
        sheet = wb[actual_name]
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [normalize_key(cell, sheet_key) if cell is not None else '' for cell in rows[0]]
        dict_rows = []
        for r in rows[1:]:
            if all(v is None or str(v).strip() == '' for v in r):
                continue
            row_dict = {}
            for h, v in zip(headers, r):
                if h:
                    row_dict[h] = str(v).strip() if v is not None else ''
            dict_rows.append(row_dict)
        return dict_rows

    # 1. Faculty
    f_rows = get_rows('faculty')
    seen_fac = set()
    if f_rows is None:
        errors.append("Missing required worksheet: 'Faculty'")
    else:
        for idx, r in enumerate(f_rows, start=2):
            fid = r.get('id')
            name = r.get('name')
            if not fid or not name:
                errors.append(f"Faculty sheet row {idx}: 'id' and 'name' are required.")
            elif fid in seen_fac:
                errors.append(f"Faculty sheet row {idx}: duplicate faculty ID '{fid}'.")
            else:
                seen_fac.add(fid)
                try:
                    max_d = int(float(r['max_daily_hours'])) if r.get('max_daily_hours') else 6
                except ValueError:
                    max_d = 6
                try:
                    max_c = int(float(r['max_consecutive_hours'])) if r.get('max_consecutive_hours') else 4
                except ValueError:
                    max_c = 4
                is_sh = str(r.get('is_shared', '')).lower() in ('1', 'true', 'yes', 'y')
                data['faculty'].append(Faculty(id=fid, name=name, max_daily_hours=max_d, max_consecutive_hours=max_c, is_shared=is_sh))

    # 2. Rooms (optional when existing_rooms are provided by Super Admin)
    r_rows = get_rows('rooms')
    seen_rooms = set()
    if r_rows is None:
        if existing_rooms is None:
            errors.append("Missing required worksheet: 'Rooms'")
    else:
        for idx, r in enumerate(r_rows, start=2):
            rid = r.get('id')
            name = r.get('name')
            raw_type = (r.get('room_type') or 'THEORY_ROOM').upper()
            rtype = RoomType.LAB if 'LAB' in raw_type else RoomType.THEORY_ROOM
            cap_val = r.get('capacity', '')
            try:
                cap = int(float(cap_val)) if cap_val else None
            except ValueError:
                cap = None
            cat = r.get('category') or None
            if not rid or not name:
                errors.append(f"Rooms sheet row {idx}: 'id' and 'name' are required.")
            elif rid in seen_rooms:
                errors.append(f"Rooms sheet row {idx}: duplicate room ID '{rid}'.")
            else:
                seen_rooms.add(rid)
                data['rooms'].append(Room(id=rid, name=name, room_type=rtype, capacity=cap, category=cat))

    # 3. Sections
    s_rows = get_rows('sections')
    if s_rows is None:
        errors.append("Missing required worksheet: 'Sections'")
    else:
        for idx, r in enumerate(s_rows, start=2):
            sid = r.get('id')
            name = r.get('name')
            try:
                sem = int(float(r.get('semester', 1)))
            except ValueError:
                sem = 1
            div = r.get('division') or 'A'
            try:
                strn = int(float(r.get('strength', ''))) if r.get('strength') else None
            except ValueError:
                strn = None
            hr = r.get('home_room_id') or None
            if not sid or not name:
                errors.append(f"Sections sheet row {idx}: 'id' and 'name' are required.")
            else:
                data['sections'].append(Section(id=sid, name=name, semester=sem, division=div, strength=strn, home_room_id=hr))

    # 4. Batches
    b_rows = get_rows('batches')
    if b_rows is not None:
        sec_ids = {s.id for s in data['sections']}
        for idx, r in enumerate(b_rows, start=2):
            bid = r.get('id')
            name = r.get('name')
            sid = r.get('section_id')
            try:
                strn = int(float(r.get('strength', ''))) if r.get('strength') else None
            except ValueError:
                strn = None
            hr = r.get('home_room_id') or None
            if not bid or not name or not sid:
                errors.append(f"Batches sheet row {idx}: 'id', 'name', and 'section_id' are required.")
            elif sid not in sec_ids:
                errors.append(f"Batches sheet row {idx}: section_id '{sid}' not found in Sections sheet.")
            else:
                data['batches'].append(Batch(id=bid, name=name, section_id=sid, strength=strn, home_room_id=hr))

        sec_map = {s.id: s for s in data['sections']}
        sec_batch_totals = {}
        for b in data['batches']:
            sec_batch_totals[b.section_id] = sec_batch_totals.get(b.section_id, 0) + (b.strength or 0)
        for sid, total_b in sec_batch_totals.items():
            if sid in sec_map and sec_map[sid].strength is not None and total_b > sec_map[sid].strength:
                errors.append(f"Section '{sec_map[sid].name}' ({sid}): Total batch strength ({total_b}) exceeds section capacity ({sec_map[sid].strength}).")

    # 5. Courses
    c_rows = get_rows('courses')
    if c_rows is None:
        errors.append("Missing required worksheet: 'Courses'")
    else:
        fac_ids_set = {f.id for f in data['faculty']} | ({f.id for f in existing_faculty} if existing_faculty else set())
        sec_ids_set = {s.id for s in data['sections']}
        room_ids_set = {r.id for r in data['rooms']} | ({r.id for r in existing_rooms} if existing_rooms else set())
        batch_ids_set = {b.id for b in data['batches']}
        sec_batches_map: Dict[str, List[str]] = {}
        for b in data['batches']:
            sec_batches_map.setdefault(b.section_id, []).append(b.id)
        seen_courses = set()

        for idx, r in enumerate(c_rows, start=2):
            base_cid = r.get('id')
            name = r.get('name')
            code = r.get('code')
            raw_sid = r.get('section_id') or ''
            sec_list = [s.strip() for s in raw_sid.replace(';', ',').split(',') if s.strip()]

            try:
                l = float(r.get('l', 0) or 0)
                t = float(r.get('t', 0) or 0)
                p = float(r.get('p', 0) or 0)
            except ValueError:
                errors.append(f"Courses sheet row {idx}: L, T, and P must be numbers.")
                continue

            if l < 0 or t < 0 or p < 0 or (l + t + p) <= 0:
                errors.append(f"Courses sheet row {idx}: L/T/P must be non-negative with L+T+P > 0.")
                continue

            raw_cat = (r.get('course_category') or 'REGULAR').strip().upper()
            if raw_cat in ('DIPLOMA', 'DIPLOMA_BRIDGE', 'BRIDGE'):
                cat = 'DIPLOMA_BRIDGE'
            elif raw_cat in ('ELECTIVE', 'PE', 'OE'):
                cat = 'ELECTIVE'
            elif raw_cat == 'REGULAR':
                cat = 'REGULAR'
            else:
                errors.append(f"Courses sheet row {idx}: invalid course_category '{raw_cat}'. Use REGULAR, DIPLOMA_BRIDGE, or ELECTIVE.")
                continue

            fac_str = r.get('faculty_ids') or ''
            fac_ids = [f.strip() for f in fac_str.replace(';', ',').split(',') if f.strip()]

            asst_str = r.get('assistant_faculty_ids') or ''
            asst_ids = [f.strip() for f in asst_str.replace(';', ',').split(',') if f.strip()]

            raw_type = (r.get('room_type') or 'THEORY_ROOM').upper()
            rtype = RoomType.LAB if 'LAB' in raw_type else RoomType.THEORY_ROOM
            req_room = r.get('required_room_id') or None

            batch_str = r.get('lab_batches') or ''
            lab_batches = [b.strip() for b in batch_str.replace(';', ',').split(',') if b.strip()]

            linked_str = r.get('linked_section_ids') or ''
            linked_secs = [s.strip() for s in linked_str.replace(';', ',').split(',') if s.strip()]
            sync_gid = (r.get('sync_group_id') or '').strip() or None

            stu_cnt = None
            if r.get('student_count'):
                try:
                    stu_cnt = int(float(r['student_count']))
                    if stu_cnt <= 0:
                        raise ValueError()
                except ValueError:
                    errors.append(f"Courses sheet row {idx}: student_count must be a positive integer.")
                    continue

            contact_hrs = 1
            if r.get('contact_hours'):
                try:
                    ch_f = float(r['contact_hours'])
                    if ch_f != int(ch_f) or int(ch_f) < 1 or int(ch_f) > 4:
                        raise ValueError()
                    contact_hrs = int(ch_f)
                except ValueError:
                    errors.append(f"Courses sheet row {idx}: contact_hours must be an integer between 1 and 4.")
                    continue
            theory_total = l + t
            if theory_total > 0 and contact_hrs > 1:
                if theory_total != int(theory_total) or int(theory_total) % contact_hrs != 0:
                    errors.append(f"Courses sheet row {idx} ({base_cid or code}): contact_hours ({contact_hrs}) must evenly divide lecture+tutorial hours ({theory_total:g}).")
                    continue
            elif theory_total == 0 and p > 0 and contact_hrs > 1:
                if p != int(p) or int(p) % contact_hrs != 0:
                    errors.append(f"Courses sheet row {idx} ({base_cid or code}): contact_hours ({contact_hrs}) must evenly divide practical hours ({p:g}).")
                    continue

            if not name or not code or not sec_list:
                errors.append(f"Courses sheet row {idx}: 'name', 'code', and 'section_id' are required.")
                continue

            unknown_fac = [fid for fid in (fac_ids + asst_ids) if fid not in fac_ids_set]
            if unknown_fac:
                errors.append(f"Courses sheet row {idx} ({base_cid or code}): unknown faculty ID(s): {', '.join(unknown_fac)}.")
                continue
            if req_room and req_room not in room_ids_set:
                errors.append(f"Courses sheet row {idx} ({base_cid or code}): required_room_id '{req_room}' not found in Rooms.")
                continue

            # If DIPLOMA_BRIDGE or ELECTIVE lists multiple sections, treat them as linked_section_ids on 1 course
            if cat != 'REGULAR' and len(sec_list) > 1:
                if not linked_secs:
                    linked_secs = list(sec_list)
                sec_list = [sec_list[0]]

            for s_item in sec_list:
                if s_item not in sec_ids_set:
                    errors.append(f"Courses sheet row {idx} ({base_cid or code}): section_id '{s_item}' not found in Sections sheet.")
                    continue
                cid = base_cid if (base_cid and len(sec_list) == 1) else f"{base_cid or code}_{s_item}"
                if cid in seen_courses:
                    errors.append(f"Courses sheet row {idx}: duplicate course ID '{cid}'.")
                    continue
                seen_courses.add(cid)

                eff_linked = linked_secs if linked_secs else [s_item]
                unknown_linked = [ls for ls in eff_linked if ls not in sec_ids_set]
                if unknown_linked:
                    errors.append(f"Courses sheet row {idx} ({cid}): unknown linked_section_ids: {', '.join(unknown_linked)}.")
                    continue

                eff_batches = lab_batches
                if len(sec_list) > 1 and not eff_batches and p > 0:
                    eff_batches = list(sec_batches_map.get(s_item, []))
                unknown_batches = [bid for bid in eff_batches if bid not in batch_ids_set]
                if unknown_batches:
                    errors.append(f"Courses sheet row {idx} ({cid}): unknown lab batch ID(s): {', '.join(unknown_batches)}.")
                    continue

                data['courses'].append(Course(
                    id=cid, name=name, code=code, section_id=s_item,
                    l=l, t=t, p=p, faculty_ids=fac_ids,
                    assistant_faculty_ids=asst_ids,
                    room_type=rtype, required_room_id=req_room,
                    lab_batches=eff_batches,
                    course_category=cat,
                    linked_section_ids=eff_linked,
                    sync_group_id=sync_gid,
                    student_count=stu_cnt,
                    contact_hours=contact_hrs
                ))

    if errors:
        return {'status': 'error', 'errors': errors}

    return {'status': 'ok', 'data': data}


def generate_template(filepath: str, prefill_user_data: bool = True) -> None:
    """Generate Excel starter workbook."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    header_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='3E2723', end_color='3E2723', fill_type='solid')

    def style_sheet(ws, headers, rows):
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center', vertical='center')

        for r in rows:
            ws.append(r)

        for col in ws.columns:
            max_len = 0
            col_letter = col[0].column_letter
            for cell in col:
                val = str(cell.value or '')
                if len(val) > max_len:
                    max_len = len(val)
            ws.column_dimensions[col_letter].width = max(max_len + 4, 14)

    fac_headers = ['id', 'name', 'max_daily_hours', 'max_consecutive_hours', 'is_shared']
    fac_rows = [
        ['F1', 'Dr. Sharma', 6, 4, 0],
        ['F2', 'Prof. Patel', 6, 4, 0],
        ['F3', 'Dr. Gupta', 6, 4, 0],
        ['F4', 'Prof. Singh', 6, 4, 1],
    ] if prefill_user_data else []
    style_sheet(wb.create_sheet('Faculty'), fac_headers, fac_rows)

    room_headers = ['id', 'name', 'room_type', 'capacity', 'category']
    room_rows = [
        ['R101', 'Room 101', 'THEORY_ROOM', 70, 'Classroom'],
        ['R102', 'Room 102', 'THEORY_ROOM', 70, 'Classroom'],
        ['LAB1', 'Computer Lab 1', 'LAB', 35, 'Computing'],
        ['LAB2', 'Computer Lab 2', 'LAB', 35, 'Systems'],
    ] if prefill_user_data else []
    style_sheet(wb.create_sheet('Rooms'), room_headers, room_rows)

    sec_headers = ['id', 'name', 'semester', 'division', 'strength', 'home_room_id']
    sec_rows = [
        ['3A', '3A', 3, 'A', 60, ''],
        ['3B', '3B', 3, 'B', 60, ''],
    ] if prefill_user_data else []
    style_sheet(wb.create_sheet('Sections'), sec_headers, sec_rows)

    batch_headers = ['id', 'name', 'section_id', 'strength', 'home_room_id']
    batch_rows = [
        ['A1', 'A1', '3A', 30, ''],
        ['A2', 'A2', '3A', 30, ''],
        ['B1', 'B1', '3B', 30, ''],
        ['B2', 'B2', '3B', 30, ''],
    ] if prefill_user_data else []
    style_sheet(wb.create_sheet('Batches'), batch_headers, batch_rows)

    course_headers = ['id', 'name', 'code', 'section_id', 'l', 't', 'p', 'faculty_ids', 'assistant_faculty_ids', 'room_type', 'required_room_id', 'lab_batches', 'course_category', 'linked_section_ids', 'sync_group_id', 'student_count', 'contact_hours']
    course_rows = [
        ['CS301', 'Data Structures', 'CS301', '3A,3B', 3, 0, 0, 'F1', '', 'THEORY_ROOM', '', '', 'REGULAR', '', '', ''],
        ['CS302_3A', 'DBMS', 'CS302', '3A', 3, 0, 0, 'F2', '', 'THEORY_ROOM', '', '', 'REGULAR', '', '', ''],
        ['CS305_3A', 'DS Lab', 'CS305', '3A', 0, 0, 2, 'F1', 'F3', 'LAB', '', 'A1,A2', 'REGULAR', '', '', ''],
    ] if prefill_user_data else []
    style_sheet(wb.create_sheet('Courses'), course_headers, course_rows)

    wb.save(filepath)


def parse_rooms_excel(filepath: str, valid_dept_ids: Optional[set] = None) -> Dict[str, Any]:
    """Parse a standalone Rooms .xlsx workbook for Super Admin import."""
    wb = openpyxl.load_workbook(filepath, data_only=True)
    sheet_names_lower = {s.lower(): s for s in wb.sheetnames}
    if 'rooms' not in sheet_names_lower and len(wb.sheetnames) > 1:
        return {'status': 'error', 'errors': ["No 'Rooms' sheet found. Please upload rooms_import.xlsx (not a department workbook)."]}
    actual = sheet_names_lower.get('rooms') or wb.sheetnames[0]
    ws = wb[actual]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return {'status': 'error', 'errors': ['Rooms workbook is empty.']}

    headers = [normalize_key(c, 'rooms') if c is not None else '' for c in rows[0]]
    if 'room_type' not in headers and 'capacity' not in headers:
        return {'status': 'error', 'errors': [f"Sheet '{actual}' does not look like a Rooms sheet (missing 'room_type'/'capacity' columns)."]}
    rooms: List[Room] = []
    errors: List[str] = []
    seen = set()

    for idx, raw_row in enumerate(rows[1:], start=2):
        if all(v is None or str(v).strip() == '' for v in raw_row):
            continue
        r = {h: (str(v).strip() if v is not None else '') for h, v in zip(headers, raw_row) if h}
        rid = r.get('id')
        name = r.get('name')
        if not rid or not name:
            errors.append(f"Rooms row {idx}: 'id' and 'name' are required.")
            continue
        if rid in seen:
            errors.append(f"Rooms row {idx}: duplicate room ID '{rid}'.")
            continue
        seen.add(rid)

        raw_type = (r.get('room_type') or 'THEORY_ROOM').upper()
        rtype = RoomType.LAB if 'LAB' in raw_type else RoomType.THEORY_ROOM

        cap = None
        if r.get('capacity'):
            try:
                cap = int(float(r['capacity']))
                if cap <= 0:
                    raise ValueError()
            except ValueError:
                errors.append(f"Rooms row {idx} ({rid}): capacity must be a positive integer.")
                continue

        depts_raw = r.get('assigned_departments') or ''
        assigned = [d.strip().upper() for d in depts_raw.replace(';', ',').split(',') if d.strip()]
        if valid_dept_ids is not None:
            unknown_depts = [d for d in assigned if d not in valid_dept_ids]
            if unknown_depts:
                errors.append(f"Rooms row {idx} ({rid}): unknown department(s): {', '.join(unknown_depts)}.")
                continue

        is_shared = str(r.get('is_shared', '')).lower() in ('1', 'true', 'yes', 'y') or len(assigned) > 1
        cat = r.get('category') or None
        rooms.append(Room(
            id=rid,
            name=name,
            room_type=rtype,
            capacity=cap,
            category=cat,
            department_id=assigned[0] if assigned else None,
            is_shared=is_shared,
            assigned_departments=assigned
        ))

    if errors:
        return {'status': 'error', 'errors': errors}
    return {'status': 'ok', 'rooms': rooms}
