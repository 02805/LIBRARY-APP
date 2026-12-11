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
@@ -149,6 +149,8 @@
        student_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE role='Teacher'")
        teacher_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE role='Admin'")
        admin_count = c.fetchone()[0]  # <-- ADDED ADMIN COUNT
        c.execute("SELECT COUNT(*) FROM loans WHERE status='issued'")
        loan_count = c.fetchone()[0]
        today_str = date.today().strftime("%Y-%m-%d")
@@ -161,450 +163,457 @@
        student_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE school_id=%s AND role='Teacher'", (sid,))
        teacher_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM teachers WHERE school_id=%s AND role='Admin'", (sid,))
        admin_count = c.fetchone()[0]  # <-- ADDED ADMIN COUNT
        c.execute("SELECT COUNT(*) FROM loans WHERE school_id=%s AND status='issued'", (sid,))
        loan_count = c.fetchone()[0]
        today_str = date.today().strftime("%Y-%m-%d")
        c.execute("SELECT COUNT(*) FROM loans WHERE school_id=%s AND status='issued' AND due_date < %s", (sid, today_str))
        overdue_count = c.fetchone()[0]
    conn.close()
    return render_template('dashboard.html', books=book_count, students=student_count, teachers=teacher_count, loans=loan_count, overdue=overdue_count)

    return render_template('dashboard.html', 
                           books=book_count, 
                           students=student_count, 
                           teachers=teacher_count, 
                           admins=admin_count,  # <-- ADDED TO TEMPLATE RETURN
                           loans=loan_count, 
                           overdue=overdue_count)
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
        current_borrowed = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE teacher_id=%s", (t['id'],))
        total_history = c.fetchone()[0]
        teacher_stats[t['id']] = {'current': current_borrowed, 'total': total_history}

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

@app.route('/edit_teacher/<int:id>', methods=['GET', 'POST'])
def edit_teacher(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    if request.method == 'POST':
        c.execute("UPDATE teachers SET name=%s, department=%s WHERE id=%s", (request.form['name'], request.form['department'], id))
        conn.commit()
        conn.close()
        return redirect(url_for('teachers'))
    c.execute("SELECT * FROM teachers WHERE id=%s", (id,))
    teacher = c.fetchone()
    conn.close()
    return render_template('edit_teacher.html', teacher=teacher, role='Teacher')

@app.route('/delete_teacher/<int:id>')
def delete_teacher(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM loans WHERE teacher_id=%s AND status='issued'", (id,))
    if not c.fetchone():
        c.execute("DELETE FROM teachers WHERE id=%s", (id,))
        conn.commit()
    conn.close()
    return redirect(url_for('teachers'))

# ---------- ADMINISTRATORS ----------
@app.route('/admins')
def admins():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    search_query = request.args.get('search', '')
    conn = get_db()
    c = conn.cursor()

    if sid == 0:
        if search_query: c.execute("SELECT * FROM teachers WHERE role='Admin' AND name ILIKE %s", ('%' + search_query + '%',))
        else: c.execute("SELECT * FROM teachers WHERE role='Admin'")
    else:
        if search_query: c.execute("SELECT * FROM teachers WHERE school_id=%s AND role='Admin' AND name ILIKE %s", (sid, '%' + search_query + '%'))
        else: c.execute("SELECT * FROM teachers WHERE school_id=%s AND role='Admin'", (sid,))
    all_admins = c.fetchall()

    admin_stats = {}
    for a in all_admins:
        c.execute("SELECT COUNT(*) FROM loans WHERE teacher_id=%s AND status='issued'", (a['id'],))
        current_borrowed = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM loans WHERE teacher_id=%s", (a['id'],))
        total_history = c.fetchone()[0]
        admin_stats[a['id']] = {'current': current_borrowed, 'total': total_history}

    conn.close()
    return render_template('admins.html', admins=all_admins, search_query=search_query, stats=admin_stats)

@app.route('/add_admin', methods=['POST'])
def add_admin():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id'] if session['school_id'] != 0 else 999
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO teachers (school_id, name, department, role) VALUES (%s, %s, %s, 'Admin')", (sid, request.form['name'], request.form['department']))
    conn.commit()
    conn.close()
    log_activity(sid, f"You added administrator '{request.form['name']}'")
    return redirect(url_for('admins'))

@app.route('/edit_admin/<int:id>', methods=['GET', 'POST'])
def edit_admin(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    if request.method == 'POST':
        c.execute("UPDATE teachers SET name=%s, department=%s WHERE id=%s", (request.form['name'], request.form['department'], id))
        conn.commit()
        conn.close()
        return redirect(url_for('admins'))
    c.execute("SELECT * FROM teachers WHERE id=%s", (id,))
    admin = c.fetchone()
    conn.close()
    return render_template('edit_teacher.html', teacher=admin, role='Admin')

@app.route('/delete_admin/<int:id>')
def delete_admin(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM loans WHERE teacher_id=%s AND status='issued'", (id,))
    if not c.fetchone():
        c.execute("DELETE FROM teachers WHERE id=%s", (id,))
        conn.commit()
    conn.close()
    return redirect(url_for('admins'))

# ---------- VIEW STAFF HISTORY ----------
@app.route('/staff_history/<int:id>')
def staff_history(id):
    if 'school_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT name, role FROM teachers WHERE id=%s", (id,))
    staff_member = c.fetchone()

    c.execute('''SELECT books.title, books.book_code, loans.issue_date, loans.due_date, loans.return_date, loans.status 
                 FROM loans JOIN books ON loans.book_id = books.id 
                 WHERE loans.teacher_id=%s ORDER BY loans.id DESC''', (id,))
    history = c.fetchall()
    conn.close()
    return render_template('staff_history.html', staff=staff_member, history=history)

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

    if sid == 0: c.execute("SELECT * FROM books WHERE category != 'Other Books'")
    else: c.execute("SELECT * FROM books WHERE school_id=%s AND category != 'Other Books'", (sid,))
    all_books = c.fetchall()

    if sid == 0: c.execute("SELECT * FROM other_books")
    else: c.execute("SELECT * FROM other_books WHERE school_id=%s", (sid,))
    other_books_data = c.fetchall()

    classes = ['S1', 'S2', 'S3', 'S4', 'S5', 'S6']
    grid_data = {}
    class_summary = {cls: {'SB': 0, 'TG': 0} for cls in classes}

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

# ... Remaining routes (Students, Loans, Reservations, Import, Reports, Profile, Paper Inventory) are exactly the same as the previous version. 

# ---------- STUDENTS ----------
@app.route('/students')
def students():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    
    # Get all unique classes from the database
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
    
    # Get total count for pagination
    if sid == 0: c.execute("SELECT COUNT(*) FROM students WHERE class_name=%s", (class_name,))
    else: c.execute("SELECT COUNT(*) FROM students WHERE school_id=%s AND class_name=%s", (sid, class_name))
    total_students = c.fetchone()[0]
    total_pages = (total_students + per_page - 1) // per_page
    
    # Get paginated students
    if sid == 0: c.execute("SELECT * FROM students WHERE class_name=%s ORDER BY name LIMIT %s OFFSET %s", (class_name, per_page, offset))
    else: c.execute("SELECT * FROM students WHERE school_id=%s AND class_name=%s ORDER BY name LIMIT %s OFFSET %s", (sid, class_name, per_page, offset))
    class_students = c.fetchall()
    
    # Get recent borrowing history for this class
    history_query = '''
        SELECT loans.*, books.title, students.name as student_name 
        FROM loans 
        JOIN books ON loans.book_id = books.id 
        JOIN students ON loans.student_id = students.id
        WHERE students.class_name = %s
    '''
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
        log_activity(sid, f"You added student '{request.form['name']}'")
    except psycopg2.IntegrityError:
        conn.rollback()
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

# Route specifically for the PDF printable page (No menu bars, just the table)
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
