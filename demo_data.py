"""
demo_data.py - Multi-department college demonstration datasets for CampusGrid.
"""

from models import (
    WorkingConfig, Room, Faculty, Section, Batch, Course, RoomType,
    Department, TeacherRequest
)


def get_demo_data(scenario: str = 'standard') -> dict:
    config = WorkingConfig(
        working_days=['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'],
        start_time='09:00',
        end_time='17:00',
        slot_duration_minutes=60,
        breaks=[],
        lunch_start='13:00',
        lunch_end='14:00'
    )

    departments = [
        Department(id='CS', name='Computer Science & Engineering', code='CSE'),
        Department(id='EC', name='Electronics & Communication', code='ECE'),
    ]

    if scenario == 'single_section':
        rooms = [
            Room(id='R101', name='Room 101', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
            Room(id='LAB1', name='Computer Lab 1', room_type=RoomType.LAB, capacity=35, category='Computing', department_id='CS', assigned_departments=['CS']),
        ]
        faculty = [
            Faculty(id='F1', name='Dr. Sharma', department_id='CS', max_daily_hours=5),
            Faculty(id='F2', name='Prof. Patel', department_id='CS', max_daily_hours=5),
            Faculty(id='F3', name='Dr. Gupta', department_id='CS', max_daily_hours=5),
            Faculty(id='F4', name='Prof. Singh', department_id='CS', max_daily_hours=5),
        ]
        sections = [Section(id='3A', name='CS-3A', semester=3, division='A', strength=60, department_id='CS')]
        batches = [
            Batch(id='A1', name='A1', section_id='3A', strength=30),
            Batch(id='A2', name='A2', section_id='3A', strength=30),
        ]
        courses = [
            Course(id='CS301_3A', name='Data Structures', code='CS301', section_id='3A', l=3, t=0, p=0, faculty_ids=['F1'], department_id='CS'),
            Course(id='CS302_3A', name='DBMS', code='CS302', section_id='3A', l=3, t=0, p=0, faculty_ids=['F2'], department_id='CS'),
            Course(id='CS303_3A', name='Operating Systems', code='CS303', section_id='3A', l=3, t=0, p=0, faculty_ids=['F3'], department_id='CS'),
            Course(id='CS304_3A', name='Maths III', code='CS304', section_id='3A', l=3, t=1, p=0, faculty_ids=['F4'], department_id='CS'),
            Course(id='CS305_3A', name='DS Lab', code='CS305', section_id='3A', l=0, t=0, p=2, faculty_ids=['F1'], room_type=RoomType.LAB, lab_batches=['A1', 'A2'], department_id='CS'),
            Course(id='CS306_3A', name='DBMS Lab', code='CS306', section_id='3A', l=0, t=0, p=2, faculty_ids=['F2'], room_type=RoomType.LAB, lab_batches=['A1', 'A2'], department_id='CS'),
        ]
        return {'config': config, 'departments': departments, 'rooms': rooms, 'faculty': faculty, 'sections': sections, 'batches': batches, 'courses': courses, 'teacher_requests': []}

    if scenario == 'infeasible':
        rooms = [
            Room(id='R101', name='Room 101', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
            Room(id='R102', name='Room 102', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
        ]
        faculty = [
            Faculty(id='F1', name='Dr. Sharma', department_id='CS', max_daily_hours=5),
            Faculty(id='F2', name='Prof. Patel', department_id='CS', max_daily_hours=5),
        ]
        sections = [Section(id='3A', name='CS-3A', semester=3, division='A', strength=60, department_id='CS')]
        batches = [Batch(id='A1', name='A1', section_id='3A', strength=30)]
        courses = [
            Course(id='CS301_3A', name='Data Structures', code='CS301', section_id='3A', l=3, t=0, p=0, faculty_ids=['F1'], department_id='CS'),
            Course(id='CS305_3A', name='DS Lab', code='CS305', section_id='3A', l=0, t=0, p=2, faculty_ids=['F1'], room_type=RoomType.LAB, lab_batches=['A1'], department_id='CS'),
        ]
        return {'config': config, 'departments': departments, 'rooms': rooms, 'faculty': faculty, 'sections': sections, 'batches': batches, 'courses': courses, 'teacher_requests': []}

    if scenario == 'college_big':
        # Large Multi-Department College Dataset:
        # AI Dept (4 divisions from user Excel) + CS Dept (5 divisions) + Shared Faculty & Shared Rooms
        big_config = WorkingConfig(
            working_days=['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'],
            start_time='09:00',
            end_time='17:00',
            slot_duration_minutes=60,
            breaks=[{'start_time': '10:00', 'end_time': '10:15'}, {'start_time': '15:30', 'end_time': '15:45'}],
            lunch_start='12:15',
            lunch_end='13:30'
        )
        big_depts = [
            Department(id='AI', name='Artificial Intelligence & Data Science', code='AI'),
            Department(id='CS', name='Computer Science & Engineering', code='CS'),
            Department(id='EC', name='Electronics & Communication', code='EC'),
        ]
        big_rooms = [
            # AI Rooms (from user Excel)
            Room(id='R001', name='LHC201', room_type=RoomType.LAB, capacity=35, department_id='AI', assigned_departments=['AI']),
            Room(id='R002', name='LAB6', room_type=RoomType.LAB, capacity=35, department_id='AI', assigned_departments=['AI']),
            Room(id='R003', name='LHC306', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='AI', assigned_departments=['AI']),
            Room(id='R004', name='LHC307', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='AI', assigned_departments=['AI']),
            Room(id='R005', name='LHC301', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='AI', assigned_departments=['AI']),
            Room(id='R006', name='LHC202', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='AI', assigned_departments=['AI']),
            Room(id='R007', name='CLH310', room_type=RoomType.LAB, capacity=70, department_id='AI', assigned_departments=['AI']),
            Room(id='R008', name='CLH309', room_type=RoomType.LAB, capacity=35, department_id='AI', assigned_departments=['AI']),
            # CS Rooms (5 divisions)
            Room(id='CR101', name='CS-101', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
            Room(id='CR102', name='CS-102', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
            Room(id='CR103', name='CS-103', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
            Room(id='CR104', name='CS-104', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
            Room(id='CR105', name='CS-105', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
            Room(id='CLAB1', name='CS Lab 1', room_type=RoomType.LAB, capacity=35, department_id='CS', assigned_departments=['CS']),
            Room(id='CLAB2', name='CS Lab 2', room_type=RoomType.LAB, capacity=35, department_id='CS', assigned_departments=['CS']),
            Room(id='CLAB3', name='CS Lab 3', room_type=RoomType.LAB, capacity=35, department_id='CS', assigned_departments=['CS']),
            Room(id='CLAB4', name='CS Lab 4', room_type=RoomType.LAB, capacity=35, department_id='CS', assigned_departments=['CS']),
            Room(id='CLH1', name='CS Project Hall', room_type=RoomType.LAB, capacity=70, department_id='CS', assigned_departments=['CS']),
            # EC Rooms (2 divisions)
            Room(id='ER201', name='EC-201', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='EC', assigned_departments=['EC']),
            Room(id='ER202', name='EC-202', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='EC', assigned_departments=['EC']),
            Room(id='ELAB1', name='EC VLSI Lab', room_type=RoomType.LAB, capacity=35, department_id='EC', assigned_departments=['EC']),
            Room(id='ELAB2', name='EC Embedded Lab', room_type=RoomType.LAB, capacity=35, department_id='EC', assigned_departments=['EC']),
            # Shared Rooms across AI, CS & EC
            Room(id='SH_AUDI', name='Central Seminar Hall (Shared)', room_type=RoomType.THEORY_ROOM, capacity=120, department_id='AI', is_shared=True, assigned_departments=['AI', 'CS', 'EC']),
            Room(id='SH_SEM2', name='Central Lecture Hall 2 (Shared)', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', is_shared=True, assigned_departments=['AI', 'CS', 'EC']),
            Room(id='SH_LAB', name='Central GPU Lab (Shared)', room_type=RoomType.LAB, capacity=70, department_id='AI', is_shared=True, assigned_departments=['AI', 'CS', 'EC']),
        ]
        big_faculty = [
            # AI Faculty (F001..F020 from Excel; F001 & F020 shared with CS)
            Faculty(id='F001', name='Nagaratna K (Shared)', department_id='AI', is_shared=True, max_daily_hours=5),
            Faculty(id='F002', name='Veena H', department_id='AI', max_daily_hours=5),
            Faculty(id='F003', name='Jyoti Patil', department_id='AI', max_daily_hours=5),
            Faculty(id='F004', name='Maheshgouda Patil', department_id='AI', max_daily_hours=5),
            Faculty(id='F005', name='Arundati A', department_id='AI', max_daily_hours=5),
            Faculty(id='F006', name='Megha Javoor', department_id='AI', max_daily_hours=5),
            Faculty(id='F007', name='Amit K', department_id='AI', max_daily_hours=5),
            Faculty(id='F008', name='Soumya Patil', department_id='AI', max_daily_hours=5),
            Faculty(id='F009', name='Mallikarjun Akki', department_id='AI', max_daily_hours=5),
            Faculty(id='F010', name='Pavan G', department_id='AI', max_daily_hours=5),
            Faculty(id='F011', name='Pavan', department_id='AI', max_daily_hours=5),
            Faculty(id='F012', name='Aishwarya N', department_id='AI', max_daily_hours=5),
            Faculty(id='F013', name='Sadaf S', department_id='AI', max_daily_hours=5),
            Faculty(id='F014', name='Shrushti N', department_id='AI', max_daily_hours=5),
            Faculty(id='F015', name='Sneha V', department_id='AI', max_daily_hours=5),
            Faculty(id='F016', name='Dheeraj K', department_id='AI', max_daily_hours=5),
            Faculty(id='F017', name='Shrishti G', department_id='AI', max_daily_hours=5),
            Faculty(id='F018', name='Pooja S', department_id='AI', max_daily_hours=5),
            Faculty(id='F019', name='Umadevi', department_id='AI', max_daily_hours=5),
            Faculty(id='F020', name='Narayan D G (Shared)', department_id='AI', is_shared=True, max_daily_hours=5),
            # CS Faculty (CF01..CF22)
            Faculty(id='CF01', name='Dr. Ramesh Kulkarni', department_id='CS', max_daily_hours=5),
            Faculty(id='CF02', name='Prof. Anitha Deshmukh', department_id='CS', max_daily_hours=5),
            Faculty(id='CF03', name='Dr. Suresh Hegde', department_id='CS', max_daily_hours=5),
            Faculty(id='CF04', name='Prof. Kavita Joshi', department_id='CS', max_daily_hours=5),
            Faculty(id='CF05', name='Dr. Prakash Bhat', department_id='CS', max_daily_hours=5),
            Faculty(id='CF06', name='Prof. Divya Nair', department_id='CS', max_daily_hours=5),
            Faculty(id='CF07', name='Prof. Vinayak Shenoy', department_id='CS', max_daily_hours=5),
            Faculty(id='CF08', name='Dr. Meenakshi Rao', department_id='CS', max_daily_hours=5),
            Faculty(id='CF09', name='Prof. Harish Kamath', department_id='CS', max_daily_hours=5),
            Faculty(id='CF10', name='Prof. Shweta Shetty', department_id='CS', max_daily_hours=5),
            Faculty(id='CF11', name='Prof. Karthik Hegde', department_id='CS', max_daily_hours=5),
            Faculty(id='CF12', name='Prof. Nandini Pai', department_id='CS', max_daily_hours=5),
            Faculty(id='CF13', name='Dr. Vivek Prabhu', department_id='CS', max_daily_hours=5),
            Faculty(id='CF14', name='Prof. Deepa Alva', department_id='CS', max_daily_hours=5),
            Faculty(id='CF15', name='Prof. Rohit Kini', department_id='CS', max_daily_hours=5),
            Faculty(id='CF16', name='Dr. Sanjay Nayak', department_id='CS', max_daily_hours=5),
            Faculty(id='CF17', name='Prof. Snehalata Rao', department_id='CS', max_daily_hours=5),
            Faculty(id='CF18', name='Prof. Arvind Menon', department_id='CS', max_daily_hours=5),
            Faculty(id='CF19', name='Prof. Priya Hegde', department_id='CS', max_daily_hours=5),
            Faculty(id='CF20', name='Prof. Nikhil Shetty', department_id='CS', max_daily_hours=5),
            Faculty(id='CF21', name='Prof. Pooja Kamat', department_id='CS', max_daily_hours=5),
            Faculty(id='CF22', name='Prof. Aditya Verma', department_id='CS', max_daily_hours=5),
            # EC Faculty (EF01..EF06; EF01 shared across EC & CS/AI)
            Faculty(id='EF01', name='Dr. Anand Rao (Shared)', department_id='EC', is_shared=True, max_daily_hours=5),
            Faculty(id='EF02', name='Prof. Kavya Menon', department_id='EC', max_daily_hours=5),
            Faculty(id='EF03', name='Dr. Vikram Joshi', department_id='EC', max_daily_hours=5),
            Faculty(id='EF04', name='Prof. Sneha Hegde', department_id='EC', max_daily_hours=5),
            Faculty(id='EF05', name='Prof. Karthik Nair', department_id='EC', max_daily_hours=5),
            Faculty(id='EF06', name='Dr. Meera Shenoy', department_id='EC', max_daily_hours=5),
        ]
        big_sections = [
            # AI (4 divisions)
            Section(id='S3A', name='AI-3A', semester=3, division='A', strength=70, home_room_id='R005', department_id='AI'),
            Section(id='S3B', name='AI-3B', semester=3, division='B', strength=68, home_room_id='R006', department_id='AI'),
            Section(id='S5A', name='AI-5A', semester=5, division='A', strength=70, home_room_id='R003', department_id='AI'),
            Section(id='S5B', name='AI-5B', semester=5, division='B', strength=65, home_room_id='R004', department_id='AI'),
            # CS (5 divisions)
            Section(id='CS3A', name='CS-3A', semester=3, division='A', strength=70, home_room_id='CR101', department_id='CS'),
            Section(id='CS3B', name='CS-3B', semester=3, division='B', strength=68, home_room_id='CR102', department_id='CS'),
            Section(id='CS3C', name='CS-3C', semester=3, division='C', strength=66, home_room_id='CR103', department_id='CS'),
            Section(id='CS5A', name='CS-5A', semester=5, division='A', strength=70, home_room_id='CR104', department_id='CS'),
            Section(id='CS5B', name='CS-5B', semester=5, division='B', strength=68, home_room_id='CR105', department_id='CS'),
            # EC (2 divisions)
            Section(id='EC3A', name='EC-3A', semester=3, division='A', strength=64, home_room_id='ER201', department_id='EC'),
            Section(id='EC5A', name='EC-5A', semester=5, division='A', strength=64, home_room_id='ER202', department_id='EC'),
        ]
        big_batches = [
            Batch(id='B3A1', name='A1', section_id='S3A', strength=35),
            Batch(id='B3A2', name='A2', section_id='S3A', strength=35),
            Batch(id='B3B1', name='B1', section_id='S3B', strength=35),
            Batch(id='B3B2', name='B2', section_id='S3B', strength=33),
            Batch(id='B5A1', name='A1', section_id='S5A', strength=35),
            Batch(id='B5A2', name='A2', section_id='S5A', strength=35),
            Batch(id='B5B1', name='B1', section_id='S5B', strength=35),
            Batch(id='B5B2', name='B2', section_id='S5B', strength=30),
            Batch(id='BC3A1', name='A1', section_id='CS3A', strength=35),
            Batch(id='BC3A2', name='A2', section_id='CS3A', strength=35),
            Batch(id='BC3B1', name='B1', section_id='CS3B', strength=34),
            Batch(id='BC3B2', name='B2', section_id='CS3B', strength=34),
            Batch(id='BC3C1', name='C1', section_id='CS3C', strength=33),
            Batch(id='BC3C2', name='C2', section_id='CS3C', strength=33),
            Batch(id='BC5A1', name='A1', section_id='CS5A', strength=35),
            Batch(id='BC5A2', name='A2', section_id='CS5A', strength=35),
            Batch(id='BC5B1', name='B1', section_id='CS5B', strength=34),
            Batch(id='BC5B2', name='B2', section_id='CS5B', strength=34),
            Batch(id='BE3A1', name='E1', section_id='EC3A', strength=32),
            Batch(id='BE3A2', name='E2', section_id='EC3A', strength=32),
            Batch(id='BE5A1', name='E1', section_id='EC5A', strength=32),
            Batch(id='BE5A2', name='E2', section_id='EC5A', strength=32),
        ]
        big_courses = [
            # AI 3A
            Course(id='C3A01', name='Discrete Mathematical Structures', code='26EMAB229', section_id='S3A', l=3, t=0, p=0, faculty_ids=['F001'], department_id='AI'),
            Course(id='C3A02', name='Database Management System', code='26ECAC201', section_id='S3A', l=3, t=0, p=0, faculty_ids=['F003'], department_id='AI'),
            Course(id='C3A03', name='Design and Analysis of Algorithms', code='26ECAC202', section_id='S3A', l=3, t=0, p=0, faculty_ids=['F004'], department_id='AI'),
            Course(id='C3A04', name='Operating System Principles', code='26ECAC203', section_id='S3A', l=3, t=0, p=2, faculty_ids=['F005'], lab_batches=['B3A1', 'B3A2'], department_id='AI'),
            Course(id='C3A05', name='Software Engineering', code='26ECAC204', section_id='S3A', l=3, t=0, p=0, faculty_ids=['F007'], department_id='AI'),
            Course(id='C3A06', name='Algorithms Lab', code='26ECAP201', section_id='S3A', l=0, t=0, p=3, faculty_ids=['F004'], assistant_faculty_ids=['F010'], room_type=RoomType.LAB, lab_batches=['B3A1', 'B3A2'], department_id='AI'),
            Course(id='C3A07', name='Database Applications Lab', code='26ECAP202', section_id='S3A', l=0, t=0, p=3, faculty_ids=['F003'], assistant_faculty_ids=['F012'], room_type=RoomType.LAB, lab_batches=['B3A1', 'B3A2'], department_id='AI'),
            Course(id='C3A08', name='Web Technologies Lab', code='26ECAP203', section_id='S3A', l=0, t=0, p=3, faculty_ids=['F013'], assistant_faculty_ids=['F012'], room_type=RoomType.LAB, required_room_id='R008', lab_batches=['B3A1', 'B3A2'], department_id='AI'),
            # AI 3B
            Course(id='C3B01', name='Discrete Mathematical Structures', code='26EMAB229', section_id='S3B', l=3, t=0, p=0, faculty_ids=['F001'], department_id='AI'),
            Course(id='C3B02', name='Database Management System', code='26ECAC201', section_id='S3B', l=3, t=0, p=0, faculty_ids=['F003'], department_id='AI'),
            Course(id='C3B03', name='Design and Analysis of Algorithms', code='26ECAC202', section_id='S3B', l=3, t=0, p=0, faculty_ids=['F010'], department_id='AI'),
            Course(id='C3B04', name='Operating System Principles', code='26ECAC203', section_id='S3B', l=3, t=0, p=2, faculty_ids=['F011'], lab_batches=['B3B1', 'B3B2'], department_id='AI'),
            Course(id='C3B05', name='Software Engineering', code='26ECAC204', section_id='S3B', l=3, t=0, p=0, faculty_ids=['F007'], department_id='AI'),
            Course(id='C3B06', name='Algorithms Lab', code='26ECAP201', section_id='S3B', l=0, t=0, p=3, faculty_ids=['F010'], assistant_faculty_ids=['F004'], room_type=RoomType.LAB, lab_batches=['B3B1', 'B3B2'], department_id='AI'),
            Course(id='C3B07', name='Database Applications Lab', code='26ECAP202', section_id='S3B', l=0, t=0, p=3, faculty_ids=['F003'], assistant_faculty_ids=['F012'], room_type=RoomType.LAB, lab_batches=['B3B1', 'B3B2'], department_id='AI'),
            Course(id='C3B08', name='Web Technologies Lab', code='26ECAP203', section_id='S3B', l=0, t=0, p=3, faculty_ids=['F009'], assistant_faculty_ids=['F014'], room_type=RoomType.LAB, lab_batches=['B3B1', 'B3B2'], department_id='AI'),
            # AI 5A
            Course(id='C5A01', name='Deep Learning', code='26ECAC302', section_id='S5A', l=4, t=0, p=0, faculty_ids=['F015'], department_id='AI'),
            Course(id='C5A02', name='Cloud Computing', code='26ECAC301', section_id='S5A', l=3, t=0, p=2, faculty_ids=['F016'], lab_batches=['B5A1', 'B5A2'], department_id='AI'),
            Course(id='C5A03', name='Parallel and GPU Computing', code='26ECAC304', section_id='S5A', l=3, t=0, p=2, faculty_ids=['F017'], lab_batches=['B5A1', 'B5A2'], department_id='AI'),
            Course(id='C5A04', name='Cryptography and Network Security', code='26ECAC305', section_id='S5A', l=3, t=0, p=2, faculty_ids=['F018'], lab_batches=['B5A1', 'B5A2'], department_id='AI'),
            Course(id='C5A05', name='Deep Learning Lab', code='26ECAP301', section_id='S5A', l=0, t=0, p=3, faculty_ids=['F015'], assistant_faculty_ids=['F002'], room_type=RoomType.LAB, lab_batches=['B5A1', 'B5A2'], department_id='AI'),
            Course(id='C5A06', name='Mini Project', code='22ECAW301', section_id='S5A', l=0, t=0, p=3, faculty_ids=['F018'], assistant_faculty_ids=['F015', 'F019', 'F001'], room_type=RoomType.LAB, required_room_id='R007', department_id='AI'),
            Course(id='C5A08', name='AI-Assisted Software Development', code='26ECSE346', section_id='S5A', l=1, t=0, p=3, faculty_ids=['F020'], assistant_faculty_ids=['F007', 'F008'], room_type=RoomType.LAB, required_room_id='R007', department_id='AI'),
            # AI 5B
            Course(id='C5B01', name='Deep Learning', code='26ECAC302', section_id='S5B', l=4, t=0, p=0, faculty_ids=['F019'], department_id='AI'),
            Course(id='C5B02', name='Cloud Computing', code='26ECAC301', section_id='S5B', l=3, t=0, p=2, faculty_ids=['F016'], lab_batches=['B5B1', 'B5B2'], department_id='AI'),
            Course(id='C5B03', name='Parallel and GPU Computing', code='26ECAC304', section_id='S5B', l=3, t=0, p=2, faculty_ids=['F017'], lab_batches=['B5B1', 'B5B2'], department_id='AI'),
            Course(id='C5B04', name='Cryptography and Network Security', code='26ECAC305', section_id='S5B', l=3, t=0, p=2, faculty_ids=['F018'], lab_batches=['B5B1', 'B5B2'], department_id='AI'),
            Course(id='C5B05', name='Deep Learning Lab', code='26ECAP301', section_id='S5B', l=0, t=0, p=3, faculty_ids=['F019'], assistant_faculty_ids=['F002'], room_type=RoomType.LAB, lab_batches=['B5B1', 'B5B2'], department_id='AI'),
            Course(id='C5B06', name='Mini Project', code='22ECAW301', section_id='S5B', l=0, t=0, p=3, faculty_ids=['F019'], assistant_faculty_ids=['F015', 'F018', 'F001'], room_type=RoomType.LAB, required_room_id='R007', department_id='AI'),
            Course(id='C5B08', name='AI-Assisted Software Development', code='26ECSE346', section_id='S5B', l=1, t=0, p=3, faculty_ids=['F008'], assistant_faculty_ids=['F007', 'F009'], room_type=RoomType.LAB, required_room_id='R007', department_id='AI'),

            # CS 3A
            Course(id='CS3A01', name='Discrete Mathematical Structures', code='26EMAB229', section_id='CS3A', l=3, t=0, p=0, faculty_ids=['CF01'], department_id='CS'),
            Course(id='CS3A02', name='Database Management System', code='26ECSC201', section_id='CS3A', l=3, t=0, p=0, faculty_ids=['CF02'], department_id='CS'),
            Course(id='CS3A03', name='Design and Analysis of Algorithms', code='26ECSC202', section_id='CS3A', l=3, t=0, p=0, faculty_ids=['CF03'], department_id='CS'),
            Course(id='CS3A04', name='Operating System Principles', code='26ECSC203', section_id='CS3A', l=3, t=0, p=2, faculty_ids=['CF04'], lab_batches=['BC3A1', 'BC3A2'], department_id='CS'),
            Course(id='CS3A05', name='Software Engineering', code='26ECSC204', section_id='CS3A', l=3, t=0, p=0, faculty_ids=['CF05'], department_id='CS'),
            Course(id='CS3A06', name='Algorithms Lab', code='26ECSP201', section_id='CS3A', l=0, t=0, p=3, faculty_ids=['CF03'], assistant_faculty_ids=['CF11'], room_type=RoomType.LAB, lab_batches=['BC3A1', 'BC3A2'], department_id='CS'),
            Course(id='CS3A07', name='Database Applications Lab', code='26ECSP202', section_id='CS3A', l=0, t=0, p=3, faculty_ids=['CF02'], assistant_faculty_ids=['CF12'], room_type=RoomType.LAB, lab_batches=['BC3A1', 'BC3A2'], department_id='CS'),
            Course(id='CS3A08', name='Web Technologies Lab', code='26ECSP203', section_id='CS3A', l=0, t=0, p=3, faculty_ids=['CF06'], assistant_faculty_ids=['CF12'], room_type=RoomType.LAB, lab_batches=['BC3A1', 'BC3A2'], department_id='CS'),
            # CS 3B
            Course(id='CS3B01', name='Discrete Mathematical Structures', code='26EMAB229', section_id='CS3B', l=3, t=0, p=0, faculty_ids=['CF07'], department_id='CS'),
            Course(id='CS3B02', name='Database Management System', code='26ECSC201', section_id='CS3B', l=3, t=0, p=0, faculty_ids=['CF08'], department_id='CS'),
            Course(id='CS3B03', name='Design and Analysis of Algorithms', code='26ECSC202', section_id='CS3B', l=3, t=0, p=0, faculty_ids=['CF09'], department_id='CS'),
            Course(id='CS3B04', name='Operating System Principles', code='26ECSC203', section_id='CS3B', l=3, t=0, p=2, faculty_ids=['CF10'], lab_batches=['BC3B1', 'BC3B2'], department_id='CS'),
            Course(id='CS3B05', name='Software Engineering', code='26ECSC204', section_id='CS3B', l=3, t=0, p=0, faculty_ids=['CF05'], department_id='CS'),
            Course(id='CS3B06', name='Algorithms Lab', code='26ECSP201', section_id='CS3B', l=0, t=0, p=3, faculty_ids=['CF09'], assistant_faculty_ids=['CF11'], room_type=RoomType.LAB, lab_batches=['BC3B1', 'BC3B2'], department_id='CS'),
            Course(id='CS3B07', name='Database Applications Lab', code='26ECSP202', section_id='CS3B', l=0, t=0, p=3, faculty_ids=['CF08'], assistant_faculty_ids=['CF13'], room_type=RoomType.LAB, lab_batches=['BC3B1', 'BC3B2'], department_id='CS'),
            Course(id='CS3B08', name='Web Technologies Lab', code='26ECSP203', section_id='CS3B', l=0, t=0, p=3, faculty_ids=['CF14'], assistant_faculty_ids=['CF20'], room_type=RoomType.LAB, lab_batches=['BC3B1', 'BC3B2'], department_id='CS'),
            # CS 3C (shares F001 Nagaratna K from AI!)
            Course(id='CS3C01', name='Discrete Mathematical Structures', code='26EMAB229', section_id='CS3C', l=3, t=0, p=0, faculty_ids=['F001'], department_id='CS'),
            Course(id='CS3C02', name='Database Management System', code='26ECSC201', section_id='CS3C', l=3, t=0, p=0, faculty_ids=['CF15'], department_id='CS'),
            Course(id='CS3C03', name='Design and Analysis of Algorithms', code='26ECSC202', section_id='CS3C', l=3, t=0, p=0, faculty_ids=['CF16'], department_id='CS'),
            Course(id='CS3C04', name='Operating System Principles', code='26ECSC203', section_id='CS3C', l=3, t=0, p=2, faculty_ids=['CF17'], lab_batches=['BC3C1', 'BC3C2'], department_id='CS'),
            Course(id='CS3C05', name='Software Engineering', code='26ECSC204', section_id='CS3C', l=3, t=0, p=0, faculty_ids=['CF18'], department_id='CS'),
            Course(id='CS3C06', name='Algorithms Lab', code='26ECSP201', section_id='CS3C', l=0, t=0, p=3, faculty_ids=['CF16'], assistant_faculty_ids=['CF14'], room_type=RoomType.LAB, lab_batches=['BC3C1', 'BC3C2'], department_id='CS'),
            Course(id='CS3C07', name='Database Applications Lab', code='26ECSP202', section_id='CS3C', l=0, t=0, p=3, faculty_ids=['CF15'], assistant_faculty_ids=['CF19'], room_type=RoomType.LAB, lab_batches=['BC3C1', 'BC3C2'], department_id='CS'),
            Course(id='CS3C08', name='Web Technologies Lab', code='26ECSP203', section_id='CS3C', l=0, t=0, p=3, faculty_ids=['CF20'], assistant_faculty_ids=['CF11'], room_type=RoomType.LAB, lab_batches=['BC3C1', 'BC3C2'], department_id='CS'),
            # CS 5A (shares F020 Narayan D G & SH_LAB with AI!)
            Course(id='CS5A01', name='Machine Learning', code='26ECSC302', section_id='CS5A', l=4, t=0, p=0, faculty_ids=['CF21'], department_id='CS'),
            Course(id='CS5A02', name='Cloud Computing', code='26ECSC301', section_id='CS5A', l=3, t=0, p=2, faculty_ids=['CF22'], lab_batches=['BC5A1', 'BC5A2'], department_id='CS'),
            Course(id='CS5A03', name='Compiler Design', code='26ECSC304', section_id='CS5A', l=3, t=0, p=2, faculty_ids=['CF01'], lab_batches=['BC5A1', 'BC5A2'], department_id='CS'),
            Course(id='CS5A04', name='Cryptography and Network Security', code='26ECSC305', section_id='CS5A', l=3, t=0, p=2, faculty_ids=['CF04'], lab_batches=['BC5A1', 'BC5A2'], department_id='CS'),
            Course(id='CS5A05', name='Machine Learning Lab', code='26ECSP301', section_id='CS5A', l=0, t=0, p=3, faculty_ids=['CF21'], assistant_faculty_ids=['CF06'], room_type=RoomType.LAB, lab_batches=['BC5A1', 'BC5A2'], department_id='CS'),
            Course(id='CS5A06', name='Mini Project', code='22ECSW301', section_id='CS5A', l=0, t=0, p=3, faculty_ids=['CF22'], assistant_faculty_ids=['CF21', 'CF18'], room_type=RoomType.LAB, required_room_id='CLH1', department_id='CS'),
            Course(id='CS5A08', name='AI-Assisted Software Development', code='26ECSE346', section_id='CS5A', l=1, t=0, p=3, faculty_ids=['F020'], assistant_faculty_ids=['CF07', 'CF08'], room_type=RoomType.LAB, required_room_id='SH_LAB', department_id='CS'),
            # CS 5B (uses SH_AUDI shared seminar hall!)
            Course(id='CS5B01', name='Machine Learning', code='26ECSC302', section_id='CS5B', l=4, t=0, p=0, faculty_ids=['CF10'], required_room_id='SH_AUDI', department_id='CS'),
            Course(id='CS5B02', name='Cloud Computing', code='26ECSC301', section_id='CS5B', l=3, t=0, p=2, faculty_ids=['CF16'], lab_batches=['BC5B1', 'BC5B2'], department_id='CS'),
            Course(id='CS5B03', name='Compiler Design', code='26ECSC304', section_id='CS5B', l=3, t=0, p=2, faculty_ids=['CF18'], lab_batches=['BC5B1', 'BC5B2'], department_id='CS'),
            Course(id='CS5B04', name='Cryptography and Network Security', code='26ECSC305', section_id='CS5B', l=3, t=0, p=2, faculty_ids=['CF17'], lab_batches=['BC5B1', 'BC5B2'], department_id='CS'),
            Course(id='CS5B05', name='Machine Learning Lab', code='26ECSP301', section_id='CS5B', l=0, t=0, p=3, faculty_ids=['CF10'], assistant_faculty_ids=['CF06'], room_type=RoomType.LAB, lab_batches=['BC5B1', 'BC5B2'], department_id='CS'),
            Course(id='CS5B06', name='Mini Project', code='22ECSW301', section_id='CS5B', l=0, t=0, p=3, faculty_ids=['CF16'], assistant_faculty_ids=['CF18', 'CF17'], room_type=RoomType.LAB, required_room_id='CLH1', department_id='CS'),
            Course(id='CS5B08', name='AI-Assisted Software Development', code='26ECSE346', section_id='CS5B', l=1, t=0, p=3, faculty_ids=['CF20'], assistant_faculty_ids=['CF18', 'CF19'], room_type=RoomType.LAB, required_room_id='CLH1', department_id='CS'),

            # AI Diploma Bridge & Parallel Electives
            Course(id='DIP_AI_3', name='Bridge Linear Algebra', code='DIP302', section_id='S3B', l=2, t=0, p=0, faculty_ids=['F002'], department_id='AI', course_category='DIPLOMA_BRIDGE', linked_section_ids=['S3B'], student_count=32),
            Course(id='EL_AI_RL', name='Reinforcement Learning', code='AIPE501', section_id='S5A', l=2, t=0, p=0, faculty_ids=['F011'], department_id='AI', course_category='ELECTIVE', linked_section_ids=['S5A', 'S5B'], sync_group_id='AI5_PE1', student_count=50),
            Course(id='EL_AI_CV', name='Computer Vision', code='AIPE502', section_id='S5A', l=2, t=0, p=0, faculty_ids=['F014'], department_id='AI', course_category='ELECTIVE', linked_section_ids=['S5A', 'S5B'], sync_group_id='AI5_PE1', student_count=45),
            Course(id='EL_AI_GEN', name='Generative AI', code='AIPE503', section_id='S5A', l=2, t=0, p=0, faculty_ids=['F006'], department_id='AI', course_category='ELECTIVE', linked_section_ids=['S5A', 'S5B'], sync_group_id='AI5_PE1', student_count=40),

            # CS Diploma Bridge (across CS3B half-diploma & CS3C full-diploma) & Parallel Electives
            Course(id='DIP_CS_3', name='Bridge Mathematics', code='DIP301', section_id='CS3B', l=2, t=0, p=0, faculty_ids=['EF01'], department_id='CS', course_category='DIPLOMA_BRIDGE', linked_section_ids=['CS3B', 'CS3C'], student_count=45),
            Course(id='EL_CS_NLP', name='Natural Language Processing', code='CSPE501', section_id='CS5A', l=2, t=0, p=0, faculty_ids=['CF13'], department_id='CS', course_category='ELECTIVE', linked_section_ids=['CS5A', 'CS5B'], sync_group_id='CS5_PE1', student_count=55),
            Course(id='EL_CS_BC', name='Blockchain Technology', code='CSPE502', section_id='CS5A', l=2, t=0, p=0, faculty_ids=['CF14'], department_id='CS', course_category='ELECTIVE', linked_section_ids=['CS5A', 'CS5B'], sync_group_id='CS5_PE1', student_count=45),
            Course(id='EL_CS_CF', name='Cyber Forensics', code='CSPE503', section_id='CS5A', l=2, t=0, p=0, faculty_ids=['CF15'], department_id='CS', course_category='ELECTIVE', linked_section_ids=['CS5A', 'CS5B'], sync_group_id='CS5_PE1', student_count=40),

            # EC Department (2 divisions + shared EF01, SH_AUDI, SH_LAB)
            Course(id='EC3A01', name='Engineering Mathematics III', code='26EMAB231', section_id='EC3A', l=3, t=0, p=0, faculty_ids=['EF01'], department_id='EC'),
            Course(id='EC3A02', name='Digital System Design', code='26EECC201', section_id='EC3A', l=3, t=0, p=0, faculty_ids=['EF02'], department_id='EC'),
            Course(id='EC3A03', name='Signals & Systems', code='26EECC202', section_id='EC3A', l=3, t=0, p=0, faculty_ids=['EF03'], department_id='EC'),
            Course(id='EC3A04', name='Network Analysis', code='26EECC203', section_id='EC3A', l=3, t=0, p=0, faculty_ids=['EF04'], department_id='EC'),
            Course(id='EC3A05', name='Digital Electronics Lab', code='26EECP201', section_id='EC3A', l=0, t=0, p=3, faculty_ids=['EF02'], assistant_faculty_ids=['EF05'], room_type=RoomType.LAB, lab_batches=['BE3A1', 'BE3A2'], department_id='EC'),
            Course(id='EC3A06', name='Signals & Simulation Lab', code='26EECP202', section_id='EC3A', l=0, t=0, p=2, faculty_ids=['EF03'], assistant_faculty_ids=['EF04'], room_type=RoomType.LAB, lab_batches=['BE3A1', 'BE3A2'], department_id='EC'),
            Course(id='EC5A01', name='VLSI Design', code='26EECC301', section_id='EC5A', l=4, t=0, p=0, faculty_ids=['EF06'], department_id='EC'),
            Course(id='EC5A02', name='Embedded Systems', code='26EECC302', section_id='EC5A', l=3, t=0, p=2, faculty_ids=['EF05'], lab_batches=['BE5A1', 'BE5A2'], department_id='EC'),
            Course(id='EC5A03', name='Communication Networks', code='26EECC303', section_id='EC5A', l=3, t=0, p=0, faculty_ids=['EF04'], required_room_id='SH_AUDI', department_id='EC'),
            Course(id='EC5A04', name='VLSI & IoT Lab', code='26EECP301', section_id='EC5A', l=0, t=0, p=3, faculty_ids=['EF06'], assistant_faculty_ids=['EF05'], room_type=RoomType.LAB, required_room_id='SH_LAB', lab_batches=['BE5A1', 'BE5A2'], department_id='EC'),
        ]
        return {
            'config': big_config,
            'departments': big_depts,
            'rooms': big_rooms,
            'faculty': big_faculty,
            'sections': big_sections,
            'batches': big_batches,
            'courses': big_courses,
            'teacher_requests': [],
        }

    # Standard Multi-Department College Dataset (CSE + ECE with Shared Rooms & Shared Faculty)
    rooms = [
        Room(id='R101', name='Room 101 (CSE)', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
        Room(id='R102', name='Room 102 (CSE)', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='CS', assigned_departments=['CS']),
        Room(id='R201', name='Room 201 (ECE)', room_type=RoomType.THEORY_ROOM, capacity=70, department_id='EC', assigned_departments=['EC']),
        Room(id='AUDI', name='Seminar Hall (Shared)', room_type=RoomType.THEORY_ROOM, capacity=90, department_id='CS', is_shared=True, assigned_departments=['CS', 'EC']),
        Room(id='LAB1', name='Computing Lab 1 (CSE)', room_type=RoomType.LAB, capacity=35, category='Computing', department_id='CS', assigned_departments=['CS']),
        Room(id='LAB2', name='AI & Systems Lab (CSE)', room_type=RoomType.LAB, capacity=35, category='Systems', department_id='CS', assigned_departments=['CS']),
        Room(id='LAB3', name='Embedded & IoT Lab (Shared)', room_type=RoomType.LAB, capacity=35, category='Hardware', department_id='EC', is_shared=True, assigned_departments=['CS', 'EC']),
    ]

    faculty = [
        Faculty(id='F1', name='Dr. Sharma', department_id='CS', max_daily_hours=5, preferred_slots=['Monday|0', 'Tuesday|0']),
        Faculty(id='F2', name='Prof. Patel', department_id='CS', max_daily_hours=5),
        Faculty(id='F3', name='Dr. Gupta', department_id='CS', max_daily_hours=5),
        Faculty(id='F4', name='Prof. Singh (Shared Maths)', department_id='CS', is_shared=True, max_daily_hours=5),
        Faculty(id='F5', name='Dr. Verma', department_id='CS', max_daily_hours=5),
        Faculty(id='F6', name='Prof. Rao', department_id='EC', max_daily_hours=5),
        Faculty(id='F7', name='Dr. Joshi', department_id='EC', max_daily_hours=5),
        Faculty(id='F8', name='Prof. Kumar', department_id='EC', max_daily_hours=5),
    ]

    sections = [
        Section(id='3A', name='CS-3A', semester=3, division='A', strength=60, department_id='CS'),
        Section(id='5A', name='CS-5A', semester=5, division='A', strength=60, department_id='CS'),
        Section(id='EC3A', name='EC-3A', semester=3, division='A', strength=60, department_id='EC'),
        Section(id='EC5A', name='EC-5A', semester=5, division='A', strength=60, department_id='EC'),
    ]

    batches = [
        Batch(id='A1', name='A1', section_id='3A', strength=30),
        Batch(id='A2', name='A2', section_id='3A', strength=30),
        Batch(id='C1', name='C1', section_id='5A', strength=30),
        Batch(id='C2', name='C2', section_id='5A', strength=30),
        Batch(id='E1', name='E1', section_id='EC3A', strength=30),
        Batch(id='E2', name='E2', section_id='EC3A', strength=30),
        Batch(id='D1', name='D1', section_id='EC5A', strength=30),
        Batch(id='D2', name='D2', section_id='EC5A', strength=30),
    ]

    courses = [
        # CSE
        Course(id='CS301_3A', name='Data Structures', code='CS301', section_id='3A', l=3, t=0, p=0, faculty_ids=['F1'], department_id='CS'),
        Course(id='CS302_3A', name='DBMS', code='CS302', section_id='3A', l=3, t=0, p=0, faculty_ids=['F2'], department_id='CS'),
        Course(id='CS303_3A', name='Operating Systems', code='CS303', section_id='3A', l=3, t=0, p=0, faculty_ids=['F3'], department_id='CS'),
        Course(id='CS304_3A', name='Discrete Maths', code='CS304', section_id='3A', l=3, t=1, p=0, faculty_ids=['F4'], department_id='CS'),
        Course(id='CS305_3A', name='DS Lab', code='CS305', section_id='3A', l=0, t=0, p=2, faculty_ids=['F1'], room_type=RoomType.LAB, lab_batches=['A1', 'A2'], department_id='CS'),
        Course(id='CS306_3A', name='DBMS Lab', code='CS306', section_id='3A', l=0, t=0, p=2, faculty_ids=['F2'], room_type=RoomType.LAB, lab_batches=['A1', 'A2'], department_id='CS'),

        Course(id='CS501_5A', name='Algorithms', code='CS501', section_id='5A', l=3, t=0, p=0, faculty_ids=['F5'], department_id='CS'),
        Course(id='CS502_5A', name='Computer Networks', code='CS502', section_id='5A', l=3, t=0, p=0, faculty_ids=['F3'], department_id='CS'),
        Course(id='CS503_5A', name='Software Engg', code='CS503', section_id='5A', l=3, t=0, p=0, faculty_ids=['F2'], department_id='CS'),
        Course(id='CS504_5A', name='AI & ML', code='CS504', section_id='5A', l=3, t=0, p=0, faculty_ids=['F1'], department_id='CS'),
        Course(id='CS505_5A', name='AI Lab', code='CS505', section_id='5A', l=0, t=0, p=2, faculty_ids=['F5'], room_type=RoomType.LAB, lab_batches=['C1', 'C2'], department_id='CS'),

        # ECE (shares F4 Prof. Singh + AUDI + LAB3 with CSE)
        Course(id='EC301_EC3A', name='Digital Electronics', code='EC301', section_id='EC3A', l=3, t=0, p=0, faculty_ids=['F6'], department_id='EC'),
        Course(id='EC302_EC3A', name='Signals & Systems', code='EC302', section_id='EC3A', l=3, t=0, p=0, faculty_ids=['F7'], department_id='EC'),
        Course(id='EC303_EC3A', name='Engineering Maths III', code='EC303', section_id='EC3A', l=3, t=0, p=0, faculty_ids=['F4'], department_id='EC'),
        Course(id='EC304_EC3A', name='Digital Lab', code='EC304', section_id='EC3A', l=0, t=0, p=2, faculty_ids=['F6'], room_type=RoomType.LAB, lab_batches=['E1', 'E2'], department_id='EC'),

        Course(id='EC501_EC5A', name='VLSI Design', code='EC501', section_id='EC5A', l=3, t=0, p=0, faculty_ids=['F8'], department_id='EC'),
        Course(id='EC502_EC5A', name='Microcontrollers', code='EC502', section_id='EC5A', l=3, t=0, p=0, faculty_ids=['F7'], department_id='EC'),
        Course(id='EC503_EC5A', name='IoT & Embedded Lab', code='EC503', section_id='EC5A', l=0, t=0, p=2, faculty_ids=['F8'], room_type=RoomType.LAB, lab_batches=['D1', 'D2'], department_id='EC'),
    ]

    sample_requests = [
        TeacherRequest(
            id='REQ_DEMO_1',
            faculty_id='F1',
            request_type='preference',
            day='Monday',
            slot_index=0,
            reason='Prefer morning slot for Data Structures',
            status='pending',
            created_at='2026-11-27T10:00:00',
            department_id='CS'
        )
    ]

    return {
        'config': config,
        'departments': departments,
        'rooms': rooms,
        'faculty': faculty,
        'sections': sections,
        'batches': batches,
        'courses': courses,
        'teacher_requests': sample_requests,
    }
