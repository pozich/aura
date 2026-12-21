CREATE TABLE IF NOT EXISTS api_credentials (
  service TEXT PRIMARY KEY,
  encrypted_key BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  user_id INTEGER REFERENCES users (id),
  UNIQUE (user_id, title),
  UNIQUE (id, user_id)
);

CREATE TABLE IF NOT EXISTS books (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL CHECK (length (trim(title)) > 0),
  author TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  cover_data BLOB,
  file_path TEXT,
  category_id INTEGER REFERENCES categories (id) ON DELETE SET NULL,
  user_id INTEGER REFERENCES users (id),
  FOREIGN KEY (category_id, user_id) REFERENCES categories (id, user_id)
);

CREATE INDEX IF NOT EXISTS books_by_owner ON books (user_id);

CREATE TABLE IF NOT EXISTS reading_progress (
  book_id INTEGER PRIMARY KEY REFERENCES books (id) ON DELETE CASCADE,
  position INTEGER NOT NULL CHECK (position >= 0)
);

CREATE TABLE IF NOT EXISTS notebooks (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  title TEXT NOT NULL CHECK (length (trim(title)) > 0),
  body TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS notebooks_by_owner ON notebooks (user_id, id);

CREATE TABLE IF NOT EXISTS expert_sessions (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  inputs TEXT NOT NULL,
  result TEXT
);

CREATE INDEX IF NOT EXISTS expert_sessions_by_owner ON expert_sessions (user_id, id);

CREATE TABLE IF NOT EXISTS book_analysis (
  book_id INTEGER PRIMARY KEY REFERENCES books (id) ON DELETE CASCADE,
  profile TEXT NOT NULL
);
