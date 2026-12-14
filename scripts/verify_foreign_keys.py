from app.db import engine
from sqlalchemy import MetaData, and_, exists, select


def verify():
    checked = 0
    with engine().connect() as connection:
        metadata = MetaData()
        metadata.reflect(connection)
        for table in metadata.tables.values():
            for constraint in table.foreign_key_constraints:
                parent = tuple(constraint.elements)[0].column.table.alias()
                matches = and_(*(element.parent == parent.c[element.column.name]
                                 for element in constraint.elements))
                populated = and_(*(element.parent.is_not(None) for element in constraint.elements))
                query = select(1).select_from(table).where(
                    populated, ~exists(select(1).select_from(parent).where(matches))
                ).limit(1)
                if connection.scalar(query):
                    raise RuntimeError(f'Orphaned rows for {table.name}.{constraint.name}')
                checked += 1
    print(f'{checked} foreign keys checked. Orphaned references: 0.')


if __name__ == '__main__':
    verify()
