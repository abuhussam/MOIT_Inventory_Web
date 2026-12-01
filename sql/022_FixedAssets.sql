/* ============================================================================
   022_FixedAssets.sql
   v19.0 Phase 4 — Fixed Assets Register, Straight-Line Depreciation & Disposal (IAS 16)
   Target: Microsoft SQL Server 2014 (Compatibility Level 120), 100% Idempotent
   Accounts Added (Zero Conflict):
     - 1202 : مجمع إهلاك الأصول الثابتة     [ASSET / CREDIT contra-asset under 12]
     - 5205 : مصروف إهلاك الأصول الثابتة    [EXPENSE / DEBIT under 52]
     - 5206 : خسائر استبعاد أصول ثابتة      [EXPENSE / DEBIT under 52]
   ============================================================================ */
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @A12 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'12');
DECLARE @A52 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'52');

IF @A12 IS NULL OR @A52 IS NULL
BEGIN
    THROW 51022, N'تعذّر تنفيذ 022_FixedAssets.sql: شجرة الحسابات الأساسية (006_AccountingCore.sql) غير مكتملة.', 1;
END

-- 1. Seed Fixed Asset Depreciation & Disposal Accounts
IF NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'1202')
BEGIN
    INSERT INTO dbo.ChartOfAccounts
        (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'1202', N'مجمع إهلاك الأصول الثابتة', @A12, N'ASSET', N'CREDIT', 1, 0, 1, 1);
END

IF NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'5205')
BEGIN
    INSERT INTO dbo.ChartOfAccounts
        (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'5205', N'مصروف إهلاك الأصول الثابتة', @A52, N'EXPENSE', N'DEBIT', 1, 0, 1, 1);
END

IF NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'5206')
BEGIN
    INSERT INTO dbo.ChartOfAccounts
        (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'5206', N'خسائر استبعاد أصول ثابتة', @A52, N'EXPENSE', N'DEBIT', 1, 0, 1, 1);
END

-- 2. Register AccountingSettings Keys
DECLARE @Acc1201 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'1201');
DECLARE @Acc1202 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'1202');
DECLARE @Acc5205 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'5205');
DECLARE @Acc5206 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'5206');
DECLARE @Acc4201 INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'4201');

IF @Acc1201 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'FIXED_ASSETS_COST')
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'FIXED_ASSETS_COST', @Acc1201);

IF @Acc1202 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'ACCUMULATED_DEPRECIATION')
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'ACCUMULATED_DEPRECIATION', @Acc1202);

IF @Acc5205 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'DEPRECIATION_EXPENSE')
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'DEPRECIATION_EXPENSE', @Acc5205);

IF @Acc5206 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'ASSET_DISPOSAL_LOSS')
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'ASSET_DISPOSAL_LOSS', @Acc5206);

IF @Acc4201 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'ASSET_DISPOSAL_GAIN')
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'ASSET_DISPOSAL_GAIN', @Acc4201);

-- 3. Fixed Assets Register Table
IF OBJECT_ID(N'dbo.FixedAssets', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.FixedAssets (
        AssetId               INT            IDENTITY(1,1) NOT NULL CONSTRAINT PK_FixedAssets PRIMARY KEY,
        AssetCode             NVARCHAR(40)   NOT NULL CONSTRAINT UQ_FixedAssets_Code UNIQUE,
        AssetName             NVARCHAR(160)  NOT NULL,
        CategoryName          NVARCHAR(100)  NOT NULL CONSTRAINT DF_FixedAssets_Cat DEFAULT (N'عام'),
        BranchId              INT            NOT NULL,
        CostCenterId          INT            NULL,
        PurchaseDate          DATE           NOT NULL,
        DepreciationStartDate DATE           NOT NULL,
        AcquisitionCostBase   DECIMAL(18,4)  NOT NULL,
        SalvageValueBase      DECIMAL(18,4)  NOT NULL CONSTRAINT DF_FixedAssets_Salvage DEFAULT (0),
        UsefulLifeMonths      INT            NOT NULL,
        DepreciationMethod    NVARCHAR(30)   NOT NULL CONSTRAINT DF_FixedAssets_Method DEFAULT (N'STRAIGHT_LINE'),
        AccumulatedDeprBase   DECIMAL(18,4)  NOT NULL CONSTRAINT DF_FixedAssets_Accum DEFAULT (0),
        NetBookValueBase      DECIMAL(18,4)  NOT NULL,
        Status                NVARCHAR(30)   NOT NULL CONSTRAINT DF_FixedAssets_Status DEFAULT (N'ACTIVE'),
        AssetAccountId        INT            NOT NULL,
        AccumDeprAccountId    INT            NOT NULL,
        DeprExpenseAccountId  INT            NOT NULL,
        AcquisitionJournalId  INT            NULL,
        DisposalDate          DATE           NULL,
        DisposalProceedsBase  DECIMAL(18,4)  NULL,
        DisposalJournalId     INT            NULL,
        Notes                 NVARCHAR(400)  NOT NULL CONSTRAINT DF_FixedAssets_Notes DEFAULT (N''),
        CreatedBy             INT            NOT NULL,
        CreatedAt             DATETIME2(0)   NOT NULL CONSTRAINT DF_FixedAssets_CreatedAt DEFAULT (SYSDATETIME())
    );
END

-- 4. Monthly Depreciation Runs Table (Strict Idempotency via Unique (AssetId, PeriodYm))
IF OBJECT_ID(N'dbo.FixedAssetDepreciationRuns', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.FixedAssetDepreciationRuns (
        RunId          INT           IDENTITY(1,1) NOT NULL CONSTRAINT PK_FixedAssetDeprRuns PRIMARY KEY,
        AssetId        INT           NOT NULL CONSTRAINT FK_FixedAssetDeprRuns_Asset REFERENCES dbo.FixedAssets(AssetId),
        PeriodYm       CHAR(7)       NOT NULL,
        RunDate        DATE          NOT NULL,
        DeprAmountBase DECIMAL(18,4) NOT NULL,
        AccumAfterBase DECIMAL(18,4) NOT NULL,
        NbvAfterBase   DECIMAL(18,4) NOT NULL,
        JournalId      INT           NOT NULL,
        CreatedBy      INT           NOT NULL,
        CreatedAt      DATETIME2(0)  NOT NULL CONSTRAINT DF_FixedAssetDeprRuns_CreatedAt DEFAULT (SYSDATETIME()),
        CONSTRAINT UQ_FixedAssetDepr_AssetPeriod UNIQUE (AssetId, PeriodYm)
    );
END

-- 5. Strict Schema Gate Verification (THROW 51022)
IF OBJECT_ID(N'dbo.FixedAssets', N'U') IS NULL
   OR OBJECT_ID(N'dbo.FixedAssetDepreciationRuns', N'U') IS NULL
   OR NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'1202')
   OR NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'5205')
   OR NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'5206')
BEGIN
    THROW 51022, N'فشل التحقق من مخطط الأصول الثابتة والإهلاك (022_FixedAssets.sql).', 1;
END
GO
