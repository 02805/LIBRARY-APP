from flask import Flask, render_template, request, redirect, url_for, session, Response
import psycopg2
import psycopg2.extras
import csv
from io import StringIO
from datetime import date, timedelta
import os
import random
import os
import random
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from io import BytesIO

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
    c.execute('''CREATE TABLE IF NOT EXISTS teachers (id SERIAL PRIMARY KEY, school_id INTEGER, name TEXT NOT NULL, department TEXT)''')
    c.execute("ALTER TABLE teachers ADD COLUMN IF NOT EXISTS role TEXT DEFAULT 'teacher'")
    c.execute("UPDATE teachers SET role='teacher' WHERE role IS NULL OR role=''")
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
                return redirect(url_for('admin_dashboard'))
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
    if 'school_id' not in session:
        return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    today_str = date.today().strftime("%Y-%m-%d")

    if sid == 0:
        c.execute("SELECT SUM(quantity) FROM books")
        book_count = c.fetchone()[0] or 0
        c.execute("SELECT COUNT(*) FROM students")
        student_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE role='admin'")
        admin_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE role!='admin' OR role IS NULL OR role=''")
        teacher_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE status='issued'")
        loan_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE status='issued' AND due_date < %s", (today_str,))
        overdue_count = c.fetchone()[0]
    else:
        c.execute("SELECT SUM(quantity) FROM books WHERE school_id=%s", (sid,))
        book_count = c.fetchone()[0] or 0
        c.execute("SELECT COUNT(*) FROM students WHERE school_id=%s", (sid,))
        student_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE school_id=%s AND role='admin'", (sid,))
        admin_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE school_id=%s AND (role!='admin' OR role IS NULL OR role='')", (sid,))
        teacher_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE school_id=%s AND status='issued'", (sid,))
        loan_count = c.fetchone()[0]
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
# ---------- BOOKS ----------
@app.route('/books')
def books():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    search_query = request.args.get('search', '')
    page = request.args.get('page', 1, type=int)
    per_page = 15
    offset = (page - 1) * per_page
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        if search_query: c.execute("SELECT COUNT(*) FROM books WHERE title ILIKE %s OR author ILIKE %s", ('%' + search_query + '%', '%' + search_query + '%'))
        else: c.execute("SELECT COUNT(*) FROM books")
    else:
        if search_query: c.execute("SELECT COUNT(*) FROM books WHERE school_id=%s AND (title ILIKE %s OR author ILIKE %s)", (sid, '%' + search_query + '%', '%' + search_query + '%'))
        else: c.execute("SELECT COUNT(*) FROM books WHERE school_id=%s", (sid,))
    total_books = c.fetchone()[0]
    total_pages = (total_books + per_page - 1) // per_page
    if sid == 0:
        if search_query: c.execute("SELECT * FROM books WHERE title ILIKE %s OR author ILIKE %s ORDER BY id DESC LIMIT %s OFFSET %s", ('%' + search_query + '%', '%' + search_query + '%', per_page, offset))
        else: c.execute("SELECT * FROM books ORDER BY id DESC LIMIT %s OFFSET %s", (per_page, offset))
    else:
        if search_query: c.execute("SELECT * FROM books WHERE school_id=%s AND (title ILIKE %s OR author ILIKE %s) ORDER BY id DESC LIMIT %s OFFSET %s", (sid, '%' + search_query + '%', '%' + search_query + '%', per_page, offset))
        else: c.execute("SELECT * FROM books WHERE school_id=%s ORDER BY id DESC LIMIT %s OFFSET %s", (sid, per_page, offset))
    all_books = c.fetchall()
    conn.close()
    return render_template('books.html', books=all_books, search_query=search_query, page=page, total_pages=total_pages)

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

@app.route('/edit_book/<int:id>', methods=['GET', 'POST'])
def edit_book(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    if request.method == 'POST':
        c.execute("UPDATE books SET title=%s, author=%s, isbn=%s, quantity=%s, book_code=%s, condition=%s, category=%s, book_type=%s WHERE id=%s",
                     (request.form['title'], request.form['author'], request.form['isbn'], request.form['quantity'], request.form.get('book_code', ''), request.form.get('condition', ''), request.form.get('category', ''), request.form.get('book_type', ''), id))
        conn.commit()
        conn.close()
        return redirect(url_for('books'))
    c.execute("SELECT * FROM books WHERE id=%s", (id,))
    book = c.fetchone()
    conn.close()
    return render_template('edit_book.html', book=book)

@app.route('/manage_copies')
def manage_copies():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    title = request.args.get('title')
    category = request.args.get('category')
    book_type = request.args.get('book_type')
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT * FROM books WHERE title=%s AND category=%s AND book_type=%s ORDER BY book_code ASC", (title, category, book_type))
    else: c.execute("SELECT * FROM books WHERE school_id=%s AND title=%s AND category=%s AND book_type=%s ORDER BY book_code ASC", (sid, title, category, book_type))
    copies = c.fetchall()
    conn.close()
    return render_template('manage_copies.html', copies=copies, title=title, category=category, book_type=book_type)

@app.route('/mark_lost/<int:id>')
def mark_lost(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    title = request.args.get('title')
    category = request.args.get('category')
    book_type = request.args.get('book_type')
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT book_code FROM books WHERE id=%s", (id,))
    code = c.fetchone()['book_code']
    c.execute("DELETE FROM books WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    log_activity(session['school_id'], f"You marked '{title}' ({code}) as LOST")
    return redirect(url_for('manage_copies', title=title, category=category, book_type=book_type))

@app.route('/edit_group', methods=['GET', 'POST'])
def edit_group():
    if 'school_id' not in session: return redirect(url_for('login'))
    title = request.args.get('title')
    category = request.args.get('category')
    book_type = request.args.get('book_type')
    conn = get_db()
    c = conn.cursor()
    if request.method == 'POST':
        new_qty = int(request.form['quantity'])
        new_title = request.form['title']
        new_author = request.form['author']
        new_category = request.form['category']
        new_book_type = request.form['book_type']
        c.execute("SELECT id, book_code FROM books WHERE title=%s AND category=%s AND book_type=%s ORDER BY id ASC", (title, category, book_type))
        current_books = c.fetchall()
        current_count = len(current_books)
        c.execute("UPDATE books SET title=%s, author=%s, category=%s, book_type=%s WHERE title=%s AND category=%s AND book_type=%s", 
                  (new_title, new_author, new_category, new_book_type, title, category, book_type))
        if new_qty > current_count:
            diff = new_qty - current_count
            prefix = new_title[:2].upper()
            last_code_num = 0
            for b in current_books:
                if b['book_code']:
                    try:
                        num = int(b['book_code'].split(' ')[1])
                        if num > last_code_num: last_code_num = num
                    except: pass
            for i in range(1, diff + 1):
                new_code = f"{prefix} {last_code_num + i:02d}"
                c.execute("INSERT INTO books (school_id, title, author, category, book_type, quantity, book_code, condition) VALUES (%s, %s, %s, %s, %s, 1, %s, 'Good')",
                          (session['school_id'], new_title, new_author, new_category, new_book_type, new_code))
        elif new_qty < current_count:
            diff = current_count - new_qty
            books_to_delete = current_books[-diff:]
            for b in books_to_delete:
                c.execute("DELETE FROM books WHERE id=%s", (b['id'],))
        conn.commit()
        conn.close()
        return redirect(url_for('inventory'))
    c.execute("SELECT * FROM books WHERE title=%s AND category=%s AND book_type=%s LIMIT 1", (title, category, book_type))
    book = c.fetchone()
    c.execute("SELECT COUNT(*) FROM books WHERE title=%s AND category=%s AND book_type=%s", (title, category, book_type))
    total_qty = c.fetchone()[0]
    conn.close()
    return render_template('edit_group.html', book=book, total_qty=total_qty, title=title, category=category, book_type=book_type)

@app.route('/delete_group', methods=['POST'])
def delete_group():
    if 'school_id' not in session: return redirect(url_for('login'))
    title = request.form['title']
    category = request.form['category']
    book_type = request.form['book_type']
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM books WHERE title=%s AND category=%s AND book_type=%s", (title, category, book_type))
    conn.commit()
    conn.close()
    log_activity(session['school_id'], f"You deleted ALL copies of '{title}'")
    return redirect(url_for('inventory'))

@app.route('/inventory')
def inventory():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    search_query = request.args.get('search', '')
    page = request.args.get('page', 1, type=int)
    per_page = 15
    offset = (page - 1) * per_page
    conn = get_db()
    c = conn.cursor()
    
    # Fetch all books for grid, excluding Other Books
    if sid == 0: c.execute("SELECT * FROM books WHERE category != 'Other Books'")
    else: c.execute("SELECT * FROM books WHERE school_id=%s AND category != 'Other Books'", (sid,))
    all_books = c.fetchall()
    
    # Fetch other books (readers, dictionaries, etc) for the summary
    if sid == 0: c.execute("SELECT * FROM other_books")
    else: c.execute("SELECT * FROM other_books WHERE school_id=%s", (sid,))
    other_books_data = c.fetchall()
    
    classes = ['S1', 'S2', 'S3', 'S4', 'S5', 'S6']
    grid_data = {}
    class_summary = {cls: {'SB': 0, 'TG': 0} for cls in classes} # Summary per class
    
    for b in all_books:
        title_upper = b['title'].upper()
        raw_cat = b['category'].strip().title() if b['category'] and b['category'].strip() else "OTHER"
        if raw_cat.endswith('s') and not raw_cat.endswith('ss'):
            raw_cat = raw_cat[:-1]
        category = raw_cat
        if category == "OTHER":
            if " FOR " in title_upper: category = title_upper.split(" FOR ")[0].strip().title()
            elif " AND " in title_upper: category = title_upper.split(" AND ")[0].strip().title()
            else: category = title_upper.split()[0].title()
        btype = 'SB'
        if b['book_type'] and 'TG' in b['book_type'].upper(): btype = 'TG'
        elif "TEACHER" in title_upper or "TG" in title_upper: btype = 'TG'
        matched_class = "Other"
        for i in range(1, 7):
            if f"S{i}" in title_upper or f"SENIOR {i}" in title_upper or f"SENIOR {['ZERO','ONE','TWO','THREE','FOUR','FIVE','SIX'][i]}" in title_upper:
                matched_class = f"S{i}"
                break
        qty = b['quantity']
        if category not in grid_data: grid_data[category] = {}
        if matched_class not in grid_data[category]: grid_data[category][matched_class] = {'SB': 0, 'TG': 0}
        grid_data[category][matched_class][btype] += qty
        
        # Add to class summary (if it's a valid class S1-S6)
        if matched_class in class_summary:
            class_summary[matched_class][btype] += qty
            
    column_totals = {}
    for cls in classes + ['Other']: column_totals[cls] = {'SB': 0, 'TG': 0}
    row_totals = {}
    total_sb_grand = 0
    total_tg_grand = 0
    for cat, cls_data in grid_data.items():
        row_totals[cat] = {'SB': 0, 'TG': 0}
        for cls, type_data in cls_data.items():
            column_totals[cls]['SB'] += type_data['SB']
            column_totals[cls]['TG'] += type_data['TG']
            row_totals[cat]['SB'] += type_data['SB']
            row_totals[cat]['TG'] += type_data['TG']
            total_sb_grand += type_data['SB']
            total_tg_grand += type_data['TG']
            
    # Pagination for Manage Books
    if sid == 0:
        base_query = "SELECT MIN(id) as id, title, author, isbn, category, book_type, SUM(quantity) as quantity FROM books WHERE category != 'Other Books'"
        count_query = "SELECT COUNT(*) FROM (SELECT DISTINCT title, author, isbn, category, book_type FROM books WHERE category != 'Other Books') as grouped"
    else:
        base_query = "SELECT MIN(id) as id, title, author, isbn, category, book_type, SUM(quantity) as quantity FROM books WHERE school_id=%s AND category != 'Other Books'"
        count_query = "SELECT COUNT(*) FROM (SELECT DISTINCT title, author, isbn, category, book_type FROM books WHERE school_id=%s AND category != 'Other Books') as grouped"
    if search_query:
        if sid == 0:
            base_query += " AND (title ILIKE %s OR category ILIKE %s OR book_type ILIKE %s)"
            count_query = "SELECT COUNT(*) FROM (SELECT DISTINCT title, author, isbn, category, book_type FROM books WHERE (title ILIKE %s OR category ILIKE %s OR book_type ILIKE %s) AND category != 'Other Books') as grouped"
            params = ('%' + search_query + '%', '%' + search_query + '%', '%' + search_query + '%')
        else:
            base_query += " AND (title ILIKE %s OR category ILIKE %s OR book_type ILIKE %s)"
            count_query = "SELECT COUNT(*) FROM (SELECT DISTINCT title, author, isbn, category, book_type FROM books WHERE school_id=%s AND (title ILIKE %s OR category ILIKE %s OR book_type ILIKE %s) AND category != 'Other Books') as grouped"
            params = (sid, '%' + search_query + '%', '%' + search_query + '%', '%' + search_query + '%')
    else:
        params = () if sid == 0 else (sid,)

    c.execute(count_query, params)
    total_items = c.fetchone()[0]
    total_pages = (total_items + per_page - 1) // per_page

    base_query += " GROUP BY title, author, isbn, category, book_type ORDER BY title LIMIT %s OFFSET %s"
    c.execute(base_query, params + (per_page, offset))
    grouped_books = c.fetchall()
    
    conn.close()
    return render_template('inventory.html', 
                           grid_data=grid_data, column_totals=column_totals, row_totals=row_totals, 
                           total_sb=total_sb_grand, total_tg=total_tg_grand, classes=classes, 
                           grouped_books=grouped_books, search_query=search_query, page=page, total_pages=total_pages,
                           class_summary=class_summary, other_books=other_books_data)

@app.route('/delete_book/<int:id>')
def delete_book(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM books WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    return redirect(url_for('books'))

@app.route('/delete_all_books')
def delete_all_books():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("DELETE FROM books")
    else: c.execute("DELETE FROM books WHERE school_id=%s", (sid,))
    conn.commit()
    conn.close()
    log_activity(sid, "You deleted ALL books in the system")
    return redirect(url_for('books'))

# ... (The rest of the routes remain exactly the same: export_books, students, teachers, loans, reservations, import_data, reports, profile, paper_inventory)

# ---------- STUDENTS ----------
@app.route('/students')
def students():
    if 'school_id' not in session:
        return redirect(url_for('login'))
    sid = session['school_id']
    search_query = request.args.get('search', '').strip()

    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        c.execute("SELECT class_name, COUNT(*) as count FROM students "
                  "GROUP BY class_name ORDER BY class_name")
    else:
        c.execute("SELECT class_name, COUNT(*) as count FROM students "
                  "WHERE school_id=%s GROUP BY class_name ORDER BY class_name", (sid,))
    classes = c.fetchall()
    conn.close()
    return render_template('students.html', classes=classes, search_query=search_query)

@app.route('/students/<class_name>')
def class_students(class_name):
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    page = request.args.get('page', 1, type=int)
    per_page = 15
    offset = (page - 1) * per_page
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT COUNT(*) FROM students WHERE class_name=%s", (class_name,))
    else: c.execute("SELECT COUNT(*) FROM students WHERE school_id=%s AND class_name=%s", (sid, class_name))
    total_students = c.fetchone()[0]
    total_pages = (total_students + per_page - 1) // per_page
    if sid == 0: c.execute("SELECT * FROM students WHERE class_name=%s ORDER BY name LIMIT %s OFFSET %s", (class_name, per_page, offset))
    else: c.execute("SELECT * FROM students WHERE school_id=%s AND class_name=%s ORDER BY name LIMIT %s OFFSET %s", (sid, class_name, per_page, offset))
    students_list = c.fetchall()
    if sid == 0:
        c.execute('''SELECT loans.id, loans.issue_date, loans.due_date, loans.status, books.title, books.book_code, students.name as student_name
            FROM loans JOIN books ON loans.book_id = books.id JOIN students ON loans.student_id = students.id
            WHERE students.class_name=%s ORDER BY loans.id DESC''', (class_name,))
    else:
        c.execute('''SELECT loans.id, loans.issue_date, loans.due_date, loans.status, books.title, books.book_code, students.name as student_name
            FROM loans JOIN books ON loans.book_id = books.id JOIN students ON loans.student_id = students.id
            WHERE loans.school_id=%s AND students.class_name=%s ORDER BY loans.id DESC''', (sid, class_name))
    class_loans = c.fetchall()
    conn.close()
    return render_template('class_students.html', class_name=class_name, students=students_list, class_loans=class_loans, page=page, total_pages=total_pages)

@app.route('/add_student/<class_name>', methods=['POST'])
def add_student_class(class_name):
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    conn = get_db()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO students (school_id, name, class_name, roll_no) VALUES (%s, %s, %s, %s)", (sid, request.form['name'], class_name, request.form['roll_no']))
        conn.commit()
    except psycopg2.IntegrityError: conn.rollback()
    conn.close()
    log_activity(sid, f"You added student '{request.form['name']}' to {class_name}")
    return redirect(url_for('class_students', class_name=class_name))

@app.route('/edit_student/<int:id>', methods=['GET', 'POST'])
def edit_student(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    if request.method == 'POST':
        c.execute("UPDATE students SET name=%s, class_name=%s, roll_no=%s WHERE id=%s", (request.form['name'], request.form['class_name'], request.form['roll_no'], id))
        conn.commit()
        class_name = request.form['class_name']
        conn.close()
        return redirect(url_for('class_students', class_name=class_name))
    c.execute("SELECT * FROM students WHERE id=%s", (id,))
    student = c.fetchone()
    conn.close()
    return render_template('edit_student.html', student=student)

@app.route('/delete_student/<int:id>/<class_name>')
def delete_student(id, class_name):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM loans WHERE student_id=%s AND status='issued'", (id,))
    active_loan = c.fetchone()
    if not active_loan:
        c.execute("DELETE FROM students WHERE id=%s", (id,))
        conn.commit()
    conn.close()
    return redirect(url_for('class_students', class_name=class_name))

@app.route('/delete_all_students')
def delete_all_students():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("DELETE FROM students")
    else: c.execute("DELETE FROM students WHERE school_id=%s", (sid,))
    conn.commit()
    conn.close()
    log_activity(sid, "You deleted ALL students in the system")
    return redirect(url_for('students'))

@app.route('/delete_class_students/<class_name>')
def delete_class_students(class_name):
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("DELETE FROM students WHERE class_name=%s", (class_name,))
    else: c.execute("DELETE FROM students WHERE school_id=%s AND class_name=%s", (sid, class_name))
    conn.commit()
    conn.close()
    log_activity(sid, f"You deleted ALL students in {class_name}")
    return redirect(url_for('students'))

@app.route('/export_students')
def export_students():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT * FROM students ORDER BY class_name, name")
    else: c.execute("SELECT * FROM students WHERE school_id=%s ORDER BY class_name, name", (sid,))
    students = c.fetchall()
    conn.close()
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Name', 'Class', 'Roll No'])
    for s in students:
        cw.writerow([s['name'], s['class_name'], s['roll_no']])
    return Response(si.getvalue(), mimetype="text/csv", headers={"Content-Disposition":"attachment;filename=students_list.csv"})

@app.route('/export_class_history/<class_name>')
def export_class_history(class_name):
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        c.execute('''SELECT students.name, students.roll_no, books.title, books.book_code, loans.issue_date, loans.due_date, loans.status 
                     FROM loans JOIN books ON loans.book_id = books.id JOIN students ON loans.student_id = students.id 
                     WHERE students.class_name=%s ORDER BY loans.id DESC''', (class_name,))
    else:
        c.execute('''SELECT students.name, students.roll_no, books.title, books.book_code, loans.issue_date, loans.due_date, loans.status 
                     FROM loans JOIN books ON loans.book_id = books.id JOIN students ON loans.student_id = students.id 
                     WHERE loans.school_id=%s AND students.class_name=%s ORDER BY loans.id DESC''', (sid, class_name))
    history = c.fetchall()
    conn.close()
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Student Name', 'Roll No', 'Book Title', 'Book Code', 'Issue Date', 'Due Date', 'Status'])
    for row in history:
        cw.writerow([row['name'], row['roll_no'], row['title'], row['book_code'] or '-', row['issue_date'], row['due_date'], row['status']])
    return Response(si.getvalue(), mimetype="text/csv", headers={"Content-Disposition":f"attachment;filename={class_name}_history.csv"})


# ---------- TEACHERS ----------
@app.route('/teachers')
def teachers():
    if 'school_id' not in session:
        return redirect(url_for('login'))
    sid = session['school_id']
    tab = request.args.get('tab', 'teacher')
    search_query = request.args.get('search', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = 15
    offset = (page - 1) * per_page
    role = 'admin' if tab == 'admin' else 'teacher'

    conn = get_db()
    c = conn.cursor()
    if role == 'admin':
        where = "WHERE role='admin'"
        params = []
    else:
        where = "WHERE (role!='admin' OR role IS NULL)"
        params = []
    if sid != 0:
        where += " AND (school_id=%s OR school_id IS NULL)"
        params.append(sid)
    if search_query:
        where += " AND (name ILIKE %s OR department ILIKE %s)"
        params += ['%' + search_query + '%', '%' + search_query + '%']
        


    c.execute(f"SELECT COUNT(*) FROM teachers {where}", tuple(params))
    total = c.fetchone()[0]
    total_pages = max(1, (total + per_page - 1) // per_page)

    c.execute(f"SELECT * FROM teachers {where} ORDER BY name LIMIT %s OFFSET %s",
              tuple(params) + (per_page, offset))
    all_teachers = c.fetchall()

    stats = {}
    for t in all_teachers:
        c.execute("SELECT COUNT(*) FROM loans WHERE teacher_id=%s AND status='issued'", (t['id'],))
        cur = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE teacher_id=%s", (t['id'],))
        tot = c.fetchone()[0]
        stats[t['id']] = {'current': cur, 'total': tot}

    conn.close()
    return render_template('staff.html', teachers=all_teachers, stats=stats,
                           search_query=search_query, tab=tab,
                           page=page, total_pages=total_pages)

@app.route('/add_teacher', methods=['POST'])
def add_teacher():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    role = request.form.get('role', 'teacher')
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO teachers (school_id, name, department, role) VALUES (%s, %s, %s, %s)",
              (sid, request.form['name'], request.form.get('department', ''), role))
    conn.commit()
    conn.close()
    log_activity(sid, f"You added {'administrator' if role=='admin' else 'teacher'} '{request.form['name']}'")
    return redirect(url_for('teachers', tab=role))


@app.route('/edit_teacher/<int:id>', methods=['GET', 'POST'])
def edit_teacher(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    if request.method == 'POST':
        c.execute("UPDATE teachers SET name=%s, department=%s, role=%s WHERE id=%s",
                  (request.form['name'], request.form['department'],
                   request.form.get('role', 'teacher'), id))
        conn.commit()
        conn.close()
        return redirect(url_for('teachers', tab=request.form.get('role', 'teacher')))
    c.execute("SELECT * FROM teachers WHERE id=%s", (id,))
    teacher = c.fetchone()
    conn.close()
    return render_template('edit_teacher.html', teacher=teacher)


@app.route('/delete_teacher/<int:id>')
def delete_teacher(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT role FROM teachers WHERE id=%s", (id,))
    row = c.fetchone()
    role = row['role'] if row else 'teacher'
    c.execute("SELECT id FROM loans WHERE teacher_id=%s AND status='issued'", (id,))
    if not c.fetchone():
        c.execute("DELETE FROM teachers WHERE id=%s", (id,))
        conn.commit()
    conn.close()
    return redirect(url_for('teachers', tab=role or 'teacher'))


@app.route('/staff_history/<int:id>')
def staff_history(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM teachers WHERE id=%s", (id,))
    staff = c.fetchone()
    c.execute('''SELECT loans.id, loans.issue_date, loans.due_date, loans.return_date, loans.status,
                        books.title, books.book_code
                 FROM loans JOIN books ON loans.book_id = books.id
                 WHERE loans.teacher_id=%s ORDER BY loans.id DESC''', (id,))
    history = c.fetchall()
    conn.close()
    return render_template('staff_history.html', staff=staff, history=history)


@app.route('/export_staff_history_pdf/<int:id>')
def export_staff_history_pdf(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT name FROM teachers WHERE id=%s", (id,))
    row = c.fetchone()
    staff_name = row['name'] if row else 'Staff'
    c.execute('''SELECT books.title, books.book_code, loans.issue_date, loans.due_date,
                        loans.return_date, loans.status
                 FROM loans JOIN books ON loans.book_id = books.id
                 WHERE loans.teacher_id=%s ORDER BY loans.id DESC''', (id,))
    rows = c.fetchall()
    conn.close()
    data_rows = []
    for i, r in enumerate(rows, start=1):
        data_rows.append([
            str(i), r['title'] or '', r['book_code'] or '-',
            r['issue_date'] or '', r['due_date'] or '',
            r['return_date'] or '-', r['status'] or ''
        ])
    pdf = make_custom_pdf(f"BORROWING HISTORY - {staff_name}",
                          ["NO", "Book Title", "Book Code", "Issue Date",
                           "Due Date", "Return Date", "Status"],
                          data_rows)
    return Response(pdf.getvalue(), mimetype='application/pdf',
                    headers={"Content-Disposition": f"attachment;filename=staff_{id}_history.pdf"})


@app.route('/export_all_staff_history_pdf')
def export_all_staff_history_pdf():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    q = '''SELECT teachers.name as staff_name, books.title, books.book_code,
                  loans.issue_date, loans.due_date, loans.return_date, loans.status
           FROM loans JOIN books ON loans.book_id = books.id
           JOIN teachers ON loans.teacher_id = teachers.id
           {where} ORDER BY teachers.name, loans.id DESC'''
    if sid == 0:
        c.execute(q.format(where=""))
    else:
        c.execute(q.format(where="WHERE loans.school_id=%s"), (sid,))
    rows = c.fetchall()
    conn.close()
    data_rows = []
    for i, r in enumerate(rows, start=1):
        data_rows.append([
            str(i), r['staff_name'] or '', r['title'] or '', r['book_code'] or '-',
            r['issue_date'] or '', r['due_date'] or '',
            r['return_date'] or '-', r['status'] or ''
        ])
    pdf = make_custom_pdf("ALL STAFF BORROWING HISTORY",
                          ["NO", "Staff Name", "Book Title", "Book Code",
                           "Issue Date", "Due Date", "Return Date", "Status"],
                          data_rows)
    return Response(pdf.getvalue(), mimetype='application/pdf',
                    headers={"Content-Disposition": "attachment;filename=all_staff_history.pdf"})



# ---------- LOANS ----------
@app.route('/loans')
def loans():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0:



        
        c.execute("SELECT id, title, book_code FROM books WHERE quantity > 0")
        all_books = c.fetchall()
        c.execute("SELECT * FROM students ORDER BY name")
        all_students = c.fetchall()
        c.execute("SELECT * FROM teachers ORDER BY name")
        all_teachers = c.fetchall()
        c.execute('''SELECT loans.id, loans.issue_date, loans.due_date, loans.return_date, loans.status, books.title, books.book_code, students.name as student_name, students.class_name, teachers.name as teacher_name, teachers.department
            FROM loans JOIN books ON loans.book_id = books.id LEFT JOIN students ON loans.student_id = students.id LEFT JOIN teachers ON loans.teacher_id = teachers.id ORDER BY loans.id DESC''')
    else:
        c.execute("SELECT id, title, book_code FROM books WHERE school_id=%s AND quantity > 0", (sid,))
        all_books = c.fetchall()
        c.execute("SELECT * FROM students WHERE school_id=%s ORDER BY name", (sid,))
        all_students = c.fetchall()
        c.execute("SELECT * FROM teachers WHERE school_id=%s ORDER BY name", (sid,))
        all_teachers = c.fetchall()
        c.execute('''SELECT loans.id, loans.issue_date, loans.due_date, loans.return_date, loans.status, books.title, books.book_code, students.name as student_name, students.class_name, teachers.name as teacher_name, teachers.department
            FROM loans JOIN books ON loans.book_id = books.id LEFT JOIN students ON loans.student_id = students.id LEFT JOIN teachers ON loans.teacher_id = teachers.id WHERE loans.school_id = %s ORDER BY loans.id DESC''', (sid,)) 
    all_loans = c.fetchall()
    processed_active = []
    processed_history = []
    today = date.today()


    for loan in all_loans:
        loan_dict = dict(loan)
        fine = 0
        days_late = 0
        if loan_dict['status'] == 'issued':
            due_date = date.fromisoformat(loan_dict['due_date'])
            if today > due_date:
                days_late = (today - due_date).days
                fine = days_late * session.get('fine_amount', 100)
            loan_dict['fine'] = fine
            loan_dict['days_late'] = days_late
            processed_active.append(loan_dict)
        else:
            if loan_dict['return_date']:
                due_date = date.fromisoformat(loan_dict['due_date'])
                return_date = date.fromisoformat(loan_dict['return_date'])
                if return_date > due_date:
                    days_late = (return_date - due_date).days
                    fine = days_late * session.get('fine_amount', 100)
            loan_dict['fine'] = fine
            loan_dict['days_late'] = days_late
            processed_history.append(loan_dict)
    conn.close()
    return render_template('loans.html', books=all_books, students=all_students, teachers=all_teachers, active_loans=processed_active, history_loans=processed_history)

@app.route('/issue_book', methods=['POST'])
def issue_book():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    book_id = request.form['book_id']
    borrower_type = request.form['borrower_type']
    today = date.today()
    due = today + timedelta(days=14)
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT title FROM books WHERE id=%s", (book_id,))
    book_title = c.fetchone()['title']
    
    if borrower_type == 'student':
        student_id = request.form.get('student_id')
        c.execute("SELECT name, class_name FROM students WHERE id=%s", (student_id,))
        s = c.fetchone()
        borrower_name = f"{s['name']} ({s['class_name']})"
        c.execute("INSERT INTO loans (school_id, book_id, student_id, issue_date, due_date, status) VALUES (%s, %s, %s, %s, %s, 'issued')", (sid, book_id, student_id, today.strftime("%Y-%m-%d"), due.strftime("%Y-%m-%d")))
    else:
        teacher_id = request.form.get('teacher_id')
        c.execute("SELECT name FROM teachers WHERE id=%s", (teacher_id,))
        t = c.fetchone()
        borrower_name = f"Teacher {t['name']}"
        c.execute("INSERT INTO loans (school_id, book_id, teacher_id, issue_date, due_date, status) VALUES (%s, %s, %s, %s, %s, 'issued')", (sid, book_id, teacher_id, today.strftime("%Y-%m-%d"), due.strftime("%Y-%m-%d")))
        
    c.execute("UPDATE books SET quantity = quantity - 1 WHERE id = %s", (book_id,))
    conn.commit()
    conn.close()
    log_activity(sid, f"{borrower_name} borrowed '{book_title}'")
    return redirect(url_for('loans'))

@app.route('/return_book/<int:id>')
def return_book(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT book_id, student_id, teacher_id FROM loans WHERE id=%s", (id,))
    loan = c.fetchone()
    if loan:
        book_id = loan['book_id']
        c.execute("SELECT title FROM books WHERE id=%s", (book_id,))
        book_title = c.fetchone()['title']
        
        if loan['student_id']:
            c.execute("SELECT name FROM students WHERE id=%s", (loan['student_id'],))
            borrower_name = c.fetchone()['name']
        else:
            c.execute("SELECT name FROM teachers WHERE id=%s", (loan['teacher_id'],))
            borrower_name = "Teacher " + c.fetchone()['name']
            
        c.execute("UPDATE loans SET status='returned', return_date=%s WHERE id=%s", (date.today().strftime("%Y-%m-%d"), id))
        c.execute("SELECT id FROM reservations WHERE book_id=%s AND status='pending' ORDER BY id ASC LIMIT 1", (book_id,))
        reservation = c.fetchone()
        if reservation: c.execute("UPDATE reservations SET status='ready' WHERE id=%s", (reservation['id'],))
        c.execute("UPDATE books SET quantity = quantity + 1 WHERE id=%s", (book_id,))
        conn.commit()
        log_activity(session['school_id'], f"{borrower_name} returned '{book_title}'")
    conn.close()
    return redirect(url_for('loans'))

# ---------- RESERVATIONS ----------
@app.route('/reservations')
def reservations():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        c.execute("SELECT * FROM students")
        all_students = c.fetchall()
        c.execute("SELECT * FROM books")
        all_books = c.fetchall()
        c.execute('''SELECT reservations.id, reservations.reserve_date, reservations.status, reservations.book_id, reservations.student_id, books.title, books.book_code, students.name, students.class_name
            FROM reservations JOIN books ON reservations.book_id = books.id JOIN students ON reservations.student_id = students.id ORDER BY reservations.id DESC''')
    else:
        c.execute("SELECT * FROM students WHERE school_id=%s", (sid,))
        all_students = c.fetchall()
        c.execute("SELECT * FROM books WHERE school_id=%s", (sid,))
        all_books = c.fetchall()
        c.execute('''SELECT reservations.id, reservations.reserve_date, reservations.status, reservations.book_id, reservations.student_id, books.title, books.book_code, students.name, students.class_name
            FROM reservations JOIN books ON reservations.book_id = books.id JOIN students ON reservations.student_id = students.id WHERE reservations.school_id = %s ORDER BY reservations.id DESC''', (sid,))
    all_reservations = c.fetchall()
    conn.close()
    return render_template('reservations.html', students=all_students, books=all_books, reservations=all_reservations)

@app.route('/add_reservation', methods=['POST'])
def add_reservation():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO reservations (school_id, book_id, student_id, reserve_date, status) VALUES (%s, %s, %s, %s, 'pending')",
                 (sid, request.form['book_id'], request.form['student_id'], date.today().strftime("%Y-%m-%d")))
    conn.commit()
    conn.close()
    return redirect(url_for('reservations'))

@app.route('/issue_reserved/<int:id>')
def issue_reserved(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT book_id, student_id FROM reservations WHERE id=%s", (id,))
    res = c.fetchone()
    if res:
        today = date.today()
        due = today + timedelta(days=14)
        c.execute("INSERT INTO loans (school_id, book_id, student_id, issue_date, due_date, status) VALUES (%s, %s, %s, %s, %s, 'issued')",
                     (sid, res['book_id'], res['student_id'], today.strftime("%Y-%m-%d"), due.strftime("%Y-%m-%d")))
        c.execute("UPDATE books SET quantity = quantity - 1 WHERE id=%s", (res['book_id'],))
        c.execute("DELETE FROM reservations WHERE id=%s", (id,))
        conn.commit()
    conn.close()
    return redirect(url_for('loans'))

@app.route('/cancel_reservation/<int:id>')
def cancel_reservation(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM reservations WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    return redirect(url_for('reservations'))

# ---------- BULK IMPORT ----------
@app.route('/import_data', methods=['GET', 'POST'])
def import_data():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    if request.method == 'POST':
        file = request.files['file']
        import_type = request.form['import_type']
        if file and file.filename.endswith('.csv'):
            file_content = file.read().decode('utf-8-sig', errors='ignore')
            reader = csv.reader(StringIO(file_content))
            next(reader, None) 
            conn = get_db()
            c = conn.cursor()
            if import_type == 'books':
                for row in reader:
                    if len(row) >= 4: 
                        try: 
                            title = row[0].strip()
                            author = row[1].strip()
                            isbn = row[2].strip()
                            quantity = row[3].strip()
                            category = row[4].strip() if len(row) > 4 else None
                            book_type = row[5].strip() if len(row) > 5 else None
                            c.execute("INSERT INTO books (school_id, title, author, isbn, quantity, category, book_type) VALUES (%s, %s, %s, %s, %s, %s)",
                                      (sid, title, author, isbn, quantity, category, book_type))
                        except Exception: conn.rollback()
            elif import_type == 'students':
                for row in reader:
                    if len(row) >= 3:
                        try: c.execute("INSERT INTO students (school_id, name, class_name, roll_no) VALUES (%s, %s, %s, %s)", (sid, row[0].strip(), row[1].strip(), row[2].strip()))
                        except psycopg2.IntegrityError: conn.rollback()
            conn.commit()
            conn.close()
            log_activity(sid, f"You imported data via CSV ({import_type})")
            return redirect(url_for('import_data', success='true'))
    return render_template('import.html')

@app.route('/import_generate_codes', methods=['POST'])
def import_generate_codes():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    file = request.files['file']
    if file and file.filename.endswith('.csv'):
        file_content = file.read().decode('utf-8-sig', errors='ignore')
        reader = csv.reader(StringIO(file_content))
        next(reader, None) 
        conn = get_db()
        c = conn.cursor()
        for row in reader:
            if len(row) >= 4:
                title, author, isbn = row[0].strip(), row[1].strip(), row[2].strip()
                try: quantity = int(row[3].strip())
                except ValueError: quantity = 0
                category = row[4].strip() if len(row) > 4 else None
                book_type = row[5].strip() if len(row) > 5 else None
                prefix = title[:2].upper() 
                for i in range(1, quantity + 1):
                    book_code = f"{prefix} {i:02d}"
                    c.execute("INSERT INTO books (school_id, title, author, isbn, quantity, book_code, condition, category, book_type) VALUES (%s, %s, %s, %s, 1, %s, 'Good', %s, %s)", 
                              (sid, title, author, isbn, book_code, category, book_type))
        conn.commit()
        conn.close()
        log_activity(sid, f"You imported books via CSV with auto-generated codes")
        return redirect(url_for('import_data', success='true'))
    return redirect(url_for('import_data'))

# ---------- REPORTS ----------
@app.route('/reports')
def reports():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    today_str = date.today().strftime("%Y-%m-%d")
    current_month = date.today().strftime("%Y-%m")
    where_clause = "" if sid == 0 else "WHERE loans.school_id = %s"
    params = () if sid == 0 else (sid,)
    c.execute(f"SELECT loans.id, loans.due_date, books.title, students.name as student_name, students.class_name, teachers.name as teacher_name FROM loans JOIN books ON loans.book_id = books.id LEFT JOIN students ON loans.student_id = students.id LEFT JOIN teachers ON loans.teacher_id = teachers.id {where_clause} {'AND' if sid != 0 else 'WHERE'} loans.status = 'issued' AND loans.due_date < %s", (*params, today_str))
    overdue_books_raw = c.fetchall()
    overdue_books = []
    today = date.today()
    for row in overdue_books_raw:
        row_dict = dict(row)
        due_date_obj = date.fromisoformat(row_dict['due_date'])
        days_late = (today - due_date_obj).days
        row_dict['days_late'] = days_late
        row_dict['fine'] = days_late * session.get('fine_amount', 100)
        overdue_books.append(row_dict)
    c.execute(f"SELECT COUNT(*) FROM loans {where_clause} {'AND' if sid != 0 else 'WHERE'} issue_date LIKE %s", (*params, f"{current_month}%"))
    monthly_issued = c.fetchone()[0]
    c.execute(f"SELECT books.title, COUNT(loans.id) as borrow_count FROM loans JOIN books ON loans.book_id = books.id {where_clause} GROUP BY books.title ORDER BY borrow_count DESC LIMIT 1", params)
    most_borrowed_book = c.fetchone()
    c.execute(f"SELECT students.class_name, COUNT(loans.id) as borrow_count FROM loans JOIN students ON loans.student_id = students.id {where_clause} GROUP BY students.class_name ORDER BY borrow_count DESC LIMIT 1", params)
    most_active_class = c.fetchone()
    c.execute(f"SELECT students.name, students.class_name, COUNT(loans.id) as borrow_count FROM loans JOIN students ON loans.student_id = students.id {where_clause} GROUP BY students.id, students.name, students.class_name ORDER BY borrow_count DESC LIMIT 1", params)
    top_student = c.fetchone()
    c.execute(f"SELECT teachers.name, teachers.department, COUNT(loans.id) as borrow_count FROM loans JOIN teachers ON loans.teacher_id = teachers.id {where_clause} GROUP BY teachers.id, teachers.name, teachers.department ORDER BY borrow_count DESC LIMIT 1", params)
        top_teacher = c.fetchone()
        # Monthly loans for the last 6 months (for Chart.js)
    chart_labels = []
    chart_counts = []
    today_d = date.today()
    for i in range(5, -1, -1):
        y = today_d.year
        m = today_d.month - i
        while m <= 0:
            m += 12
            y -= 1
        ym = f"{y:04d}-{m:02d}"
        chart_labels.append(ym)
        if sid == 0:
            c.execute("SELECT COUNT(*) FROM loans WHERE issue_date LIKE %s", (ym + "%",))
        else:
            c.execute("SELECT COUNT(*) FROM loans WHERE school_id=%s AND issue_date LIKE %s", (sid, ym + "%"))
        chart_counts.append(c.fetchone()[0])

    conn.close()
    return render_template('reports.html',
                           overdue=overdue_books,
                           monthly_count=monthly_issued,
                           most_borrowed=most_borrowed_book,
                           active_class=most_active_class,
                           top_student=top_student,
                           top_teacher=top_teacher,
                           chart_labels=chart_labels,
                           chart_counts=chart_counts)  
@app.route('/export_overdue')
def export_overdue():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    today_str = date.today().strftime("%Y-%m-%d")
    c.execute("SELECT books.title, students.name as student_name, students.class_name, loans.due_date, teachers.name as teacher_name FROM loans JOIN books ON loans.book_id = books.id LEFT JOIN students ON loans.student_id = students.id LEFT JOIN teachers ON loans.teacher_id = teachers.id WHERE loans.school_id=%s AND loans.status = 'issued' AND loans.due_date < %s", (sid, today_str))
    overdue_books = c.fetchall()
    conn.close()
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Book Title', 'Borrower Name', 'Class/Dept', 'Due Date', 'Days Overdue', 'Fine (RWF)'])
    for row in overdue_books:
        borrower = row['student_name'] if row['student_name'] else row['teacher_name']
        detail = row['class_name'] if row['class_name'] else 'Teacher'
        due_date_obj = date.fromisoformat(row['due_date'])
        days_late = (date.today() - due_date_obj).days
        fine = days_late * session.get('fine_amount', 100)
        cw.writerow([row['title'], borrower, detail, row['due_date'], days_late, fine])
    return Response(si.getvalue(), mimetype="text/csv", headers={"Content-Disposition":"attachment;filename=overdue_books.csv"})

@app.route('/export_monthly')
def export_monthly():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    current_month = date.today().strftime("%Y-%m")
    c.execute("SELECT loans.issue_date, books.title, books.book_code, students.name as student_name, students.class_name, teachers.name as teacher_name, teachers.department FROM loans JOIN books ON loans.book_id = books.id LEFT JOIN students ON loans.student_id = students.id LEFT JOIN teachers ON loans.teacher_id = teachers.id WHERE loans.school_id=%s AND loans.issue_date LIKE %s ORDER BY loans.issue_date DESC", (sid, f"{current_month}%"))
    monthly_loans = c.fetchall()
    conn.close()
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Issue Date', 'Book Title', 'Book Code', 'Borrower Name', 'Borrower Details'])
    for row in monthly_loans:
        borrower = row['student_name'] if row['student_name'] else row['teacher_name']
        detail = f"Class {row['class_name']}" if row['class_name'] else f"Teacher ({row['department']})"
        cw.writerow([row['issue_date'], row['title'], row['book_code'] or '-', borrower, detail])
    return Response(si.getvalue(), mimetype="text/csv", headers={"Content-Disposition":"attachment;filename=monthly_report.csv"})

# ---------- PROFILE ----------
@app.route('/profile')
def profile():
    if 'school_id' not in session: return redirect(url_for('login'))
    if session['school_id'] == 0: return redirect(url_for('admin_dashboard'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT librarian_name, school_name, email, password, fine_amount FROM librarians WHERE id=%s", (sid,))
    user = c.fetchone()
    conn.close()
    return render_template('profile.html', user=user)

@app.route('/update_password', methods=['POST'])
def update_password():
    if 'school_id' not in session or session['school_id'] == 0: return redirect(url_for('login'))
    new_password = request.form['new_password']
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE librarians SET password=%s WHERE id=%s", (new_password, sid))
    conn.commit()
    conn.close()
    return redirect(url_for('profile'))

@app.route('/update_fine', methods=['POST'])
def update_fine():
    if 'school_id' not in session or session['school_id'] == 0: return redirect(url_for('login'))
    new_fine = int(request.form['fine_amount'])
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE librarians SET fine_amount=%s WHERE id=%s", (new_fine, sid))
    conn.commit()
    conn.close()
    session['fine_amount'] = new_fine
    return redirect(url_for('profile'))

# ---------- PAPER INVENTORY ENTRY ----------
@app.route('/paper_inventory')
def paper_inventory():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM paper_inventory WHERE school_id=%s ORDER BY id", (sid,))
    saved_data = c.fetchall()
    c.execute("SELECT * FROM other_books WHERE school_id=%s", (sid,))
    other_data = c.fetchall()
    conn.close()
    return render_template('paper_inventory.html', saved_data=saved_data, other_data=other_data)

@app.route('/save_paper_inventory', methods=['POST'])
def save_paper_inventory():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM paper_inventory WHERE school_id=%s", (sid,))
    c.execute("DELETE FROM other_books WHERE school_id=%s", (sid,))
    subjects = request.form.getlist('subject[]')
    for i in range(len(subjects)):
        subj = subjects[i]
        if not subj: continue
        
        s1_sb = request.form.getlist('s1_sb[]')[i] or 0
        s1_tg = request.form.getlist('s1_tg[]')[i] or 0
        s2_sb = request.form.getlist('s2_sb[]')[i] or 0
        s2_tg = request.form.getlist('s2_tg[]')[i] or 0
        s3_sb = request.form.getlist('s3_sb[]')[i] or 0
        s3_tg = request.form.getlist('s3_tg[]')[i] or 0
        s4_sb = request.form.getlist('s4_sb[]')[i] or 0
        s4_tg = request.form.getlist('s4_tg[]')[i] or 0
        s5_sb = request.form.getlist('s5_sb[]')[i] or 0
        s5_tg = request.form.getlist('s5_tg[]')[i] or 0
        s6_sb = request.form.getlist('s6_sb[]')[i] or 0
        s6_tg = request.form.getlist('s6_tg[]')[i] or 0
        
        c.execute('''INSERT INTO paper_inventory (
            school_id, subject, 
            s1_sb, s1_tg, s2_sb, s2_tg, s3_sb, s3_tg, 
            s4_sb, s4_tg, s5_sb, s5_tg, s6_sb, s6_tg
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''', (
            sid, subj,
            s1_sb, s1_tg, s2_sb, s2_tg, s3_sb, s3_tg, 
            s4_sb, s4_tg, s5_sb, s5_tg, s6_sb, s6_tg
        ))
    
    c.execute("INSERT INTO other_books (school_id, name, quantity, ref_books) VALUES (%s, 'Readers', %s, 0)", (sid, request.form['readers_qty'] or 0))
    c.execute("INSERT INTO other_books (school_id, name, quantity, ref_books) VALUES (%s, 'Dictionaries', %s, 0)", (sid, request.form['dictionaries_qty'] or 0))
    c.execute("INSERT INTO other_books (school_id, name, quantity, ref_books) VALUES (%s, 'Reference Books', 0, %s)", (sid, request.form['ref_qty'] or 0))
    
    conn.commit()
    conn.close()
    return redirect(url_for('paper_inventory', success='true'))

@app.route('/generate_from_paper')
def generate_from_paper():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM paper_inventory WHERE school_id=%s", (sid,))
    records = c.fetchall()
    if not records:
        conn.close()
        return redirect(url_for('paper_inventory', error='No data to generate.'))
    for r in records:
        subject = r['subject']
        prefix = subject[:2].upper()
        for i in range(1, 7):
            cls = f"s{i}"
            sb_count = int(r[f'{cls}_sb'] or 0)
            tg_count = int(r[f'{cls}_tg'] or 0)
            for j in range(1, sb_count + 1):
                title = f"{subject} S{i} Student Book"
                code = f"{prefix} {i} {j:02d}"
                c.execute("INSERT INTO books (school_id, title, author, isbn, quantity, book_code, condition, category, book_type) VALUES (%s, %s, 'REB', '0', 1, %s, 'Good', %s, 'SB')",
                          (sid, title, code, subject))
            for j in range(1, tg_count + 1):
                title = f"{subject} S{i} Teacher Guide"
                code = f"{prefix} {i} T{j:02d}"
                c.execute("INSERT INTO books (school_id, title, author, isbn, quantity, book_code, condition, category, book_type) VALUES (%s, %s, 'REB', '0', 1, %s, 'Good', %s, 'TG')",
                          (sid, title, code, subject))
    c.execute("SELECT * FROM other_books WHERE school_id=%s", (sid,))
    others = c.fetchall()
    for o in others:
        name = o['name']
        prefix = name[:2].upper()
        qty = o['quantity'] if o['quantity'] > 0 else o['ref_books']
        for j in range(1, int(qty) + 1):
            code = f"{prefix} {j:03d}"
            c.execute("INSERT INTO books (school_id, title, author, isbn, quantity, book_code, condition, category, book_type) VALUES (%s, %s, 'Other', '0', 1, %s, 'Good', 'Other Books', 'SB')",
                      (sid, name, code))
    conn.commit()
    conn.close()
    return redirect(url_for('inventory'))
    # ===================================================================
# PDF EXPORT HELPERS & ROUTES
# ===================================================================
def make_student_list_pdf(students, title="STUDENT LIST"):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=20, rightMargin=20,
                            topMargin=20, bottomMargin=20)
    styles = getSampleStyleSheet()
    elements = [Paragraph(title, styles['Title']), Spacer(1, 12)]

    # NO | Student Name | Roll Number | Class | 5 empty columns
    header = ["NO", "Student Name", "Roll Number", "Class", "", "", "", "", ""]
    data = [header]
    for i, s in enumerate(students, start=1):
        data.append([
            str(i),
            s['name'] or '',
            s['roll_no'] or '',
            s['class_name'] or '',
            '', '', '', '', ''
        ])

    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#34495e")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f2f2")]),
    ]))
    elements.append(table)
    doc.build(elements)
    buf.seek(0)
    return buf

def make_history_pdf(rows):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=20, rightMargin=20,
                            topMargin=20, bottomMargin=20)
    styles = getSampleStyleSheet()
    elements = [Paragraph("BORROWING HISTORY", styles['Title']), Spacer(1, 12)]

    header = ["NO", "Student Name", "Roll No", "Book Title", "Book Code",
              "Issue Date", "Due Date", "Return Date", "Status"]
    data = [header]
    for i, r in enumerate(rows, start=1):
        data.append([
            str(i),
            r.get('student_name') or r.get('name') or '',
            r.get('roll_no') or '',
            r.get('title') or '',
            r.get('book_code') or '-',
            r.get('issue_date') or '',
            r.get('due_date') or '',
            r.get('return_date') or '-',
            r.get('status') or '',
        ])

    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#34495e")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f2f2")]),
    ]))
    elements.append(table)
    doc.build(elements)
    buf.seek(0)
    return buf

def make_custom_pdf(title, header, rows):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=20, rightMargin=20,
                            topMargin=20, bottomMargin=20)
    styles = getSampleStyleSheet()
    elements = [Paragraph(title, styles['Title']), Spacer(1, 12)]
    data = [header] + rows
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#34495e")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f2f2")]),
    ]))
    elements.append(table)
    doc.build(elements)
    buf.seek(0)
    return buf

@app.route('/export_students_pdf')
def export_students_pdf():
    if 'school_id' not in session:
        return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        c.execute("SELECT * FROM students ORDER BY class_name, name")
    else:
        c.execute("SELECT * FROM students WHERE school_id=%s ORDER BY class_name, name", (sid,))
    students = c.fetchall()
    conn.close()
    pdf = make_student_list_pdf(students)
    return Response(pdf.getvalue(), mimetype='application/pdf',
                    headers={"Content-Disposition": "attachment;filename=students_list.pdf"})
    
@app.route('/export_class_students_pdf/<class_name>')
def export_class_students_pdf(class_name):
    if 'school_id' not in session:
        return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0:
        c.execute("SELECT * FROM students WHERE class_name=%s ORDER BY name", (class_name,))
    else:
        c.execute("SELECT * FROM students WHERE school_id=%s AND class_name=%s ORDER BY name", (sid, class_name))
    students = c.fetchall()
    conn.close()

    pdf = make_student_list_pdf(students, title=f"STUDENT LIST - {class_name}")
    return Response(pdf.getvalue(), mimetype='application/pdf',
                    headers={"Content-Disposition": f"attachment;filename={class_name}_students.pdf"})

@app.route('/export_borrowing_history_pdf')
def export_borrowing_history_pdf():
    if 'school_id' not in session:
        return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    q = '''SELECT students.name as student_name, students.roll_no, books.title, books.book_code,
                  loans.issue_date, loans.due_date, loans.return_date, loans.status
           FROM loans JOIN books ON loans.book_id = books.id
           JOIN students ON loans.student_id = students.id
           {where} ORDER BY loans.id DESC'''
    if sid == 0:
        c.execute(q.format(where=""))
    else:
        c.execute(q.format(where="WHERE loans.school_id=%s"), (sid,))
    rows = c.fetchall()
    conn.close()
    pdf = make_history_pdf(rows)
    return Response(pdf.getvalue(), mimetype='application/pdf',
                    headers={"Content-Disposition": "attachment;filename=borrowing_history.pdf"})


@app.route('/export_class_history_pdf/<class_name>')
def export_class_history_pdf(class_name):
    if 'school_id' not in session:
        return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    q = '''SELECT students.name as student_name, students.roll_no, books.title, books.book_code,
                  loans.issue_date, loans.due_date, loans.return_date, loans.status
           FROM loans JOIN books ON loans.book_id = books.id
           JOIN students ON loans.student_id = students.id
           WHERE students.class_name=%s {extra} ORDER BY loans.id DESC'''
    if sid == 0:
        c.execute(q.format(extra=""), (class_name,))
    else:
        c.execute(q.format(extra="AND loans.school_id=%s"), (class_name, sid))
    rows = c.fetchall()
    conn.close()
    pdf = make_history_pdf(rows)
    return Response(pdf.getvalue(), mimetype='application/pdf',
                    headers={"Content-Disposition": f"attachment;filename={class_name}_history.pdf"})


# ---------- RUN ----------
if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)
