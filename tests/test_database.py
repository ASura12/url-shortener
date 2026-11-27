from sqlalchemy import create_engine, inspect

from app.database import init_db


def test_init_db_creates_tables_and_is_idempotent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'init.db'}")
    init_db(engine)
    init_db(engine)  # a second worker booting later must be a harmless no-op
    assert {"users", "links", "clicks"} <= set(inspect(engine).get_table_names())

# The multi-worker race (several processes creating tables at once) only exists on
# PostgreSQL, where init_db takes an advisory lock. It cannot be reproduced with SQLite,
# so it is covered by the CI docker job, which boots the real 2-worker stack against
# PostgreSQL and fails if the API does not come up healthy.
