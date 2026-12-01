/* ============================================================================
   ERP Phase 6 — Financial Statements & AR/AP Aging Views & RBAC (v13.5)
   100% Idempotent Incremental Script — ZERO modifications to 001..010 tables.
   ============================================================================ */
SET NOCOUNT ON;
GO

/* 1. Indexed-friendly GL Reporting View */
IF OBJECT_ID(N'dbo.vw_GLAccountActivity', N'V') IS NOT NULL
    DROP VIEW dbo.vw_GLAccountActivity;
GO

CREATE VIEW dbo.vw_GLAccountActivity AS
SELECT
    H.JournalId,
    H.JournalNo,
    H.JournalDate,
    H.BranchId,
    H.Status,
    L.AccountId,
    A.AccountCode,
    A.AccountName,
    A.RootType,
    A.AccountNature,
    L.CostCenterId,
    L.DebitBase,
    L.CreditBase
FROM dbo.JournalLines L
INNER JOIN dbo.JournalHeaders H ON H.JournalId = L.JournalId
INNER JOIN dbo.ChartOfAccounts A ON A.AccountId = L.AccountId
WHERE H.Status IN (N'POSTED', N'REVERSED');
GO

/* 2. Grant Admin RBAC Permissions for Phase 6 Screens */
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL
BEGIN
    DECLARE @Screens TABLE (ScreenName NVARCHAR(100));
    INSERT INTO @Screens VALUES (N'FinancialStatements'), (N'AgingReports');
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminId, S.ScreenName, 1, 1, 1, 1, 1
    FROM @Screens S
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.UserPermissions UP WHERE UP.UserId = @AdminId AND UP.ScreenName = S.ScreenName
    );
END
GO
