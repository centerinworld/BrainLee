DROP TRIGGER IF EXISTS financial_confirmed_lock_guard ON financial_data;
DROP FUNCTION IF EXISTS financial_confirmed_lock_guard();
DROP TABLE IF EXISTS financial_write_protection_log;
DROP TABLE IF EXISTS financial_confirmed_lock;
