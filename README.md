# Syncro Timetable (CampusGrid) — Multi-Department Timetable Scheduling System

A multi-department academic timetable scheduling and resource management platform powered by a **Constraint Satisfaction Problem (CSP) Backtracking Solver** with dynamic **Minimum Remaining Values (MRV)**, **forward checking**, and **cross-department shared-resource locking**.

Persisted in **SQLite** (`autoschedule.db`), supporting independent per-department working configurations, bulk Excel imports, role-based approval workflows, live conflict-checked editing, and automated QA tests.

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the application
python app.py

# 3. Open in your browser
http://127.0.0.1:5000
```

---

## Role-Based Access & Workflow

CampusGrid provides 5 distinct roles (with quick-login demo accounts):

| Role | Responsibilities |
|---|---|
| **Super Admin** | Manage departments, shared/department rooms, bulk room import (`rooms_import.xlsx`), and global demo/reset controls. |
| **Department Coordinator** | Configure department working hours & breaks, manage faculty/sections/batches/courses, import department Excel workbooks, run the CSP solver, validate schedules, and submit to HOD. |
| **HOD (Head of Department)** | Review department timetable submissions, inspect diff against published schedules, and approve/publish or reject with feedback notes. |
| **Faculty** | View personal teaching schedules, mark unavailable slots, and submit class swap requests. |
| **Student** | View section/batch timetables and query real-time / weekly free lab rooms. |

---

## Key Features

- **Per-Department Working Configurations**: Each department (`AI`, `CS`, `EC`, etc.) defines its own working days, start/end times, slot durations, lunch intervals, and extra breaks (e.g., 7 slots/day for `AI`/`CS`, 8 slots/day for `EC`).
- **Cross-Department Shared-Resource Locking**: When one department generates a timetable, shared rooms and shared faculty (`is_shared = True`) are automatically locked across departments without restricting non-shared department resources.
- **CSP Backtracking Solver (`scheduler.py`)**:
  - Multi-pass solver combining fast static ordering, dynamic MRV + forward checking, and multi-start soft-score optimization.
  - Contiguous multi-slot lab packing to prevent 1-hour orphan gaps.
  - Flexible `contact_hours` splitting for both theory (`L+T`) and practical (`P`) sessions.
  - Support for parallel **Elective** sync groups (`sync_group_id`) and **Diploma Bridge** cohorts.
- **Excel Import & Validation (`excel_import.py`)**:
  - Separate Super Admin room import (`rooms_import.xlsx`) and per-department academic data imports (`ai_department_import.xlsx`, `cs_department_import.xlsx`, `ece_department_import.xlsx`).
  - Cross-department Section, Batch, and Course ID collision guards prevent one department's import from overwriting another's data.
- **HOD Approval, Versioning & Live Editing**:
  - Draft → Pending Approval → Approved/Published lifecycle with snapshot versioning, rollback, and published-vs-draft diffs.
  - Interactive drag-and-drop timetable editor with live hard-constraint validation (`check_move_validity`, `execute_move`).
  - Export schedules to CSV and styled Excel workbooks.

---

## Hard & Soft Constraints

### Hard Constraints (Zero Violations Enforced)
1. **Section Conflict**: No section can attend two theory sessions simultaneously.
2. **Batch Conflict**: No lab batch can be double-booked; independent batches of the same section can run labs concurrently.
3. **Faculty Conflict & Availability**: No faculty double-booking (including shared faculty across departments) and respect for blocked availability slots.
4. **Room Conflict & Suitability**: No room double-booking, matching `THEORY_ROOM` / `LAB` type, capacity >= effective student strength, and `required_room_id` enforcement.
5. **Consecutive Multi-Slot Blocks**: Multi-hour labs and split theory blocks are placed in unbroken slot windows without crossing lunch or breaks.
6. **Parallel Electives**: Courses sharing a `sync_group_id` are synchronized across linked sections.

### Soft Constraints (Quality Score Optimization)
- Even distribution of subjects across working days
- Minimized student idle gaps between classes
- Balanced daily faculty workload (`max_daily_hours`, `max_consecutive_hours`)
- Even room utilization across available rooms

---

## Project Structure

```
syncro-timetable/
│
├── app.py                           # Flask app, RBAC, REST APIs, cross-dept locking & workflow
├── scheduler.py                     # Time-slot generator, CSP backtracking engine, validator & views
├── database.py                      # SQLite persistence layer & schema migrations (autoschedule.db)
├── models.py                        # Domain dataclasses (WorkingConfig, Room, Faculty, Section, Batch, Course)
├── excel_import.py                  # Excel parser & validator for rooms and department workbooks
├── demo_data.py                     # Built-in multi-department demo datasets
│
├── timetable_import_template.xlsx   # Blank template for department Excel imports
│
├── templates/
│   └── index.html                   # Single-page web UI
├── static/
│   ├── app.js                       # Frontend controller, forms, Excel import UI & timetable grids
│   └── style.css                    # UI styling & dark mode
├── requirements.txt                 # Python dependencies (flask, openpyxl, pytest, etc.)
└── README.md                        # Project documentation
```
