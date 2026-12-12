-- SQL Server 2014. Additive cashier cash-control records; no GL write.
IF OBJECT_ID(N'dbo.PosShifts',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PosShifts (
        ShiftId UNIQUEIDENTIFIER NOT NULL CONSTRAINT PK_PosShifts PRIMARY KEY,
        OwnerId INT NOT NULL,
        BranchId INT NOT NULL REFERENCES dbo.Branches(BranchId),
        StoreId INT NOT NULL REFERENCES dbo.Stores(StoreId),
        CashBoxId INT NOT NULL REFERENCES dbo.CashBoxes(CashBoxId),
        AccountId INT NOT NULL REFERENCES dbo.ChartOfAccounts(AccountId),
        CurrencyId INT NOT NULL REFERENCES dbo.Currencies(CurrencyId),
        DeviceLabel NVARCHAR(80) NOT NULL,
        BusinessDate DATE NOT NULL,
        OpenedAt DATETIME2(3) NOT NULL CONSTRAINT DF_PosShifts_OpenedAt DEFAULT SYSUTCDATETIME(),
        OpeningCount DECIMAL(18,4) NOT NULL CHECK(OpeningCount>=0),
        OpeningGL DECIMAL(18,4) NOT NULL,
        Status NVARCHAR(8) NOT NULL CHECK(Status IN(N'OPEN',N'CLOSED')),
        ClosedAt DATETIME2(3) NULL,
        CloseRequestId UNIQUEIDENTIFIER NULL,
        ClosingGL DECIMAL(18,4) NULL,
        ExpectedCash DECIMAL(18,4) NULL,
        CountedCash DECIMAL(18,4) NULL CHECK(CountedCash>=0),
        Difference DECIMAL(18,4) NULL,
        DifferenceReason NVARCHAR(400) NULL,
        ClosedBy INT NULL,
        CONSTRAINT CK_PosShifts_CloseState CHECK(
          (Status=N'OPEN' AND ClosedAt IS NULL AND CloseRequestId IS NULL AND ClosingGL IS NULL AND ExpectedCash IS NULL AND CountedCash IS NULL AND Difference IS NULL AND DifferenceReason IS NULL AND ClosedBy IS NULL)
          OR (Status=N'CLOSED' AND ClosedAt IS NOT NULL AND CloseRequestId IS NOT NULL AND ClosingGL IS NOT NULL AND ExpectedCash IS NOT NULL AND CountedCash IS NOT NULL AND Difference IS NOT NULL AND DifferenceReason IS NOT NULL AND ClosedBy IS NOT NULL
              AND Difference=CountedCash-ExpectedCash AND (Difference=0 OR LEN(DifferenceReason)>0)))
    );
    CREATE UNIQUE INDEX UX_PosShifts_OpenOwner ON dbo.PosShifts(OwnerId) WHERE Status=N'OPEN';
    CREATE UNIQUE INDEX UX_PosShifts_OpenAccount ON dbo.PosShifts(AccountId) WHERE Status=N'OPEN';
END;
GO
IF COL_LENGTH(N'dbo.PosDrafts',N'ShiftId') IS NULL
BEGIN
    ALTER TABLE dbo.PosDrafts ADD ShiftId UNIQUEIDENTIFIER NULL REFERENCES dbo.PosShifts(ShiftId);
END;
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.PosDrafts') AND name=N'IX_PosDrafts_ShiftStatus')
    CREATE INDEX IX_PosDrafts_ShiftStatus ON dbo.PosDrafts(ShiftId,Status);
GO
