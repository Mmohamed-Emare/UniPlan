
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "app" / "database" / "uniplan.db"

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row

print("\n=== STUDENT PLANS ===")

plans = db.execute("""
    SELECT
        p.plan_id,
        p.student_id,
        p.semester_id,
        p.title,
        p.created_at,
        COUNT(ps.section_id) AS section_count
    FROM STUDENT_COURSE_PLAN p
    LEFT JOIN STUDENT_PLAN_SECTION ps
        ON ps.plan_id = p.plan_id
    GROUP BY p.plan_id
    ORDER BY p.created_at DESC
""").fetchall()

for plan in plans:
    print(dict(plan))

print("\n=== SELECTED SECTIONS ===")

sections = db.execute("""
    SELECT
        p.plan_id,
        p.student_id,
        c.course_code,
        c.title AS course_title,
        s.section_code,
        s.section_id,
        sm.day_of_week,
        sm.start_time,
        sm.end_time,
        sm.location
    FROM STUDENT_COURSE_PLAN p
    JOIN STUDENT_PLAN_SECTION ps
        ON ps.plan_id = p.plan_id
    JOIN SECTION s
        ON s.section_id = ps.section_id
    JOIN COURSE c
        ON c.course_id = s.course_id
    LEFT JOIN SECTION_MEETING sm
        ON sm.section_id = s.section_id
    ORDER BY p.plan_id, c.course_code, sm.day_of_week, sm.start_time
""").fetchall()

for section in sections:
    print(dict(section))

print("\n=== CURRENT SEMESTER ===")

semester = db.execute("""
    SELECT semester_id, code, name
    FROM SEMESTER
    WHERE is_current = 1
""").fetchall()

for row in semester:
    print(dict(row))

db.close()

print("\nInspection completed. No database changes were made.")
