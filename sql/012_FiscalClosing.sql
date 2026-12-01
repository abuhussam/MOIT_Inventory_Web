/* ============================================================================
   ERP Phase 7 — FX Revaluation (IAS 21) & Fiscal Year-End Closing (v13.6)
   100% Idempotent Incremental Script — ZERO modifications to 001..011 tables.
   ============================================================================ */
SET NOCOUNT ON;
GO

/* 1. dbo.FxRevaluationRuns */
IF OBJECT_ID(N'dbo.FxRevaluationRuns', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.FxRevaluationRuns (
        RunId           INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        RunNo           NVARCHAR(40)      NOT NULL UNIQUE,
        RevalDate       DATE              NOT NULL,
        BranchId        INT               NOT NULL CONSTRAINT FK_FXR_Branch REFERENCES dbo.Branches(BranchId),
        CurrencyId      INT               NOT NULL CONSTRAINT FK_FXR_Currency REFERENCES dbo.Currencies(CurrencyId),
        ClosingRate     DECIMAL(18,6)     NOT NULL CONSTRAINT CK_FXR_Rate CHECK (ClosingRate > 0),
        TotalNetForeign DECIMAL(18,4)     NOT NULL DEFAULT (0),
        BookValueBase   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        RevaluedBase    DECIMAL(18,4)     NOT NULL DEFAULT (0),
        GainLossBase    DECIMAL(18,4)     NOT NULL DEFAULT (0),
        JournalId       INT               NOT NULL CONSTRAINT FK_FXR_Journal REFERENCES dbo.JournalHeaders(JournalId),
        Notes           NVARCHAR(300)     NOT NULL DEFAULT (N''),
        CreatedBy       INT               NOT NULL,
        CreatedAt       DATETIME2(0)      NOT NULL CONSTRAINT DF_FXR_CreatedAt DEFAULT (SYSDATETIME())
    );
END
GO

/* 2. dbo.FiscalClosingRuns */
IF OBJECT_ID(N'dbo.FiscalClosingRuns', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.FiscalClosingRuns (
        ClosingId                 INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        FiscalYearId              INT               NOT NULL UNIQUE CONSTRAINT FK_FCR_FY REFERENCES dbo.FiscalYears(FiscalYearId),
        ClosingDate               DATE              NOT NULL,
        TotalRevenueBase          DECIMAL(18,4)     NOT NULL DEFAULT (0),
        TotalExpenseBase          DECIMAL(18,4)     NOT NULL DEFAULT (0),
        NetIncomeBase             DECIMAL(18,4)     NOT NULL DEFAULT (0),
        RetainedEarningsAccountId INT               NOT NULL CONSTRAINT FK_FCR_RE REFERENCES dbo.ChartOfAccounts(AccountId),
        ClosingJournalId          INT               NOT NULL CONSTRAINT FK_FCR_Journal REFERENCES dbo.JournalHeaders(JournalId),
        Notes                     NVARCHAR(300)     NOT NULL DEFAULT (N''),
        CreatedBy                 INT               NOT NULL,
        CreatedAt                 DATETIME2(0)      NOT NULL CONSTRAINT DF_FCR_CreatedAt DEFAULT (SYSDATETIME())
    );
END
GO

/* 3. Grant Admin RBAC Permission for FiscalClosing */
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.UserPermissions WHERE UserId = @AdminId AND ScreenName = N'FiscalClosing')
BEGIN
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    VALUES (@AdminId, N'FiscalClosing', 1, 1, 1, 1, 1);
END
GO
