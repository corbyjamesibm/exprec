"""Auto-categorization module for expense reconciliation."""

from database import get_all_rules


def categorize_transaction(description, location=""):
    """
    Categorize a transaction based on its description and location.

    Returns:
        tuple: (category, is_personal)
    """
    rules = get_all_rules()
    text = f"{description} {location}".upper()

    for rule in rules:
        pattern = rule["pattern"].upper()
        if pattern in text:
            return rule["category"], bool(rule["is_personal"])

    # Default: uncategorized, not personal
    return "", False


def categorize_transactions(transactions):
    """
    Categorize a list of transactions.

    Args:
        transactions: List of dicts with 'description' and optional 'location'

    Returns:
        List of transactions with 'category' and 'is_personal' added
    """
    for txn in transactions:
        category, is_personal = categorize_transaction(
            txn.get("description", ""),
            txn.get("location", "")
        )
        txn["category"] = category
        txn["is_personal"] = is_personal

    return transactions


def suggest_category(description, location=""):
    """
    Suggest a category for a transaction (same as categorize but named for clarity).

    Returns:
        tuple: (category, is_personal)
    """
    return categorize_transaction(description, location)
