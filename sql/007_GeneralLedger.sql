-- ============================================================================
-- 007_GeneralLedger.sql — ERP Phase 2 General Ledger & Double-Entry Journals
-- Idempotent upgrade; zero modifications to existing tables (001–006).
-- ============================================================================

IF OBJECT_ID(N'dbo.JournalHeaders', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.JournalHeaders (
        JournalId INT IDENTITY(1,1) PRIMARY KEY,
        JournalNo NVARCHAR(40) NOT NULL UNIQUE,
        JournalDate DATE NOT NULL,
        FiscalYearId INT NOT NULL FOREIGN KEY REFERENCES dbo.FiscalYears(FiscalYearId),
        PeriodId INT NOT NULL FOREIGN KEY REFERENCES dbo.FiscalPeriods(PeriodId),
        BranchId INT NOT NULL FOREIGN KEY REFERENCES dbo.Branches(BranchId),
        SourceModule NVARCHAR(30) NOT NULL DEFAULT N'MANUAL',
        SourceRefId INT NULL,
        Description NVARCHAR(400) NOT NULL DEFAULT N'',
        Status NVARCHAR(20) NOT NULL DEFAULT N'POSTED' CHECK (Status IN (N'DRAFT', N'POSTED', N'REVERSED')),
        TotalDebitBase DECIMAL(18,4) NOT NULL DEFAULT 0,
        TotalCreditBase DECIMAL(18,4) NOT NULL DEFAULT 0,
        ReversedByJournalId INT NULL FOREIGN KEY REFERENCES dbo.JournalHeaders(JournalId),
        CreatedBy INT NOT NULL FOREIGN KEY REFERENCES dbo.Users(UserId),
        PostedBy INT NULL FOREIGN KEY REFERENCES dbo.Users(UserId),
        PostedAt DATETIME2 NULL,
        CreatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
        CONSTRAINT CK_JournalHeaders_Balanced CHECK (Status = N'DRAFT' OR ABS(TotalDebitBase - TotalCreditBase) <= 0.0001)
    );
    CREATE INDEX IX_JournalHeaders_Date_Status ON dbo.JournalHeaders(JournalDate DESC, Status);
END
GO

IF OBJECT_ID(N'dbo.JournalLines', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.JournalLines (
        LineId INT IDENTITY(1,1) PRIMARY KEY,
        JournalId INT NOT NULL FOREIGN KEY REFERENCES dbo.JournalHeaders(JournalId) ON DELETE CASCADE,
        [LineNo] INT NOT NULL,
        AccountId INT NOT NULL FOREIGN KEY REFERENCES dbo.ChartOfAccounts(AccountId),
        CostCenterId INT NULL FOREIGN KEY REFERENCES dbo.CostCenters(CostCenterId),
        CurrencyId INT NOT NULL FOREIGN KEY REFERENCES dbo.Currencies(CurrencyId),
        ExchangeRate DECIMAL(18,6) NOT NULL DEFAULT 1 CHECK (ExchangeRate > 0),
        DebitForeign DECIMAL(18,4) NOT NULL DEFAULT 0 CHECK (DebitForeign >= 0),
        CreditForeign DECIMAL(18,4) NOT NULL DEFAULT 0 CHECK (CreditForeign >= 0),
        DebitBase DECIMAL(18,4) NOT NULL DEFAULT 0 CHECK (DebitBase >= 0),
        CreditBase DECIMAL(18,4) NOT NULL DEFAULT 0 CHECK (CreditBase >= 0),
        LineNotes NVARCHAR(300) NOT NULL DEFAULT N'',
        CONSTRAINT CK_JournalLines_OneSide CHECK (NOT (DebitForeign > 0 AND CreditForeign > 0))
    );
    CREATE INDEX IX_JournalLines_Account_Journal ON dbo.JournalLines(AccountId, JournalId);
END
GO

IF OBJECT_ID(N'dbo.AccountingSettings', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.AccountingSettings (
        SettingKey NVARCHAR(60) PRIMARY KEY,
        AccountId INT NOT NULL FOREIGN KEY REFERENCES dbo.ChartOfAccounts(AccountId),
        UpdatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME()
    );
END
GO

-- Seed default control accounts mapping if empty
IF NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings)
BEGIN
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId)
    SELECT M.SettingKey, C.AccountId
    FROM (VALUES
        (N'CASH_PARENT', N'1101'),
        (N'BANK_PARENT', N'1102'),
        (N'PDC_RECEIVABLE', N'1103'),
        (N'CUSTOMERS_CONTROL', N'1104'),
        (N'INVENTORY_ASSET', N'1105'),
        (N'EMPLOYEE_ADVANCES', N'1106'),
        (N'SUPPLIERS_CONTROL', N'2101'),
        (N'RETAINED_EARNINGS', N'3103'),
        (N'CURRENT_PNL', N'3104'),
        (N'SALES_REVENUE', N'4101'),
        (N'SALES_RETURNS', N'4102'),
        (N'SALES_DISCOUNT', N'4103'),
        (N'FX_GAIN', N'4202'),
        (N'COGS', N'5101'),
        (N'INVENTORY_VARIANCE', N'5102'),
        (N'FX_LOSS', N'5204')
    ) AS M(SettingKey, AccountCode)
    INNER JOIN dbo.ChartOfAccounts C ON C.AccountCode = M.AccountCode;
END
GO

-- Grant admin permissions for Phase 2 screens
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL
BEGIN
    DECLARE @S TABLE (ScreenName NVARCHAR(100));
    INSERT INTO @S VALUES (N'GeneralJournal'), (N'AccountLedger');
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminId, S.ScreenName, 1, 1, 1, 1, 1
    FROM @S S
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.UserPermissions UP WHERE UP.UserId = @AdminId AND UP.ScreenName = S.ScreenName
    );
END
GO
