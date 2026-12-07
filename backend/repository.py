from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert


def scoped(table, tenant, **filters):
    return and_(table.c.tenant_id == tenant, *(table.c[name] == value for name, value in filters.items()))


def list_rows(connection, table, tenant, *, limit=100, offset=0, **filters):
    query = select(table).where(scoped(table, tenant, **filters))
    return [dict(row) for row in connection.execute(
        query.order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit).offset(offset)
    ).mappings()]


def get(connection, table, tenant, id, *, lock=False):
    query = select(table).where(scoped(table, tenant, id=id))
    row = connection.execute(query.with_for_update() if lock else query).mappings().first()
    if row is None:
        raise HTTPException(404, "Record not found")
    return dict(row)


def update(connection, table, tenant, id, **values):
    connection.execute(table.update().where(scoped(table, tenant, id=id)).values(**values))


def ensure(connection, table, unique, **values):
    insert = sqlite_insert if connection.dialect.name == "sqlite" else postgres_insert
    query = insert(table).values(**values).on_conflict_do_nothing(index_elements=unique)
    row = connection.execute(query.returning(*table.c)).mappings().first()
    if row is None:
        row = connection.execute(select(table).where(
            *(table.c[name] == values[name] for name in unique)
        )).mappings().one()
    return dict(row)
