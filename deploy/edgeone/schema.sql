-- Run once in the bound EdgeOne Makers PostgreSQL database's SQL editor.
-- Safe to rerun. The database already supplies anon, authenticated and
-- service_role. Never create these roles in the application or expose sk_ keys.
-- The snapshot contains the full private SQLite database, compressed with
-- zlib and encoded in standard base64. Both operations are reversible.

BEGIN;

CREATE TABLE IF NOT EXISTS public.popona_state (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    version bigint NOT NULL DEFAULT 0,
    snapshot text,
    CONSTRAINT popona_snapshot_required CHECK (
        (version = 0 AND snapshot IS NULL) OR
        (version > 0 AND snapshot IS NOT NULL AND
         octet_length(snapshot) BETWEEN 4 AND 8388608)
    )
);

INSERT INTO public.popona_state (singleton) VALUES (true)
ON CONFLICT (singleton) DO NOTHING;

-- No client policies. EdgeOne's secret key maps to the RLS-bypassing
-- service_role. If that mapping is unavailable, requests must fail.
ALTER TABLE public.popona_state ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.popona_state FROM PUBLIC, anon, authenticated;
GRANT SELECT, UPDATE (version, snapshot) ON TABLE public.popona_state TO service_role;

-- POST /rest/v1/rpc/popona_load  {}
CREATE OR REPLACE FUNCTION public.popona_load()
RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY INVOKER
SET search_path = pg_catalog
AS $load$
DECLARE
    state jsonb;
BEGIN
    IF current_user <> 'service_role' THEN
        RAISE EXCEPTION 'PopoNa service role required' USING ERRCODE = '42501';
    END IF;
    -- A missing row is an error. Only the initial row denotes a new database.
    SELECT jsonb_build_object('version', version, 'snapshot', snapshot)
      INTO STRICT state
      FROM public.popona_state WHERE singleton;
    RETURN state;
END;
$load$;

-- POST /rest/v1/rpc/popona_save  {"expected_version":0,"new_snapshot":"..."}
CREATE OR REPLACE FUNCTION public.popona_save(expected_version bigint, new_snapshot text)
RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog
AS $save$
DECLARE
    latest bigint;
BEGIN
    IF current_user <> 'service_role' THEN
        RAISE EXCEPTION 'PopoNa service role required' USING ERRCODE = '42501';
    END IF;
    IF expected_version IS NULL OR expected_version < 0 OR new_snapshot IS NULL OR
       octet_length(new_snapshot) NOT BETWEEN 4 AND 8388608 OR
       octet_length(new_snapshot) % 4 <> 0 THEN
        RAISE EXCEPTION 'Invalid PopoNa snapshot or version' USING ERRCODE = '22023';
    END IF;
    -- Reject malformed transport data before replacing a good snapshot.
    -- The Python service is responsible for SQLite validation and compression.
    IF octet_length(decode(new_snapshot, 'base64')) = 0 THEN
        RAISE EXCEPTION 'Empty PopoNa snapshot' USING ERRCODE = '22023';
    END IF;

    -- PostgreSQL rechecks the WHERE clause after waiting for a competing writer.
    UPDATE public.popona_state
       SET version = version + 1, snapshot = new_snapshot
     WHERE singleton AND version = expected_version
     RETURNING version INTO latest;
    IF FOUND THEN
        RETURN jsonb_build_object('saved', true, 'version', latest);
    END IF;
    SELECT version INTO STRICT latest FROM public.popona_state WHERE singleton;
    RETURN jsonb_build_object('saved', false, 'version', latest);
END;
$save$;

-- New PostgreSQL functions otherwise default to PUBLIC EXECUTE.
REVOKE ALL ON FUNCTION public.popona_load() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.popona_save(bigint, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.popona_load() TO service_role;
GRANT EXECUTE ON FUNCTION public.popona_save(bigint, text) TO service_role;

COMMIT;
