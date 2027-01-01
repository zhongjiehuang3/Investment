"""MySQL implementation of the query operations used by Investment storage."""

from configparser import RawConfigParser
from contextlib import contextmanager
from functools import lru_cache
from itertools import chain
import re
import sqlite3
import threading
import time


REUSE_WEB_CONNECTION = False
_idle = threading.local()


CONFLICT = re.compile(r"\s+ON CONFLICT\s*\([^)]+\)\s+DO\s+(NOTHING|UPDATE SET\s+.*)$", re.I | re.S)
TABLE = re.compile(r"^INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
PARAMETER = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|`[^`]*`|\?")


def bind_parameters(sql):
    return PARAMETER.sub(
        lambda token: '%s' if token.group() == '?' else token.group(), sql.replace('%', '%%')
    )


class Row:
    def __init__(self, columns, values):
        self.columns = columns
        self.values = values

    def keys(self):
        return self.columns

    def __iter__(self):
        return iter(self.values)

    def __len__(self):
        return len(self.values)

    def __getitem__(self, key):
        return self.values[self.columns.index(key) if isinstance(key, str) else key]


class Result:
    def __init__(self, cursor=None):
        self.rowcount = cursor.rowcount if cursor is not None else 0
        self.lastrowid = cursor.lastrowid if cursor is not None else None
        self.description = cursor.description if cursor is not None else None
        self.rows = iter(())
        if self.description:
            columns = tuple(column[0] for column in cursor.description)
            self.rows = (Row(columns, row) for row in cursor.fetchall())

    def __iter__(self):
        return self.rows

    def fetchone(self):
        return next(self.rows, None)

    def fetchall(self):
        return list(self.rows)


class Database:
    def __init__(self, configuration):
        import pymysql

        options = RawConfigParser()
        with open(configuration, encoding="utf-8") as file:
            options.read_file(file)
        client = options["client"]
        tls = {}
        if client.get("ssl-ca"):
            tls = dict(ssl_ca=client["ssl-ca"], ssl_verify_cert=True, ssl_verify_identity=True)
        elif not client.get("socket"):
            raise RuntimeError("Investment MySQL TCP connections require a trusted CA")
        self.conn = pymysql.connect(
            read_default_file=configuration,
            charset='utf8mb4',
            autocommit=False,
            connect_timeout=4,
            read_timeout=14,
            write_timeout=14,
            binary_prefix=True,
            **tls,
        )
        self.total_changes = 0

    @lru_cache(maxsize=64)
    def primary_key(self, table):
        with self.conn.cursor() as cursor:
            cursor.execute(
                '''SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
                              WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND CONSTRAINT_NAME='PRIMARY'
                              ORDER BY ORDINAL_POSITION LIMIT 1''',
                (table,),
            )
            row = cursor.fetchone()
        if not row or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', row[0]):
            raise RuntimeError(f'Missing primary key for {table}')
        return '`' + row[0] + '`'

    def translate(self, statement):
        sql = statement.strip().rstrip(';')
        if sql == "SELECT 1 FROM sqlite_master WHERE type='table' AND name='operating_checks'":
            return (
                "SELECT 1 FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='operating_checks'"
            )
        if sql == 'PRAGMA table_info(adaptive_prices)':
            return (
                "SELECT ORDINAL_POSITION, COLUMN_NAME FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='adaptive_prices'"
            )
        if re.match(r'INSERT\s+OR\s+IGNORE\s+', sql, re.I):
            sql = re.sub(r'^INSERT\s+OR\s+IGNORE\s+', 'INSERT ', sql, count=1, flags=re.I)
            key = self.primary_key(TABLE.match(sql).group(1))
            return f'{sql} ON DUPLICATE KEY UPDATE {key}={key}'
        conflict = CONFLICT.search(sql)
        if not conflict:
            return sql
        insert, action = sql[: conflict.start()], conflict.group(1)
        if action.upper() == 'NOTHING':
            key = self.primary_key(TABLE.match(insert).group(1))
            return f'{insert} ON DUPLICATE KEY UPDATE {key}={key}'
        update = re.sub(r'^UPDATE SET\s+', '', action, count=1, flags=re.I)
        update = re.sub(r'\bexcluded\.', 'incoming.', update, flags=re.I)
        assignments, _, condition = update.partition(' WHERE ')
        if condition:
            # These timestamp guards protect the latest world signals during a retry.
            table = TABLE.match(insert).group(1)
            assignments = ', '.join(
                f'{field}=IF({condition}, {value}, {table}.{field})'
                for clause in assignments.split(',')
                for field, value in [clause.strip().split('=', 1)]
            )
        return f'{insert} AS incoming ON DUPLICATE KEY UPDATE {assignments}'

    def execute(self, statement, parameters=None):
        sql = self.translate(statement)
        with self.conn.cursor() as cursor:
            cursor.execute(
                bind_parameters(sql) if parameters is not None else sql,
                tuple(parameters) if parameters is not None else None,
            )
            result = Result(cursor)
        if re.match(r'(INSERT|UPDATE|DELETE)\b', sql, re.I):
            self.total_changes += result.rowcount
        return result

    def executemany(self, statement, parameters):
        # An empty generator is truthy. PyMySQL's bulk paths either consume
        # next() immediately or leave the cursor without a lastrowid.
        rows = iter(parameters)
        try:
            first = next(rows)
        except StopIteration:
            return Result()
        # The MySQL driver's fast-path for VALUES lists varies with UPSERT aliases.
        sql = bind_parameters(self.translate(statement))
        with self.conn.cursor() as cursor:
            cursor.executemany(sql, chain((first,), rows))
            result = Result(cursor)
        self.total_changes += result.rowcount
        return result


def _checkout(configuration):
    slot = getattr(_idle, "slot", None)
    _idle.slot = None
    if slot is not None:
        previous, opened, db = slot
        if REUSE_WEB_CONNECTION and previous == configuration and time.monotonic() - opened < 240:
            try:
                db.conn.ping(reconnect=False)
                db.total_changes = 0
                return opened, db
            except Exception:
                # Only replace an idle connection, never replay a transaction.
                pass
        if db.conn.open:
            db.conn.close()
    return time.monotonic(), Database(configuration)


@contextmanager
def session(configuration, write=False):
    opened, db = _checkout(configuration)
    keep = False
    try:
        if write:
            db.conn.begin()
            row = db.execute('SELECT id FROM investment_schema WHERE id=1 FOR UPDATE').fetchone()
            if not row:
                raise RuntimeError('Investment write guard is missing')
        else:
            db.execute('START TRANSACTION READ ONLY')
        yield db
        db.conn.commit()
        keep = REUSE_WEB_CONNECTION and getattr(_idle, "slot", None) is None
    except BaseException:
        db.conn.rollback()
        raise
    finally:
        db.primary_key.cache_clear()
        if keep:
            _idle.slot = configuration, opened, db
        elif db.conn.open:
            db.conn.close()


def project_backup(configuration, template, target, metadata_table='investment_schema'):
    """Preserve the existing portable backup format from a consistent MySQL snapshot."""
    from contextlib import closing

    def identifier(name):
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
            raise ValueError('Unexpected database identifier')
        return '`' + name + '`'

    source = sqlite3.connect(template.resolve().as_uri() + '?mode=ro', uri=True)
    with closing(source), closing(sqlite3.connect(target)) as backup:
        source.backup(backup)
        backup.execute('PRAGMA journal_mode=DELETE')
        backup.execute('PRAGMA foreign_keys=OFF')
        tables = dict(
            backup.execute(
                "SELECT name,sql FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        )
        triggers = list(backup.execute("SELECT name,sql FROM sqlite_schema WHERE type='trigger'"))
        with session(configuration) as db, backup:
            table_names = {
                row[0]
                for row in db.execute(
                    "SELECT TABLE_NAME FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'"
                )
            }
            if table_names != set(tables) | {metadata_table}:
                raise RuntimeError('The backup template and MySQL table inventory differ')
            for name, _ in triggers:
                backup.execute(f'DROP TRIGGER {identifier(name)}')
            for name, ddl in tables.items():
                table = identifier(name)
                fields = list(backup.execute(f'PRAGMA table_info({table})'))
                columns = [field[1] for field in fields]
                mysql_columns = [
                    row[0]
                    for row in db.execute(
                        '''SELECT COLUMN_NAME FROM information_schema.COLUMNS
                    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=? AND EXTRA NOT LIKE '%INVISIBLE%' ORDER BY ORDINAL_POSITION''',
                        (name,),
                    )
                ]
                if mysql_columns != columns:
                    raise RuntimeError(f'The backup column inventory differs for {name}')
                aliases = [field for field in fields if field[5]]
                if 'WITHOUT ROWID' not in ddl.upper() and not (
                    len(aliases) == 1 and aliases[0][2] == 'INTEGER'
                ):
                    columns.append('rowid')
                names = ', '.join(map(identifier, columns))
                values = ', '.join('?' for _ in columns)
                rows = db.execute(f'SELECT {names} FROM {table}')
                backup.execute(f'DELETE FROM {table}')
                backup.executemany(
                    f'INSERT INTO {table} ({names}) VALUES ({values})', (tuple(row) for row in rows)
                )
                if 'AUTOINCREMENT' in ddl.upper():
                    next_value = db.execute(
                        '''SELECT AUTO_INCREMENT FROM information_schema.TABLES
                        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=?''',
                        (name,),
                    ).fetchone()[0]
                    backup.execute('DELETE FROM sqlite_sequence WHERE name=?', (name,))
                    backup.execute(
                        'INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)',
                        (name, (next_value or 1) - 1),
                    )
            for _, ddl in triggers:
                backup.execute(ddl)
            if backup.execute('PRAGMA foreign_key_check').fetchone():
                raise RuntimeError('The exported backup has broken foreign keys')
