/* ============================================================================
   ERP Phase 9 (v17.0) — Advanced Groups & Hierarchical Posting Profiles
   Idempotent SQL Server Migration — ZERO modifications to legacy 001-005 tables
   ============================================================================ */
SET NOCOUNT ON;
GO

/* 1. Supplier Groups (مجموعات الموردين) */
IF OBJECT_ID('dbo.SupplierGroups', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.SupplierGroups (
        GroupID                     INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        GroupCode                   NVARCHAR(32)  NOT NULL UNIQUE,
        GroupName                   NVARCHAR(160) NOT NULL,
        ParentPayableAccountID      INT           NULL,
        DefaultCurrencyID           INT           NULL,
        PaymentTermsDays            INT           NOT NULL DEFAULT(30),
        DefaultLandedCostAccountID  INT           NULL,
        IsActive                    BIT           NOT NULL DEFAULT(1),
        CreatedAt                   DATETIME2(0)  NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

/* 2. Customer Groups (مجموعات العملاء) */
IF OBJECT_ID('dbo.CustomerGroups', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.CustomerGroups (
        GroupID                     INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        GroupCode                   NVARCHAR(32)  NOT NULL UNIQUE,
        GroupName                   NVARCHAR(160) NOT NULL,
        ParentReceivableAccountID   INT           NULL,
        DefaultCreditLimit          DECIMAL(18,2) NOT NULL DEFAULT(0),
        DefaultDiscountPct          DECIMAL(6,2)  NOT NULL DEFAULT(0),
        PriceTierCode               NVARCHAR(32)  NOT NULL DEFAULT(N'STANDARD'),
        IsActive                    BIT           NOT NULL DEFAULT(1),
        CreatedAt                   DATETIME2(0)  NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

/* 3. Store / Warehouse Groups (مجموعات المخازن + جدول الربط الجانبي) */
IF OBJECT_ID('dbo.StoreGroups', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.StoreGroups (
        GroupID                         INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        GroupCode                       NVARCHAR(32)  NOT NULL UNIQUE,
        GroupName                       NVARCHAR(160) NOT NULL,
        InventoryAccountID              INT           NULL,
        InternalIssueExpenseAccountID   INT           NULL,
        VarianceAccountID               INT           NULL,
        AutoPostInternalIssue           BIT           NOT NULL DEFAULT(0),
        IsActive                        BIT           NOT NULL DEFAULT(1),
        CreatedAt                       DATETIME2(0)  NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

IF OBJECT_ID('dbo.StoreGroupMap', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.StoreGroupMap (
        StoreID     INT NOT NULL PRIMARY KEY,
        GroupID     INT NOT NULL FOREIGN KEY REFERENCES dbo.StoreGroups(GroupID),
        UpdatedAt   DATETIME2(0) NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

/* 4. Item Accounting Groups (مجموعات الأصناف المحاسبية + ربط التصنيفات) */
IF OBJECT_ID('dbo.ItemAccountingGroups', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.ItemAccountingGroups (
        GroupID                 INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        GroupCode               NVARCHAR(32)  NOT NULL UNIQUE,
        GroupName               NVARCHAR(160) NOT NULL,
        InventoryAccountID      INT           NULL,
        SalesRevenueAccountID   INT           NULL,
        CogsAccountID           INT           NULL,
        VarianceAccountID       INT           NULL,
        IsActive                BIT           NOT NULL DEFAULT(1),
        CreatedAt               DATETIME2(0)  NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

IF OBJECT_ID('dbo.CategoryAccountingMap', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.CategoryAccountingMap (
        CategoryID  INT NOT NULL PRIMARY KEY,
        GroupID     INT NOT NULL FOREIGN KEY REFERENCES dbo.ItemAccountingGroups(GroupID),
        UpdatedAt   DATETIME2(0) NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

/* 5. Account Reporting/Control Groups (مجموعات الحسابات التحليلية) */
IF OBJECT_ID('dbo.AccountGroups', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.AccountGroups (
        AccountGroupID  INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        GroupCode       NVARCHAR(32)  NOT NULL UNIQUE,
        GroupName       NVARCHAR(160) NOT NULL,
        GroupType       NVARCHAR(32)  NOT NULL DEFAULT(N'REPORTING')
            CHECK (GroupType IN (N'REPORTING', N'CASHFLOW', N'TREASURY_SCOPE', N'EXPENSE_CONTROL')),
        Description     NVARCHAR(300) NOT NULL DEFAULT(N''),
        IsActive        BIT           NOT NULL DEFAULT(1),
        CreatedAt       DATETIME2(0)  NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

IF OBJECT_ID('dbo.AccountGroupMap', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.AccountGroupMap (
        AccountID       INT NOT NULL,
        AccountGroupID  INT NOT NULL FOREIGN KEY REFERENCES dbo.AccountGroups(AccountGroupID),
        PRIMARY KEY (AccountID, AccountGroupID)
    );
END;
GO

/* 6. Recurring Journal Templates (قوالب القيود المتكررة) */
IF OBJECT_ID('dbo.RecurringJournalTemplates', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.RecurringJournalTemplates (
        TemplateID      INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        TemplateCode    NVARCHAR(32)  NOT NULL UNIQUE,
        TemplateName    NVARCHAR(160) NOT NULL,
        Description     NVARCHAR(300) NOT NULL DEFAULT(N''),
        Frequency       NVARCHAR(24)  NOT NULL DEFAULT(N'MONTHLY')
            CHECK (Frequency IN (N'MONTHLY', N'QUARTERLY', N'YEARLY', N'ON_DEMAND')),
        DefaultBranchID INT           NULL,
        IsActive        BIT           NOT NULL DEFAULT(1),
        CreatedAt       DATETIME2(0)  NOT NULL DEFAULT(SYSUTCDATETIME())
    );
END;
GO

IF OBJECT_ID('dbo.RecurringJournalLines', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.RecurringJournalLines (
        LineID          INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        TemplateID      INT           NOT NULL FOREIGN KEY REFERENCES dbo.RecurringJournalTemplates(TemplateID) ON DELETE CASCADE,
        [LineNo]          INT           NOT NULL,
        AccountID       INT           NOT NULL,
        CostCenterID    INT           NULL,
        DebitAmount     DECIMAL(18,2) NOT NULL DEFAULT(0),
        CreditAmount    DECIMAL(18,2) NOT NULL DEFAULT(0),
        LineNotes       NVARCHAR(250) NOT NULL DEFAULT(N'')
    );
END;
GO

/* 7. Backward-Compatible Nullable Group Links on ERP Suppliers & Customers */
IF OBJECT_ID('dbo.Suppliers', 'U') IS NOT NULL AND COL_LENGTH('dbo.Suppliers', 'SupplierGroupID') IS NULL
    ALTER TABLE dbo.Suppliers ADD SupplierGroupID INT NULL;
GO

IF OBJECT_ID('dbo.Customers', 'U') IS NOT NULL AND COL_LENGTH('dbo.Customers', 'CustomerGroupID') IS NULL
    ALTER TABLE dbo.Customers ADD CustomerGroupID INT NULL;
GO

/* 8. Smart Accounting Seed Data (Idempotent) */
DECLARE @AccAP INT = (SELECT TOP 1 AccountID FROM dbo.ChartOfAccounts WHERE AccountCode = N'2101');
DECLARE @AccAR INT = (SELECT TOP 1 AccountID FROM dbo.ChartOfAccounts WHERE AccountCode = N'1104');
DECLARE @AccInv INT = (SELECT TOP 1 AccountID FROM dbo.ChartOfAccounts WHERE AccountCode = N'1105');
DECLARE @AccRev INT = (SELECT TOP 1 AccountID FROM dbo.ChartOfAccounts WHERE AccountCode = N'4101');
DECLARE @AccCogs INT = (SELECT TOP 1 AccountID FROM dbo.ChartOfAccounts WHERE AccountCode = N'5101');
DECLARE @AccExp INT = (SELECT TOP 1 AccountID FROM dbo.ChartOfAccounts WHERE AccountCode = N'5201');
DECLARE @BaseCur INT = (SELECT TOP 1 CurrencyID FROM dbo.Currencies WHERE IsBase = 1);

IF NOT EXISTS (SELECT 1 FROM dbo.SupplierGroups WHERE GroupCode = N'SUP-LOC')
    INSERT INTO dbo.SupplierGroups (GroupCode, GroupName, ParentPayableAccountID, DefaultCurrencyID, PaymentTermsDays)
    VALUES (N'SUP-LOC', N'موردون محليون', @AccAP, @BaseCur, 30);

IF NOT EXISTS (SELECT 1 FROM dbo.SupplierGroups WHERE GroupCode = N'SUP-EXT')
    INSERT INTO dbo.SupplierGroups (GroupCode, GroupName, ParentPayableAccountID, DefaultCurrencyID, PaymentTermsDays)
    VALUES (N'SUP-EXT', N'موردون خارجيون واستيراد', @AccAP, @BaseCur, 60);

IF NOT EXISTS (SELECT 1 FROM dbo.SupplierGroups WHERE GroupCode = N'SUP-SRV')
    INSERT INTO dbo.SupplierGroups (GroupCode, GroupName, ParentPayableAccountID, DefaultCurrencyID, PaymentTermsDays)
    VALUES (N'SUP-SRV', N'موردو خدمات ونقل وتخليص', @AccAP, @BaseCur, 15);

IF NOT EXISTS (SELECT 1 FROM dbo.CustomerGroups WHERE GroupCode = N'CUS-WHL')
    INSERT INTO dbo.CustomerGroups (GroupCode, GroupName, ParentReceivableAccountID, DefaultCreditLimit, DefaultDiscountPct, PriceTierCode)
    VALUES (N'CUS-WHL', N'عملاء الجملة', @AccAR, 250000, 5.00, N'WHOLESALE');

IF NOT EXISTS (SELECT 1 FROM dbo.CustomerGroups WHERE GroupCode = N'CUS-RET')
    INSERT INTO dbo.CustomerGroups (GroupCode, GroupName, ParentReceivableAccountID, DefaultCreditLimit, DefaultDiscountPct, PriceTierCode)
    VALUES (N'CUS-RET', N'عملاء التجزئة والنقدي', @AccAR, 0, 0.00, N'RETAIL');

IF NOT EXISTS (SELECT 1 FROM dbo.CustomerGroups WHERE GroupCode = N'CUS-CORP')
    INSERT INTO dbo.CustomerGroups (GroupCode, GroupName, ParentReceivableAccountID, DefaultCreditLimit, DefaultDiscountPct, PriceTierCode)
    VALUES (N'CUS-CORP', N'الشركات والمؤسسات الآجلة', @AccAR, 500000, 2.50, N'CORPORATE');

IF NOT EXISTS (SELECT 1 FROM dbo.StoreGroups WHERE GroupCode = N'STR-COM')
    INSERT INTO dbo.StoreGroups (GroupCode, GroupName, InventoryAccountID, InternalIssueExpenseAccountID, VarianceAccountID, AutoPostInternalIssue)
    VALUES (N'STR-COM', N'مخازن البضاعة التجارية', @AccInv, @AccExp, @AccCogs, 0);

IF NOT EXISTS (SELECT 1 FROM dbo.StoreGroups WHERE GroupCode = N'STR-MNT')
    INSERT INTO dbo.StoreGroups (GroupCode, GroupName, InventoryAccountID, InternalIssueExpenseAccountID, VarianceAccountID, AutoPostInternalIssue)
    VALUES (N'STR-MNT', N'مخازن قطع الغيار والزيوت الداخلية', @AccInv, @AccExp, @AccExp, 1);

IF NOT EXISTS (SELECT 1 FROM dbo.ItemAccountingGroups WHERE GroupCode = N'ITM-GEN')
    INSERT INTO dbo.ItemAccountingGroups (GroupCode, GroupName, InventoryAccountID, SalesRevenueAccountID, CogsAccountID, VarianceAccountID)
    VALUES (N'ITM-GEN', N'البضاعة التجارية العامة', @AccInv, @AccRev, @AccCogs, @AccCogs);

IF NOT EXISTS (SELECT 1 FROM dbo.ItemAccountingGroups WHERE GroupCode = N'ITM-OIL')
    INSERT INTO dbo.ItemAccountingGroups (GroupCode, GroupName, InventoryAccountID, SalesRevenueAccountID, CogsAccountID, VarianceAccountID)
    VALUES (N'ITM-OIL', N'الزيوت والفلاتر ومواد الصيانة', @AccInv, @AccRev, @AccCogs, @AccExp);

IF NOT EXISTS (SELECT 1 FROM dbo.AccountGroups WHERE GroupCode = N'AG-CF-OPS')
    INSERT INTO dbo.AccountGroups (GroupCode, GroupName, GroupType, Description)
    VALUES (N'AG-CF-OPS', N'التدفقات النقدية التشغيلية', N'CASHFLOW', N'حسابات الإيرادات والمصروفات التشغيلية لتقرير التدفقات');

IF NOT EXISTS (SELECT 1 FROM dbo.AccountGroups WHERE GroupCode = N'AG-TRS-ALLOW')
    INSERT INTO dbo.AccountGroups (GroupCode, GroupName, GroupType, Description)
    VALUES (N'AG-TRS-ALLOW', N'الحسابات المسموح ظهورها في الخزينة', N'TREASURY_SCOPE', N'تقييد الحسابات المقابلة المتاحة لأمناء الصناديق');
GO
