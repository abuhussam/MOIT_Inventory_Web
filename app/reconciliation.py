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

CHECKS["voucher_journal_link"] = """
    SELECT COUNT_BIG(*) FROM dbo.TreasuryVouchers V
    LEFT JOIN dbo.JournalHeaders J ON V.JournalId=J.JournalId
    LEFT JOIN dbo.JournalHeaders R ON V.ReversalJournalId=R.JournalId
    WHERE J.JournalId IS NULL OR (V.Status=N'POSTED' AND J.Status<>N'POSTED')
       OR (V.Status=N'CANCELLED' AND (R.JournalId IS NULL OR R.Status<>N'POSTED'))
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
for prefix,kind in (("Sales","SALES"),("Purchase","PURCHASE")):
    CHECKS[prefix.lower()+"_allocation_invoice_link"] = f"""
      SELECT COUNT_BIG(*) FROM dbo.InvoiceSettlementAllocations A
      LEFT JOIN dbo.{prefix}Invoices I ON I.InvoiceId=A.InvoiceId
      WHERE A.InvoiceType=N'{kind}' AND (I.InvoiceId IS NULL OR A.CurrencyId<>I.CurrencyId)
    """

REVIEW = {
    "purchase_return_cost_snapshot_missing": """
      SELECT COUNT_BIG(*) FROM dbo.PurchaseReturnLines L JOIN dbo.PurchaseReturns R ON R.ReturnId=L.ReturnId
      WHERE R.Status=N'POSTED' AND L.LineInventoryCostBase IS NULL""",
    "purchase_vat_snapshot_missing": "SELECT COUNT_BIG(*) FROM dbo.PurchaseInvoiceLines WHERE VatSnapshotRecorded=0 OR VatSnapshotRecorded IS NULL",
    "sales_vat_snapshot_missing": "SELECT COUNT_BIG(*) FROM dbo.SalesInvoiceLines WHERE VatSnapshotRecorded=0 OR VatSnapshotRecorded IS NULL",
}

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
    return {"status": status, "checks": result, "scope": "ledger, stock, documents, returns, voucher allocations, asset book values and history coverage",
            "limitations": ["complete opening/movement history required", "not complete party-to-GL, asset-to-GL, bank or external statement certification"]}
