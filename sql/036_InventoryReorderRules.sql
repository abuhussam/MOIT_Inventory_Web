-- SQL Server 2014. Per-item/store advisory settings only; never seed inventory.
IF OBJECT_ID(N'dbo.InventoryReorderRules',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.InventoryReorderRules(
        StoreId INT NOT NULL REFERENCES dbo.Stores(StoreId),
        ItemId INT NOT NULL REFERENCES dbo.Items(ItemId),
        MinimumQty DECIMAL(18,3) NOT NULL CHECK(MinimumQty>=0),
        TargetQty DECIMAL(18,3) NOT NULL,
        IsEnabled BIT NOT NULL,
        Revision INT NOT NULL CHECK(Revision>0),
        UpdatedBy INT NOT NULL REFERENCES dbo.Users(UserId),
        UpdatedAt DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT PK_InventoryReorderRules PRIMARY KEY(StoreId,ItemId),
        CONSTRAINT CK_InventoryReorderRules_Target CHECK(TargetQty>=MinimumQty)
    );
END;
GO
IF COL_LENGTH(N'dbo.InventoryReorderRules',N'Revision') IS NULL
    THROW 51036,N'مخطط حدود إعادة الطلب غير مكتمل.',1;
GO
