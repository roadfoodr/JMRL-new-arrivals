-- Migration: Change primary key from (run_month, book_id) to just book_id
-- This ensures each book appears only once, keeping first occurrence

-- Create new table with updated schema
CREATE TABLE snapshot_books_new (
    book_id TEXT PRIMARY KEY,
    run_month TEXT NOT NULL,
    book_url TEXT NOT NULL,
    source_url TEXT NOT NULL,
    genre TEXT,
    book_title TEXT,
    book_author TEXT,
    book_summary TEXT,
    isbn TEXT,
    cover_image_url TEXT,
    marcxml TEXT,
    ingested_at TEXT NOT NULL
);

-- Copy existing data (if any) - keeps first occurrence per book_id
INSERT INTO snapshot_books_new
SELECT
    book_id,
    MIN(run_month) as run_month,
    book_url,
    source_url,
    genre,
    book_title,
    book_author,
    book_summary,
    isbn,
    cover_image_url,
    marcxml,
    MIN(ingested_at) as ingested_at
FROM snapshot_books
GROUP BY book_id;

-- Drop old table
DROP TABLE snapshot_books;

-- Rename new table
ALTER TABLE snapshot_books_new RENAME TO snapshot_books;

-- Create index on run_month for efficient queries
CREATE INDEX idx_snapshot_books_run_month ON snapshot_books(run_month);
