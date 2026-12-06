"""Print the table reference of docs/data-model.md from the SQLAlchemy models.

    cd backend && uv run python -m scripts.data_model_doc > /tmp/ref.md

Paste the output between the `<!-- generated -->` markers in docs/data-model.md.
`tests/unit/test_data_model_doc.py` fails when the two differ, so the doc can't go stale.
Types are shown as SQLAlchemy prints them without a database: UUIDs appear as CHAR(32) (native
UUID on PostgreSQL) and enum columns as VARCHAR with a CHECK constraint.
"""

from sqlalchemy import CheckConstraint, UniqueConstraint

import app.models  # noqa: F401  (registers every table)
from app.db.base import Base


def _sql(check: CheckConstraint) -> str:
    text = str(check.sqltext.compile(compile_kwargs={"literal_binds": True}))
    return " ".join(text.split())


def reference() -> str:
    out: list[str] = []
    for table in sorted(Base.metadata.tables.values(), key=lambda t: t.name):
        out += [f"### `{table.name}`", "", "| Column | Type | Null | Notes |", "|---|---|---|---|"]
        for column in table.columns:
            notes = ["PK"] if column.primary_key else []
            notes += [f"→ `{fk.target_fullname}` ON DELETE {fk.ondelete or 'NO ACTION'}"
                      for fk in column.foreign_keys]
            notes += ["unique"] if column.unique else []
            notes += ["indexed"] if column.index else []
            out.append(f"| `{column.name}` | {column.type} | {'yes' if column.nullable else 'no'}"
                       f" | {'; '.join(notes)} |")
        extras = [f"`{c.name}` unique ({', '.join(col.name for col in c.columns)})"
                  for c in table.constraints if isinstance(c, UniqueConstraint) and c.name]
        extras += [f"`{c.name}` check `{_sql(c)}`"
                   for c in table.constraints if isinstance(c, CheckConstraint) and c.name]
        extras += [f"unique index `{ix.name}` ({', '.join(c.name for c in ix.columns)})"
                   for ix in table.indexes if ix.unique]
        if extras:
            out += ["", "Constraints: " + "; ".join(sorted(extras))]
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    print(reference(), end="")
