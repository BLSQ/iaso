"""Install the DuckDB extensions used by iaso, so they are not downloaded at runtime.

Without it, the first export using an extension in every new container (or test run) downloads it from
extensions.duckdb.org: ~5 s for the 47 MB postgres extension.

Run it at image build time, as the user running the app: the extensions are installed in its
~/.duckdb/extensions/<duckdb version>/, so they follow the duckdb version installed with them.
"""

import duckdb


# the extensions iaso INSTALLs, checked by iaso/tests/exports/test_duckdb_extensions.py
EXTENSIONS = [
    "excel",  # iaso/exports/tabular.py: xlsx exports
    "postgres",  # iaso/exports/duckdb_util.py: duckdb reading the django database
    "splink_udfs",  # plugins/trypelim/deduplication/splink_model.py: Trypelim deduplication
]
# extensions from the community repository instead of the core one
COMMUNITY_EXTENSIONS = {"splink_udfs"}


def install_extensions():
    with duckdb.connect() as connection:
        for extension in EXTENSIONS:
            repository = "community" if extension in COMMUNITY_EXTENSIONS else None
            connection.install_extension(extension, repository=repository)
            print(f"Installed duckdb {duckdb.__version__} extension {extension}")


if __name__ == "__main__":
    install_extensions()
