-- Store the actual inventory cost reversed on new purchase returns.
-- Historical rows deliberately remain NULL; never reconstruct a guessed cost.
SET NOCOUNT ON;
IF COL_LENGTH(N'dbo.PurchaseReturnLines', N'LineInventoryCostBase') IS NULL
    ALTER TABLE dbo.PurchaseReturnLines ADD LineInventoryCostBase DECIMAL(18,4) NULL;
