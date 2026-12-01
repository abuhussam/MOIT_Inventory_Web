-- ============================================================================
-- 006_AccountingCore.sql — ERP Phase 1 Financial Core (Idempotent Upgrade)
-- Zero modifications to existing Inventory & Archive tables (001–005).
-- ============================================================================

IF OBJECT_ID(N'dbo.Branches', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Branches (
        BranchId INT IDENTITY(1,1) PRIMARY KEY,
        BranchCode NVARCHAR(30) NOT NULL UNIQUE,
        BranchName NVARCHAR(150) NOT NULL,
        Address NVARCHAR(250) NULL,
        Phone NVARCHAR(50) NULL,
        IsMain BIT NOT NULL DEFAULT 0,
        IsActive BIT NOT NULL DEFAULT 1,
        CreatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME()
    );
END
GO

IF OBJECT_ID(N'dbo.BranchStores', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.BranchStores (
        BranchId INT NOT NULL FOREIGN KEY REFERENCES dbo.Branches(BranchId) ON DELETE CASCADE,
        StoreId INT NOT NULL FOREIGN KEY REFERENCES dbo.Stores(StoreId),
        CONSTRAINT PK_BranchStores PRIMARY KEY (BranchId, StoreId)
    );
END
GO

IF OBJECT_ID(N'dbo.Currencies', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Currencies (
        CurrencyId INT IDENTITY(1,1) PRIMARY KEY,
        CurrencyCode NVARCHAR(12) NOT NULL UNIQUE,
        CurrencyName NVARCHAR(100) NOT NULL,
        Symbol NVARCHAR(16) NOT NULL DEFAULT N'',
        DecimalPlaces INT NOT NULL DEFAULT 2 CHECK (DecimalPlaces BETWEEN 0 AND 4),
        IsBase BIT NOT NULL DEFAULT 0,
        IsActive BIT NOT NULL DEFAULT 1,
        CreatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME()
    );
END
GO

IF OBJECT_ID(N'dbo.ExchangeRates', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ExchangeRates (
        RateId INT IDENTITY(1,1) PRIMARY KEY,
        CurrencyId INT NOT NULL FOREIGN KEY REFERENCES dbo.Currencies(CurrencyId),
        RateDate DATE NOT NULL,
        ExchangeRate DECIMAL(18,6) NOT NULL CHECK (ExchangeRate > 0),
        Notes NVARCHAR(250) NULL,
        CreatedBy INT NULL FOREIGN KEY REFERENCES dbo.Users(UserId),
        CreatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME()
    );
    CREATE INDEX IX_ExchangeRates_Currency_Date ON dbo.ExchangeRates(CurrencyId, RateDate DESC);
END
GO

IF OBJECT_ID(N'dbo.FiscalYears', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.FiscalYears (
        FiscalYearId INT IDENTITY(1,1) PRIMARY KEY,
        YearCode NVARCHAR(20) NOT NULL UNIQUE,
        YearName NVARCHAR(100) NOT NULL,
        StartDate DATE NOT NULL,
        EndDate DATE NOT NULL,
        IsClosed BIT NOT NULL DEFAULT 0,
        ClosedAt DATETIME2 NULL,
        ClosedBy INT NULL FOREIGN KEY REFERENCES dbo.Users(UserId),
        CreatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
        CONSTRAINT CK_FiscalYears_Dates CHECK (EndDate >= StartDate)
    );
END
GO

IF OBJECT_ID(N'dbo.FiscalPeriods', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.FiscalPeriods (
        PeriodId INT IDENTITY(1,1) PRIMARY KEY,
        FiscalYearId INT NOT NULL FOREIGN KEY REFERENCES dbo.FiscalYears(FiscalYearId) ON DELETE CASCADE,
        PeriodNo INT NOT NULL CHECK (PeriodNo BETWEEN 1 AND 12),
        PeriodName NVARCHAR(80) NOT NULL,
        StartDate DATE NOT NULL,
        EndDate DATE NOT NULL,
        IsClosed BIT NOT NULL DEFAULT 0,
        CONSTRAINT UQ_FiscalPeriods_YearNo UNIQUE (FiscalYearId, PeriodNo),
        CONSTRAINT CK_FiscalPeriods_Dates CHECK (EndDate >= StartDate)
    );
END
GO

IF OBJECT_ID(N'dbo.ChartOfAccounts', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ChartOfAccounts (
        AccountId INT IDENTITY(1,1) PRIMARY KEY,
        AccountCode NVARCHAR(40) NOT NULL UNIQUE,
        AccountName NVARCHAR(200) NOT NULL,
        ParentAccountId INT NULL FOREIGN KEY REFERENCES dbo.ChartOfAccounts(AccountId),
        RootType NVARCHAR(20) NOT NULL CHECK (RootType IN (N'ASSET', N'LIABILITY', N'EQUITY', N'REVENUE', N'EXPENSE')),
        AccountNature NVARCHAR(10) NOT NULL CHECK (AccountNature IN (N'DEBIT', N'CREDIT')),
        IsPosting BIT NOT NULL DEFAULT 1,
        CurrencyId INT NULL FOREIGN KEY REFERENCES dbo.Currencies(CurrencyId),
        RequireCostCenter BIT NOT NULL DEFAULT 0,
        IsSystem BIT NOT NULL DEFAULT 0,
        IsActive BIT NOT NULL DEFAULT 1,
        CreatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME()
    );
    CREATE INDEX IX_ChartOfAccounts_Parent ON dbo.ChartOfAccounts(ParentAccountId);
END
GO

IF OBJECT_ID(N'dbo.CostCenters', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.CostCenters (
        CostCenterId INT IDENTITY(1,1) PRIMARY KEY,
        CenterCode NVARCHAR(40) NOT NULL UNIQUE,
        CenterName NVARCHAR(150) NOT NULL,
        ParentCenterId INT NULL FOREIGN KEY REFERENCES dbo.CostCenters(CostCenterId),
        BranchId INT NULL FOREIGN KEY REFERENCES dbo.Branches(BranchId),
        IsActive BIT NOT NULL DEFAULT 1,
        CreatedAt DATETIME2 NOT NULL DEFAULT SYSDATETIME()
    );
END
GO

-- Seed default Main Branch if empty
IF NOT EXISTS (SELECT 1 FROM dbo.Branches)
BEGIN
    INSERT INTO dbo.Branches (BranchCode, BranchName, Address, Phone, IsMain, IsActive)
    VALUES (N'BR-01', N'الفرع الرئيسي', N'', N'', 1, 1);
END
GO

-- Seed flexible default Currencies if empty (user can freely change IsBase before first posted journal)
IF NOT EXISTS (SELECT 1 FROM dbo.Currencies)
BEGIN
    INSERT INTO dbo.Currencies (CurrencyCode, CurrencyName, Symbol, DecimalPlaces, IsBase, IsActive)
    VALUES
        (N'YER', N'الريال اليمني', N'ر.ي', 2, 1, 1),
        (N'SAR', N'الريال السعودي', N'ر.س', 2, 0, 1),
        (N'USD', N'الدولار الأمريكي', N'$', 2, 0, 1);
END
GO

-- Seed Standard 5-Root Chart of Accounts if empty
IF NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts)
BEGIN
    -- Roots (1..5)
    INSERT INTO dbo.ChartOfAccounts (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'1', N'الأصول', NULL, N'ASSET', N'DEBIT', 0, 0, 1, 1),
        (N'2', N'الخصوم والالتزامات', NULL, N'LIABILITY', N'CREDIT', 0, 0, 1, 1),
        (N'3', N'حقوق الملكية', NULL, N'EQUITY', N'CREDIT', 0, 0, 1, 1),
        (N'4', N'الإيرادات', NULL, N'REVENUE', N'CREDIT', 0, 0, 1, 1),
        (N'5', N'المصروفات والتكاليف', NULL, N'EXPENSE', N'DEBIT', 0, 0, 1, 1);

    DECLARE @A1 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'1');
    DECLARE @A2 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'2');
    DECLARE @A3 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'3');
    DECLARE @A4 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'4');
    DECLARE @A5 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'5');

    -- Level 2 Groups
    INSERT INTO dbo.ChartOfAccounts (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'11', N'الأصول المتداولة', @A1, N'ASSET', N'DEBIT', 0, 0, 1, 1),
        (N'12', N'الأصول الثابتة', @A1, N'ASSET', N'DEBIT', 0, 0, 1, 1),
        (N'21', N'الخصوم المتداولة', @A2, N'LIABILITY', N'CREDIT', 0, 0, 1, 1),
        (N'22', N'الخصوم طويلة الأجل', @A2, N'LIABILITY', N'CREDIT', 0, 0, 1, 1),
        (N'31', N'رأس المال والاحتياطيات والأرباح', @A3, N'EQUITY', N'CREDIT', 0, 0, 1, 1),
        (N'41', N'إيرادات النشاط الرئيسي', @A4, N'REVENUE', N'CREDIT', 0, 0, 1, 1),
        (N'42', N'إيرادات أخرى وفروق عملة', @A4, N'REVENUE', N'CREDIT', 0, 0, 1, 1),
        (N'51', N'تكلفة المبيعات وفروق المخزون', @A5, N'EXPENSE', N'DEBIT', 0, 0, 1, 1),
        (N'52', N'المصروفات التشغيلية والإدارية', @A5, N'EXPENSE', N'DEBIT', 0, 0, 1, 1);

    DECLARE @A11 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'11');
    DECLARE @A12 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'12');
    DECLARE @A21 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'21');
    DECLARE @A31 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'31');
    DECLARE @A41 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'41');
    DECLARE @A42 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'42');
    DECLARE @A51 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'51');
    DECLARE @A52 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'52');

    -- Level 3 Standard Accounts
    INSERT INTO dbo.ChartOfAccounts (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'1101', N'الصناديق النقدية', @A11, N'ASSET', N'DEBIT', 0, 0, 1, 1),
        (N'1102', N'البنوك والحسابات الجارية', @A11, N'ASSET', N'DEBIT', 0, 0, 1, 1),
        (N'1103', N'حافظة الشيكات تحت التحصيل', @A11, N'ASSET', N'DEBIT', 1, 0, 1, 1),
        (N'1104', N'العملاء (الذمم المدينة)', @A11, N'ASSET', N'DEBIT', 1, 0, 1, 1),
        (N'1105', N'المخزون السلعي', @A11, N'ASSET', N'DEBIT', 1, 0, 1, 1),
        (N'1106', N'سلف وعُهد الموظفين', @A11, N'ASSET', N'DEBIT', 1, 0, 1, 1),
        (N'1201', N'الأصول الثابتة والمعدات', @A12, N'ASSET', N'DEBIT', 1, 0, 1, 1),
        (N'2101', N'الموردون (الذمم الدائنة)', @A21, N'LIABILITY', N'CREDIT', 1, 0, 1, 1),
        (N'2102', N'شيكات صادرة تحت السداد', @A21, N'LIABILITY', N'CREDIT', 1, 0, 1, 1),
        (N'2103', N'مصروفات مستحقة', @A21, N'LIABILITY', N'CREDIT', 1, 0, 1, 1),
        (N'2104', N'ضرائب مستحقة', @A21, N'LIABILITY', N'CREDIT', 1, 0, 1, 1),
        (N'2105', N'رواتب مستحقة الدفع', @A21, N'LIABILITY', N'CREDIT', 1, 0, 1, 1),
        (N'3101', N'رأس المال', @A31, N'EQUITY', N'CREDIT', 1, 0, 1, 1),
        (N'3102', N'الاحتياطيات', @A31, N'EQUITY', N'CREDIT', 1, 0, 1, 1),
        (N'3103', N'الأرباح والخسائر المحتجزة', @A31, N'EQUITY', N'CREDIT', 1, 0, 1, 1),
        (N'3104', N'أرباح وخسائر العام الجاري', @A31, N'EQUITY', N'CREDIT', 1, 0, 1, 1),
        (N'4101', N'إيرادات المبيعات', @A41, N'REVENUE', N'CREDIT', 1, 1, 1, 1),
        (N'4102', N'مردودات ومسموحات المبيعات', @A41, N'REVENUE', N'DEBIT', 1, 1, 1, 1),
        (N'4103', N'خصم مسموح به', @A41, N'REVENUE', N'DEBIT', 1, 1, 1, 1),
        (N'4201', N'إيرادات أخرى متنوعة', @A42, N'REVENUE', N'CREDIT', 1, 0, 1, 1),
        (N'4202', N'أرباح فروق العملة', @A42, N'REVENUE', N'CREDIT', 1, 0, 1, 1),
        (N'5101', N'تكلفة البضاعة المباعة (COGS)', @A51, N'EXPENSE', N'DEBIT', 1, 1, 1, 1),
        (N'5102', N'فروق الجرد السنوي', @A51, N'EXPENSE', N'DEBIT', 1, 0, 1, 1),
        (N'5201', N'الرواتب والأجور', @A52, N'EXPENSE', N'DEBIT', 1, 1, 1, 1),
        (N'5202', N'المصروفات العمومية والخدمات', @A52, N'EXPENSE', N'DEBIT', 0, 0, 1, 1),
        (N'5203', N'مصروفات البيع والتسويق', @A52, N'EXPENSE', N'DEBIT', 1, 1, 1, 1),
        (N'5204', N'خسائر فروق العملة', @A52, N'EXPENSE', N'DEBIT', 1, 0, 1, 1);

    DECLARE @A5202 INT = (SELECT AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'5202');
    INSERT INTO dbo.ChartOfAccounts (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'520201', N'الكهرباء والطاقة', @A5202, N'EXPENSE', N'DEBIT', 1, 1, 1, 1),
        (N'520202', N'المياه', @A5202, N'EXPENSE', N'DEBIT', 1, 1, 1, 1),
        (N'520203', N'الإيجارات', @A5202, N'EXPENSE', N'DEBIT', 1, 1, 1, 1),
        (N'520204', N'الصيانة والتشغيل', @A5202, N'EXPENSE', N'DEBIT', 1, 1, 1, 1);
END
GO

-- Grant admin permissions for Phase 1 Accounting Screens on existing databases
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL
BEGIN
    DECLARE @Screens TABLE (ScreenName NVARCHAR(100));
    INSERT INTO @Screens VALUES (N'Branches'), (N'Currencies'), (N'FiscalPeriods'), (N'ChartOfAccounts'), (N'CostCenters');
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminId, S.ScreenName, 1, 1, 1, 1, 1
    FROM @Screens S
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.UserPermissions UP WHERE UP.UserId = @AdminId AND UP.ScreenName = S.ScreenName
    );
END
GO
