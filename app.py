"""Flask application for expense reconciliation."""

import os
import csv
import io
from datetime import datetime
from pathlib import Path

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, jsonify, send_file, make_response
)
from weasyprint import HTML, CSS

import database
from categorizer import categorize_transaction, categorize_transactions
from qif_export import generate_qif, get_export_summary
from pdf_parser import parse_amex_pdf, parse_expense_report_pdf, normalize_date

app = Flask(__name__)
app.secret_key = "exprec-secret-key-change-in-production"

# Ensure upload directories exist
UPLOAD_FOLDER = Path(__file__).parent / "uploads"
STATEMENTS_FOLDER = UPLOAD_FOLDER / "statements"
EXPENSE_REPORTS_FOLDER = UPLOAD_FOLDER / "expense_reports"

for folder in [UPLOAD_FOLDER, STATEMENTS_FOLDER, EXPENSE_REPORTS_FOLDER]:
    folder.mkdir(parents=True, exist_ok=True)

app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)


@app.route("/")
def index():
    """Dashboard and transaction list."""
    # Get filter parameters
    filters = {}
    if request.args.get("category"):
        filters["category"] = request.args.get("category")
    if request.args.get("is_personal"):
        # Pass the string value directly (business, personal, unmarked)
        filters["is_personal"] = request.args.get("is_personal")
    if request.args.get("start_date"):
        filters["start_date"] = request.args.get("start_date")
    if request.args.get("end_date"):
        filters["end_date"] = request.args.get("end_date")
    if request.args.get("search"):
        filters["search"] = request.args.get("search")

    transactions = database.get_all_transactions(filters if filters else None)
    categories = database.get_unique_categories_from_transactions()
    stats = database.get_stats()

    return render_template(
        "index.html",
        transactions=transactions,
        categories=categories,
        stats=stats,
        filters=request.args
    )


@app.route("/transaction/<int:transaction_id>")
def view_transaction(transaction_id):
    """View/edit a single transaction."""
    transaction = database.get_transaction(transaction_id)
    if not transaction:
        flash("Transaction not found", "error")
        return redirect(url_for("index"))

    categories = database.get_all_categories()
    expense_reports = database.get_all_expense_reports()
    return render_template(
        "transaction.html",
        transaction=transaction,
        categories=categories,
        expense_reports=expense_reports
    )


@app.route("/transaction/<int:transaction_id>/update", methods=["POST"])
def update_transaction(transaction_id):
    """Update a transaction."""
    data = {
        "category": request.form.get("category", ""),
        "is_personal": request.form.get("is_personal") == "1",
        "is_reconciled": request.form.get("is_reconciled") == "1",
        "is_per_diem": request.form.get("is_per_diem") == "1",
        "notes": request.form.get("notes", "")
    }

    # Handle per diem report link
    per_diem_report_id = request.form.get("per_diem_report_id")
    if per_diem_report_id:
        data["per_diem_report_id"] = int(per_diem_report_id)
    else:
        data["per_diem_report_id"] = None

    database.update_transaction(transaction_id, data)
    flash("Transaction updated", "success")
    return redirect(url_for("view_transaction", transaction_id=transaction_id))


@app.route("/transactions/bulk-update", methods=["POST"])
def bulk_update_transactions():
    """Bulk update selected transactions."""
    transaction_ids = request.form.getlist("transaction_ids")
    action = request.form.get("action")

    if not transaction_ids:
        flash("No transactions selected", "error")
        return redirect(url_for("index"))

    transaction_ids = [int(tid) for tid in transaction_ids]

    if action == "mark_personal":
        database.bulk_update_transactions(transaction_ids, {"is_personal": True})
        flash(f"Marked {len(transaction_ids)} transactions as personal", "success")
    elif action == "mark_business":
        database.bulk_update_transactions(transaction_ids, {"is_personal": False})
        flash(f"Marked {len(transaction_ids)} transactions as business", "success")
    elif action == "set_category":
        category = request.form.get("bulk_category", "")
        database.bulk_update_transactions(transaction_ids, {"category": category})
        flash(f"Set category for {len(transaction_ids)} transactions", "success")
    elif action == "mark_reconciled":
        database.bulk_update_transactions(transaction_ids, {"is_reconciled": True})
        flash(f"Marked {len(transaction_ids)} transactions as reconciled", "success")

    return redirect(url_for("index"))


@app.route("/import", methods=["GET", "POST"])
def import_page():
    """Import transactions from CSV."""
    if request.method == "POST":
        if "csv_file" in request.files:
            file = request.files["csv_file"]
            if file.filename and file.filename.endswith(".csv"):
                return import_csv(file)

        flash("Please select a CSV file", "error")

    expense_reports = database.get_all_expense_reports()
    return render_template("import.html", expense_reports=expense_reports)


def import_csv(file):
    """Import transactions from a CSV file."""
    import io
    content = file.read().decode("utf-8")
    reader = csv.DictReader(io.StringIO(content))

    imported = 0
    skipped = 0

    for row in reader:
        # Parse the CSV row
        date_str = row.get("Date", "")
        description = row.get("Description", "")
        location = row.get("Location", "")
        amount_str = row.get("Amount", "0")
        category = row.get("Category", "")
        is_personal = row.get("Personal", "").strip().lower() in ["1", "true", "yes", "x"]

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
            category, is_personal = categorize_transaction(description, location)

        # Add transaction
        database.add_transaction({
            "date": date,
            "description": description,
            "location": location,
            "amount": amount,
            "category": category,
            "is_personal": is_personal,
            "statement_file": file.filename
        })
        imported += 1

    flash(f"Imported {imported} transactions ({skipped} duplicates skipped)", "success")
    return redirect(url_for("index"))


@app.route("/import/expense-items", methods=["POST"])
def import_expense_items():
    """Import expense report items from CSV."""
    if "expense_csv" not in request.files:
        flash("Please select a CSV file", "error")
        return redirect(url_for("import_page"))

    file = request.files["expense_csv"]
    if not file.filename or not file.filename.endswith(".csv"):
        flash("Please select a CSV file", "error")
        return redirect(url_for("import_page"))

    report_id = request.form.get("report_id")

    # Create new report if requested
    if report_id == "new":
        report_name = request.form.get("new_report_name", "Imported Report")
        report_id = database.add_expense_report({
            "name": report_name,
            "filename": file.filename,
            "date_range": "",
            "total_amount": 0,
            "status": "pending"
        })
    else:
        report_id = int(report_id)

    # Parse CSV
    import io
    content = file.read().decode("utf-8")
    reader = csv.DictReader(io.StringIO(content))

    imported = 0
    total_amount = 0

    for row in reader:
        # Parse date
        date_str = row.get("Date", "")
        try:
            if "/" in date_str:
                dt = datetime.strptime(date_str, "%m/%d/%y")
                date = dt.strftime("%Y-%m-%d")
            else:
                date = date_str
        except ValueError:
            date = date_str

        # Get vendor/description
        vendor = row.get("Vendor", "") or row.get("Merchant", "") or ""
        description = row.get("Description", "") or row.get("Memo", "") or ""

        # Parse amount
        amount_str = row.get("Amount", "0")
        try:
            amount = abs(float(amount_str.replace(",", "").replace("$", "").replace("-", "")))
        except ValueError:
            amount = 0

        # Get category
        category = row.get("Category", "") or row.get("Type", "") or ""

        # Check reimbursable
        reimb_str = (row.get("Reimbursable", "") or row.get("Reimb", "") or "yes").strip().lower()
        is_reimbursable = reimb_str not in ["no", "n", "false", "0", "personal"]

        # Add item
        database.add_expense_report_item(report_id, {
            "date": date,
            "vendor": vendor,
            "description": description,
            "amount": amount,
            "category": category,
            "is_reimbursable": is_reimbursable
        })
        imported += 1
        if is_reimbursable:
            total_amount += amount

    # Update report total
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE expense_reports SET total_amount = total_amount + ? WHERE id = ?",
        (total_amount, report_id)
    )
    conn.commit()
    conn.close()

    flash(f"Imported {imported} expense items", "success")
    return redirect(url_for("view_expense_report", report_id=report_id))


@app.route("/import/amex-pdf", methods=["POST"])
def import_amex_pdf():
    """Import Amex transactions from PDF statement."""
    if "amex_pdf" not in request.files:
        flash("Please select a PDF file", "error")
        return redirect(url_for("import_page"))

    file = request.files["amex_pdf"]
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        flash("Please select a PDF file", "error")
        return redirect(url_for("import_page"))

    # Save the file temporarily
    filepath = STATEMENTS_FOLDER / file.filename
    file.save(filepath)

    try:
        # Parse the PDF
        result = parse_amex_pdf(filepath)
        transactions = result.get("transactions", [])

        if not transactions:
            flash("No transactions found in PDF. Try CSV import instead.", "warning")
            return redirect(url_for("import_page"))

        imported = 0
        skipped = 0

        for txn in transactions:
            # Normalize date
            date = normalize_date(txn.get("date", ""))
            description = txn.get("description", "")
            location = txn.get("location", "")
            amount = txn.get("amount", 0)

            # Check for duplicates
            if database.transaction_exists(date, amount, description):
                skipped += 1
                continue

            # Auto-categorize
            category, is_personal = categorize_transaction(description, location)

            # Add transaction
            database.add_transaction({
                "date": date,
                "description": description,
                "location": location,
                "amount": amount,
                "category": category,
                "is_personal": is_personal,
                "statement_file": file.filename
            })
            imported += 1

        flash(f"Imported {imported} transactions from PDF ({skipped} duplicates skipped)", "success")

    except Exception as e:
        flash(f"Error parsing PDF: {str(e)}. Try CSV import instead.", "error")

    return redirect(url_for("index"))


@app.route("/import/expense-pdf", methods=["POST"])
def import_expense_pdf():
    """Import expense report from PDF."""
    if "expense_pdf" not in request.files:
        flash("Please select a PDF file", "error")
        return redirect(url_for("import_page"))

    file = request.files["expense_pdf"]
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        flash("Please select a PDF file", "error")
        return redirect(url_for("import_page"))

    # Save the file temporarily
    filepath = EXPENSE_REPORTS_FOLDER / file.filename
    file.save(filepath)

    report_action = request.form.get("report_action", "new")

    try:
        # Parse the PDF
        result = parse_expense_report_pdf(filepath)
        items = result.get("items", [])
        total_amount = result.get("total_amount", 0)

        if not items and total_amount == 0:
            flash("No expense items found in PDF. Try CSV import or manual entry.", "warning")
            return redirect(url_for("import_page"))

        # Get report name from PDF title (expense detail page title)
        report_name = result.get("report_name") or file.filename.replace(".pdf", "")

        # Calculate total from items if not already found
        if total_amount == 0:
            total_amount = sum(item.get("amount", 0) for item in items if item.get("is_reimbursable", True))

        # Get date range from items if not in PDF
        date_range = result.get("date_range", "")
        if not date_range and items:
            dates = [item.get("date", "") for item in items if item.get("date")]
            if dates:
                # Normalize and sort dates
                normalized_dates = [normalize_date(d) for d in dates if d]
                normalized_dates = [d for d in normalized_dates if d]  # Filter empty
                if normalized_dates:
                    normalized_dates.sort()
                    date_range = f"{normalized_dates[0]} - {normalized_dates[-1]}"

        # Create or use existing report
        if report_action == "new":
            report_id = database.add_expense_report({
                "name": report_name,
                "filename": file.filename,
                "date_range": date_range,
                "total_amount": total_amount,
                "status": "pending"
            })
        else:
            report_id = int(report_action)
            # Update total for existing report
            conn = database.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE expense_reports SET total_amount = total_amount + ? WHERE id = ?",
                (total_amount, report_id)
            )
            conn.commit()
            conn.close()

        # Create a single summary line item for matching to credit card charge
        # This consolidates all items into one entry that matches the card charge
        summary_date = ""
        if date_range:
            # Use the end date of the range as the summary date
            parts = date_range.split(" - ")
            summary_date = parts[-1].strip() if parts else ""

        # Build summary description from item count
        item_count = len(items)
        summary_desc = f"{report_name} ({item_count} items)" if item_count > 0 else report_name

        database.add_expense_report_item(report_id, {
            "date": summary_date,
            "vendor": report_name,
            "description": summary_desc,
            "amount": total_amount,
            "category": "Expense Report",
            "is_reimbursable": True
        })

        flash(f"Imported expense report '{report_name}' - Total: ${total_amount:.2f} ({item_count} items summarized)", "success")
        return redirect(url_for("view_expense_report", report_id=report_id))

    except Exception as e:
        flash(f"Error parsing PDF: {str(e)}. Try CSV import or manual entry.", "error")
        return redirect(url_for("import_page"))


@app.route("/export", methods=["GET", "POST"])
def export_page():
    """Export transactions to QIF."""
    if request.method == "POST":
        # Get filter options
        export_type = request.form.get("export_type", "all")
        start_date = request.form.get("start_date", "")
        end_date = request.form.get("end_date", "")

        # Build filters
        filters = {}
        if export_type == "business":
            filters["is_personal"] = False
        elif export_type == "personal":
            filters["is_personal"] = True

        if start_date:
            filters["start_date"] = start_date
        if end_date:
            filters["end_date"] = end_date

        # Get transactions
        transactions = database.get_all_transactions(filters if filters else None)

        if not transactions:
            flash("No transactions match the export criteria", "error")
            return redirect(url_for("export_page"))

        # Generate QIF content
        qif_content = generate_qif(transactions)

        # Create response with QIF file
        filename = f"expenses_{datetime.now().strftime('%Y%m%d_%H%M%S')}.qif"
        filepath = UPLOAD_FOLDER / filename

        with open(filepath, "w") as f:
            f.write(qif_content)

        return send_file(
            filepath,
            as_attachment=True,
            download_name=filename,
            mimetype="application/qif"
        )

    # GET request - show export form with summary
    stats = database.get_stats()

    # Get separate counts for business vs personal
    business_txns = database.get_all_transactions({"is_personal": False})
    personal_txns = database.get_all_transactions({"is_personal": True})

    export_stats = {
        "total_count": stats["total_count"],
        "total_amount": stats["total_amount"],
        "business_count": len(business_txns),
        "business_amount": sum(t["amount"] for t in business_txns),
        "personal_count": len(personal_txns),
        "personal_amount": sum(t["amount"] for t in personal_txns),
        "min_date": stats["min_date"],
        "max_date": stats["max_date"]
    }

    return render_template("export.html", stats=export_stats)


@app.route("/api/categories")
def api_categories():
    """API endpoint to get all categories."""
    categories = database.get_all_categories()
    return jsonify(categories)


@app.route("/api/suggest-category")
def api_suggest_category():
    """API endpoint to suggest a category for a description."""
    description = request.args.get("description", "")
    location = request.args.get("location", "")
    category, is_personal = categorize_transaction(description, location)
    return jsonify({"category": category, "is_personal": is_personal})


@app.route("/api/stats")
def api_stats():
    """API endpoint to get statistics."""
    stats = database.get_stats()
    return jsonify(stats)


# Expense Report Routes
@app.route("/expense-reports")
def expense_reports():
    """List all expense reports."""
    reports = database.get_all_expense_reports()
    return render_template("expense_reports.html", reports=reports)


@app.route("/expense-reports/new", methods=["GET", "POST"])
def new_expense_report():
    """Create a new expense report manually."""
    if request.method == "POST":
        name = request.form.get("name", "")
        date_range = request.form.get("date_range", "")

        report_id = database.add_expense_report({
            "name": name,
            "filename": "",
            "date_range": date_range,
            "total_amount": 0,
            "status": "pending"
        })

        flash(f"Expense report created", "success")
        return redirect(url_for("view_expense_report", report_id=report_id))

    return render_template("expense_report_new.html")


@app.route("/expense-reports/<int:report_id>")
def view_expense_report(report_id):
    """View an expense report with its items."""
    report = database.get_expense_report(report_id)
    if not report:
        flash("Expense report not found", "error")
        return redirect(url_for("expense_reports"))

    return render_template("expense_report_view.html", report=report)


@app.route("/expense-reports/<int:report_id>/add-item", methods=["POST"])
def add_expense_item(report_id):
    """Add an item to an expense report."""
    data = {
        "date": request.form.get("date", ""),
        "description": request.form.get("description", ""),
        "vendor": request.form.get("vendor", ""),
        "amount": float(request.form.get("amount", 0)),
        "category": request.form.get("category", ""),
        "is_reimbursable": request.form.get("is_reimbursable") == "1"
    }

    database.add_expense_report_item(report_id, data)

    # Update total amount
    report = database.get_expense_report(report_id)
    total = sum(item["amount"] for item in report["items"] if item.get("is_reimbursable", True))
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE expense_reports SET total_amount = ? WHERE id = ?", (total, report_id))
    conn.commit()
    conn.close()

    flash("Item added", "success")
    return redirect(url_for("view_expense_report", report_id=report_id))


@app.route("/expense-reports/<int:report_id>/delete", methods=["POST"])
def delete_expense_report(report_id):
    """Delete an expense report."""
    database.delete_expense_report(report_id)
    flash("Expense report deleted", "success")
    return redirect(url_for("expense_reports"))


@app.route("/expense-reports/<int:report_id>/auto-match", methods=["POST"])
def auto_match_report(report_id):
    """Automatically match expense report items to transactions."""
    matched = database.auto_match_expense_report(report_id)
    flash(f"Auto-matched {matched} items", "success")
    return redirect(url_for("view_expense_report", report_id=report_id))


@app.route("/expense-reports/item/<int:item_id>/match", methods=["GET", "POST"])
def match_expense_item(item_id):
    """Match an expense report item to a transaction."""
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT eri.*, er.id as report_id, er.name as report_name
        FROM expense_report_items eri
        JOIN expense_reports er ON eri.expense_report_id = er.id
        WHERE eri.id = ?
    """, (item_id,))
    item = cursor.fetchone()
    conn.close()

    if not item:
        flash("Item not found", "error")
        return redirect(url_for("expense_reports"))

    item = dict(item)

    if request.method == "POST":
        transaction_id = request.form.get("transaction_id")
        if transaction_id:
            database.match_expense_item_to_transaction(item_id, int(transaction_id))
            flash("Item matched to transaction", "success")
        return redirect(url_for("view_expense_report", report_id=item["report_id"]))

    # Find exact amount matches (ignore dates - expense reports often lag transactions)
    matches = database.find_matching_transactions(item["amount"])

    # Also find close amount matches (within $5) for manual selection
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM transactions
        WHERE is_reconciled = 0
        AND amount BETWEEN ? AND ?
        AND amount != ?
        ORDER BY ABS(amount - ?) ASC, date DESC
        LIMIT 20
    """, (item["amount"] - 5, item["amount"] + 5, item["amount"], item["amount"]))
    close_matches = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return render_template("expense_item_match.html", item=item, matches=matches, close_matches=close_matches)


@app.route("/expense-reports/item/<int:item_id>/unmatch", methods=["POST"])
def unmatch_expense_item(item_id):
    """Remove match between expense item and transaction."""
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT expense_report_id FROM expense_report_items WHERE id = ?", (item_id,))
    row = cursor.fetchone()
    conn.close()

    if row:
        database.unmatch_expense_item(item_id)
        flash("Match removed", "success")
        return redirect(url_for("view_expense_report", report_id=row["expense_report_id"]))

    return redirect(url_for("expense_reports"))


@app.route("/reports/monthly")
def monthly_report():
    """Statement period transaction report."""
    # Get statement periods
    periods = database.get_all_statement_periods()

    # Get selected period or custom date range
    period_id = request.args.get("period_id")
    start_date = request.args.get("start_date", "")
    end_date = request.args.get("end_date", "")

    # If a period is selected, use its dates
    selected_period = None
    if period_id:
        for p in periods:
            if str(p["id"]) == period_id:
                selected_period = p
                start_date = p["start_date"]
                end_date = p["end_date"]
                break

    # If no dates, show the form
    if not start_date or not end_date:
        return render_template("monthly_report.html", periods=periods, selected_period=None, report=None)

    # Get transactions for the date range
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.*,
               CASE
                   WHEN t.is_marked = 0 THEN 'Not Marked'
                   WHEN t.is_personal = 1 THEN 'Personal'
                   ELSE 'Business'
               END as type_label,
               CASE
                   WHEN t.is_marked = 1 AND t.is_personal = 0 THEN
                       CASE WHEN t.is_reconciled = 1 THEN 'Expensed' ELSE 'Not Expensed' END
                   ELSE ''
               END as expense_status
        FROM transactions t
        WHERE date >= ? AND date <= ?
        ORDER BY date, id
    """, (start_date, end_date))
    transactions = [dict(row) for row in cursor.fetchall()]

    # Calculate summaries
    cursor.execute("""
        SELECT
            COUNT(*) as total_count,
            SUM(amount) as total_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 1 THEN amount ELSE 0 END) as personal_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 1 THEN 1 ELSE 0 END) as personal_count,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 THEN amount ELSE 0 END) as business_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 THEN 1 ELSE 0 END) as business_count,
            SUM(CASE WHEN is_marked = 0 THEN amount ELSE 0 END) as unmarked_amount,
            SUM(CASE WHEN is_marked = 0 THEN 1 ELSE 0 END) as unmarked_count,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 1 THEN amount ELSE 0 END) as expensed_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 1 THEN 1 ELSE 0 END) as expensed_count,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 0 THEN amount ELSE 0 END) as not_expensed_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 0 THEN 1 ELSE 0 END) as not_expensed_count,
            SUM(CASE WHEN is_per_diem = 1 THEN amount ELSE 0 END) as per_diem_amount,
            SUM(CASE WHEN is_per_diem = 1 THEN 1 ELSE 0 END) as per_diem_count
        FROM transactions
        WHERE date >= ? AND date <= ?
    """, (start_date, end_date))
    summary = dict(cursor.fetchone())
    conn.close()

    # Format date range for display
    try:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
        date_display = f"{start_dt.strftime('%b %d, %Y')} - {end_dt.strftime('%b %d, %Y')}"
    except:
        date_display = f"{start_date} - {end_date}"

    report = {
        "start_date": start_date,
        "end_date": end_date,
        "date_display": date_display,
        "name": selected_period["name"] if selected_period else "Custom Range",
        "transactions": transactions,
        "summary": summary
    }

    return render_template("monthly_report.html", periods=periods, selected_period=selected_period,
                          start_date=start_date, end_date=end_date, report=report)


@app.route("/reports/periods/add", methods=["POST"])
def add_statement_period():
    """Add a new statement period."""
    name = request.form.get("name", "")
    start_date = request.form.get("start_date", "")
    end_date = request.form.get("end_date", "")

    if name and start_date and end_date:
        database.add_statement_period({
            "name": name,
            "start_date": start_date,
            "end_date": end_date
        })
        flash(f"Statement period '{name}' added", "success")
    else:
        flash("Please fill in all fields", "error")

    return redirect(url_for("monthly_report"))


@app.route("/reports/periods/<int:period_id>/delete", methods=["POST"])
def delete_statement_period(period_id):
    """Delete a statement period."""
    database.delete_statement_period(period_id)
    flash("Statement period deleted", "success")
    return redirect(url_for("monthly_report"))


@app.route("/reports/monthly/pdf")
def monthly_report_pdf():
    """Generate PDF of statement report."""
    # Get period or date range
    period_id = request.args.get("period_id")
    start_date = request.args.get("start_date", "")
    end_date = request.args.get("end_date", "")

    # Get selected period dates if period_id provided
    selected_period = None
    if period_id:
        periods = database.get_all_statement_periods()
        for p in periods:
            if str(p["id"]) == period_id:
                selected_period = p
                start_date = p["start_date"]
                end_date = p["end_date"]
                break

    if not start_date or not end_date:
        flash("Please select a date range first", "error")
        return redirect(url_for("monthly_report"))

    # Get transactions for the date range
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.*,
               CASE
                   WHEN t.is_marked = 0 THEN 'Not Marked'
                   WHEN t.is_personal = 1 THEN 'Personal'
                   ELSE 'Business'
               END as type_label,
               CASE
                   WHEN t.is_marked = 1 AND t.is_personal = 0 THEN
                       CASE WHEN t.is_reconciled = 1 THEN 'Expensed' ELSE 'Not Expensed' END
                   ELSE ''
               END as expense_status
        FROM transactions t
        WHERE date >= ? AND date <= ?
        ORDER BY date, id
    """, (start_date, end_date))
    transactions = [dict(row) for row in cursor.fetchall()]

    # Calculate summaries
    cursor.execute("""
        SELECT
            COUNT(*) as total_count,
            SUM(amount) as total_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 1 THEN amount ELSE 0 END) as personal_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 1 THEN 1 ELSE 0 END) as personal_count,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 THEN amount ELSE 0 END) as business_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 THEN 1 ELSE 0 END) as business_count,
            SUM(CASE WHEN is_marked = 0 THEN amount ELSE 0 END) as unmarked_amount,
            SUM(CASE WHEN is_marked = 0 THEN 1 ELSE 0 END) as unmarked_count,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 1 THEN amount ELSE 0 END) as expensed_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 1 THEN 1 ELSE 0 END) as expensed_count,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 0 THEN amount ELSE 0 END) as not_expensed_amount,
            SUM(CASE WHEN is_marked = 1 AND is_personal = 0 AND is_reconciled = 0 THEN 1 ELSE 0 END) as not_expensed_count,
            SUM(CASE WHEN is_per_diem = 1 THEN amount ELSE 0 END) as per_diem_amount,
            SUM(CASE WHEN is_per_diem = 1 THEN 1 ELSE 0 END) as per_diem_count
        FROM transactions
        WHERE date >= ? AND date <= ?
    """, (start_date, end_date))
    summary = dict(cursor.fetchone())
    conn.close()

    # Format date range for display
    try:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
        date_display = f"{start_dt.strftime('%b %d, %Y')} - {end_dt.strftime('%b %d, %Y')}"
    except:
        date_display = f"{start_date} - {end_date}"

    report = {
        "start_date": start_date,
        "end_date": end_date,
        "date_display": date_display,
        "name": selected_period["name"] if selected_period else "Custom Range",
        "transactions": transactions,
        "summary": summary
    }

    # Render the PDF template
    html_content = render_template(
        "report_pdf.html",
        report=report,
        generated_date=datetime.now().strftime("%B %d, %Y at %I:%M %p")
    )

    # Generate PDF
    pdf = HTML(string=html_content).write_pdf()

    # Create filename
    safe_name = report["name"].replace(" ", "_").replace("/", "-")
    filename = f"Statement_Report_{safe_name}.pdf"

    # Return PDF as download
    response = make_response(pdf)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f"attachment; filename={filename}"
    return response


@app.route("/test-file-input")
def test_file_input():
    """Test page for file input debugging."""
    return render_template("test_file_input.html")


if __name__ == "__main__":
    # Initialize database on first run
    database.init_db()
    print("Starting Expense Reconciliation App...")
    print("Open http://127.0.0.1:5001 in your browser")
    app.run(debug=True, port=5001)
