from flask import Flask, render_template, redirect, request, session
import mysql.connector
from functools import wraps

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

# Session check decorator
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated_function

# ==================== ROUTES ====================

@app.route('/')
def home():
    if 'user' not in session:
        return redirect('/login')
    return render_template('home.html')

# ==================== LOGIN/LOGOUT ====================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        if not username or not password:
            return render_template('login.html', error="Username and password required!")

        conn = get_db_connection()
        if not conn:
            return render_template('login.html', error="Database connection error!")

        cursor = conn.cursor()
        try:
            cursor.execute("SELECT * FROM Admin WHERE username=%s AND password=%s", (username, password))
            user = cursor.fetchone()

            if user:
                session['user'] = username
                cursor.close()
                conn.close()
                return redirect('/')
            else:
                cursor.close()
                conn.close()
                return render_template('login.html', error="Invalid credentials!")
        except mysql.connector.Error as err:
            cursor.close()
            conn.close()
            return render_template('login.html', error="Database error!")

    return render_template('login.html', error=None)

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect('/login')

# ==================== MEDICINE OPERATIONS ====================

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
            DATEDIFF(expiry_date, CURDATE()) AS days_left 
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

@app.route('/add')
@login_required
def add_form():
    return render_template('add_medicine.html')

@app.route('/add_medicine', methods=['POST'])
@login_required
def add_medicine():
    name = request.form.get('name', '').strip()
    category = request.form.get('category', '').strip()
    price = request.form.get('price', '0')
    quantity = request.form.get('quantity', '0')
    expiry = request.form.get('expiry', '')

    if not name or not category or not price or not quantity or not expiry:
        return render_template('add_medicine.html', error="All fields are required!")

    conn = get_db_connection()
    if not conn:
        return render_template('add_medicine.html', error="Database connection error!")

    cursor = conn.cursor()
    try:
        query = """
        INSERT INTO Medicine (name, category, price, quantity, expiry_date)
        VALUES (%s, %s, %s, %s, %s)
        """
        cursor.execute(query, (name, category, price, quantity, expiry))
        conn.commit()
        cursor.close()
        conn.close()
        return redirect('/medicines')
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return render_template('add_medicine.html', error="Error adding medicine!")

@app.route('/edit/<int:id>')
@login_required
def edit_medicine(id):
    conn = get_db_connection()
    if not conn:
        return redirect('/medicines')

    cursor = conn.cursor()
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

@app.route('/update_medicine/<int:id>', methods=['POST'])
@login_required
def update_medicine(id):
    name = request.form.get('name', '').strip()
    category = request.form.get('category', '').strip()
    price = request.form.get('price', '0')
    quantity = request.form.get('quantity', '0')
    expiry = request.form.get('expiry', '')

    if not name or not category or not price or not quantity or not expiry:
        return redirect(f'/edit/{id}')

    conn = get_db_connection()
    if not conn:
        return redirect(f'/edit/{id}')

    cursor = conn.cursor()
    try:
        query = """
        UPDATE Medicine 
        SET name=%s, category=%s, price=%s, quantity=%s, expiry_date=%s
        WHERE med_id=%s
        """
        cursor.execute(query, (name, category, price, quantity, expiry, id))
        conn.commit()
        cursor.close()
        conn.close()
        return redirect('/medicines')
    except mysql.connector.Error as err:
        cursor.close()
        conn.close()
        return redirect(f'/edit/{id}')

@app.route('/delete/<int:id>')
@login_required
def delete_medicine(id):
    conn = get_db_connection()
    if not conn:
        return redirect('/medicines')

    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Medicine WHERE med_id = %s", (id,))
        conn.commit()
        cursor.close()
        conn.close()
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

# ==================== SEARCH ====================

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
            DATEDIFF(expiry_date, CURDATE()) AS days_left 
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

# ==================== BILLING ====================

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
            cursor.execute("SELECT price, quantity FROM Medicine WHERE med_id=%s", (med_id,))
            result = cursor.fetchone()

            if not result:
                cursor.close()
                conn.close()
                return render_template('bill.html', error="Medicine not found!")

            price, available_qty = result

            if available_qty < quantity:
                cursor.close()
                conn.close()
                return render_template('bill.html', error="Insufficient stock!")

            total = price * quantity

            # Insert bill
            cursor.execute(
                "INSERT INTO Bill (med_id, quantity, total_price, bill_date) VALUES (%s, %s, %s, CURDATE())",
                (med_id, quantity, total)
            )

            # Update stock
            cursor.execute(
                "UPDATE Medicine SET quantity = quantity - %s WHERE med_id=%s",
                (quantity, med_id)
            )

            conn.commit()
            cursor.close()
            conn.close()

            return render_template('bill.html', success=True, total=total, quantity=quantity, price=price)
        except mysql.connector.Error as err:
            cursor.close()
            conn.close()
            return render_template('bill.html', error="Error generating bill!")

    return render_template('bill.html', error=None, success=False)

if __name__ == "__main__":
    app.run(debug=True)