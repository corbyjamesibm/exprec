"""QIF (Quicken Interchange Format) export module."""

from datetime import datetime


def generate_qif(transactions, account_type="CCard"):
    """
    Generate QIF formatted string from transactions.

    Args:
        transactions: List of transaction dicts with date, amount, description, category
        account_type: QIF account type (default: CCard for credit card)

    Returns:
        str: QIF formatted content
    """
    lines = [f"!Type:{account_type}"]

    for txn in transactions:
        # Date (D)
        date = txn.get("date", "")
        if isinstance(date, str):
            # Convert YYYY-MM-DD to MM/DD/YY
            try:
                dt = datetime.strptime(date, "%Y-%m-%d")
                date_str = dt.strftime("%m/%d/%y")
            except ValueError:
                # Try MM/DD/YY format
                try:
                    dt = datetime.strptime(date, "%m/%d/%y")
                    date_str = date
                except ValueError:
                    date_str = date
        else:
            date_str = date.strftime("%m/%d/%y")

        lines.append(f"D{date_str}")

        # Amount (T) - negative for credit card charges
        amount = txn.get("amount", 0)
        if isinstance(amount, str):
            amount = float(amount.replace(",", "").replace("$", ""))
        lines.append(f"T-{amount:.2f}")

        # Payee (P)
        description = txn.get("description", "")
        lines.append(f"P{description}")

        # Category (L)
        category = txn.get("category", "")
        if category:
            lines.append(f"L{category}")

        # Memo (M) - optional notes
        notes = txn.get("notes", "")
        if notes:
            lines.append(f"M{notes}")

        # Location as address (A) - optional
        location = txn.get("location", "")
        if location:
            lines.append(f"A{location}")

        # End of transaction (^)
        lines.append("^")

    return "\n".join(lines)


def export_to_file(transactions, filepath, account_type="CCard"):
    """
    Export transactions to a QIF file.

    Args:
        transactions: List of transaction dicts
        filepath: Output file path
        account_type: QIF account type

    Returns:
        str: Path to exported file
    """
    qif_content = generate_qif(transactions, account_type)

    with open(filepath, "w") as f:
        f.write(qif_content)

    return filepath


def get_export_summary(transactions):
    """
    Get a summary of transactions to be exported.

    Args:
        transactions: List of transaction dicts

    Returns:
        dict: Summary statistics
    """
    total_count = len(transactions)
    total_amount = sum(
        float(str(t.get("amount", 0)).replace(",", "").replace("$", ""))
        for t in transactions
    )

    # Category breakdown
    by_category = {}
    for txn in transactions:
        cat = txn.get("category", "Uncategorized") or "Uncategorized"
        if cat not in by_category:
            by_category[cat] = {"count": 0, "amount": 0}
        by_category[cat]["count"] += 1
        amount = float(str(txn.get("amount", 0)).replace(",", "").replace("$", ""))
        by_category[cat]["amount"] += amount

    return {
        "total_count": total_count,
        "total_amount": total_amount,
        "by_category": by_category
    }
