/* ============================================================================
   024_v1901_Patch.sql
   v19.0.1-rc — Line-Level Mixed VAT Snapshots & Return Reversal Columns
   Target: Microsoft SQL Server 2014 (Compatibility Level 120), 100% Idempotent
   ============================================================================ */
SET NOCOUNT ON;
SET XACT_ABORT ON;

-- 1. Line-level VAT snapshot columns on dbo.SalesInvoiceLines
IF OBJECT_ID(N'dbo.SalesInvoiceLines', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'VatTreatment') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD VatTreatment NVARCHAR(20) NOT NULL CONSTRAINT DF_SalesLines_VatTr DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'VatRate') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD VatRate DECIMAL(9,4) NOT NULL CONSTRAINT DF_SalesLines_VatRate DEFAULT (0);
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'VatMode') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD VatMode NVARCHAR(20) NOT NULL CONSTRAINT DF_SalesLines_VatMode DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'LineDiscountForeign') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD LineDiscountForeign DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesLines_DiscF DEFAULT (0);
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'LineTaxableForeign') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD LineTaxableForeign DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesLines_TaxF DEFAULT (0);
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'LineVatForeign') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD LineVatForeign DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesLines_VatF DEFAULT (0);
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'LineTaxableBase') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD LineTaxableBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesLines_TaxB DEFAULT (0);
    IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'LineVatBase') IS NULL
        ALTER TABLE dbo.SalesInvoiceLines ADD LineVatBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesLines_VatB DEFAULT (0);
END

-- 2. Line-level VAT snapshot columns on dbo.PurchaseInvoiceLines
IF OBJECT_ID(N'dbo.PurchaseInvoiceLines', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'VatTreatment') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD VatTreatment NVARCHAR(20) NOT NULL CONSTRAINT DF_PurchLines_VatTr DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'VatRate') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD VatRate DECIMAL(9,4) NOT NULL CONSTRAINT DF_PurchLines_VatRate DEFAULT (0);
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'VatMode') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD VatMode NVARCHAR(20) NOT NULL CONSTRAINT DF_PurchLines_VatMode DEFAULT (N'DISABLED');
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'IsVatRecoverable') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD IsVatRecoverable BIT NOT NULL CONSTRAINT DF_PurchLines_VatRec DEFAULT (1);
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'LineDiscountForeign') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD LineDiscountForeign DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchLines_DiscF DEFAULT (0);
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'LineTaxableForeign') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD LineTaxableForeign DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchLines_TaxF DEFAULT (0);
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'LineVatForeign') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD LineVatForeign DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchLines_VatF DEFAULT (0);
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'LineTaxableBase') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD LineTaxableBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchLines_TaxB DEFAULT (0);
    IF COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'LineVatBase') IS NULL
        ALTER TABLE dbo.PurchaseInvoiceLines ADD LineVatBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchLines_VatB DEFAULT (0);
END

-- 3. Reversal tracking columns on dbo.SalesReturns and dbo.PurchaseReturns
IF OBJECT_ID(N'dbo.SalesReturns', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.SalesReturns', N'ReversalDate') IS NULL
        ALTER TABLE dbo.SalesReturns ADD ReversalDate DATE NULL;
    IF COL_LENGTH(N'dbo.SalesReturns', N'ReversalJournalId') IS NULL
        ALTER TABLE dbo.SalesReturns ADD ReversalJournalId INT NULL;
    IF COL_LENGTH(N'dbo.SalesReturns', N'ReversalStockTransId') IS NULL
        ALTER TABLE dbo.SalesReturns ADD ReversalStockTransId INT NULL;
END

IF OBJECT_ID(N'dbo.PurchaseReturns', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'dbo.PurchaseReturns', N'ReversalDate') IS NULL
        ALTER TABLE dbo.PurchaseReturns ADD ReversalDate DATE NULL;
    IF COL_LENGTH(N'dbo.PurchaseReturns', N'ReversalJournalId') IS NULL
        ALTER TABLE dbo.PurchaseReturns ADD ReversalJournalId INT NULL;
    IF COL_LENGTH(N'dbo.PurchaseReturns', N'ReversalStockTransId') IS NULL
        ALTER TABLE dbo.PurchaseReturns ADD ReversalStockTransId INT NULL;
END

-- 4. Strict Schema Gate Verification (THROW 51024)
IF COL_LENGTH(N'dbo.SalesInvoiceLines', N'LineVatBase') IS NULL
   OR COL_LENGTH(N'dbo.PurchaseInvoiceLines', N'LineVatBase') IS NULL
   OR COL_LENGTH(N'dbo.SalesReturns', N'ReversalDate') IS NULL
   OR COL_LENGTH(N'dbo.PurchaseReturns', N'ReversalDate') IS NULL
BEGIN
    THROW 51024, N'فشل التحقق من ترقية الإصدار التصحيحي (024_v1901_Patch.sql).', 1;
END
GO
