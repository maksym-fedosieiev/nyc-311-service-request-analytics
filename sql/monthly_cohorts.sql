-- The full grid keeps empty months and categories visible to the decision screen.
WITH eligibility AS (
    SELECT
        grid.intake_month,
        grid.complaint_type,
        grid.window_days,
        grid.cutoff_date,
        request.request_key,
        request.close_state,
        request.closed_date,
        DATE(request.opened_date, '+' || grid.window_days || ' days') AS deadline
    FROM monthly_cohort_grid AS grid
    LEFT JOIN monthly_requests AS request
        ON request.intake_month = grid.intake_month
        AND request.complaint_type = grid.complaint_type
), counts AS (
    SELECT
        intake_month,
        complaint_type,
        window_days,
        cutoff_date,
        COUNT(request_key) AS source_rows,
        COUNT(*) FILTER (WHERE deadline <= cutoff_date) AS mature,
        COUNT(*) FILTER (WHERE deadline > cutoff_date) AS immature,
        COUNT(*) FILTER (WHERE deadline <= cutoff_date AND close_state = 'unknown') AS unknown,
        COUNT(*) FILTER (WHERE deadline <= cutoff_date AND close_state <> 'unknown') AS known,
        -- Inclusive local date is the approved calendar rule, even when daylight time changes.
        COUNT(*) FILTER (WHERE deadline <= cutoff_date AND close_state = 'recorded'
                        AND closed_date <= deadline) AS timely,
        COUNT(*) FILTER (WHERE close_state = 'recorded' AND closed_date > cutoff_date) AS recorded_after_cutoff
    FROM eligibility
    GROUP BY intake_month, complaint_type, window_days, cutoff_date
)
SELECT
    *,
    known - timely AS known_not_timely
FROM counts
ORDER BY intake_month, complaint_type, window_days;
