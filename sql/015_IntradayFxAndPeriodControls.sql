-- ============================================================================
-- 015_IntradayFxAndPeriodControls.sql
-- ERP v18.0 — Phase 1: Intraday Minute-Level FX Engine & Safety Guard
-- Strictly Idempotent (IF COL_LENGTH IS NULL / IF NOT EXISTS)
-- Zero destructive modifications to legacy tables (001-014)
-- Standards: IFRS IAS 21, IAS 2, COSO Internal Control Framework
-- ============================================================================
SET NOCOUNT ON;

-- 1. Currency FX Safety Bounds (MinRate, MaxRate, MaxDeviationPct)
IF OBJECT_ID(N'dbo.Currencies', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.Currencies', N'MinRate') IS NULL
        ALTER TABLE dbo.Currencies ADD MinRate DECIMAL(18,6) NULL;

    IF COL_LENGTH(N'dbo.Currencies', N'MaxRate') IS NULL
        ALTER TABLE dbo.Currencies ADD MaxRate DECIMAL(18,6) NULL;

    IF COL_LENGTH(N'dbo.Currencies', N'MaxDeviationPct') IS NULL
        ALTER TABLE dbo.Currencies ADD MaxDeviationPct DECIMAL(9,4) NULL;
END
GO

-- 2. Intraday Minute-Level Exchange Rates (Append-Only Ledger)
IF OBJECT_ID(N'dbo.ExchangeRates', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.ExchangeRates', N'EffectiveAt') IS NULL
    BEGIN
        ALTER TABLE dbo.ExchangeRates
            ADD EffectiveAt DATETIME2 NOT NULL
                CONSTRAINT DF_ExchangeRates_EffectiveAt DEFAULT SYSDATETIME();
        EXEC(N'UPDATE dbo.ExchangeRates SET EffectiveAt=CONVERT(datetime2,RateDate)');
    END

    IF COL_LENGTH(N'dbo.ExchangeRates', N'BuyRate') IS NULL
        ALTER TABLE dbo.ExchangeRates ADD BuyRate DECIMAL(18,6) NULL;

    IF COL_LENGTH(N'dbo.ExchangeRates', N'SellRate') IS NULL
        ALTER TABLE dbo.ExchangeRates ADD SellRate DECIMAL(18,6) NULL;

    IF COL_LENGTH(N'dbo.ExchangeRates', N'RateSource') IS NULL
    BEGIN
        ALTER TABLE dbo.ExchangeRates
            ADD RateSource NVARCHAR(40) NOT NULL
                CONSTRAINT DF_ExchangeRates_RateSource DEFAULT N'MANUAL';
    END
END
GO

-- 3. Backfill BuyRate/SellRate & Composite Intraday Lookup Index
IF OBJECT_ID(N'dbo.ExchangeRates', N'U') IS NOT NULL
BEGIN
    UPDATE dbo.ExchangeRates
    SET BuyRate = ISNULL(BuyRate, ExchangeRate),
        SellRate = ISNULL(SellRate, ExchangeRate)
    WHERE BuyRate IS NULL OR SellRate IS NULL;

    IF NOT EXISTS (
        SELECT 1
        FROM sys.indexes
        WHERE name = N'IX_ExchangeRates_Currency_EffectiveAt'
          AND object_id = OBJECT_ID(N'dbo.ExchangeRates')
    )
    BEGIN
        CREATE NONCLUSTERED INDEX IX_ExchangeRates_Currency_EffectiveAt
            ON dbo.ExchangeRates (CurrencyId, EffectiveAt DESC, RateId DESC)
            INCLUDE (ExchangeRate, BuyRate, SellRate, RateDate, RateSource);
    END
END
GO

-- ============================================================================
-- Phase 2: AR/AP Invoice Settlement Allocations & Realized FX (IAS 21.28)
-- ============================================================================
IF OBJECT_ID(N'dbo.InvoiceSettlementAllocations', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.InvoiceSettlementAllocations (
        AllocationId              INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        VoucherId                 INT               NOT NULL CONSTRAINT FK_ISA_Voucher REFERENCES dbo.TreasuryVouchers(VoucherId),
        InvoiceType               NVARCHAR(20)      NOT NULL CONSTRAINT CK_ISA_InvType CHECK (InvoiceType IN (N'SALES', N'PURCHASE')),
        InvoiceId                 INT               NOT NULL,
        CurrencyId                INT               NOT NULL CONSTRAINT FK_ISA_Currency REFERENCES dbo.Currencies(CurrencyId),
        InvoiceRate               DECIMAL(18,6)     NOT NULL,
        SettlementRate            DECIMAL(18,6)     NOT NULL,
        AllocatedForeign          DECIMAL(18,4)     NOT NULL CONSTRAINT CK_ISA_AmtF CHECK (AllocatedForeign > 0),
        AllocatedBaseAtInvoice    DECIMAL(18,4)     NOT NULL,
        AllocatedBaseAtSettlement DECIMAL(18,4)     NOT NULL,
        RealizedFxDiffBase        DECIMAL(18,4)     NOT NULL CONSTRAINT DF_ISA_FxDiff DEFAULT (0),
        IsReversed                BIT               NOT NULL CONSTRAINT DF_ISA_IsRev DEFAULT (0),
        CreatedBy                 INT               NOT NULL,
        CreatedAt                 DATETIME2(0)      NOT NULL CONSTRAINT DF_ISA_CreatedAt DEFAULT (SYSDATETIME())
    );
END
GO

IF OBJECT_ID(N'dbo.InvoiceSettlementAllocations', N'U') IS NOT NULL
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE name = N'IX_InvoiceSettlementAllocations_Inv'
          AND object_id = OBJECT_ID(N'dbo.InvoiceSettlementAllocations')
    )
    BEGIN
        CREATE NONCLUSTERED INDEX IX_InvoiceSettlementAllocations_Inv
            ON dbo.InvoiceSettlementAllocations (InvoiceType, InvoiceId, IsReversed)
            INCLUDE (AllocatedForeign, AllocatedBaseAtInvoice, RealizedFxDiffBase);
    END

    IF NOT EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE name = N'IX_InvoiceSettlementAllocations_Voucher'
          AND object_id = OBJECT_ID(N'dbo.InvoiceSettlementAllocations')
    )
    BEGIN
        CREATE NONCLUSTERED INDEX IX_InvoiceSettlementAllocations_Voucher
            ON dbo.InvoiceSettlementAllocations (VoucherId)
            INCLUDE (InvoiceType, InvoiceId, AllocatedForeign, AllocatedBaseAtInvoice, RealizedFxDiffBase, IsReversed);
    END
END
GO

-- ============================================================================
-- Phase 3: Auto-Reversing FX Revaluation (IAS 21.23) & POS Pricing Shield (IAS 2)
-- ============================================================================
IF OBJECT_ID(N'dbo.ChartOfAccounts', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.ChartOfAccounts', N'IsMonetary') IS NULL
    BEGIN
        ALTER TABLE dbo.ChartOfAccounts
            ADD IsMonetary BIT NOT NULL CONSTRAINT DF_COA_IsMonetary DEFAULT (0);
        EXEC(N'UPDATE dbo.ChartOfAccounts SET IsMonetary = CASE
            WHEN RootType IN (N''ASSET'', N''LIABILITY'')
             AND AccountCode NOT LIKE N''1105%'' AND AccountCode NOT LIKE N''12%''
             AND AccountCode NOT LIKE N''13%'' THEN 1 ELSE 0 END;');
    END
END
GO

IF OBJECT_ID(N'dbo.FxRevaluationRuns', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.FxRevaluationRuns', N'AutoReverseJournalId') IS NULL
        ALTER TABLE dbo.FxRevaluationRuns ADD AutoReverseJournalId INT NULL;

    IF COL_LENGTH(N'dbo.FxRevaluationRuns', N'AutoReverseDate') IS NULL
        ALTER TABLE dbo.FxRevaluationRuns ADD AutoReverseDate DATE NULL;
END
GO

IF OBJECT_ID(N'dbo.ItemPrices', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.ItemPrices', N'PricingCurrencyId') IS NULL
        ALTER TABLE dbo.ItemPrices ADD PricingCurrencyId INT NULL;

    IF COL_LENGTH(N'dbo.ItemPrices', N'PricingUnitPrice') IS NULL
        ALTER TABLE dbo.ItemPrices ADD PricingUnitPrice DECIMAL(18,4) NULL;
END
GO

-- ============================================================================
-- Phase 4: 3-State Fiscal Period Governance (OPEN / SOFT_CLOSE / HARD_CLOSE)
--          & Posting Date Window Guard (COSO Internal Control Framework)
-- ============================================================================
IF OBJECT_ID(N'dbo.FiscalPeriods', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.FiscalPeriods', N'PeriodStatus') IS NULL
    BEGIN
        ALTER TABLE dbo.FiscalPeriods
            ADD PeriodStatus NVARCHAR(20) NOT NULL CONSTRAINT DF_FP_PeriodStatus DEFAULT (N'OPEN');
    END

    IF COL_LENGTH(N'dbo.FiscalPeriods', N'StatusReason') IS NULL
    BEGIN
        ALTER TABLE dbo.FiscalPeriods
            ADD StatusReason NVARCHAR(250) NOT NULL CONSTRAINT DF_FP_StatusReason DEFAULT (N'');
    END
END
GO

IF OBJECT_ID(N'dbo.FiscalPeriods', N'U') IS NOT NULL AND COL_LENGTH(N'dbo.FiscalPeriods', N'PeriodStatus') IS NOT NULL
BEGIN
    UPDATE dbo.FiscalPeriods
    SET PeriodStatus = CASE WHEN IsClosed = 1 THEN N'HARD_CLOSE' ELSE N'OPEN' END
    WHERE PeriodStatus = N'OPEN' AND IsClosed = 1;
END
GO

IF OBJECT_ID(N'dbo.PostingWindowSettings', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PostingWindowSettings (
        SettingId          INT NOT NULL PRIMARY KEY CONSTRAINT CK_PWS_Single CHECK (SettingId = 1),
        AllowedBackdateDays INT NULL,
        AllowedFutureDays   INT NULL,
        UpdatedBy          INT NULL,
        UpdatedAt          DATETIME2(0) NOT NULL CONSTRAINT DF_PWS_Updated DEFAULT (SYSDATETIME())
    );
    INSERT INTO dbo.PostingWindowSettings (SettingId, AllowedBackdateDays, AllowedFutureDays) VALUES (1, NULL, NULL);
END
GO

-- Incremental Schema Migrations Ledger (F-03)
IF OBJECT_ID(N'dbo.SchemaMigrations', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.SchemaMigrations (
        ScriptName NVARCHAR(150) NOT NULL PRIMARY KEY,
        AppliedAt  DATETIME2(0)  NOT NULL CONSTRAINT DF_SM_AppliedAt DEFAULT (SYSDATETIME())
    );
END
GO
