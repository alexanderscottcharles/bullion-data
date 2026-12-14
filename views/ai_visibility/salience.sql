-- AI visibility (GEO) from Salience: how the brand shows up in AI answers.
-- Columns are whatever Salience exports; swap for typed columns once the export is known.
SELECT * EXCEPT (_file, _row, client_id) FROM ${salience:salience}
