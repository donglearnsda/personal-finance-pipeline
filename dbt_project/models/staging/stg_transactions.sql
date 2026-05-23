-- Staging model: joins raw transactions with LLM classifications.
-- Excludes internal transfers (own-account VCB→Timo top-ups).
-- Spending transactions have negative amounts; this model exposes both
-- signed_amount (for accounting) and abs_amount (for budget comparisons).

with raw as (
    select * from {{ source('raw', 'raw_transactions') }}
),

classified as (
    select * from {{ source('raw', 'transaction_classifications') }}

),

joined as (
    select
        r.id                                        as transaction_id,
        r.date,
        r.amount                                    as signed_amount,
        abs(r.amount)                               as abs_amount,
        r.description,
        r.account,
        r.email_id,
        r.ingested_at,

        coalesce(c.bucket, 'Buffer')                as bucket,
        coalesce(c.confidence, 0.0)                 as confidence,
        c.reasoning,
        coalesce(c.needs_review, true)              as needs_review,
        c.classified_at,

        -- Derived flags
        case when r.amount < 0 then true else false end  as is_spending,
        date_trunc('month', r.date)                      as month

    from raw r
    left join classified c on r.id = c.transaction_id
    where r.is_internal = false
)

select * from joined
