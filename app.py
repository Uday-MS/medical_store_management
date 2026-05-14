from flask import Flask, render_template, redirect, request, session, jsonify, url_for, flash
import mysql.connector
from functools import wraps
from datetime import datetime

app = Flask(__name__)
app.secret_key = "secret123"

# Database connection
def get_db_connection():
    try:
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="udayms0623",
            database="medical_store"
        )
        return conn
    except mysql.connector.Error as err:
        print(f"Database connection error: {err}")
        return None

# ==================== DECORATORS ====================

# Session check decorator (preserved from original)
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated_function

# Admin-only decorator
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            return redirect('/login')
        if session.get('role') != 'admin':
            flash('Access denied. Admin privileges required.', 'error')
            return redirect('/employee/dashboard')
        return f(*args, **kwargs)
    return decorated_function

# Employee-only decorator
def employee_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            return redirect('/login')
        if session.get('role') != 'employee':
            return redirect('/admin/dashboard')
        return f(*args, **kwargs)
    return decorated_function

# ==================== HELPERS ====================

def log_inventory_action(cursor, med_id, action, qty_change, old_qty, new_qty, user, notes=''):
    """Log inventory changes for audit trail"""
    try:
        cursor.execute(
            "INSERT INTO inventory_log (med_id, action, quantity_change, old_quantity, new_quantity, performed_by, notes) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (med_id, action, qty_change, old_qty, new_qty, user, notes)
        )
    except Exception as e:
        print(f"Logging error: {e}")

# ==================== ROUTES ====================

@app.route('/')
def home():
    if 'user' not in session:
        return redirect('/login')
    # Redirect to role-specific dashboard
    if session.get('role') == 'admin':
        return redirect('/admin/dashboard')
    else:
        return redirect('/employee/dashboard')

# ==================== LOGIN/LOGOUT ====================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        login_role = request.form.get('login_role', 'admin').strip()

        if not username or not password:
            return render_template('login.html', error="Username and password required!", selected_role=login_role)

        conn = get_db_connection()
        if not conn:
            return render_template('login.html', error="Database connection error!", selected_role=login_role)

        cursor = conn.cursor()
        try:
            cursor.execute("SELECT id, username, role, full_name FROM Admin WHERE username=%s AND password=%s", (username, password))
            user = cursor.fetchone()

            if user:
                user_role = user[2] if user[2] else 'admin'
                # Strict role validation: selected tab must match actual role
                if user_role != login_role:
                    cursor.close()
                    conn.close()
                    return render_template('login.html', error="Invalid credentials for this role!", selected_role=login_role)

                session['user'] = user[1]
                session['user_id'] = user[0]
                session['role'] = user_role
                session['full_name'] = user[3] if user[3] else user[1]
                cursor.close()
                conn.close()
                # Redirect based on role
                if session['role'] == 'admin':
                    return redirect('/admin/dashboard')
                else:
                    return redirect('/employee/dashboard')
            else:
                cursor.close()
                conn.close()
                return render_template('login.html', error="Invalid credentials!", selected_role=login_role)
        except mysql.connector.Error as err:
            cursor.close()
            conn.close()
            return render_template('login.html', error="Database error!", selected_role=login_role)

    return render_template('login.html', error=None)

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

# ==================== ADMIN DASHBOARD ====================

@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    conn = get_db_connection()
    if not conn:
        return render_template('admin_dashboard.html', stats={})

    cursor = conn.cursor()
    stats = {}
    try:
        # Total medicines
        cursor.execute("SELECT COUNT(*) FROM Medicine")
        stats['total_medicines'] = cursor.fetchone()[0]

        # Total stock units
        cursor.execute("SELECT COALESCE(SUM(quantity), 0) FROM Medicine")
        stats['total_stock'] = cursor.fetchone()[0]

        # Low stock items
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE quantity < threshold_quantity")
        stats['low_stock'] = cursor.fetchone()[0]

        # Expired medicines
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date < CURDATE()")
        stats['expired'] = cursor.fetchone()[0]

        # Expiring soon (within 30 days)
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 30 DAY)")
        stats['expiring_soon'] = cursor.fetchone()[0]

        # Total employees
        cursor.execute("SELECT COUNT(*) FROM Admin WHERE role='employee'")
        stats['total_employees'] = cursor.fetchone()[0]

        # Today's sales
        cursor.execute("SELECT COALESCE(SUM(total_price), 0), COUNT(*) FROM Bill WHERE bill_date = CURDATE()")
        today_sales = cursor.fetchone()
        stats['today_revenue'] = float(today_sales[0])
        stats['today_bills'] = today_sales[1]

        # Total revenue
        cursor.execute("SELECT COALESCE(SUM(total_price), 0) FROM Bill")
        stats['total_revenue'] = float(cursor.fetchone()[0])

        # Recent bills (last 5)
        cursor.execute("""
            SELECT b.bill_id, m.name, b.quantity, b.total_price, b.bill_date, b.billed_by
            FROM Bill b
            LEFT JOIN Medicine m ON b.med_id = m.med_id
            ORDER BY b.bill_id DESC LIMIT 5
        """)
        stats['recent_bills'] = cursor.fetchall()

        # Low stock medicines (for alerts)
        cursor.execute("""
            SELECT med_id, name, quantity, threshold_quantity
            FROM Medicine
            WHERE quantity < threshold_quantity
            ORDER BY quantity ASC LIMIT 10
        """)
        stats['low_stock_items'] = cursor.fetchall()

        # Categories breakdown
        cursor.execute("SELECT category, COUNT(*) FROM Medicine GROUP BY category ORDER BY COUNT(*) DESC LIMIT 5")
        stats['categories'] = cursor.fetchall()

        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        print(f"Dashboard error: {err}")
        cursor.close()
        conn.close()

    return render_template('admin_dashboard.html', stats=stats)

# ==================== EMPLOYEE DASHBOARD ====================

@app.route('/employee/dashboard')
@employee_required
def employee_dashboard():
    conn = get_db_connection()
    if not conn:
        return render_template('employee_dashboard.html', stats={})

    cursor = conn.cursor()
    stats = {}
    try:
        # Total medicines
        cursor.execute("SELECT COUNT(*) FROM Medicine")
        stats['total_medicines'] = cursor.fetchone()[0]

        # Available stock
        cursor.execute("SELECT COALESCE(SUM(quantity), 0) FROM Medicine WHERE quantity > 0")
        stats['available_stock'] = cursor.fetchone()[0]

        # Low stock items
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE quantity < threshold_quantity")
        stats['low_stock'] = cursor.fetchone()[0]

        # Today's sales by this employee
        cursor.execute("SELECT COALESCE(SUM(total_price), 0), COUNT(*) FROM Bill WHERE bill_date = CURDATE() AND billed_by = %s", (session.get('user'),))
        today = cursor.fetchone()
        stats['my_today_sales'] = float(today[0])
        stats['my_today_bills'] = today[1]

        # Low stock medicines for quick view
        cursor.execute("""
            SELECT med_id, name, quantity, threshold_quantity
            FROM Medicine
            WHERE quantity < threshold_quantity
            ORDER BY quantity ASC LIMIT 5
        """)
        stats['low_stock_items'] = cursor.fetchall()

        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        print(f"Employee dashboard error: {err}")
        cursor.close()
        conn.close()

    return render_template('employee_dashboard.html', stats=stats)

# ==================== MEDICINE OPERATIONS (PRESERVED + EXTENDED) ====================

@app.route('/medicines')
@login_required
def view_medicines():
    conn = get_db_connection()
    if not conn:
        return render_template('medicines.html', data=[], error="Database connection error!")

    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT med_id, name, category, price, quantity, expiry_date,
            DATEDIFF(expiry_date, CURDATE()) AS days_left,
            threshold_quantity
            FROM Medicine
            ORDER BY med_id DESC
        """)
        data = cursor.fetchall()
        cursor.close()
        conn.close()
        return render_template('medicines.html', data=data, error=None)
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return render_template('medicines.html', data=[], error="Error fetching medicines!")

@app.route('/add', methods=['GET', 'POST'])
@admin_required
def add_form():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        category = request.form.get('category', '').strip()
        price = request.form.get('price', '0')
        quantity = request.form.get('quantity', '0')
        expiry = request.form.get('expiry_date', '') or request.form.get('expiry', '')
        threshold = request.form.get('threshold_quantity', '10') or request.form.get('threshold', '10')

        if not name or not category or not price or not quantity or not expiry:
            return render_template('add_medicine.html', error="All fields are required!")

        conn = get_db_connection()
        if not conn:
            return render_template('add_medicine.html', error="Database connection error!")

        cursor = conn.cursor()
        try:
            query = """
            INSERT INTO Medicine (name, category, price, quantity, expiry_date, threshold_quantity)
            VALUES (%s, %s, %s, %s, %s, %s)
            """
            cursor.execute(query, (name, category, price, quantity, expiry, threshold))
            med_id = cursor.lastrowid
            log_inventory_action(cursor, med_id, 'ADDED', int(quantity), 0, int(quantity), session.get('user'), f'New medicine: {name}')
            conn.commit()
            cursor.close()
            conn.close()
            flash('Medicine added successfully!', 'success')
            return redirect('/medicines')
        except mysql.connector.Error as err:
            cursor.close()
            conn.close()
            return render_template('add_medicine.html', error="Error adding medicine!")

    return render_template('add_medicine.html')

@app.route('/edit/<int:id>', methods=['GET', 'POST'])
@admin_required
def edit_medicine(id):
    conn = get_db_connection()
    if not conn:
        return redirect('/medicines')

    cursor = conn.cursor()

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        category = request.form.get('category', '').strip()
        price = request.form.get('price', '0')
        quantity = request.form.get('quantity', '0')
        expiry = request.form.get('expiry_date', '') or request.form.get('expiry', '')
        threshold = request.form.get('threshold_quantity', '10') or request.form.get('threshold', '10')

        if not name or not category or not price or not quantity or not expiry:
            cursor.close()
            conn.close()
            return redirect(f'/edit/{id}')

        try:
            cursor.execute("SELECT quantity FROM Medicine WHERE med_id=%s", (id,))
            old_qty = cursor.fetchone()[0]
            query = """
            UPDATE Medicine 
            SET name=%s, category=%s, price=%s, quantity=%s, expiry_date=%s, threshold_quantity=%s
            WHERE med_id=%s
            """
            cursor.execute(query, (name, category, price, quantity, expiry, threshold, id))
            log_inventory_action(cursor, id, 'UPDATED', int(quantity)-old_qty, old_qty, int(quantity), session.get('user'), f'Edited: {name}')
            conn.commit()
            cursor.close()
            conn.close()
            flash('Medicine updated successfully!', 'success')
            return redirect('/medicines')
        except mysql.connector.Error as err:
            cursor.close()
            conn.close()
            return redirect(f'/edit/{id}')

    # GET request
    try:
        cursor.execute("SELECT * FROM Medicine WHERE med_id = %s", (id,))
        med = cursor.fetchone()
        cursor.close()
        conn.close()

        if not med:
            return redirect('/medicines')

        return render_template('edit_medicine.html', med=med)
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return redirect('/medicines')

@app.route('/delete/<int:id>')
@admin_required
def delete_medicine(id):
    conn = get_db_connection()
    if not conn:
        return redirect('/medicines')

    cursor = conn.cursor()
    try:
        cursor.execute("SELECT name, quantity FROM Medicine WHERE med_id=%s", (id,))
        med = cursor.fetchone()
        if med:
            log_inventory_action(cursor, id, 'DELETED', -med[1], med[1], 0, session.get('user'), f'Deleted: {med[0]}')
        cursor.execute("DELETE FROM Medicine WHERE med_id = %s", (id,))
        conn.commit()
        cursor.close()
        conn.close()
        flash('Medicine deleted successfully!', 'success')
        return redirect('/medicines')
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return redirect('/medicines')

@app.route('/sell/<int:id>')
@login_required
def sell_medicine(id):
    quantity_sold = 1

    conn = get_db_connection()
    if not conn:
        return redirect('/medicines')

    cursor = conn.cursor()
    try:
        cursor.execute("SELECT quantity FROM Medicine WHERE med_id = %s", (id,))
        result = cursor.fetchone()

        if not result or result[0] < quantity_sold:
            cursor.close()
            conn.close()
            return redirect('/medicines')

        cursor.execute("UPDATE Medicine SET quantity = quantity - %s WHERE med_id = %s", (quantity_sold, id))
        conn.commit()
        cursor.close()
        conn.close()
        return redirect('/medicines')
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return redirect('/medicines')

# ==================== SEARCH (PRESERVED) ====================

@app.route('/search')
@login_required
def search():
    query = request.args.get('query', '').strip()

    if not query:
        return redirect('/medicines')

    conn = get_db_connection()
    if not conn:
        return render_template('medicines.html', data=[], error="Database connection error!")

    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT med_id, name, category, price, quantity, expiry_date,
            DATEDIFF(expiry_date, CURDATE()) AS days_left,
            threshold_quantity
            FROM Medicine
            WHERE name LIKE %s OR category LIKE %s
            ORDER BY med_id DESC
        """, ('%' + query + '%', '%' + query + '%'))
        data = cursor.fetchall()
        cursor.close()
        conn.close()
        return render_template('medicines.html', data=data, search_query=query, error=None)
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return render_template('medicines.html', data=[], error="Error searching medicines!")

# ==================== BILLING (PRESERVED + EXTENDED) ====================

@app.route('/bill', methods=['GET', 'POST'])
@login_required
def bill():
    if request.method == 'POST':
        med_id = request.form.get('med_id', '')
        quantity = request.form.get('quantity', '0')

        if not med_id or not quantity:
            return render_template('bill.html', error="Medicine ID and quantity required!")

        try:
            quantity = int(quantity)
        except ValueError:
            return render_template('bill.html', error="Invalid quantity!")

        conn = get_db_connection()
        if not conn:
            return render_template('bill.html', error="Database connection error!")

        cursor = conn.cursor()
        try:
            # Get medicine details
            cursor.execute("SELECT name, price, quantity FROM Medicine WHERE med_id=%s", (med_id,))
            result = cursor.fetchone()

            if not result:
                cursor.close()
                conn.close()
                return render_template('bill.html', error="Medicine not found!")

            med_name, price, available_qty = result

            if available_qty < quantity:
                cursor.close()
                conn.close()
                return render_template('bill.html', error="Insufficient stock!")

            total = price * quantity

            # Insert bill with billed_by
            cursor.execute(
                "INSERT INTO Bill (med_id, quantity, total_price, bill_date, billed_by) VALUES (%s, %s, %s, CURDATE(), %s)",
                (med_id, quantity, total, session.get('user'))
            )

            # Update stock
            cursor.execute(
                "UPDATE Medicine SET quantity = quantity - %s WHERE med_id=%s",
                (quantity, med_id)
            )

            log_inventory_action(cursor, med_id, 'SOLD', -quantity, available_qty, available_qty-quantity, session.get('user'), f'Billed: {med_name} x{quantity}')
            conn.commit()
            cursor.close()
            conn.close()

            return render_template('bill.html', success=True, total=total, quantity=quantity, price=price, med_name=med_name)
        except mysql.connector.Error as err:
            cursor.close()
            conn.close()
            return render_template('bill.html', error="Error generating bill!")

    return render_template('bill.html', error=None, success=False)

# ==================== EMPLOYEE MANAGEMENT (NEW - ADMIN ONLY) ====================

@app.route('/admin/employees')
@admin_required
def manage_employees():
    conn = get_db_connection()
    if not conn:
        return render_template('manage_employees.html', employees=[], error="Database connection error!")

    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, username, full_name, role, created_at FROM Admin WHERE role='employee' ORDER BY id DESC")
        employees = cursor.fetchall()
        cursor.close()
        conn.close()
        return render_template('manage_employees.html', employees=employees, error=None)
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return render_template('manage_employees.html', employees=[], error="Error fetching employees!")

@app.route('/admin/employees/add', methods=['POST'])
@admin_required
def add_employee():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '').strip()
    full_name = request.form.get('full_name', '').strip()

    if not username or not password or not full_name:
        flash('All fields are required!', 'error')
        return redirect('/admin/employees')

    conn = get_db_connection()
    if not conn:
        flash('Database connection error!', 'error')
        return redirect('/admin/employees')

    cursor = conn.cursor()
    try:
        # Check if username already exists
        cursor.execute("SELECT id FROM Admin WHERE username=%s", (username,))
        if cursor.fetchone():
            cursor.close()
            conn.close()
            flash('Username already exists!', 'error')
            return redirect('/admin/employees')

        cursor.execute(
            "INSERT INTO Admin (username, password, role, full_name) VALUES (%s, %s, 'employee', %s)",
            (username, password, full_name)
        )
        conn.commit()
        cursor.close()
        conn.close()
        flash(f'Employee "{full_name}" added successfully!', 'success')
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        flash('Error adding employee!', 'error')

    return redirect('/admin/employees')

@app.route('/admin/employees/delete/<int:id>')
@admin_required
def delete_employee(id):
    conn = get_db_connection()
    if not conn:
        flash('Database connection error!', 'error')
        return redirect('/admin/employees')

    cursor = conn.cursor()
    try:
        # Prevent deleting admin accounts
        cursor.execute("SELECT role FROM Admin WHERE id=%s", (id,))
        result = cursor.fetchone()
        if not result or result[0] == 'admin':
            cursor.close()
            conn.close()
            flash('Cannot delete admin accounts!', 'error')
            return redirect('/admin/employees')

        cursor.execute("DELETE FROM Admin WHERE id=%s AND role='employee'", (id,))
        conn.commit()
        cursor.close()
        conn.close()
        flash('Employee removed successfully!', 'success')
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        flash('Error removing employee!', 'error')

    return redirect('/admin/employees')

# ==================== BILLING HISTORY (NEW - ADMIN ONLY) ====================

@app.route('/admin/billing-history')
@admin_required
def billing_history():
    conn = get_db_connection()
    if not conn:
        return render_template('billing_history.html', bills=[], error="Database connection error!")

    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT b.bill_id, m.name, m.category, b.quantity, b.total_price, b.bill_date, b.billed_by
            FROM Bill b
            LEFT JOIN Medicine m ON b.med_id = m.med_id
            ORDER BY b.bill_id DESC
        """)
        bills = cursor.fetchall()

        # Summary stats
        cursor.execute("SELECT COALESCE(SUM(total_price), 0), COUNT(*) FROM Bill")
        summary = cursor.fetchone()

        cursor.close()
        conn.close()
        return render_template('billing_history.html', bills=bills, total_revenue=float(summary[0]), total_bills=summary[1], error=None)
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return render_template('billing_history.html', bills=[], error="Error fetching billing history!")

# ==================== LOW STOCK API (NEW) ====================

@app.route('/api/low-stock')
@login_required
def api_low_stock():
    conn = get_db_connection()
    if not conn:
        return jsonify({'error': 'Database connection error'}), 500

    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT med_id, name, category, quantity, threshold_quantity
            FROM Medicine
            WHERE quantity < threshold_quantity
            ORDER BY quantity ASC
        """)
        items = cursor.fetchall()
        cursor.close()
        conn.close()

        result = []
        for item in items:
            result.append({
                'id': item[0],
                'name': item[1],
                'category': item[2],
                'quantity': item[3],
                'threshold': item[4]
            })

        return jsonify({'low_stock': result, 'count': len(result)})
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return jsonify({'error': 'Database error'}), 500

# ==================== ANALYTICS (PHASE 2) ====================

@app.route('/admin/analytics')
@admin_required
def analytics_dashboard():
    conn = get_db_connection()
    if not conn:
        return render_template('analytics.html', data={})
    cursor = conn.cursor()
    data = {}
    try:
        # Daily revenue for last 7 days
        cursor.execute("""
            SELECT bill_date, COALESCE(SUM(total_price),0), COUNT(*)
            FROM Bill WHERE bill_date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
            GROUP BY bill_date ORDER BY bill_date
        """)
        data['daily_revenue'] = [{'date':str(r[0]),'revenue':float(r[1]),'bills':r[2]} for r in cursor.fetchall()]

        # Monthly revenue for last 6 months
        cursor.execute("""
            SELECT DATE_FORMAT(bill_date,'%%Y-%%m') as month, COALESCE(SUM(total_price),0), COUNT(*)
            FROM Bill WHERE bill_date >= DATE_SUB(CURDATE(), INTERVAL 6 MONTH)
            GROUP BY month ORDER BY month
        """)
        data['monthly_revenue'] = [{'month':r[0],'revenue':float(r[1]),'bills':r[2]} for r in cursor.fetchall()]

        # Top selling medicines
        cursor.execute("""
            SELECT m.name, SUM(b.quantity) as total_sold, SUM(b.total_price) as total_rev
            FROM Bill b LEFT JOIN Medicine m ON b.med_id=m.med_id
            GROUP BY b.med_id ORDER BY total_sold DESC LIMIT 5
        """)
        data['top_medicines'] = [{'name':r[0] or 'Deleted','sold':int(r[1]),'revenue':float(r[2])} for r in cursor.fetchall()]

        # Category revenue breakdown
        cursor.execute("""
            SELECT m.category, SUM(b.total_price) as rev
            FROM Bill b LEFT JOIN Medicine m ON b.med_id=m.med_id
            GROUP BY m.category ORDER BY rev DESC LIMIT 6
        """)
        data['category_revenue'] = [{'category':r[0] or 'Other','revenue':float(r[1])} for r in cursor.fetchall()]

        # Top billers (employees)
        cursor.execute("""
            SELECT billed_by, COUNT(*) as bills, SUM(total_price) as rev
            FROM Bill WHERE billed_by IS NOT NULL
            GROUP BY billed_by ORDER BY rev DESC LIMIT 5
        """)
        data['top_billers'] = [{'name':r[0],'bills':r[1],'revenue':float(r[2])} for r in cursor.fetchall()]

        # Expiry overview
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date < CURDATE()")
        data['expired_count'] = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 30 DAY)")
        data['expiring_30'] = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 90 DAY)")
        data['expiring_90'] = cursor.fetchone()[0]

        # Expiry list
        cursor.execute("""
            SELECT med_id, name, category, quantity, expiry_date, DATEDIFF(expiry_date, CURDATE()) as days_left
            FROM Medicine WHERE expiry_date IS NOT NULL
            ORDER BY expiry_date ASC LIMIT 20
        """)
        data['expiry_list'] = cursor.fetchall()

        # Recent inventory logs
        cursor.execute("""
            SELECT l.log_id, m.name, l.action, l.quantity_change, l.old_quantity, l.new_quantity, l.performed_by, l.log_date, l.notes
            FROM inventory_log l LEFT JOIN Medicine m ON l.med_id=m.med_id
            ORDER BY l.log_date DESC LIMIT 15
        """)
        data['inventory_logs'] = cursor.fetchall()

        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        print(f"Analytics error: {err}")
        cursor.close()
        conn.close()
    return render_template('analytics.html', data=data)

@app.route('/api/notifications')
@login_required
def api_notifications():
    conn = get_db_connection()
    if not conn:
        return jsonify({'total':0})
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE quantity < threshold_quantity")
        low = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date < CURDATE()")
        expired = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 30 DAY)")
        expiring = cursor.fetchone()[0]
        cursor.close()
        conn.close()
        return jsonify({'low_stock':low,'expired':expired,'expiring_soon':expiring,'total':low+expired+expiring})
    except:
        cursor.close()
        conn.close()
        return jsonify({'total':0})

@app.route('/api/sales-chart')
@admin_required
def api_sales_chart():
    conn = get_db_connection()
    if not conn:
        return jsonify([])
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT bill_date, COALESCE(SUM(total_price),0)
            FROM Bill WHERE bill_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
            GROUP BY bill_date ORDER BY bill_date
        """)
        result = [{'date':str(r[0]),'revenue':float(r[1])} for r in cursor.fetchall()]
        cursor.close()
        conn.close()
        return jsonify(result)
    except:
        cursor.close()
        conn.close()
        return jsonify([])

# ==================== CONTEXT PROCESSOR ====================

@app.context_processor
def inject_user():
    """Make session data available to all templates"""
    notif_count = 0
    if 'user' in session:
        try:
            conn = get_db_connection()
            if conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM Medicine WHERE quantity < threshold_quantity")
                low = cursor.fetchone()[0]
                cursor.execute("SELECT COUNT(*) FROM Medicine WHERE expiry_date < CURDATE()")
                exp = cursor.fetchone()[0]
                notif_count = low + exp
                cursor.close()
                conn.close()
        except:
            pass
    return {
        'current_user': session.get('user'),
        'current_role': session.get('role'),
        'current_full_name': session.get('full_name'),
        'current_year': datetime.now().year,
        'notification_count': notif_count
    }

if __name__ == "__main__":
    app.run(debug=True)