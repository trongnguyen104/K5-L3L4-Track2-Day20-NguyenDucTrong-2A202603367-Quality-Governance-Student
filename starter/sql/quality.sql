-- Q01
SELECT e.unit_id FROM scope e
LEFT JOIN ledger l USING (order_id, source_seq)
WHERE l.order_id IS NULL
   OR e.amount_vnd IS DISTINCT FROM l.amount_vnd;

-- Q02
SELECT e.unit_id FROM scope e
LEFT JOIN status_snapshot s USING (order_id, cutoff_utc)
WHERE s.order_id IS NULL
   OR e.status IS DISTINCT FROM s.status;

-- Q03
SELECT unit_id FROM scope
WHERE customer_id IS NULL
   OR TRIM(CAST(customer_id AS VARCHAR)) = '';

-- Q04
SELECT unit_id FROM scope
WHERE amount_vnd IS NULL
   OR typeof(amount_vnd) NOT IN ('INTEGER', 'BIGINT', 'HUGEINT', 'DOUBLE', 'DECIMAL')
   OR TRY_CAST(amount_vnd AS DOUBLE) <= 0
   OR currency IS NULL
   OR UPPER(currency) NOT IN ('VND', 'USD')
   OR status IS NULL
   OR LOWER(status) NOT IN ('created', 'paid', 'pending', 'completed', 'shipped', 'delivered', 'cancelled', 'refunded');

-- Q05
SELECT unit_id FROM scope
GROUP BY order_id, source_seq, unit_id
HAVING COUNT(*) > 1;

-- Q06
SELECT unit_id FROM scope
WHERE ingest_ts IS NULL
   OR event_at IS NULL
   OR EXTRACT(EPOCH FROM (ingest_ts - event_at)) > 300;
