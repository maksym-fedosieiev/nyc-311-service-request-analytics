CREATE TABLE monthly_requests (
    request_key TEXT PRIMARY KEY,
    intake_month TEXT NOT NULL,
    complaint_type TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    closed_at TEXT,
    close_state TEXT NOT NULL CHECK (close_state IN ('recorded', 'unknown', 'no_recorded_close')),
    opened_date TEXT GENERATED ALWAYS AS (SUBSTR(opened_at, 1, 10)) STORED,
    closed_date TEXT GENERATED ALWAYS AS (SUBSTR(closed_at, 1, 10)) STORED,
    CHECK ((close_state = 'recorded') = (closed_at IS NOT NULL))
) STRICT;

CREATE INDEX monthly_requests_cohort ON monthly_requests (intake_month, complaint_type);

CREATE TABLE monthly_cohort_grid (
    intake_month TEXT NOT NULL,
    complaint_type TEXT NOT NULL,
    window_days INTEGER NOT NULL CHECK (window_days > 0),
    cutoff_date TEXT NOT NULL,
    PRIMARY KEY (intake_month, complaint_type, window_days)
) STRICT;
