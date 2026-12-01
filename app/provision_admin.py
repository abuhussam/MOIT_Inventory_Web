"""Explicit local SQL provisioning, never reset a previously provisioned administrator."""
from getpass import getpass
from .config import load_settings
from .security import UNPROVISIONED, create_user_password_hash, validate_password_policy
from .db_bootstrap import ensure_database_initialized


def provision(settings, password, *, connect=None):
    if settings.mode != 'sqlserver':
        raise ValueError('SQL Server mode required')
    validate_password_policy(password, minimum=12)
    if connect is None:
        import pyodbc
        connect = pyodbc.connect
    new_hash, new_salt = create_user_password_hash(password)
    conn = connect(settings.sql.build_connection_string(), autocommit=False)
    try:
        cur = conn.cursor()
        cur.execute("""UPDATE dbo.Users SET PasswordHash=?,PasswordSalt=?,IsActive=1
            OUTPUT inserted.UserId
            WHERE Username=N'admin' AND PasswordHash=? AND IsActive=0;""",(new_hash,new_salt,UNPROVISIONED))
        row=cur.fetchone()
        if row is None:
            raise RuntimeError('No disabled, unprovisioned administrator; existing credentials unchanged')
        cur.execute("EXEC dbo.usp_AuditLog_Write @EntityName=?, @EntityId=?, @ActionType=?, @ActionDescription=?, @PerformedBy=?",
                    ('Users',int(row[0]),'ADMIN_PROVISIONED','Local administrator provisioning',int(row[0])))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def main():
    cfg=load_settings()
    if cfg.mode != 'sqlserver':
        raise RuntimeError('SQL Server mode required')
    ensure_database_initialized(cfg)
    first=getpass('New administrator password (12+ characters): ')
    if first != getpass('Confirm new password: '):
        raise ValueError('Passwords do not match')
    provision(cfg,first)
    print('Administrator provisioned. Existing provisioned users were not reset.')


if __name__=='__main__':
    main()
