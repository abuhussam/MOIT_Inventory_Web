-- Annual physical count redistribution: no financial or stock-total posting.
IF OBJECT_ID(N'dbo.InventoryLotReclassifications',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.InventoryLotReclassifications(
  InventoryId INT NOT NULL REFERENCES dbo.AnnualInventorySessions(InventoryId),
  StoreId INT NOT NULL, ItemId INT NOT NULL, LotId BIGINT NOT NULL,
  DeltaQty DECIMAL(18,3) NOT NULL CHECK(DeltaQty<>0),
  EvidenceRef NVARCHAR(200) NOT NULL CHECK(LEN(LTRIM(RTRIM(EvidenceRef)))>0),
  ActorId INT NOT NULL REFERENCES dbo.Users(UserId),
  RecordedAt DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
  CONSTRAINT PK_InventoryLotReclassifications PRIMARY KEY(InventoryId,StoreId,ItemId,LotId),
  FOREIGN KEY(StoreId,ItemId,LotId) REFERENCES dbo.InventoryLotBalances(StoreId,ItemId,LotId));
END;
GO
IF OBJECT_ID(N'dbo.InventoryLotReclassifications',N'U') IS NULL
 THROW 51039,N'مخطط إعادة تصنيف التشغيلات غير مكتمل.',1;
GO
