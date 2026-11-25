create table if not exists items (
  id text primary key,
  run_date date not null,
  source text not null,
  title text not null,
  url text not null,
  summary text default '',
  metrics jsonb default '{}'::jsonb,
  relevance int,
  pillar text default '',
  action text default '',
  reason text default '',
  created_at timestamptz default now()
);
create index if not exists items_run_date_idx on items (run_date);

create table if not exists kv (
  key text primary key,
  value jsonb not null,
  updated_at timestamptz default now()
);

create table if not exists plans (
  month text primary key,
  plan jsonb not null,
  created_at timestamptz default now()
);

-- The bot uses the service key from a server-side job. Keep these tables private.
alter table items enable row level security;
alter table kv enable row level security;
alter table plans enable row level security;

-- RLS blocks every role by default; the service_role key still needs an explicit grant to read/write.
grant all on all tables in schema public to service_role;
grant all on all sequences in schema public to service_role;
