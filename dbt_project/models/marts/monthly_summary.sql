-- Monthly budget vs actual summary by bucket.
-- Used for the "Budget vs Actual" bar chart and overspend detection.

with fct as (
    select * from {{ ref('fct_transactions') }}
    where is_spending = true
),

budgets as (
    select * from {{ source('raw', 'budgets') }}
),

-- All month × bucket combinations that have either spend or a budget
spine as (
    select distinct month, bucket from fct
    union
    select month, bucket from budgets
),

aggregated as (
    select
        s.month,
        s.bucket,
        coalesce(b.amount, 0)           as budget_amount,
        coalesce(sum(f.abs_amount), 0)  as actual_amount
    from spine s
    left join budgets b  on b.bucket = s.bucket and b.month = s.month
    left join fct    f   on f.bucket = s.bucket and f.month = s.month
    group by s.month, s.bucket, b.amount
)

select
    month,
    bucket,
    budget_amount,
    actual_amount,
    actual_amount - budget_amount                                   as variance,
    case
        when budget_amount = 0 then null
        else round(actual_amount / budget_amount * 100, 1)
    end                                                             as pct_used,
    case
        when budget_amount = 0               then 'no_budget'
        when actual_amount > budget_amount * 1.20 then 'over'
        when actual_amount > budget_amount * 1.00 then 'warning'
        else 'ok'
    end                                                             as status
from aggregated
order by month desc, bucket
