CREATE INDEX idx_orders_user ON orders(user_id);
ALTER TABLE orders ADD COLUMN public_id uuid DEFAULT gen_random_uuid();
ALTER TABLE orders ADD CONSTRAINT fk_user FOREIGN KEY (user_id) REFERENCES users(id);
ALTER TABLE orders ALTER COLUMN user_id SET NOT NULL;
