-- demo-db: the demo company's database (the thing we break). Runs once, on first start.
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'support', 'admin')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS payments (
    id         SERIAL PRIMARY KEY,
    username   TEXT NOT NULL,
    amount     NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    status     TEXT NOT NULL DEFAULT 'paid',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS payments_created_at_idx ON payments (created_at);

-- password_hash = sha256('demo-salt:' || password), see user-service/app/main.py
-- demo passwords: alice-pass, bob-pass, carol-pass, admin-pass
INSERT INTO users (username, password_hash, role) VALUES
  ('alice', '7d8c8bd1f41df4c7fd92b4c5dba0d5cf8b020d989711c7d1568c013509986966', 'user'),
  ('bob',   'b7d8991678fa0aa825ecb9f89dcab9495ca718436056f874696597747ad578f5', 'user'),
  ('carol', '30d44284c368248b1b2f4c7e55ae3133232ea31278169f12c4db52485b7b8476', 'support'),
  ('admin', '618eb230a4165f7f49c80a4111a554524691a3439d7da2178ca13f4ddd84b421', 'admin')
ON CONFLICT (username) DO NOTHING;
