-- SQL Server 2014; opt-in, no automatic activation or backfill.
IF OBJECT_ID(N'dbo.InventoryLotScopes',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.InventoryLotScopes(
   StoreId INT NOT NULL REFERENCES dbo.Stores(StoreId),
   ItemId INT NOT NULL REFERENCES dbo.Items(ItemId),
   CountId BIGINT NOT NULL UNIQUE REFERENCES dbo.InventoryLotCounts(CountId),
   ActivatedBy INT NOT NULL REFERENCES dbo.Users(UserId),
   ActivatedAt DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
   CONSTRAINT PK_InventoryLotScopes PRIMARY KEY(StoreId,ItemId));
 CREATE TABLE dbo.InventoryLiveLots(
   LotId BIGINT IDENTITY(1,1) PRIMARY KEY,
   ItemId INT NOT NULL REFERENCES dbo.Items(ItemId),
   BatchCode NVARCHAR(100) NULL, ExpiryDate DATE NULL,
   CONSTRAINT UQ_InventoryLiveLots_ItemLot UNIQUE(ItemId,LotId),
   CONSTRAINT UQ_InventoryLiveLots_Batch UNIQUE(ItemId,BatchCode),
   CONSTRAINT CK_InventoryLiveLots_Unknown CHECK(BatchCode IS NOT NULL OR ExpiryDate IS NULL));
 CREATE TABLE dbo.InventoryLotBalances(
   StoreId INT NOT NULL,ItemId INT NOT NULL,LotId BIGINT NOT NULL,
   Quantity DECIMAL(18,3) NOT NULL CHECK(Quantity>=0),
   CONSTRAINT PK_InventoryLotBalances PRIMARY KEY(StoreId,ItemId,LotId),
   FOREIGN KEY(StoreId,ItemId) REFERENCES dbo.InventoryLotScopes(StoreId,ItemId),
   FOREIGN KEY(ItemId,LotId) REFERENCES dbo.InventoryLiveLots(ItemId,LotId));
 CREATE TABLE dbo.InventoryLotMovements(
   TransId INT NOT NULL REFERENCES dbo.Transactions(TransId),
   StoreId INT NOT NULL,ItemId INT NOT NULL,LotId BIGINT NOT NULL,
   DeltaQty DECIMAL(18,3) NOT NULL CHECK(DeltaQty<>0),
   CONSTRAINT PK_InventoryLotMovements PRIMARY KEY(TransId,StoreId,ItemId,LotId),
   FOREIGN KEY(StoreId,ItemId,LotId) REFERENCES dbo.InventoryLotBalances(StoreId,ItemId,LotId));
 CREATE TABLE dbo.InventoryLotCancellations(
   TransId INT PRIMARY KEY REFERENCES dbo.Transactions(TransId),
   CancelledAt DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
   CancelledBy INT NOT NULL REFERENCES dbo.Users(UserId));
END;
GO
IF OBJECT_ID(N'dbo.TR_StockBalances_LotGuard',N'TR') IS NULL
 EXEC(N'CREATE TRIGGER dbo.TR_StockBalances_LotGuard ON dbo.StockBalances AFTER INSERT,UPDATE,DELETE AS BEGIN
 SET NOCOUNT ON;
 IF EXISTS(SELECT 1 FROM inserted I FULL JOIN deleted D ON I.StoreId=D.StoreId AND I.ItemId=D.ItemId
 JOIN dbo.InventoryLotScopes S ON S.StoreId=COALESCE(I.StoreId,D.StoreId) AND S.ItemId=COALESCE(I.ItemId,D.ItemId)
 WHERE I.Quantity IS NULL OR D.Quantity IS NULL OR I.Quantity<>D.Quantity)
 AND COALESCE(APPLOCK_MODE(N''public'',N''InventoryLotPosting'',N''Transaction''),N''NoLock'')<>N''Exclusive''
 BEGIN
 ;THROW 51038,N''Tracked stock requires atomic lot posting.'',1;
 END
 END');
GO
IF OBJECT_ID(N'dbo.InventoryLotMovements',N'U') IS NULL OR OBJECT_ID(N'dbo.TR_StockBalances_LotGuard',N'TR') IS NULL
 THROW 51038,N'مخطط ترحيل التشغيلات غير مكتمل.',1;
GO
