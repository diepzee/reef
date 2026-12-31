"""Private, shared admission counters for public-account foreground work."""

from reef.rls import PRINCIPAL, _function_ddl

# All helpers take identity from the transaction, never a request parameter.
CLOCK = "clock_timestamp() AT TIME ZONE 'UTC'"
LOCK = "PERFORM pg_advisory_xact_lock(231738849);"
CLEAN = """
FOR stale IN SELECT id FROM public.workload_leases WHERE expires_at<=stamp LOOP
 IF pg_try_advisory_lock(hashtextextended(stale.id::text,0)) THEN
  DELETE FROM public.workload_leases WHERE id=stale.id;
  PERFORM pg_advisory_unlock(hashtextextended(stale.id::text,0));
 END IF;
END LOOP;
DELETE FROM public.workload_events WHERE ((kind='status' AND created_at<stamp-interval '1 minute') OR (upload_at IS NULL AND created_at<date_trunc('day',stamp) AND created_at<stamp-interval '1 minute') OR greatest(created_at,upload_at)<stamp-interval '14 days')
 AND NOT EXISTS (SELECT 1 FROM public.workload_leases l WHERE l.event_id=public.workload_events.id);
"""


def _checks(upload: bool) -> str:
    """Produce explicit principal/global checks with a conservative retry time."""
    checks = []
    if upload:
        for key, where, window in (
            ("person_bytes", f"person_id={PRINCIPAL}", "14 days"),
            ("total_bytes", "true", "14 days"),
            ("total_day_bytes", "true", "day"),
        ):
            cutoff = (
                "date_trunc('day',stamp)"
                if window == "day"
                else "stamp-interval '14 days'"
            )
            retry = (
                "date_trunc('day',stamp)+interval '1 day'"
                if window == "day"
                else "max(upload_at)+interval '14 days'"
            )
            checks.append(
                f"SELECT COALESCE(sum(upload_bytes),0)+p_bytes, (p_limits->>'{key}')::bigint, {retry} FROM public.workload_events WHERE {where} AND upload_at>={cutoff} AND id<>p_id"
            )
        for key, where in (
            ("person_uploads", f"e.person_id={PRINCIPAL}"),
            ("total_uploads", "true"),
        ):
            checks.append(
                f"SELECT count(*)+1,(p_limits->>'{key}')::bigint,min(l.expires_at) FROM public.workload_leases l JOIN public.workload_events e ON e.id=l.event_id WHERE l.uploading AND {where} AND e.id<>p_id"
            )
    else:
        for key, where, window in (
            ("person_minute", f"person_id={PRINCIPAL}", "minute"),
            ("total_minute", "true", "minute"),
            ("person_day", f"person_id={PRINCIPAL}", "day"),
            ("total_day", "true", "day"),
        ):
            cutoff = (
                "date_trunc('day',stamp)"
                if window == "day"
                else "stamp-interval '1 minute'"
            )
            retry = (
                "date_trunc('day',stamp)+interval '1 day'"
                if window == "day"
                else "min(created_at)+interval '1 minute'"
            )
            checks.append(
                f"SELECT count(*)+1,(p_limits->>'{key}')::bigint,{retry} FROM public.workload_events WHERE {where} AND created_at>={cutoff} AND kind=p_kind"
            )
        for key, where in (
            ("person_active", f"e.person_id={PRINCIPAL}"),
            ("total_active", "true"),
        ):
            checks.append(
                f"SELECT count(*)+1,(p_limits->>'{key}')::bigint,min(l.expires_at) FROM public.workload_leases l JOIN public.workload_events e ON e.id=l.event_id WHERE {where} AND e.kind=p_kind"
            )
    return " UNION ALL ".join(checks)


VALIDATE = """
IF p_limits IS NULL OR EXISTS (SELECT 1 FROM jsonb_each_text(p_limits) v
 WHERE v.value !~ '^[0-9]+$' OR v.value::numeric<=0) THEN
 RAISE EXCEPTION 'Invalid workload policy'; END IF;
"""

ACQUIRE = f"""
DECLARE stamp timestamp:={CLOCK}; rid uuid; stale record; budget record; retry integer:=0;
BEGIN
 IF {PRINCIPAL} IS NULL OR NOT EXISTS(SELECT 1 FROM public.persons WHERE id={PRINCIPAL}) THEN
  RAISE EXCEPTION 'Workload principal required'; END IF;
 IF NOT EXISTS(SELECT 1 FROM public.persons WHERE id={PRINCIPAL} AND joined_open_door) THEN
  RETURN jsonb_build_object('limited',false); END IF;
 {VALIDATE}
 IF p_kind NOT IN ('work','export','status') OR p_kind IS NULL THEN RAISE EXCEPTION 'Invalid work kind'; END IF;
 IF p_kind='status' THEN
  p_limits:=p_limits || jsonb_build_object('person_minute',p_limits->'person_status_minute','total_minute',p_limits->'total_status_minute',
   'person_day',1000000000,'total_day',1000000000,
   'person_active',p_limits->'person_status_active','total_active',p_limits->'total_status_active');
 END IF;
 IF p_kind='export' THEN
  p_limits:=p_limits || jsonb_build_object('person_minute',100000,'total_minute',100000,
   'person_day',p_limits->'person_exports','total_day',p_limits->'total_exports',
   'person_active',p_limits->'person_export_active','total_active',p_limits->'total_export_active');
 END IF;
 {LOCK}
 stamp:={CLOCK};
 {CLEAN}
 FOR budget IN {_checks(False)} LOOP
  IF budget.column2 IS NULL THEN RAISE EXCEPTION 'Incomplete workload policy'; END IF;
  IF budget.column1>budget.column2 THEN
   retry:=greatest(retry,1,ceil(extract(epoch FROM budget.column3-stamp))::integer);
  END IF;
 END LOOP;
 IF retry>0 THEN RETURN jsonb_build_object('retry_after',retry); END IF;
 rid:=gen_random_uuid();
 PERFORM pg_advisory_lock(hashtextextended(rid::text,0));
 INSERT INTO public.workload_events(id,person_id,kind,created_at,upload_bytes) VALUES(rid,{PRINCIPAL},p_kind,stamp,0);
 INSERT INTO public.workload_leases(id,event_id,expires_at,uploading)
 VALUES(rid,rid,stamp+make_interval(secs=>(p_limits->>'seconds')::integer+30),false);
 RETURN jsonb_build_object('limited',true,'id',rid);
END
"""
# Give UNION expressions stable field names for PL/pgSQL.
ACQUIRE = ACQUIRE.replace("FOR budget IN ", "FOR budget IN SELECT * FROM (").replace(
    " LOOP\n  IF budget.column2",
    ") AS limits(column1,column2,column3) LOOP\n  IF budget.column2",
)

UPLOAD = f"""
DECLARE stamp timestamp:={CLOCK}; stale record; budget record; retry integer:=0;
BEGIN
 {VALIDATE}
 IF p_bytes<0 OR p_bytes IS NULL THEN RAISE EXCEPTION 'Invalid upload reservation'; END IF;
 {LOCK}
 stamp:={CLOCK};
 {CLEAN}
 IF NOT EXISTS(SELECT 1 FROM public.workload_leases l JOIN public.workload_events e ON e.id=l.event_id
 WHERE e.id=p_id AND e.person_id={PRINCIPAL} AND e.kind='work' AND l.expires_at>stamp) THEN
  RAISE EXCEPTION 'Workload lease required'; END IF;
 FOR budget IN SELECT * FROM ({_checks(True)}) AS limits(column1,column2,column3) LOOP
  IF budget.column2 IS NULL THEN RAISE EXCEPTION 'Incomplete workload policy'; END IF;
  IF budget.column1>budget.column2 THEN
   retry:=greatest(retry,1,ceil(extract(epoch FROM budget.column3-stamp))::integer);
  END IF;
 END LOOP;
 IF retry>0 THEN RETURN jsonb_build_object('retry_after',retry); END IF;
 UPDATE public.workload_events SET upload_bytes=p_bytes,upload_at=stamp WHERE id=p_id;
 UPDATE public.workload_leases SET uploading=true WHERE event_id=p_id;
 RETURN '{{}}'::jsonb;
END
"""

FINISH = f"""
BEGIN
 {LOCK}
 DELETE FROM public.workload_leases l USING public.workload_events e
 WHERE l.event_id=e.id AND e.id=p_id AND e.person_id={PRINCIPAL};
 RETURN;
END
"""


PURGE = f"""
DECLARE stamp timestamp:={CLOCK}; stale record;
BEGIN
 {LOCK}
 {CLEAN}
 RETURN;
END
"""


def workload_statements() -> list[str]:
    """Install private accounting tables' policies and narrow helper grants."""
    statements = [
        "CREATE INDEX IF NOT EXISTS workload_events_created ON workload_events(created_at)",
        "CREATE INDEX IF NOT EXISTS workload_events_person ON workload_events(person_id,created_at)",
        "CREATE INDEX IF NOT EXISTS workload_leases_expiry ON workload_leases(expires_at)",
    ]
    for table in ("workload_events", "workload_leases"):
        statements += [
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
            f"REVOKE ALL ON {table} FROM PUBLIC",
        ]
        for role in ("reef_app", "reef_probe"):
            statements.append(
                f"DO $do$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON {table} FROM {role}; END IF; END $do$"
            )
    for signature, body, returns in (
        ("reef_workload_acquire(p_limits jsonb,p_kind text)", ACQUIRE, "jsonb"),
        (
            "reef_workload_upload(p_id uuid,p_bytes bigint,p_limits jsonb)",
            UPLOAD,
            "jsonb",
        ),
        ("reef_workload_finish(p_id uuid)", FINISH, "void"),
        ("reef_workload_purge()", PURGE, "void"),
    ):
        statements += _function_ddl(
            signature,
            body,
            returns=returns,
            language="plpgsql",
            volatility="VOLATILE",
            reads=("persons",),
            writes=("workload_events", "workload_leases"),
        )
    return statements


def drop_workload_functions() -> list[str]:
    """Remove only this feature's helper signatures on rollback/test teardown."""
    return [
        f"DROP FUNCTION IF EXISTS public.{s}"
        for s in (
            "reef_workload_acquire(jsonb,text)",
            "reef_workload_upload(uuid,bigint,jsonb)",
            "reef_workload_finish(uuid)",
            "reef_workload_purge()",
        )
    ]
