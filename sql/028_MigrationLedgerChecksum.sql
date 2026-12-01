-- Preserve historical ledger rows as unverified; never backfill a guessed digest.
SET NOCOUNT ON;
IF COL_LENGTH(N'dbo.SchemaMigrations', N'ScriptChecksum') IS NULL
    ALTER TABLE dbo.SchemaMigrations ADD ScriptChecksum CHAR(64) NULL;
