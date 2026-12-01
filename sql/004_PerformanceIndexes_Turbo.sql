-- =============================================================================
-- 004_PerformanceIndexes_Turbo.sql (Inventory & Archive Web v10.0 White-Label)
-- Safe, idempotent NONCLUSTERED covering indexes for SQL Server.
-- Zero schema/column modifications — safe to execute on live production DB.
-- =============================================================================

SET NOCOUNT ON;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_Transactions_Perf_DateType' AND object_id = OBJECT_ID(N'dbo.Transactions'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_Transactions_Perf_DateType
    ON dbo.Transactions (IsCancelled, TransDate DESC, TransType)
    INCLUDE (TransNo, FromStoreId, ToStoreId, OrderedBy, CreatedBy, IsOilChange);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_Transactions_Perf_TransNo' AND object_id = OBJECT_ID(N'dbo.Transactions'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_Transactions_Perf_TransNo
    ON dbo.Transactions (TransNo)
    INCLUDE (TransId, TransType, TransDate, IsCancelled);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TransactionLines_Perf_TransItem' AND object_id = OBJECT_ID(N'dbo.TransactionLines'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_TransactionLines_Perf_TransItem
    ON dbo.TransactionLines (TransId, ItemId)
    INCLUDE (UnitId, Quantity, BaseQuantity);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_StockBalances_Perf_StoreItem' AND object_id = OBJECT_ID(N'dbo.StockBalances'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_StockBalances_Perf_StoreItem
    ON dbo.StockBalances (Quantity)
    INCLUDE (StoreId, ItemId);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_Items_Perf_ActiveCode' AND object_id = OBJECT_ID(N'dbo.Items'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_Items_Perf_ActiveCode
    ON dbo.Items (IsActive, ItemCode)
    INCLUDE (ItemName, CategoryId, UnitId);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ArchiveDocuments_Perf_FolderDate' AND object_id = OBJECT_ID(N'dbo.ArchiveDocuments'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_ArchiveDocuments_Perf_FolderDate
    ON dbo.ArchiveDocuments (IsDeleted, FolderId, DocumentDate DESC)
    INCLUDE (DocumentNo, Title, DocumentType, ConfidentialityLevel);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AuditLog_Perf_DateEntity' AND object_id = OBJECT_ID(N'dbo.AuditLog'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_AuditLog_Perf_DateEntity
    ON dbo.AuditLog (PerformedAt DESC, EntityName, ActionType)
    INCLUDE (EntityId, PerformedBy);
END
GO

PRINT N'Turbo Performance Indexes verified/created successfully.';
GO
