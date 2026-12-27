-- Financial confirmed-cell write protection.  APPLY ONLY AFTER SEPARATE REVIEW.
CREATE TABLE IF NOT EXISTS financial_confirmed_lock (
  stock_code text NOT NULL, year integer NOT NULL, quarter integer NOT NULL,
  report_type text NOT NULL, field text NOT NULL, locked_value numeric,
  fnguide_value numeric, verified_run_id text NOT NULL, locked_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (stock_code, year, quarter, report_type, field)
);
CREATE TABLE IF NOT EXISTS financial_write_protection_log (
  id bigserial PRIMARY KEY, stock_code text NOT NULL, year integer NOT NULL,
  quarter integer NOT NULL, report_type text NOT NULL, field text NOT NULL,
  existing_value numeric, attempted_value numeric, attempted_at timestamptz NOT NULL DEFAULT now(),
  application_name text, current_query text, override_ref text
);

CREATE OR REPLACE FUNCTION financial_confirmed_lock_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE l record; v_old numeric; v_new numeric; v_ref text;
BEGIN
  IF TG_OP = 'INSERT' THEN
    FOR l IN SELECT * FROM financial_confirmed_lock WHERE stock_code=NEW.stock_code AND year=NEW.year
      AND quarter=NEW.quarter AND report_type=NEW.report_type LOOP
      IF l.field='revenue' THEN v_new:=NEW.revenue; ELSIF l.field='operating_profit' THEN v_new:=NEW.operating_profit;
      ELSIF l.field='net_income' THEN v_new:=NEW.net_income; ELSIF l.field='total_equity' THEN v_new:=NEW.total_equity; END IF;
      IF (v_new IS NULL) IS DISTINCT FROM (l.locked_value IS NULL)
         OR (v_new IS NOT NULL AND abs(v_new-l.locked_value) > greatest(2000000::numeric, abs(l.locked_value)*0.005)) THEN
        v_ref := current_setting('app.confirmed_override', true);
        IF coalesce(v_ref,'') = '' THEN
          RAISE EXCEPTION 'confirmed financial cell insert blocked: %.%', NEW.stock_code, l.field USING ERRCODE='check_violation';
        END IF;
      END IF;
    END LOOP;
    RETURN NEW;
  END IF;
  FOR l IN SELECT * FROM financial_confirmed_lock WHERE stock_code=OLD.stock_code AND year=OLD.year
    AND quarter=OLD.quarter AND report_type=OLD.report_type LOOP
    IF l.field='revenue' THEN v_new:=NEW.revenue; v_old:=OLD.revenue; ELSIF l.field='operating_profit' THEN v_new:=NEW.operating_profit; v_old:=OLD.operating_profit;
    ELSIF l.field='net_income' THEN v_new:=NEW.net_income; v_old:=OLD.net_income; ELSIF l.field='total_equity' THEN v_new:=NEW.total_equity; v_old:=OLD.total_equity; END IF;
    IF (v_new IS NULL) IS DISTINCT FROM (l.locked_value IS NULL)
       OR (v_new IS NOT NULL AND abs(v_new-l.locked_value) > greatest(2000000::numeric, abs(l.locked_value)*0.005)) THEN
      v_ref := current_setting('app.confirmed_override', true);
      IF coalesce(v_ref,'') = '' THEN
        INSERT INTO financial_write_protection_log(stock_code,year,quarter,report_type,field,existing_value,attempted_value,application_name,current_query)
        VALUES(OLD.stock_code,OLD.year,OLD.quarter,OLD.report_type,l.field,v_old,v_new,current_setting('application_name',true),left(pg_stat_get_backend_activity(pg_backend_pid()),200));
        -- PL/pgSQL cannot assign a dynamic NEW field; explicit assignments are intentional.
        IF l.field='revenue' THEN NEW.revenue:=OLD.revenue; ELSIF l.field='operating_profit' THEN NEW.operating_profit:=OLD.operating_profit;
        ELSIF l.field='net_income' THEN NEW.net_income:=OLD.net_income; ELSIF l.field='total_equity' THEN NEW.total_equity:=OLD.total_equity; END IF;
      ELSE
        INSERT INTO financial_write_protection_log(stock_code,year,quarter,report_type,field,existing_value,attempted_value,application_name,current_query,override_ref)
        VALUES(OLD.stock_code,OLD.year,OLD.quarter,OLD.report_type,l.field,v_old,v_new,current_setting('application_name',true),left(pg_stat_get_backend_activity(pg_backend_pid()),200),v_ref);
      END IF;
    END IF;
  END LOOP;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS financial_confirmed_lock_guard ON financial_data;
CREATE TRIGGER financial_confirmed_lock_guard BEFORE INSERT OR UPDATE ON financial_data
FOR EACH ROW EXECUTE FUNCTION financial_confirmed_lock_guard();
