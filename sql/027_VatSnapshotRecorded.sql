-- Explicit marker for trusted invoice line tax snapshots. Historical rows remain unmarked.
SET NOCOUNT ON;
IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'VatSnapshotRecorded') IS NULL
    ALTER TABLE dbo.SalesInvoiceLines ADD VatSnapshotRecorded BIT NOT NULL CONSTRAINT DF_SalesLines_SnapshotRecorded DEFAULT (0);
IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'VatSnapshotRecorded') IS NULL
    ALTER TABLE dbo.PurchaseInvoiceLines ADD VatSnapshotRecorded BIT NOT NULL CONSTRAINT DF_PurchLines_SnapshotRecorded DEFAULT (0);
