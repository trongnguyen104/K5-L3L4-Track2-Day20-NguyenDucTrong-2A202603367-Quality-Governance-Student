CREATE OR REPLACE VIEW serving.orders_agent AS
SELECT o.order_id, c.region, o.status AS order_status, o.amount_vnd,
       CASE
           WHEN c.email IS NULL OR POSITION('@' IN c.email) = 0 THEN NULL
           ELSE LEFT(c.email, 1) || '***' || SUBSTRING(c.email FROM POSITION('@' IN c.email))
       END AS masked_email,
       o.delivery_note AS delivery_note
FROM silver.orders o
JOIN customers c USING (customer_id)
