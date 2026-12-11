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
    return render_template('dashboard.html', books=book_count, students=student_count, teachers=teacher_count, admins=admin_count, loans=loan_count, overdue=overdue_count)

# ---------- STAFF HUB ----------
@app.route('/staff')
def staff():
    if 'school_id' not in session: return redirect(url_for('login'))
    return render_template('staff.html')

# ---------- TEACHERS ----------
@app.route('/teachers')
def teachers():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    search_query = request.args.get('search', '')
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        if search_query: c.execute("SELECT * FROM teachers WHERE role='Teacher' AND (name ILIKE %s OR department ILIKE %s)", ('%' + search_query + '%', '%' + search_query + '%'))
        else: c.execute("SELECT * FROM teachers WHERE role='Teacher'")
    else:
        if search_query: c.execute("SELECT * FROM teachers WHERE school_id=%s AND role='Teacher' AND (name ILIKE %s OR department ILIKE %s)", (sid, '%' + search_query + '%', '%' + search_query + '%'))
        else: c.execute("SELECT * FROM teachers WHERE school_id=%s AND role='Teacher'", (sid,))
    all_teachers = c.fetchall()
    teacher_stats = {}
    for t in all_teachers:
        c.execute("SELECT COUNT(*) FROM loans WHERE teacher_id=%s AND status='issued'", (t['id'],))
        teacher_stats[t['id']] = {'current': c.fetchone()[0]}
    conn.close()
    return render_template('teachers.html', teachers=all_teachers, search_query=search_query, stats=teacher_stats)

@app.route('/add_teacher', methods=['POST'])
def add_teacher():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO teachers (school_id, name, department, role) VALUES (%s, %s, %s, 'Teacher')", (sid, request.form['name'], request.form['department']))
    conn.commit()
    conn.close()
    log_activity(sid, f"You added teacher '{request.form['name']}'")
    return redirect(url_for('teachers'))

# ---------- ADMINISTRATORS ----------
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

# ---------- BOOKS & INVENTORY ----------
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
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO books (school_id, title, author, isbn, quantity, condition) VALUES (%s, %s, %s, %s, %s, 'Good')",
              (sid, request.form['title'], request.form['author'], request.form['isbn'], request.form['quantity']))
    conn.commit()
    conn.close()
    return redirect(url_for('books'))

# ---------- STUDENTS (YOUR NEW GROUPING SYSTEM) ----------
@app.route('/students')
def students():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT DISTINCT class_name FROM students WHERE class_name IS NOT NULL AND class_name != '' ORDER BY class_name")
    else: c.execute("SELECT DISTINCT class_name FROM students WHERE school_id=%s AND class_name IS NOT NULL AND class_name != '' ORDER BY class_name", (sid,))
    classes = [row['class_name'] for row in c.fetchall()]
    conn.close()
    return render_template('students.html', classes=classes)

@app.route('/students/class/<class_name>')
def student_class(class_name):
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    page = request.args.get('page', 1, type=int)
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db()
    c = conn.cursor()
    
    if sid == 0: c.execute("SELECT COUNT(*) FROM students WHERE class_name=%s", (class_name,))
    else: c.execute("SELECT COUNT(*) FROM students WHERE school_id=%s AND class_name=%s", (sid, class_name))
    total_students = c.fetchone()[0]
    total_pages = (total_students + per_page - 1) // per_page
    
    if sid == 0: c.execute("SELECT * FROM students WHERE class_name=%s ORDER BY name LIMIT %s OFFSET %s", (class_name, per_page, offset))
    else: c.execute("SELECT * FROM students WHERE school_id=%s AND class_name=%s ORDER BY name LIMIT %s OFFSET %s", (sid, class_name, per_page, offset))
    class_students = c.fetchall()
    
    history_query = '''SELECT loans.*, books.title, students.name as student_name 
                       FROM loans JOIN books ON loans.book_id = books.id 
                       JOIN students ON loans.student_id = students.id
                       WHERE students.class_name = %s'''
    if sid == 0: c.execute(history_query + " ORDER BY loans.id DESC LIMIT 20", (class_name,))
    else: c.execute(history_query + " AND loans.school_id=%s ORDER BY loans.id DESC LIMIT 20", (class_name, sid))
    history = c.fetchall()
    conn.close()
    return render_template('student_class.html', students=class_students, class_name=class_name, page=page, total_pages=total_pages, history=history)

@app.route('/add_student', methods=['POST'])
def add_student():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    class_name = request.form['class_name']
    conn = get_db()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO students (school_id, name, class_name, roll_no) VALUES (%s, %s, %s, %s)", 
                  (sid, request.form['name'], class_name, request.form['roll_no']))
        conn.commit()
    except psycopg2.IntegrityError: conn.rollback()
    conn.close()
    return redirect(url_for('student_class', class_name=class_name))

@app.route('/delete_student/<int:id>')
def delete_student(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    class_name = request.args.get('class_name')
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM students WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    return redirect(url_for('student_class', class_name=class_name))

@app.route('/students/class/<class_name>/print')
def print_student_class(class_name):
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT * FROM students WHERE class_name=%s ORDER BY name", (class_name,))
    else: c.execute("SELECT * FROM students WHERE school_id=%s AND class_name=%s ORDER BY name", (sid, class_name))
    all_students = c.fetchall()
    conn.close()
    return render_template('print_students.html', students=all_students, class_name=class_name)

# ---------- RUN ----------
if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)
