-- Running Emergency Fund balance and schedule adherence.
-- Target: 2.5M/month → 50M by 2027-06-01.

with ef_txns as (
    select
        date,
        month,
        abs_amount as contribution
    from {{ ref('fct_transactions') }}
    where bucket = 'Emergency Fund'
      and is_spending = true
),

monthly as (
    select
        month,
        sum(contribution) as monthly_contribution
    from ef_txns
    group by month
),

cumulative as (
    select
        month,
        monthly_contribution,
        sum(monthly_contribution) over (order by month rows unbounded preceding) as accumulated_total,

        -- Months elapsed since budget start (2026-06-01)
        datediff('month', date '2026-06-01', month) + 1 as months_elapsed
    from monthly
)

select
    month,
    monthly_contribution,
    accumulated_total,
    months_elapsed,

    -- Expected by this point at 2.5M/month
    months_elapsed * 2500000                                    as expected_total,
    accumulated_total - (months_elapsed * 2500000)              as variance,

    -- Progress toward 50M target
    round(accumulated_total / 50000000 * 100, 1)                as pct_of_target,

    -- Projected finish date (linear extrapolation)
    case
        when monthly_contribution > 0
        then month + cast(ceil((50000000 - accumulated_total) / monthly_contribution) as integer)
             * interval '1 month'
        else null
    end                                                         as projected_completion

from cumulative
order by month
