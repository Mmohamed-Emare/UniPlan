
import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATABASE_PATH = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan.db"
)


def main():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_PATH}"
        )

    db = sqlite3.connect(DATABASE_PATH)
    db.row_factory = sqlite3.Row

    try:
        tables = db.execute("""
            SELECT name, sql
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()

        print("=" * 70)
        print("UNIPLAN DATABASE SCHEMA INSPECTION")
        print("=" * 70)
        print(f"Database: {DATABASE_PATH}")
        print(f"Number of tables: {len(tables)}")

        for table in tables:
            table_name = table["name"]

            print("\n" + "=" * 70)
            print(f"TABLE: {table_name}")
            print("-" * 70)

            columns = db.execute(
                f'PRAGMA table_info("{table_name}")'
            ).fetchall()

            for column in columns:
                print(
                    f"Column: {column['name']} | "
                    f"Type: {column['type']} | "
                    f"Not Null: {column['notnull']} | "
                    f"Primary Key: {column['pk']} | "
                    f"Default: {column['dflt_value']}"
                )

            foreign_keys = db.execute(
                f'PRAGMA foreign_key_list("{table_name}")'
            ).fetchall()

            if foreign_keys:
                print("\nForeign Keys:")

                for fk in foreign_keys:
                    print(
                        f"{fk['from']} -> "
                        f"{fk['table']}.{fk['to']}"
                    )

            print("\nCREATE TABLE statement:")
            print(table["sql"] or "Not available")

        print("\n" + "=" * 70)
        print("INSPECTION COMPLETED — NO DATABASE CHANGES MADE")
        print("=" * 70)

    finally:
        db.close()


if __name__ == "__main__":
    main()
