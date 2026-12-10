# ---------- STUDENTS ----------
@app.route('/students')
def students():
    if 'school_id' not in session: return redirect(url_for('login'))
    sid = session['school_id']
    conn = get_db()
    c = conn.cursor()
    if sid == 0: c.execute("SELECT class_name, COUNT(*) as count FROM students GROUP BY class_name ORDER BY class_name")
    else: c.execute("SELECT class_name, COUNT(*) as count FROM students WHERE school_id=%s GROUP BY class_name ORDER BY class_name", (sid,))
    classes = c.fetchall()
    conn.close()
    return render_template('students.html', classes=classes)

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
        c.execute("SELECT * FROM teachers WHERE role='Teacher' ORDER BY name")
        all_teachers = c.fetchall()
        c.execute('''SELECT loans.id, loans.issue_date, loans.due_date, loans.return_date, loans.status, books.title, books.book_code, students.name as student_name, students.class_name, teachers.name as teacher_name, teachers.department
            FROM loans JOIN books ON loans.book_id = books.id LEFT JOIN students ON loans.student_id = students.id LEFT JOIN teachers ON loans.teacher_id = teachers.id ORDER BY loans.id DESC''')
    else:
        c.execute("SELECT id, title, book_code FROM books WHERE school_id=%s AND quantity > 0", (sid,))
        all_books = c.fetchall()
        c.execute("SELECT * FROM students WHERE school_id=%s ORDER BY name", (sid,))
        all_students = c.fetchall()
        c.execute("SELECT * FROM teachers WHERE school_id=%s AND role='Teacher' ORDER BY name", (sid,))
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
    conn.close()
    return render_template('reports.html', overdue=overdue_books, monthly_count=monthly_issued, most_borrowed=most_borrowed_book, active_class=most_active_class, top_student=top_student, top_teacher=top_teacher)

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

# ---------- RUN ----------
if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)
