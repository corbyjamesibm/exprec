#!/usr/bin/env python3
"""Script to import existing CSV data into the database."""

import csv
from datetime import datetime
import database
from categorizer import categorize_transaction


def import_csv_file(filepath):
    """Import transactions from a CSV file."""
    database.init_db()

    with open(filepath, 'r') as f:
        reader = csv.DictReader(f)

        imported = 0
        skipped = 0

        for row in reader:
            # Parse the CSV row
            date_str = row.get("Date", "")
            description = row.get("Description", "")
            location = row.get("Location", "")
            amount_str = row.get("Amount", "0")
            category = row.get("Category", "")
            is_personal_str = (row.get("Personal") or "").strip().lower()
            is_personal = is_personal_str in ["1", "true", "yes", "x"]

            # Parse amount
            try:
                amount = float(amount_str.replace(",", "").replace("$", ""))
            except ValueError:
                amount = 0

            # Parse date (handle MM/DD/YY format)
            try:
                if "/" in date_str:
                    dt = datetime.strptime(date_str, "%m/%d/%y")
                    date = dt.strftime("%Y-%m-%d")
                else:
                    date = date_str
            except ValueError:
                date = date_str

            # Check for duplicates
            if database.transaction_exists(date, amount, description):
                skipped += 1
                continue

            # Auto-categorize if no category provided
            if not category:
                category, auto_personal = categorize_transaction(description, location)
                if not is_personal:
                    is_personal = auto_personal

            # Add transaction
            database.add_transaction({
                "date": date,
                "description": description,
                "location": location,
                "amount": amount,
                "category": category,
                "is_personal": is_personal,
                "statement_file": "all_transactions.csv"
            })
            imported += 1

    print(f"Imported {imported} transactions ({skipped} duplicates skipped)")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        filepath = sys.argv[1]
    else:
        filepath = "all_transactions.csv"

    import_csv_file(filepath)
