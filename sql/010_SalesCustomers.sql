/* ============================================================================
   ERP Phase 5 — Customers, Hybrid Multi-Unit Pricing, Sales & COGS (v13.4)
   100% Idempotent Incremental Script — ZERO modifications to 001..009 tables.
   ============================================================================ */
SET NOCOUNT ON;
GO

/* 1. dbo.Customers */
IF OBJECT_ID(N'dbo.Customers', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Customers (
        CustomerId      INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        CustomerCode    NVARCHAR(30)      NOT NULL UNIQUE,
        CustomerName    NVARCHAR(200)     NOT NULL,
        Phone           NVARCHAR(60)      NOT NULL DEFAULT (N''),
        Email           NVARCHAR(120)     NOT NULL DEFAULT (N''),
        Address         NVARCHAR(250)     NOT NULL DEFAULT (N''),
        TaxNo           NVARCHAR(80)      NOT NULL DEFAULT (N''),
        CreditLimitBase DECIMAL(18,4)     NOT NULL CONSTRAINT DF_Customers_CreditLimit DEFAULT (0),
        AccountId       INT               NOT NULL CONSTRAINT FK_Customers_Account REFERENCES dbo.ChartOfAccounts(AccountId),
        IsActive        BIT               NOT NULL CONSTRAINT DF_Customers_Active DEFAULT (1),
        CreatedAt       DATETIME2(0)      NOT NULL CONSTRAINT DF_Customers_CreatedAt DEFAULT (SYSDATETIME())
    );
END
GO

/* 2. dbo.ItemPrices (Hybrid Multi-Unit Pricing) */
IF OBJECT_ID(N'dbo.ItemPrices', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ItemPrices (
        PriceId       INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        ItemId        INT               NOT NULL CONSTRAINT FK_ItemPrices_Item REFERENCES dbo.Items(ItemId),
        UnitId        INT               NOT NULL CONSTRAINT FK_ItemPrices_Unit REFERENCES dbo.Units(UnitId),
        SalePriceBase DECIMAL(18,4)     NOT NULL CONSTRAINT CK_IP_Sale CHECK (SalePriceBase >= 0),
        MinPriceBase  DECIMAL(18,4)     NOT NULL CONSTRAINT DF_IP_Min DEFAULT (0),
        UpdatedAt     DATETIME2(0)      NOT NULL CONSTRAINT DF_IP_Updated DEFAULT (SYSDATETIME()),
        CONSTRAINT UQ_ItemPrices_ItemUnit UNIQUE (ItemId, UnitId)
    );
END
GO

/* 3. dbo.SalesInvoices */
IF OBJECT_ID(N'dbo.SalesInvoices', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.SalesInvoices (
        InvoiceId         INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        InvoiceNo         NVARCHAR(40)      NOT NULL UNIQUE,
        InvoiceDate       DATE              NOT NULL,
        DueDate           DATE              NULL,
        CustomerId        INT               NOT NULL CONSTRAINT FK_SI_Customer REFERENCES dbo.Customers(CustomerId),
        BranchId          INT               NOT NULL CONSTRAINT FK_SI_Branch REFERENCES dbo.Branches(BranchId),
        StoreId           INT               NOT NULL CONSTRAINT FK_SI_Store REFERENCES dbo.Stores(StoreId),
        CostCenterId      INT               NULL     CONSTRAINT FK_SI_CostCenter REFERENCES dbo.CostCenters(CostCenterId),
        CurrencyId        INT               NOT NULL CONSTRAINT FK_SI_Currency REFERENCES dbo.Currencies(CurrencyId),
        ExchangeRate      DECIMAL(18,6)     NOT NULL CONSTRAINT DF_SI_Rate DEFAULT (1.0),
        PaymentType       NVARCHAR(20)      NOT NULL CONSTRAINT CK_SI_PayType CHECK (PaymentType IN (N'CASH', N'BANK', N'CREDIT')),
        CashBoxId         INT               NULL     CONSTRAINT FK_SI_CashBox REFERENCES dbo.CashBoxes(CashBoxId),
        BankAccountId     INT               NULL     CONSTRAINT FK_SI_BankAcc REFERENCES dbo.BankAccounts(BankAccountId),
        SubtotalForeign   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        DiscountForeign   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        TaxForeign        DECIMAL(18,4)     NOT NULL DEFAULT (0),
        NetTotalForeign   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        NetTotalBase      DECIMAL(18,4)     NOT NULL DEFAULT (0),
        PaidAmountBase    DECIMAL(18,4)     NOT NULL DEFAULT (0),
        TotalCogsBase     DECIMAL(18,4)     NOT NULL DEFAULT (0),
        GrossProfitBase   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        Status            NVARCHAR(20)      NOT NULL CONSTRAINT DF_SI_Status DEFAULT (N'POSTED')
                                            CONSTRAINT CK_SI_Status CHECK (Status IN (N'POSTED', N'CANCELLED')),
        StockTransId      INT               NULL,
        JournalId         INT               NOT NULL CONSTRAINT FK_SI_Journal REFERENCES dbo.JournalHeaders(JournalId),
        ReversalJournalId INT               NULL     CONSTRAINT FK_SI_RevJournal REFERENCES dbo.JournalHeaders(JournalId),
        Notes             NVARCHAR(400)     NOT NULL DEFAULT (N''),
        CreatedBy         INT               NOT NULL,
        CreatedAt         DATETIME2(0)      NOT NULL CONSTRAINT DF_SI_CreatedAt DEFAULT (SYSDATETIME())
    );
    CREATE INDEX IX_SalesInvoices_DateCus ON dbo.SalesInvoices (InvoiceDate DESC, CustomerId, Status);
END
GO

/* 4. dbo.SalesInvoiceLines */
IF OBJECT_ID(N'dbo.SalesInvoiceLines', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.SalesInvoiceLines (
        LineId           INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        InvoiceId        INT               NOT NULL CONSTRAINT FK_SIL_Invoice REFERENCES dbo.SalesInvoices(InvoiceId) ON DELETE CASCADE,
        [LineNo]           INT               NOT NULL,
        ItemId           INT               NOT NULL CONSTRAINT FK_SIL_Item REFERENCES dbo.Items(ItemId),
        UnitId           INT               NOT NULL CONSTRAINT FK_SIL_Unit REFERENCES dbo.Units(UnitId),
        Quantity         DECIMAL(18,4)     NOT NULL CONSTRAINT CK_SIL_Qty CHECK (Quantity > 0),
        ConversionFactor DECIMAL(18,6)     NOT NULL DEFAULT (1.0),
        BaseQuantity     DECIMAL(18,4)     NOT NULL CONSTRAINT CK_SIL_BaseQty CHECK (BaseQuantity > 0),
        UnitPriceForeign DECIMAL(18,4)     NOT NULL CONSTRAINT CK_SIL_Price CHECK (UnitPriceForeign >= 0),
        LineTotalForeign DECIMAL(18,4)     NOT NULL DEFAULT (0),
        LineTotalBase    DECIMAL(18,4)     NOT NULL DEFAULT (0),
        UnitWacBase      DECIMAL(18,6)     NOT NULL DEFAULT (0),
        LineCogsBase     DECIMAL(18,4)     NOT NULL DEFAULT (0)
    );
END
GO

/* 5. Seed Default Walk-in Cash Customer */
DECLARE @CustCtrlId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'1104');
IF @CustCtrlId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.Customers WHERE CustomerCode = N'CUS-001')
BEGIN
    INSERT INTO dbo.Customers (CustomerCode, CustomerName, Phone, Email, Address, TaxNo, CreditLimitBase, AccountId, IsActive)
    VALUES (N'CUS-001', N'عميل نقدي عام (نقطة بيع)', N'', N'', N'', N'', 0, @CustCtrlId, 1);
END
GO

/* 6. Grant Admin RBAC Permissions for Phase 5 Screens */
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL
BEGIN
    DECLARE @Screens TABLE (ScreenName NVARCHAR(100));
    INSERT INTO @Screens VALUES (N'Customers'), (N'SalesInvoices'), (N'QuickPOS');
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminId, S.ScreenName, 1, 1, 1, 1, 1
    FROM @Screens S
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.UserPermissions UP WHERE UP.UserId = @AdminId AND UP.ScreenName = S.ScreenName
    );
END
GO
