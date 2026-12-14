import json

from app.db import database_status, engine
from sqlalchemy import inspect, text


def schema():
    version, revision = database_status()
    with engine().connect() as connection:
        inspector = inspect(connection)
        tables = []
        for name in inspector.get_table_names():
            tables.append({
                'name': name,
                'columns': [dict(column, type=str(column['type'])) for column in inspector.get_columns(name)],
                'primary_key': inspector.get_pk_constraint(name),
                'foreign_keys': inspector.get_foreign_keys(name),
                'unique': inspector.get_unique_constraints(name),
                'checks': inspector.get_check_constraints(name),
                'indexes': inspector.get_indexes(name),
            })
        sizes = connection.execute(text('SELECT TABLE_NAME, ENGINE, DATA_LENGTH, INDEX_LENGTH '
                                        'FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() '
                                        'ORDER BY TABLE_NAME')).all()
    return {'version': version, 'revision': revision, 'tables': tables,
            'storage': [{'table': row[0], 'engine': row[1], 'data_bytes': row[2], 'index_bytes': row[3]}
                        for row in sizes]}


if __name__ == '__main__':
    print(json.dumps(schema(), ensure_ascii=True, sort_keys=True, default=str))
