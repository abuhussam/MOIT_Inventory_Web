
/* ============================================================
   003_AdminAndPermissions_Final.sql
   Purpose: Ensure admin user and final screen permissions exist.
   Username: admin
   Password: 123456
   ============================================================ */
USE [LocalInventoryDB]
GO

DECLARE @AdminUserId INT;
DECLARE @PasswordSalt NVARCHAR(100) = N'ABEiM0RVZneImaq7zN3u/w==';
DECLARE @PasswordHash NVARCHAR(256) = N'mXzUZnnUMX8ifHcO2/nBHOPxNcq9K7PYu6I0AThukdM=';

IF OBJECT_ID(N'dbo.Users', N'U') IS NOT NULL
BEGIN
    IF EXISTS (SELECT 1 FROM dbo.Users WHERE Username = N'admin')
    BEGIN
        UPDATE dbo.Users
        SET PasswordHash = @PasswordHash,
            PasswordSalt = @PasswordSalt,
            FullName = N'مدير النظام',
            IsActive = 1
        WHERE Username = N'admin';

        SELECT @AdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';
    END
    ELSE
    BEGIN
        INSERT INTO dbo.Users (Username, PasswordHash, PasswordSalt, FullName, IsActive, CreatedAt)
        VALUES (N'admin', @PasswordHash, @PasswordSalt, N'مدير النظام', 1, GETDATE());

        SET @AdminUserId = SCOPE_IDENTITY();
    END
END
GO

DECLARE @AdminUserId2 INT;
SELECT @AdminUserId2 = UserId FROM dbo.Users WHERE Username = N'admin';

IF @AdminUserId2 IS NOT NULL AND OBJECT_ID(N'dbo.UserPermissions', N'U') IS NOT NULL
BEGIN
    DECLARE @Screens TABLE (ScreenName NVARCHAR(100) PRIMARY KEY);

    INSERT INTO @Screens(ScreenName)
    SELECT ScreenName
    FROM (VALUES
        (N'Dashboard'),(N'Transactions'),(N'Stores'),(N'Categories'),(N'Items'),(N'Units'),(N'Users'),(N'Reports'),
        (N'AnnualInventory'),(N'Archive'),(N'ArchiveReports'),(N'ArchiveSecurityGroups'),(N'ArchiveSecret'),(N'BackupRestore'),
        (N'TransactionLookups'),(N'TransactionLookups.Directors'),(N'TransactionLookups.Entities'),(N'TransactionLookups.Drivers'),
        (N'TransactionLookups.Sectors'),(N'TransactionLookups.Vehicles'),(N'TransactionDirectors'),(N'DirectedEntities'),
        (N'Drivers'),(N'Sectors'),(N'Vehicles'),(N'Reports.AdvancedTransactions'),(N'AuditLog'),(N'OilChangeDueReport')
    ) AS S(ScreenName)
    WHERE NOT EXISTS (SELECT 1 FROM @Screens X WHERE X.ScreenName = S.ScreenName);

    MERGE dbo.UserPermissions AS T
    USING (SELECT @AdminUserId2 AS UserId, ScreenName FROM @Screens) AS S
    ON T.UserId = S.UserId AND T.ScreenName = S.ScreenName
    WHEN MATCHED THEN
        UPDATE SET CanView = 1, CanAdd = 1, CanEdit = 1, CanDelete = 1, CanPrint = 1
    WHEN NOT MATCHED THEN
        INSERT (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
        VALUES (S.UserId, S.ScreenName, 1, 1, 1, 1, 1);
END
GO
