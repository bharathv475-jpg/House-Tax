# HouseTax – Digital Property Tax Management System

An E-Governance web application developed for Gram Panchayats and municipal administrations to digitize property tax assessment, online billing, simulated payment processing, and digital receipt generation.

Designed for a **Second-Year Engineering College Project Demonstration & Viva**.

---

## 🌟 Key Project Highlights

- **Modern Government Portal Styling:** Navy blue (`#0a2540`), crisp white, and light green (`#10b981`) aesthetic with official emblems, badges, and responsive layouts.
- **Dual Role-Based System:** Distinct workflows for **Citizens (Homeowners)** and **Panchayat Administrators**.
- **Interactive Tax Calculator:** Computes base tax, floor factor multipliers, and sanitation cess in real-time.
- **Official Printable Documents:** Formatted Tax Bills and Digital Receipts with `@media print` support, official Panchayat seals, and watermarks.
- **Safe Payment Simulation Sandbox:** Simulates UPI, Debit/Credit Card, and Net Banking payments without requiring real payment gateways or real credentials. Includes both **Successful** and **Failed** simulation demonstration modes.
- **Executive Analytics & Reports:** Interactive Chart.js visualizations for revenue vs. arrears, ward-level collection tables, compliance rates, and downloadable CSV reports.
- **Pre-Loaded Demonstration Data:** Comes out-of-the-box with pre-seeded citizens, properties, bills, and receipts so the project can be demonstrated immediately.

---

## 🛠️ Technology Stack

| Component | Technology | Purpose |
| :--- | :--- | :--- |
| **Backend** | Python 3 (Flask) | Lightweight, beginner-friendly web server & routing |
| **Database** | SQLite 3 (`database.db`) | Relational database with foreign key integrity |
| **Frontend** | HTML5, CSS3, JavaScript | Modern, accessible, fully responsive UI (no complex frameworks) |
| **Templating** | Jinja2 | Dynamic server-side rendering and layouts |
| **Icons & Fonts** | Font Awesome 6.5, Plus Jakarta Sans | Modern government typography and visual icons |
| **Data Analytics** | Chart.js 4.x | Interactive doughnut, bar, and pie charts |

---

## 📁 Project Structure

```text
HouseTax/
│
├── app.py                      # Main Flask application, routes, and DB initialization
├── database.db                 # SQLite database file (auto-generated on launch)
├── requirements.txt            # Python dependencies (Flask, Werkzeug, Jinja2)
├── README.md                   # Complete documentation and setup guide
│
├── templates/                  # Jinja2 HTML templates
│   ├── base.html               # Base layout, navbar, top-strip, and footer
│   ├── index.html              # Public homepage with benefits & quick lookup
│   ├── register.html           # Citizen registration form
│   ├── login.html              # Citizen login with demo credentials
│   ├── citizen_dashboard.html  # Citizen metrics, pending dues, recent receipts
│   ├── property_register.html  # House registration form (Form HT-01)
│   ├── my_properties.html      # Citizen's registered house directory
│   ├── tax_calculator.html     # Interactive live house tax calculator
│   ├── tax_bill.html           # Printable official tax demand bill
│   ├── payment.html            # Online payment simulation sandbox (UPI/Card/NetBanking)
│   ├── receipt.html            # Printable verified digital payment receipt
│   ├── payment_history.html    # Citizen payment records & pending dues
│   ├── admin_login.html        # Secure administrator login
│   ├── admin_dashboard.html    # Admin console with KPI cards & visual charts
│   ├── manage_properties.html  # Admin property verification & approval
│   ├── manage_bills.html       # Single & batch tax bill generation
│   ├── reports.html            # Analytics dashboard & CSV exports
│   └── settings.html           # Admin tax rate policy configuration
│
└── static/
    ├── css/
    │   └── style.css           # Custom government-style responsive stylesheet
    ├── js/
    │   └── script.js           # Client-side calculator, modal & print logic
    └── images/                 # Static assets directory
```

---

## 🚀 Quick Setup & Installation

### Step 1: Open Terminal / PowerShell
Navigate to the project directory:
```bash
cd "c:\Users\Dell\Desktop\House tax"
```

### Step 2: Install Required Dependencies
Ensure Python 3 is installed, then run:
```bash
pip install -r requirements.txt
```

### Step 3: Launch the Application
Run the Flask application:
```bash
python app.py
```

### Step 4: Open in Web Browser
Navigate to:
```text
http://127.0.0.1:5000
```
*(The database and demo accounts are automatically initialized on the first run!)*

---

## 🔑 Demonstration Accounts (Pre-Loaded in SQLite)

| Role | Email | Password | Access Details |
| :--- | :--- | :--- | :--- |
| **Panchayat Admin** | `admin@housetax.gov.in` | `admin123` | Full administrative console, bill generation, CSV reports |
| **Citizen (Homeowner 1)** | `rajesh@example.com` | `user123` | Has 2 approved houses, 1 paid bill, 1 unpaid bill |
| **Citizen (Homeowner 2)** | `priya@example.com` | `user123` | Has 1 approved house with 1 unpaid bill |
| **Citizen (Homeowner 3)** | `amit@example.com` | `user123` | Has 1 house pending admin verification |

> **Pro Tip for Demo:** Both the Citizen and Admin login pages feature one-click **"Auto-Fill"** buttons to enter sample credentials instantly!

---

## 📐 Mathematical Tax Assessment Formula

The property tax is calculated dynamically using configurable demo parameters stored in the database:

$$\text{Floor Factor} = 1.0 + (\text{Floors} - 1) \times (\text{Floor Multiplier} - 1.0)$$

$$\text{Base Tax} = \text{Built-up Area (Sq.Ft)} \times \text{Base Rate per Sq.Ft} \times \text{Floor Factor}$$

$$\text{Sanitation Cess} = \text{Base Tax} \times \left(\frac{\text{Cess Percentage}}{100}\right)$$

$$\text{Total Annual Tax} = \text{Base Tax} + \text{Sanitation Cess}$$

### Default Configurable Demo Rates
- **Residential:** ₹ 1.50 / sq.ft | Floor Multiplier: 1.15 | Cess: 5.0%
- **Commercial:** ₹ 3.50 / sq.ft | Floor Multiplier: 1.25 | Cess: 8.0%

*(These rates can be customized in real-time from the **Admin > Tax Rates** settings panel).*

---

## 📊 Payment Compliance Formula

$$\text{Payment Compliance (\%)} = \left(\frac{\text{Number of Properties with Paid Tax}}{\text{Number of Properties with Issued Bills}}\right) \times 100$$

---

## 🎯 Step-by-Step Viva Demonstration Walkthrough

1. **Homepage (`/`):**
   - Point out the official government top-strip, hero banner, citizen services, and the **Quick Property Tax Status** search tool (search `HT-2026-W03-1001`).
2. **Interactive Calculator (`/calculator`):**
   - Adjust the built-up area and number of floors to show live reactive computation.
   - Point out the demo disclaimer.
3. **Citizen Experience (`/login`):**
   - Log in with `rajesh@example.com` / `user123`.
   - View the Citizen Dashboard with financial metric cards.
   - Click **"Pay Now"** on an unpaid bill (`/payment/BILL-2026-1003`).
   - Demonstrate the UPI / Card simulation tabs and click **"Pay Now (Simulate Success)"**.
   - Show the generated **Digital Receipt** (`/receipt/RCP-...`) with verified stamp and click **Print**.
   - Show the **Payment History** table with all receipts.
4. **Registering a New House (`/property/register`):**
   - Register a new house in Ward 4. An official ID (e.g. `HT-2026-W04-XXXX`) is auto-generated in `PENDING` state.
5. **Administrator Experience (`/admin/login`):**
   - Log in with `admin@housetax.gov.in` / `admin123`.
   - Review pending registrations on the Admin Dashboard.
   - Click **"Approve & Bill"** to approve the property and automatically generate its annual tax bill.
   - Navigate to **Reports & Analytics (`/admin/reports`)** to showcase the Ward collection table and compliance percentage.
   - Click **"Export Collections (CSV)"** to show real CSV file generation.
   - Open **Tax Rates Settings (`/admin/settings`)**, change the rate, and show how the calculator immediately updates!
6. **Payment Failure Demonstration:**
   - From any unpaid bill, click **"Test Scenario: Simulate Payment Failure"** to show simulated bank timeout handling and audit logging.

---

## 🔒 Security & Best Practices

- **Password Hashing:** Passwords are never stored in plain text; hashed using PBKDF2 via Werkzeug.
- **SQL Injection Prevention:** 100% of queries use parameterized prepared statements (`?` placeholders).
- **Session Protection:** Role-based access decorators (`@login_required` and `@admin_required`).
- **Data Isolation:** Citizens can only view and pay bills for properties registered under their own account.
- **Zero Real Credentials Collected:** Explicit disclaimer banners and simulation safeguards.

---

## 📜 License
Developed for educational purposes and Gram Panchayat E-Governance digitalization studies.
