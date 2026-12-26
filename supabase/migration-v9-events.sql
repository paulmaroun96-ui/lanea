-- migration v9: event / exhibition tag on sales and expenses
-- (e.g. "SSCC", "TheSmallville" — the Events card sums sales + expenses per event)
alter table sales add column if not exists event text;
alter table expenses add column if not exists event text;
