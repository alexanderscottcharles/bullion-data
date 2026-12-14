-- Automated email and SMS flows from Klaviyo (welcome, abandoned cart, winback...).
-- VERIFY: confirm the Flows table and columns with setup/show_columns.py.
SELECT * FROM ${klaviyo:Flows}
