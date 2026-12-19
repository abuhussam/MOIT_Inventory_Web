"""Independent exact, read-only reconciliation. No corrections or guessed history."""

# SQL Server 2014-compatible; every check returns a scalar mismatch count.
CHECKS = {
    "journal_header_line_balance": """
      SELECT COUNT_BIG(*) FROM (
        SELECT H.JournalId FROM dbo.JournalHeaders H LEFT JOIN dbo.JournalLines L ON L.JournalId=H.JournalId
        WHERE H.Status IN (N'POSTED',N'REVERSED')
        GROUP BY H.JournalId,H.TotalDebitBase,H.TotalCreditBase
        HAVING COUNT(L.LineId)=0 OR SUM(L.DebitBase)<>SUM(L.CreditBase)
            OR SUM(L.DebitBase)<>H.TotalDebitBase OR SUM(L.CreditBase)<>H.TotalCreditBase
      ) A""",
    "stock_movement_balance": """
      WITH Movement AS (
        SELECT T.ToStoreId AS StoreId,L.ItemId,L.BaseQuantity AS Qty FROM dbo.Transactions T
        JOIN dbo.TransactionLines L ON L.TransId=T.TransId WHERE T.IsCancelled=0 AND T.TransType IN (N'IN',N'TRANSFER')
        UNION ALL
        SELECT T.FromStoreId,L.ItemId,-L.BaseQuantity FROM dbo.Transactions T
        JOIN dbo.TransactionLines L ON L.TransId=T.TransId WHERE T.IsCancelled=0 AND T.TransType IN (N'OUT',N'TRANSFER')
      ), Expected AS (SELECT StoreId,ItemId,SUM(Qty) Qty FROM Movement GROUP BY StoreId,ItemId)
      SELECT COUNT_BIG(*) FROM Expected E FULL OUTER JOIN dbo.StockBalances B
      ON E.StoreId=B.StoreId AND E.ItemId=B.ItemId WHERE COALESCE(E.Qty,0)<>COALESCE(B.Quantity,0)""",
    "negative_stock": "SELECT COUNT_BIG(*) FROM dbo.StockBalances WHERE Quantity<0",
}
for prefix in ("Sales", "Purchase"):
    # Identifiers are fixed constants, never user input.
    CHECKS[prefix.lower()+"_orphan_posting"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.{prefix}Invoices I
      LEFT JOIN dbo.JournalHeaders J ON J.JournalId=I.JournalId
      LEFT JOIN dbo.Transactions T ON T.TransId=I.StockTransId
      WHERE I.Status=N'POSTED' AND (J.JournalId IS NULL OR T.TransId IS NULL)"""
    CHECKS[prefix.lower()+"_return_over_quantity"] = f"""
      SELECT COUNT_BIG(*) FROM (
        SELECT O.LineId FROM dbo.{prefix}InvoiceLines O
        JOIN dbo.{prefix}ReturnLines L ON L.OriginalLineId=O.LineId
        JOIN dbo.{prefix}Returns H ON H.ReturnId=L.ReturnId AND H.Status=N'POSTED'
        GROUP BY O.LineId,O.Quantity HAVING SUM(L.Quantity)>O.Quantity
      ) A"""
    CHECKS[prefix.lower()+"_return_orphan_posting"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.{prefix}Returns R
      LEFT JOIN dbo.JournalHeaders J ON J.JournalId=R.JournalId
      LEFT JOIN dbo.Transactions T ON T.TransId=R.StockTransId
      WHERE R.Status=N'POSTED' AND (J.JournalId IS NULL OR T.TransId IS NULL)"""

# Check source/reversal graph in both directions, including reversals of reversals.
CHECKS["journal_reversal_link"] = """
    SELECT COUNT_BIG(*) FROM dbo.JournalHeaders J
    LEFT JOIN dbo.JournalHeaders R ON R.JournalId=J.ReversedByJournalId
    WHERE (J.Status=N'REVERSED' AND (
        R.JournalId IS NULL OR R.Status NOT IN (N'POSTED',N'REVERSED')
        OR R.SourceModule<>N'REVERSAL' OR R.SourceRefId IS NULL
        OR R.SourceRefId<>J.JournalId OR R.BranchId<>J.BranchId
        OR R.JournalId=J.JournalId))
      OR (J.Status<>N'REVERSED' AND J.ReversedByJournalId IS NOT NULL)
      OR (J.SourceModule=N'REVERSAL' AND J.Status IN (N'POSTED',N'REVERSED')
        AND NOT EXISTS (SELECT 1 FROM dbo.JournalHeaders O
          WHERE O.JournalId=J.SourceRefId AND O.Status=N'REVERSED'
            AND O.ReversedByJournalId=J.JournalId))
"""
CHECKS["journal_reversal_exact_lines"] = """
    WITH Pairs AS (
      SELECT JournalId,ReversedByJournalId FROM dbo.JournalHeaders
      WHERE Status=N'REVERSED' AND ReversedByJournalId IS NOT NULL
    ), Movements AS (
      SELECT P.JournalId,L.AccountId,L.CostCenterId,L.CurrencyId,L.ExchangeRate,
             L.DebitForeign,L.CreditForeign,L.DebitBase,L.CreditBase,CAST(1 AS BIGINT) N
      FROM Pairs P JOIN dbo.JournalLines L ON L.JournalId=P.JournalId
      UNION ALL
      SELECT P.JournalId,L.AccountId,L.CostCenterId,L.CurrencyId,L.ExchangeRate,
             L.CreditForeign,L.DebitForeign,L.CreditBase,L.DebitBase,CAST(-1 AS BIGINT)
      FROM Pairs P JOIN dbo.JournalLines L ON L.JournalId=P.ReversedByJournalId
    )
    SELECT COUNT_BIG(DISTINCT JournalId) FROM (
      SELECT JournalId FROM Movements
      GROUP BY JournalId,AccountId,CostCenterId,CurrencyId,ExchangeRate,
               DebitForeign,CreditForeign,DebitBase,CreditBase
      HAVING SUM(N)<>0
    ) Differences
"""
for link in ("JournalId","StockTransId"):
    CHECKS["document_duplicate_"+link.lower()] = f"""
      WITH Links AS (
        SELECT {link} FROM dbo.SalesInvoices WHERE {link} IS NOT NULL
        UNION ALL SELECT {link} FROM dbo.PurchaseInvoices WHERE {link} IS NOT NULL
        UNION ALL SELECT {link} FROM dbo.SalesReturns WHERE {link} IS NOT NULL
        UNION ALL SELECT {link} FROM dbo.PurchaseReturns WHERE {link} IS NOT NULL
      )
      SELECT COUNT_BIG(*) FROM (
        SELECT {link} FROM Links GROUP BY {link} HAVING COUNT_BIG(*)>1
      ) DuplicateLinks
    """

CHECKS["voucher_journal_link"] = """
    SELECT COUNT_BIG(*) FROM dbo.TreasuryVouchers V
    LEFT JOIN dbo.JournalHeaders J ON V.JournalId=J.JournalId
    LEFT JOIN dbo.JournalHeaders R ON V.ReversalJournalId=R.JournalId
    WHERE (V.Status IN (N'POSTED',N'CANCELLED') AND J.JournalId IS NULL)
       OR (V.Status IN (N'PENDING_APPROVAL',N'REJECTED') AND (V.JournalId IS NOT NULL OR V.ReversalJournalId IS NOT NULL))
       OR (V.Status=N'POSTED' AND J.Status<>N'POSTED')
       OR (V.Status=N'CANCELLED' AND (R.JournalId IS NULL OR R.Status<>N'POSTED'))
"""
# Treasury documents have persisted branch, rate and amount snapshots.
# Account mappings may change, so historical current-account mismatches are
# reviewed separately rather than interpreted as confirmed corruption.
CHECKS["voucher_treasury_amount"] = """
    SELECT COUNT_BIG(*) FROM dbo.TreasuryVouchers V
    LEFT JOIN dbo.JournalHeaders J ON J.JournalId=V.JournalId
    WHERE V.Status=N'POSTED' AND (
      J.JournalId IS NULL OR J.Status<>N'POSTED'
      OR J.BranchId<>V.BranchId OR J.JournalDate<>V.VoucherDate
      OR J.SourceModule<>CASE V.VoucherType WHEN N'RECEIPT' THEN N'TREASURY_RV' ELSE N'TREASURY_PV' END
      OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
        AND L.AccountId<>V.CounterAccountId AND L.CurrencyId=V.CurrencyId AND L.ExchangeRate=V.ExchangeRate
        AND ((V.VoucherType=N'RECEIPT' AND L.DebitBase=V.AmountBase AND L.DebitForeign=V.AmountForeign AND L.CreditBase=0 AND L.CreditForeign=0)
          OR (V.VoucherType=N'PAYMENT' AND L.CreditBase=V.AmountBase AND L.CreditForeign=V.AmountForeign AND L.DebitBase=0 AND L.DebitForeign=0)))
    )
"""
CHECKS["cheque_voucher_snapshot"] = """
    SELECT COUNT_BIG(*) FROM dbo.Cheques C
    JOIN dbo.TreasuryVouchers V ON V.VoucherId=C.VoucherId
    WHERE V.PaymentMethod<>N'CHEQUE' OR C.BranchId<>V.BranchId
      OR C.CurrencyId<>V.CurrencyId OR C.ExchangeRate<>V.ExchangeRate
      OR C.AmountForeign<>V.AmountForeign OR C.AmountBase<>V.AmountBase
      OR C.CounterAccountId<>V.CounterAccountId OR C.IssueDate<>V.VoucherDate
      OR C.ChequeType<>CASE V.VoucherType WHEN N'RECEIPT' THEN N'INCOMING' ELSE N'OUTGOING' END
      OR (V.Status=N'CANCELLED' AND C.Status<>N'CANCELLED')
"""
CHECKS["cheque_clearing_journal"] = """
    SELECT COUNT_BIG(*) FROM dbo.Cheques C
    LEFT JOIN dbo.JournalHeaders J ON J.JournalId=C.ClearingJournalId
    WHERE C.Status IN (N'CLEARED',N'BOUNCED') AND (
      J.JournalId IS NULL OR J.Status<>N'POSTED' OR J.BranchId<>C.BranchId
      OR J.SourceRefId IS NULL OR J.SourceRefId<>C.ChequeId
      OR J.SourceModule<>CASE C.Status WHEN N'CLEARED' THEN N'CHEQUE_CLEAR' ELSE N'CHEQUE_BOUNCE' END
      OR J.TotalDebitBase<>C.AmountBase OR J.TotalCreditBase<>C.AmountBase
      OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
        AND L.CurrencyId=C.CurrencyId AND L.ExchangeRate=C.ExchangeRate
        AND L.DebitBase=C.AmountBase AND L.DebitForeign=C.AmountForeign AND L.CreditBase=0)
      OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
        AND L.CurrencyId=C.CurrencyId AND L.ExchangeRate=C.ExchangeRate
        AND L.CreditBase=C.AmountBase AND L.CreditForeign=C.AmountForeign AND L.DebitBase=0)
    )
"""
CHECKS["cheque_duplicate_voucher"] = """
    SELECT COUNT_BIG(*) FROM (
      SELECT VoucherId FROM dbo.Cheques WHERE VoucherId IS NOT NULL
      GROUP BY VoucherId HAVING COUNT_BIG(*)>1
    ) D
"""
CHECKS["settlement_voucher_consistency"] = """
    SELECT COUNT_BIG(*) FROM dbo.InvoiceSettlementAllocations A
    LEFT JOIN dbo.TreasuryVouchers V ON V.VoucherId=A.VoucherId
    WHERE V.VoucherId IS NULL OR (V.Status=N'CANCELLED' AND A.IsReversed=0)
       OR (A.InvoiceType=N'SALES' AND V.VoucherType<>N'RECEIPT')
       OR (A.InvoiceType=N'PURCHASE' AND V.VoucherType<>N'PAYMENT')
       OR A.CurrencyId<>V.CurrencyId
"""
CHECKS["voucher_allocation_exceeds_amount"] = """
    SELECT COUNT_BIG(*) FROM (
      SELECT V.VoucherId FROM dbo.TreasuryVouchers V JOIN dbo.InvoiceSettlementAllocations A ON V.VoucherId=A.VoucherId
      WHERE V.Status=N'POSTED' AND A.IsReversed=0
      GROUP BY V.VoucherId,V.AmountForeign HAVING SUM(A.AllocatedForeign)>V.AmountForeign
    ) X
"""
CHECKS["asset_book_value"] = """
    SELECT COUNT_BIG(*) FROM dbo.FixedAssets
    WHERE NetBookValueBase<>AcquisitionCostBase-AccumulatedDeprBase
       OR AccumulatedDeprBase<0 OR NetBookValueBase<SalvageValueBase
"""
CHECKS["asset_depreciation_journal_link"] = """
    SELECT COUNT_BIG(*) FROM dbo.FixedAssetDepreciationRuns D LEFT JOIN dbo.JournalHeaders J ON D.JournalId=J.JournalId
    WHERE J.JournalId IS NULL OR J.Status<>N'POSTED'
"""
CHECKS["asset_disposal_journal_link"] = """
    SELECT COUNT_BIG(*) FROM dbo.FixedAssets A LEFT JOIN dbo.JournalHeaders J ON A.DisposalJournalId=J.JournalId
    WHERE A.Status=N'DISPOSED' AND (J.JournalId IS NULL OR J.Status<>N'POSTED')
"""
# Check the persisted document snapshots and their explicitly linked journals.
# Never infer historical account mappings from today's AccountingSettings.
# Compare individual DECIMAL(18,4) amounts directly to the posted lines;
# no subtraction of DECIMAL(38,4) aggregates.
CHECKS["asset_acquisition_posted_amount"] = """
    SELECT COUNT_BIG(*) FROM dbo.FixedAssets A
    LEFT JOIN dbo.JournalHeaders J ON J.JournalId=A.AcquisitionJournalId
    WHERE A.AcquisitionJournalId IS NOT NULL AND (
        J.JournalId IS NULL OR J.Status<>N'POSTED' OR J.SourceModule<>N'FIXED_ASSET_ACQ'
        OR J.BranchId<>A.BranchId OR J.JournalDate<>A.PurchaseDate
        OR J.TotalDebitBase<>A.AcquisitionCostBase
        OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
            AND L.AccountId=A.AssetAccountId AND L.DebitBase=A.AcquisitionCostBase AND L.CreditBase=0)
    )
"""
CHECKS["asset_depreciation_posted_amount"] = """
    SELECT COUNT_BIG(*) FROM dbo.FixedAssetDepreciationRuns D
    JOIN dbo.FixedAssets A ON A.AssetId=D.AssetId
    LEFT JOIN dbo.JournalHeaders J ON J.JournalId=D.JournalId
    WHERE D.DeprAmountBase<=0 OR J.JournalId IS NULL OR J.Status<>N'POSTED'
        OR J.SourceModule<>N'ASSET_DEPR' OR J.BranchId<>A.BranchId OR J.JournalDate<>D.RunDate
        OR J.TotalDebitBase<>D.DeprAmountBase
        OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
            AND L.AccountId=A.DeprExpenseAccountId AND L.DebitBase=D.DeprAmountBase AND L.CreditBase=0)
        OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
            AND L.AccountId=A.AccumDeprAccountId AND L.CreditBase=D.DeprAmountBase AND L.DebitBase=0)
"""
CHECKS["asset_disposal_posted_amount"] = """
    SELECT COUNT_BIG(*) FROM dbo.FixedAssets A
    LEFT JOIN dbo.JournalHeaders J ON J.JournalId=A.DisposalJournalId
    WHERE A.Status=N'DISPOSED' AND (
        J.JournalId IS NULL OR J.Status<>N'POSTED' OR J.SourceModule<>N'ASSET_DISPOSAL'
        OR J.BranchId<>A.BranchId OR A.DisposalDate IS NULL OR J.JournalDate<>A.DisposalDate
        OR A.DisposalProceedsBase IS NULL OR A.DisposalProceedsBase<0
        OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
            AND L.AccountId=A.AssetAccountId AND L.CreditBase=A.AcquisitionCostBase AND L.DebitBase=0)
        OR (A.AccumulatedDeprBase>0 AND NOT EXISTS
            (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
             AND L.AccountId=A.AccumDeprAccountId AND L.DebitBase=A.AccumulatedDeprBase AND L.CreditBase=0))
    )
"""
CHECKS["asset_shared_journal_link"] = """
    SELECT COUNT_BIG(*) FROM (
        SELECT JournalId FROM (
            SELECT AcquisitionJournalId AS JournalId FROM dbo.FixedAssets WHERE AcquisitionJournalId IS NOT NULL
            UNION ALL SELECT JournalId FROM dbo.FixedAssetDepreciationRuns
            UNION ALL SELECT DisposalJournalId FROM dbo.FixedAssets WHERE DisposalJournalId IS NOT NULL
        ) Links GROUP BY JournalId HAVING COUNT_BIG(*)>1
    ) Shared
"""

for prefix,kind in (("Sales","SALES"),("Purchase","PURCHASE")):
    CHECKS[prefix.lower()+"_allocation_invoice_link"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.InvoiceSettlementAllocations A
      LEFT JOIN dbo.{prefix}Invoices I ON I.InvoiceId=A.InvoiceId
      WHERE A.InvoiceType=N'{kind}' AND (I.InvoiceId IS NULL OR A.CurrencyId<>I.CurrencyId)
    """

REVIEW = {
    # Registration without an acquisition posting is an allowed workflow.
    # Missing evidence is not a fabricated accounting difference or a PASS for full coverage.
    "asset_acquisition_link_missing": "SELECT COUNT_BIG(*) FROM dbo.FixedAssets WHERE AcquisitionJournalId IS NULL",
    "asset_depreciation_history_residual": """
      SELECT COUNT_BIG(*) FROM dbo.FixedAssets A
      LEFT JOIN (SELECT AssetId,SUM(DeprAmountBase) Total FROM dbo.FixedAssetDepreciationRuns GROUP BY AssetId) D
      ON D.AssetId=A.AssetId WHERE A.AccumulatedDeprBase<>COALESCE(D.Total,0)
    """,
    "purchase_return_cost_snapshot_missing": """
      SELECT COUNT_BIG(*) FROM dbo.PurchaseReturnLines L JOIN dbo.PurchaseReturns R ON R.ReturnId=L.ReturnId
      WHERE R.Status=N'POSTED' AND L.LineInventoryCostBase IS NULL""",
    "purchase_vat_snapshot_missing": "SELECT COUNT_BIG(*) FROM dbo.PurchaseInvoiceLines WHERE VatSnapshotRecorded=0 OR VatSnapshotRecorded IS NULL",
    "sales_vat_snapshot_missing": "SELECT COUNT_BIG(*) FROM dbo.SalesInvoiceLines WHERE VatSnapshotRecorded=0 OR VatSnapshotRecorded IS NULL",
}

# Document-level credit posting coverage, not a full party balance assertion.
# The invoice has no historical party-account snapshot. A mismatch against
# today's party account requires review, not an inferred historical mapping.
for prefix,party,source,side,other in (
    ("Sales","Customer","SALES_INV","Debit","Credit"),
    ("Purchase","Supplier","PURCHASE_INV","Credit","Debit"),
):
    key = prefix.lower()
    CHECKS[key+"_credit_journal_document"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.{prefix}Invoices I
      LEFT JOIN dbo.JournalHeaders J ON J.JournalId=I.JournalId
      WHERE I.Status=N'POSTED' AND I.PaymentType=N'CREDIT' AND (
        J.JournalId IS NULL OR J.Status<>N'POSTED' OR J.SourceModule<>N'{source}'
        OR J.BranchId<>I.BranchId OR J.JournalDate<>I.InvoiceDate
        OR NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=J.JournalId
          AND L.CurrencyId=I.CurrencyId AND L.ExchangeRate=I.ExchangeRate
          AND L.{side}Foreign=I.NetTotalForeign AND L.{side}Base=I.NetTotalBase
          AND L.{other}Foreign=0 AND L.{other}Base=0)
      )
    """
    REVIEW[key+"_credit_current_party_account_unconfirmed"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.{prefix}Invoices I
      JOIN dbo.{party}s P ON P.{party}Id=I.{party}Id
      WHERE I.Status=N'POSTED' AND I.PaymentType=N'CREDIT'
        AND NOT EXISTS (SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=I.JournalId
          AND L.AccountId=P.AccountId AND L.CurrencyId=I.CurrencyId AND L.ExchangeRate=I.ExchangeRate
          AND L.{side}Foreign=I.NetTotalForeign AND L.{side}Base=I.NetTotalBase
          AND L.{other}Foreign=0 AND L.{other}Base=0)
    """
    REVIEW[key+"_shared_party_account"] = f"""
      SELECT COUNT_BIG(*) FROM (
        SELECT AccountId FROM dbo.{party}s GROUP BY AccountId HAVING COUNT_BIG(*)>1
      ) Shared
    """

# Current-account control balance comparison. It is intentionally a review
# finding: current party mappings, manual/opening entries, unallocated vouchers
# and FX revaluation can explain a difference. Do not allocate it to a party.
for prefix,party,note,sign in (
    ("Sales","Customer","CREDIT_NOTE","1"),
    ("Purchase","Supplier","DEBIT_NOTE","-1"),
):
    payment_types = "N'CREDIT',N'MIXED'" if prefix=="Sales" else "N'CREDIT'"
    REVIEW[prefix.lower()+"_current_control_balance_residual"] = f"""
      WITH Accounts AS (
        SELECT AccountId FROM dbo.{party}s
        UNION
        SELECT AccountId FROM dbo.AccountingSettings
        WHERE SettingKey=N'{"CUSTOMERS_CONTROL" if prefix=="Sales" else "SUPPLIERS_CONTROL"}'
      ), Movements AS (
        SELECT P.AccountId,I.BranchId,I.CurrencyId,
          CAST(({sign})*(I.NetTotalBase-I.PaidAmountBase) AS DECIMAL(20,4)) Amount
        FROM dbo.{prefix}Invoices I JOIN dbo.{party}s P ON P.{party}Id=I.{party}Id
        WHERE I.Status=N'POSTED' AND I.PaymentType IN ({payment_types})
        UNION ALL
        SELECT P.AccountId,R.BranchId,R.CurrencyId,
          CAST(-({sign})*R.NetTotalBase AS DECIMAL(20,4))
        FROM dbo.{prefix}Returns R JOIN dbo.{party}s P ON P.{party}Id=R.{party}Id
        WHERE R.Status=N'POSTED' AND R.RefundType=N'{note}'
        UNION ALL
        SELECT L.AccountId,J.BranchId,L.CurrencyId,
          CAST(L.CreditBase-L.DebitBase AS DECIMAL(20,4))
        FROM dbo.JournalLines L JOIN dbo.JournalHeaders J ON J.JournalId=L.JournalId
        JOIN Accounts A ON A.AccountId=L.AccountId
        WHERE J.Status IN (N'POSTED',N'REVERSED')
      )
      SELECT COUNT_BIG(*) FROM (
        SELECT AccountId,BranchId,CurrencyId FROM Movements
        GROUP BY AccountId,BranchId,CurrencyId HAVING SUM(Amount)<>0
      ) Residual
    """

# Register carrying cost and accumulated depreciation vs ALL posted GL lines,
# by account and branch. Disposed assets must contribute zero carrying balance.
# Opening/manual adjustments and unlinked assets remain review findings.
REVIEW["asset_current_control_balance_residual"] = """
    WITH Accounts AS (
        SELECT AssetAccountId AccountId FROM dbo.FixedAssets
        UNION SELECT AccumDeprAccountId FROM dbo.FixedAssets
        UNION SELECT AccountId FROM dbo.AccountingSettings
          WHERE SettingKey IN (N'FIXED_ASSETS_COST',N'ACCUMULATED_DEPRECIATION')
    ), Movements AS (
        SELECT AssetAccountId AccountId,BranchId,AcquisitionCostBase Amount
        FROM dbo.FixedAssets WHERE Status<>N'DISPOSED'
        UNION ALL SELECT AccumDeprAccountId,BranchId,-AccumulatedDeprBase
        FROM dbo.FixedAssets WHERE Status<>N'DISPOSED'
        UNION ALL
        SELECT L.AccountId,J.BranchId,L.CreditBase-L.DebitBase
        FROM dbo.JournalLines L JOIN dbo.JournalHeaders J ON J.JournalId=L.JournalId
        JOIN Accounts A ON A.AccountId=L.AccountId
        WHERE J.Status IN (N'POSTED',N'REVERSED')
    )
    SELECT COUNT_BIG(*) FROM (
        SELECT AccountId,BranchId FROM Movements GROUP BY AccountId,BranchId
        HAVING SUM(Amount)<>0
    ) Residual
"""
CHECKS["asset_orphan_source_journal"] = """
    SELECT COUNT_BIG(*) FROM dbo.JournalHeaders J
    WHERE J.Status=N'POSTED' AND (
      (J.SourceModule=N'FIXED_ASSET_ACQ' AND NOT EXISTS
        (SELECT 1 FROM dbo.FixedAssets A WHERE A.AcquisitionJournalId=J.JournalId))
      OR (J.SourceModule=N'ASSET_DEPR' AND NOT EXISTS
        (SELECT 1 FROM dbo.FixedAssetDepreciationRuns D WHERE D.JournalId=J.JournalId))
      OR (J.SourceModule=N'ASSET_DISPOSAL' AND NOT EXISTS
        (SELECT 1 FROM dbo.FixedAssets A WHERE A.DisposalJournalId=J.JournalId))
    )
"""

# Current account coverage is not independent bank statement or cash-count proof.
REVIEW["treasury_current_account_unconfirmed"] = """
    WITH Docs AS (
      SELECT V.*,CASE V.PaymentMethod WHEN N'CASH' THEN B.AccountId
        WHEN N'BANK' THEN K.AccountId ELSE S.AccountId END CurrentAccount
      FROM dbo.TreasuryVouchers V
      LEFT JOIN dbo.CashBoxes B ON B.CashBoxId=V.CashBoxId
      LEFT JOIN dbo.BankAccounts K ON K.BankAccountId=V.BankAccountId
      LEFT JOIN dbo.AccountingSettings S ON S.SettingKey=CASE V.VoucherType
        WHEN N'RECEIPT' THEN N'PDC_RECEIVABLE' ELSE N'PDC_PAYABLE' END
      WHERE V.Status=N'POSTED'
    )
    SELECT COUNT_BIG(*) FROM Docs V WHERE V.CurrentAccount IS NULL OR NOT EXISTS (
      SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=V.JournalId
        AND L.AccountId=V.CurrentAccount AND L.CurrencyId=V.CurrencyId AND L.ExchangeRate=V.ExchangeRate
        AND ((V.VoucherType=N'RECEIPT' AND L.DebitBase=V.AmountBase AND L.DebitForeign=V.AmountForeign AND L.CreditBase=0)
          OR (V.VoucherType=N'PAYMENT' AND L.CreditBase=V.AmountBase AND L.CreditForeign=V.AmountForeign AND L.DebitBase=0))
    )
"""
REVIEW["cheque_pending_control_balance_residual"] = """
    WITH Accounts AS (
      SELECT SettingKey,AccountId FROM dbo.AccountingSettings
      WHERE SettingKey IN (N'PDC_RECEIVABLE',N'PDC_PAYABLE')
    ), Movements AS (
      SELECT A.AccountId,C.BranchId,C.CurrencyId,
        CASE C.ChequeType WHEN N'INCOMING' THEN C.AmountBase ELSE -C.AmountBase END Amount
      FROM dbo.Cheques C JOIN Accounts A ON A.SettingKey=CASE C.ChequeType
        WHEN N'INCOMING' THEN N'PDC_RECEIVABLE' ELSE N'PDC_PAYABLE' END
      WHERE C.Status=N'PENDING'
      UNION ALL
      SELECT L.AccountId,J.BranchId,L.CurrencyId,L.CreditBase-L.DebitBase
      FROM dbo.JournalLines L JOIN dbo.JournalHeaders J ON J.JournalId=L.JournalId
      WHERE J.Status IN (N'POSTED',N'REVERSED')
        AND EXISTS (SELECT 1 FROM Accounts A WHERE A.AccountId=L.AccountId)
    )
    SELECT COUNT_BIG(*) FROM (
      SELECT AccountId,BranchId,CurrencyId FROM Movements
      GROUP BY AccountId,BranchId,CurrencyId HAVING SUM(Amount)<>0
    ) Residual
"""
REVIEW["stock_cost_quantity_residual"] = """
    WITH Quantity AS (
      SELECT ItemId,SUM(Quantity) Qty FROM dbo.StockBalances GROUP BY ItemId
    )
    SELECT COUNT_BIG(*) FROM Quantity Q FULL OUTER JOIN dbo.ItemCosts C ON C.ItemId=Q.ItemId
    WHERE COALESCE(Q.Qty,0)<>COALESCE(C.TotalQtyOnHand,0)
"""
# WAC register is item-global; it cannot reconstruct historical per-store
# account mappings. Compare global value to the current inventory account set,
# and mark a residual for review rather than manufacture an allocation.
REVIEW["stock_carrying_value_control_residual"] = """
    WITH Accounts AS (
      SELECT AccountId FROM dbo.AccountingSettings WHERE SettingKey=N'INVENTORY_ASSET'
      UNION SELECT InventoryAccountID FROM dbo.ItemAccountingGroups WHERE InventoryAccountID IS NOT NULL
      UNION SELECT InventoryAccountID FROM dbo.StoreGroups WHERE InventoryAccountID IS NOT NULL
    ), Movements AS (
      SELECT CarryingValueBase Amount FROM dbo.ItemCosts WHERE CarryingValueBase IS NOT NULL
      UNION ALL
      SELECT L.CreditBase-L.DebitBase
      FROM dbo.JournalLines L JOIN dbo.JournalHeaders J ON J.JournalId=L.JournalId
      WHERE J.Status IN (N'POSTED',N'REVERSED')
        AND EXISTS (SELECT 1 FROM Accounts A WHERE A.AccountId=L.AccountId)
    )
    SELECT COUNT_BIG(*) FROM (SELECT SUM(Amount) Total FROM Movements) T WHERE Total<>0
"""
REVIEW["stock_cost_missing_or_invalid_value"] = """
    SELECT COUNT_BIG(*) FROM dbo.ItemCosts
    WHERE CarryingValueBase IS NULL OR CarryingValueBase<0 OR TotalQtyOnHand<0
      OR (TotalQtyOnHand=0 AND CarryingValueBase<>0)
"""

# PaidAmountBase may contain historical payments without an allocation trail.
# Do not erase that residual or assume a date; expose it for documentary review.
for prefix,kind,note in (("Sales","SALES","CREDIT_NOTE"),("Purchase","PURCHASE","DEBIT_NOTE")):
    REVIEW[prefix.lower()+"_unexplained_payment_residual"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.{prefix}Invoices I
      LEFT JOIN (SELECT InvoiceId,SUM(AllocatedBaseAtInvoice) Paid FROM dbo.InvoiceSettlementAllocations
                 WHERE InvoiceType=N'{kind}' AND IsReversed=0 GROUP BY InvoiceId) A ON A.InvoiceId=I.InvoiceId
      WHERE I.Status=N'POSTED' AND I.PaymentType=N'CREDIT' AND I.PaidAmountBase<>COALESCE(A.Paid,0)
    """
    # Compare remaining original-scale amount directly to SUM (DECIMAL(38,s));
    # subtracting the aggregate can reduce SQL Server decimal scale and hide 0.0001.
    REVIEW[prefix.lower()+"_negative_open_balance"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.{prefix}Invoices I
      LEFT JOIN (SELECT OriginalInvoiceId,SUM(NetTotalBase) Total FROM dbo.{prefix}Returns
                 WHERE Status=N'POSTED' AND RefundType=N'{note}' GROUP BY OriginalInvoiceId) R ON R.OriginalInvoiceId=I.InvoiceId
      WHERE I.Status=N'POSTED' AND I.PaymentType=N'CREDIT' AND I.NetTotalBase-I.PaidAmountBase<COALESCE(R.Total,0)
    """


# MIXED is base-currency only; the original tender evidence is immutable.
CHECKS["mixed_payment_totals"] = """
    WITH P AS (
        SELECT InvoiceId,COUNT(DISTINCT Method) Methods,SUM(AmountBase) Total,
               SUM(CASE WHEN Method<>N'CREDIT' THEN AmountBase ELSE 0 END) InitiallyPaid
        FROM dbo.PosInvoicePayments GROUP BY InvoiceId
    )
    SELECT COUNT_BIG(*) FROM dbo.SalesInvoices I
    LEFT JOIN P ON P.InvoiceId=I.InvoiceId
    LEFT JOIN dbo.PosShiftInvoices S ON S.InvoiceId=I.InvoiceId
    WHERE (I.PaymentType=N'MIXED' AND (P.InvoiceId IS NULL OR P.Methods<2
        OR I.InitialPaidBase IS NULL OR I.InitialPaidBase<>P.InitiallyPaid
        OR I.NetTotalBase<>P.Total OR S.InvoiceId IS NULL
        OR S.CashReceived IS NULL OR S.CashChange IS NULL
        OR S.CashReceived-S.CashChange<>COALESCE((SELECT SUM(AmountBase) FROM dbo.PosInvoicePayments X
                                               WHERE X.InvoiceId=I.InvoiceId AND X.Method=N'CASH'),0)))
      OR (I.PaymentType<>N'MIXED' AND P.InvoiceId IS NOT NULL)
"""
CHECKS["mixed_payment_journal_lines"] = """
    SELECT COUNT_BIG(*) FROM dbo.PosInvoicePayments P JOIN dbo.SalesInvoices I ON I.InvoiceId=P.InvoiceId
    WHERE NOT EXISTS(SELECT 1 FROM dbo.JournalLines L WHERE L.JournalId=I.JournalId
      AND L.AccountId=P.AccountId AND L.CurrencyId=I.CurrencyId AND L.ExchangeRate=1
      AND L.DebitBase=P.AmountBase AND L.DebitForeign=P.AmountBase
      AND L.CreditBase=0 AND L.CreditForeign=0)
"""
CHECKS["mixed_payment_settlement_balance"] = """
    WITH Movements AS (
      SELECT InvoiceId,CAST(PaidAmountBase-InitialPaidBase AS DECIMAL(20,4)) Amount
      FROM dbo.SalesInvoices WHERE PaymentType=N'MIXED' AND Status=N'POSTED'
      UNION ALL
      SELECT A.InvoiceId,-CAST(A.AllocatedBaseAtInvoice AS DECIMAL(20,4))
      FROM dbo.InvoiceSettlementAllocations A JOIN dbo.SalesInvoices I ON I.InvoiceId=A.InvoiceId
      WHERE A.InvoiceType=N'SALES' AND A.IsReversed=0 AND I.PaymentType=N'MIXED' AND I.Status=N'POSTED'
    )
    SELECT COUNT_BIG(*) FROM (SELECT InvoiceId FROM Movements GROUP BY InvoiceId HAVING SUM(Amount)<>0) R
"""
CHECKS["mixed_payment_shift_scope"] = """
    SELECT COUNT_BIG(*) FROM dbo.PosShiftInvoices L
    JOIN dbo.PosShifts S ON S.ShiftId=L.ShiftId
    JOIN dbo.SalesInvoices I ON I.InvoiceId=L.InvoiceId
    WHERE I.BranchId<>S.BranchId OR I.StoreId<>S.StoreId OR I.CurrencyId<>S.CurrencyId OR I.CreatedBy<>S.OwnerId
      OR (I.PaymentType=N'CASH' AND (I.CashBoxId IS NULL OR I.CashBoxId<>S.CashBoxId))
      OR EXISTS(SELECT 1 FROM dbo.PosInvoicePayments P WHERE P.InvoiceId=I.InvoiceId AND P.Method=N'CASH'
                AND (P.TargetId<>S.CashBoxId OR P.AccountId<>S.AccountId))
"""
CHECKS["mixed_payment_negative_remaining_credit"] = """
    SELECT COUNT_BIG(*) FROM dbo.SalesInvoices I
    WHERE I.PaymentType=N'MIXED' AND I.Status=N'POSTED'
      AND I.NetTotalBase-I.PaidAmountBase<COALESCE((
        SELECT SUM(R.NetTotalBase) FROM dbo.SalesReturns R
        WHERE R.OriginalInvoiceId=I.InvoiceId AND R.Status=N'POSTED' AND R.RefundType=N'CREDIT_NOTE'),0)
"""
CHECKS["mixed_refund_original_tender_cap"] = """
    WITH Refunds AS (
      SELECT R.OriginalInvoiceId InvoiceId,
        CASE R.RefundType WHEN N'CREDIT_NOTE' THEN N'CREDIT' ELSE R.RefundType END Method,
        CASE R.RefundType WHEN N'CREDIT_NOTE' THEN R.CustomerId WHEN N'CASH' THEN R.CashBoxId ELSE R.BankAccountId END TargetId,
        SUM(R.NetTotalBase) Total
      FROM dbo.SalesReturns R JOIN dbo.SalesInvoices I ON I.InvoiceId=R.OriginalInvoiceId
      WHERE I.PaymentType=N'MIXED' AND R.Status=N'POSTED'
      GROUP BY R.OriginalInvoiceId,R.RefundType,
        CASE R.RefundType WHEN N'CREDIT_NOTE' THEN R.CustomerId WHEN N'CASH' THEN R.CashBoxId ELSE R.BankAccountId END
    )
    SELECT COUNT_BIG(*) FROM Refunds R LEFT JOIN dbo.PosInvoicePayments P
      ON P.InvoiceId=R.InvoiceId AND P.Method=R.Method AND P.TargetId=R.TargetId
    WHERE P.InvoiceId IS NULL OR R.Total>P.AmountBase
"""
REVIEW["mixed_credit_current_account_unconfirmed"] = """
    SELECT COUNT_BIG(*) FROM dbo.PosInvoicePayments P JOIN dbo.SalesInvoices I ON I.InvoiceId=P.InvoiceId
    JOIN dbo.Customers C ON C.CustomerId=I.CustomerId
    WHERE P.Method=N'CREDIT' AND I.Status=N'POSTED' AND (P.TargetId<>I.CustomerId OR P.AccountId<>C.AccountId)
"""

# Independent checks of persisted cashier evidence; never recompute a closed
# shift from today's live GL or mutate historical records.
CHECKS["pos_closed_shift_arithmetic"] = """
    SELECT COUNT_BIG(*) FROM dbo.PosShifts S WHERE S.Status=N'CLOSED'
      AND (S.ExpectedCash IS NULL OR S.ClosingGL IS NULL OR S.CountedCash IS NULL
        OR S.Difference IS NULL OR S.ClosedBy IS NULL OR S.ClosedBy<>S.OwnerId
        OR S.ExpectedCash<>S.OpeningCount+S.ClosingGL-S.OpeningGL
        OR S.Difference<>S.CountedCash-S.ExpectedCash)
"""
CHECKS["pos_draft_shift_scope"] = """
    SELECT COUNT_BIG(*) FROM dbo.PosDrafts D JOIN dbo.PosShifts S ON S.ShiftId=D.ShiftId
    WHERE D.OwnerId<>S.OwnerId OR D.BranchId<>S.BranchId OR D.StoreId<>S.StoreId
      OR (S.Status=N'CLOSED' AND D.Status IN(N'SUSPENDED',N'CLAIMED'))
"""
CHECKS["pos_posted_draft_invoice_link"] = """
    SELECT COUNT_BIG(*) FROM dbo.PosDrafts D
    LEFT JOIN dbo.SalesInvoices I ON I.InvoiceId=D.InvoiceId
    LEFT JOIN dbo.PosShiftInvoices L ON L.InvoiceId=D.InvoiceId
    WHERE D.Status=N'POSTED' AND (I.InvoiceId IS NULL
      OR I.CreatedBy<>D.OwnerId OR I.BranchId<>D.BranchId OR I.StoreId<>D.StoreId
      OR (D.ShiftId IS NOT NULL AND (L.ShiftId IS NULL OR L.ShiftId<>D.ShiftId))
      OR EXISTS(SELECT 1 FROM dbo.PosDrafts X WHERE X.InvoiceId=D.InvoiceId AND X.DraftId<>D.DraftId))
"""

CHECKS["live_lot_stock_balance"] = """
 SELECT COUNT_BIG(*) FROM dbo.InventoryLotScopes S
 LEFT JOIN dbo.StockBalances B ON B.StoreId=S.StoreId AND B.ItemId=S.ItemId
 LEFT JOIN (SELECT StoreId,ItemId,SUM(Quantity) Qty FROM dbo.InventoryLotBalances GROUP BY StoreId,ItemId) L
 ON L.StoreId=S.StoreId AND L.ItemId=S.ItemId
 WHERE B.Quantity IS NULL OR B.Quantity<>COALESCE(L.Qty,0)
"""
CHECKS["live_lot_cancellation_link"] = """
 SELECT COUNT_BIG(*) FROM (SELECT DISTINCT TransId FROM dbo.InventoryLotMovements) M
 JOIN dbo.Transactions T ON T.TransId=M.TransId
 LEFT JOIN dbo.InventoryLotCancellations C ON C.TransId=M.TransId
 WHERE (T.IsCancelled=1 AND C.TransId IS NULL) OR (T.IsCancelled=0 AND C.TransId IS NOT NULL)
"""
CHECKS["live_lot_opening_and_movement_balance"] = """
 WITH Events AS (
 SELECT S.StoreId,S.ItemId,L.LotId,C.Quantity Qty
 FROM dbo.InventoryLotScopes S JOIN dbo.InventoryLotCountLines C ON C.CountId=S.CountId
 JOIN dbo.InventoryLiveLots L ON L.ItemId=S.ItemId AND (L.BatchCode=C.BatchCode OR (L.BatchCode IS NULL AND C.BatchCode IS NULL))
 UNION ALL
 SELECT M.StoreId,M.ItemId,M.LotId,M.DeltaQty FROM dbo.InventoryLotMovements M
 LEFT JOIN dbo.InventoryLotCancellations C ON C.TransId=M.TransId WHERE C.TransId IS NULL
 UNION ALL
 SELECT R.StoreId,R.ItemId,R.LotId,R.DeltaQty FROM dbo.InventoryLotReclassifications R
 ), Totals AS (SELECT StoreId,ItemId,LotId,SUM(Qty) Qty FROM Events GROUP BY StoreId,ItemId,LotId)
 SELECT COUNT_BIG(*) FROM Totals E FULL JOIN dbo.InventoryLotBalances B ON B.StoreId=E.StoreId AND B.ItemId=E.ItemId AND B.LotId=E.LotId
 WHERE COALESCE(E.Qty,0)<>COALESCE(B.Quantity,0)
"""
CHECKS["live_lot_reclassification_zero_sum"] = """
 SELECT COUNT_BIG(*) FROM (
 SELECT InventoryId,StoreId,ItemId FROM dbo.InventoryLotReclassifications
 GROUP BY InventoryId,StoreId,ItemId HAVING SUM(DeltaQty)<>0
 ) X
"""
CHECKS["live_lot_reclassification_closed_scope"] = """
 SELECT COUNT_BIG(*) FROM dbo.InventoryLotReclassifications R
 JOIN dbo.AnnualInventorySessions H ON H.InventoryId=R.InventoryId
 LEFT JOIN dbo.AnnualInventoryLines L ON L.InventoryId=R.InventoryId AND L.ItemId=R.ItemId
 WHERE H.Status<>N'CLOSED' OR H.StoreId<>R.StoreId OR L.ItemId IS NULL
"""
CHECKS["live_lot_movement_quantity"] = """
 WITH Actual AS (SELECT TransId,StoreId,ItemId,SUM(DeltaQty) Qty FROM dbo.InventoryLotMovements GROUP BY TransId,StoreId,ItemId)
 SELECT COUNT_BIG(*) FROM Actual A JOIN dbo.Transactions T ON T.TransId=A.TransId
 LEFT JOIN (SELECT TransId,ItemId,SUM(BaseQuantity) Qty FROM dbo.TransactionLines GROUP BY TransId,ItemId) L
 ON L.TransId=A.TransId AND L.ItemId=A.ItemId
 WHERE L.Qty IS NULL OR A.Qty<>CASE WHEN A.StoreId=T.FromStoreId AND T.TransType IN(N'OUT',N'TRANSFER') THEN -L.Qty
 WHEN A.StoreId=T.ToStoreId AND T.TransType IN(N'IN',N'TRANSFER') THEN L.Qty ELSE 0 END
"""

for kind in ("Sales","Purchase"):
    CHECKS["live_lot_"+kind.lower()+"_return_cap"] = f"""
    WITH R AS (
      SELECT H.OriginalInvoiceId,M.StoreId,M.ItemId,M.LotId,SUM(ABS(M.DeltaQty)) Qty
      FROM dbo.{kind}Returns H JOIN dbo.InventoryLotMovements M ON M.TransId=H.StockTransId
      WHERE H.Status=N'POSTED'
      GROUP BY H.OriginalInvoiceId,M.StoreId,M.ItemId,M.LotId)
    SELECT COUNT_BIG(*) FROM R JOIN dbo.{kind}Invoices I ON I.InvoiceId=R.OriginalInvoiceId
    LEFT JOIN dbo.InventoryLotMovements O ON O.TransId=I.StockTransId AND O.StoreId=R.StoreId
      AND O.ItemId=R.ItemId AND O.LotId=R.LotId
    WHERE O.TransId IS NULL OR R.Qty>ABS(O.DeltaQty)
    """
    CHECKS["live_lot_"+kind.lower()+"_return_reversal"] = f"""
    WITH Events AS (
      SELECT H.ReturnId,M.StoreId,M.ItemId,M.LotId,M.DeltaQty
      FROM dbo.{kind}Returns H JOIN dbo.InventoryLotMovements M ON M.TransId=H.StockTransId
      WHERE H.Status=N'REVERSED'
      UNION ALL
      SELECT H.ReturnId,M.StoreId,M.ItemId,M.LotId,M.DeltaQty
      FROM dbo.{kind}Returns H JOIN dbo.InventoryLotMovements M ON M.TransId=H.ReversalStockTransId
      WHERE H.Status=N'REVERSED')
    SELECT COUNT_BIG(*) FROM (SELECT ReturnId,StoreId,ItemId,LotId FROM Events
     GROUP BY ReturnId,StoreId,ItemId,LotId HAVING SUM(DeltaQty)<>0) X
    """

CHECKS["valuation_item_allocation"] = """
 SELECT COUNT_BIG(*) FROM dbo.InventoryValuationItems I
 LEFT JOIN (SELECT SnapshotId,ItemId,SUM(Quantity) Qty,SUM(AllocatedValue) Val
   FROM dbo.InventoryValuationStores GROUP BY SnapshotId,ItemId) S
 ON S.SnapshotId=I.SnapshotId AND S.ItemId=I.ItemId
 WHERE S.Qty IS NULL OR S.Qty<>I.CompanyQuantity OR S.Val<>I.CompanyValue
"""
CHECKS["valuation_snapshot_control"] = """
 SELECT COUNT_BIG(*) FROM dbo.InventoryValuationSnapshots H
 LEFT JOIN (SELECT SnapshotId,SUM(AllocatedValue) Val,COUNT_BIG(*) N FROM dbo.InventoryValuationStores GROUP BY SnapshotId) S
 ON S.SnapshotId=H.SnapshotId WHERE S.N IS NULL OR S.N<>H.StockRows OR S.Val<>H.TotalValue OR H.TotalValue<>H.LedgerValue
"""

def audit_cursor(cur):
    """Counts only; no row-level personal data persisted in audit job results.

    A difference is a review finding, never an instruction to correct data.
    Stock reconstruction assumes complete movements and no unrecorded opening
    balance. Imported history requires independent opening-balance evidence.
    """
    result = {}
    for severity, queries in (("DIFFERENCE", CHECKS), ("REVIEW_REQUIRED", REVIEW)):
        for name, sql in queries.items():
            row = cur.execute(sql).fetchone()
            if row is None or row[0] is None:
                raise RuntimeError("Missing reconciliation result: "+name)
            count = int(row[0])
            result[name] = {"count": count, "status": severity if count else "PASS"}
    status = "DIFFERENCES" if any(r["status"]=="DIFFERENCE" for r in result.values()) else (
        "REVIEW_REQUIRED" if any(r["status"]=="REVIEW_REQUIRED" for r in result.values()) else "CHECKS_PASSED")
    return {"status": status, "checks": result, "scope": "ledger, stock, documents, returns, voucher allocations, asset register and current control-account residuals, history coverage",
            "limitations": ["complete opening/movement history required", "not complete party-to-GL, asset-to-GL, bank or external statement certification"]}
