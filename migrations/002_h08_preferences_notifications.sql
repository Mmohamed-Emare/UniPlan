-- H-08 schema extension
PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS schema_migrations (
    migration_id TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS STUDENT_PREFERENCE (
    student_id INTEGER PRIMARY KEY,
    preferred_study_start TEXT,
    preferred_study_end TEXT,
    preferred_session_minutes INTEGER NOT NULL DEFAULT 50
        CHECK (preferred_session_minutes BETWEEN 15 AND 240),
    preferred_break_minutes INTEGER NOT NULL DEFAULT 10
        CHECK (preferred_break_minutes BETWEEN 0 AND 120),
    max_daily_study_minutes INTEGER NOT NULL DEFAULT 240
        CHECK (max_daily_study_minutes BETWEEN 15 AND 960),
    reminders_enabled INTEGER NOT NULL DEFAULT 1
        CHECK (reminders_enabled IN (0,1)),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id) ON DELETE CASCADE,
    CHECK (preferred_study_start IS NULL OR preferred_study_end IS NULL
           OR preferred_study_start < preferred_study_end)
);

CREATE TABLE IF NOT EXISTS STUDENT_AVAILABILITY (
    availability_id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    availability_type TEXT NOT NULL DEFAULT 'AVAILABLE'
        CHECK (availability_type IN ('AVAILABLE','UNAVAILABLE')),
    notes TEXT,
    FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id) ON DELETE CASCADE,
    CHECK (start_time < end_time)
);
CREATE INDEX IF NOT EXISTS idx_student_availability_student_day
    ON STUDENT_AVAILABILITY(student_id, day_of_week, start_time);

CREATE TABLE IF NOT EXISTS STUDENT_COURSE_PROFILE (
    student_id INTEGER NOT NULL,
    course_id INTEGER NOT NULL,
    perceived_difficulty INTEGER CHECK (perceived_difficulty BETWEEN 1 AND 5),
    self_rated_strength INTEGER CHECK (self_rated_strength BETWEEN 1 AND 5),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (student_id, course_id),
    FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id) ON DELETE CASCADE,
    FOREIGN KEY (course_id) REFERENCES COURSE(course_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS NOTIFICATION (
    notification_id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    notification_type TEXT NOT NULL,
    related_entity_type TEXT,
    related_entity_id INTEGER,
    scheduled_at TEXT,
    sent_at TEXT,
    read_at TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING','SENT','READ','CANCELLED')),
    channel TEXT NOT NULL DEFAULT 'IN_APP' CHECK (channel = 'IN_APP'),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id) ON DELETE CASCADE,
    CHECK (read_at IS NULL OR sent_at IS NOT NULL),
    CHECK (status <> 'READ' OR read_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_notification_student_status_time
    ON NOTIFICATION(student_id, status, scheduled_at);

-- Scheduling service rules (application layer):
-- 1) Generate sessions only inside AVAILABLE windows and outside UNAVAILABLE blocks.
-- 2) Respect preferred session/break lengths and max_daily_study_minutes.
-- 3) Prioritize assignment/task deadlines, course difficulty, self-rated strength, and progress.
-- 4) Create in-app reminders only when reminders_enabled = 1.
-- 5) A notification is not considered sent until the in-app record is persisted and status is updated.
-- 6) Do not invent exam dates: use a separately modelled simulated exam/deadline source if required by the SRS.

INSERT OR IGNORE INTO schema_migrations (migration_id) VALUES ('002_h08_preferences_notifications');
COMMIT;
