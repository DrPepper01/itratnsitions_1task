import pytest
import psycopg2
import os
import re
import json
from decimal import Decimal, ROUND_HALF_UP
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

DB_CONFIG = {
    "dbname": os.getenv("DB_NAME", "library_db"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", "secret"),
    "host": os.getenv("DB_HOST", "localhost"),
    "port": os.getenv("DB_PORT", "5432")
}

INPUT_FILE = "task1_d.json"

@pytest.fixture(scope="module")
def db_cursor():
    """Establishes a database connection for testing."""
    conn = psycopg2.connect(**DB_CONFIG)
    cursor = conn.cursor()
    yield cursor
    conn.close()

@pytest.fixture(scope="module")
def raw_file_data():
    """Reads the source file once for verification purposes."""
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        content = f.read()
    # Parse Ruby-hash format
    json_content = re.sub(r':(\w+)=>', r'"\1":', content)
    return json.loads(json_content)


# --- TEST 1: Business Logic Verification (SQL Function Unit Test) ---
def test_sql_currency_conversion_function(db_cursor):
    """
    Verifies the SQL function 'convert_price_to_usd' in isolation.
    This ensures that the mathematical logic within the DB works correctly.
    """
    test_cases = [
        ("€100.00", 120.00),  # 100 Euro * 1.2 = 120 USD
        ("$100.00", 100.00),  # 100 USD = 100 USD
        ("€50.00", 60.00),    # 50 Euro * 1.2 = 60 USD
        ("$0.00", 0.00)       # Edge case
    ]
    
    print("\n--- 1. Testing SQL Logic Function ---")
    for input_price, expected in test_cases:
        db_cursor.execute("SELECT convert_price_to_usd(%s)", (input_price,))
        result = float(db_cursor.fetchone()[0])
        
        print(f"Input: {input_price} -> SQL Result: {result} (Expected: {expected})")
        assert result == expected, f"SQL Logic Error! {input_price} should be {expected}"
    print("✅ SQL Function works correctly.")


# --- TEST 2: Data Integrity ---
def test_row_counts_match(db_cursor, raw_file_data):
    """
    Verifies that no data was lost during ingestion.
    The record count in the file must match the row count in the 'books_raw' table.
    """
    print("\n--- 2. Testing Data Integrity ---")
    
    # 1. Count records in file
    file_count = len(raw_file_data)
    
    # 2. Count rows in DB
    db_cursor.execute("SELECT COUNT(*) FROM books_raw;")
    db_count = db_cursor.fetchone()[0]
    
    print(f"File records: {file_count} | DB records: {db_count}")
    
    assert file_count == db_count, f"Data loss detected! File has {file_count}, DB has {db_count}"
    print("✅ Row counts match perfectly.")


# --- TEST 3: Aggregation Verification (Cross-Check) ---
def test_aggregation_accuracy(db_cursor):
    """
    The comprehensive validation test.
    We pick a specific year (e.g., 2005).
    1. Calculate the average price manually in Python (fetching raw data).
    2. Compare it with the pre-calculated value in 'books_summary'.
    This proves that GROUP BY and AVG logic works as expected.
    """
    TEST_YEAR = 2005
    print(f"\n--- 3. Verifying Aggregation Logic for Year {TEST_YEAR} ---")
    
    # 1. Get result from DB (from Summary table)
    db_cursor.execute("""
        SELECT average_price 
        FROM books_summary 
        WHERE publication_year = %s
    """, (TEST_YEAR,))
    summary_row = db_cursor.fetchone()
    
    if not summary_row:
        pytest.skip(f"No data for year {TEST_YEAR}")
        
    db_avg_price = Decimal(summary_row[0])
    
    # 2. Fetch "raw" data for this year and calculate using Python
    db_cursor.execute("""
        SELECT price_raw 
        FROM books_raw 
        WHERE publication_year = %s
    """, (TEST_YEAR,))
    raw_rows = db_cursor.fetchall()
    
    total_usd = Decimal(0)
    count = 0
    
    for (price_str,) in raw_rows:
        # Emulate the same logic in Python
        if price_str.startswith('€'):
            val = Decimal(price_str[1:]) * Decimal('1.2')
        elif price_str.startswith('$'):
            val = Decimal(price_str[1:])
        else:
            val = Decimal(0)
        
        total_usd += val
        count += 1
    
    # Calculate average in Python
    python_avg = (total_usd / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    
    print(f"DB Summary says: ${db_avg_price}")
    print(f"Python calculated: ${python_avg} (from {count} raw records)")
    
    # Compare (allowing for a tiny rounding error between DB and Python, though they usually match)
    assert abs(db_avg_price - python_avg) < Decimal('0.02'), \
        f"Mismatch! DB: {db_avg_price}, Python: {python_avg}"
        
    print("✅ Math matches! Aggregation is correct.")