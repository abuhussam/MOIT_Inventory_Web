-- Complete the initial administrator catalog only before first provisioning.
-- Never grant missing privileges to active users or overwrite explicit denials.
SET NOCOUNT ON;
DECLARE @InitialAdmin int = (SELECT UserId FROM dbo.Users WHERE Username=N'admin'
    AND IsActive=0 AND PasswordHash=N'!MOIT_UNPROVISIONED!');
IF @InitialAdmin IS NOT NULL
BEGIN
    INSERT dbo.UserPermissions(UserId,ScreenName,CanView,CanAdd,CanEdit,CanDelete,CanPrint)
    SELECT @InitialAdmin, S.ScreenName,1,1,1,1,1
    FROM (VALUES
        (N'Dashboard'),
        (N'ExecutiveKPIs'),
        (N'Transactions'),
        (N'AnnualInventory'),
        (N'Reports'),
        (N'TransactionReportsAdvanced'),
        (N'Stores'),
        (N'Categories'),
        (N'Items'),
        (N'Units'),
        (N'TransactionLookups'),
        (N'TransactionDirectors'),
        (N'DirectedEntities'),
        (N'Drivers'),
        (N'Sectors'),
        (N'Vehicles'),
        (N'Archive'),
        (N'ArchiveReports'),
        (N'ArchiveSecurityGroups'),
        (N'ArchiveSecret'),
        (N'Users'),
        (N'Customers'),
        (N'SalesInvoices'),
        (N'QuickPOS'),
        (N'Suppliers'),
        (N'PurchaseInvoices'),
        (N'TreasurySetup'),
        (N'TreasuryVouchers'),
        (N'ChequesRegister'),
        (N'FiscalClosing'),
        (N'FinancialStatements'),
        (N'AgingReports'),
        (N'GeneralJournal'),
        (N'AccountLedger'),
        (N'ChartOfAccounts'),
        (N'CostCenters'),
        (N'Currencies'),
        (N'FiscalPeriods'),
        (N'Branches'),
        (N'AuditLog'),
        (N'BackupRestore'),
        (N'OrganizationSettings'),
        (N'VatReturn'),
        (N'PartialReturns'),
        (N'FixedAssets'),
        (N'ApprovalsCenter'),
        (N'AccountantGuide')
    ) S(ScreenName)
    WHERE NOT EXISTS (SELECT 1 FROM dbo.UserPermissions P WHERE P.UserId=@InitialAdmin AND P.ScreenName=S.ScreenName);
END;
