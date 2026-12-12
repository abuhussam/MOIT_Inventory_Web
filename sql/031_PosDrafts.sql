-- SQL Server 2014-compatible server-side POS draft state; no financial effects.
SET XACT_ABORT ON;
IF OBJECT_ID(N'dbo.PosDrafts',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PosDrafts (
        DraftId UNIQUEIDENTIFIER NOT NULL CONSTRAINT PK_PosDrafts PRIMARY KEY,
        OwnerId INT NOT NULL,
        BranchId INT NOT NULL CONSTRAINT FK_PosDrafts_Branch REFERENCES dbo.Branches(BranchId),
        StoreId INT NOT NULL CONSTRAINT FK_PosDrafts_Store REFERENCES dbo.Stores(StoreId),
        Status NVARCHAR(16) NOT NULL CONSTRAINT CK_PosDrafts_Status CHECK (Status IN (N'SUSPENDED',N'CLAIMED',N'POSTED')),
        ClaimId UNIQUEIDENTIFIER NULL,
        Revision INT NOT NULL CONSTRAINT CK_PosDrafts_Revision CHECK(Revision>0),
        PayloadJson NVARCHAR(MAX) NOT NULL,
        SnapshotJson NVARCHAR(MAX) NOT NULL,
        InvoiceId INT NULL CONSTRAINT FK_PosDrafts_Invoice REFERENCES dbo.SalesInvoices(InvoiceId),
        CreatedAt DATETIME2(0) NOT NULL CONSTRAINT DF_PosDrafts_CreatedAt DEFAULT SYSUTCDATETIME(),
        UpdatedAt DATETIME2(0) NOT NULL CONSTRAINT DF_PosDrafts_UpdatedAt DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_PosDrafts_State CHECK (
            (Status=N'SUSPENDED' AND ClaimId IS NULL AND InvoiceId IS NULL)
            OR (Status=N'CLAIMED' AND ClaimId IS NOT NULL AND InvoiceId IS NULL)
            OR (Status=N'POSTED' AND ClaimId IS NOT NULL AND InvoiceId IS NOT NULL)
        )
    );
    CREATE INDEX IX_PosDrafts_OwnerBranchStatus ON dbo.PosDrafts(OwnerId,BranchId,Status,UpdatedAt);
END;
GO
