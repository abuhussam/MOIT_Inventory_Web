-- Prospective observed valuation; company WAC stays authoritative.
IF OBJECT_ID(N'dbo.InventoryValuationSnapshots',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.InventoryValuationSnapshots(
  SnapshotId BIGINT IDENTITY(1,1) PRIMARY KEY,
  RequestId UNIQUEIDENTIFIER NOT NULL UNIQUE,
  BusinessDate DATE NOT NULL, CapturedAt DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
  EvidenceRef NVARCHAR(200) NOT NULL CHECK(LEN(LTRIM(RTRIM(EvidenceRef)))>0),
  ActorId INT NOT NULL REFERENCES dbo.Users(UserId),
  TotalValue DECIMAL(38,4) NOT NULL CHECK(TotalValue>=0),
  LedgerValue DECIMAL(38,4) NOT NULL,
  StockRows INT NOT NULL CHECK(StockRows>=0),
  CONSTRAINT CK_InventoryValuationSnapshot_Match CHECK(TotalValue=LedgerValue));
 CREATE INDEX IX_InventoryValuationSnapshots_Date ON dbo.InventoryValuationSnapshots(BusinessDate,SnapshotId);
 CREATE TABLE dbo.InventoryValuationItems(
  SnapshotId BIGINT NOT NULL REFERENCES dbo.InventoryValuationSnapshots(SnapshotId),
  ItemId INT NOT NULL REFERENCES dbo.Items(ItemId),
  CompanyQuantity DECIMAL(38,3) NOT NULL CHECK(CompanyQuantity>=0),
  CompanyValue DECIMAL(18,4) NOT NULL CHECK(CompanyValue>=0),
  CONSTRAINT PK_InventoryValuationItems PRIMARY KEY(SnapshotId,ItemId));
 CREATE TABLE dbo.InventoryValuationStores(
  SnapshotId BIGINT NOT NULL REFERENCES dbo.InventoryValuationSnapshots(SnapshotId),
  StoreId INT NOT NULL REFERENCES dbo.Stores(StoreId),
  ItemId INT NOT NULL, Quantity DECIMAL(18,3) NOT NULL CHECK(Quantity>=0),
  AllocatedValue DECIMAL(18,4) NOT NULL CHECK(AllocatedValue>=0),
  CONSTRAINT CK_InventoryValuationStores_Zero CHECK(Quantity<>0 OR AllocatedValue=0),
  CONSTRAINT PK_InventoryValuationStores PRIMARY KEY(SnapshotId,StoreId,ItemId),
  FOREIGN KEY(SnapshotId,ItemId) REFERENCES dbo.InventoryValuationItems(SnapshotId,ItemId));
 CREATE INDEX IX_InventoryValuationStores_Store ON dbo.InventoryValuationStores(StoreId,SnapshotId) INCLUDE(AllocatedValue);
END;
GO
IF OBJECT_ID(N'dbo.InventoryValuationStores',N'U') IS NULL OR OBJECT_ID(N'dbo.InventoryValuationItems',N'U') IS NULL
 THROW 51040,N'مخطط أدلة تقييم المخزون غير مكتمل.',1;
GO
