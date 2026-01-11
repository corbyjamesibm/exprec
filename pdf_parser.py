"""PDF parsing module for Amex statements and expense reports."""

import re
from datetime import datetime
import pdfplumber


def parse_amex_pdf(filepath):
    """
    Parse an American Express PDF statement and extract transactions.

    Returns:
        dict: {
            'statement_date': str,
            'transactions': list of dicts with date, description, location, amount
        }
    """
    transactions = []
    statement_date = None

    with pdfplumber.open(filepath) as pdf:
        full_text = ""
        for page in pdf.pages:
            text = page.extract_text() or ""
            full_text += text + "\n"

        # Try to find statement date
        date_match = re.search(r'Statement\s+Closing\s+Date[:\s]+(\d{2}/\d{2}/\d{2,4})', full_text, re.IGNORECASE)
        if date_match:
            statement_date = date_match.group(1)

        # Parse transactions - look for patterns like:
        # MM/DD/YY or MM/DD Description Amount
        # Amex format typically has date, then description, then amount

        # Pattern for transaction lines
        # Date pattern: MM/DD/YY or MM/DD
        transaction_pattern = re.compile(
            r'(\d{2}/\d{2}(?:/\d{2})?)\s+'  # Date
            r'(.+?)\s+'                      # Description (non-greedy)
            r'(\d{1,3}(?:,\d{3})*\.\d{2})\s*$',  # Amount
            re.MULTILINE
        )

        # Also try table extraction
        for page in pdf.pages:
            tables = page.extract_tables()
            for table in tables:
                for row in table:
                    if row and len(row) >= 3:
                        # Try to identify transaction rows
                        date_cell = str(row[0] or '').strip()
                        if re.match(r'\d{2}/\d{2}', date_cell):
                            # This looks like a transaction row
                            date = date_cell
                            description = str(row[1] or '').strip() if len(row) > 1 else ''

                            # Amount is usually the last non-empty cell
                            amount_str = ''
                            for cell in reversed(row):
                                if cell and re.search(r'\d+\.\d{2}', str(cell)):
                                    amount_str = str(cell).strip()
                                    break

                            if amount_str:
                                # Clean up amount
                                amount_str = re.sub(r'[^\d.,\-]', '', amount_str)
                                try:
                                    amount = abs(float(amount_str.replace(',', '')))

                                    # Parse location from description if present
                                    location = ''
                                    loc_match = re.search(r',?\s*([A-Z]{2,})\s*$', description)
                                    if loc_match:
                                        # Check if it looks like a state code + potential city
                                        loc_parts = description.rsplit(',', 1)
                                        if len(loc_parts) > 1:
                                            location = loc_parts[-1].strip()
                                            description = loc_parts[0].strip()

                                    transactions.append({
                                        'date': date,
                                        'description': description,
                                        'location': location,
                                        'amount': amount
                                    })
                                except ValueError:
                                    pass

        # If table extraction didn't work well, try line-by-line parsing
        if len(transactions) < 5:
            lines = full_text.split('\n')
            for line in lines:
                # Look for lines that start with a date
                match = re.match(
                    r'(\d{2}/\d{2}(?:/\d{2})?)\s+(.+?)\s+\$?([\d,]+\.\d{2})\s*$',
                    line.strip()
                )
                if match:
                    date, desc, amount_str = match.groups()
                    try:
                        amount = abs(float(amount_str.replace(',', '')))

                        # Try to extract location
                        location = ''
                        # Common pattern: "VENDOR NAME CITY ST"
                        loc_match = re.search(r'\s+([A-Z][A-Za-z\s]+,?\s*[A-Z]{2})\s*$', desc)
                        if loc_match:
                            location = loc_match.group(1).strip()
                            desc = desc[:loc_match.start()].strip()

                        transactions.append({
                            'date': date,
                            'description': desc,
                            'location': location,
                            'amount': amount
                        })
                    except ValueError:
                        pass

    # Remove duplicates
    seen = set()
    unique_transactions = []
    for txn in transactions:
        key = (txn['date'], txn['description'], txn['amount'])
        if key not in seen:
            seen.add(key)
            unique_transactions.append(txn)

    return {
        'statement_date': statement_date,
        'transactions': unique_transactions
    }


def parse_expense_report_pdf(filepath):
    """
    Parse an expense report PDF and extract line items.

    Returns:
        dict: {
            'report_name': str,
            'date_range': str,
            'total_amount': float,
            'items': list of dicts with date, vendor, description, amount, category
        }
    """
    items = []
    report_name = None
    date_range = None
    total_amount = 0

    with pdfplumber.open(filepath) as pdf:
        full_text = ""
        for page in pdf.pages:
            text = page.extract_text() or ""
            full_text += text + "\n"

        # Try to find report name/title - look for "Expense Detail" page title first
        name_patterns = [
            # Look for "Report Name:" or "Report Title:" field
            r'Report\s+Name[:\s]+([^\n]+)',
            r'Report\s+Title[:\s]+([^\n]+)',
            # Look for "Purpose:" field which often has the trip/event name
            r'Purpose[:\s]+([^\n]+)',
            # Look for title on Expense Detail page - usually first substantial line after header
            r'Expense\s+Detail\s*\n+\s*([A-Z][A-Za-z0-9\s\-\']+)',
            # Look for common event/trip name patterns
            r'(SAFe\s+Summit[^\n]*)',
            r'([A-Z][A-Za-z0-9\s\-\']*(?:Summit|Conference|Trip|Travel|Meeting|Training)[^\n]*)',
            # Expense Report followed by name
            r'Expense\s+Report[:\s]+([^\n]+)',
            r'Trip\s+Name[:\s]+([^\n]+)',
        ]
        for pattern in name_patterns:
            match = re.search(pattern, full_text, re.IGNORECASE)
            if match:
                report_name = match.group(1).strip()
                # Clean up the name - remove extra whitespace
                report_name = re.sub(r'\s+', ' ', report_name)
                # Remove trailing punctuation and common noise words
                report_name = re.sub(r'[:\-\s]+$', '', report_name)
                # Don't use if it's too short or looks like a header/noise
                skip_words = ['expense', 'report', 'detail', 'details', 'summary', 'total', 'amount', 'date', 'is returned']
                if len(report_name) > 3 and report_name.lower() not in skip_words and 'returned' not in report_name.lower():
                    break
                else:
                    report_name = None

        # Try to find total amount
        total_patterns = [
            r'Total\s+Reimbursable[:\s]*\$?([\d,]+\.\d{2})',
            r'Total\s+Due\s+Employee[:\s]*\$?([\d,]+\.\d{2})',
            r'Amount\s+Due\s+Employee[:\s]*\$?([\d,]+\.\d{2})',
            r'Grand\s+Total[:\s]*\$?([\d,]+\.\d{2})',
            r'Total\s+Amount[:\s]*\$?([\d,]+\.\d{2})',
            r'Amount\s+Due[:\s]*\$?([\d,]+\.\d{2})',
            r'Report\s+Total[:\s]*\$?([\d,]+\.\d{2})',
            r'Expense\s+Total[:\s]*\$?([\d,]+\.\d{2})',
            # Look for "Total" followed by amount on same or next line
            r'Total[:\s]+\$?([\d,]+\.\d{2})',
        ]
        for pattern in total_patterns:
            match = re.search(pattern, full_text, re.IGNORECASE)
            if match:
                try:
                    total_amount = float(match.group(1).replace(',', ''))
                    # Sanity check - skip if it looks like a single item amount (too small)
                    # or unreasonably large
                    if total_amount > 100 and total_amount < 100000:
                        break
                except ValueError:
                    pass

        # Try to find date range
        date_range_match = re.search(
            r'(\d{1,2}/\d{1,2}/\d{2,4})\s*[-–to]+\s*(\d{1,2}/\d{1,2}/\d{2,4})',
            full_text
        )
        if date_range_match:
            date_range = f"{date_range_match.group(1)} - {date_range_match.group(2)}"

        # Extract tables
        for page in pdf.pages:
            tables = page.extract_tables()
            for table in tables:
                # Try to identify header row
                header_row = None
                header_idx = 0
                for i, row in enumerate(table):
                    if row:
                        row_text = ' '.join(str(c or '').lower() for c in row)
                        if any(h in row_text for h in ['date', 'amount', 'vendor', 'description', 'type']):
                            header_row = row
                            header_idx = i
                            break

                if header_row:
                    # Map column indices
                    col_map = {}
                    for j, cell in enumerate(header_row):
                        cell_lower = str(cell or '').lower()
                        if 'date' in cell_lower:
                            col_map['date'] = j
                        elif 'amount' in cell_lower or 'total' in cell_lower:
                            col_map['amount'] = j
                        elif 'vendor' in cell_lower or 'merchant' in cell_lower:
                            col_map['vendor'] = j
                        elif 'description' in cell_lower or 'memo' in cell_lower:
                            col_map['description'] = j
                        elif 'type' in cell_lower or 'category' in cell_lower:
                            col_map['category'] = j
                        elif 'reimb' in cell_lower:
                            col_map['reimbursable'] = j

                    # Process data rows
                    for row in table[header_idx + 1:]:
                        if row and any(row):
                            item = {
                                'date': '',
                                'vendor': '',
                                'description': '',
                                'amount': 0,
                                'category': '',
                                'is_reimbursable': True
                            }

                            for key, idx in col_map.items():
                                if idx < len(row) and row[idx]:
                                    value = str(row[idx]).strip()
                                    if key == 'amount':
                                        # Parse amount
                                        amount_str = re.sub(r'[^\d.,\-]', '', value)
                                        try:
                                            item['amount'] = abs(float(amount_str.replace(',', '')))
                                        except ValueError:
                                            pass
                                    elif key == 'reimbursable':
                                        item['is_reimbursable'] = value.lower() not in ['no', 'n', 'false', 'personal']
                                    else:
                                        item[key] = value

                            # Only add if we have an amount
                            if item['amount'] > 0:
                                items.append(item)

        # Fallback: line-by-line parsing if table extraction didn't work
        if len(items) < 2:
            lines = full_text.split('\n')
            for line in lines:
                # Look for lines with dates and amounts
                match = re.match(
                    r'(\d{1,2}/\d{1,2}(?:/\d{2,4})?)\s+(.+?)\s+\$?([\d,]+\.\d{2})',
                    line.strip()
                )
                if match:
                    date, desc, amount_str = match.groups()
                    try:
                        amount = abs(float(amount_str.replace(',', '')))
                        items.append({
                            'date': date,
                            'vendor': '',
                            'description': desc,
                            'amount': amount,
                            'category': '',
                            'is_reimbursable': True
                        })
                    except ValueError:
                        pass

    # Calculate total from items if not found in PDF
    if total_amount == 0 and items:
        total_amount = sum(item.get('amount', 0) for item in items if item.get('is_reimbursable', True))

    return {
        'report_name': report_name,
        'date_range': date_range,
        'total_amount': total_amount,
        'items': items
    }


def normalize_date(date_str):
    """Convert various date formats to YYYY-MM-DD."""
    if not date_str:
        return ''

    # Try various formats
    formats = [
        '%m/%d/%y',
        '%m/%d/%Y',
        '%Y-%m-%d',
        '%m-%d-%y',
        '%m-%d-%Y',
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime('%Y-%m-%d')
        except ValueError:
            continue

    return date_str
