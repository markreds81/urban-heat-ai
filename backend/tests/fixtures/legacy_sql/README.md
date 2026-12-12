# Legacy database fixtures

These SQL files reproduce the former variable-based schema. The API tests no
longer use them: they run on the canonical `database/init/01-schema.sql`.
Only `backend/tests/test_station_display_name.py` still applies them, to exercise a legacy
rename migration. They are test fixtures only: never mount them in Compose
or apply them to the current database. The live initialization lives
exclusively in database/init.
