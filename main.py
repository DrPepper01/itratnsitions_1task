import os
import re
import json
import logging
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv
from decimal import Decimal

# --- CONFIGURATION ---
# Setup logging to see exactly what is happening
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

load_dotenv()

class BookIngestor:
    def __init__(self):
        self.db_config = {
            "dbname": os.getenv("DB_NAME", "library_db"),
            "user": os.getenv("DB_USER", "postgres"),
            "password": os.getenv("DB_PASSWORD", "secret"),
            "host": os.getenv("DB_HOST", "localhost"),
            "port": os.getenv("DB_PORT", "5432")
        }
        self.input_file = "task1_d.json"
        self.conn = None

    def connect_db(self):
        """Connect to PostgreSQL."""
        try:
            self.conn = psycopg2.connect(**self.db_config)
            self.conn.autocommit = False 
            logger.info("Database connection established.")
        except Exception as e:
            logger.error(f"Failed to connect to DB: {e}")
            raise

    def setup_schema(self):
        """
        Creates the necessary tables and the CRITICAL currency conversion function.
        """
        logger.info("Setting up Database Schema and Functions...")
        with self.conn.cursor() as cur:
            # 1. Cleanup
            cur.execute("DROP TABLE IF EXISTS books_summary;")
            cur.execute("DROP TABLE IF EXISTS books_raw;")
            
            # 2. Create Raw Data Table (Staging)
            # id is NUMERIC because values in JSON are too big for standard integer
            cur.execute("""
                CREATE TABLE books_raw (
                    id NUMERIC PRIMARY KEY,
                    title TEXT,
                    author TEXT,
                    genre TEXT,
                    publisher TEXT,
                    publication_year INTEGER,
                    price_raw TEXT
                );
            """)
            
            # 3. Create Conversion Function (Business Logic)
            # This function enforces the rule: €1 = $1.2
            cur.execute("""
                CREATE OR REPLACE FUNCTION convert_price_to_usd(price_text TEXT) 
                RETURNS NUMERIC AS $$
                BEGIN
                    -- If price is in Euros (€)
                    IF price_text LIKE '€%%' THEN
                        -- Remove symbol, convert to number, MULTIPLY BY 1.2
                        RETURN CAST(SUBSTRING(price_text FROM 2) AS NUMERIC) * 1.2;
                    
                    -- If price is in Dollars ($)
                    ELSIF price_text LIKE '$%%' THEN
                        -- Just remove symbol, value stays same
                        RETURN CAST(SUBSTRING(price_text FROM 2) AS NUMERIC);
                    
                    ELSE
                        RETURN 0;
                    END IF;
                END;
                $$ LANGUAGE plpgsql;
            """)
            
        self.conn.commit()
        logger.info("Schema created. Logic 'Euro * 1.2' applied in SQL function.")

    def parse_and_load(self):
        """Parses the Ruby-hash file and loads it into DB."""
        logger.info(f"Reading {self.input_file}...")
        
        with open(self.input_file, 'r', encoding='utf-8') as f:
            raw_content = f.read()

        # Fix Ruby syntax to JSON syntax
        json_content = re.sub(r':(\w+)=>', r'"\1":', raw_content)
        data = json.loads(json_content)
        
        logger.info(f"Parsed {len(data)} records from file.")

        # Insert into DB
        insert_query = """
            INSERT INTO books_raw (id, title, author, genre, publisher, publication_year, price_raw)
            VALUES %s
        """
        values = [
            (d.get('id'), d.get('title'), d.get('author'), d.get('genre'), 
             d.get('publisher'), d.get('year'), d.get('price'))
            for d in data
        ]

        with self.conn.cursor() as cur:
            execute_values(cur, insert_query, values)
            cur.execute("SELECT COUNT(*) FROM books_raw;")
            count = cur.fetchone()[0]
            logger.info(f"Successfully inserted {count} rows into 'books_raw'.")
        
        self.conn.commit()

    def create_summary_report(self):
        """Creates the final report table using the SQL conversion function."""
        logger.info("Building Summary Table with Currency Conversion...")
        with self.conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE books_summary AS
                SELECT 
                    publication_year,
                    COUNT(*) AS book_count,
                    -- We use ROUND to 2 decimal places (cents)
                    ROUND(AVG(convert_price_to_usd(price_raw)), 2) AS average_price
                FROM books_raw
                GROUP BY publication_year
                ORDER BY publication_year DESC;
            """)
        self.conn.commit()
        logger.info("Summary table created successfully.")

    def run(self):
        try:
            self.connect_db()
            self.setup_schema()
            self.parse_and_load()
            self.create_summary_report()
        except Exception as e:
            logger.error(f"Pipeline failed: {e}")
        finally:
            if self.conn: self.conn.close()

if __name__ == "__main__":
    ingestor = BookIngestor()
    ingestor.run()