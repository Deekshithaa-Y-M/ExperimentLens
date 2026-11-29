# Synthetic portfolio example

`valid_experiment.csv` is a small, fully synthetic experiment dataset created
for documentation and demo use. It contains no real users, customers, devices,
locations, identifiers, or observations.

Schema:

- `user_id`: synthetic randomized-unit identifier
- `group`: exactly `control` or `treatment`
- `converted`: literal `0` or `1`
- `timestamp`: timezone-aware UTC ISO 8601 timestamp
- `device`: optional synthetic label
- `country`: optional synthetic label

Window in the fixture:

- Start: `2026-01-01T00:00:00Z`
- End: `2026-01-02T00:00:00Z`

The fixture is valid by the project's default test schema and has two control
and two treatment rows. It should not be interpreted as evidence of a real
product effect.
