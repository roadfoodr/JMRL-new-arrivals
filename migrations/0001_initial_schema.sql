-- Initial schema for monthly book snapshot system
-- Created: 2026-01-31

-- Table: snapshot_books
-- Stores one row per book per month snapshot
CREATE TABLE IF NOT EXISTS snapshot_books (
    run_month TEXT NOT NULL,
    book_id TEXT NOT NULL,
    book_url TEXT NOT NULL,
    source_url TEXT NOT NULL,
    book_title TEXT NOT NULL,
    book_author TEXT NOT NULL,
    book_summary TEXT NOT NULL,
    isbn TEXT NOT NULL,
    cover_image_url TEXT,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (run_month, book_id)
);

-- Table: runs
-- Tracks monthly execution status
CREATE TABLE IF NOT EXISTS runs (
    run_month TEXT NOT NULL PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('started', 'success', 'error')),
    error TEXT
);
