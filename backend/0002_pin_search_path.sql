-- Supabase's security check wants every function's search_path pinned.
alter function public.games_turn_seconds(text) set search_path = public;
alter function public.games_initial_state(text, smallint) set search_path = public;
alter function public.games_apply(text, jsonb, smallint, jsonb) set search_path = public;
