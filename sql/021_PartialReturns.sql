/* ============================================================================
   021_PartialReturns.sql
   v19.0 Phase 3 — Partial Sales & Purchase Returns (Credit/Debit Notes + VAT & WAC Reversal)
   Target: Microsoft SQL Server 2014 (Compatibility Level 120), 100% Idempotent
   ============================================================================ */
SET NOCOUNT ON;
SET XACT_ABORT ON;

-- 1. Sales Returns Header (إشعار دائن / مرتجع مبيعات جزئي أو كلي)
IF OBJECT_ID(N'dbo.SalesReturns', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.SalesReturns (
        ReturnId              INT            IDENTITY(1,1) NOT NULL CONSTRAINT PK_SalesReturns PRIMARY KEY,
        ReturnNo              NVARCHAR(40)   NOT NULL CONSTRAINT UQ_SalesReturns_No UNIQUE,
        ReturnDate            DATE           NOT NULL,
        OriginalInvoiceId     INT            NOT NULL CONSTRAINT FK_SalesReturns_OrigInv REFERENCES dbo.SalesInvoices(InvoiceId),
        CustomerId            INT            NOT NULL CONSTRAINT FK_SalesReturns_Customer REFERENCES dbo.Customers(CustomerId),
        BranchId              INT            NOT NULL,
        StoreId               INT            NOT NULL,
        CurrencyId            INT            NOT NULL,
        ExchangeRate          DECIMAL(18,6)  NOT NULL CONSTRAINT DF_SalesReturns_Rate DEFAULT (1),
        RefundType            NVARCHAR(20)   NOT NULL CONSTRAINT DF_SalesReturns_Refund DEFAULT (N'CREDIT_NOTE'),
        CashBoxId             INT            NULL,
        BankAccountId         INT            NULL,
        SubtotalForeign       DECIMAL(18,4)  NOT NULL CONSTRAINT DF_SalesReturns_SubF DEFAULT (0),
        VatAmountForeign      DECIMAL(18,4)  NOT NULL CONSTRAINT DF_SalesReturns_VatF DEFAULT (0),
        NetTotalForeign       DECIMAL(18,4)  NOT NULL CONSTRAINT DF_SalesReturns_NetF DEFAULT (0),
        TaxableBase           DECIMAL(18,4)  NOT NULL CONSTRAINT DF_SalesReturns_TaxB DEFAULT (0),
        VatAmountBase         DECIMAL(18,4)  NOT NULL CONSTRAINT DF_SalesReturns_VatB DEFAULT (0),
        NetTotalBase          DECIMAL(18,4)  NOT NULL CONSTRAINT DF_SalesReturns_NetB DEFAULT (0),
        TotalCogsReversedBase DECIMAL(18,4)  NOT NULL CONSTRAINT DF_SalesReturns_CogsB DEFAULT (0),
        Status                NVARCHAR(20)   NOT NULL CONSTRAINT DF_SalesReturns_Status DEFAULT (N'POSTED'),
        StockTransId          INT            NULL,
        JournalId             INT            NULL,
        Reason                NVARCHAR(400)  NOT NULL CONSTRAINT DF_SalesReturns_Reason DEFAULT (N''),
        CreatedBy             INT            NOT NULL,
        CreatedAt             DATETIME2(0)   NOT NULL CONSTRAINT DF_SalesReturns_CreatedAt DEFAULT (SYSDATETIME())
    );
END

-- 2. Sales Return Lines
IF OBJECT_ID(N'dbo.SalesReturnLines', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.SalesReturnLines (
        ReturnLineId         INT           IDENTITY(1,1) NOT NULL CONSTRAINT PK_SalesReturnLines PRIMARY KEY,
        ReturnId             INT           NOT NULL CONSTRAINT FK_SalesReturnLines_Header REFERENCES dbo.SalesReturns(ReturnId),
        OriginalLineId       INT           NOT NULL CONSTRAINT FK_SalesReturnLines_OrigLine REFERENCES dbo.SalesInvoiceLines(LineId),
        ItemId               INT           NOT NULL,
        UnitId               INT           NOT NULL,
        Quantity             DECIMAL(18,4) NOT NULL,
        ConversionFactor     DECIMAL(18,6) NOT NULL CONSTRAINT DF_SalesReturnLines_CF DEFAULT (1),
        BaseQuantity         DECIMAL(18,4) NOT NULL,
        UnitPriceForeign     DECIMAL(18,4) NOT NULL,
        LineTaxableBase      DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesReturnLines_TaxB DEFAULT (0),
        LineVatBase          DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesReturnLines_VatB DEFAULT (0),
        LineTotalBase        DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesReturnLines_TotB DEFAULT (0),
        UnitWacBase          DECIMAL(18,6) NOT NULL CONSTRAINT DF_SalesReturnLines_Wac DEFAULT (0),
        LineCogsReversedBase DECIMAL(18,4) NOT NULL CONSTRAINT DF_SalesReturnLines_Cogs DEFAULT (0)
    );
END

-- 3. Purchase Returns Header (إشعار مدين / مرتجع مشتريات جزئي أو كلي)
IF OBJECT_ID(N'dbo.PurchaseReturns', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PurchaseReturns (
        ReturnId          INT            IDENTITY(1,1) NOT NULL CONSTRAINT PK_PurchaseReturns PRIMARY KEY,
        ReturnNo          NVARCHAR(40)   NOT NULL CONSTRAINT UQ_PurchaseReturns_No UNIQUE,
        ReturnDate        DATE           NOT NULL,
        OriginalInvoiceId INT            NOT NULL CONSTRAINT FK_PurchaseReturns_OrigInv REFERENCES dbo.PurchaseInvoices(InvoiceId),
        SupplierId        INT            NOT NULL CONSTRAINT FK_PurchaseReturns_Supplier REFERENCES dbo.Suppliers(SupplierId),
        BranchId          INT            NOT NULL,
        StoreId           INT            NOT NULL,
        CurrencyId        INT            NOT NULL,
        ExchangeRate      DECIMAL(18,6)  NOT NULL CONSTRAINT DF_PurchaseReturns_Rate DEFAULT (1),
        RefundType        NVARCHAR(20)   NOT NULL CONSTRAINT DF_PurchaseReturns_Refund DEFAULT (N'DEBIT_NOTE'),
        CashBoxId         INT            NULL,
        BankAccountId     INT            NULL,
        SubtotalForeign   DECIMAL(18,4)  NOT NULL CONSTRAINT DF_PurchaseReturns_SubF DEFAULT (0),
        VatAmountForeign  DECIMAL(18,4)  NOT NULL CONSTRAINT DF_PurchaseReturns_VatF DEFAULT (0),
        NetTotalForeign   DECIMAL(18,4)  NOT NULL CONSTRAINT DF_PurchaseReturns_NetF DEFAULT (0),
        TaxableBase       DECIMAL(18,4)  NOT NULL CONSTRAINT DF_PurchaseReturns_TaxB DEFAULT (0),
        VatAmountBase     DECIMAL(18,4)  NOT NULL CONSTRAINT DF_PurchaseReturns_VatB DEFAULT (0),
        NetTotalBase      DECIMAL(18,4)  NOT NULL CONSTRAINT DF_PurchaseReturns_NetB DEFAULT (0),
        Status            NVARCHAR(20)   NOT NULL CONSTRAINT DF_PurchaseReturns_Status DEFAULT (N'POSTED'),
        StockTransId      INT            NULL,
        JournalId         INT            NULL,
        Reason            NVARCHAR(400)  NOT NULL CONSTRAINT DF_PurchaseReturns_Reason DEFAULT (N''),
        CreatedBy         INT            NOT NULL,
        CreatedAt         DATETIME2(0)   NOT NULL CONSTRAINT DF_PurchaseReturns_CreatedAt DEFAULT (SYSDATETIME())
    );
END

-- 4. Purchase Return Lines
IF OBJECT_ID(N'dbo.PurchaseReturnLines', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PurchaseReturnLines (
        ReturnLineId         INT           IDENTITY(1,1) NOT NULL CONSTRAINT PK_PurchaseReturnLines PRIMARY KEY,
        ReturnId             INT           NOT NULL CONSTRAINT FK_PurchaseReturnLines_Header REFERENCES dbo.PurchaseReturns(ReturnId),
        OriginalLineId       INT           NOT NULL CONSTRAINT FK_PurchaseReturnLines_OrigLine REFERENCES dbo.PurchaseInvoiceLines(LineId),
        ItemId               INT           NOT NULL,
        UnitId               INT           NOT NULL,
        Quantity             DECIMAL(18,4) NOT NULL,
        ConversionFactor     DECIMAL(18,6) NOT NULL CONSTRAINT DF_PurchaseReturnLines_CF DEFAULT (1),
        BaseQuantity         DECIMAL(18,4) NOT NULL,
        UnitPriceForeign     DECIMAL(18,4) NOT NULL,
        LineTaxableBase      DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchaseReturnLines_TaxB DEFAULT (0),
        LineVatBase          DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchaseReturnLines_VatB DEFAULT (0),
        LineTotalBase        DECIMAL(18,4) NOT NULL CONSTRAINT DF_PurchaseReturnLines_TotB DEFAULT (0),
        UnitCostReversedBase DECIMAL(18,6) NOT NULL CONSTRAINT DF_PurchaseReturnLines_Cost DEFAULT (0)
    );
END

-- 5. Performance Indexes
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SalesReturns_OrigInv' AND object_id = OBJECT_ID(N'dbo.SalesReturns'))
    CREATE INDEX IX_SalesReturns_OrigInv ON dbo.SalesReturns (OriginalInvoiceId, ReturnDate);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SalesReturnLines_OrigLine' AND object_id = OBJECT_ID(N'dbo.SalesReturnLines'))
    CREATE INDEX IX_SalesReturnLines_OrigLine ON dbo.SalesReturnLines (OriginalLineId);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_PurchaseReturns_OrigInv' AND object_id = OBJECT_ID(N'dbo.PurchaseReturns'))
    CREATE INDEX IX_PurchaseReturns_OrigInv ON dbo.PurchaseReturns (OriginalInvoiceId, ReturnDate);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_PurchaseReturnLines_OrigLine' AND object_id = OBJECT_ID(N'dbo.PurchaseReturnLines'))
    CREATE INDEX IX_PurchaseReturnLines_OrigLine ON dbo.PurchaseReturnLines (OriginalLineId);

-- 6. Strict Schema Gate Verification (THROW 51021)
IF OBJECT_ID(N'dbo.SalesReturns', N'U') IS NULL
   OR OBJECT_ID(N'dbo.SalesReturnLines', N'U') IS NULL
   OR OBJECT_ID(N'dbo.PurchaseReturns', N'U') IS NULL
   OR OBJECT_ID(N'dbo.PurchaseReturnLines', N'U') IS NULL
BEGIN
    THROW 51021, N'فشل التحقق من مخطط المرتجعات الجزئية (021_PartialReturns.sql).', 1;
END
GO
