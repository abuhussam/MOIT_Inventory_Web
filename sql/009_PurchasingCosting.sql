/* ============================================================================
   ERP Phase 4 — Suppliers, Purchase Invoices, Landed Cost & WAC (v13.3)
   100% Idempotent Incremental Script — ZERO modifications to 001..008 tables.
   ============================================================================ */
SET NOCOUNT ON;
GO

/* 1. dbo.Suppliers */
IF OBJECT_ID(N'dbo.Suppliers', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Suppliers (
        SupplierId   INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        SupplierCode NVARCHAR(30)      NOT NULL UNIQUE,
        SupplierName NVARCHAR(200)     NOT NULL,
        Phone        NVARCHAR(60)      NOT NULL DEFAULT (N''),
        Email        NVARCHAR(120)     NOT NULL DEFAULT (N''),
        Address      NVARCHAR(250)     NOT NULL DEFAULT (N''),
        TaxNo        NVARCHAR(80)      NOT NULL DEFAULT (N''),
        AccountId    INT               NOT NULL CONSTRAINT FK_Suppliers_Account REFERENCES dbo.ChartOfAccounts(AccountId),
        IsActive     BIT               NOT NULL CONSTRAINT DF_Suppliers_Active DEFAULT (1),
        CreatedAt    DATETIME2(0)      NOT NULL CONSTRAINT DF_Suppliers_CreatedAt DEFAULT (SYSDATETIME())
    );
END
GO

/* 2. dbo.ItemCosts (Weighted Average Cost — WAC) */
IF OBJECT_ID(N'dbo.ItemCosts', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ItemCosts (
        ItemId               INT            NOT NULL PRIMARY KEY CONSTRAINT FK_ItemCosts_Item REFERENCES dbo.Items(ItemId),
        AvgCostBase          DECIMAL(18,6)  NOT NULL CONSTRAINT DF_ItemCosts_Avg DEFAULT (0),
        LastPurchaseCostBase DECIMAL(18,6)  NOT NULL CONSTRAINT DF_ItemCosts_Last DEFAULT (0),
        TotalQtyOnHand       DECIMAL(18,4)  NOT NULL CONSTRAINT DF_ItemCosts_Qty DEFAULT (0),
        UpdatedAt            DATETIME2(0)   NOT NULL CONSTRAINT DF_ItemCosts_Updated DEFAULT (SYSDATETIME())
    );
END
GO

/* 3. dbo.PurchaseInvoices */
IF OBJECT_ID(N'dbo.PurchaseInvoices', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PurchaseInvoices (
        InvoiceId         INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        InvoiceNo         NVARCHAR(40)      NOT NULL UNIQUE,
        SupplierInvoiceNo NVARCHAR(80)      NOT NULL DEFAULT (N''),
        InvoiceDate       DATE              NOT NULL,
        DueDate           DATE              NULL,
        SupplierId        INT               NOT NULL CONSTRAINT FK_PI_Supplier REFERENCES dbo.Suppliers(SupplierId),
        BranchId          INT               NOT NULL CONSTRAINT FK_PI_Branch REFERENCES dbo.Branches(BranchId),
        StoreId           INT               NOT NULL CONSTRAINT FK_PI_Store REFERENCES dbo.Stores(StoreId),
        CurrencyId        INT               NOT NULL CONSTRAINT FK_PI_Currency REFERENCES dbo.Currencies(CurrencyId),
        ExchangeRate      DECIMAL(18,6)     NOT NULL CONSTRAINT DF_PI_Rate DEFAULT (1.0),
        PaymentType       NVARCHAR(20)      NOT NULL CONSTRAINT CK_PI_PayType CHECK (PaymentType IN (N'CREDIT', N'CASH', N'BANK')),
        CashBoxId         INT               NULL     CONSTRAINT FK_PI_CashBox REFERENCES dbo.CashBoxes(CashBoxId),
        BankAccountId     INT               NULL     CONSTRAINT FK_PI_BankAcc REFERENCES dbo.BankAccounts(BankAccountId),
        SubtotalForeign   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        DiscountForeign   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        TaxForeign        DECIMAL(18,4)     NOT NULL DEFAULT (0),
        LandedCostBase    DECIMAL(18,4)     NOT NULL DEFAULT (0),
        NetTotalForeign   DECIMAL(18,4)     NOT NULL DEFAULT (0),
        NetTotalBase      DECIMAL(18,4)     NOT NULL DEFAULT (0),
        PaidAmountBase    DECIMAL(18,4)     NOT NULL DEFAULT (0),
        Status            NVARCHAR(20)      NOT NULL CONSTRAINT DF_PI_Status DEFAULT (N'POSTED')
                                            CONSTRAINT CK_PI_Status CHECK (Status IN (N'POSTED', N'CANCELLED')),
        StockTransId      INT               NULL,
        JournalId         INT               NOT NULL CONSTRAINT FK_PI_Journal REFERENCES dbo.JournalHeaders(JournalId),
        ReversalJournalId INT               NULL     CONSTRAINT FK_PI_RevJournal REFERENCES dbo.JournalHeaders(JournalId),
        Notes             NVARCHAR(400)     NOT NULL DEFAULT (N''),
        CreatedBy         INT               NOT NULL,
        CreatedAt         DATETIME2(0)      NOT NULL CONSTRAINT DF_PI_CreatedAt DEFAULT (SYSDATETIME())
    );
    CREATE INDEX IX_PurchaseInvoices_DateSup ON dbo.PurchaseInvoices (InvoiceDate DESC, SupplierId, Status);
END
GO

/* 4. dbo.PurchaseInvoiceLines */
IF OBJECT_ID(N'dbo.PurchaseInvoiceLines', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PurchaseInvoiceLines (
        LineId                  INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        InvoiceId               INT               NOT NULL CONSTRAINT FK_PIL_Invoice REFERENCES dbo.PurchaseInvoices(InvoiceId) ON DELETE CASCADE,
        [LineNo]                  INT               NOT NULL,
        ItemId                  INT               NOT NULL CONSTRAINT FK_PIL_Item REFERENCES dbo.Items(ItemId),
        UnitId                  INT               NOT NULL CONSTRAINT FK_PIL_Unit REFERENCES dbo.Units(UnitId),
        Quantity                DECIMAL(18,4)     NOT NULL CONSTRAINT CK_PIL_Qty CHECK (Quantity > 0),
        ConversionFactor        DECIMAL(18,6)     NOT NULL DEFAULT (1.0),
        BaseQuantity            DECIMAL(18,4)     NOT NULL CONSTRAINT CK_PIL_BaseQty CHECK (BaseQuantity > 0),
        UnitPriceForeign        DECIMAL(18,4)     NOT NULL CONSTRAINT CK_PIL_Price CHECK (UnitPriceForeign >= 0),
        LineTotalForeign        DECIMAL(18,4)     NOT NULL DEFAULT (0),
        LineTotalBase           DECIMAL(18,4)     NOT NULL DEFAULT (0),
        AllocatedLandedCostBase DECIMAL(18,4)     NOT NULL DEFAULT (0),
        EffectiveUnitCostBase   DECIMAL(18,6)     NOT NULL DEFAULT (0)
    );
END
GO

/* 5. dbo.PurchaseLandedCosts */
IF OBJECT_ID(N'dbo.PurchaseLandedCosts', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PurchaseLandedCosts (
        LandedCostId    INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        InvoiceId       INT               NOT NULL CONSTRAINT FK_PLC_Invoice REFERENCES dbo.PurchaseInvoices(InvoiceId) ON DELETE CASCADE,
        CostType        NVARCHAR(80)      NOT NULL,
        AmountBase      DECIMAL(18,4)     NOT NULL CONSTRAINT CK_PLC_Amt CHECK (AmountBase > 0),
        CreditAccountId INT               NOT NULL CONSTRAINT FK_PLC_CreditAcc REFERENCES dbo.ChartOfAccounts(AccountId),
        Notes           NVARCHAR(250)     NOT NULL DEFAULT (N'')
    );
END
GO

/* 6. Seed Default Cash/General Supplier */
DECLARE @SuppCtrlId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'2101');
IF @SuppCtrlId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.Suppliers WHERE SupplierCode = N'SUP-001')
BEGIN
    INSERT INTO dbo.Suppliers (SupplierCode, SupplierName, Phone, Email, Address, TaxNo, AccountId, IsActive)
    VALUES (N'SUP-001', N'مورد عام / مشتريات محلية', N'', N'', N'', N'', @SuppCtrlId, 1);
END
GO

/* 7. Grant Admin RBAC Permissions for Phase 4 Screens */
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL
BEGIN
    DECLARE @Screens TABLE (ScreenName NVARCHAR(100));
    INSERT INTO @Screens VALUES (N'Suppliers'), (N'PurchaseInvoices');
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminId, S.ScreenName, 1, 1, 1, 1, 1
    FROM @Screens S
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.UserPermissions UP WHERE UP.UserId = @AdminId AND UP.ScreenName = S.ScreenName
    );
END
GO
