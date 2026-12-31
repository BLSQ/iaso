import duckdb


def get_columns_from_parquet(tmpfile):
    with duckdb.connect() as con:
        actual_columns = [[c[0], c[1]] for c in con.execute(f"DESCRIBE SELECT * FROM '{tmpfile.name}'").fetchall()]

    return actual_columns


def get_rows_from_parquet(tmpfile):
    """The rows of the file, each one as a dict keyed by column name."""
    with duckdb.connect() as con:
        cursor = con.execute(f"SELECT * FROM '{tmpfile.name}'")
        column_names = [c[0] for c in cursor.description]
        return [dict(zip(column_names, row, strict=False)) for row in cursor.fetchall()]
