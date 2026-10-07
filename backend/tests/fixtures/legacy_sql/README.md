# Legacy database fixtures

These SQL files reproduce the former variable-based schema for existing
regression tests while the backend is being adapted. They are test fixtures
only: never mount them in Compose or apply them to the current database.
The live initialization lives exclusively in database/init.
