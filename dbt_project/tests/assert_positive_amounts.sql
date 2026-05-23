-- All spending transactions must have a positive abs_amount.
-- Returns rows that violate this constraint (test passes when 0 rows returned).

select transaction_id, date, signed_amount, bucket
from {{ ref('fct_transactions') }}
where is_spending = true
  and abs_amount <= 0
