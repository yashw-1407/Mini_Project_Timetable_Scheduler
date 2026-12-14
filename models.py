from dataclasses import dataclass, asdict, field
from typing import List, Dict, Optional


class CourseType:
    THEORY = "THEORY"
    LAB = "LAB"


class RoomType:
    THEORY_ROOM = "THEORY_ROOM"
    LAB = "LAB"


class UserRole:
    ADMIN = "admin"
    HOD = "hod"
    COORDINATOR = "coordinator"
    FACULTY = "faculty"
    STUDENT = "student"


@dataclass
class Department:
    id: str
    name: str
    code: str

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class User:
    id: str
    username: str
    password_hash: str
    full_name: str
    role: str
    department_id: Optional[str] = None
    linked_entity_id: Optional[str] = None
    is_active: bool = True

    def to_dict(self, include_hash: bool = False):
        d = asdict(self)
        if not include_hash:
            d.pop("password_hash", None)
        return d

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class WorkingConfig:
    working_days: List[str]
    start_time: str
    end_time: str
    slot_duration_minutes: int
    breaks: List[Dict[str, str]]
    lunch_start: str
    lunch_end: str

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


@dataclass
class Room:
    id: str
    name: str
    room_type: str
    capacity: Optional[int] = None
    category: Optional[str] = None
    department_id: Optional[str] = None
    is_shared: bool = False
    assigned_departments: List[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Faculty:
    id: str
    name: str
    department_id: Optional[str] = None
    is_shared: bool = False
    max_daily_hours: int = 5
    max_consecutive_hours: int = 3
    unavailable_slots: List[str] = field(default_factory=list)
    preferred_slots: List[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Section:
    id: str
    name: str
    semester: int
    division: str
    strength: Optional[int] = None
    home_room_id: Optional[str] = None
    department_id: Optional[str] = None

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Batch:
    id: str
    name: str
    section_id: str
    strength: Optional[int] = None
    home_room_id: Optional[str] = None

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Course:
    id: str
    name: str
    code: str
    section_id: str
    l: float
    t: float
    p: float
    faculty_ids: List[str] = field(default_factory=list)
    assistant_faculty_ids: List[str] = field(default_factory=list)
    room_type: str = RoomType.THEORY_ROOM
    required_room_id: Optional[str] = None
    lab_batches: List[str] = field(default_factory=list)
    department_id: Optional[str] = None
    course_category: str = "REGULAR"  # 'REGULAR', 'DIPLOMA_BRIDGE', 'ELECTIVE'
    linked_section_ids: List[str] = field(default_factory=list)
    sync_group_id: Optional[str] = None
    student_count: Optional[int] = None
    contact_hours: int = 1

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class TimeSlot:
    index: int
    start_time: str
    end_time: str

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


@dataclass
class ScheduleSession:
    id: str
    course_id: str
    course_name: str
    course_code: str
    course_type: str
    section_id: str
    faculty_ids: List[str]
    room_type: str
    required_room_id: Optional[str]
    session_index: int
    duration_slots: int
    batch_id: Optional[str] = None
    department_id: Optional[str] = None
    course_category: str = "REGULAR"
    linked_section_ids: List[str] = field(default_factory=list)
    sync_group_id: Optional[str] = None
    student_count: Optional[int] = None
    contact_hours: int = 1

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Assignment:
    session_id: str
    day: str
    start_slot_index: int
    room_id: str

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


@dataclass
class TeacherRequest:
    id: str
    faculty_id: str
    request_type: str  # 'unavailability', 'preference', 'leave', 'room_preference'
    day: str
    slot_index: Optional[int] = None
    reason: str = ""
    status: str = "pending"  # 'pending', 'approved', 'rejected'
    coordinator_note: str = ""
    created_at: str = ""
    department_id: Optional[str] = None

    def to_dict(self):
        return asdict(self)
