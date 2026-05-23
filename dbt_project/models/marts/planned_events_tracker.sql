-- Planned events tracker with automatic spending windows.
--
-- Window logic (no user input required):
--   window_start = day after the previous same-bucket event's planned_month ends
--                  (or start of year if this is the first event in that bucket)
--   window_end   = last day of planned_month
--
-- spending_start_date on the planned_events row is an optional manual override
-- for the rare case where the user knows exactly when pre-spending begins
-- (e.g. bought flights 7 months early).
--
-- Result: transactions are cleanly partitioned between events — no double-counting
-- even when multiple Traveling/Gift/Sport Event events occur in the same year.

with events as (
    select
        id,
        name,
        bucket,
        planned_month,
        spending_start_date,   -- optional manual override
        target_amount,
        status,
        notes
    from {{ source('raw', 'planned_events') }}
    where status != 'cancelled'
),

events_with_windows as (
    select
        *,
        -- Auto window_start: day after previous same-bucket event ends
        -- Falls back to Jan 1 of planned_month's year if no prior event
        coalesce(
            spending_start_date,
            (
                lag(planned_month + interval '1 month') over (
                    partition by bucket
                    order by planned_month
                )
            )::date,
            date_trunc('year', planned_month)::date
        ) as window_start,

        -- Window end: last day of planned_month
        (planned_month + interval '1 month' - interval '1 day')::date as window_end
    from events
),

actuals as (
    select
        f.date,
        f.bucket,
        f.abs_amount,
        c.event_id
    from {{ ref('fct_transactions') }} f
    left join {{ source('raw', 'transaction_classifications') }} c
        on c.transaction_id = f.transaction_id
    where f.is_spending = true
)

select
    e.id                                                                    as event_id,
    e.name                                                                  as event_name,
    e.bucket,
    e.planned_month,
    e.window_start                                                          as spending_start_date,
    e.window_end,
    e.target_amount,
    e.status,
    e.notes,

    coalesce(sum(a.abs_amount), 0)                                         as actual_amount,
    coalesce(sum(a.abs_amount), 0) - e.target_amount                       as variance,

    case
        when e.target_amount = 0 then null
        else round(coalesce(sum(a.abs_amount), 0) / e.target_amount * 100, 1)
    end                                                                    as pct_of_target,

    case
        when e.status = 'completed'                                        then 'completed'
        when current_date < e.window_start                                 then 'upcoming'
        when coalesce(sum(a.abs_amount), 0) >= e.target_amount             then 'over_budget'
        when coalesce(sum(a.abs_amount), 0) >= e.target_amount * 0.7      then 'on_track'
        else                                                               'in_progress'
    end                                                                    as budget_status

from events_with_windows e
left join actuals a
    on  a.bucket = e.bucket
    and (
        -- AI-assigned: LLM explicitly linked this transaction to this event
        a.event_id = e.id
        -- Window fallback: no AI assignment yet, use date-window heuristic
        or (a.event_id is null and a.date >= e.window_start and a.date <= e.window_end)
    )

group by
    e.id, e.name, e.bucket, e.planned_month,
    e.window_start, e.window_end, e.target_amount, e.status, e.notes

order by e.planned_month, e.bucket
