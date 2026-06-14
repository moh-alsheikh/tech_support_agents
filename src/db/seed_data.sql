-- Seed sample customers
INSERT INTO customers (name, email, phone, language_pref, segment) VALUES
('محمد علي', 'mohammad.ali@example.com', '+966501234567', 'ar', 'vip'),
('فاطمة أحمد', 'fatima.ahmed@example.com', '+966502234567', 'ar', 'regular'),
('أحمد خالد', 'ahmad.khaled@example.com', '+966503234567', 'ar', 'new'),
('John Smith', 'john.smith@example.com', '+1-555-123-4567', 'en', 'vip'),
('Sarah Johnson', 'sarah.johnson@example.com', '+1-555-234-5678', 'en', 'regular')
ON CONFLICT (email) DO NOTHING;

-- Seed sample orders
INSERT INTO orders (customer_id, order_id, status, amount, currency, order_date) VALUES
(1, 'ORD-001', 'delivered', 150.00, 'USD', NOW() - INTERVAL '10 days'),
(1, 'ORD-002', 'in_transit', 85.50, 'USD', NOW() - INTERVAL '2 days'),
(2, 'ORD-003', 'delayed', 200.00, 'USD', NOW() - INTERVAL '4 days'),
(2, 'ORD-004', 'pending', 45.75, 'USD', NOW() - INTERVAL '1 hour'),
(3, 'ORD-005', 'shipped', 120.00, 'USD', NOW() - INTERVAL '3 days'),
(4, 'ORD-006', 'delivered', 320.00, 'USD', NOW() - INTERVAL '15 days'),
(4, 'ORD-007', 'lost', 95.00, 'USD', NOW() - INTERVAL '8 days'),
(5, 'ORD-008', 'in_transit', 180.00, 'USD', NOW() - INTERVAL '2 days'),
(5, 'ORD-009', 'delivered', 250.00, 'USD', NOW() - INTERVAL '5 days'),
(1, 'ORD-010', 'exception', 110.00, 'USD', NOW() - INTERVAL '6 days')
ON CONFLICT (order_id) DO NOTHING;

-- Seed shipping status
INSERT INTO shipping_status (order_id, carrier, tracking_number, status, last_update, estimated_delivery) 
SELECT 
  o.id,
  CASE WHEN o.order_id IN ('ORD-001', 'ORD-002', 'ORD-005', 'ORD-009') THEN 'FedEx'
       WHEN o.order_id IN ('ORD-003', 'ORD-006', 'ORD-010') THEN 'DHL'
       ELSE 'UPS' END,
  o.order_id || '-' || (FLOOR(RANDOM() * 9000000 + 1000000))::TEXT,
  CASE WHEN o.status = 'in_transit' THEN 'in_transit'
       WHEN o.status = 'delayed' THEN 'delayed'
       WHEN o.status = 'delivered' THEN 'delivered'
       WHEN o.status = 'lost' THEN 'lost'
       WHEN o.status = 'exception' THEN 'exception'
       ELSE 'pending' END,
  NOW() - INTERVAL '1 hour',
  NOW() + INTERVAL '3 days'
FROM orders o
WHERE NOT EXISTS (SELECT 1 FROM shipping_status WHERE order_id = o.id)
ON CONFLICT DO NOTHING;

-- Seed refund policies
INSERT INTO refund_policies (condition_name, eligible, max_refund_amount, time_window_days, notes) VALUES
('delay_over_3_days', true, 10.00, 14, 'Customer eligible for $10 voucher if delivery delayed > 3 days'),
('damaged_on_arrival', true, NULL, 30, 'Full refund if item damaged upon delivery'),
('wrong_item_received', true, NULL, 30, 'Full refund if wrong item was sent'),
('not_as_described', true, NULL, 30, 'Refund/exchange if item not as described'),
('lost_in_shipping', true, NULL, 90, 'Full refund if marked lost by carrier'),
('change_of_mind', true, 50.00, 14, 'Limited refund if customer changes mind within 14 days')
ON CONFLICT DO NOTHING;
