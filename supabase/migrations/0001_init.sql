-- LeaseGuard: documents + audit_results tables, with RLS.
--
-- The FastAPI backend writes using the Supabase service-role key, which bypasses RLS.
-- These policies exist as defense-in-depth for the moment anything else — a future
-- frontend, Supabase Realtime status subscriptions — reads with a user's own JWT.

create table if not exists documents (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    file_name text not null,
    storage_path text not null,
    status text not null default 'uploaded'
        check (status in ('uploaded', 'processing', 'completed', 'failed')),
    error_message text,
    created_at timestamptz not null default now()
);

create index if not exists documents_user_id_idx on documents (user_id);

create table if not exists audit_results (
    id uuid primary key default gen_random_uuid(),
    document_id uuid not null references documents (id) on delete cascade,
    extracted_data jsonb not null,
    token_usage integer not null,
    created_at timestamptz not null default now()
);

create index if not exists audit_results_document_id_idx on audit_results (document_id);

alter table documents enable row level security;
alter table audit_results enable row level security;

-- Only SELECT policies are defined: all writes go through the backend's service-role
-- key, which bypasses RLS entirely. No insert/update/delete policy means those
-- operations are denied by default to any client using the anon/authenticated key.

create policy "Users can view their own documents"
    on documents for select
    using (auth.uid() = user_id);

create policy "Users can view their own audit results"
    on audit_results for select
    using (
        exists (
            select 1 from documents
            where documents.id = audit_results.document_id
              and documents.user_id = auth.uid()
        )
    );

-- Storage: create a PRIVATE bucket named to match SUPABASE_STORAGE_BUCKET in .env
-- (default "lease-documents") via the dashboard or `supabase storage` CLI — buckets
-- are not created by this migration. Objects are stored at "{user_id}/{uuid}.pdf",
-- so if this bucket is ever read directly by a client (not just the backend's
-- service-role key), scope access with a matching storage policy, e.g.:
--
-- create policy "Users can read their own lease files"
--     on storage.objects for select
--     using (
--         bucket_id = 'lease-documents'
--         and (storage.foldername(name))[1] = auth.uid()::text
--     );
