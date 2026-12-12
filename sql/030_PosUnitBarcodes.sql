-- SQL Server 2014. Additive opt-in catalogue; no existing codes rewritten.
SET XACT_ABORT ON;
IF OBJECT_ID(N'dbo.PosUnitBarcodes',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PosUnitBarcodes (
        Barcode NVARCHAR(64) COLLATE Latin1_General_100_BIN2 NOT NULL,
        ItemUnitId INT NOT NULL,
        CreatedBy INT NOT NULL,
        CreatedAt DATETIME2(0) NOT NULL CONSTRAINT DF_PosUnitBarcodes_CreatedAt DEFAULT SYSUTCDATETIME(),
        CONSTRAINT PK_PosUnitBarcodes PRIMARY KEY (Barcode),
        CONSTRAINT FK_PosUnitBarcodes_ItemUnit FOREIGN KEY (ItemUnitId) REFERENCES dbo.ItemUnits(ItemUnitId)
    );
    CREATE INDEX IX_PosUnitBarcodes_ItemUnit ON dbo.PosUnitBarcodes(ItemUnitId);
END;
GO
