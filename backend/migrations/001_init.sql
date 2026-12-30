CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, task TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL, duration_ms REAL, result_json TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS traces (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
  timestamp TEXT NOT NULL, event TEXT NOT NULL, details_json TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES runs(id)
);
CREATE TABLE IF NOT EXISTS benchmark_cases (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
  prompt_index INTEGER NOT NULL, provider TEXT NOT NULL, latency_ms REAL,
  input_tokens INTEGER, output_tokens INTEGER, tokens_per_second REAL,
  quality_pass INTEGER, cost_usd REAL, status TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES runs(id)
);
