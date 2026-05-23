-- Fact table: one row per non-internal transaction with full context.
-- This is the primary table used by the Streamlit dashboard.

with stg as (
    select * from {{ ref('stg_transactions') }}
),

budgets as (
    select * from {{ source('raw', 'budgets') }}
)

select
    stg.transaction_id,
    stg.date,
    stg.month,
    stg.signed_amount,
    stg.abs_amount,
    stg.description,
    stg.account,
    stg.bucket,
    stg.confidence,
    stg.reasoning,
    stg.needs_review,
    stg.is_spending,

    -- Budget context for this transaction's month + bucket
    b.amount                                               as monthly_budget,
    round(stg.abs_amount / nullif(b.amount, 0) * 100, 1)  as pct_of_budget

from stg
left join budgets b
    on b.bucket = stg.bucket
   and b.month  = stg.month
