"""SQLite database module for expense reconciliation application."""

import sqlite3
from datetime import datetime
from pathlib import Path

DATABASE_PATH = Path(__file__).parent / "exprec.db"


def get_connection():
    """Get a database connection with row factory."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize the database schema."""
    conn = get_connection()
    cursor = conn.cursor()

    # Transactions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date DATE NOT NULL,
            description TEXT NOT NULL,
            location TEXT,
            amount DECIMAL(10,2) NOT NULL,
            category TEXT,
            is_personal BOOLEAN DEFAULT 0,
            is_marked BOOLEAN DEFAULT 0,
            is_reconciled BOOLEAN DEFAULT 0,
            expense_report_id INTEGER,
            statement_file TEXT,
            notes TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (expense_report_id) REFERENCES expense_reports(id)
        )
    """)

    # Add is_marked column if it doesn't exist (for existing databases)
    try:
        cursor.execute("ALTER TABLE transactions ADD COLUMN is_marked BOOLEAN DEFAULT 0")
    except sqlite3.OperationalError:
        pass  # Column already exists

    # Categories table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            keywords TEXT
        )
    """)

    # Expense reports table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expense_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            name TEXT,
            date_range TEXT,
            total_amount DECIMAL(10,2),
            status TEXT DEFAULT 'pending',
            imported_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Expense report line items table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expense_report_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            expense_report_id INTEGER NOT NULL,
            date DATE,
            description TEXT,
            vendor TEXT,
            amount DECIMAL(10,2),
            category TEXT,
            is_reimbursable BOOLEAN DEFAULT 1,
            matched_transaction_id INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (expense_report_id) REFERENCES expense_reports(id),
            FOREIGN KEY (matched_transaction_id) REFERENCES transactions(id)
        )
    """)

    # Categorization rules table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS categorization_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pattern TEXT NOT NULL,
            category TEXT NOT NULL,
            is_personal BOOLEAN DEFAULT 0
        )
    """)

    # Statement periods table (for Amex billing cycles)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS statement_periods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            start_date DATE NOT NULL,
            end_date DATE NOT NULL,
            source_file TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()

    # Insert default categories if not exist
    default_categories = [
        ("Groceries", "H-E-B,SAFEWAY,grocery,food"),
        ("Travel:Airfare", "UNITED,DELTA,KOREAN AIR,AMERICAN AIR,airline,flight"),
        ("Travel:Lodging", "MARRIOTT,HILTON,HOTEL,RESORT,INN,lodge"),
        ("Travel:Ground Transport", "UBER TRIP,LYFT,taxi,cab"),
        ("Meals:Business", "TST*,restaurant"),
        ("Meals:Delivery", "UBER EATS,DOORDASH,GRUBHUB"),
        ("Meals:Coffee", "STARBUCKS,coffee,RUTA MAYA"),
        ("Business:Software", "GITHUB,ADOBE,CLAUDE.AI,CURSOR,SOFTWARE,NVIDIA"),
        ("Business:Web Services", "SQSP,DOMAIN,hosting"),
        ("Business:Equipment", "NETGEAR,electronics"),
        ("Auto:Service", "TESLA"),
        ("Professional:Legal", "LAW,legal,attorney"),
        ("Hotel Dining", "Resort (Dining),Hotel (Dining)"),
        ("Travel:Fees", "Travel Fee,booking fee"),
        ("Travel:Subscriptions", "UBER ONE,CLEAR"),
        ("Misc:PayPal", "PAYPAL"),
        ("Misc:Retail", "GIFT,retail,shop"),
        ("Retail - Dive", "DIVE,SWIM"),
        ("Photography", "PHOTO,camera"),
        ("Medical", "DIABETES,medical,health"),
        ("Clothing", "MURPHY,clothing,apparel"),
        ("Hardware", "MCCOYS,hardware"),
        ("Liquor", "SPECS,liquor"),
        ("Sporting Goods", "MARES,sporting"),
    ]

    for name, keywords in default_categories:
        cursor.execute(
            "INSERT OR IGNORE INTO categories (name, keywords) VALUES (?, ?)",
            (name, keywords)
        )

    # Insert default categorization rules (aligned with Quicken categories)
    default_rules = [
        # Groceries (Personal)
        ("H E B", "Groceries", True),
        ("H-E-B", "Groceries", True),
        ("BURNET MARKET", "Groceries", True),
        ("SAFEWAY", "Travel:Montana", True),  # Safeway in Montana context
        ("THRIFT", "Travel:Montana", True),  # Thrift in Montana context

        # Subscriptions - AI Services
        ("CLAUDE.AI", "Subscriptions:Claude", False),
        ("ANTHROPIC", "Subscriptions:Claude", False),
        ("CURSOR", "Subscriptions:Cursor", False),
        ("GITHUB", "Subscriptions:GitHub", False),
        ("TV*PROGRAMAI", "Subscriptions:AI", False),
        ("AI VENTURES", "Subscriptions:AI", False),
        ("DROPBOX", "Subscriptions:Dropbox", False),
        ("SQUARESPACE", "Subscriptions:Website Hosting", False),
        ("SQSP", "Subscriptions:Domain", False),
        ("DOMAIN", "Subscriptions:Domain", False),

        # Subscriptions - Other
        ("UBER.COM", "subscription:Uber", False),  # Uber subscription $9.99
        ("PLATINUM UBER ONE", "Subscriptions:Uber Delivery", False),

        # JX2 Expenses (Business)
        ("ADOBE", "JX2 Expenses:Software", False),

        # Dining (Personal)
        ("TST*", "Dining", True),
        ("TILLIE'S", "Dining", True),
        ("RED ASH", "Dining", True),
        ("UBER EATS", "Dining", True),
        ("CHICK-FIL-A", "Dining", True),
        ("FLORES MEXICAN", "Dining", True),
        ("THE SWITCH", "Dining", True),
        ("TORCHY", "Dining", True),
        ("HOPDODDY", "Dining", True),
        ("BARTLETT", "Dining", True),
        ("LEAGUE KITC", "Dining", True),
        ("SHORE RAW BAR", "Dining", True),
        ("AMICI", "Dining", True),
        ("VESPA ROSSA", "Dining", True),
        ("JACK ALLEN", "Dining", True),

        # Meals/Coffee (Context-dependent - may be expense reimbursement)
        ("STARBUCKS", "Dining", True),
        ("RUTA MAYA", "Dining", True),
        ("EVERYDAY", "Dining", True),

        # Camera Equipment (Personal)
        ("BLUEWATER PHOTO", "Camera Equip", True),

        # Photography Processing
        ("PHOTO PROCESS", "Camera Equip:Processing", True),

        # Entertain:Scuba (Personal)
        ("RAINRETAIL", "Entertain:Scuba", True),
        ("TOMS DIVE", "Entertain:Scuba", True),
        ("HEAD PENN", "Entertain:Scuba", True),
        ("MARES", "Entertain:Scuba", True),

        # Clothing (Personal)
        ("JOHNSTON & MURPHY", "Clothing:Shoes", True),

        # Computer Hardware
        ("NETGEAR", "Computer:Hardware", True),

        # House (Personal)
        ("MCCOYS", "House:Home Repair", True),
        ("TECHNOLOGIES", "House:Security", True),

        # Medical (Personal)
        ("TEXASDIABETES", "Medical:Co Pay - MD", True),
        ("DIABETES", "Medical:Co Pay - MD", True),

        # Liquor (Personal)
        ("SPECS", "Liquor", True),

        # Legal
        ("LAW PLLC", "Legal:Attorney", False),
        ("LEGAL", "Legal:Attorney", False),
        ("MONTANA LAW", "Legal:Attorney", False),

        # Tesla (Personal)
        ("TESLA", "tesla X:Subscription", True),

        # Travel - Airfare
        ("KOREAN AIR", "Travel:raja Ampat 2", False),
        ("DELTA AIR", "Travel:raja Ampat 2", False),
        ("UNITED", "Travel", False),
        ("AMEXGBT", "Travel", False),
        ("AMERICAN EXPRESS GBT", "Travel", False),

        # Travel - Lodging (Expense Reimbursement context)
        ("MARRIOTT", "Expense Reimbursement", False),
        ("HILTON", "Expense Reimbursement", False),
        ("GAYLORD", "Expense Reimbursement", False),
        ("ROCKIES", "Expense Reimbursement", False),
        ("WESTIN", "Expense Reimbursement", False),
        ("FONTAINEBLEAU", "Expense Reimbursement", False),
        ("SWISSBELHOTELS", "Travel:raja Ampat 2", False),

        # Travel - Montana (Personal)
        ("BUFFALO LODGE", "Travel:Montana", True),
        ("MANHATTAN JACKPOT", "Travel:Montana", True),
        ("ELWAYS", "Travel:Montana", True),

        # Travel - Ground Transport (may be expense)
        ("UBER TRIP", "Travel", False),
        ("VTS MIAMI TAXI", "Expense Reimbursement", False),

        # Travel - Memberships/Subscriptions
        ("CLEAR", "Travel", False),

        # Hotel Dining (Expense Reimbursement)
        ("BLEAU BAR", "Expense Reimbursement", False),
        ("THE KITCHEN", "Expense Reimbursement", False),
        ("TASTES ON THE FLY", "Expense Reimbursement", False),

        # IBM/Business Travel
        ("IBM", "IBM", False),

        # Misc Retail
        ("GIFTSHOP", "Expense Reimbursement", False),
        ("NEWS & GIFTS", "Expense Reimbursement", False),
        ("NEWS", "Expense Reimbursement", False),
        ("HUDSON", "Expense Reimbursement", False),

        # Expense Reimbursement - Calendly, Paypal for work
        ("CALENDLY", "Expense Reimbursement", False),
        ("RENT A HORN", "Expense Reimbursement", False),

        # Fraudulent Charge (flag for review)
        ("MAGICPATH.AI", "Fraudulent Charge", False),
        ("MAGICPATH", "Subscriptions:AI", False),  # If kept, categorize as AI sub

        # PayPal - Various (needs context)
        ("PAYPAL - OXILINE", "Subscriptions:Nvidia", False),
        ("PAYPAL", "Misc:PayPal", False),

        # Uncategorized/Other
        ("SP USDS", "Uncategorized", True),
        ("INFOGRAFOLIO", "Subscriptions", False),
    ]

    for pattern, category, is_personal in default_rules:
        cursor.execute(
            "INSERT OR IGNORE INTO categorization_rules (pattern, category, is_personal) VALUES (?, ?, ?)",
            (pattern, category, 1 if is_personal else 0)
        )

    conn.commit()
    conn.close()


# Transaction functions
def get_all_transactions(filters=None):
    """Get all transactions with optional filters."""
    conn = get_connection()
    query = "SELECT * FROM transactions"
    params = []
    conditions = []

    if filters:
        if filters.get("category"):
            conditions.append("category = ?")
            params.append(filters["category"])
        if filters.get("is_personal") is not None:
            if filters["is_personal"] == "unmarked":
                # Show transactions not yet marked by user
                conditions.append("is_marked = 0")
            elif filters["is_personal"] == "personal":
                # Show transactions explicitly marked as personal
                conditions.append("is_personal = 1 AND is_marked = 1")
            elif filters["is_personal"] == "business":
                # Show transactions explicitly marked as business
                conditions.append("is_personal = 0 AND is_marked = 1")
        if filters.get("is_reconciled") is not None:
            conditions.append("is_reconciled = ?")
            params.append(1 if filters["is_reconciled"] else 0)
        if filters.get("start_date"):
            conditions.append("date >= ?")
            params.append(filters["start_date"])
        if filters.get("end_date"):
            conditions.append("date <= ?")
            params.append(filters["end_date"])
        if filters.get("search"):
            conditions.append("(description LIKE ? OR location LIKE ? OR notes LIKE ?)")
            search_term = f"%{filters['search']}%"
            params.extend([search_term, search_term, search_term])

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY date DESC, id DESC"

    cursor = conn.cursor()
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_transaction(transaction_id):
    """Get a single transaction by ID."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM transactions WHERE id = ?", (transaction_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def add_transaction(data):
    """Add a new transaction."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO transactions (date, description, location, amount, category,
                                  is_personal, is_reconciled, statement_file, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data["date"],
        data["description"],
        data.get("location", ""),
        data["amount"],
        data.get("category", ""),
        1 if data.get("is_personal") else 0,
        1 if data.get("is_reconciled") else 0,
        data.get("statement_file", ""),
        data.get("notes", "")
    ))
    conn.commit()
    transaction_id = cursor.lastrowid
    conn.close()
    return transaction_id


def update_transaction(transaction_id, data):
    """Update a transaction."""
    conn = get_connection()
    cursor = conn.cursor()

    fields = []
    params = []

    for key in ["date", "description", "location", "amount", "category",
                "is_personal", "is_reconciled", "is_per_diem", "per_diem_report_id", "notes"]:
        if key in data:
            fields.append(f"{key} = ?")
            if key in ["is_personal", "is_reconciled", "is_per_diem"]:
                params.append(1 if data[key] else 0)
            else:
                params.append(data[key])

    # Mark as reviewed when is_personal is explicitly set
    if "is_personal" in data:
        fields.append("is_marked = ?")
        params.append(1)

    if fields:
        params.append(transaction_id)
        cursor.execute(f"UPDATE transactions SET {', '.join(fields)} WHERE id = ?", params)
        conn.commit()

    conn.close()


def bulk_update_transactions(transaction_ids, data):
    """Update multiple transactions."""
    conn = get_connection()
    cursor = conn.cursor()

    fields = []
    params = []

    for key in ["category", "is_personal", "is_reconciled"]:
        if key in data:
            fields.append(f"{key} = ?")
            if key in ["is_personal", "is_reconciled"]:
                params.append(1 if data[key] else 0)
            else:
                params.append(data[key])

    # Mark as reviewed when is_personal is explicitly set
    if "is_personal" in data:
        fields.append("is_marked = ?")
        params.append(1)

    if fields:
        placeholders = ",".join("?" * len(transaction_ids))
        params.extend(transaction_ids)
        cursor.execute(
            f"UPDATE transactions SET {', '.join(fields)} WHERE id IN ({placeholders})",
            params
        )
        conn.commit()

    conn.close()


def delete_transaction(transaction_id):
    """Delete a transaction."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
    conn.commit()
    conn.close()


def transaction_exists(date, amount, description):
    """Check if a transaction already exists (duplicate detection)."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id FROM transactions
        WHERE date = ? AND amount = ? AND description = ?
    """, (date, amount, description))
    row = cursor.fetchone()
    conn.close()
    return row is not None


# Category functions
def get_all_categories():
    """Get all categories."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM categories ORDER BY name")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_unique_categories_from_transactions():
    """Get unique categories used in transactions."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT category FROM transactions WHERE category != '' ORDER BY category")
    rows = cursor.fetchall()
    conn.close()
    return [row["category"] for row in rows]


# Categorization rules functions
def get_all_rules():
    """Get all categorization rules."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM categorization_rules ORDER BY pattern")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


# Statement period functions
def get_all_statement_periods():
    """Get all statement periods."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM statement_periods ORDER BY start_date DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def add_statement_period(data):
    """Add a new statement period."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO statement_periods (name, start_date, end_date, source_file)
        VALUES (?, ?, ?, ?)
    """, (
        data["name"],
        data["start_date"],
        data["end_date"],
        data.get("source_file", "")
    ))
    conn.commit()
    period_id = cursor.lastrowid
    conn.close()
    return period_id


def delete_statement_period(period_id):
    """Delete a statement period."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM statement_periods WHERE id = ?", (period_id,))
    conn.commit()
    conn.close()


def reload_categorization_rules():
    """Clear existing rules and reload from defaults."""
    conn = get_connection()
    cursor = conn.cursor()

    # Clear existing rules
    cursor.execute("DELETE FROM categorization_rules")

    # Reload default rules (aligned with Quicken categories)
    default_rules = [
        # Groceries (Personal)
        ("H E B", "Groceries", True),
        ("H-E-B", "Groceries", True),
        ("BURNET MARKET", "Groceries", True),
        ("SAFEWAY", "Travel:Montana", True),
        ("THRIFT", "Travel:Montana", True),

        # Subscriptions - AI Services
        ("CLAUDE.AI", "Subscriptions:Claude", False),
        ("ANTHROPIC", "Subscriptions:Claude", False),
        ("CURSOR", "Subscriptions:Cursor", False),
        ("GITHUB", "Subscriptions:GitHub", False),
        ("TV*PROGRAMAI", "Subscriptions:AI", False),
        ("AI VENTURES", "Subscriptions:AI", False),
        ("DROPBOX", "Subscriptions:Dropbox", False),
        ("SQUARESPACE", "Subscriptions:Website Hosting", False),
        ("SQSP", "Subscriptions:Domain", False),
        ("DOMAIN", "Subscriptions:Domain", False),

        # Subscriptions - Other
        ("UBER.COM", "subscription:Uber", False),
        ("PLATINUM UBER ONE", "Subscriptions:Uber Delivery", False),

        # JX2 Expenses (Business)
        ("ADOBE", "JX2 Expenses:Software", False),

        # Dining (Personal)
        ("TST*", "Dining", True),
        ("TILLIE'S", "Dining", True),
        ("RED ASH", "Dining", True),
        ("UBER EATS", "Dining", True),
        ("CHICK-FIL-A", "Dining", True),
        ("FLORES MEXICAN", "Dining", True),
        ("THE SWITCH", "Dining", True),
        ("TORCHY", "Dining", True),
        ("HOPDODDY", "Dining", True),
        ("BARTLETT", "Dining", True),
        ("LEAGUE KITC", "Dining", True),
        ("SHORE RAW BAR", "Dining", True),
        ("AMICI", "Dining", True),
        ("VESPA ROSSA", "Dining", True),
        ("JACK ALLEN", "Dining", True),

        # Meals/Coffee
        ("STARBUCKS", "Dining", True),
        ("RUTA MAYA", "Dining", True),
        ("EVERYDAY", "Dining", True),

        # Camera Equipment (Personal)
        ("BLUEWATER PHOTO", "Camera Equip", True),
        ("PHOTO PROCESS", "Camera Equip:Processing", True),

        # Entertain:Scuba (Personal)
        ("RAINRETAIL", "Entertain:Scuba", True),
        ("TOMS DIVE", "Entertain:Scuba", True),
        ("HEAD PENN", "Entertain:Scuba", True),
        ("MARES", "Entertain:Scuba", True),

        # Clothing (Personal)
        ("JOHNSTON & MURPHY", "Clothing:Shoes", True),

        # Computer Hardware
        ("NETGEAR", "Computer:Hardware", True),

        # House (Personal)
        ("MCCOYS", "House:Home Repair", True),
        ("TECHNOLOGIES", "House:Security", True),

        # Medical (Personal)
        ("TEXASDIABETES", "Medical:Co Pay - MD", True),
        ("DIABETES", "Medical:Co Pay - MD", True),

        # Liquor (Personal)
        ("SPECS", "Liquor", True),

        # Legal
        ("LAW PLLC", "Legal:Attorney", False),
        ("LEGAL", "Legal:Attorney", False),
        ("MONTANA LAW", "Legal:Attorney", False),

        # Tesla (Personal)
        ("TESLA", "tesla X:Subscription", True),

        # Travel - Airfare
        ("KOREAN AIR", "Travel:raja Ampat 2", False),
        ("DELTA AIR", "Travel:raja Ampat 2", False),
        ("UNITED", "Travel", False),
        ("AMEXGBT", "Travel", False),
        ("AMERICAN EXPRESS GBT", "Travel", False),

        # Travel - Lodging (Expense Reimbursement)
        ("MARRIOTT", "Expense Reimbursement", False),
        ("HILTON", "Expense Reimbursement", False),
        ("GAYLORD", "Expense Reimbursement", False),
        ("ROCKIES", "Expense Reimbursement", False),
        ("WESTIN", "Expense Reimbursement", False),
        ("FONTAINEBLEAU", "Expense Reimbursement", False),
        ("SWISSBELHOTELS", "Travel:raja Ampat 2", False),

        # Travel - Montana (Personal)
        ("BUFFALO LODGE", "Travel:Montana", True),
        ("MANHATTAN JACKPOT", "Travel:Montana", True),
        ("ELWAYS", "Travel:Montana", True),

        # Travel - Ground Transport
        ("UBER TRIP", "Travel", False),
        ("VTS MIAMI TAXI", "Expense Reimbursement", False),

        # Travel - Memberships
        ("CLEAR", "Travel", False),

        # Hotel Dining (Expense Reimbursement)
        ("BLEAU BAR", "Expense Reimbursement", False),
        ("THE KITCHEN", "Expense Reimbursement", False),
        ("TASTES ON THE FLY", "Expense Reimbursement", False),

        # IBM/Business Travel
        ("IBM", "IBM", False),

        # Misc Retail
        ("GIFTSHOP", "Expense Reimbursement", False),
        ("NEWS & GIFTS", "Expense Reimbursement", False),
        ("NEWS", "Expense Reimbursement", False),
        ("HUDSON", "Expense Reimbursement", False),

        # Expense Reimbursement
        ("CALENDLY", "Expense Reimbursement", False),
        ("RENT A HORN", "Expense Reimbursement", False),

        # Fraudulent Charge
        ("MAGICPATH.AI", "Fraudulent Charge", False),
        ("MAGICPATH", "Subscriptions:AI", False),

        # PayPal - Various
        ("PAYPAL - OXILINE", "Subscriptions:Nvidia", False),
        ("PAYPAL", "Misc:PayPal", False),

        # Other
        ("SP USDS", "Uncategorized", True),
        ("INFOGRAFOLIO", "Subscriptions", False),
    ]

    for pattern, category, is_personal in default_rules:
        cursor.execute(
            "INSERT INTO categorization_rules (pattern, category, is_personal) VALUES (?, ?, ?)",
            (pattern, category, 1 if is_personal else 0)
        )

    conn.commit()
    count = len(default_rules)
    conn.close()
    return count


# Statistics functions
def get_stats():
    """Get summary statistics."""
    conn = get_connection()
    cursor = conn.cursor()

    stats = {}

    # Total transactions
    cursor.execute("SELECT COUNT(*) as count, SUM(amount) as total FROM transactions")
    row = cursor.fetchone()
    stats["total_count"] = row["count"]
    stats["total_amount"] = row["total"] or 0

    # Personal transactions (marked as personal)
    cursor.execute("SELECT COUNT(*) as count, SUM(amount) as total FROM transactions WHERE is_personal = 1 AND is_marked = 1")
    row = cursor.fetchone()
    stats["personal_count"] = row["count"]
    stats["personal_amount"] = row["total"] or 0

    # Business transactions (marked as business)
    cursor.execute("SELECT COUNT(*) as count, SUM(amount) as total FROM transactions WHERE is_personal = 0 AND is_marked = 1")
    row = cursor.fetchone()
    stats["business_count"] = row["count"]
    stats["business_amount"] = row["total"] or 0

    # Unmarked transactions
    cursor.execute("SELECT COUNT(*) as count, SUM(amount) as total FROM transactions WHERE is_marked = 0")
    row = cursor.fetchone()
    stats["unmarked_count"] = row["count"]
    stats["unmarked_amount"] = row["total"] or 0

    # Reconciled transactions
    cursor.execute("SELECT COUNT(*) as count FROM transactions WHERE is_reconciled = 1")
    stats["reconciled_count"] = cursor.fetchone()["count"]

    # Category breakdown
    cursor.execute("""
        SELECT category, COUNT(*) as count, SUM(amount) as total
        FROM transactions
        WHERE category != ''
        GROUP BY category
        ORDER BY total DESC
    """)
    stats["by_category"] = [dict(row) for row in cursor.fetchall()]

    # Date range
    cursor.execute("SELECT MIN(date) as min_date, MAX(date) as max_date FROM transactions")
    row = cursor.fetchone()
    stats["min_date"] = row["min_date"]
    stats["max_date"] = row["max_date"]

    conn.close()
    return stats


# Expense Report functions
def get_all_expense_reports():
    """Get all expense reports."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT er.*,
               COUNT(eri.id) as item_count,
               SUM(CASE WHEN eri.matched_transaction_id IS NOT NULL THEN 1 ELSE 0 END) as matched_count
        FROM expense_reports er
        LEFT JOIN expense_report_items eri ON er.id = eri.expense_report_id
        GROUP BY er.id
        ORDER BY er.imported_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_expense_report(report_id):
    """Get a single expense report with its items."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM expense_reports WHERE id = ?", (report_id,))
    report = cursor.fetchone()
    if not report:
        conn.close()
        return None

    report = dict(report)

    cursor.execute("""
        SELECT eri.*, t.description as matched_description, t.date as matched_date
        FROM expense_report_items eri
        LEFT JOIN transactions t ON eri.matched_transaction_id = t.id
        WHERE eri.expense_report_id = ?
        ORDER BY eri.date
    """, (report_id,))
    report["items"] = [dict(row) for row in cursor.fetchall()]

    conn.close()
    return report


def add_expense_report(data):
    """Add a new expense report."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO expense_reports (filename, name, date_range, total_amount, status)
        VALUES (?, ?, ?, ?, ?)
    """, (
        data.get("filename", ""),
        data.get("name", ""),
        data.get("date_range", ""),
        data.get("total_amount", 0),
        data.get("status", "pending")
    ))
    conn.commit()
    report_id = cursor.lastrowid
    conn.close()
    return report_id


def add_expense_report_item(report_id, data):
    """Add an item to an expense report."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO expense_report_items
        (expense_report_id, date, description, vendor, amount, category, is_reimbursable)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        report_id,
        data.get("date", ""),
        data.get("description", ""),
        data.get("vendor", ""),
        data.get("amount", 0),
        data.get("category", ""),
        1 if data.get("is_reimbursable", True) else 0
    ))
    conn.commit()
    item_id = cursor.lastrowid
    conn.close()
    return item_id


def delete_expense_report(report_id):
    """Delete an expense report and its items."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM expense_report_items WHERE expense_report_id = ?", (report_id,))
    cursor.execute("DELETE FROM expense_reports WHERE id = ?", (report_id,))
    conn.commit()
    conn.close()


def match_expense_item_to_transaction(item_id, transaction_id):
    """Match an expense report item to a transaction."""
    conn = get_connection()
    cursor = conn.cursor()

    # Update expense report item
    cursor.execute(
        "UPDATE expense_report_items SET matched_transaction_id = ? WHERE id = ?",
        (transaction_id, item_id)
    )

    # Mark transaction as reconciled
    cursor.execute(
        "UPDATE transactions SET is_reconciled = 1, expense_report_id = (SELECT expense_report_id FROM expense_report_items WHERE id = ?) WHERE id = ?",
        (item_id, transaction_id)
    )

    conn.commit()
    conn.close()


def unmatch_expense_item(item_id):
    """Remove match between expense item and transaction."""
    conn = get_connection()
    cursor = conn.cursor()

    # Get the transaction ID first
    cursor.execute("SELECT matched_transaction_id FROM expense_report_items WHERE id = ?", (item_id,))
    row = cursor.fetchone()
    if row and row["matched_transaction_id"]:
        transaction_id = row["matched_transaction_id"]
        # Unmark transaction as reconciled
        cursor.execute(
            "UPDATE transactions SET is_reconciled = 0, expense_report_id = NULL WHERE id = ?",
            (transaction_id,)
        )

    # Clear the match on the expense item
    cursor.execute(
        "UPDATE expense_report_items SET matched_transaction_id = NULL WHERE id = ?",
        (item_id,)
    )

    conn.commit()
    conn.close()


def find_matching_transactions(amount, date=None, tolerance_days=None, exact_amount=True):
    """Find transactions that could match an expense report item.

    Args:
        amount: Target amount to match
        date: Optional date for filtering (often ignored since expense reports lag)
        tolerance_days: If set, filter by date range (None = ignore dates)
        exact_amount: If True, match exact amount; if False, match within $1
    """
    conn = get_connection()
    cursor = conn.cursor()

    if exact_amount:
        query = """
            SELECT * FROM transactions
            WHERE amount = ? AND is_reconciled = 0
        """
        params = [amount]
    else:
        query = """
            SELECT * FROM transactions
            WHERE amount BETWEEN ? AND ? AND is_reconciled = 0
        """
        params = [amount - 1, amount + 1]

    # Only filter by date if explicitly requested
    if date and tolerance_days is not None:
        query += """ AND date BETWEEN date(?, '-' || ? || ' days')
                                  AND date(?, '+' || ? || ' days')"""
        params.extend([date, tolerance_days, date, tolerance_days])

    query += " ORDER BY date DESC"

    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def auto_match_expense_report(report_id):
    """Automatically match expense report items to transactions.

    Matches by exact amount only (ignores dates since expense reports often lag).
    Only auto-matches when there's exactly one matching transaction.
    """
    conn = get_connection()
    cursor = conn.cursor()

    # Get unmatched items
    cursor.execute("""
        SELECT * FROM expense_report_items
        WHERE expense_report_id = ? AND matched_transaction_id IS NULL
    """, (report_id,))
    items = cursor.fetchall()

    matched = 0
    for item in items:
        # Find exact amount match (ignore dates - expense reports often lag)
        matches = find_matching_transactions(item["amount"])
        if len(matches) == 1:
            # Only auto-match if there's exactly one match
            match_expense_item_to_transaction(item["id"], matches[0]["id"])
            matched += 1

    conn.close()
    return matched


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DATABASE_PATH}")
