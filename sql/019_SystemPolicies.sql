-- ============================================================================
-- 019_SystemPolicies.sql
-- ERP v19.0 — Phase 1: Organization Settings & Policy Engine
-- Target: SQL Server 2014 (Compatibility Level 120) — Strictly Idempotent
-- Preserves legacy tables (001-005) and existing organization customizations.
-- ============================================================================
SET NOCOUNT ON;

IF OBJECT_ID(N'dbo.SystemPolicies', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.SystemPolicies (
        PolicyKey   NVARCHAR(80)  NOT NULL CONSTRAINT PK_SystemPolicies PRIMARY KEY,
        PolicyValue NVARCHAR(500) NOT NULL,
        Category    NVARCHAR(40)  NOT NULL CONSTRAINT DF_SP_Category DEFAULT (N'POLICY'),
        Revision    INT           NOT NULL CONSTRAINT DF_SP_Revision DEFAULT (1),
        UpdatedBy   INT           NULL     CONSTRAINT FK_SP_UpdatedBy REFERENCES dbo.Users(UserId),
        UpdatedAt   DATETIME2(0)  NOT NULL CONSTRAINT DF_SP_UpdatedAt DEFAULT (SYSDATETIME())
    );
END
GO

IF OBJECT_ID(N'dbo.SystemPolicyState', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.SystemPolicyState (
        StateId      INT          NOT NULL CONSTRAINT PK_SystemPolicyState PRIMARY KEY
                                  CONSTRAINT CK_SPS_Single CHECK (StateId = 1),
        Revision     INT          NOT NULL CONSTRAINT DF_SPS_Revision DEFAULT (1),
        ActivePreset NVARCHAR(40) NOT NULL CONSTRAINT DF_SPS_Preset DEFAULT (N'TRADING_SME'),
        UpdatedBy    INT          NULL     CONSTRAINT FK_SPS_UpdatedBy REFERENCES dbo.Users(UserId),
        UpdatedAt    DATETIME2(0) NOT NULL CONSTRAINT DF_SPS_UpdatedAt DEFAULT (SYSDATETIME())
    );
    INSERT INTO dbo.SystemPolicyState (StateId, Revision, ActivePreset)
    VALUES (1, 1, N'TRADING_SME');
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = N'IX_SystemPolicies_Category'
      AND object_id = OBJECT_ID(N'dbo.SystemPolicies')
)
BEGIN
    CREATE NONCLUSTERED INDEX IX_SystemPolicies_Category
        ON dbo.SystemPolicies (Category)
        INCLUDE (PolicyValue, Revision, UpdatedAt);
END
GO

-- Idempotent Default Policy Seeds (never overwrites existing organization customizations)
DECLARE @Defaults TABLE (
    PolicyKey   NVARCHAR(80),
    PolicyValue NVARCHAR(500),
    Category    NVARCHAR(40)
);

INSERT INTO @Defaults (PolicyKey, PolicyValue, Category) VALUES
    (N'mod_pos',                  N'1',           N'MODULE'),
    (N'mod_multi_currency',       N'1',           N'MODULE'),
    (N'mod_returns',              N'1',           N'MODULE'),
    (N'mod_vat',                  N'0',           N'MODULE'),
    (N'mod_fixed_assets',         N'0',           N'MODULE'),
    (N'mod_cheques',              N'1',           N'MODULE'),
    (N'mod_dms_archive',          N'1',           N'MODULE'),
    (N'mod_cost_centers',         N'1',           N'MODULE'),
    (N'mod_oil_reports',          N'1',           N'MODULE'),
    (N'mod_maker_checker',        N'0',           N'MODULE'),
    (N'allow_negative_stock',     N'BLOCK',       N'POLICY'),
    (N'block_sale_below_cost',    N'0',           N'POLICY'),
    (N'unknown_cost_sale_policy', N'ALLOW',       N'POLICY'),
    (N'allow_pos_price_edit',     N'1',           N'POLICY'),
    (N'max_cashier_discount_pct', N'100.0000',    N'POLICY'),
    (N'track_expiry_batch',       N'0',           N'POLICY'),
    (N'vat_mode',                 N'DISABLED',    N'POLICY'),
    (N'default_vat_rate',         N'0.0000',      N'POLICY'),
    (N'maker_checker_threshold',  N'0.0000',      N'POLICY'),
    (N'print_paper_size',         N'A4',          N'PRINT'),
    (N'org_display_name',         N'المنظومة الموحدة للحسابات والمخازن والأرشفة', N'BRANDING'),
    (N'org_phone',                N'',            N'BRANDING'),
    (N'org_address',              N'',            N'BRANDING'),
    (N'org_tax_no',               N'',            N'BRANDING'),
    (N'invoice_footer_note',      N'شكراً لتعاملكم معنا', N'PRINT');

INSERT INTO dbo.SystemPolicies (PolicyKey, PolicyValue, Category, Revision)
SELECT D.PolicyKey, D.PolicyValue, D.Category, 1
FROM @Defaults D
WHERE NOT EXISTS (
    SELECT 1 FROM dbo.SystemPolicies P WHERE P.PolicyKey = D.PolicyKey
);
GO

-- Strict Schema Verification Gate for 019_SystemPolicies
IF OBJECT_ID(N'dbo.SystemPolicies', N'U') IS NULL
   OR OBJECT_ID(N'dbo.SystemPolicyState', N'U') IS NULL
   OR COL_LENGTH(N'dbo.SystemPolicies', N'PolicyKey') IS NULL
   OR COL_LENGTH(N'dbo.SystemPolicies', N'PolicyValue') IS NULL
   OR COL_LENGTH(N'dbo.SystemPolicies', N'Category') IS NULL
   OR COL_LENGTH(N'dbo.SystemPolicies', N'Revision') IS NULL
   OR COL_LENGTH(N'dbo.SystemPolicyState', N'Revision') IS NULL
   OR COL_LENGTH(N'dbo.SystemPolicyState', N'ActivePreset') IS NULL
BEGIN
    THROW 51019, N'مخطط إعدادات المنشأة (019_SystemPolicies) غير مكتمل أو به خلل في الأعمدة.', 1;
END
GO
