from enum import Enum


class RoleName(str, Enum):
    STUDENT = "student"
    ADMIN = "admin"
    STAFF = "staff"


class ComplaintMainCategory(str, Enum):
    CAMPUS = "Campus"
    DEPARTMENT = "Department"
    HOSTEL = "Hostel"


class ComplaintStatus(str, Enum):
    REGISTERED = "Registered"
    UNDER_REVIEW = "Under Review"
    ASSIGNED = "Assigned"
    IN_PROGRESS = "In Progress"
    WAITING_FOR_STUDENT = "Waiting for Student"
    RESOLVED = "Resolved"
    CLOSED = "Closed"
    REJECTED = "Rejected"
    REOPENED = "Reopened"


class ComplaintPriority(str, Enum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class AttachmentKind(str, Enum):
    SUBMISSION_EVIDENCE = "submission_evidence"
    RESOLUTION_EVIDENCE = "resolution_evidence"
    STUDENT_FOLLOWUP = "student_followup"


class NotificationType(str, Enum):
    COMPLAINT_SUBMITTED = "complaint_submitted"
    COMPLAINT_REVIEWED = "complaint_reviewed"
    COMPLAINT_ASSIGNED = "complaint_assigned"
    STATUS_CHANGED = "status_changed"
    INFO_REQUESTED = "info_requested"
    COMPLAINT_RESOLVED = "complaint_resolved"
    COMPLAINT_REJECTED = "complaint_rejected"
    COMPLAINT_REOPENED = "complaint_reopened"
    CRITICAL_ALERT = "critical_alert"
    OVERDUE_ALERT = "overdue_alert"
    SIMILAR_DETECTED = "similar_detected"
    GENERAL = "general"


ACTIVE_COMPLAINT_STATUSES = [
    ComplaintStatus.REGISTERED.value,
    ComplaintStatus.UNDER_REVIEW.value,
    ComplaintStatus.ASSIGNED.value,
    ComplaintStatus.IN_PROGRESS.value,
    ComplaintStatus.WAITING_FOR_STUDENT.value,
    ComplaintStatus.REOPENED.value,
]

PENDING_STATUSES = [
    ComplaintStatus.REGISTERED.value,
    ComplaintStatus.REOPENED.value,
]

IDENTITY_PROTECTED_LABEL = "Anonymous / Identity Protected"

# Subcategories per main category (single source of truth for seeding and validation)
DEFAULT_CATEGORIES: dict[str, list[tuple[str, bool, str]]] = {
    ComplaintMainCategory.CAMPUS.value: [
        ("Classroom Maintenance", False, "Maintenance"),
        ("Laboratory Equipment", False, "IT & Labs"),
        ("Library Issues", False, "Library"),
        ("Wi-Fi / Internet", False, "IT & Labs"),
        ("Electricity", False, "Electrical"),
        ("Drinking Water", False, "Maintenance"),
        ("Washroom Cleanliness", False, "Housekeeping"),
        ("Parking", False, "Security"),
        ("Sports Facilities", False, "Sports"),
        ("Security", False, "Security"),
        ("Campus Cleanliness", False, "Housekeeping"),
        ("Other", False, "Administration"),
    ],
    ComplaintMainCategory.DEPARTMENT.value: [
        ("Faculty-related concerns", True, "Administration"),
        ("Timetable Issues", False, "Academics"),
        ("Practical / Laboratory Sessions", False, "Academics"),
        ("Examination Issues", False, "Examination"),
        ("Attendance Discrepancies", False, "Academics"),
        ("Department Infrastructure", False, "Maintenance"),
        ("Academic Facilities", False, "Academics"),
        ("Other", False, "Administration"),
    ],
    ComplaintMainCategory.HOSTEL.value: [
        ("Room Maintenance", False, "Hostel"),
        ("Water Supply", False, "Hostel"),
        ("Electricity", False, "Electrical"),
        ("Mess / Food Quality", False, "Hostel"),
        ("Washroom", False, "Housekeeping"),
        ("Cleaning", False, "Housekeeping"),
        ("Wi-Fi", False, "IT & Labs"),
        ("Hostel Security", False, "Security"),
        ("Furniture", False, "Hostel"),
        ("Other", False, "Hostel"),
    ],
}

DEFAULT_DEPARTMENTS = [
    ("Administration", "ADMIN", "College Administration & Confidential Complaints"),
    ("Maintenance", "MAINT", "Campus Civil & Facility Maintenance"),
    ("Electrical", "ELEC", "Electrical Power, Wiring & Lighting"),
    ("IT & Labs", "ITLAB", "Wi-Fi, Network & Computer Laboratories"),
    ("Housekeeping", "HK", "Cleanliness, Sanitation & Washrooms"),
    ("Hostel", "HOSTEL", "Hostel Administration, Rooms & Mess"),
    ("Security", "SEC", "Campus & Hostel Security Services"),
    ("Academics", "ACAD", "Academic Affairs, Timetables & Labs"),
    ("Examination", "EXAM", "Examinations & Evaluation Cell"),
    ("Library", "LIB", "Central Library & Learning Resources"),
    ("Sports", "SPORTS", "Sports Complex & Athletics"),
    ("Computer Engineering", "CE", "Department of Computer Engineering"),
    ("Information Technology", "IT", "Department of Information Technology"),
    ("Mechanical Engineering", "ME", "Department of Mechanical Engineering"),
    ("Electronics & Telecom", "ENTC", "Department of Electronics & Telecommunication"),
    ("Civil Engineering", "CIVIL", "Department of Civil Engineering"),
]

DEFAULT_COURSES = [
    ("B.Tech Computer Engineering", "BTECH-CE", "Computer Engineering", 4),
    ("B.Tech Information Technology", "BTECH-IT", "Information Technology", 4),
    ("B.Tech Mechanical Engineering", "BTECH-ME", "Mechanical Engineering", 4),
    ("B.Tech Electronics & Telecom", "BTECH-ENTC", "Electronics & Telecom", 4),
    ("B.Tech Civil Engineering", "BTECH-CIVIL", "Civil Engineering", 4),
    ("M.Tech Computer Engineering", "MTECH-CE", "Computer Engineering", 2),
    ("MCA", "MCA", "Information Technology", 2),
]

DEFAULT_HOSTELS = [
    ("Boys Hostel A", "BHA", "Boys", 240),
    ("Boys Hostel B", "BHB", "Boys", 220),
    ("Girls Hostel A", "GHA", "Girls", 220),
    ("Girls Hostel B", "GHB", "Girls", 180),
    ("PG Residence", "PGR", "Co-ed", 100),
]

# Allowed MIME types and extensions for uploads
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

ALLOWED_DOC_TYPES = {
    "application/pdf": ".pdf",
}

ALLOWED_UPLOAD_TYPES = {**ALLOWED_IMAGE_TYPES, **ALLOWED_DOC_TYPES}

# Default system settings
DEFAULT_SYSTEM_SETTINGS = {
    "sla_days_overdue": "7",
    "reopen_window_days": "7",
    "require_admin_evidence_verification": "true",
    "enforce_student_roster": "false",
    "allow_staff_identity_by_default": "false",
    "college_name": "CampusCare College",
}

# Allowed transitions (enforced server-side)
ADMIN_ALLOWED_TRANSITIONS = {
    s.value: [t.value for t in ComplaintStatus if t != s] for s in ComplaintStatus
}

STAFF_ALLOWED_TRANSITIONS = {
    ComplaintStatus.ASSIGNED.value: [
        ComplaintStatus.IN_PROGRESS.value,
        ComplaintStatus.WAITING_FOR_STUDENT.value,
        ComplaintStatus.RESOLVED.value,
    ],
    ComplaintStatus.IN_PROGRESS.value: [
        ComplaintStatus.WAITING_FOR_STUDENT.value,
        ComplaintStatus.RESOLVED.value,
    ],
    ComplaintStatus.WAITING_FOR_STUDENT.value: [
        ComplaintStatus.IN_PROGRESS.value,
        ComplaintStatus.RESOLVED.value,
    ],
    ComplaintStatus.REOPENED.value: [
        ComplaintStatus.IN_PROGRESS.value,
        ComplaintStatus.WAITING_FOR_STUDENT.value,
        ComplaintStatus.RESOLVED.value,
    ],
}
