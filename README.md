# JMRL New Arrivals

A Cloudflare Workers application that automatically scrapes monthly new arrivals from the Jefferson-Madison Regional Library (JMRL) website and stores them in a cloud database.

## Overview

This serverless application runs on the 1st of each month, collecting hundreds of newly added books across 10 genres from the library website. It extracts full metadata including titles, authors, ISBNs, cover images, and detailed summaries, storing a deduplicated snapshot in a cloud database.

**Key Features:**
- Fully automated monthly execution via cron triggers
- Scrapes 10 genre-based book lists (fiction, non-fiction, teen, children's, etc.)
- Enriches data with MARCXML library metadata (ISBNs, full summaries)
- Stores unique books globally (first occurrence only, no duplicates)
- Serverless architecture with zero external dependencies
- Built on Cloudflare's edge computing platform

## Architecture

The system is built as a Cloudflare Worker written in Python, executing in 3 distinct stages:

### Stage 1: List Page Scraping
Fetches 10 predefined genre list URLs in batches, extracting book metadata from HTML:
- **Input:** Genre list URLs (e.g., `/List?PageSize=100&DisplayType=full&Category=adultfiction`)
- **Processing:** Regex parsing of `<blockquote>` HTML blocks
- **Extracts:** Title, author, cover image URL, book detail URL, genre
- **Output:** Several hundred raw book entries
- **Deduplication:** Reduces to hundreds of unique books by book_id

### Stage 2: Detail Page Fetching
Enriches each book with detailed metadata from MARCXML exports:
- **Input:** Unique book detail URLs
- **Processing:** Fetches `/Export?style=MARCXML` endpoint for each book
- **Parses:** MARC field 520 (summary) and field 020 (ISBN)
- **Rate limiting:** Batches of 10 with 1.5s delays
- **Success rate:** High success rate for both ISBN and summary extraction

### Stage 3: Database Persistence
Batch inserts books into Cloudflare D1 SQLite database:
- **Processing:** 100-book batch inserts (D1 query size limit)
- **Idempotency:** `INSERT ... ON CONFLICT DO NOTHING` ensures safe reruns
- **Run tracking:** Records execution status, timestamps, and errors

### Execution Flow

```
┌─────────────────────────────────────────────────────────────┐
│  Monthly Cron Trigger                                       │
└────────────────────┬────────────────────────────────────────┘
                     │
                     ▼
          ┌──────────────────────┐
          │  Stage 1: Scrape     │
          │  10 Genre Lists      │
          │  → Hundreds of books │
          └──────────┬───────────┘
                     │
                     ▼
          ┌──────────────────────┐
          │  Stage 2: Fetch      │
          │  MARCXML Details     │
          │  → Enrich metadata   │
          └──────────┬───────────┘
                     │
                     ▼
          ┌──────────────────────┐
          │  Stage 3: Persist    │
          │  to D1 Database      │
          │  → Deduplicate       │
          └──────────────────────┘
```

**Total execution time:** Under 2 minutes (well within the Cloudflare Worker CPU time limit)

## Technology Stack

### Cloudflare Workers
The application runs on Cloudflare Workers, a serverless execution environment that runs code at the edge across Cloudflare's global network. Key characteristics:

- **Python runtime:** Uses Cloudflare's Python Workers implementation with the `@handler` decorator
- **Edge computing:** Code executes close to users for low latency
- **Scheduled triggers:** Native cron support for automated monthly execution
- **Resource limits:** 100-second CPU time limit (application completes well within this)
- **Zero cold starts:** Workers are always ready to execute

### Cloudflare D1
Data persistence is handled by D1, Cloudflare's distributed SQLite database service:

- **SQLite-based:** Familiar SQL interface with full relational database capabilities
- **Edge storage:** Data stored across Cloudflare's global network
- **Query limits:** 100-parameter limit per query (handled via batch inserts)
- **Schema migrations:** Version-controlled migrations via Wrangler CLI
- **ACID compliance:** Full transactional support for data integrity

### Additional Technologies
- **Language:** Python 3 (standard library only)
- **Deployment:** Wrangler CLI for infrastructure management
- **Version control:** Git with migration-based schema evolution

**No external dependencies** - Uses only Python stdlib and Cloudflare native APIs for maximum reliability and minimal overhead.

## Project Structure

```
JMRL-new-arrivals/
├── src/
│   └── index.py                    # Main Python Worker (3-stage pipeline)
├── migrations/                     # Database schema migrations
└── wrangler.toml                   # Cloudflare configuration
```

## Design Principles

1. **Idempotency:** Safe to rerun without creating duplicates
2. **Simplicity:** No external dependencies, minimal infrastructure
3. **Efficiency:** Optimized for serverless execution constraints
4. **Reliability:** Comprehensive error tracking and status monitoring
5. **Uniqueness:** One entry per book globally, preserving first occurrence

## Future Enhancements

- Web interface for browsing collected books

- Email notifications for interesting new arrivals

- Genre-based filtering and search

- Historical tracking of book availability

- Additional MARCXML field extraction (publisher, publish date, subjects)

  
