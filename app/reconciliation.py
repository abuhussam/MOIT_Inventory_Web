"""Independent exact, read-only reconciliation. No corrections or guessed history."""
from decimal import Decimal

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

REVIEW = {
    "purchase_return_cost_snapshot_missing": """
      SELECT COUNT_BIG(*) FROM dbo.PurchaseReturnLines L JOIN dbo.PurchaseReturns R ON R.ReturnId=L.ReturnId
      WHERE R.Status=N'POSTED' AND L.LineInventoryCostBase IS NULL""",
    "purchase_vat_snapshot_missing": "SELECT COUNT_BIG(*) FROM dbo.PurchaseInvoiceLines WHERE VatSnapshotRecorded=0 OR VatSnapshotRecorded IS NULL",
    "sales_vat_snapshot_missing": "SELECT COUNT_BIG(*) FROM dbo.SalesInvoiceLines WHERE VatSnapshotRecorded=0 OR VatSnapshotRecorded IS NULL",
}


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
    return {"status": status, "checks": result, "scope": "ledger header/lines, stock, document links, return quantities and snapshot coverage",
            "limitations": ["complete opening/movement history required", "not full AR/AP, fixed asset, bank, or external statement certification"]}
