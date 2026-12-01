-- =============================================================================
-- 005_ResetToCleanProduction_EmptyData.sql (v10.0 White-Label Clean Production)
-- PURPOSE: Clears all operational/demo/test records from LocalInventoryDB
--          while PRESERVING the 'admin' account & all 21 screen permissions.
-- WARNING: Run ONLY when preparing a brand-new empty production database!
-- =============================================================================
SET NOCOUNT ON;
BEGIN TRY
    BEGIN TRANSACTION;

    IF OBJECT_ID(N'dbo.TransactionAttachments', N'U') IS NOT NULL DELETE FROM dbo.TransactionAttachments;
    IF OBJECT_ID(N'dbo.TransactionLines', N'U') IS NOT NULL DELETE FROM dbo.TransactionLines;
    IF OBJECT_ID(N'dbo.Transactions', N'U') IS NOT NULL DELETE FROM dbo.Transactions;
    IF OBJECT_ID(N'dbo.AnnualInventoryLines', N'U') IS NOT NULL DELETE FROM dbo.AnnualInventoryLines;
    IF OBJECT_ID(N'dbo.AnnualInventorySessions', N'U') IS NOT NULL DELETE FROM dbo.AnnualInventorySessions;
    IF OBJECT_ID(N'dbo.StockBalances', N'U') IS NOT NULL DELETE FROM dbo.StockBalances;
    IF OBJECT_ID(N'dbo.ItemUnits', N'U') IS NOT NULL DELETE FROM dbo.ItemUnits;
    IF OBJECT_ID(N'dbo.Items', N'U') IS NOT NULL DELETE FROM dbo.Items;
    IF OBJECT_ID(N'dbo.Categories', N'U') IS NOT NULL DELETE FROM dbo.Categories;
    IF OBJECT_ID(N'dbo.Stores', N'U') IS NOT NULL DELETE FROM dbo.Stores;
    IF OBJECT_ID(N'dbo.Units', N'U') IS NOT NULL DELETE FROM dbo.Units;
    IF OBJECT_ID(N'dbo.Vehicles', N'U') IS NOT NULL DELETE FROM dbo.Vehicles;
    IF OBJECT_ID(N'dbo.TransactionDirectors', N'U') IS NOT NULL DELETE FROM dbo.TransactionDirectors;
    IF OBJECT_ID(N'dbo.DirectedEntities', N'U') IS NOT NULL DELETE FROM dbo.DirectedEntities;
    IF OBJECT_ID(N'dbo.Drivers', N'U') IS NOT NULL DELETE FROM dbo.Drivers;
    IF OBJECT_ID(N'dbo.Sectors', N'U') IS NOT NULL DELETE FROM dbo.Sectors;
    IF OBJECT_ID(N'dbo.ArchiveFiles', N'U') IS NOT NULL DELETE FROM dbo.ArchiveFiles;
    IF OBJECT_ID(N'dbo.ArchiveDocuments', N'U') IS NOT NULL DELETE FROM dbo.ArchiveDocuments;
    IF OBJECT_ID(N'dbo.ArchiveFolders', N'U') IS NOT NULL DELETE FROM dbo.ArchiveFolders;
    IF OBJECT_ID(N'dbo.ArchiveAuditLog', N'U') IS NOT NULL DELETE FROM dbo.ArchiveAuditLog;
    IF OBJECT_ID(N'dbo.AuditLog', N'U') IS NOT NULL DELETE FROM dbo.AuditLog;

    -- Reset PrintSettings to neutral white-label defaults if present
    IF OBJECT_ID(N'dbo.ReportPrintSettings', N'U') IS NOT NULL
    BEGIN
        UPDATE dbo.ReportPrintSettings
        SET CompanyName = N'اسم المؤسسة / الجهة',
            SystemName = N'نظام إدارة المخازن والأرشفة الإلكترونية',
            AddressLine = N'',
            EmailAddress = N'',
            FooterText = N'';
    END

    COMMIT TRANSACTION;
    PRINT N'Database cleaned successfully. Admin account and permissions preserved.';
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH
GO
