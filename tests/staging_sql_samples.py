"""SQL samples for the staging-guard check, copied verbatim from the first
project's tools/test_check_staging_guards.py at 2f6513e (CH0108 step 9)."""
TOP = """-- staging-guard: app_settings.environment (CH0060)
do $guard$
declare env text := (select to_jsonb(s) ->> 'environment' from public.app_settings s where s.id = 1);
begin
  if env is distinct from 'staging' then
    raise exception 'STAGING ONLY. This database is labelled %. Nothing changed.', coalesce(env, 'nothing (not labelled)');
  end if;
end $guard$;
"""
CHECK = """  if env is distinct from 'staging' then
    raise exception 'STAGING ONLY. This database is labelled %. Nothing changed.', coalesce(env, 'nothing (not labelled)');
  end if;
"""
WRITES = "delete from public.accounts where false;\ninsert into public.accounts (id) select 'x' where false;\n"
BLOCK = ("do $seed$\ndeclare env text := (select to_jsonb(s) ->> 'environment' "
         "from public.app_settings s where s.id = 1);\nbegin\n" + CHECK + WRITES + "end $seed$;\n")
GUARDED = "-- a staging-only fixture\n" + TOP + "\n" + BLOCK + "select 1;\n"
NO_MARKER = GUARDED.replace("-- staging-guard: app_settings.environment (CH0060)\n", "")
WEAKENED = GUARDED.replace("is distinct from 'staging'", "= 'production'")
LOOSE_WRITE = "-- STAGING ONLY\n" + TOP + "\n" + WRITES
NO_CHECK = GUARDED.replace("begin\n" + CHECK + WRITES, "begin\n" + WRITES)
MIGRATION = "-- 0099 a migration\ninsert into public.app_settings (id) values (1);\n"
