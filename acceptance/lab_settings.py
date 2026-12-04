"""Explicit isolated SQL lab configuration; no implicit Windows-to-Linux fallback."""
import os
import re
from app.config import AppSettings, SqlServerConfig


def lab_config(server, database):
    if not re.fullmatch(r'ERP_(?:P1|P23)_LAB_[a-f0-9]{12}(?:_(?:Fresh|Old|Partial))?', database):
        raise ValueError('Generated lab database name required')
    kind = os.environ.get('MOIT_SQL_LAB_KIND')
    if kind == 'container2022':
        if server != 'tcp:127.0.0.1,14333' or not os.environ.get('MOIT_SQL_LAB_PASSWORD'):
            raise ValueError('Dedicated loopback SQL container required')
        password = os.environ['MOIT_SQL_LAB_PASSWORD']
        if not re.fullmatch(r'[A-Za-z0-9!_]{16,128}', password):
            raise ValueError('Unexpected ephemeral lab credential format')
        sql = SqlServerConfig(server=server,database=database,driver='ODBC Driver 18 for SQL Server',trusted_connection=False,username='sa',password=password,encrypt='yes',trust_server_certificate='yes')
    elif kind == 'windows2014' and os.name == 'nt' and server == os.environ.get('MOIT_LAB_SERVER'):
        sql = SqlServerConfig(server=server,database=database)
    else:
        raise ValueError('Explicit isolated SQL laboratory required')
    return AppSettings(mode='sqlserver',sql=sql)


def verify_engine(connection, *, database=False):
    cur=connection.cursor()
    version, edition = cur.execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(128)), CAST(SERVERPROPERTY('Edition') AS nvarchar(128));").fetchone()
    expected={'container2022':16,'windows2014':12}[os.environ['MOIT_SQL_LAB_KIND']]
    if int(str(version).split('.')[0]) != expected:
        raise RuntimeError('Incorrect SQL engine for this laboratory')
    if os.environ['MOIT_SQL_LAB_KIND']=='windows2014' and 'express' not in str(edition).casefold():
        raise RuntimeError('Production certification requires SQL Server 2014 Express, not another edition')
    if database and cur.execute('SELECT compatibility_level FROM sys.databases WHERE name=DB_NAME()').fetchone()[0] != 120:
        raise RuntimeError('Compatibility level is not 120')
    print('SQL engine:',version,edition,'compatibility 120' if database else 'master preflight',flush=True)
