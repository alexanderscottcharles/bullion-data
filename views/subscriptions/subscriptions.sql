-- Subscriptions, as exported by the client's subscription tool (vendor TBD).
-- Swap this part for typed columns once a vendor is chosen.
SELECT * EXCEPT (_file, _row, client_id) FROM ${subscriptions:subscriptions}
