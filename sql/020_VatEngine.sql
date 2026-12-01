/* ============================================================================
   020_VatEngine.sql
   v19.0 Phase 2 — Value Added Tax (VAT) Engine & Accounts
   Target: Microsoft SQL Server 2014 (Compatibility Level 120), 100% Idempotent
   Accounts (Zero Conflict with 2105 Salaries Payable):
     - 1107   : ضريبة القيمة المضافة — مدخلات (قابلة للاسترداد) [ASSET / DEBIT]
     - 210401 : ضريبة القيمة المضافة — مخرجات (المبيعات)        [LIABILITY / CREDIT under 2104]
   ============================================================================ */
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @A11 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'11');
DECLARE @A2104 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'2104');
DECLARE @A21 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'21');

IF @A11 IS NULL OR @A21 IS NULL
BEGIN
    THROW 51020, N'تعذّر تنفيذ 020_VatEngine.sql: شجرة الحسابات الأساسية (006_AccountingCore.sql) غير مكتملة.', 1;
END

-- 1. Input VAT Recoverable Account (1107) — Current Asset
IF NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'1107')
BEGIN
    INSERT INTO dbo.ChartOfAccounts
        (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'1107', N'ضريبة القيمة المضافة — مدخلات (قابلة للاسترداد)', @A11, N'ASSET', N'DEBIT', 1, 0, 1, 1);
END

-- 2. Output VAT Payable Account (210401) — Current Liability under 2104 (Taxes Payable)
IF NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'210401')
BEGIN
    INSERT INTO dbo.ChartOfAccounts
        (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'210401', N'ضريبة القيمة المضافة — مخرجات (المبيعات)', ISNULL(@A2104, @A21), N'LIABILITY', N'CREDIT', 1, 0, 1, 1);
END

-- 3. Register VAT_INPUT and VAT_OUTPUT in dbo.AccountingSettings
DECLARE @VatInputId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'1107');
DECLARE @VatOutputId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'210401');

IF @VatInputId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'VAT_INPUT')
BEGIN
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'VAT_INPUT', @VatInputId);
END

IF @VatOutputId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'VAT_OUTPUT')
BEGIN
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'VAT_OUTPUT', @VatOutputId);
END

-- 4. Additive VAT columns on dbo.SalesInvoices
IF OBJECT_ID(N'dbo.SalesInvoices', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.SalesInvoices', N'VatMode') IS NULL
        ALTER TABLE dbo.SalesInvoices ADD VatMode NVARCHAR(20) NOT NULL CONSTRAINT DF_SalesInvoices_VatMode DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.SalesInvoices', N'VatTreatment') IS NULL
        ALTER TABLE dbo.SalesInvoices ADD VatTreatment NVARCHAR(20) NOT NULL CONSTRAINT DF_SalesInvoices_VatTreatment DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.SalesInvoices', N'VatRate') IS NULL
        ALTER TABLE dbo.SalesInvoices ADD VatRate DECIMAL(9,4) NOT NULL CONSTRAINT DF_SalesInvoices_VatRate DEFAULT (0);
    IF COL_LENGTH(N'dbo.SalesInvoices', N'TaxableBase') IS NULL
        ALTER TABLE dbo.SalesInvoices ADD TaxableBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesInvoices_TaxableBase DEFAULT (0);
    IF COL_LENGTH(N'dbo.SalesInvoices', N'VatAmountBase') IS NULL
        ALTER TABLE dbo.SalesInvoices ADD VatAmountBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesInvoices_VatAmountBase DEFAULT (0);
END

-- 5. Additive VAT columns on dbo.PurchaseInvoices
IF OBJECT_ID(N'dbo.PurchaseInvoices', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.PurchaseInvoices', N'VatMode') IS NULL
        ALTER TABLE dbo.PurchaseInvoices ADD VatMode NVARCHAR(20) NOT NULL CONSTRAINT DF_PurchaseInvoices_VatMode DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.PurchaseInvoices', N'VatTreatment') IS NULL
        ALTER TABLE dbo.PurchaseInvoices ADD VatTreatment NVARCHAR(20) NOT NULL CONSTRAINT DF_PurchaseInvoices_VatTreatment DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.PurchaseInvoices', N'VatRate') IS NULL
        ALTER TABLE dbo.PurchaseInvoices ADD VatRate DECIMAL(9,4) NOT NULL CONSTRAINT DF_PurchaseInvoices_VatRate DEFAULT (0);
    IF COL_LENGTH(N'dbo.PurchaseInvoices', N'TaxableBase') IS NULL
        ALTER TABLE dbo.PurchaseInvoices ADD TaxableBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchaseInvoices_TaxableBase DEFAULT (0);
    IF COL_LENGTH(N'dbo.PurchaseInvoices', N'VatAmountBase') IS NULL
        ALTER TABLE dbo.PurchaseInvoices ADD VatAmountBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchaseInvoices_VatAmountBase DEFAULT (0);
END

-- 6. Strict Schema Gate Verification (THROW 51020)
IF NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'1107')
   OR NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'210401')
   OR NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'VAT_INPUT')
   OR NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'VAT_OUTPUT')
   OR COL_LENGTH(N'dbo.SalesInvoices', N'VatAmountBase') IS NULL
   OR COL_LENGTH(N'dbo.PurchaseInvoices', N'VatAmountBase') IS NULL
BEGIN
    THROW 51020, N'فشل التحقق من مخطط ضريبة القيمة المضافة (020_VatEngine.sql).', 1;
END
GO
