import csv
import io
import os
import re
import random
import sqlite3
from datetime import datetime
from functools import wraps
from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, g, make_response
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

# Security Configuration via Environment Variables (with safe dev fallbacks)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'housetax-secure-dev-key-2026-panchayat')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'admin@housetax.gov.in').strip().lower()
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin123')
ADMIN_NAME = os.environ.get('ADMIN_NAME', 'Panchayat Secretary (Admin)')

DATABASE = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'database.db')
EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')


# ==========================================
# DATABASE CONNECTION & HELPERS
# ==========================================

def get_db():
    """Open a per-request SQLite connection with foreign keys enabled."""
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv


def execute_db(query, args=()):
    db = get_db()
    cur = db.cursor()
    cur.execute(query, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id


# ==========================================
# ROLE-BASED AUTHENTICATION DECORATORS
# ==========================================

def login_required(f):
    """Allow authenticated users (citizens or admins for shared bill/receipt viewing)."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function


def citizen_required(f):
    """Restrict route to logged-in citizens only."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Please log in as a citizen to access this page.", "warning")
            return redirect(url_for('login', next=request.url))
        if session.get('role') != 'citizen':
            flash("Redirected to Panchayat Administrator Dashboard.", "info")
            return redirect(url_for('admin_dashboard'))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    """Restrict route to authenticated Panchayat Administrators only."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Administrator login required.", "warning")
            return redirect(url_for('admin_login', next=request.url))
        if session.get('role') != 'admin':
            flash("Access denied. Administrator privileges required.", "danger")
            return redirect(url_for('citizen_dashboard'))
        return f(*args, **kwargs)
    return decorated_function


# ==========================================
# TAX CALCULATION & ID GENERATION UTILITIES
# ==========================================

def get_tax_rates():
    """Fetch current admin-configurable demo tax rates from SQLite."""
    rates = query_db("SELECT * FROM tax_rates")
    rate_map = {}
    for r in rates:
        rate_map[r['property_type']] = {
            'rate_per_sqft': r['rate_per_sqft'],
            'floor_multiplier': r['floor_multiplier'],
            'cess_percentage': r['cess_percentage'],
            'penalty_percentage': r['penalty_percentage']
        }
    return rate_map


def calculate_property_tax(property_type, area_sqft, floors):
    """
    Transparent, beginner-friendly demo property tax calculation:
    - Floor Factor = 1.0 + (floors - 1) * (floor_multiplier - 1.0)
    - Base Tax = Built-up Area * Rate per sq.ft * Floor Factor
    - Cess = Base Tax * (cess_percentage / 100)
    - Total Annual Tax = Base Tax + Cess
    """
    rates = get_tax_rates()
    prop_type = 'Commercial' if str(property_type).lower() == 'commercial' else 'Residential'
    rate_info = rates.get(prop_type, {
        'rate_per_sqft': 1.50 if prop_type == 'Residential' else 3.50,
        'floor_multiplier': 1.15 if prop_type == 'Residential' else 1.25,
        'cess_percentage': 5.0 if prop_type == 'Residential' else 8.0,
        'penalty_percentage': 0.0
    })

    rate_per_sqft = float(rate_info['rate_per_sqft'])
    floor_mult = float(rate_info['floor_multiplier'])
    cess_pct = float(rate_info['cess_percentage'])

    area = float(area_sqft)
    num_floors = max(1, int(floors))

    floor_factor = round(1.0 + (num_floors - 1) * (floor_mult - 1.0), 3)
    base_tax = round(area * rate_per_sqft * floor_factor, 2)
    cess_amount = round(base_tax * (cess_pct / 100.0), 2)
    total_tax = round(base_tax + cess_amount, 2)

    return {
        'property_type': prop_type,
        'area_sqft': area,
        'floors': num_floors,
        'rate_per_sqft': rate_per_sqft,
        'floor_multiplier': floor_mult,
        'floor_factor': floor_factor,
        'cess_percentage': cess_pct,
        'base_tax': base_tax,
        'cess_amount': cess_amount,
        'total_tax': total_tax
    }


def generate_property_id(ward):
    """Generate a unique property ID formatted like HT-2026-W03-XXXX."""
    year = datetime.now().year
    ward_str = f"W{int(ward):02d}"
    while True:
        candidate = f"HT-{year}-{ward_str}-{random.randint(1000, 9999)}"
        if not query_db("SELECT id FROM properties WHERE property_id = ?", (candidate,), one=True):
            return candidate


def generate_bill_number():
    """Generate a unique bill number formatted like BILL-2026-XXXX."""
    year = datetime.now().year
    while True:
        candidate = f"BILL-{year}-{random.randint(1000, 9999)}"
        if not query_db("SELECT id FROM tax_bills WHERE bill_number = ?", (candidate,), one=True):
            return candidate


def generate_transaction_id():
    """Generate a unique transaction ID formatted like TXN-2026-XXXXXX."""
    year = datetime.now().year
    while True:
        candidate = f"TXN-{year}-{random.randint(100000, 999999)}"
        if not query_db("SELECT id FROM payments WHERE transaction_id = ?", (candidate,), one=True):
            return candidate


def generate_receipt_number():
    """Generate a unique receipt number formatted like RCP-2026-XXXXX."""
    year = datetime.now().year
    while True:
        candidate = f"RCP-{year}-{random.randint(10000, 99999)}"
        exists_pay = query_db("SELECT id FROM payments WHERE receipt_number = ?", (candidate,), one=True)
        exists_rcp = query_db("SELECT id FROM payment_receipts WHERE receipt_number = ?", (candidate,), one=True)
        if not exists_pay and not exists_rcp:
            return candidate


def number_to_words(n):
    """Convert numeric rupee amount to Indian currency words for bills & receipts."""
    try:
        val = int(round(float(n)))
    except (ValueError, TypeError):
        return ""

    if val == 0:
        return "Zero Rupees Only"

    units = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen"
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def convert_below_thousand(num):
        out = ""
        if num >= 100:
            out += units[num // 100] + " Hundred "
            num %= 100
        if num >= 20:
            out += tens[num // 10] + " "
            num %= 10
        if num > 0:
            out += units[num] + " "
        return out.strip()

    crore = val // 10000000
    val %= 10000000
    lakh = val // 100000
    val %= 100000
    thousand = val // 1000
    rem = val % 1000

    res = ""
    if crore:
        res += convert_below_thousand(crore) + " Crore "
    if lakh:
        res += convert_below_thousand(lakh) + " Lakh "
    if thousand:
        res += convert_below_thousand(thousand) + " Thousand "
    if rem:
        res += convert_below_thousand(rem)

    return f"Rupees {res.strip()} Only"


app.jinja_env.filters['in_words'] = number_to_words


# ==========================================
# DATABASE INITIALIZATION & SAMPLE DATA
# ==========================================

def init_db():
    """Create all 7 required SQLite tables and seed clean demonstration data."""
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    cursor = db.cursor()

    # 1. Users table (Citizens)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        mobile TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT DEFAULT 'citizen',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 2. Admin accounts table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS admin_accounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        mobile TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        designation TEXT DEFAULT 'Gram Panchayat Secretary',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 3. Tax rates table (Admin-configurable demo rates)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tax_rates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        property_type TEXT UNIQUE NOT NULL,
        rate_per_sqft REAL NOT NULL,
        floor_multiplier REAL NOT NULL,
        cess_percentage REAL NOT NULL,
        penalty_percentage REAL DEFAULT 0.0,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 4. Properties table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS properties (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        property_id TEXT UNIQUE NOT NULL,
        user_id INTEGER NOT NULL,
        owner_name TEXT NOT NULL,
        address TEXT NOT NULL,
        ward INTEGER NOT NULL,
        property_type TEXT NOT NULL,
        area_sqft REAL NOT NULL,
        floors INTEGER NOT NULL,
        ownership_type TEXT NOT NULL,
        status TEXT DEFAULT 'PENDING',
        admin_remarks TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    # 5. Tax bills table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tax_bills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_number TEXT UNIQUE NOT NULL,
        property_id TEXT NOT NULL,
        assessment_year TEXT NOT NULL,
        base_tax REAL NOT NULL,
        cess_amount REAL NOT NULL,
        penalty_amount REAL DEFAULT 0.0,
        total_amount REAL NOT NULL,
        due_date TEXT NOT NULL,
        status TEXT DEFAULT 'UNPAID',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (property_id) REFERENCES properties(property_id) ON DELETE CASCADE
    )
    ''')

    # 6. Payments table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        transaction_id TEXT UNIQUE NOT NULL,
        receipt_number TEXT UNIQUE NOT NULL,
        bill_id INTEGER NOT NULL,
        property_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        payment_method TEXT NOT NULL,
        payment_details TEXT,
        status TEXT DEFAULT 'SUCCESS',
        failure_reason TEXT,
        payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (bill_id) REFERENCES tax_bills(id) ON DELETE CASCADE,
        FOREIGN KEY (property_id) REFERENCES properties(property_id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    # 7. Payment receipts table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS payment_receipts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        receipt_number TEXT UNIQUE NOT NULL,
        payment_id INTEGER UNIQUE NOT NULL,
        transaction_id TEXT UNIQUE NOT NULL,
        bill_id INTEGER NOT NULL,
        property_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        citizen_name TEXT NOT NULL,
        paid_amount REAL NOT NULL,
        payment_date TIMESTAMP NOT NULL,
        payment_method TEXT NOT NULL,
        payment_status TEXT DEFAULT 'PAID',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (payment_id) REFERENCES payments(id) ON DELETE CASCADE,
        FOREIGN KEY (bill_id) REFERENCES tax_bills(id) ON DELETE CASCADE,
        FOREIGN KEY (property_id) REFERENCES properties(property_id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    db.commit()

    # Seed Admin Account from environment variables if not present
    cursor.execute("SELECT id FROM admin_accounts WHERE email = ?", (ADMIN_EMAIL,))
    if not cursor.fetchone():
        admin_pw = generate_password_hash(ADMIN_PASSWORD)
        cursor.execute('''
            INSERT INTO admin_accounts (name, email, mobile, password_hash, designation)
            VALUES (?, ?, ?, ?, ?)
        ''', (ADMIN_NAME, ADMIN_EMAIL, '9800000001', admin_pw, 'Gram Panchayat Secretary'))
        db.commit()

    # Seed Configurable Demo Tax Rates if not present
    cursor.execute("SELECT COUNT(*) FROM tax_rates")
    if cursor.fetchone()[0] == 0:
        cursor.execute('''
            INSERT INTO tax_rates (property_type, rate_per_sqft, floor_multiplier, cess_percentage, penalty_percentage)
            VALUES
            ('Residential', 1.50, 1.15, 5.0, 0.0),
            ('Commercial', 3.50, 1.25, 8.0, 0.0)
        ''')
        db.commit()

    # Seed Sample Citizens, Properties, Bills, Payments & Receipts
    cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'citizen'")
    if cursor.fetchone()[0] == 0:
        pw_citizen = generate_password_hash('user123')

        cursor.execute('''
            INSERT INTO users (name, email, mobile, password_hash, role)
            VALUES (?, ?, ?, ?, 'citizen')
        ''', ('Rajesh Sharma', 'rajesh@example.com', '9876543210', pw_citizen))
        user1_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO users (name, email, mobile, password_hash, role)
            VALUES (?, ?, ?, ?, 'citizen')
        ''', ('Priya Patel', 'priya@example.com', '9812345678', pw_citizen))
        user2_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO users (name, email, mobile, password_hash, role)
            VALUES (?, ?, ?, ?, 'citizen')
        ''', ('Amit Kumar', 'amit@example.com', '9845678901', pw_citizen))
        user3_id = cursor.lastrowid

        # Properties
        prop1_id = "HT-2026-W03-1001"
        cursor.execute('''
            INSERT INTO properties (property_id, user_id, owner_name, address, ward, property_type, area_sqft, floors, ownership_type, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'APPROVED')
        ''', (prop1_id, user1_id, 'Rajesh Sharma', 'House No. 42, Green Park Road, Ward 3', 3, 'Residential', 1200.0, 2, 'Sole Owner'))

        prop2_id = "HT-2026-W02-1002"
        cursor.execute('''
            INSERT INTO properties (property_id, user_id, owner_name, address, ward, property_type, area_sqft, floors, ownership_type, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'APPROVED')
        ''', (prop2_id, user1_id, 'Rajesh Sharma', 'Shop 7, Main Market Bazar, Ward 2', 2, 'Commercial', 600.0, 1, 'Sole Owner'))

        prop3_id = "HT-2026-W01-1003"
        cursor.execute('''
            INSERT INTO properties (property_id, user_id, owner_name, address, ward, property_type, area_sqft, floors, ownership_type, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'APPROVED')
        ''', (prop3_id, user2_id, 'Priya Patel', 'Plot 18, Lake View Colony, Ward 1', 1, 'Residential', 1500.0, 1, 'Joint Ownership'))

        prop4_id = "HT-2026-W05-1004"
        cursor.execute('''
            INSERT INTO properties (property_id, user_id, owner_name, address, ward, property_type, area_sqft, floors, ownership_type, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')
        ''', (prop4_id, user3_id, 'Amit Kumar', 'House No. 105, Shivaji Nagar, Ward 5', 5, 'Residential', 950.0, 1, 'Inherited'))

        db.commit()

        # Bills
        cursor.execute('''
            INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'PAID')
        ''', ('BILL-2025-1001', prop1_id, '2025-2026', 2070.00, 103.50, 2173.50, '2025-03-31'))
        bill1_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO payments (transaction_id, receipt_number, bill_id, property_id, user_id, amount, payment_method, payment_details, status, payment_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'SUCCESS', ?)
        ''', ('TXN-2025-849102', 'RCP-2025-3001', bill1_id, prop1_id, user1_id, 2173.50, 'UPI (Simulation)', 'UPI ID: rajesh@okaxis', '2025-02-15 14:32:00'))
        pay1_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO payment_receipts (receipt_number, payment_id, transaction_id, bill_id, property_id, user_id, citizen_name, paid_amount, payment_date, payment_method, payment_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PAID')
        ''', ('RCP-2025-3001', pay1_id, 'TXN-2025-849102', bill1_id, prop1_id, user1_id, 'Rajesh Sharma', 2173.50, '2025-02-15 14:32:00', 'UPI (Simulation)'))

        # Additional Paid bill for Priya (2025-2026) so compliance & monthly charts show rich data
        cursor.execute('''
            INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'PAID')
        ''', ('BILL-2025-1002', prop3_id, '2025-2026', 2250.00, 112.50, 2362.50, '2025-03-31'))
        bill_priya_old_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO payments (transaction_id, receipt_number, bill_id, property_id, user_id, amount, payment_method, payment_details, status, payment_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'SUCCESS', ?)
        ''', ('TXN-2025-912450', 'RCP-2025-3002', bill_priya_old_id, prop3_id, user2_id, 2362.50, 'Net Banking (Simulation)', 'Partner Bank: SBI Simulation', '2025-03-10 11:15:00'))
        pay2_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO payment_receipts (receipt_number, payment_id, transaction_id, bill_id, property_id, user_id, citizen_name, paid_amount, payment_date, payment_method, payment_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PAID')
        ''', ('RCP-2025-3002', pay2_id, 'TXN-2025-912450', bill_priya_old_id, prop3_id, user2_id, 'Priya Patel', 2362.50, '2025-03-10 11:15:00', 'Net Banking (Simulation)'))

        # Unpaid current cycle bills
        cursor.execute('''
            INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'UNPAID')
        ''', ('BILL-2026-1002', prop1_id, '2026-2027', 2070.00, 103.50, 2173.50, '2026-12-31'))

        cursor.execute('''
            INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'UNPAID')
        ''', ('BILL-2026-1003', prop2_id, '2026-2027', 2100.00, 168.00, 2268.00, '2026-12-31'))

        cursor.execute('''
            INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'UNPAID')
        ''', ('BILL-2026-1004', prop3_id, '2026-2027', 2250.00, 112.50, 2362.50, '2026-12-31'))

        db.commit()
    else:
        # Backfill payment_receipts for any legacy successful payments when upgrading an existing DB
        cursor.execute('''
            SELECT p.*, u.name as citizen_name
            FROM payments p
            JOIN users u ON p.user_id = u.id
            WHERE p.status = 'SUCCESS'
              AND p.receipt_number NOT IN (SELECT receipt_number FROM payment_receipts)
        ''')
        missing_receipts = cursor.fetchall()
        for pay in missing_receipts:
            cursor.execute('''
                INSERT INTO payment_receipts (
                    receipt_number, payment_id, transaction_id, bill_id, property_id,
                    user_id, citizen_name, paid_amount, payment_date, payment_method, payment_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PAID')
            ''', (
                pay['receipt_number'], pay['id'], pay['transaction_id'], pay['bill_id'],
                pay['property_id'], pay['user_id'], pay['citizen_name'], pay['amount'],
                pay['payment_date'], pay['payment_method']
            ))
        db.commit()

    db.close()


# ==========================================
# FEATURE 1: HOME PAGE & PUBLIC ROUTES
# ==========================================

def get_public_summary():
    """Fetch public landing page metrics and current demo tax rates."""
    rates = get_tax_rates()
    total_citizens = query_db("SELECT COUNT(*) as count FROM users WHERE role = 'citizen'", one=True)['count']
    total_props = query_db("SELECT COUNT(*) as count FROM properties WHERE status = 'APPROVED'", one=True)['count']
    total_collected = query_db("SELECT COALESCE(SUM(amount), 0) as total FROM payments WHERE status = 'SUCCESS'", one=True)['total']
    return rates, total_citizens, total_props, total_collected


@app.route('/')
def index():
    rates, total_citizens, total_props, total_collected = get_public_summary()
    return render_template(
        'index.html',
        total_citizens=total_citizens,
        total_props=total_props,
        total_collected=total_collected,
        rates=rates
    )


@app.route('/quick-check', methods=['GET', 'POST'])
def quick_check():
    """Allow citizens to check property tax status directly from the home page."""
    search_query = (request.args.get('property_id') or request.form.get('property_id', '')).strip()
    result = None
    bills = []

    if search_query:
        prop = query_db(
            "SELECT * FROM properties WHERE property_id = ? OR UPPER(property_id) = ?",
            (search_query, search_query.upper()),
            one=True
        )
        if prop:
            result = prop
            bills = query_db(
                "SELECT * FROM tax_bills WHERE property_id = ? ORDER BY assessment_year DESC",
                (prop['property_id'],)
            )
        else:
            flash(f"No property found with Property ID '{search_query}'. Please verify the ID or register.", "warning")

    rates, total_citizens, total_props, total_collected = get_public_summary()
    return render_template(
        'index.html',
        quick_result=result,
        quick_bills=bills,
        search_query=search_query,
        total_citizens=total_citizens,
        total_props=total_props,
        total_collected=total_collected,
        rates=rates
    )


# ==========================================
# FEATURE 2: REGISTRATION, LOGIN, LOGOUT
# ==========================================

@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        if session.get('role') == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('citizen_dashboard'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        mobile = request.form.get('mobile', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not name or not email or not mobile or not password:
            flash("All fields are required.", "danger")
            return render_template('register.html')

        if len(name) < 2:
            flash("Please enter your full name.", "danger")
            return render_template('register.html')

        if not EMAIL_REGEX.match(email):
            flash("Please enter a valid email address.", "danger")
            return render_template('register.html')

        if len(mobile) != 10 or not mobile.isdigit():
            flash("Please enter a valid 10-digit mobile number.", "danger")
            return render_template('register.html')

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template('register.html')

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template('register.html')

        existing_user = query_db("SELECT id FROM users WHERE email = ?", (email,), one=True)
        if existing_user:
            flash("An account with this email address already exists. Please log in.", "warning")
            return redirect(url_for('login'))

        pw_hash = generate_password_hash(password)
        try:
            execute_db('''
                INSERT INTO users (name, email, mobile, password_hash, role)
                VALUES (?, ?, ?, ?, 'citizen')
            ''', (name, email, mobile, pw_hash))
            flash("Registration successful! You can now log in with your credentials.", "success")
            return redirect(url_for('login'))
        except Exception as e:
            flash(f"Registration failed: {str(e)}", "danger")
            return render_template('register.html')

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        if session.get('role') == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('citizen_dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash("Please enter both email and password.", "danger")
            return render_template('login.html')

        user = query_db("SELECT * FROM users WHERE email = ? AND role = 'citizen'", (email,), one=True)
        if user and check_password_hash(user['password_hash'], password):
            session.clear()
            session['user_id'] = user['id']
            session['user_name'] = user['name']
            session['user_email'] = user['email']
            session['role'] = 'citizen'

            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for('citizen_dashboard'))

        # Helpful hint if an admin tries citizen login
        admin_match = query_db("SELECT id FROM admin_accounts WHERE email = ?", (email,), one=True)
        if admin_match:
            flash("Administrator accounts must log in via the Panchayat Admin Portal.", "warning")
            return redirect(url_for('admin_login'))

        flash("Invalid email or password. Please try again.", "danger")

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash("You have been securely logged out.", "info")
    return redirect(url_for('index'))


# ==========================================
# FEATURE 3: CITIZEN DASHBOARD
# ==========================================

@app.route('/dashboard')
@citizen_required
def citizen_dashboard():
    user_id = session['user_id']

    total_props = query_db("SELECT COUNT(*) as count FROM properties WHERE user_id = ?", (user_id,), one=True)['count']
    approved_props = query_db("SELECT COUNT(*) as count FROM properties WHERE user_id = ? AND status = 'APPROVED'", (user_id,), one=True)['count']

    bills_summary = query_db('''
        SELECT
            COALESCE(SUM(total_amount), 0) as total_tax,
            COALESCE(SUM(CASE WHEN status = 'PAID' THEN total_amount ELSE 0 END), 0) as paid_tax,
            COALESCE(SUM(CASE WHEN status = 'UNPAID' THEN total_amount ELSE 0 END), 0) as pending_tax
        FROM tax_bills
        WHERE property_id IN (SELECT property_id FROM properties WHERE user_id = ?)
    ''', (user_id,), one=True)

    pending_bills = query_db('''
        SELECT b.*, p.owner_name, p.property_type, p.ward, p.address
        FROM tax_bills b
        JOIN properties p ON b.property_id = p.property_id
        WHERE p.user_id = ? AND b.status = 'UNPAID'
        ORDER BY b.due_date ASC
    ''', (user_id,))

    # Complete property tax history (all bills with payment status)
    tax_history = query_db('''
        SELECT b.*, p.owner_name, p.property_type, p.ward, p.address,
               pr.receipt_number, pr.payment_date
        FROM tax_bills b
        JOIN properties p ON b.property_id = p.property_id
        LEFT JOIN payment_receipts pr ON pr.bill_id = b.id
        WHERE p.user_id = ?
        ORDER BY b.assessment_year DESC, b.created_at DESC
    ''', (user_id,))

    # Recent payments
    recent_payments = query_db('''
        SELECT pay.*, b.assessment_year, p.property_type, p.ward
        FROM payments pay
        JOIN tax_bills b ON pay.bill_id = b.id
        JOIN properties p ON pay.property_id = p.property_id
        WHERE pay.user_id = ?
        ORDER BY pay.payment_date DESC
        LIMIT 5
    ''', (user_id,))

    # Latest successful payment information
    latest_payment = query_db('''
        SELECT pay.*, b.bill_number, b.assessment_year, p.ward, p.property_type
        FROM payments pay
        JOIN tax_bills b ON pay.bill_id = b.id
        JOIN properties p ON pay.property_id = p.property_id
        WHERE pay.user_id = ? AND pay.status = 'SUCCESS'
        ORDER BY pay.payment_date DESC
        LIMIT 1
    ''', (user_id,), one=True)

    my_properties_list = query_db('''
        SELECT * FROM properties
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT 4
    ''', (user_id,))

    return render_template(
        'citizen_dashboard.html',
        total_props=total_props,
        approved_props=approved_props,
        total_tax=bills_summary['total_tax'],
        paid_tax=bills_summary['paid_tax'],
        pending_tax=bills_summary['pending_tax'],
        pending_bills=pending_bills,
        tax_history=tax_history,
        recent_payments=recent_payments,
        latest_payment=latest_payment,
        my_properties=my_properties_list
    )


# ==========================================
# FEATURE 4: PROPERTY REGISTRATION & MY PROPERTIES
# ==========================================

@app.route('/property/register', methods=['GET', 'POST'])
@citizen_required
def property_register():
    if request.method == 'POST':
        owner_name = request.form.get('owner_name', '').strip()
        address = request.form.get('address', '').strip()
        ward = request.form.get('ward', '').strip()
        property_type = request.form.get('property_type', '').strip()
        area_sqft = request.form.get('area_sqft', '').strip()
        floors = request.form.get('floors', '1').strip()
        ownership_type = request.form.get('ownership_type', '').strip()

        if not owner_name or not address or not ward or not property_type or not area_sqft or not ownership_type:
            flash("All fields are required. Please fill in all property details.", "danger")
            return render_template('property_register.html')

        try:
            ward_num = int(ward)
            if ward_num < 1 or ward_num > 20:
                raise ValueError()
        except ValueError:
            flash("Please select a valid Ward number.", "danger")
            return render_template('property_register.html')

        if property_type not in ('Residential', 'Commercial'):
            flash("Property type must be Residential or Commercial.", "danger")
            return render_template('property_register.html')

        try:
            area = float(area_sqft)
            if area <= 0:
                raise ValueError()
        except ValueError:
            flash("Please enter a valid positive built-up area in square feet.", "danger")
            return render_template('property_register.html')

        try:
            num_floors = int(floors)
            if num_floors < 1 or num_floors > 50:
                raise ValueError()
        except ValueError:
            flash("Number of floors must be between 1 and 50.", "danger")
            return render_template('property_register.html')

        property_id = generate_property_id(ward_num)

        execute_db('''
            INSERT INTO properties (
                property_id, user_id, owner_name, address, ward,
                property_type, area_sqft, floors, ownership_type, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')
        ''', (
            property_id, session['user_id'], owner_name, address, ward_num,
            property_type, area, num_floors, ownership_type
        ))

        flash(f"Property '{property_id}' registered successfully! It is now pending administrative verification.", "success")
        return redirect(url_for('my_properties'))

    return render_template('property_register.html')


@app.route('/my-properties')
@citizen_required
def my_properties():
    user_id = session['user_id']
    properties = query_db('''
        SELECT p.*,
            (SELECT COUNT(*) FROM tax_bills WHERE property_id = p.property_id) as total_bills,
            (SELECT COALESCE(SUM(total_amount), 0) FROM tax_bills WHERE property_id = p.property_id AND status = 'UNPAID') as pending_dues
        FROM properties p
        WHERE p.user_id = ?
        ORDER BY p.created_at DESC
    ''', (user_id,))

    return render_template('my_properties.html', properties=properties)


# ==========================================
# FEATURE 5: HOUSE TAX CALCULATOR
# ==========================================

@app.route('/calculator', methods=['GET', 'POST'])
def tax_calculator():
    rates = get_tax_rates()
    current_year = datetime.now().year
    default_cycle = f"{current_year}-{current_year + 1}"
    default_due = f"31 March {current_year + 1}"
    calculation_result = None

    if request.method == 'POST':
        property_type = request.form.get('property_type', 'Residential')
        area_sqft = request.form.get('area_sqft', 0)
        floors = request.form.get('floors', 1)

        try:
            area = float(area_sqft)
            num_floors = int(floors)
            if area > 0 and num_floors >= 1:
                calculation_result = calculate_property_tax(property_type, area, num_floors)
                calculation_result['assessment_year'] = default_cycle
                calculation_result['due_date'] = default_due
            else:
                flash("Please enter positive numeric values for area and floors.", "warning")
        except ValueError:
            flash("Invalid input values. Please check built-up area and number of floors.", "danger")

    return render_template(
        'tax_calculator.html',
        rates=rates,
        result=calculation_result,
        default_cycle=default_cycle,
        default_due=default_due
    )


# ==========================================
# FEATURE 6: DIGITAL TAX BILL
# ==========================================

@app.route('/bill/<bill_number>')
@login_required
def view_tax_bill(bill_number):
    bill = query_db('''
        SELECT b.*, p.owner_name, p.address, p.ward, p.property_type, p.area_sqft, p.floors, p.ownership_type, p.user_id
        FROM tax_bills b
        JOIN properties p ON b.property_id = p.property_id
        WHERE b.bill_number = ?
    ''', (bill_number,), one=True)

    if not bill:
        flash("Tax bill not found.", "danger")
        if session.get('role') == 'admin':
            return redirect(url_for('admin_manage_bills'))
        return redirect(url_for('citizen_dashboard'))

    if session.get('role') != 'admin' and bill['user_id'] != session['user_id']:
        flash("Unauthorized access. You do not have permission to view this bill.", "danger")
        return redirect(url_for('citizen_dashboard'))

    payment = query_db("SELECT * FROM payments WHERE bill_id = ? AND status = 'SUCCESS'", (bill['id'],), one=True)
    return render_template('tax_bill.html', bill=bill, payment=payment)


# ==========================================
# FEATURE 7: ONLINE PAYMENT SIMULATION
# ==========================================

@app.route('/payment/<bill_number>')
@citizen_required
def payment_page(bill_number):
    bill = query_db('''
        SELECT b.*, p.owner_name, p.address, p.ward, p.property_type, p.area_sqft, p.user_id
        FROM tax_bills b
        JOIN properties p ON b.property_id = p.property_id
        WHERE b.bill_number = ?
    ''', (bill_number,), one=True)

    if not bill:
        flash("Requested bill not found.", "danger")
        return redirect(url_for('citizen_dashboard'))

    if bill['user_id'] != session['user_id']:
        flash("Unauthorized access.", "danger")
        return redirect(url_for('citizen_dashboard'))

    if bill['status'] == 'PAID':
        flash("This tax bill has already been paid in full.", "info")
        receipt = query_db("SELECT receipt_number FROM payment_receipts WHERE bill_id = ?", (bill['id'],), one=True)
        if receipt:
            return redirect(url_for('view_receipt', receipt_number=receipt['receipt_number']))
        return redirect(url_for('view_tax_bill', bill_number=bill_number))

    return render_template('payment.html', bill=bill)


@app.route('/payment/process', methods=['POST'])
@citizen_required
def process_payment():
    bill_id = request.form.get('bill_id', '').strip()
    payment_method = request.form.get('payment_method', 'UPI (Simulation)').strip()
    simulation_mode = request.form.get('simulation_mode', 'SUCCESS').strip()

    allowed_methods = {
        'UPI (Simulation)',
        'Debit/Credit Card (Simulation)',
        'Net Banking (Simulation)'
    }
    if payment_method not in allowed_methods:
        payment_method = 'UPI (Simulation)'

    bill = query_db('''
        SELECT b.*, p.user_id
        FROM tax_bills b
        JOIN properties p ON b.property_id = p.property_id
        WHERE b.id = ?
    ''', (bill_id,), one=True)

    if not bill:
        flash("Invalid bill specified.", "danger")
        return redirect(url_for('citizen_dashboard'))

    if bill['user_id'] != session['user_id']:
        flash("Unauthorized payment attempt.", "danger")
        return redirect(url_for('citizen_dashboard'))

    if bill['status'] == 'PAID':
        flash("Duplicate payment blocked: This bill is already marked as PAID.", "warning")
        return redirect(url_for('view_tax_bill', bill_number=bill['bill_number']))

    txn_id = generate_transaction_id()
    rcp_id = generate_receipt_number()

    if simulation_mode == 'FAILURE':
        execute_db('''
            INSERT INTO payments (
                transaction_id, receipt_number, bill_id, property_id,
                user_id, amount, payment_method, payment_details, status, failure_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'FAILED', ?)
        ''', (
            txn_id, rcp_id, bill['id'], bill['property_id'], session['user_id'],
            bill['total_amount'], payment_method, 'Payment Simulation Failure Option Chosen',
            'Bank Server Timeout / Insufficient Funds (Simulated Demonstration)'
        ))
        flash("Payment Simulation: Transaction Failed as requested. Your account was not charged. You can retry anytime.", "danger")
        return redirect(url_for('payment_page', bill_number=bill['bill_number']))

    # Atomic update to prevent duplicate payment on concurrent requests
    db = get_db()
    cur = db.cursor()
    cur.execute("UPDATE tax_bills SET status = 'PAID' WHERE id = ? AND status = 'UNPAID'", (bill['id'],))
    if cur.rowcount == 0:
        db.rollback()
        cur.close()
        flash("This bill has already been paid.", "warning")
        return redirect(url_for('view_tax_bill', bill_number=bill['bill_number']))

    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    cur.execute('''
        INSERT INTO payments (
            transaction_id, receipt_number, bill_id, property_id,
            user_id, amount, payment_method, payment_details, status, payment_date
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'SUCCESS', ?)
    ''', (
        txn_id, rcp_id, bill['id'], bill['property_id'], session['user_id'],
        bill['total_amount'], payment_method, f"Simulated via {payment_method}", now_str
    ))
    payment_id = cur.lastrowid

    cur.execute('''
        INSERT INTO payment_receipts (
            receipt_number, payment_id, transaction_id, bill_id, property_id,
            user_id, citizen_name, paid_amount, payment_date, payment_method, payment_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PAID')
    ''', (
        rcp_id, payment_id, txn_id, bill['id'], bill['property_id'],
        session['user_id'], session['user_name'], bill['total_amount'], now_str, payment_method
    ))
    db.commit()
    cur.close()

    flash(f"Payment successful! Transaction ID: {txn_id}. Digital receipt generated.", "success")
    return redirect(url_for('view_receipt', receipt_number=rcp_id))


# ==========================================
# FEATURE 8: DIGITAL RECEIPT
# ==========================================

@app.route('/receipt/<receipt_number>')
@login_required
def view_receipt(receipt_number):
    receipt = query_db('''
        SELECT pr.receipt_number, pr.transaction_id, pr.paid_amount as amount,
               pr.payment_date, pr.payment_method, pr.payment_status, pr.user_id,
               pr.property_id, b.bill_number, b.assessment_year, b.base_tax, b.cess_amount, b.due_date,
               p.owner_name, p.address, p.ward, p.property_type, p.area_sqft, p.floors,
               u.name as citizen_name, u.email as citizen_email, u.mobile as citizen_mobile
        FROM payment_receipts pr
        JOIN tax_bills b ON pr.bill_id = b.id
        JOIN properties p ON pr.property_id = p.property_id
        JOIN users u ON pr.user_id = u.id
        WHERE pr.receipt_number = ?
    ''', (receipt_number,), one=True)

    if not receipt:
        flash("Receipt not found.", "danger")
        if session.get('role') == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('citizen_dashboard'))

    if session.get('role') != 'admin' and receipt['user_id'] != session['user_id']:
        flash("Unauthorized access to this receipt.", "danger")
        return redirect(url_for('citizen_dashboard'))

    return render_template('receipt.html', receipt=receipt)


# ==========================================
# FEATURE 9: PAYMENT HISTORY
# ==========================================

@app.route('/payment-history')
@citizen_required
def payment_history():
    user_id = session['user_id']

    payments = query_db('''
        SELECT pay.*, b.bill_number, b.assessment_year, p.ward, p.property_type
        FROM payments pay
        JOIN tax_bills b ON pay.bill_id = b.id
        JOIN properties p ON pay.property_id = p.property_id
        WHERE pay.user_id = ?
        ORDER BY pay.payment_date DESC
    ''', (user_id,))

    pending_bills = query_db('''
        SELECT b.*, p.ward, p.property_type, p.owner_name, p.address
        FROM tax_bills b
        JOIN properties p ON b.property_id = p.property_id
        WHERE p.user_id = ? AND b.status = 'UNPAID'
        ORDER BY b.due_date ASC
    ''', (user_id,))

    return render_template('payment_history.html', payments=payments, pending_bills=pending_bills)


# ==========================================
# FEATURE 10: ADMIN DASHBOARD & CONTROLS
# ==========================================

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if 'user_id' in session and session.get('role') == 'admin':
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash("Please enter both administrator email and password.", "danger")
            return render_template('admin_login.html')

        admin = query_db("SELECT * FROM admin_accounts WHERE email = ?", (email,), one=True)
        if admin and check_password_hash(admin['password_hash'], password):
            session.clear()
            session['user_id'] = admin['id']
            session['user_name'] = admin['name']
            session['user_email'] = admin['email']
            session['role'] = 'admin'

            flash("Logged in successfully as Panchayat Administrator.", "success")
            return redirect(url_for('admin_dashboard'))

        flash("Invalid administrator credentials.", "danger")

    return render_template('admin_login.html')


@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    total_citizens = query_db("SELECT COUNT(*) as count FROM users WHERE role = 'citizen'", one=True)['count']
    total_props = query_db("SELECT COUNT(*) as count FROM properties", one=True)['count']
    pending_props = query_db("SELECT COUNT(*) as count FROM properties WHERE status = 'PENDING'", one=True)['count']
    approved_props = query_db("SELECT COUNT(*) as count FROM properties WHERE status = 'APPROVED'", one=True)['count']

    total_collected = query_db("SELECT COALESCE(SUM(amount), 0) as total FROM payments WHERE status = 'SUCCESS'", one=True)['total']
    total_billed = query_db("SELECT COALESCE(SUM(total_amount), 0) as total FROM tax_bills", one=True)['total']
    total_pending = query_db("SELECT COALESCE(SUM(total_amount), 0) as total FROM tax_bills WHERE status = 'UNPAID'", one=True)['total']

    total_bills = query_db("SELECT COUNT(*) as count FROM tax_bills", one=True)['count']
    paid_bills = query_db("SELECT COUNT(*) as count FROM tax_bills WHERE status = 'PAID'", one=True)['count']
    unpaid_bills = total_bills - paid_bills

    props_with_bills = query_db("SELECT COUNT(DISTINCT property_id) as count FROM tax_bills", one=True)['count']
    props_fully_paid = query_db('''
        SELECT COUNT(DISTINCT property_id) as count
        FROM tax_bills
        WHERE status = 'PAID' AND property_id NOT IN (
            SELECT property_id FROM tax_bills WHERE status = 'UNPAID'
        )
    ''', one=True)['count']
    compliance_pct = round((props_fully_paid / props_with_bills * 100), 1) if props_with_bills > 0 else 0.0

    pending_registrations = query_db('''
        SELECT p.*, u.name as user_name, u.email as user_email, u.mobile as user_mobile
        FROM properties p
        JOIN users u ON p.user_id = u.id
        WHERE p.status = 'PENDING'
        ORDER BY p.created_at ASC
        LIMIT 5
    ''')

    recent_transactions = query_db('''
        SELECT pay.*, u.name as citizen_name, p.ward
        FROM payments pay
        JOIN users u ON pay.user_id = u.id
        JOIN properties p ON pay.property_id = p.property_id
        ORDER BY pay.payment_date DESC
        LIMIT 10
    ''')

    return render_template(
        'admin_dashboard.html',
        total_citizens=total_citizens,
        total_props=total_props,
        pending_props=pending_props,
        approved_props=approved_props,
        total_collected=total_collected,
        total_billed=total_billed,
        total_pending=total_pending,
        total_bills=total_bills,
        paid_bills=paid_bills,
        unpaid_bills=unpaid_bills,
        compliance_pct=compliance_pct,
        pending_registrations=pending_registrations,
        recent_transactions=recent_transactions
    )


@app.route('/admin/properties')
@admin_required
def admin_manage_properties():
    ward_filter = request.args.get('ward', '').strip()
    status_filter = request.args.get('status', '').strip()
    type_filter = request.args.get('property_type', '').strip()
    search = request.args.get('search', '').strip()

    query = '''
        SELECT p.*, u.name as citizen_name, u.email as citizen_email, u.mobile as citizen_mobile
        FROM properties p
        JOIN users u ON p.user_id = u.id
        WHERE 1=1
    '''
    params = []

    if ward_filter:
        try:
            query += " AND p.ward = ?"
            params.append(int(ward_filter))
        except ValueError:
            ward_filter = ''
    if status_filter:
        query += " AND p.status = ?"
        params.append(status_filter)
    if type_filter:
        query += " AND p.property_type = ?"
        params.append(type_filter)
    if search:
        query += " AND (p.property_id LIKE ? OR p.owner_name LIKE ? OR p.address LIKE ? OR u.name LIKE ? OR u.email LIKE ? OR u.mobile LIKE ?)"
        like_term = f"%{search}%"
        params.extend([like_term] * 6)

    query += " ORDER BY p.created_at DESC"
    properties = query_db(query, params)

    return render_template(
        'manage_properties.html',
        properties=properties,
        ward_filter=ward_filter,
        status_filter=status_filter,
        type_filter=type_filter,
        search=search
    )


@app.route('/admin/property/<int:id>/status', methods=['POST'])
@admin_required
def admin_update_property_status(id):
    new_status = request.form.get('status', '').strip()
    remarks = request.form.get('remarks', '').strip()
    generate_bill = request.form.get('generate_bill') == 'yes'

    prop = query_db("SELECT * FROM properties WHERE id = ?", (id,), one=True)
    if not prop:
        flash("Property record not found.", "danger")
        return redirect(url_for('admin_manage_properties'))

    if new_status not in ['APPROVED', 'REJECTED', 'PENDING']:
        flash("Invalid status selection.", "danger")
        return redirect(url_for('admin_manage_properties'))

    execute_db("UPDATE properties SET status = ?, admin_remarks = ? WHERE id = ?", (new_status, remarks, id))

    if new_status == 'APPROVED' and generate_bill:
        current_year = f"{datetime.now().year}-{datetime.now().year + 1}"
        existing_bill = query_db(
            "SELECT id FROM tax_bills WHERE property_id = ? AND assessment_year = ?",
            (prop['property_id'], current_year),
            one=True
        )
        if not existing_bill:
            calc = calculate_property_tax(prop['property_type'], prop['area_sqft'], prop['floors'])
            bill_num = generate_bill_number()
            due_date = f"{datetime.now().year}-12-31"
            execute_db('''
                INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'UNPAID')
            ''', (bill_num, prop['property_id'], current_year, calc['base_tax'], calc['cess_amount'], calc['total_tax'], due_date))
            flash(f"Property approved and Bill {bill_num} generated for {current_year}!", "success")
        else:
            flash("Property approved. A bill for this assessment year already exists.", "info")
    else:
        status_msg = "approved" if new_status == 'APPROVED' else ("rejected" if new_status == 'REJECTED' else "set to pending")
        flash(f"Property {prop['property_id']} has been {status_msg}.", "success" if new_status == 'APPROVED' else "warning")

    return redirect(url_for('admin_manage_properties'))


@app.route('/admin/bills')
@admin_required
def admin_manage_bills():
    ward_filter = request.args.get('ward', '').strip()
    status_filter = request.args.get('status', '').strip()
    year_filter = request.args.get('year', '').strip()
    search = request.args.get('search', '').strip()

    query = '''
        SELECT b.*, p.owner_name, p.ward, p.property_type, p.address, u.name as citizen_name
        FROM tax_bills b
        JOIN properties p ON b.property_id = p.property_id
        JOIN users u ON p.user_id = u.id
        WHERE 1=1
    '''
    params = []

    if ward_filter:
        try:
            query += " AND p.ward = ?"
            params.append(int(ward_filter))
        except ValueError:
            ward_filter = ''
    if status_filter:
        query += " AND b.status = ?"
        params.append(status_filter)
    if year_filter:
        query += " AND b.assessment_year = ?"
        params.append(year_filter)
    if search:
        query += " AND (b.bill_number LIKE ? OR b.property_id LIKE ? OR p.owner_name LIKE ? OR u.name LIKE ?)"
        like_term = f"%{search}%"
        params.extend([like_term] * 4)

    query += " ORDER BY b.created_at DESC"
    bills = query_db(query, params)

    approved_props = query_db("SELECT property_id, owner_name, ward, property_type FROM properties WHERE status = 'APPROVED' ORDER BY property_id")
    years = query_db("SELECT DISTINCT assessment_year FROM tax_bills ORDER BY assessment_year DESC")

    return render_template(
        'manage_bills.html',
        bills=bills,
        approved_props=approved_props,
        years=[y['assessment_year'] for y in years],
        ward_filter=ward_filter,
        status_filter=status_filter,
        year_filter=year_filter,
        search=search
    )


@app.route('/admin/bill/generate', methods=['POST'])
@admin_required
def admin_generate_bill():
    generation_type = request.form.get('generation_type', 'single')
    assessment_year = request.form.get('assessment_year', f"{datetime.now().year}-{datetime.now().year + 1}").strip()
    due_date = request.form.get('due_date', f"{datetime.now().year}-12-31").strip()

    if not assessment_year or not due_date:
        flash("Assessment year and due date are required.", "danger")
        return redirect(url_for('admin_manage_bills'))

    if generation_type == 'batch':
        approved_properties = query_db("SELECT * FROM properties WHERE status = 'APPROVED'")
        count = 0
        for prop in approved_properties:
            exists = query_db(
                "SELECT id FROM tax_bills WHERE property_id = ? AND assessment_year = ?",
                (prop['property_id'], assessment_year),
                one=True
            )
            if not exists:
                calc = calculate_property_tax(prop['property_type'], prop['area_sqft'], prop['floors'])
                bill_num = generate_bill_number()
                execute_db('''
                    INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'UNPAID')
                ''', (bill_num, prop['property_id'], assessment_year, calc['base_tax'], calc['cess_amount'], calc['total_tax'], due_date))
                count += 1
        flash(f"Batch Bill Generation Completed: {count} new bills created for assessment year {assessment_year}.", "success")
        return redirect(url_for('admin_manage_bills'))

    property_id = request.form.get('property_id', '').strip()
    prop = query_db("SELECT * FROM properties WHERE property_id = ? AND status = 'APPROVED'", (property_id,), one=True)
    if not prop:
        flash("Property not found or is not approved.", "danger")
        return redirect(url_for('admin_manage_bills'))

    exists = query_db(
        "SELECT id FROM tax_bills WHERE property_id = ? AND assessment_year = ?",
        (property_id, assessment_year),
        one=True
    )
    if exists:
        flash(f"A bill for property {property_id} for assessment year {assessment_year} already exists.", "warning")
        return redirect(url_for('admin_manage_bills'))

    calc = calculate_property_tax(prop['property_type'], prop['area_sqft'], prop['floors'])
    bill_num = generate_bill_number()
    execute_db('''
        INSERT INTO tax_bills (bill_number, property_id, assessment_year, base_tax, cess_amount, total_amount, due_date, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'UNPAID')
    ''', (bill_num, property_id, assessment_year, calc['base_tax'], calc['cess_amount'], calc['total_tax'], due_date))

    flash(f"Bill {bill_num} successfully generated for property {property_id}!", "success")
    return redirect(url_for('admin_manage_bills'))


# ==========================================
# FEATURE 11: REPORTS AND ANALYTICS
# ==========================================

@app.route('/admin/reports')
@admin_required
def admin_reports():
    ward_filter = request.args.get('ward', '').strip()
    search = request.args.get('search', '').strip()

    total_collected = query_db("SELECT COALESCE(SUM(amount), 0) as total FROM payments WHERE status = 'SUCCESS'", one=True)['total']
    total_pending = query_db("SELECT COALESCE(SUM(total_amount), 0) as total FROM tax_bills WHERE status = 'UNPAID'", one=True)['total']
    total_billed = query_db("SELECT COALESCE(SUM(total_amount), 0) as total FROM tax_bills", one=True)['total']

    paid_properties_count = query_db('''
        SELECT COUNT(DISTINCT property_id) as count
        FROM tax_bills
        WHERE status = 'PAID' AND property_id NOT IN (
            SELECT property_id FROM tax_bills WHERE status = 'UNPAID'
        )
    ''', one=True)['count']

    unpaid_properties_count = query_db('''
        SELECT COUNT(DISTINCT property_id) as count
        FROM tax_bills
        WHERE status = 'UNPAID'
    ''', one=True)['count']

    total_billed_properties = query_db("SELECT COUNT(DISTINCT property_id) as count FROM tax_bills", one=True)['count']
    compliance_pct = round((paid_properties_count / total_billed_properties * 100), 1) if total_billed_properties > 0 else 0.0

    ward_rows = query_db('''
        SELECT
            p.ward,
            COUNT(DISTINCT p.property_id) as total_props,
            COALESCE(SUM(b.total_amount), 0) as total_demand,
            COALESCE(SUM(CASE WHEN b.status = 'PAID' THEN b.total_amount ELSE 0 END), 0) as collected,
            COALESCE(SUM(CASE WHEN b.status = 'UNPAID' THEN b.total_amount ELSE 0 END), 0) as pending
        FROM properties p
        LEFT JOIN tax_bills b ON p.property_id = b.property_id
        GROUP BY p.ward
        ORDER BY p.ward ASC
    ''')

    monthly_rows = query_db('''
        SELECT
            strftime('%Y-%m', payment_date) as month_year,
            COUNT(*) as transactions_count,
            SUM(amount) as total_amount
        FROM payments
        WHERE status = 'SUCCESS'
        GROUP BY month_year
        ORDER BY month_year DESC
        LIMIT 12
    ''')

    type_stats = query_db('''
        SELECT
            p.property_type,
            COUNT(DISTINCT p.property_id) as prop_count,
            COALESCE(SUM(CASE WHEN b.status = 'PAID' THEN b.total_amount ELSE 0 END), 0) as collected,
            COALESCE(SUM(CASE WHEN b.status = 'UNPAID' THEN b.total_amount ELSE 0 END), 0) as pending
        FROM properties p
        LEFT JOIN tax_bills b ON p.property_id = b.property_id
        GROUP BY p.property_type
    ''')

    # Filterable Payment History for Admin Audit
    pay_query = '''
        SELECT pay.*, u.name as citizen_name, u.mobile as citizen_mobile,
               p.ward, p.property_type, b.bill_number, b.assessment_year
        FROM payments pay
        JOIN users u ON pay.user_id = u.id
        JOIN properties p ON pay.property_id = p.property_id
        JOIN tax_bills b ON pay.bill_id = b.id
        WHERE 1=1
    '''
    pay_params = []
    if ward_filter:
        try:
            pay_query += " AND p.ward = ?"
            pay_params.append(int(ward_filter))
        except ValueError:
            ward_filter = ''
    if search:
        pay_query += " AND (pay.transaction_id LIKE ? OR pay.receipt_number LIKE ? OR pay.property_id LIKE ? OR u.name LIKE ?)"
        like_term = f"%{search}%"
        pay_params.extend([like_term] * 4)

    pay_query += " ORDER BY pay.payment_date DESC"
    all_payments = query_db(pay_query, pay_params)

    return render_template(
        'reports.html',
        total_collected=total_collected,
        total_pending=total_pending,
        total_billed=total_billed,
        paid_properties_count=paid_properties_count,
        unpaid_properties_count=unpaid_properties_count,
        total_billed_properties=total_billed_properties,
        compliance_pct=compliance_pct,
        ward_rows=ward_rows,
        monthly_rows=monthly_rows,
        type_stats=type_stats,
        all_payments=all_payments,
        ward_filter=ward_filter,
        search=search
    )


@app.route('/admin/export/csv/<report_type>')
@admin_required
def export_csv(report_type):
    """Generate properly escaped CSV reports for Panchayat audit records."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    filename = f"housetax_{report_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    if report_type == 'collection':
        writer.writerow(["Payment Date", "Receipt Number", "Transaction ID", "Property ID", "Citizen Name", "Amount (INR)", "Payment Method", "Status"])
        rows = query_db('''
            SELECT pay.payment_date, pay.receipt_number, pay.transaction_id, pay.property_id,
                   u.name, pay.amount, pay.payment_method, pay.status
            FROM payments pay
            JOIN users u ON pay.user_id = u.id
            ORDER BY pay.payment_date DESC
        ''')
        for r in rows:
            writer.writerow([r["payment_date"], r["receipt_number"], r["transaction_id"], r["property_id"], r["name"], r["amount"], r["payment_method"], r["status"]])

    elif report_type == 'unpaid':
        writer.writerow(["Bill Number", "Property ID", "Owner Name", "Ward", "Address", "Assessment Year", "Amount Due (INR)", "Due Date", "Status"])
        rows = query_db('''
            SELECT b.bill_number, b.property_id, p.owner_name, p.ward, p.address, b.assessment_year, b.total_amount, b.due_date, b.status
            FROM tax_bills b
            JOIN properties p ON b.property_id = p.property_id
            WHERE b.status = 'UNPAID'
            ORDER BY p.ward ASC, b.due_date ASC
        ''')
        for r in rows:
            writer.writerow([r["bill_number"], r["property_id"], r["owner_name"], r["ward"], r["address"], r["assessment_year"], r["total_amount"], r["due_date"], r["status"]])

    elif report_type == 'properties':
        writer.writerow(["Property ID", "Owner Name", "Citizen Name", "Contact Mobile", "Ward", "Type", "Area (SqFt)", "Floors", "Ownership", "Status", "Created At"])
        rows = query_db('''
            SELECT p.property_id, p.owner_name, u.name, u.mobile, p.ward, p.property_type, p.area_sqft, p.floors, p.ownership_type, p.status, p.created_at
            FROM properties p
            JOIN users u ON p.user_id = u.id
            ORDER BY p.ward ASC, p.property_id ASC
        ''')
        for r in rows:
            writer.writerow([r["property_id"], r["owner_name"], r["name"], r["mobile"], r["ward"], r["property_type"], r["area_sqft"], r["floors"], r["ownership_type"], r["status"], r["created_at"]])

    else:
        flash("Invalid report type specified.", "danger")
        return redirect(url_for('admin_reports'))

    response = make_response(buffer.getvalue())
    response.headers["Content-Disposition"] = f"attachment; filename={filename}"
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    return response


# ==========================================
# ADMIN SETTINGS (CONFIGURABLE DEMO TAX RATES)
# ==========================================

@app.route('/admin/settings', methods=['GET', 'POST'])
@admin_required
def admin_settings():
    if request.method == 'POST':
        try:
            res_rate = float(request.form.get('res_rate', 1.50))
            res_mult = float(request.form.get('res_floor_mult', 1.15))
            res_cess = float(request.form.get('res_cess', 5.0))

            comm_rate = float(request.form.get('comm_rate', 3.50))
            comm_mult = float(request.form.get('comm_floor_mult', 1.25))
            comm_cess = float(request.form.get('comm_cess', 8.0))

            if res_rate <= 0 or comm_rate <= 0:
                raise ValueError("Base rates per sq.ft must be greater than zero.")
            if res_mult < 1.0 or comm_mult < 1.0:
                raise ValueError("Floor multiplier must be at least 1.0.")
            if res_cess < 0 or res_cess > 50 or comm_cess < 0 or comm_cess > 50:
                raise ValueError("Cess percentage must be between 0% and 50%.")
        except ValueError as e:
            flash(f"Invalid rate configuration: {e}", "danger")
            return redirect(url_for('admin_settings'))

        execute_db('''
            UPDATE tax_rates
            SET rate_per_sqft = ?, floor_multiplier = ?, cess_percentage = ?, updated_at = CURRENT_TIMESTAMP
            WHERE property_type = 'Residential'
        ''', (res_rate, res_mult, res_cess))

        execute_db('''
            UPDATE tax_rates
            SET rate_per_sqft = ?, floor_multiplier = ?, cess_percentage = ?, updated_at = CURRENT_TIMESTAMP
            WHERE property_type = 'Commercial'
        ''', (comm_rate, comm_mult, comm_cess))

        flash("Demo tax calculation rates updated successfully!", "success")
        return redirect(url_for('admin_settings'))

    rates = query_db("SELECT * FROM tax_rates")
    return render_template('settings.html', rates=rates)


# ==========================================
# DEMO RESET ACTION FOR PROJECT EVALUATION
# ==========================================

@app.route('/admin/reset-demo-data', methods=['POST'])
@admin_required
def reset_demo_data():
    """Reset all tables back to clean demonstration sample data."""
    try:
        db = get_db()
        db.execute("DROP TABLE IF EXISTS payment_receipts")
        db.execute("DROP TABLE IF EXISTS payments")
        db.execute("DROP TABLE IF EXISTS tax_bills")
        db.execute("DROP TABLE IF EXISTS properties")
        db.execute("DROP TABLE IF EXISTS tax_rates")
        db.execute("DROP TABLE IF EXISTS admin_accounts")
        db.execute("DROP TABLE IF EXISTS users")
        db.commit()
        init_db()
        flash("Database has been reset with default demonstration data!", "success")
    except Exception as e:
        flash(f"Error resetting database: {str(e)}", "danger")
    return redirect(url_for('admin_dashboard'))


# Initialize database tables on startup/import
with app.app_context():
    init_db()


def get_network_ip():
    """Detects local LAN IP to allow other laptops/phones on same Wi-Fi to connect."""
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'


if __name__ == '__main__':
    local_ip = get_network_ip()
    port = int(os.environ.get('PORT', 5000))
    print("=" * 65)
    print("  HouseTax – Digital Property Tax Management System")
    print("=" * 65)
    print(f"  * This Laptop:     http://127.0.0.1:{port}")
    if local_ip != '127.0.0.1':
        print(f"  * Any Other Laptop: http://{local_ip}:{port}")
        print("    (When connected to the same Wi-Fi or Mobile Hotspot)")
    print("-" * 65)
    print("  Demo Logins:")
    print("  - Admin:   admin@housetax.gov.in / admin123")
    print("  - Citizen: rajesh@example.com / user123")
    print("=" * 65)
    app.run(debug=True, host='0.0.0.0', port=port)
