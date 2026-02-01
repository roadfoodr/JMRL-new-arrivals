from workers import handler
from js import fetch
from datetime import datetime, timezone
import re
import asyncio
import json

# =============================================================================
# Configuration
# =============================================================================

LIST_PAGE_URLS = [
    "https://www.jmrl.org/new-and-featured-book-lists?genre=adultfiction&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=adultnonfiction&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=teenfiction&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=teennonfiction&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=kidsfiction&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=kidsnonfiction&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=biographies&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=adultmystery&days=30",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=adultsff&days=60",
    "https://www.jmrl.org/new-and-featured-book-lists?genre=adultwestern&days=180",
]

# Rate limiting configuration
BATCH_SIZE = 3
BATCH_DELAY_SECONDS = 1.0

# Detail page fetching configuration
DETAIL_BATCH_SIZE = 10
DETAIL_BATCH_DELAY = 1.5

# =============================================================================
# Helper Functions
# =============================================================================

def extract_book_id(url: str) -> str | None:
    """Extract numeric book ID from a JMRL record URL.

    Args:
        url: URL like https://hestia.jmrl.org/findit/Record/1324053

    Returns:
        The book ID as a string (e.g., "1324053"), or None if not found.
    """
    match = re.search(r'/Record/(\d+)', url)
    return match.group(1) if match else None


def extract_genre(source_url: str) -> str | None:
    """Extract genre from a JMRL list page URL.

    Args:
        source_url: URL like https://www.jmrl.org/new-and-featured-book-lists?genre=adultfiction&days=30

    Returns:
        The genre as a string (e.g., "adultfiction"), or None if not found.
    """
    match = re.search(r'[?&]genre=([^&]+)', source_url)
    return match.group(1) if match else None


def parse_list_page(html: str, source_url: str) -> list[dict]:
    """Parse a JMRL list page HTML and extract book metadata.
    
    Args:
        html: Raw HTML content of the list page.
        source_url: The URL of the list page (for tracking source).
        
    Returns:
        List of book dictionaries with metadata.
    """
    books = []
    
    # Find all booklistitem blocks
    booklistitem_pattern = r'<blockquote class="media booklistitem">(.*?)</blockquote>'
    blocks = re.findall(booklistitem_pattern, html, re.DOTALL)
    
    # Extract genre from source_url once for this page
    genre = extract_genre(source_url)

    for block in blocks:
        book = {"source_url": source_url, "genre": genre}
        
        # Extract book URL from btn-primary link
        url_pattern = r'<a[^>]*href="(https://hestia\.jmrl\.org/findit/Record/\d+)"[^>]*class="btn btn-primary"'
        # Also try reversed attribute order
        url_pattern_alt = r'<a[^>]*class="btn btn-primary"[^>]*href="(https://hestia\.jmrl\.org/findit/Record/\d+)"'
        
        url_match = re.search(url_pattern, block) or re.search(url_pattern_alt, block)
        if not url_match:
            # Try a more permissive pattern - just find the Record URL
            url_pattern_simple = r'href="(https://hestia\.jmrl\.org/findit/Record/\d+)"'
            url_match = re.search(url_pattern_simple, block)
        
        if url_match:
            base_url = url_match.group(1)
            book["book_url"] = f"{base_url}/Export?style=MARCXML"
            book["book_id"] = extract_book_id(base_url)
        else:
            # Skip this block if we can't find a URL
            continue
        
        # Extract cover image URL
        cover_pattern = r'<img[^>]*src="(https://hestia\.jmrl\.org/findit/Cover/Show[^"]+)"'
        cover_match = re.search(cover_pattern, block)
        if cover_match:
            # Unescape HTML entities in the URL
            cover_url = cover_match.group(1).replace("&amp;", "&")
            book["cover_image_url"] = cover_url
        else:
            book["cover_image_url"] = None
        
        # Extract title (text before <br> in h3)
        title_pattern = r'<h3[^>]*class="media-heading"[^>]*>(.*?)<br'
        title_match = re.search(title_pattern, block, re.DOTALL | re.IGNORECASE)
        if title_match:
            # Clean up the title - remove HTML tags and extra whitespace
            title = re.sub(r'<[^>]+>', '', title_match.group(1))
            title = ' '.join(title.split()).strip()
            book["title"] = title
        else:
            book["title"] = None
        
        # Extract author (text inside <small> tag)
        author_pattern = r'<small>\s*(.*?)\s*</small>'
        author_match = re.search(author_pattern, block, re.DOTALL)
        if author_match:
            # Clean up the author - remove HTML tags and extra whitespace
            author = re.sub(r'<[^>]+>', '', author_match.group(1))
            author = ' '.join(author.split()).strip()
            book["author"] = author
        else:
            book["author"] = None
        
        # Only add if we have a valid book_id
        if book.get("book_id"):
            books.append(book)
    
    return books


def parse_detail_page(marcxml: str, book_id: str) -> dict:
    """Parse MARCXML to extract summary and ISBN.

    Args:
        marcxml: Raw MARCXML content from /Export?style=MARCXML.
        book_id: The book ID (for logging purposes).

    Returns:
        Dictionary with 'summary' and 'isbn' keys (values may be None).
    """
    result = {"summary": None, "isbn": None}

    # Extract summary from MARC field 520, subfield 'a'
    summary_pattern = r'<datafield tag="520"[^>]*>.*?<subfield code="a">([^<]+)</subfield>'
    match = re.search(summary_pattern, marcxml, re.DOTALL)
    if match:
        summary = match.group(1)
        # Unescape XML entities
        summary = summary.replace('&quot;', '"').replace('&apos;', "'")
        summary = summary.replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
        # Remove trailing "--" and source attribution
        summary = re.sub(r'--\s*$', '', summary).strip()
        # Normalize whitespace
        summary = ' '.join(summary.split())
        result["summary"] = summary if summary else None

    # Extract ISBN from MARC field 020, subfield 'a' (prefer 13-digit)
    isbn_pattern = r'<datafield tag="020"[^>]*>.*?<subfield code="a">(\d+)'
    matches = re.findall(isbn_pattern, marcxml, re.DOTALL)
    if matches:
        # Prefer 13-digit ISBN, fallback to 10-digit
        isbn_13 = next((isbn for isbn in matches if len(isbn) == 13), None)
        isbn_10 = next((isbn for isbn in matches if len(isbn) == 10), None)
        result["isbn"] = isbn_13 or isbn_10

    return result


async def fetch_with_retry(url: str, retries: int = 2) -> str | None:
    """Fetch a URL with retry logic.
    
    Args:
        url: The URL to fetch.
        retries: Number of retry attempts on failure.
        
    Returns:
        HTML content as string, or None if all attempts failed.
    """
    for attempt in range(retries + 1):
        try:
            response = await fetch(url)
            if response.status == 200:
                html = await response.text()
                return html
            else:
                print(f"[WARNING] HTTP {response.status} for {url} (attempt {attempt + 1}/{retries + 1})")
        except Exception as e:
            print(f"[WARNING] Fetch error for {url}: {e} (attempt {attempt + 1}/{retries + 1})")
        
        # Wait before retry (if not the last attempt)
        if attempt < retries:
            await asyncio.sleep(0.5)
    
    return None


async def fetch_list_pages() -> tuple[dict[str, dict], list[str]]:
    """Fetch all list pages and extract book metadata.
    
    Returns:
        Tuple of:
        - books: Dictionary keyed by book_id with book metadata (deduplicated)
        - errors: List of error messages for failed pages
    """
    books = {}
    errors = []
    total_extracted = 0
    pages_succeeded = 0
    
    # Fetch pages in batches with delays
    for i in range(0, len(LIST_PAGE_URLS), BATCH_SIZE):
        batch_urls = LIST_PAGE_URLS[i:i + BATCH_SIZE]
        batch_num = (i // BATCH_SIZE) + 1
        total_batches = (len(LIST_PAGE_URLS) + BATCH_SIZE - 1) // BATCH_SIZE
        
        print(f"[STAGE 3] Fetching batch {batch_num}/{total_batches}...")
        
        # Fetch batch concurrently
        fetch_tasks = [fetch_with_retry(url) for url in batch_urls]
        results = await asyncio.gather(*fetch_tasks)
        
        # Process results
        for url, html in zip(batch_urls, results):
            if html:
                page_books = parse_list_page(html, url)
                pages_succeeded += 1
                total_extracted += len(page_books)
                
                # Add to dictionary (deduplicates by book_id)
                for book in page_books:
                    book_id = book["book_id"]
                    if book_id not in books:
                        books[book_id] = book
                
                print(f"[STAGE 3] Parsed {len(page_books)} books from {url.split('genre=')[1].split('&')[0]}")
            else:
                error_msg = f"Failed to fetch: {url}"
                errors.append(error_msg)
                print(f"[ERROR] {error_msg}")
        
        # Delay before next batch (if not the last batch)
        if i + BATCH_SIZE < len(LIST_PAGE_URLS):
            await asyncio.sleep(BATCH_DELAY_SECONDS)
    
    print(f"[STAGE 3] Summary: {pages_succeeded}/{len(LIST_PAGE_URLS)} pages fetched, "
          f"{total_extracted} books extracted, {len(books)} unique after deduplication")
    
    return books, errors


async def fetch_detail_pages(books: dict[str, dict]) -> tuple[dict[str, dict], list[str]]:
    """Fetch detail pages for all books and extract summary/ISBN.
    
    Args:
        books: Dictionary of books from Stage 3.
        
    Returns:
        Tuple of (enriched_books, errors)
    """
    errors = []
    pages_succeeded = 0
    book_items = list(books.items())
    
    # Process in batches
    for i in range(0, len(book_items), DETAIL_BATCH_SIZE):
        batch = book_items[i:i + DETAIL_BATCH_SIZE]
        batch_num = (i // DETAIL_BATCH_SIZE) + 1
        total_batches = (len(book_items) + DETAIL_BATCH_SIZE - 1) // DETAIL_BATCH_SIZE
        
        print(f"[STAGE 4] Fetching detail batch {batch_num}/{total_batches}...")
        
        # Fetch batch concurrently
        fetch_tasks = [fetch_with_retry(book["book_url"]) for _, book in batch]
        results = await asyncio.gather(*fetch_tasks)
        
        # Process results
        for (book_id, book), marcxml in zip(batch, results):
            if marcxml:
                detail_data = parse_detail_page(marcxml, book_id)
                book["summary"] = detail_data["summary"]
                book["isbn"] = detail_data["isbn"]
                book["marcxml"] = marcxml
                pages_succeeded += 1
            else:
                error_msg = f"Failed to fetch detail for book_id: {book_id}"
                errors.append(error_msg)
                book["summary"] = None
                book["isbn"] = None
                book["marcxml"] = None
        
        # Delay before next batch (if not the last batch)
        if i + DETAIL_BATCH_SIZE < len(book_items):
            await asyncio.sleep(DETAIL_BATCH_DELAY)
    
    # Count extraction success
    with_summary = sum(1 for b in books.values() if b.get("summary"))
    with_isbn = sum(1 for b in books.values() if b.get("isbn"))
    
    print(f"[STAGE 4] Summary: {pages_succeeded}/{len(books)} pages fetched, "
          f"{with_summary} with summary, {with_isbn} with ISBN")
    
    return books, errors


# =============================================================================
# Stage 5: Database Persistence
# =============================================================================

async def insert_run_start(env, run_month: str) -> None:
    """Insert a new row into runs table to mark the beginning of execution.

    Args:
        env: Worker environment with DB binding.
        run_month: Current month in YYYY-MM format.
    """
    started_at = datetime.now(timezone.utc).isoformat()

    sql = """
        INSERT OR REPLACE INTO runs (run_month, started_at, status, finished_at, error)
        VALUES (?, ?, 'started', NULL, NULL)
    """

    try:
        await env.DB.prepare(sql).bind(run_month, started_at).run()
        print(f"[DB] Run started for {run_month}")
    except Exception as e:
        print(f"[ERROR] Failed to insert run start: {e}")
        raise


async def update_run_status(env, run_month: str, status: str, errors: list[str]) -> None:
    """Update the runs table row with final status.

    Args:
        env: Worker environment with DB binding.
        run_month: Current month in YYYY-MM format.
        status: 'success' or 'error'.
        errors: List of error messages (empty for success).
    """
    finished_at = datetime.now(timezone.utc).isoformat()
    error_json = json.dumps(errors) if errors else ""

    sql = """
        UPDATE runs
        SET status = ?, finished_at = ?, error = ?
        WHERE run_month = ?
    """

    try:
        await env.DB.prepare(sql).bind(status, finished_at, error_json, run_month).run()
        print(f"[DB] Run completed with status: {status}")
    except Exception as e:
        print(f"[ERROR] Failed to update run status: {e}")
        raise


async def persist_books(env, run_month: str, ingested_at: str, books: dict[str, dict]) -> int:
    """Persist all books to snapshot_books table using batch upsert.

    Args:
        env: Worker environment with DB binding.
        run_month: Current month in YYYY-MM format.
        ingested_at: UTC timestamp for ingestion.
        books: Dictionary of books keyed by book_id.

    Returns:
        Total count of books persisted.
    """
    if not books:
        print("[DB] No books to persist")
        return 0

    # SQL for batch upsert
    upsert_sql = """
        INSERT INTO snapshot_books (
            run_month, book_id, book_url, source_url, genre,
            book_title, book_author, book_summary, isbn,
            cover_image_url, marcxml, ingested_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (run_month, book_id) DO UPDATE SET
            book_url = excluded.book_url,
            source_url = excluded.source_url,
            genre = excluded.genre,
            book_title = excluded.book_title,
            book_author = excluded.book_author,
            book_summary = excluded.book_summary,
            isbn = excluded.isbn,
            cover_image_url = excluded.cover_image_url,
            marcxml = excluded.marcxml,
            ingested_at = excluded.ingested_at
    """

    # Split books into batches of 100 (D1 limit)
    book_list = list(books.items())
    batch_size = 100
    total_batches = (len(book_list) + batch_size - 1) // batch_size

    print(f"[STAGE 5] Persisting {len(books)} books in {total_batches} batch(es)...")

    for i in range(0, len(book_list), batch_size):
        batch = book_list[i:i + batch_size]
        batch_num = (i // batch_size) + 1

        # Execute batch using individual prepared statements
        # Note: D1 Python API doesn't support batch() with dictionaries,
        # so we need to execute statements individually
        try:
            for book_id, book in batch:
                # Convert None to empty string for D1 compatibility
                stmt = env.DB.prepare(upsert_sql).bind(
                    run_month,
                    book_id,
                    book.get("book_url") or "",
                    book.get("source_url") or "",
                    book.get("genre") or "",
                    book.get("title") or "",
                    book.get("author") or "",
                    book.get("summary") or "",
                    book.get("isbn") or "",
                    book.get("cover_image_url") or "",
                    book.get("marcxml") or "",
                    ingested_at
                )
                await stmt.run()

            print(f"[DB] Batch {batch_num}/{total_batches}: Inserted {len(batch)} books")
        except Exception as e:
            print(f"[ERROR] Batch {batch_num} failed: {e}")
            raise

    print(f"[STAGE 5] Successfully persisted {len(books)} books to D1")
    return len(books)


# =============================================================================
# Main Handler
# =============================================================================

@handler
async def on_scheduled(event, env, ctx):
    """
    Scheduled handler that runs monthly via cron trigger.
    Fetches list pages, extracts book metadata, fetches detail pages, and persists to D1.
    """
    # Compute timestamps (UTC for database)
    now_utc = datetime.now(timezone.utc)
    run_month = now_utc.strftime("%Y-%m")
    ingested_at = now_utc.isoformat()

    # ET timezone for logging (UTC-5 for EST, UTC-4 for EDT)
    from datetime import timedelta
    # Simple ET conversion (doesn't handle DST perfectly, but good enough for logs)
    now_et = now_utc - timedelta(hours=5)

    print(f"[START] Monthly scrape job triggered for {run_month}")
    print(f"[INFO] Time: {now_et.strftime('%Y-%m-%d %I:%M:%S %p')} ET ({ingested_at} UTC)")
    print(f"[INFO] Database binding available: {'DB' in dir(env)}")

    try:
        # Mark run as started in database
        await insert_run_start(env, run_month)

        # Stage 3: Fetch and parse list pages
        print(f"[STAGE 3] Starting: Fetching {len(LIST_PAGE_URLS)} list pages...")
        books, stage3_errors = await fetch_list_pages()

        print(f"[STAGE 3] Complete: {len(books)} unique books extracted")
        if stage3_errors:
            print(f"[WARNING] {len(stage3_errors)} pages failed:")
            for error in stage3_errors:
                print(f"  - {error}")

        # Stage 4: Fetch and parse book detail pages
        stage4_errors = []
        if books:
            print(f"[STAGE 4] Starting: Fetching detail pages for {len(books)} books...")
            books, stage4_errors = await fetch_detail_pages(books)

            # Count extraction success
            with_summary = sum(1 for b in books.values() if b.get("summary"))
            with_isbn = sum(1 for b in books.values() if b.get("isbn"))
            print(f"[STAGE 4] Complete: {with_summary} with summary, {with_isbn} with ISBN")

            if stage4_errors:
                print(f"[WARNING] {len(stage4_errors)} detail pages failed")
        else:
            print(f"[STAGE 4] Skipped: No books to fetch")

        # Stage 5: Persist snapshot to D1
        if books:
            print(f"[STAGE 5] Starting: Persisting {len(books)} books to D1...")
            persisted_count = await persist_books(env, run_month, ingested_at, books)
            print(f"[STAGE 5] Complete: Successfully persisted {persisted_count} books")
        else:
            print(f"[STAGE 5] Skipped: No books to persist")

        # Combine all errors
        all_errors = stage3_errors + stage4_errors

        # Mark run as complete
        status = 'error' if all_errors else 'success'
        await update_run_status(env, run_month, status, all_errors)

        end_time_et = datetime.now(timezone.utc) - timedelta(hours=5)
        print(f"[COMPLETE] Monthly run finished for {run_month} with status: {status}")
        print(f"[INFO] Completed at: {end_time_et.strftime('%Y-%m-%d %I:%M:%S %p')} ET")

    except Exception as e:
        # Handle catastrophic failures
        print(f"[ERROR] Run failed with exception: {str(e)}")
        try:
            await update_run_status(env, run_month, 'error', [f"Catastrophic failure: {str(e)}"])
        except:
            print(f"[ERROR] Failed to update run status after exception")
        raise
