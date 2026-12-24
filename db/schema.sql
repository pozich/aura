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

CREATE TABLE IF NOT EXISTS reading_sessions (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  book_id INTEGER REFERENCES books (id) ON DELETE SET NULL,
  book_title TEXT NOT NULL,
  started_at INTEGER NOT NULL,
  ended_at INTEGER,
  seconds INTEGER NOT NULL CHECK (seconds >= 0),
  sections INTEGER NOT NULL CHECK (sections > 0)
);

CREATE INDEX IF NOT EXISTS reading_sessions_by_owner ON reading_sessions (user_id, started_at);

CREATE TABLE IF NOT EXISTS password_resets (
  user_id INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
  digest TEXT NOT NULL,
  issued_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  attempts_left INTEGER NOT NULL CHECK (attempts_left >= 0)
);

CREATE TABLE IF NOT EXISTS ai_history (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('chat', 'analysis', 'selection')),
  request TEXT NOT NULL,
  response TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ai_history_by_user ON ai_history(user_id, id);

CREATE TABLE IF NOT EXISTS chat_context (
  message_id INTEGER PRIMARY KEY REFERENCES ai_history(id) ON DELETE CASCADE,
  book_id INTEGER REFERENCES books(id) ON DELETE SET NULL,
  image BLOB
);

CREATE TABLE IF NOT EXISTS book_notes (
  note_id INTEGER PRIMARY KEY REFERENCES notebooks(id) ON DELETE CASCADE,
  book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  section INTEGER,
  char_offset INTEGER,
  quote TEXT
);

CREATE TABLE IF NOT EXISTS reader_locations (
  book_id INTEGER PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
  section INTEGER NOT NULL,
  char_offset INTEGER NOT NULL,
  page INTEGER NOT NULL,
  pages INTEGER NOT NULL,
  chapters INTEGER NOT NULL
);
