-- Access rules for the web dashboard (web/). Safe to run again.
-- upload.py keeps the table between runs (TRUNCATE + COPY), so these survive uploads.

-- The public anon key gets nothing; signed-in users may only read.
revoke all on table public.stock_screen from anon, authenticated;
grant select on table public.stock_screen to authenticated;
alter table public.stock_screen enable row level security;

-- Signing in is not enough: the account must be marked in app_metadata, which only
-- an admin can set (users cannot edit app_metadata themselves):
--   update auth.users
--   set raw_app_meta_data = raw_app_meta_data || '{"dashboard": true}'
--   where email = '<your email>';
drop policy if exists "dashboard users can read" on public.stock_screen;
create policy "dashboard users can read" on public.stock_screen
  for select to authenticated
  using (coalesce(((select auth.jwt()) -> 'app_metadata' ->> 'dashboard')::boolean, false));

create index if not exists stock_screen_ticker_idx on public.stock_screen (ticker);

-- Counts for the dashboard's filters. security_invoker makes the view obey the
-- table's RLS for whoever queries it.
create or replace view public.stock_screen_facets with (security_invoker = true) as
  select 'verdict' as kind, verdict as value, count(*)::int as n from public.stock_screen
    where verdict is not null group by verdict
  union all
  select 'country', country, count(*)::int from public.stock_screen
    where country is not null group by country
  union all
  select 'sector', sector, count(*)::int from public.stock_screen
    where sector is not null group by sector
  union all
  select 'fetched_at', max(fetched_at)::text, count(*)::int from public.stock_screen
    having count(*) > 0;

revoke all on table public.stock_screen_facets from anon, authenticated;
grant select on table public.stock_screen_facets to authenticated;
