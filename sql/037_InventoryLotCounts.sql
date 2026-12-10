-- SQL Server 2014: immutable physical batch-count evidence, NOT live lot balances.
IF OBJECT_ID(N'dbo.InventoryLotCounts',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.InventoryLotCounts(
        CountId BIGINT IDENTITY(1,1) PRIMARY KEY,
        RequestId UNIQUEIDENTIFIER NOT NULL UNIQUE,
        StoreId INT NOT NULL REFERENCES dbo.Stores(StoreId),
        ItemId INT NOT NULL REFERENCES dbo.Items(ItemId),
        RecordedStock DECIMAL(18,3) NOT NULL CHECK(RecordedStock>=0),
        MovementHash CHAR(64) NOT NULL,
        EvidenceRef NVARCHAR(200) NOT NULL,
        CountedBy INT NOT NULL REFERENCES dbo.Users(UserId),
        CountedAt DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME()
    );
    CREATE INDEX IX_InventoryLotCounts_Scope ON dbo.InventoryLotCounts(StoreId,ItemId,CountId DESC);
END;
GO
IF OBJECT_ID(N'dbo.InventoryLotCountLines',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.InventoryLotCountLines(
        CountId BIGINT NOT NULL REFERENCES dbo.InventoryLotCounts(CountId),
        [LineNo] INT NOT NULL CHECK([LineNo]>0),
        BatchCode NVARCHAR(100) NULL,
        ExpiryDate DATE NULL,
        Quantity DECIMAL(18,3) NOT NULL CHECK(Quantity>0),
        CONSTRAINT PK_InventoryLotCountLines PRIMARY KEY(CountId,[LineNo]),
        CONSTRAINT CK_InventoryLotCountLines_Unknown CHECK(BatchCode IS NOT NULL OR ExpiryDate IS NULL)
    );
    CREATE UNIQUE INDEX UX_InventoryLotCountLines_Batch ON dbo.InventoryLotCountLines(CountId,BatchCode);
END;
GO
IF COL_LENGTH(N'dbo.InventoryLotCounts',N'MovementHash') IS NULL OR OBJECT_ID(N'dbo.InventoryLotCountLines',N'U') IS NULL
    THROW 51037,N'مخطط أدلة جرد التشغيلات غير مكتمل.',1;
GO
