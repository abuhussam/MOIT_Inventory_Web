-- SQL Server 2014: bounded prefix search, without changing item identity.
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.Items') AND name=N'IX_Items_PosActiveName')
    CREATE NONCLUSTERED INDEX IX_Items_PosActiveName ON dbo.Items(IsActive,ItemName,ItemId) INCLUDE(ItemCode,UnitId);
GO
