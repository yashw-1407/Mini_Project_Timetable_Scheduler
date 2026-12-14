"""
scheduler.py - Constraint Satisfaction Problem (CSP) Timetable Engine

Handles:
1. Dynamic time-slot generation based on working hours, lunch, and breaks.
2. Hard constraint validation (faculty, rooms, sections, batches, capacities).
3. Soft constraint evaluation for schedule quality.
4. CSP Backtracking search with MRV (Minimum Remaining Values) heuristic.
5. Grid generation for master, section, faculty, and room views.
"""

import time
import math
import random
from collections import defaultdict
from typing import List, Tuple, Optional
from models import (WorkingConfig, Course, Room, Faculty, Section, Batch,
                    ScheduleSession, Assignment, CourseType, RoomType, TimeSlot)


# ---------------------------------------------------------------------------
# 1. Dynamic Time-Slot Generator
# ---------------------------------------------------------------------------
def time_to_minutes(time_str: str) -> int:
    """Convert 'HH:MM' string to minutes from midnight."""
    h, m = map(int, time_str.strip().split(':'))
    return h * 60 + m


def minutes_to_time(minutes: int) -> str:
    """Convert minutes from midnight to 'HH:MM' string."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def generate_time_slots(config: WorkingConfig) -> List[TimeSlot]:
    """Generate time slots excluding lunch and break intervals."""
    start = time_to_minutes(config.start_time)
    end = time_to_minutes(config.end_time)
    duration = int(config.slot_duration_minutes or 0)
    if duration <= 0 or start >= end:
        return []

    blocked = []
    if config.lunch_start and config.lunch_end:
        blocked.append((time_to_minutes(config.lunch_start), time_to_minutes(config.lunch_end)))
    for b in (config.breaks or []):
        b_start = b.get('start_time', b.get('start', ''))
        b_end = b.get('end_time', b.get('end', ''))
        if b_start and b_end:
            blocked.append((time_to_minutes(b_start), time_to_minutes(b_end)))
    blocked.sort()

    slots: List[TimeSlot] = []
    cursor = start

    while cursor + duration <= end:
        slot_end = cursor + duration
        overlap = False
        skip_to = cursor

        for (b_start, b_end) in blocked:
            if cursor < b_end and slot_end > b_start:
                overlap = True
                skip_to = max(skip_to, b_end)

        if overlap:
            if skip_to <= cursor:
                break
            cursor = skip_to
            continue

        slots.append(TimeSlot(
            index=len(slots),
            start_time=minutes_to_time(cursor),
            end_time=minutes_to_time(slot_end)
        ))
        cursor = slot_end

    return slots


# ---------------------------------------------------------------------------
# 2. Hard Constraint Checks
# ---------------------------------------------------------------------------
def check_section_conflict(section_id: str, day: str, slot_indices: List[int],
                           section_schedule: dict) -> bool:
    day_sched = section_schedule.get(section_id, {}).get(day, {})
    return not any(slot in day_sched for slot in slot_indices)


def check_batch_conflict(batch_id: Optional[str], day: str, slot_indices: List[int],
                         batch_schedule: dict) -> bool:
    if not batch_id:
        return True
    day_sched = batch_schedule.get(batch_id, {}).get(day, {})
    return not any(slot in day_sched for slot in slot_indices)


def check_faculty_conflict(faculty_ids: List[str], day: str, slot_indices: List[int],
                           faculty_schedule: dict) -> bool:
    for fid in faculty_ids:
        day_sched = faculty_schedule.get(fid, {}).get(day, {})
        if any(slot in day_sched for slot in slot_indices):
            return False
    return True


def check_room_conflict(room_id: str, day: str, slot_indices: List[int],
                        room_schedule: dict) -> bool:
    day_sched = room_schedule.get(room_id, {}).get(day, {})
    return not any(slot in day_sched for slot in slot_indices)


def check_room_suitability(session: ScheduleSession, room: Room) -> bool:
    if session.required_room_id:
        return room.id == session.required_room_id
    return room.room_type == session.room_type


def check_room_capacity_by_strength(room: Room, strength: Optional[int]) -> bool:
    if strength is None or room.capacity is None:
        return True
    return room.capacity >= strength


def check_consecutive_slots(slot_indices: List[int], time_slots: List[TimeSlot]) -> bool:
    if len(slot_indices) <= 1:
        return True
    ts_map = {ts.index: ts for ts in time_slots}
    for i in range(len(slot_indices) - 1):
        curr_idx = slot_indices[i]
        next_idx = slot_indices[i + 1]
        if next_idx != curr_idx + 1:
            return False
        curr_ts = ts_map.get(curr_idx)
        next_ts = ts_map.get(next_idx)
        if not curr_ts or not next_ts:
            return False
        gap = time_to_minutes(next_ts.start_time) - time_to_minutes(curr_ts.end_time)
        # Allow contiguous slots or slots separated by a short tea break (<= 20m), but never lunch
        if gap < 0 or gap > 20:
            return False
    return True


def validate_timetable(assignments: List[Assignment], sessions_by_id: dict,
                       sections_by_id: dict, faculty_by_id: dict, rooms_by_id: dict,
                       config: WorkingConfig, time_slots: List[TimeSlot],
                       batches_by_id: dict = None) -> dict:
    conflicts = []
    section_occupancy = defaultdict(lambda: defaultdict(list))
    batch_occupancy = defaultdict(lambda: defaultdict(list))
    faculty_occupancy = defaultdict(lambda: defaultdict(list))
    room_occupancy = defaultdict(lambda: defaultdict(list))

    for assign in assignments:
        sess = sessions_by_id.get(assign.session_id)
        if not sess:
            continue
        slots = list(range(assign.start_slot_index, assign.start_slot_index + sess.duration_slots))

        # Check suitability & capacity
        room = rooms_by_id.get(assign.room_id)
        if room:
            if not check_room_suitability(sess, room):
                conflicts.append(f"Room type mismatch for session {sess.id} in room {room.id}")
            strength = None
            if sess.batch_id and batches_by_id and sess.batch_id in batches_by_id:
                strength = batches_by_id[sess.batch_id].strength
            elif sess.section_id in sections_by_id:
                strength = sections_by_id[sess.section_id].strength
            if not check_room_capacity_by_strength(room, strength):
                conflicts.append(f"Room {room.id} capacity ({room.capacity}) < required strength ({strength}) for {sess.id}")

        if not check_consecutive_slots(slots, time_slots):
            conflicts.append(f"Session {sess.id} does not occupy consecutive slots on {assign.day}")

        for s in slots:
            # Section & Batch conflicts
            if sess.batch_id:
                batch_occupancy[(sess.batch_id, assign.day)][s].append(sess.id)
            else:
                section_occupancy[(sess.section_id, assign.day)][s].append(sess.id)

            # Faculty conflicts
            for fid in sess.faculty_ids:
                faculty_occupancy[(fid, assign.day)][s].append(sess.id)

            # Room conflicts
            room_occupancy[(assign.room_id, assign.day)][s].append(sess.id)

    for (sec, day), slots in section_occupancy.items():
        for s, sids in slots.items():
            if len(sids) > 1:
                sess_objs = [sessions_by_id.get(sid) for sid in sids]
                sync_gids = {getattr(so, 'sync_group_id', None) for so in sess_objs if so}
                cats = {getattr(so, 'course_category', 'REGULAR') for so in sess_objs if so}
                if cats == {'ELECTIVE'} and len(sync_gids) == 1 and None not in sync_gids and '' not in sync_gids:
                    continue
                conflicts.append(f"Section {sec} has {len(sids)} overlapping sessions on {day} slot {s}: {sids}")

    for (bat, day), slots in batch_occupancy.items():
        for s, sids in slots.items():
            if len(sids) > 1:
                conflicts.append(f"Batch {bat} has {len(sids)} overlapping sessions on {day} slot {s}: {sids}")

    for (fac, day), slots in faculty_occupancy.items():
        for s, sids in slots.items():
            if len(sids) > 1:
                conflicts.append(f"Faculty {fac} double-booked on {day} slot {s}: {sids}")

    for (rm, day), slots in room_occupancy.items():
        for s, sids in slots.items():
            if len(sids) > 1:
                conflicts.append(f"Room {rm} double-booked on {day} slot {s}: {sids}")

    return {
        'is_valid': len(conflicts) == 0,
        'conflicts': conflicts
    }


# ---------------------------------------------------------------------------
# 3. Soft Constraints Scoring
# ---------------------------------------------------------------------------
def compute_soft_score(assignments: List[Assignment], sessions: List[ScheduleSession],
                       config: WorkingConfig, time_slots: List[TimeSlot]) -> dict:
    sessions_by_id = {s.id: s for s in sessions}

    section_subject_day_counts = defaultdict(int)
    section_day_slots = defaultdict(list)
    faculty_total_hours = defaultdict(int)
    faculty_day_slots = defaultdict(list)
    room_usage = defaultdict(int)

    for assign in assignments:
        sess = sessions_by_id.get(assign.session_id)
        if not sess:
            continue
        day = assign.day
        start = assign.start_slot_index

        if sess.course_type == CourseType.THEORY:
            section_subject_day_counts[(sess.section_id, sess.course_code, day)] += 1

        for offset in range(sess.duration_slots):
            slot_idx = start + offset
            section_day_slots[(sess.section_id, day)].append(slot_idx)
            for fid in sess.faculty_ids:
                faculty_total_hours[fid] += 1
                faculty_day_slots[(fid, day)].append(slot_idx)
            room_usage[assign.room_id] += 1

    # 1. Subject distribution across days
    same_day_violations = sum(count - 1 for count in section_subject_day_counts.values() if count > 1)
    dist_score = max(0, 20 - same_day_violations * 4)

    # 2. No same subject twice same day
    same_subj_score = max(0, 15 - same_day_violations * 3)

    # 3. Minimize student gap periods
    gap_penalty = 0
    for (_, _), indices in section_day_slots.items():
        indices.sort()
        for i in range(len(indices) - 1):
            gap = indices[i + 1] - indices[i] - 1
            if gap > 0:
                gap_penalty += gap
    gaps_score = max(0, 15 - gap_penalty * 2)

    # 4. Faculty workload target (~20 hours)
    workload_penalty = 0
    if faculty_total_hours:
        for count in faculty_total_hours.values():
            workload_penalty += abs(count - 20)
        workload_penalty /= len(faculty_total_hours)
    wl_score = max(0, 15 - int(workload_penalty))

    # 5. Faculty daily balance
    bal_penalty = 0
    if config.working_days and faculty_day_slots:
        for fid in set(k[0] for k in faculty_day_slots.keys()):
            daily_counts = [len(faculty_day_slots.get((fid, d), [])) for d in config.working_days]
            mean = sum(daily_counts) / len(daily_counts)
            var = sum((c - mean) ** 2 for c in daily_counts) / len(daily_counts)
            bal_penalty += math.sqrt(var)
        if faculty_total_hours:
            bal_penalty /= len(faculty_total_hours)
    bal_score = max(0, 10 - int(bal_penalty * 2))

    # 6. Consecutive faculty limit (avoid >3 consecutive)
    cons_penalty = 0
    for (_, _), indices in faculty_day_slots.items():
        indices.sort()
        streak = 1
        for i in range(len(indices) - 1):
            if indices[i + 1] == indices[i] + 1:
                streak += 1
            else:
                if streak > 3:
                    cons_penalty += (streak - 3)
                streak = 1
        if streak > 3:
            cons_penalty += (streak - 3)
    cons_score = max(0, 15 - cons_penalty * 3)

    # 7. Room utilization balance
    room_score = 10
    if room_usage:
        vals = list(room_usage.values())
        avg = sum(vals) / len(vals)
        if avg > 0:
            var = sum((v - avg) ** 2 for v in vals) / len(vals)
            cv = math.sqrt(var) / avg
            room_score = max(0, 10 - int(cv * 10))

    total = dist_score + same_subj_score + gaps_score + wl_score + bal_score + cons_score + room_score
    max_possible = 100

    return {
        'total_score': total,
        'max_possible': max_possible,
        'percentage': round((total / max_possible) * 100, 1),
        'details': {
            'subject_distribution': {
                'score': dist_score, 'max': 20,
                'description': 'Distributes subjects across the week'
            },
            'no_same_subject_same_day': {
                'score': same_subj_score, 'max': 15,
                'description': 'Avoids multiple theory lectures of same course per day'
            },
            'minimize_student_gaps': {
                'score': gaps_score, 'max': 15,
                'description': 'Minimizes idle student gaps between classes'
            },
            'faculty_workload': {
                'score': wl_score, 'max': 15,
                'description': 'Maintains reasonable weekly faculty workload'
            },
            'faculty_daily_balance': {
                'score': bal_score, 'max': 10,
                'description': 'Balances daily faculty teaching load'
            },
            'consecutive_faculty_limit': {
                'score': cons_score, 'max': 15,
                'description': 'Avoids more than 3 consecutive teaching hours'
            },
            'room_utilization': {
                'score': room_score, 'max': 10,
                'description': 'Even distribution of room utilization'
            }
        }
    }


# ---------------------------------------------------------------------------
# 4. Scheduling Engine (CSP Backtracking Solver)
# ---------------------------------------------------------------------------
class SchedulingEngine:
    MAX_BACKTRACKS = 50000
    MAX_TIME_SECONDS = 30

    def __init__(self, config: WorkingConfig, courses: List[Course],
                 rooms: List[Room], faculty_list: List[Faculty],
                 sections: List[Section], batches: List[Batch] = None,
                 locked_assignments: List[dict] = None,
                 enforce_max_daily_hard: bool = False,
                 enforce_max_consecutive_hard: bool = False,
                 dept_time_slots: dict = None):
        self.config = config
        self.time_slots = generate_time_slots(config)
        self.dept_time_slots = dept_time_slots or {}
        self.rooms = rooms
        self.rooms_by_id = {r.id: r for r in rooms}
        self.sections_by_id = {s.id: s for s in sections}
        self.faculty_by_id = {f.id: f for f in faculty_list}
        self.courses_by_id = {c.id: c for c in courses}
        self.batches = batches or []
        self.batches_by_id = {b.id: b for b in self.batches}
        self.locked_assignments = locked_assignments or []
        self.enforce_max_daily_hard = enforce_max_daily_hard
        self.enforce_max_consecutive_hard = enforce_max_consecutive_hard
        self.ts_by_idx = {ts.index: ts for ts in self.time_slots}

        self.section_batches = {}
        for b in self.batches:
            self.section_batches.setdefault(b.section_id, []).append(b.id)

        self.sessions_by_id = {}
        self.sessions = self._create_sessions(courses)

        self.assignments = {}
        self.section_schedule = {}
        self.batch_schedule = {}
        self.faculty_schedule = {}
        self.room_schedule = {}
        self.cohort_schedule = {}
        self.sync_group_slots = {}

        self.backtrack_count = 0
        self.start_time = 0.0
        self.failed_session_counts = defaultdict(int)
        self.last_rejection_reasons = {}

    def _create_sessions(self, courses: List[Course]) -> List[ScheduleSession]:
        sessions = []
        multiplier = 60.0 / self.config.slot_duration_minutes

        for course in courses:
            req_room = self.rooms_by_id.get(course.required_room_id) if course.required_room_id else None

            # Theory sessions
            theory_hours = course.l + course.t
            if theory_hours > 0:
                ch = max(1, int(getattr(course, 'contact_hours', 1) or 1))
                hours_list = []
                rem = theory_hours
                while rem >= float(ch):
                    hours_list.append(float(ch))
                    rem -= float(ch)
                while rem >= 1.0:
                    hours_list.append(1.0)
                    rem -= 1.0
                if rem > 0:
                    hours_list.append(rem)

                for i, hrs in enumerate(hours_list):
                    d_slots = max(1, int(round(hrs * multiplier)))
                    fac = course.faculty_ids[i % len(course.faculty_ids)] if course.faculty_ids else None
                    sess_req_room = course.required_room_id if (req_room and req_room.room_type == RoomType.THEORY_ROOM) or (not req_room and course.required_room_id) else None
                    sess = ScheduleSession(
                        id=f"{course.id}_T{i}",
                        course_id=course.id,
                        course_name=course.name,
                        course_code=course.code,
                        course_type=CourseType.THEORY,
                        section_id=course.section_id,
                        faculty_ids=[fac] if fac else [],
                        room_type=RoomType.THEORY_ROOM,
                        required_room_id=sess_req_room,
                        session_index=i,
                        duration_slots=d_slots,
                        batch_id=None,
                        department_id=getattr(course, 'department_id', None),
                        course_category=getattr(course, 'course_category', 'REGULAR') or 'REGULAR',
                        linked_section_ids=list(getattr(course, 'linked_section_ids', []) or []),
                        sync_group_id=getattr(course, 'sync_group_id', None) or None,
                        student_count=getattr(course, 'student_count', None),
                    )
                    sessions.append(sess)
                    self.sessions_by_id[sess.id] = sess

            # Lab sessions
            if course.p > 0:
                batches = course.lab_batches if course.lab_batches else [None]
                ch = max(1, int(getattr(course, 'contact_hours', 1) or 1))
                # If contact_hours > 1 and p > contact_hours (e.g. Mini Project 0-0-4 with contact_hours=2), split into ch-hour sessions
                if ch > 1 and course.p > ch:
                    p_blocks = []
                    rem_p = course.p
                    while rem_p >= float(ch):
                        p_blocks.append(float(ch))
                        rem_p -= float(ch)
                    if rem_p > 0:
                        p_blocks.append(rem_p)
                else:
                    p_blocks = [course.p]

                for b_idx, batch_id in enumerate(batches):
                    batch_facs = list(getattr(course, "assistant_faculty_ids", []))
                    if course.faculty_ids:
                        fac = course.faculty_ids[b_idx % len(course.faculty_ids)]
                        batch_facs = [fac] + batch_facs

                    sess_req_room = course.required_room_id if (req_room and req_room.room_type == RoomType.LAB) or (not req_room and course.required_room_id) else None
                    for p_idx, p_hrs in enumerate(p_blocks):
                        d_slots = max(1, int(round(p_hrs * multiplier)))
                        sid = f"{course.id}_L{b_idx}" if len(p_blocks) == 1 else f"{course.id}_L{b_idx}_{p_idx}"
                        sess = ScheduleSession(
                            id=sid,
                            course_id=course.id,
                            course_name=course.name,
                            course_code=course.code,
                            course_type=CourseType.LAB,
                            section_id=course.section_id,
                            faculty_ids=batch_facs,
                            room_type=RoomType.LAB,
                            required_room_id=sess_req_room,
                            session_index=b_idx if len(p_blocks) == 1 else (b_idx * len(p_blocks) + p_idx),
                            duration_slots=d_slots,
                            batch_id=batch_id,
                            department_id=getattr(course, 'department_id', None),
                            course_category=getattr(course, 'course_category', 'REGULAR') or 'REGULAR',
                            linked_section_ids=list(getattr(course, 'linked_section_ids', []) or []),
                            sync_group_id=getattr(course, 'sync_group_id', None) or None,
                            student_count=getattr(course, 'student_count', None),
                        )
                        sessions.append(sess)
                        self.sessions_by_id[sess.id] = sess

        return sessions

    def _get_scheduling_strength(self, session: ScheduleSession) -> Optional[int]:
        if getattr(session, 'student_count', None):
            return int(session.student_count)
        if session.batch_id:
            batch = self.batches_by_id.get(session.batch_id)
            if batch and batch.strength is not None:
                return batch.strength
        section = self.sections_by_id.get(session.section_id)
        return section.strength if section else None

    def _get_suitable_rooms(self, session: ScheduleSession) -> List[Room]:
        suitable = []
        strength = self._get_scheduling_strength(session)

        home_room_id = None
        cat = getattr(session, 'course_category', 'REGULAR') or 'REGULAR'
        if not session.required_room_id and session.course_type == CourseType.THEORY and cat == 'REGULAR':
            section = self.sections_by_id.get(session.section_id)
            if section and getattr(section, 'home_room_id', None):
                home_room_id = section.home_room_id

        for r in self.rooms:
            if home_room_id and r.id != home_room_id:
                continue
            if session.department_id and not session.required_room_id:
                assigned = getattr(r, 'assigned_departments', None) or ([r.department_id] if getattr(r, 'department_id', None) else [])
                if assigned and session.department_id not in assigned and not getattr(r, 'is_shared', False):
                    continue
            if not check_room_suitability(session, r):
                continue
            if not check_room_capacity_by_strength(r, strength):
                continue
            suitable.append(r)

        if cat in ('DIPLOMA_BRIDGE', 'ELECTIVE') and not session.required_room_id:
            all_home_ids = {getattr(sec, 'home_room_id', None) for sec in self.sections_by_id.values() if getattr(sec, 'home_room_id', None)}
            own_home_ids = {
                getattr(self.sections_by_id.get(sid), 'home_room_id', None)
                for sid in self._effective_sections(session)
                if self.sections_by_id.get(sid) and getattr(self.sections_by_id.get(sid), 'home_room_id', None)
            }
            def _room_pri(r):
                if r.id not in all_home_ids:
                    return (0, r.capacity or 999)
                if r.id in own_home_ids:
                    return (1, r.capacity or 999)
                return (2, r.capacity or 999)
            suitable.sort(key=_room_pri)

        return suitable

    def _get_domain(self, session: ScheduleSession, lab_tiering: bool = False) -> List[Tuple[str, int, str]]:
        domain = []
        suitable_rooms = self._get_suitable_rooms(session)
        max_slots = len(self.time_slots)

        for day in self.config.working_days:
            for start_idx in range(max_slots):
                end_idx = start_idx + session.duration_slots
                if end_idx > max_slots:
                    break
                if session.duration_slots > 1:
                    slot_indices = list(range(start_idx, end_idx))
                    if not check_consecutive_slots(slot_indices, self.time_slots):
                        continue
                for r in suitable_rooms:
                    domain.append((day, start_idx, r.id))

        if lab_tiering and session.room_type == RoomType.LAB:
            dept_id = session.department_id
            room_tier = {}
            for r in suitable_rooms:
                assigned = getattr(r, 'assigned_departments', None) or ([r.department_id] if getattr(r, 'department_id', None) else [])
                is_shared_tier = 0 if (dept_id and dept_id in assigned and not getattr(r, 'is_shared', False)) else 1
                is_oversized = 1 if (r.capacity and r.capacity >= 60 and not session.required_room_id) else 0
                room_tier[r.id] = (is_shared_tier, is_oversized)
            domain.sort(key=lambda item: room_tier.get(item[2], (1, 1)))
        return domain

    def _effective_sections(self, session: ScheduleSession) -> List[str]:
        linked = list(getattr(session, 'linked_section_ids', []) or [])
        if session.section_id and session.section_id not in linked:
            linked.insert(0, session.section_id)
        return linked

    def _check_hard_constraints(self, session: ScheduleSession, day: str,
                                slot_indices: List[int], room_id: str) -> bool:
        cat = getattr(session, 'course_category', 'REGULAR') or 'REGULAR'
        sync_gid = getattr(session, 'sync_group_id', None)

        # Synchronized elective tracks must share the exact same (day, start_slot)
        if cat == 'ELECTIVE' and sync_gid:
            pinned = self.sync_group_slots.get((sync_gid, session.session_index))
            if pinned and pinned[2] > 0:
                if (day, slot_indices[0]) != (pinned[0], pinned[1]):
                    return False

        # Cohort blocking across all linked sections
        for sec_id in self._effective_sections(session):
            for s_idx in slot_indices:
                existing_ids = self.cohort_schedule.get(sec_id, {}).get(day, {}).get(s_idx, set())
                if existing_ids:
                    if cat == 'REGULAR':
                        if session.batch_id:
                            # Batch lab can share (sec_id, day, slot) with a DIFFERENT batch's REGULAR lab
                            for es_id in existing_ids:
                                es = self.sessions_by_id.get(es_id)
                                if not es or (getattr(es, 'course_category', 'REGULAR') or 'REGULAR') != 'REGULAR':
                                    return False
                                if not es.batch_id or es.batch_id == session.batch_id:
                                    return False
                        else:
                            return False
                    else:
                        for es_id in existing_ids:
                            es = self.sessions_by_id.get(es_id)
                            if not es or (getattr(es, 'course_category', 'REGULAR') or 'REGULAR') == 'REGULAR':
                                return False
                            if not sync_gid or getattr(es, 'sync_group_id', None) != sync_gid:
                                return False
                            if es.course_id == session.course_id and es.batch_id == session.batch_id:
                                return False
                if cat != 'REGULAR':
                    for bid in self.section_batches.get(sec_id, []):
                        if not check_batch_conflict(bid, day, [s_idx], self.batch_schedule):
                            return False

        if session.batch_id:
            if not check_batch_conflict(session.batch_id, day, slot_indices, self.batch_schedule):
                return False
            if cat == 'REGULAR' and not check_section_conflict(session.section_id, day, slot_indices, self.section_schedule):
                return False
        else:
            if cat == 'REGULAR':
                if not check_section_conflict(session.section_id, day, slot_indices, self.section_schedule):
                    return False
                for bid in self.section_batches.get(session.section_id, []):
                    if not check_batch_conflict(bid, day, slot_indices, self.batch_schedule):
                        return False

        if not check_faculty_conflict(session.faculty_ids, day, slot_indices, self.faculty_schedule):
            return False
        if not check_room_conflict(room_id, day, slot_indices, self.room_schedule):
            return False

        # Faculty unavailability (always hard); daily/consecutive limits (hard only if enabled)
        for fid in session.faculty_ids:
            fac = self.faculty_by_id.get(fid)
            if not fac:
                continue
            unavail = set(getattr(fac, 'unavailable_slots', []) or [])
            for s_idx in slot_indices:
                if f"{day}|{s_idx}" in unavail or f"{day}|ALL" in unavail:
                    return False

            if self.enforce_max_daily_hard:
                day_sched = self.faculty_schedule.get(fid, {}).get(day, {})
                max_daily = int(getattr(fac, 'max_daily_hours', 6) or 6)
                if len(day_sched) + len(slot_indices) > max_daily:
                    return False

            if self.enforce_max_consecutive_hard:
                day_sched = self.faculty_schedule.get(fid, {}).get(day, {})
                max_cons = int(getattr(fac, 'max_consecutive_hours', 3) or 3)
                combined_slots = sorted(set(day_sched.keys()) | set(slot_indices))
                streak = 1
                for i in range(len(combined_slots) - 1):
                    if combined_slots[i + 1] == combined_slots[i] + 1:
                        streak += 1
                        if streak > max_cons:
                            return False
                    else:
                        streak = 1

        return True

    def _score_candidate(self, session: ScheduleSession, day: str,
                         start_slot_idx: int, room_id: str,
                         lab_tiering: bool = False) -> float:
        score = 0.0

        # Penalize same subject twice in a day for same section
        sec_day = self.section_schedule.get(session.section_id, {}).get(day, {})
        for existing_sess_id in sec_day.values():
            existing = self.sessions_by_id.get(existing_sess_id)
            if existing and existing.course_code == session.course_code:
                score -= 10
                break

        # Preference for earlier slots, and for multi-slot sessions prefer flush/non-fragmenting placement within contiguous blocks
        score -= start_slot_idx * 0.1
        if session.duration_slots >= 2 and self.time_slots:
            b_start = start_slot_idx
            while b_start > 0 and check_consecutive_slots([b_start - 1, b_start], self.time_slots):
                b_start -= 1
            b_end = start_slot_idx + session.duration_slots - 1
            while b_end + 1 < len(self.time_slots) and check_consecutive_slots([b_end, b_end + 1], self.time_slots):
                b_end += 1
            r_day = self.room_schedule.get(room_id, {}).get(day, {})
            left_free = 0
            k = start_slot_idx - 1
            while k >= b_start and k not in r_day:
                left_free += 1
                k -= 1
            right_free = 0
            k = start_slot_idx + session.duration_slots
            while k <= b_end and k not in r_day:
                right_free += 1
                k += 1
            if left_free == 0 or right_free == 0:
                score += 5.0
            if left_free == 1 or right_free == 1:
                score -= 6.0

        # Bonus for faculty preferred slots
        for fid in session.faculty_ids:
            fac = self.faculty_by_id.get(fid)
            if fac:
                prefs = set(getattr(fac, 'preferred_slots', []) or [])
                for offset in range(session.duration_slots):
                    if f"{day}|{start_slot_idx + offset}" in prefs:
                        score += 3.0

        # Department room affinity
        room = self.rooms_by_id.get(room_id)
        if room:
            if session.room_type == RoomType.LAB:
                assigned = getattr(room, 'assigned_departments', None) or ([room.department_id] if getattr(room, 'department_id', None) else [])
                if session.department_id and session.department_id in assigned and not getattr(room, 'is_shared', False):
                    score += 15.0
                elif getattr(room, 'is_shared', False):
                    score -= 10.0
                if lab_tiering and not session.required_room_id:
                    strength = self._get_scheduling_strength(session)
                    if strength and strength <= 40 and room.capacity and room.capacity >= 60:
                        score -= 12.0
            elif session.department_id and getattr(room, 'department_id', None) == session.department_id:
                score += 1.5

        # Penalize faculty overload on same day
        for fid in session.faculty_ids:
            fac_day = self.faculty_schedule.get(fid, {}).get(day, {})
            if len(fac_day) >= 3:
                score -= 5

        # Distribute classes evenly across days
        sec_sched = self.section_schedule.get(session.section_id, {})
        score -= len(sec_sched.get(day, {})) * 0.5

        return score

    def _assign(self, session: ScheduleSession, day: str,
                start_slot_idx: int, room_id: str):
        self.assignments[session.id] = Assignment(
            session_id=session.id,
            day=day,
            start_slot_index=start_slot_idx,
            room_id=room_id
        )
        cat = getattr(session, 'course_category', 'REGULAR') or 'REGULAR'
        sync_gid = getattr(session, 'sync_group_id', None)
        if cat == 'ELECTIVE' and sync_gid:
            key = (sync_gid, session.session_index)
            cur = self.sync_group_slots.get(key)
            if cur:
                self.sync_group_slots[key] = (cur[0], cur[1], cur[2] + 1)
            else:
                self.sync_group_slots[key] = (day, start_slot_idx, 1)

        for slot in range(start_slot_idx, start_slot_idx + session.duration_slots):
            for sec_id in self._effective_sections(session):
                self.cohort_schedule.setdefault(sec_id, {}).setdefault(day, {}).setdefault(slot, set()).add(session.id)
            if session.batch_id:
                self.batch_schedule.setdefault(session.batch_id, {}).setdefault(day, {})[slot] = session.id
            elif cat == 'REGULAR':
                self.section_schedule.setdefault(session.section_id, {}).setdefault(day, {})[slot] = session.id
            for fid in session.faculty_ids:
                self.faculty_schedule.setdefault(fid, {}).setdefault(day, {})[slot] = session.id
            self.room_schedule.setdefault(room_id, {}).setdefault(day, {})[slot] = session.id

    def _unassign(self, session: ScheduleSession):
        assign = self.assignments.pop(session.id)
        cat = getattr(session, 'course_category', 'REGULAR') or 'REGULAR'
        sync_gid = getattr(session, 'sync_group_id', None)
        if cat == 'ELECTIVE' and sync_gid:
            key = (sync_gid, session.session_index)
            cur = self.sync_group_slots.get(key)
            if cur:
                if cur[2] <= 1:
                    self.sync_group_slots.pop(key, None)
                else:
                    self.sync_group_slots[key] = (cur[0], cur[1], cur[2] - 1)

        for slot in range(assign.start_slot_index, assign.start_slot_index + session.duration_slots):
            for sec_id in self._effective_sections(session):
                slot_set = self.cohort_schedule.get(sec_id, {}).get(assign.day, {}).get(slot)
                if slot_set:
                    slot_set.discard(session.id)
            if session.batch_id:
                del self.batch_schedule[session.batch_id][assign.day][slot]
            elif cat == 'REGULAR':
                del self.section_schedule[session.section_id][assign.day][slot]
            for fid in session.faculty_ids:
                del self.faculty_schedule[fid][assign.day][slot]
            del self.room_schedule[assign.room_id][assign.day][slot]

    def _backtrack(self, idx: int, jitter: float = 0.0, use_mrv: bool = False) -> bool:
        if idx == len(self.sessions):
            return True

        if self.backtrack_count >= self.MAX_BACKTRACKS:
            return False
        if (time.time() - self.start_time) >= self.MAX_TIME_SECONDS:
            return False

        # Dynamic MRV + Forward Checking for non-elective multi-slot labs (enabled on fallback pass)
        swapped_j = None
        if use_mrv and self.sessions[idx].duration_slots > 1 and (getattr(self.sessions[idx], 'course_category', 'REGULAR') or 'REGULAR') != 'ELECTIVE':
            best_j = idx
            best_cnt = 10**9
            for j in range(idx, len(self.sessions)):
                cand = self.sessions[j]
                if cand.duration_slots <= 1 or (getattr(cand, 'course_category', 'REGULAR') or 'REGULAR') == 'ELECTIVE':
                    break
                dom = self._domain_cache.get(cand.id) if hasattr(self, '_domain_cache') else self._get_domain(cand)
                cnt = 0
                for (d, s_idx, r_id) in dom:
                    if self._check_hard_constraints(cand, d, list(range(s_idx, s_idx + cand.duration_slots)), r_id):
                        cnt += 1
                        if cnt >= best_cnt:
                            break
                if cnt == 0:
                    self.failed_session_counts[cand.id] += 1
                    return False
                if cnt < best_cnt:
                    best_cnt = cnt
                    best_j = j
                    if best_cnt == 1:
                        break
            if best_j != idx:
                self.sessions[idx], self.sessions[best_j] = self.sessions[best_j], self.sessions[idx]
                swapped_j = best_j

        session = self.sessions[idx]
        domain = self._domain_cache.get(session.id) if hasattr(self, '_domain_cache') else self._get_domain(session)

        viable = []
        rej_counts = defaultdict(int)
        for (day, start_idx, room_id) in domain:
            slot_indices = list(range(start_idx, start_idx + session.duration_slots))
            if not self._check_hard_constraints(session, day, slot_indices, room_id):
                # Record specific reason for diagnostics if this session becomes a bottleneck
                if not check_room_conflict(room_id, day, slot_indices, self.room_schedule):
                    rej_counts['room_busy'] += 1
                elif not check_faculty_conflict(session.faculty_ids, day, slot_indices, self.faculty_schedule):
                    rej_counts['faculty_busy'] += 1
                elif any(
                    f"{day}|{s_idx}" in set(getattr(self.faculty_by_id.get(fid), 'unavailable_slots', []) or [])
                    or f"{day}|ALL" in set(getattr(self.faculty_by_id.get(fid), 'unavailable_slots', []) or [])
                    for fid in session.faculty_ids for s_idx in slot_indices if fid in self.faculty_by_id
                ):
                    rej_counts['faculty_unavailable'] += 1
                else:
                    rej_counts['section_or_batch_busy'] += 1
                continue
            score = self._score_candidate(session, day, start_idx, room_id, lab_tiering=use_mrv)
            if jitter > 0:
                score += random.uniform(-jitter, jitter)
            viable.append((score, day, start_idx, room_id))

        if not viable:
            self.failed_session_counts[session.id] += 1
            self.last_rejection_reasons[session.id] = dict(rej_counts)
            if swapped_j is not None:
                self.sessions[idx], self.sessions[swapped_j] = self.sessions[swapped_j], self.sessions[idx]
            return False

        viable.sort(key=lambda x: -x[0])

        for (score, day, slot_idx, room_id) in viable:
            slot_indices = list(range(slot_idx, slot_idx + session.duration_slots))
            if not self._check_hard_constraints(session, day, slot_indices, room_id):
                continue

            self._assign(session, day, slot_idx, room_id)
            if self._backtrack(idx + 1, jitter=jitter, use_mrv=use_mrv):
                return True
            self._unassign(session)
            self.backtrack_count += 1

        self.failed_session_counts[session.id] += 1
        if rej_counts:
            self.last_rejection_reasons[session.id] = dict(rej_counts)
        if swapped_j is not None:
            self.sessions[idx], self.sessions[swapped_j] = self.sessions[swapped_j], self.sessions[idx]
        return False

    def _reset_schedules(self):
        self.assignments.clear()
        self.section_schedule.clear()
        self.batch_schedule.clear()
        self.faculty_schedule.clear()
        self.room_schedule.clear()
        self.cohort_schedule = {}
        self.sync_group_slots = {}
        for la in self.locked_assignments:
            day = la.get('day')
            start_idx = int(la.get('start_slot_index', 0))
            dur = int(la.get('duration_slots', 1))
            room_id = la.get('room_id')
            sec_id = la.get('section_id')
            batch_id = la.get('batch_id')
            fac_ids = la.get('faculty_ids', [])
            lid = la.get('session_id', 'LOCKED')
            for slot in range(start_idx, start_idx + dur):
                if sec_id:
                    self.cohort_schedule.setdefault(sec_id, {}).setdefault(day, {}).setdefault(slot, set()).add(lid)
                if batch_id:
                    self.batch_schedule.setdefault(batch_id, {}).setdefault(day, {})[slot] = lid
                elif sec_id:
                    self.section_schedule.setdefault(sec_id, {}).setdefault(day, {})[slot] = lid
                for fid in fac_ids:
                    self.faculty_schedule.setdefault(fid, {}).setdefault(day, {})[slot] = lid
                if room_id:
                    self.room_schedule.setdefault(room_id, {}).setdefault(day, {})[slot] = lid

    def solve(self) -> dict:
        self._domain_cache = {s.id: self._get_domain(s) for s in self.sessions}
        domain_sizes = {s.id: len(self._domain_cache[s.id]) for s in self.sessions}
        # Prioritize multi-slot practicals first (so 1h slots never fragment 3h lab blocks), then electives/diploma, then MRV
        def _sort_key(s: ScheduleSession):
            cat = getattr(s, 'course_category', 'REGULAR') or 'REGULAR'
            is_lab = 0 if getattr(s, 'room_type', '') == 'LAB' else 1
            cat_pri = 0 if cat == 'ELECTIVE' else (1 if cat == 'DIPLOMA_BRIDGE' else 2)
            sg = getattr(s, 'sync_group_id', None) or ''
            return (-s.duration_slots, is_lab, cat_pri, sg, s.session_index if cat == 'ELECTIVE' else 0, domain_sizes[s.id])
        self.sessions.sort(key=_sort_key)

        self.backtrack_count = 0
        self.start_time = time.time()
        self.failed_session_counts.clear()
        self.last_rejection_reasons.clear()
        self._reset_schedules()

        solved = False
        saved_max = self.MAX_BACKTRACKS
        for init_jitter, bt_cap, use_mrv in ((0.0, 6000, False), (0.0, 25000, True), (1.2, 8000, True)):
            if use_mrv:
                self._domain_cache = {s.id: self._get_domain(s, lab_tiering=True) for s in self.sessions}
            self.MAX_BACKTRACKS = bt_cap
            self.backtrack_count = 0
            self._reset_schedules()
            if self._backtrack(0, jitter=init_jitter, use_mrv=use_mrv):
                solved = True
                break
        self.MAX_BACKTRACKS = saved_max

        if not solved:
            diag_text, reasons = self._diagnose()
            return {
                'status': 'infeasible',
                'message': 'No feasible conflict-free timetable found with the current constraints.',
                'diagnostics': diag_text,
                'reasons': reasons
            }

        # Multi-start optimization: explore additional valid schedules within 1.5s to maximize soft score
        best_assignments = dict(self.assignments)
        best_score = compute_soft_score(list(best_assignments.values()), self.sessions, self.config, self.time_slots)
        candidates_evaluated = 1

        opt_deadline = self.start_time + 1.5
        for attempt in range(6):
            if time.time() >= opt_deadline:
                break
            self._reset_schedules()
            self.backtrack_count = 0
            # Temporarily cap backtracks per restart so restarts stay snappy
            saved_max = self.MAX_BACKTRACKS
            self.MAX_BACKTRACKS = 3000
            ok = self._backtrack(0, jitter=1.5 + attempt * 0.5)
            self.MAX_BACKTRACKS = saved_max
            if ok:
                candidates_evaluated += 1
                sc = compute_soft_score(list(self.assignments.values()), self.sessions, self.config, self.time_slots)
                if sc['total_score'] > best_score['total_score']:
                    best_score = sc
                    best_assignments = dict(self.assignments)

        # Restore best-scoring schedule
        self._reset_schedules()
        for sess_id, assign in best_assignments.items():
            self._assign(self.sessions_by_id[sess_id], assign.day, assign.start_slot_index, assign.room_id)

        assignments_list = list(self.assignments.values())
        elapsed_ms = int((time.time() - self.start_time) * 1000)
        return {
            'status': 'success',
            'assignments': self._format_assignments(),
            'assignments_data': [a.to_dict() for a in assignments_list],
            'soft_score': best_score,
            'stats': {
                'total_sessions': len(self.sessions),
                'backtracks': self.backtrack_count,
                'time_ms': elapsed_ms,
                'candidates_evaluated': candidates_evaluated,
            }
        }

    def _diagnose(self):
        reasons = []
        total_slots_per_day = len(self.time_slots)
        total_days = len(self.config.working_days)
        total_slots_per_room = total_slots_per_day * total_days

        if total_slots_per_day == 0 or total_days == 0:
            reasons.append("No valid working days or time slots generated. Check Start/End time, Slot Duration, and Lunch/Breaks in Configuration.")
            return "\n".join(reasons), reasons

        # 1. Check sessions with empty domains
        zero_room_issues = set()
        zero_window_issues = set()
        for s in self.sessions:
            rooms = self._get_suitable_rooms(s)
            if not rooms:
                strength = self._get_scheduling_strength(s)
                if s.required_room_id:
                    zero_room_issues.add(f"Course {s.course_code} ({s.section_id}): Required room '{s.required_room_id}' is missing, wrong type, or smaller than strength ({strength}).")
                else:
                    zero_room_issues.add(f"Course {s.course_code} ({s.section_id}): No {s.room_type} room found with capacity >= {strength or 'any'} (or check Section home_room_id).")
            elif not self._get_domain(s):
                zero_window_issues.add(f"Course {s.course_code} ({s.section_id}): Needs {s.duration_slots} consecutive slots, but no unbroken window fits between lunch/breaks.")

        reasons.extend(sorted(zero_room_issues)[:8])
        reasons.extend(sorted(zero_window_issues)[:6])

        # 2. Check Faculty workload vs max_daily_hours & unavailable slots
        fac_hours = defaultdict(int)
        for s in self.sessions:
            for fid in s.faculty_ids:
                fac_hours[fid] += s.duration_slots
        for fid, hrs in fac_hours.items():
            fac = self.faculty_by_id.get(fid)
            if not fac:
                reasons.append(f"Faculty ID '{fid}' is assigned to a course but does not exist in Faculty list.")
                continue
            max_weekly = int(getattr(fac, 'max_daily_hours', 4) or 4) * total_days
            unavail_count = len(getattr(fac, 'unavailable_slots', []) or [])
            avail_slots = max(0, total_slots_per_room - unavail_count)
            if hrs > max_weekly:
                reasons.append(f"Faculty overload: {fac.name} ({fid}) needs {hrs} hrs/week, exceeding max_daily_hours ({fac.max_daily_hours} x {total_days} days = {max_weekly} hrs).")
            elif hrs > avail_slots:
                reasons.append(f"Faculty availability conflict: {fac.name} ({fid}) needs {hrs} hrs/week, but only {avail_slots} non-blocked slots are available.")

        # 3. Check Section weekly demand
        sec_hours = defaultdict(int)
        for s in self.sessions:
            if not s.batch_id:
                sec_hours[s.section_id] += s.duration_slots
        for sid, hrs in sec_hours.items():
            if hrs > total_slots_per_room:
                reasons.append(f"Section {sid} has {hrs} theory hrs/week, exceeding {total_slots_per_room} total weekly slots.")

        # 4. Room capacity shortfalls
        generic_theory_demand = sum(s.duration_slots for s in self.sessions if s.course_type == CourseType.THEORY)
        generic_lab_demand = sum(s.duration_slots for s in self.sessions if s.course_type == CourseType.LAB)
        theory_rooms = [r for r in self.rooms if r.room_type == RoomType.THEORY_ROOM]
        lab_rooms = [r for r in self.rooms if r.room_type == RoomType.LAB]
        theory_slots_avail = total_slots_per_room * len(theory_rooms)
        lab_slots_avail = total_slots_per_room * len(lab_rooms)

        if generic_theory_demand > theory_slots_avail:
            reasons.append(f"Theory room capacity shortfall: {generic_theory_demand} theory slots needed, only {theory_slots_avail} available across {len(theory_rooms)} theory room(s).")
        if generic_lab_demand > lab_slots_avail:
            reasons.append(f"Lab room capacity shortfall: {generic_lab_demand} lab slots needed, only {lab_slots_avail} available across {len(lab_rooms)} lab room(s).")

        # 4b. Half-day lab block contention analysis
        multi_labs = [s for s in self.sessions if s.course_type == CourseType.LAB and s.duration_slots >= 2]
        if multi_labs and lab_rooms:
            # Count unbroken blocks of length >= 2 per day (e.g. morning + afternoon = 2 blocks/day)
            blocks_per_day = 0
            cur_run = 0
            for idx_s, ts in enumerate(self.time_slots):
                if idx_s == 0:
                    cur_run = 1
                else:
                    prev_ts = self.time_slots[idx_s - 1]
                    gap = time_to_minutes(ts.start_time) - time_to_minutes(prev_ts.end_time)
                    if gap <= 20:
                        cur_run += 1
                    else:
                        if cur_run >= 2:
                            blocks_per_day += 1
                        cur_run = 1
            if cur_run >= 2:
                blocks_per_day += 1

            total_blocks_per_room = blocks_per_day * total_days
            total_lab_blocks = total_blocks_per_room * len(lab_rooms)
            if len(multi_labs) > total_lab_blocks * 0.65:
                day_hint = " Enable Saturday in Configuration or add another LAB room." if total_days < 6 else " Add another LAB room or reduce lab hours."
                reasons.append(
                    f"Lab half-day block bottleneck: On {total_days} working day(s), each lab room has {total_blocks_per_room} half-day blocks ({blocks_per_day}/day × {total_days} days = {total_lab_blocks} total across {len(lab_rooms)} labs) for {len(multi_labs)} multi-hour lab sessions.{day_hint}"
                )

        # 5. Faculty unavailability impact on multi-slot / lab windows
        for fid, hrs in fac_hours.items():
            fac = self.faculty_by_id.get(fid)
            if not fac:
                continue
            unavail = set(getattr(fac, 'unavailable_slots', []) or [])
            if not unavail:
                continue
            fac_multi_sessions = [s for s in self.sessions if fid in s.faculty_ids and s.duration_slots >= 2]
            if fac_multi_sessions:
                max_dur = max(s.duration_slots for s in fac_multi_sessions)
                valid_windows = 0
                for d in self.config.working_days:
                    for st in range(total_slots_per_day - max_dur + 1):
                        win = list(range(st, st + max_dur))
                        if check_consecutive_slots(win, self.time_slots) and not any(
                            f"{d}|{sl}" in unavail or f"{d}|ALL" in unavail for sl in win
                        ):
                            valid_windows += 1
                if valid_windows < len(fac_multi_sessions):
                    reasons.append(
                        f"Faculty {fac.name} ({fid}) has {len(unavail)} unavailable slot(s), leaving only {valid_windows} valid {max_dur}-hour window(s) for {len(fac_multi_sessions)} multi-hour session(s)."
                    )
                else:
                    reasons.append(
                        f"Faculty {fac.name} ({fid}) has {len(unavail)} unavailable slot(s) while teaching {hrs} hrs/week (including {len(fac_multi_sessions)} multi-hour lab(s)), heavily restricting valid placements."
                    )

        # 6. Top bottleneck sessions from backtracking search
        if self.failed_session_counts:
            top_failed = sorted(self.failed_session_counts.items(), key=lambda x: -x[1])[:4]
            for sid, fail_cnt in top_failed:
                sess = self.sessions_by_id.get(sid)
                if not sess:
                    continue
                fac_names = ", ".join(
                    f"{self.faculty_by_id[fid].name} ({fid})" if fid in self.faculty_by_id else fid
                    for fid in sess.faculty_ids
                ) or "None"
                rej = self.last_rejection_reasons.get(sid, {})
                rej_str = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in sorted(rej.items(), key=lambda x: -x[1]))
                batch_str = f" Batch {sess.batch_id}" if sess.batch_id else ""
                room_str = f", Req Room: {sess.required_room_id}" if sess.required_room_id else ""
                reasons.append(
                    f"Bottleneck at {sess.course_code} {sess.course_name} ({sess.section_id}{batch_str}, {sess.duration_slots}h {sess.course_type}, Faculty: {fac_names}{room_str}) — failed {fail_cnt}x ({rej_str or 'no valid slots'})."
                )

        if not reasons:
            reasons.append(
                f"Solver exhausted search ({self.backtrack_count} backtracks in {int((time.time() - self.start_time) * 1000)}ms) due to tight faculty/room/section overlap."
            )

        summary = [
            f"Theory demand: {generic_theory_demand} slots (Available: {theory_slots_avail})",
            f"Lab demand: {generic_lab_demand} slots (Available: {lab_slots_avail})",
            "",
            "Detailed Reasons:",
            *[f"- {r}" for r in reasons]
        ]
        return "\n".join(summary), reasons

    def _format_assignments(self) -> List[dict]:
        result = []
        for assign in self.assignments.values():
            sess = self.sessions_by_id[assign.session_id]
            sec = self.sections_by_id.get(sess.section_id)
            fac_names = [self.faculty_by_id[fid].name for fid in sess.faculty_ids if fid in self.faculty_by_id]
            room = self.rooms_by_id.get(assign.room_id)
            sess_dept = getattr(sess, 'department_id', None) or (sec.department_id if sec else None)
            ts_list = self.dept_time_slots.get(sess_dept) or self.time_slots
            if not ts_list or assign.start_slot_index >= len(ts_list):
                continue
            start_ts = ts_list[assign.start_slot_index]
            end_idx = min(assign.start_slot_index + sess.duration_slots - 1, len(ts_list) - 1)
            end_ts = ts_list[end_idx]
            batch = self.batches_by_id.get(sess.batch_id) if sess.batch_id else None

            result.append({
                'session_id': sess.id,
                'day': assign.day,
                'start_slot_index': assign.start_slot_index,
                'time_start': start_ts.start_time,
                'time_end': end_ts.end_time,
                'section_id': sess.section_id,
                'section_name': sec.name if sec else sess.section_id,
                'department_id': getattr(sess, 'department_id', None) or (sec.department_id if sec else None),
                'batch_id': sess.batch_id or '',
                'batch_name': batch.name if batch else 'ALL',
                'course_name': sess.course_name,
                'course_code': sess.course_code,
                'course_type': sess.course_type,
                'faculty_ids': sess.faculty_ids,
                'faculty_name': ", ".join(fac_names),
                'room_id': assign.room_id,
                'room_name': room.name if room else assign.room_id,
                'duration_slots': sess.duration_slots,
            })

        day_order = {d: i for i, d in enumerate(self.config.working_days)}
        result.sort(key=lambda x: (day_order.get(x['day'], 99), x['time_start'],
                                   x['section_name'], x['batch_name']))
        return result

    def get_section_view(self, section_id: str) -> dict:
        days = self.config.working_days
        slots = [{'index': s.index, 'start_time': s.start_time, 'end_time': s.end_time} for s in self.time_slots]
        grid = {day: {} for day in days}

        # Theory (section-level)
        sec_sched = self.section_schedule.get(section_id, {})
        for day in days:
            for slot_idx, sess_id in sec_sched.get(day, {}).items():
                sess = self.sessions_by_id.get(sess_id)
                assign = self.assignments.get(sess_id)
                if not sess or not assign:
                    continue
                fac_names = [self.faculty_by_id[fid].name for fid in sess.faculty_ids if fid in self.faculty_by_id]
                room = self.rooms_by_id.get(assign.room_id)
                grid[day][str(slot_idx)] = {
                    'session_id': sess.id,
                    'start_slot_index': assign.start_slot_index,
                    'duration_slots': sess.duration_slots,
                    'room_id': assign.room_id,
                    'subject': sess.course_name,
                    'code': sess.course_code,
                    'type': sess.course_type,
                    'batch': 'ALL',
                    'faculty': ", ".join(fac_names),
                    'room': room.name if room else assign.room_id,
                }

        # Labs (batch-level)
        for bid in self.section_batches.get(section_id, []):
            batch_sched = self.batch_schedule.get(bid, {})
            batch = self.batches_by_id.get(bid)
            for day in days:
                for slot_idx, sess_id in batch_sched.get(day, {}).items():
                    sess = self.sessions_by_id.get(sess_id)
                    assign = self.assignments.get(sess_id)
                    if not sess or not assign:
                        continue
                    fac_names = [self.faculty_by_id[fid].name for fid in sess.faculty_ids if fid in self.faculty_by_id]
                    room = self.rooms_by_id.get(assign.room_id)
                    key = str(slot_idx)
                    entry = {
                        'session_id': sess.id,
                        'start_slot_index': assign.start_slot_index,
                        'duration_slots': sess.duration_slots,
                        'room_id': assign.room_id,
                        'subject': sess.course_name,
                        'code': sess.course_code,
                        'type': sess.course_type,
                        'batch': batch.name if batch else bid,
                        'faculty': ", ".join(fac_names),
                        'room': room.name if room else assign.room_id,
                    }
                    if key in grid[day]:
                        existing = grid[day][key]
                        if isinstance(existing, list):
                            existing.append(entry)
                        else:
                            grid[day][key] = [existing, entry]
                    else:
                        grid[day][key] = entry

        # Cohort / Linked-Section sessions (Diploma Bridge & Parallel Electives)
        coh_sched = getattr(self, 'cohort_schedule', {}).get(section_id, {})
        for day in days:
            for slot_idx, sess_ids in coh_sched.get(day, {}).items():
                key = str(slot_idx)
                for sess_id in sorted(sess_ids):
                    sess = self.sessions_by_id.get(sess_id)
                    assign = self.assignments.get(sess_id)
                    if not sess or not assign:
                        continue
                    cat = getattr(sess, 'course_category', 'REGULAR') or 'REGULAR'
                    if cat == 'REGULAR' and sess.section_id == section_id:
                        continue
                    # Avoid duplicate if already added
                    cur = grid[day].get(key)
                    if isinstance(cur, dict) and cur.get('session_id') == sess.id:
                        continue
                    if isinstance(cur, list) and any(x.get('session_id') == sess.id for x in cur):
                        continue
                    fac_names = [self.faculty_by_id[fid].name for fid in sess.faculty_ids if fid in self.faculty_by_id]
                    room = self.rooms_by_id.get(assign.room_id)
                    tag = 'DIP' if cat == 'DIPLOMA_BRIDGE' else ('ELEC' if cat == 'ELECTIVE' else 'ALL')
                    entry = {
                        'session_id': sess.id,
                        'start_slot_index': assign.start_slot_index,
                        'duration_slots': sess.duration_slots,
                        'room_id': assign.room_id,
                        'subject': sess.course_name,
                        'code': sess.course_code,
                        'type': sess.course_type,
                        'batch': tag,
                        'faculty': ", ".join(fac_names),
                        'room': room.name if room else assign.room_id,
                    }
                    if key in grid[day]:
                        existing = grid[day][key]
                        if isinstance(existing, list):
                            existing.append(entry)
                        else:
                            grid[day][key] = [existing, entry]
                    else:
                        grid[day][key] = entry

        return {'days': days, 'slots': slots, 'grid': grid}

    def get_faculty_view(self, faculty_id: str) -> dict:
        return self._build_simple_view(self.faculty_schedule.get(faculty_id, {}), 'faculty')

    def get_room_view(self, room_id: str) -> dict:
        return self._build_simple_view(self.room_schedule.get(room_id, {}), 'room')

    def _build_simple_view(self, entity_sched: dict, view_type: str) -> dict:
        days = self.config.working_days
        slots = [{'index': s.index, 'start_time': s.start_time, 'end_time': s.end_time} for s in self.time_slots]
        grid = {day: {} for day in days}

        for day in days:
            for slot_idx, sess_id in entity_sched.get(day, {}).items():
                sess = self.sessions_by_id.get(sess_id)
                assign = self.assignments.get(sess_id)
                if not sess or not assign:
                    continue
                batch = self.batches_by_id.get(sess.batch_id) if sess.batch_id else None
                sec = self.sections_by_id.get(sess.section_id)
                room = self.rooms_by_id.get(assign.room_id)
                fac_names = [self.faculty_by_id[fid].name for fid in sess.faculty_ids if fid in self.faculty_by_id]

                info = {
                    'session_id': sess.id,
                    'start_slot_index': assign.start_slot_index,
                    'duration_slots': sess.duration_slots,
                    'room_id': assign.room_id,
                    'subject': sess.course_name,
                    'code': sess.course_code,
                    'type': sess.course_type,
                    'batch': batch.name if batch else 'ALL',
                    'section': sec.name if sec else sess.section_id,
                }
                if view_type == 'faculty':
                    info['room'] = room.name if room else assign.room_id
                elif view_type == 'room':
                    info['faculty'] = ", ".join(fac_names)

                grid[day][str(slot_idx)] = info

        return {'days': days, 'slots': slots, 'grid': grid}


# ---------------------------------------------------------------------------
# 5. Live Operations: Drag-and-Drop Move, Free Lab Finder
# ---------------------------------------------------------------------------
def check_move_validity(engine: SchedulingEngine, session_id: str,
                        target_day: str, target_slot_index: int,
                        target_room_id: Optional[str] = None) -> dict:
    sess = engine.sessions_by_id.get(session_id)
    if not sess:
        return {'valid': False, 'conflicts': ['Session not found']}
    old_assign = engine.assignments.get(session_id)
    if not old_assign:
        return {'valid': False, 'conflicts': ['Session is not currently scheduled']}

    room_id = target_room_id or old_assign.room_id
    room = engine.rooms_by_id.get(room_id)
    if not room:
        return {'valid': False, 'conflicts': [f'Room {room_id} not found']}

    if target_day not in engine.config.working_days:
        return {'valid': False, 'conflicts': [f'Invalid working day: {target_day}']}

    slot_indices = list(range(target_slot_index, target_slot_index + sess.duration_slots))
    if target_slot_index < 0 or target_slot_index + sess.duration_slots > len(engine.time_slots):
        return {'valid': False, 'conflicts': ['Target slot exceeds daily time slots']}
    if not check_consecutive_slots(slot_indices, engine.time_slots):
        return {'valid': False, 'conflicts': ['Multi-slot session cannot span across lunch/long break']}

    conflicts = []
    if not check_room_suitability(sess, room):
        conflicts.append(f'Room {room.name} is not suitable for {sess.course_type}')
    strength = engine._get_scheduling_strength(sess)
    if not check_room_capacity_by_strength(room, strength):
        conflicts.append(f'Room {room.name} capacity ({room.capacity}) < strength ({strength})')

    # Temporarily unassign to check without self-conflict
    engine._unassign(sess)
    try:
        if sess.batch_id:
            if not check_batch_conflict(sess.batch_id, target_day, slot_indices, engine.batch_schedule):
                conflicts.append(f'Batch {sess.batch_id} is busy at {target_day} slot {target_slot_index + 1}')
            if not check_section_conflict(sess.section_id, target_day, slot_indices, engine.section_schedule):
                conflicts.append(f'Section {sess.section_id} has a theory class at {target_day} slot {target_slot_index + 1}')
        else:
            if not check_section_conflict(sess.section_id, target_day, slot_indices, engine.section_schedule):
                conflicts.append(f'Section {sess.section_id} is busy at {target_day} slot {target_slot_index + 1}')
            for bid in engine.section_batches.get(sess.section_id, []):
                if not check_batch_conflict(bid, target_day, slot_indices, engine.batch_schedule):
                    conflicts.append(f'Batch {bid} has a lab at {target_day} slot {target_slot_index + 1}')

        for fid in sess.faculty_ids:
            if not check_faculty_conflict([fid], target_day, slot_indices, engine.faculty_schedule):
                fname = engine.faculty_by_id[fid].name if fid in engine.faculty_by_id else fid
                conflicts.append(f'Faculty {fname} is busy at {target_day} slot {target_slot_index + 1}')
            fac = engine.faculty_by_id.get(fid)
            if fac:
                unavail = set(getattr(fac, 'unavailable_slots', []) or [])
                for s_idx in slot_indices:
                    if f'{target_day}|{s_idx}' in unavail or f'{target_day}|ALL' in unavail:
                        conflicts.append(f'Faculty {fac.name} is marked unavailable on {target_day} slot {s_idx + 1}')

        if not check_room_conflict(room_id, target_day, slot_indices, engine.room_schedule):
            conflicts.append(f'Room {room.name} is already occupied at {target_day} slot {target_slot_index + 1}')
    finally:
        engine._assign(sess, old_assign.day, old_assign.start_slot_index, old_assign.room_id)

    return {'valid': len(conflicts) == 0, 'conflicts': conflicts}


def execute_move(engine: SchedulingEngine, session_id: str,
                 target_day: str, target_slot_index: int,
                 target_room_id: Optional[str] = None) -> dict:
    check = check_move_validity(engine, session_id, target_day, target_slot_index, target_room_id)
    if not check['valid']:
        return {'status': 'error', 'conflicts': check['conflicts']}
    sess = engine.sessions_by_id[session_id]
    old_assign = engine.assignments[session_id]
    room_id = target_room_id or old_assign.room_id
    engine._unassign(sess)
    engine._assign(sess, target_day, target_slot_index, room_id)
    return {'status': 'ok', 'assignments': engine._format_assignments()}


def get_free_labs(engine: Optional[SchedulingEngine], rooms: List[Room], config: Optional[WorkingConfig],
                  day: Optional[str] = None, slot_index: Optional[int] = None,
                  department_id: Optional[str] = None) -> dict:
    lab_rooms = [r for r in rooms if r.room_type == RoomType.LAB]
    if department_id:
        lab_rooms = [
            r for r in lab_rooms
            if r.is_shared
            or department_id in (getattr(r, 'assigned_departments', []) or [])
            or (not getattr(r, 'assigned_departments', None) and r.department_id == department_id)
        ]

    days = config.working_days if config else []
    slots = generate_time_slots(config) if config else []
    slots_data = [{'index': s.index, 'start_time': s.start_time, 'end_time': s.end_time} for s in slots]

    room_schedule = engine.room_schedule if engine else {}
    sessions_by_id = engine.sessions_by_id if engine else {}

    labs_info = []
    for r in lab_rooms:
        weekly = {}
        free_count = 0
        total_count = len(days) * len(slots)
        for d in days:
            weekly[d] = {}
            d_sched = room_schedule.get(r.id, {}).get(d, {})
            for s in slots:
                sess_id = d_sched.get(s.index)
                if sess_id:
                    sess = sessions_by_id.get(sess_id)
                    weekly[d][str(s.index)] = {
                        'free': False,
                        'course': f"{sess.course_code} - {sess.course_name}" if sess else sess_id,
                        'section': sess.section_id if sess else ''
                    }
                else:
                    weekly[d][str(s.index)] = {'free': True}
                    free_count += 1

        is_free_selected = None
        occupied_by = None
        if day is not None and slot_index is not None:
            cell = weekly.get(day, {}).get(str(slot_index), {'free': True})
            is_free_selected = cell.get('free', True)
            if not is_free_selected:
                occupied_by = f"{cell.get('course', '')} ({cell.get('section', '')})"

        labs_info.append({
            'id': r.id,
            'name': r.name,
            'capacity': r.capacity,
            'category': r.category or 'General',
            'department_id': r.department_id or 'Shared',
            'is_shared': r.is_shared,
            'free_slots_count': free_count,
            'total_slots_count': total_count,
            'is_free_selected': is_free_selected,
            'occupied_by': occupied_by,
            'weekly': weekly
        })

    return {
        'days': days,
        'slots': slots_data,
        'labs': labs_info
    }
