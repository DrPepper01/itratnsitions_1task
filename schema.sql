-- 1. Clean up previous tables if they exist (Idempotency)
DROP TABLE IF EXISTS books_summary;
DROP TABLE IF EXISTS books_raw;
DROP FUNCTION IF EXISTS convert_price_to_usd;

-- 2. Create the Staging Table (Raw Data)
-- Note: We use TEXT for price because it contains symbols '$' and '€'
CREATE TABLE books_raw (
    id BIGINT PRIMARY KEY,
    title TEXT,
    author TEXT,
    genre TEXT,
    publisher TEXT,
    publication_year INTEGER,
    price_raw TEXT
);

-- 3. Create a Stored Function for Currency Conversion
-- Logic: Accepts text string, detects currency, converts Euro to USD (1.2 rate), returns Numeric.
CREATE OR REPLACE FUNCTION convert_price_to_usd(price_text TEXT) 
RETURNS NUMERIC AS $$
BEGIN
    -- Check if price represents Euros
    IF price_text LIKE '€%' THEN
        -- Strip symbol, cast to numeric, multiply by 1.2
        RETURN CAST(SUBSTRING(price_text FROM 2) AS NUMERIC) * 1.2;
    
    -- Check if price represents US Dollars
    ELSIF price_text LIKE '$%' THEN
        -- Strip symbol, cast to numeric
        RETURN CAST(SUBSTRING(price_text FROM 2) AS NUMERIC);
    
    -- Default case (handle potential nulls or bad formats)
    ELSE
        RETURN 0;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- 4. Create the Summary Table using ETL logic
-- We use the function created above
CREATE TABLE books_summary AS
SELECT 
    publication_year,
    COUNT(*) AS book_count,
    -- Calculate average, convert using our function, and round to cents (2 decimal places)
    ROUND(AVG(convert_price_to_usd(price_raw)), 2) AS average_price_usd
FROM 
    books_raw
GROUP BY 
    publication_year
ORDER BY 
    publication_year DESC;