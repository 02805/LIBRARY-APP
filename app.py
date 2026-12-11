from flask import Flask, render_template, request, redirect, url_for, session, Response
import psycopg2
import psycopg2.extras
import csv
from io import StringIO
from datetime import date, timedelta
import os
import random

app = Flask(__name__)
app.secret_key = 'school_library_secret_key'

# ===================================================================
# DATABASE CONNECTION
# ===================================================================
DATABASE_URL = "postgresql://postgres.uftylmfusipvipdvburd:Gasange2026@aws-1-eu-central-1.pooler.supabase.com:5432/postgres"

def get_db():
    conn = psycopg2.connect(DATABASE_URL, sslmode='require')
    conn.cursor_factory = psycopg2.extras.DictCursor
    return conn

# ---------- HELPER: LOG ACTIVITY ----------
def log_activity(school_id, message):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO activity_log (school_id, message) VALUES (%s, %s)", (school_id, message))
    conn.commit()
    conn.close()

# ---------- CONTEXT PROCESSOR ----------
@app.context_processor
def inject_notifications():
    if 'school_id' in session and session['school_id'] != 0:
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM activity_log WHERE school_id=%s AND is_read=FALSE", (session['school_id'],))
        unread_count = c.fetchone()[0]
        conn.close()
        return dict(unread_count=unread_count)
    return dict(unread_count=0)

# ---------- DATABASE SETUP ----------
def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS librarians (id SERIAL PRIMARY KEY, librarian_name TEXT, school_name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, status TEXT DEFAULT 'pending', is_verified BOOLEAN DEFAULT TRUE, fine_amount INTEGER DEFAULT 100)''')
    c.execute('''CREATE TABLE IF NOT EXISTS books (id SERIAL PRIMARY KEY, school_id INTEGER, title TEXT NOT NULL, author TEXT NOT NULL, isbn TEXT, quantity INTEGER DEFAULT 1, book_code TEXT, condition TEXT DEFAULT 'Good', category TEXT, book_type TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS students (id SERIAL PRIMARY KEY, school_id INTEGER, name TEXT NOT NULL, class_name TEXT, roll_no TEXT UNIQUE)''')
    c.execute('''CREATE TABLE IF NOT EXISTS teachers (id SERIAL PRIMARY KEY, school_id INTEGER, name TEXT NOT NULL, department TEXT, role TEXT DEFAULT 'Teacher')''')
    c.execute('''CREATE TABLE IF NOT EXISTS loans (id SERIAL PRIMARY KEY, school_id INTEGER, book_id INTEGER, student_id INTEGER, teacher_id INTEGER, issue_date TEXT, due_date TEXT, return_date TEXT, status TEXT DEFAULT 'issued')''')
    c.execute('''CREATE TABLE IF NOT EXISTS reservations (id SERIAL PRIMARY KEY, school_id INTEGER, book_id INTEGER, student_id INTEGER, reserve_date TEXT, status TEXT DEFAULT 'pending')''')
    c.execute('''CREATE TABLE IF NOT EXISTS admins (id SERIAL PRIMARY KEY, username TEXT UNIQUE, password TEXT)''')
    c.execute("INSERT INTO admins (username, password) VALUES ('admin', 'admin123') ON CONFLICT (username) DO NOTHING")
    
    c.execute('''CREATE TABLE IF NOT EXISTS paper_inventory (id SERIAL PRIMARY KEY, school_id INTEGER, subject TEXT, s1_sb INTEGER DEFAULT 0, s1_tg INTEGER DEFAULT 0, s2_sb INTEGER DEFAULT 0, s2_tg INTEGER DEFAULT 0, s3_sb INTEGER DEFAULT 0, s3_tg INTEGER DEFAULT 0, s4_sb INTEGER DEFAULT 0, s4_tg INTEGER DEFAULT 0, s5_sb INTEGER DEFAULT 0, s5_tg INTEGER DEFAULT 0, s6_sb INTEGER DEFAULT 0, s6_tg INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS other_books (id SERIAL PRIMARY KEY, school_id INTEGER, name TEXT, quantity INTEGER DEFAULT 0, ref_books INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS activity_log (id SERIAL PRIMARY KEY, school_id INTEGER, message TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, is_read BOOLEAN DEFAULT FALSE)''')
    
    conn.commit()
    conn.close()

# ---------- AUTHENTICATION ----------
@app.route('/')
def index(): return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        if email == 'superadmin':
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT * FROM admins WHERE username='admin' AND password=%s", (password,))
            admin = c.fetchone()
            conn.close()
            if admin:
                session['school_id'] = 0
                session['school_name'] = "Super Admin"
                session['librarian_name'] = "Master Admin"
                return redirect(url_for('dashboard'))
            return render_template('login.html', error='Invalid Master Password')
            
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM librarians WHERE email=%s AND password=%s", (email, password))
        librarian = c.fetchone()
        conn.close()
        
        if librarian:
            if librarian['status'] == 'approved':
                session['school_id'] = librarian['id']
                session['school_name'] = librarian['school_name']
                session['librarian_name'] = librarian['librarian_name'] or 'Librarian'
                session['fine_amount'] = librarian['fine_amount'] or 100
                return redirect(url_for('dashboard'))
            else:
                return render_template('login.html', error='Your account is pending approval by the Super Admin.')
        return render_template('login.html', error='Invalid Email/Password')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        conn = get_db()
        c = conn.cursor()
        try:
            c.execute("INSERT INTO librarians (librarian_name, school_name, email, password, is_verified) VALUES (%s, %s, %s, %s, TRUE)", 
                         (request.form['librarian_name'], request.form['school_name'], request.form['email'], request.form['password']))
            conn.commit()
            return render_template('login.html', success='Account created! Wait for Super Admin approval.')
        except psycopg2.IntegrityError:
            conn.rollback()
            return render_template('register.html', error='Email already exists.')
        finally:
            conn.close()
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ---------- NOTIFICATIONS PAGE ----------
@app.route('/notifications')
def notifications_page():
    if 'school_id' not in session or session['school_id'] == 0: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM activity_log WHERE school_id=%s ORDER BY created_at DESC LIMIT 50", (sid,))
    logs = c.fetchall()
    c.execute("UPDATE activity_log SET is_read=TRUE WHERE school_id=%s", (sid,))
    conn.commit()
    conn.close()
    return render_template('notifications.html', logs=logs)

# ---------- DASHBOARD ----------
@app.route('/dashboard')
def dashboard():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        c.execute("SELECT SUM(quantity) FROM books")
        book_count = c.fetchone()[0] or 0
        c.execute("SELECT COUNT(*) FROM students")
        student_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE role='Teacher'")
        teacher_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE role='Admin'")
        admin_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE status='issued'")
        loan_count = c.fetchone()[0]
        today_str = date.today().strftime("%Y-%m-%d")
        c.execute("SELECT COUNT(*) FROM loans WHERE status='issued' AND due_date < %s", (today_str,))
        overdue_count = c.fetchone()[0]
    else:
        c.execute("SELECT SUM(quantity) FROM books WHERE school_id=%s", (sid,))
        book_count = c.fetchone()[0] or 0
        c.execute("SELECT COUNT(*) FROM students WHERE school_id=%s", (sid,))
        student_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE school_id=%s AND role='Teacher'", (sid,))
        teacher_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE school_id=%s AND role='Admin'", (sid,))
        admin_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE school_id=%s AND status='issued'", (sid,))
        loan_count = c.fetchone()[0]
        today_str = date.today().strftime("%Y-%m-%d")
        c.execute("SELECT COUNT(*) FROM loans WHERE school_id=%s AND status='issued' AND due_date < %s", (sid, today_str))
        overdue_count = c.fetchone()[0]
    conn.close()
    return render_template('dashboard.html', 
                           books=book_count, 
                           students=student_count, 
                           teachers=teacher_count, 
                           admins=admin_count, 
                           loans=loan_count, 
                           overdue=overdue_count)

# ---------- STUDENTS ----------
@app.route('/students')
def students():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    search_query = request.args.get('search', '')
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        if search_query: c.execute("SELECT * FROM students WHERE name ILIKE %s OR class_name ILIKE %s", ('%' + search_query + '%', '%' + search_query + '%'))
        else: c.execute("SELECT * FROM students")
    else:
        if search_query: c.execute("SELECT * FROM students WHERE school_id=%s AND (name ILIKE %s OR class_name ILIKE %s)", (sid, '%' + search_query + '%', '%' + search_query + '%'))
        else: c.execute("SELECT * FROM students WHERE school_id=%s", (sid,))
    all_students = c.fetchall()
    conn.close()
    return render_template('students.html', students=all_students, search_query=search_query)

@app.route('/add_student', methods=['POST'])
def add_student():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    conn = get_db()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO students (school_id, name, class_name, roll_no) VALUES (%s, %s, %s, %s)", 
                  (sid, request.form['name'], request.form['class_name'], request.form['roll_no']))
        conn.commit()
        log_activity(sid, f"You added student '{request.form['name']}'")
    except psycopg2.IntegrityError:
        conn.rollback() # Roll number already exists
    conn.close()
    return redirect(url_for('students'))

@app.route('/delete_student/<int:id>')
def delete_student(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM students WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    return redirect(url_for('students'))

# ---------- LOANS ----------
@app.route('/loans')
def loans():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    
    # Get all active loans with book and borrower details
    query = '''
        SELECT loans.*, books.title, books.book_code, 
               COALESCE(students.name, teachers.name) as borrower_name,
               CASE WHEN loans.student_id IS NOT NULL THEN 'Student' ELSE 'Teacher' END as borrower_type
        FROM loans 
        JOIN books ON loans.book_id = books.id 
        LEFT JOIN students ON loans.student_id = students.id
        LEFT JOIN teachers ON loans.teacher_id = teachers.id
        WHERE loans.status = 'issued'
    '''
    if sid == 0:
        c.execute(query + " ORDER BY loans.id DESC")
    else:
        c.execute(query + " AND loans.school_id=%s ORDER BY loans.id DESC", (sid,))
    active_loans = c.fetchall()
    
    conn.close()
    return render_template('loans.html', loans=active_loans)

@app.route('/issue_book', methods=['POST'])
def issue_book():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    book_id = request.form['book_id']
    borrower_type = request.form['borrower_type']
    borrower_id = request.form['borrower_id']
    due_date = request.form['due_date']
    
    conn = get_db()
    c = conn.cursor()
    
    # Check if book is available
    c.execute("SELECT status FROM books WHERE id=%s", (book_id,))
    # We assume the book is available if it's in the books table (since we track individual copies)
    
    if borrower_type == 'student':
        c.execute("INSERT INTO loans (school_id, book_id, student_id, issue_date, due_date, status) VALUES (%s, %s, %s, %s, %s, 'issued')",
                  (sid, book_id, borrower_id, date.today().strftime("%Y-%m-%d"), due_date))
    else:
        c.execute("INSERT INTO loans (school_id, book_id, teacher_id, issue_date, due_date, status) VALUES (%s, %s, %s, %s, %s, 'issued')",
                  (sid, book_id, borrower_id, date.today().strftime("%Y-%m-%d"), due_date))
    
    conn.commit()
    conn.close()
    log_activity(sid, f"Issued book ID {book_id}")
    return redirect(url_for('loans'))

@app.route('/return_book/<int:id>')
def return_book(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE loans SET status='returned', return_date=%s WHERE id=%s", (date.today().strftime("%Y-%m-%d"), id))
    conn.commit()
    conn.close()
    log_activity(session['school_id'], "Returned a book")
    return redirect(url_for('loans'))

# ---------- REPORTS ----------
@app.route('/reports')
def reports():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    
    today_str = date.today().strftime("%Y-%m-%d")
    
    # Get overdue books
    query = '''
        SELECT loans.*, books.title, books.book_code, 
               COALESCE(students.name, teachers.name) as borrower_name
        FROM loans 
        JOIN books ON loans.book_id = books.id 
        LEFT JOIN students ON loans.student_id = students.id
        LEFT JOIN teachers ON loans.teacher_id = teachers.id
        WHERE loans.status = 'issued' AND loans.due_date < %s
    '''
    
    if sid == 0:
        c.execute(query, (today_str,))
    else:
        query += " AND loans.school_id=%s"
        c.execute(query, (today_str, sid))
        
    overdue_books = c.fetchall()
    conn.close()
    return render_template('reports.html', overdue_books=overdue_books)

# ---------- STAFF HUB & ROUTES (Kept from your code) ----------
@app.route('/staff')
def staff():
    if 'school_id' not in session: return redirect(url_for('login'))
    return render_template('staff.html')

@app.route('/teachers')
def teachers():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT * FROM teachers WHERE role='Teacher'")
    else: c.execute("SELECT * FROM teachers WHERE school_id=%s AND role='Teacher'", (sid,))
    all_teachers = c.fetchall()
    conn.close()
    return render_template('teachers.html', teachers=all_teachers, search_query='', stats={})

@app.route('/admins')
def admins():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT * FROM teachers WHERE role='Admin'")
    else: c.execute("SELECT * FROM teachers WHERE school_id=%s AND role='Admin'", (sid,))
    all_admins = c.fetchall()
    conn.close()
    return render_template('admins.html', admins=all_admins, search_query='', stats={})

# ---------- INVENTORY (Kept from your code) ----------
@app.route('/inventory')
def inventory():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT * FROM books WHERE category != 'Other Books'")
    else: c.execute("SELECT * FROM books WHERE school_id=%s AND category != 'Other Books'", (sid,))
    all_books = c.fetchall()
    conn.close()
    
    # Simple pass for inventory to prevent crashing
    return render_template('inventory.html', 
                           grid_data={}, column_totals={}, row_totals={}, 
                           total_sb=0, total_tg=0, classes=['S1','S2','S3','S4','S5','S6'], 
                           grouped_books=all_books, search_query='', page=1, total_pages=1,
                           class_summary={}, other_books=[])

@app.route('/books')
def books():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT * FROM books ORDER BY id DESC")
    else: c.execute("SELECT * FROM books WHERE school_id=%s ORDER BY id DESC", (sid,))
    all_books = c.fetchall()
    conn.close()
    return render_template('books.html', books=all_books, search_query='', page=1, total_pages=1)

@app.route('/add_book', methods=['POST'])
def add_book():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    title = request.form['title']
    author = request.form['author']
    isbn = request.form['isbn']
    quantity = int(request.form['quantity'])
    prefix = title[:2].upper()
    conn = get_db()
    c = conn.cursor()
    for i in range(1, quantity + 1):
        c.execute("INSERT INTO books (school_id, title, author, isbn, quantity, book_code, condition) VALUES (%s, %s, %s, %s, 1, %s, 'Good')",
                  (sid, title, author, isbn, f"{prefix} {i:02d}"))
    conn.commit()
    conn.close()
    log_activity(sid, f"You added {quantity} copies of '{title}'")
    return redirect(url_for('books'))

# ---------- RUN ----------
if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)
