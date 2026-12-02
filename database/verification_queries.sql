-- Queries to run in DB Browser for SQLite / MySQL Workbench during the viva.

-- 1. Verify INSERT (after registering through the website)
SELECT r.id, r.name, e.title AS event, r.status, r.registered_at
FROM djangoapp_registration r JOIN djangoapp_event e ON e.id = r.event_id
ORDER BY r.id DESC LIMIT 5;

-- 2. Verify UPDATE (after admin edits an event)
SELECT id, title, event_date, fee, capacity FROM djangoapp_event ORDER BY id DESC;

-- 3. Verify DELETE (run before and after deleting from the website)
SELECT COUNT(*) FROM djangoapp_event;

-- 4. JOIN across all tables (registration -> event -> category -> payment)
SELECT r.name, c.name AS category, e.title, e.event_date, p.amount, p.transaction_id
FROM djangoapp_registration r
JOIN djangoapp_event e ON e.id = r.event_id
JOIN djangoapp_category c ON c.id = e.category_id
LEFT JOIN djangoapp_payment p ON p.registration_id = r.id;

-- 5. Revenue per event
SELECT e.title, COUNT(p.id) AS paid_count, SUM(p.amount) AS revenue
FROM djangoapp_event e
LEFT JOIN djangoapp_registration r ON r.event_id = e.id
LEFT JOIN djangoapp_payment p ON p.registration_id = r.id AND p.status = 'PAID'
GROUP BY e.id ORDER BY revenue DESC;

-- 6. Search by condition
SELECT * FROM djangoapp_event WHERE event_date >= date('now') AND fee = 0;
SELECT * FROM djangoapp_registration WHERE name LIKE '%an%' AND status = 'CONFIRMED';

-- 7. Constraint demos (each of these must FAIL)
INSERT INTO djangoapp_category (name, icon, description) VALUES ('Gaming', 'x', '');            -- UNIQUE
UPDATE djangoapp_event SET fee = -5 WHERE id = 1;                                               -- CHECK
UPDATE djangoapp_event SET registration_deadline = '2099-01-01' WHERE id = 1;                   -- CHECK
