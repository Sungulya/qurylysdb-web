from __future__ import annotations

import os
import secrets
import sqlite3
import math
from contextlib import closing
from datetime import date
from pathlib import Path

from flask import Flask, flash, g, redirect, render_template, request, url_for

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("QURYLYS_DB", BASE_DIR / "qurylys.db"))
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)


@app.template_filter('money')
def format_money(value):
    try:
        return f"{float(value):,.0f}".replace(',', ' ')
    except (TypeError, ValueError):
        return '0'


@app.template_filter('quantity')
def format_quantity(value):
    try:
        number=float(value)
        return str(int(number)) if number.is_integer() else f"{number:.2f}".rstrip('0').rstrip('.')
    except (TypeError, ValueError):
        return '0'


@app.context_processor
def add_page_context():
    today = date.today()
    months = ('қаңтар', 'ақпан', 'наурыз', 'сәуір', 'мамыр', 'маусым', 'шілде', 'тамыз', 'қыркүйек', 'қазан', 'қараша', 'желтоқсан')
    return {"today_label": f"{today.day} {months[today.month - 1]}, {today.year}", "today_iso": today.isoformat()}


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect_db()
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_db()) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, customer_type TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS objects (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL,
            object_type TEXT NOT NULL, customer_id INTEGER NOT NULL REFERENCES customers(id),
            start_date TEXT NOT NULL, plan_end_date TEXT, budget REAL NOT NULL CHECK(budget > 0),
            status TEXT NOT NULL DEFAULT 'жоспарлануда'
                CHECK(status IN ('жоспарлануда','жүргізілуде','аяқталды','тоқтатылды'))
        );
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY, full_name TEXT NOT NULL, position TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS work_types (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL, unit_price REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS works (
            id INTEGER PRIMARY KEY, object_id INTEGER NOT NULL REFERENCES objects(id) ON DELETE CASCADE,
            work_type_id INTEGER NOT NULL REFERENCES work_types(id),
            employee_id INTEGER REFERENCES employees(id), work_date TEXT NOT NULL, volume REAL NOT NULL CHECK(volume > 0)
        );
        CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL, unit_price REAL NOT NULL DEFAULT 0,
            stock REAL NOT NULL DEFAULT 0 CHECK(stock >= 0), min_stock REAL NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS material_usage (
            id INTEGER PRIMARY KEY, object_id INTEGER NOT NULL REFERENCES objects(id) ON DELETE CASCADE,
            material_id INTEGER NOT NULL REFERENCES materials(id), usage_date TEXT NOT NULL,
            quantity REAL NOT NULL CHECK(quantity > 0)
        );
        CREATE INDEX IF NOT EXISTS idx_works_date ON works(work_date);
        CREATE INDEX IF NOT EXISTS idx_works_object ON works(object_id);
        """)
        material_columns = {row['name'] for row in db.execute('PRAGMA table_info(materials)')}
        if 'unit_price' not in material_columns:
            db.execute('ALTER TABLE materials ADD COLUMN unit_price REAL NOT NULL DEFAULT 0')
        if db.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
            db.executemany("INSERT INTO customers(name,customer_type) VALUES (?,?)", [
                ('«Нұр Орда Девелопмент» ЖШС','заңды тұлға'),
                ('Астана қаласының білім басқармасы','мемлекеттік мекеме'),
                ('Сейітов Нұрлан Маратұлы','жеке тұлға'),
            ])
            db.executemany("INSERT INTO objects(name,address,object_type,customer_id,start_date,plan_end_date,budget,status) VALUES (?,?,?,?,?,?,?,?)", [
                ('«Жайлау» тұрғын үй кешені, 1-кезек','Астана, Есіл ауданы','тұрғын үй',1,'2026-02-01','2026-12-20',1850000000,'жүргізілуде'),
                ('№94 мектептің спорт залы','Астана, Сарыарқа ауданы','әлеуметтік',2,'2026-01-15','2026-08-30',420000000,'аяқталды'),
                ('Жеке тұрғын үй (коттедж)','Астана, Қоянды бағыты','тұрғын үй',3,'2026-03-01','2026-10-30',68000000,'жүргізілуде'),
                ('№12 балабақша','Астана, Алматы ауданы','әлеуметтік',2,'2026-04-01','2027-02-01',510000000,'жүргізілуде'),
            ])
            db.executemany("INSERT INTO employees(full_name,position) VALUES (?,?)", [
                ('Жақсыбеков Ерлан Болатұлы','прораб'),('Құрманғалиев Дәурен Асқарұлы','прораб'),
                ('Сәрсенова Динара Ермекқызы','прораб'),('Байжанов Нұрсұлтан Ерікұлы','бетоншы'),
            ])
            db.executemany("INSERT INTO work_types(name,unit,unit_price) VALUES (?,?,?)", [
                ('Жер қазу жұмыстары','м³',3200),('Іргетасқа бетон құю','м³',38500),
                ('Кірпіш қалау','м³',24000),('Шатыр жабу','м²',6800),('Сылақ жұмыстары','м²',2900),
            ])
            db.executemany("INSERT INTO works(object_id,work_type_id,employee_id,work_date,volume) VALUES (?,?,?,?,?)", [
                (1,1,1,'2026-03-10',210),(1,2,2,'2026-04-05',320),
                (2,2,2,'2026-03-20',90),(2,3,3,'2026-05-02',140),
                (3,1,1,'2026-03-10',180),(3,2,1,'2026-03-28',45),
                (3,3,3,'2026-06-15',120),(3,4,2,'2026-09-03',260),
                (4,2,2,'2026-07-12',115),
            ])
            db.executemany("INSERT INTO materials(name,unit,unit_price,stock,min_stock) VALUES (?,?,?,?,?)", [
                ('Бетон М300','м³',31000,399,60),('Арматура А500С, Ø12','т',365000,21,8),
                ('Керамикалық кірпіш','мың дана',98000,2,5),('Цемент М500','т',41000,300,40),
                ('Құм','т',4800,1500,200),('Қиыршық тас','т',6200,1200,150),
                ('Металл черепица','м²',4200,1005,200),('Гипс сылақ','т',22000,19,8),
                ('Электр кабелі ВВГ 3×2,5','м',390,3530,300),('Жылу оқшаулағыш минвата','м²',1900,1900,250),
            ])
            db.executemany("INSERT INTO material_usage(object_id,material_id,usage_date,quantity) VALUES (?,?,?,?)", [
                (2,1,'2026-03-22',90),(2,2,'2026-05-03',1.2),(3,1,'2026-03-29',45),(1,3,'2026-04-08',22),
            ])
            db.commit()

        # Idempotent additions upgrade existing local databases to the full sample set.
        extra_customers = [
            ('«Береке Сауда» ЖШС','заңды тұлға'),
            ('«Саржайлау Агро» ЖШС','заңды тұлға'),
            ('Ақмола облысының жолаушылар көлігі','мемлекеттік мекеме'),
        ]
        for name, kind in extra_customers:
            db.execute('INSERT INTO customers(name,customer_type) SELECT ?,? WHERE NOT EXISTS (SELECT 1 FROM customers WHERE name=?)',(name,kind,name))

        people = [
            ('Оспанова Айгерім Серікқызы','инженер-сметашы'),('Ким Дмитрий Олегович','дәнекерлеуші'),
            ('Әбілов Мұрат Қанатұлы','кран машинисі'),('Төлегенов Арман Сабитұлы','тас қалаушы'),
            ('Иванова Ольга Петровна','инженер-геодезист'),('Ыбыраев Ғалым Нұрланұлы','электрмонтажшы'),
        ]
        for name, position in people:
            db.execute('INSERT INTO employees(full_name,position) SELECT ?,? WHERE NOT EXISTS (SELECT 1 FROM employees WHERE full_name=?)',(name,position,name))

        work_types = [
            ('Арматура байлау','т',145000),('Монолитті қабырға құю','м³',42000),('Электр желісін тарту','м',1500),
        ]
        for name, unit, price in work_types:
            db.execute('INSERT INTO work_types(name,unit,unit_price) SELECT ?,?,? WHERE NOT EXISTS (SELECT 1 FROM work_types WHERE name=?)',(name,unit,price,name))

        extra_objects = [
            ('Астық қоймасы','Ақмола обл., Шортанды а.','коммерциялық','«Саржайлау Агро» ЖШС','2025-09-01','2026-06-30',310000000,'тоқтатылды'),
            ('«Береке» сауда орталығы','Астана, Есіл ауданы','коммерциялық','«Береке Сауда» ЖШС','2026-02-10','2027-05-30',960000000,'жүргізілуде'),
            ('Аялдама павильондары (12 дана)','Ақмола облысы','инфрақұрылым','Ақмола облысының жолаушылар көлігі','2026-05-01','2026-09-30',54000000,'аяқталды'),
            ('«Жайлау» тұрғын үй кешені, 2-кезек','Астана, Есіл ауданы','тұрғын үй','«Нұр Орда Девелопмент» ЖШС','2026-11-01','2028-06-30',2100000000,'жоспарлануда'),
        ]
        for name,address,kind,customer,start,end,budget,status in extra_objects:
            cid=db.execute('SELECT id FROM customers WHERE name=?',(customer,)).fetchone()['id']
            db.execute('''INSERT INTO objects(name,address,object_type,customer_id,start_date,plan_end_date,budget,status)
                SELECT ?,?,?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM objects WHERE name=?)''',
                (name,address,kind,cid,start,end,budget,status,name))

        material_data = [
            ('Бетон М300','м³',31000,399,60),('Арматура А500С, Ø12','т',365000,21,8),
            ('Керамикалық кірпіш','мың дана',98000,2,5),('Цемент М500','т',41000,300,40),
            ('Құм','т',4800,1500,200),('Қиыршық тас','т',6200,1200,150),
            ('Металл черепица','м²',4200,1005,200),('Гипс сылақ','т',22000,19,8),
            ('Электр кабелі ВВГ 3×2,5','м',390,3530,300),('Жылу оқшаулағыш минвата','м²',1900,1900,250),
        ]
        for name,unit,price,stock,min_stock in material_data:
            db.execute('UPDATE materials SET unit_price=? WHERE name=? AND unit_price=0',(price,name))
            db.execute('''INSERT INTO materials(name,unit,unit_price,stock,min_stock)
                SELECT ?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM materials WHERE name=?)''',
                (name,unit,price,stock,min_stock,name))

        sample_works = [
            ('№12 балабақша','Кірпіш қалау','Құрманғалиев Дәурен Асқарұлы','2026-09-15',290),
            ('Жеке тұрғын үй (коттедж)','Шатыр жабу','Жақсыбеков Ерлан Болатұлы','2026-09-03',260),
            ('«Береке» сауда орталығы','Монолитті қабырға құю','Сәрсенова Динара Ермекқызы','2026-08-11',540),
            ('№94 мектептің спорт залы','Электр желісін тарту','Құрманғалиев Дәурен Асқарұлы','2026-07-21',1800),
            ('Аялдама павильондары (12 дана)','Электр желісін тарту','Сәрсенова Динара Ермекқызы','2026-07-10',600),
            ('№12 балабақша','Іргетасқа бетон құю','Құрманғалиев Дәурен Асқарұлы','2026-06-28',380),
            ('Аялдама павильондары (12 дана)','Шатыр жабу','Сәрсенова Динара Ермекқызы','2026-06-20',240),
            ('Жеке тұрғын үй (коттедж)','Кірпіш қалау','Жақсыбеков Ерлан Болатұлы','2026-06-15',120),
            ('№12 балабақша','Арматура байлау','Құрманғалиев Дәурен Асқарұлы','2026-06-10',22),
            ('№94 мектептің спорт залы','Сылақ жұмыстары','Құрманғалиев Дәурен Асқарұлы','2026-06-05',2100),
            ('Аялдама павильондары (12 дана)','Іргетасқа бетон құю','Сәрсенова Динара Ермекқызы','2026-05-15',36),
            ('«Жайлау» тұрғын үй кешені, 1-кезек','Кірпіш қалау','Жақсыбеков Ерлан Болатұлы','2026-05-14',610),
            ('№12 балабақша','Жер қазу жұмыстары','Құрманғалиев Дәурен Асқарұлы','2026-05-05',1500),
            ('«Береке» сауда орталығы','Іргетасқа бетон құю','Сәрсенова Динара Ермекқызы','2026-04-20',690),
            ('«Береке» сауда орталығы','Арматура байлау','Сәрсенова Динара Ермекқызы','2026-04-02',48),
            ('№94 мектептің спорт залы','Шатыр жабу','Құрманғалиев Дәурен Асқарұлы','2026-03-18',1450),
            ('«Жайлау» тұрғын үй кешені, 1-кезек','Монолитті қабырға құю','Құрманғалиев Дәурен Асқарұлы','2026-02-21',320),
            ('№94 мектептің спорт залы','Арматура байлау','Құрманғалиев Дәурен Асқарұлы','2026-02-17',60),
            ('№12 балабақша','Электр желісін тарту','Жақсыбеков Ерлан Болатұлы','2026-02-03',390),
            ('Астық қоймасы','Жер қазу жұмыстары','Жақсыбеков Ерлан Болатұлы','2025-10-01',260),
            ('«Жайлау» тұрғын үй кешені, 1-кезек','Іргетасқа бетон құю','Құрманғалиев Дәурен Асқарұлы','2026-02-10',240),
            ('Астық қоймасы','Кірпіш қалау','Жақсыбеков Ерлан Болатұлы','2025-10-12',125),
        ]
        for object_name,work_name,employee_name,work_date,volume in sample_works:
            object_row=db.execute('SELECT id FROM objects WHERE name=?',(object_name,)).fetchone()
            work_row=db.execute('SELECT id FROM work_types WHERE name=?',(work_name,)).fetchone()
            employee_row=db.execute('SELECT id FROM employees WHERE full_name=?',(employee_name,)).fetchone()
            if not (object_row and work_row and employee_row):
                continue
            db.execute('''INSERT INTO works(object_id,work_type_id,employee_id,work_date,volume)
                SELECT ?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM works WHERE object_id=? AND work_type_id=? AND work_date=?)''',
                (object_row['id'],work_row['id'],employee_row['id'],work_date,volume,object_row['id'],work_row['id'],work_date))
        db.commit()


def totals():
    db = get_db()
    return db.execute("""SELECT o.id, o.name, o.budget, o.status,
        COALESCE((SELECT SUM(w.volume * wt.unit_price) FROM works w JOIN work_types wt ON wt.id=w.work_type_id WHERE w.object_id=o.id),0) AS spent
        FROM objects o""").fetchall()


@app.route("/")
def dashboard():
    return redirect(url_for('objects'))


@app.route('/overview')
def overview():
    db = get_db()
    rows = totals()
    spent = sum(r['spent'] for r in rows)
    return render_template('dashboard.html', active='overview', projects=rows,
        project_count=len(rows), active_count=sum(r['status']=='жүргізілуде' for r in rows),
        total_budget=sum(r['budget'] for r in rows), spent=spent,
        workers=db.execute('SELECT COUNT(*) FROM employees').fetchone()[0],
        materials=db.execute('SELECT * FROM materials ORDER BY name').fetchall(),
        recent=db.execute("SELECT w.work_date,o.name AS project,wt.name AS work,w.volume,wt.unit,w.volume*wt.unit_price AS cost FROM works w JOIN objects o ON o.id=w.object_id JOIN work_types wt ON wt.id=w.work_type_id ORDER BY w.work_date DESC LIMIT 6").fetchall())


@app.route('/objects', methods=['GET','POST'])
def objects():
    db = get_db()
    if request.method == 'POST':
        name=request.form.get('name','').strip(); address=request.form.get('address','').strip()
        budget=request.form.get('budget','0'); customer=request.form.get('customer_id','')
        if not name or not address:
            flash('Атауы мен мекенжайын толтырыңыз.','error')
        else:
            try:
                amount=float(budget)
                start_date=date.fromisoformat(request.form.get('start_date',''))
                end_raw=request.form.get('plan_end_date','').strip()
                end_date=date.fromisoformat(end_raw) if end_raw else None
                if not math.isfinite(amount) or amount <= 0:
                    raise ValueError('budget must be a positive finite number')
                if end_date and end_date < start_date:
                    raise ValueError('planned end date must not be before start date')
                object_type=request.form.get('object_type','әлеуметтік')
                if object_type not in ('әлеуметтік','тұрғын үй','коммерциялық','инфрақұрылым'):
                    raise ValueError('unknown object type')
                db.execute("INSERT INTO objects(name,address,object_type,customer_id,start_date,plan_end_date,budget,status) VALUES (?,?,?,?,?,?,?,'жоспарлануда')",
                    (name,address,object_type,int(customer),start_date.isoformat(),end_date.isoformat() if end_date else None,amount))
                db.commit(); flash('Жаңа нысан қосылды.','success'); return redirect(url_for('objects'))
            except (ValueError, sqlite3.IntegrityError):
                db.rollback()
                flash('Мәліметтерді тексеріңіз: күндер дұрыс болуы, бюджет оң сан болуы және тапсырыс беруші таңдалуы керек.','error')
    q=request.args.get('q','').strip(); status=request.args.get('status',''); object_type=request.args.get('object_type','')
    sql="SELECT o.*,c.name AS customer,COALESCE((SELECT SUM(w.volume*wt.unit_price) FROM works w JOIN work_types wt ON wt.id=w.work_type_id WHERE w.object_id=o.id),0) AS spent FROM objects o JOIN customers c ON c.id=o.customer_id WHERE 1=1"
    params=[]
    if q: sql += " AND (o.name LIKE ? OR o.address LIKE ?)"; params += [f'%{q}%',f'%{q}%']
    if status: sql += " AND o.status=?"; params.append(status)
    if object_type: sql += " AND o.object_type=?"; params.append(object_type)
    rows=db.execute(sql+" ORDER BY o.id",params).fetchall()
    selected_id=request.args.get('edit',type=int)
    selected=db.execute('SELECT * FROM objects WHERE id=?',(selected_id,)).fetchone() if selected_id else None
    return render_template('objects.html',active='objects',objects=rows,customers=db.execute('SELECT * FROM customers ORDER BY name').fetchall(),q=q,status=status,object_type=object_type,selected=selected)


@app.route('/objects/edit', methods=['POST'])
def edit_object():
    db=get_db()
    try:
        object_id=int(request.form.get('object_id',''))
        amount=float(request.form.get('budget','0'))
        start=date.fromisoformat(request.form.get('start_date',''))
        end_raw=request.form.get('plan_end_date','').strip()
        end=date.fromisoformat(end_raw) if end_raw else None
        status=request.form.get('status','')
        object_type=request.form.get('object_type','')
        if not math.isfinite(amount) or amount<=0 or (end and end<start): raise ValueError
        if status not in ('жоспарлануда','жүргізілуде','аяқталды','тоқтатылды'): raise ValueError
        if object_type not in ('әлеуметтік','тұрғын үй','коммерциялық','инфрақұрылым'): raise ValueError
        cursor=db.execute('''UPDATE objects SET name=?,address=?,object_type=?,customer_id=?,start_date=?,plan_end_date=?,budget=?,status=? WHERE id=?''',
            (request.form['name'].strip(),request.form['address'].strip(),object_type,int(request.form['customer_id']),start.isoformat(),end.isoformat() if end else None,amount,status,object_id))
        if cursor.rowcount==0: raise ValueError
        db.commit(); flash('Нысан мәліметі жаңартылды.','success')
    except (ValueError, KeyError, sqlite3.IntegrityError):
        db.rollback(); flash('Нысанды жаңарту мүмкін болмады. Енгізілген мәліметтерді тексеріңіз.','error')
    return redirect(url_for('objects'))


@app.route('/objects/delete', methods=['POST'])
def delete_object():
    object_id=request.form.get('object_id',type=int)
    if not object_id:
        flash('Алдымен нысанды таңдаңыз.','error')
    else:
        cur=get_db().execute('DELETE FROM objects WHERE id=?',(object_id,)); get_db().commit()
        flash('Нысан және оған тіркелген жазбалар жойылды.' if cur.rowcount else 'Нысан табылмады.', 'success' if cur.rowcount else 'error')
    return redirect(url_for('objects'))


@app.route('/works', methods=['GET','POST'])
def works():
    db=get_db()
    if request.method=='POST':
        try:
            object_id=int(request.form.get('object_id','')); work_type_id=int(request.form.get('work_type_id',''))
            employee_raw=request.form.get('employee_id',''); employee_id=int(employee_raw) if employee_raw else None
            volume=float(request.form.get('volume','0')); work_date=date.fromisoformat(request.form.get('work_date',''))
            if not math.isfinite(volume) or volume<=0: raise ValueError
            db.execute('INSERT INTO works(object_id,work_type_id,employee_id,work_date,volume) VALUES (?,?,?,?,?)',(object_id,work_type_id,employee_id,work_date.isoformat(),volume))
            db.commit(); flash('Орындалған жұмыс тіркелді.','success'); return redirect(url_for('works'))
        except (ValueError, sqlite3.IntegrityError):
            db.rollback(); flash('Жұмыс мәліметтерін тексеріңіз.','error')
    object_filter=request.args.get('object_id',type=int)
    sql='''SELECT w.*,o.name AS object,wt.name AS work,wt.unit,wt.unit_price,
        COALESCE(e.full_name,'—') AS employee,w.volume*wt.unit_price AS cost
        FROM works w JOIN objects o ON o.id=w.object_id JOIN work_types wt ON wt.id=w.work_type_id
        LEFT JOIN employees e ON e.id=w.employee_id'''
    params=[]
    if object_filter:
        sql+=' WHERE w.object_id=?'; params.append(object_filter)
    rows=db.execute(sql+' ORDER BY w.work_date DESC,w.id DESC',params).fetchall()
    return render_template('works.html',active='works',works=rows,
        selected_object_id=object_filter,
        objects=db.execute('SELECT id,name FROM objects ORDER BY id').fetchall(),
        work_types=db.execute('SELECT * FROM work_types ORDER BY name').fetchall(),
        employees=db.execute("SELECT * FROM employees WHERE position LIKE '%прораб%' ORDER BY full_name").fetchall())


@app.route('/materials')
def materials():
    rows=get_db().execute('''SELECT m.*,COALESCE(SUM(mu.quantity),0) AS used FROM materials m
        LEFT JOIN material_usage mu ON mu.material_id=m.id GROUP BY m.id ORDER BY m.id''').fetchall()
    return render_template('materials.html',active='materials',materials=rows,low_stock=sum(m['stock'] <= m['min_stock'] for m in rows),inventory_value=sum(m['stock']*m['unit_price'] for m in rows),objects=get_db().execute('SELECT id,name FROM objects ORDER BY id').fetchall())


@app.route('/materials/use', methods=['POST'])
def use_material():
    db=get_db()
    try:
        material_id=int(request.form.get('material_id','')); object_id=int(request.form.get('object_id',''))
        quantity=float(request.form.get('quantity','0')); usage_date=date.fromisoformat(request.form.get('usage_date',''))
        if not math.isfinite(quantity) or quantity<=0: raise ValueError
        cur=db.execute('UPDATE materials SET stock=stock-? WHERE id=? AND stock>=?',(quantity,material_id,quantity))
        if cur.rowcount==0: raise ValueError('not enough stock')
        db.execute('INSERT INTO material_usage(object_id,material_id,usage_date,quantity) VALUES (?,?,?,?)',(object_id,material_id,usage_date.isoformat(),quantity))
        db.commit(); flash('Материал шығыны тіркелді. Қойма қалдығы жаңартылды.','success')
    except (ValueError, sqlite3.IntegrityError):
        db.rollback(); flash('Қоймада материал жеткіліксіз немесе мәліметтер қате.','error')
    return redirect(url_for('materials'))


@app.route('/team')
def team():
    rows=get_db().execute("SELECT e.*,COUNT(w.id) AS jobs FROM employees e LEFT JOIN works w ON w.employee_id=e.id GROUP BY e.id ORDER BY jobs DESC,e.full_name").fetchall()
    return render_template('team.html',active='team',employees=rows)


@app.route('/reports')
def reports():
    db=get_db(); report=request.args.get('type','projects')
    valid={'projects','statuses','customers','foremen','works','materials'}
    if report not in valid: report='projects'
    projects=db.execute('''SELECT o.id,o.name,c.name AS customer,o.budget,o.status,
        COALESCE((SELECT SUM(w.volume*wt.unit_price) FROM works w JOIN work_types wt ON wt.id=w.work_type_id WHERE w.object_id=o.id),0) AS work_cost,
        COALESCE((SELECT SUM(mu.quantity*m.unit_price) FROM material_usage mu JOIN materials m ON m.id=mu.material_id WHERE mu.object_id=o.id),0) AS material_cost
        FROM objects o JOIN customers c ON c.id=o.customer_id ORDER BY o.id''').fetchall()
    data={
      'projects':projects,
      'statuses':db.execute('SELECT status,COUNT(*) AS count,COALESCE(SUM(budget),0) AS budget FROM objects GROUP BY status ORDER BY status').fetchall(),
      'customers':db.execute('SELECT c.name,COUNT(o.id) AS count,COALESCE(SUM(o.budget),0) AS budget FROM customers c LEFT JOIN objects o ON o.customer_id=c.id GROUP BY c.id ORDER BY budget DESC').fetchall(),
      'foremen':db.execute('SELECT e.full_name,COUNT(w.id) AS count,COALESCE(SUM(w.volume*wt.unit_price),0) AS cost FROM employees e LEFT JOIN works w ON w.employee_id=e.id LEFT JOIN work_types wt ON wt.id=w.work_type_id GROUP BY e.id ORDER BY count DESC,e.full_name').fetchall(),
      'works':db.execute("SELECT substr(w.work_date,1,7) AS month,COUNT(*) AS count,SUM(w.volume*wt.unit_price) AS cost FROM works w JOIN work_types wt ON wt.id=w.work_type_id GROUP BY substr(w.work_date,1,7) ORDER BY month DESC").fetchall(),
      'materials':db.execute('SELECT m.name,m.unit,COALESCE(SUM(mu.quantity),0) AS quantity,m.stock,m.unit_price FROM materials m LEFT JOIN material_usage mu ON mu.material_id=m.id GROUP BY m.id ORDER BY quantity DESC').fetchall(),
    }
    labels={'projects':'Объектілер бойынша шығындар','statuses':'Мәртебелер бойынша объектілер','customers':'Тапсырыс берушілер бойынша','foremen':'Прорабтардың жүктемесі','works':'Айлар бойынша орындалған жұмыстар','materials':'Ең көп жұмсалған материалдар'}
    return render_template('reports.html',active='reports',report=report,data=data[report],labels=labels)


@app.route('/status/<int:object_id>',methods=['POST'])
def set_status(object_id):
    status=request.form.get('status')
    if status not in ('жоспарлануда','жүргізілуде','аяқталды','тоқтатылды'):
        flash('Мәртебе жарамсыз.','error')
    else:
        cursor=get_db().execute('UPDATE objects SET status=? WHERE id=?',(status,object_id)); get_db().commit()
        flash('Нысан мәртебесі жаңартылды.' if cursor.rowcount else 'Нысан табылмады.', 'success' if cursor.rowcount else 'error')
    return redirect(request.referrer or url_for('objects'))


@app.route('/export')
def export_csv():
    import csv, io
    from flask import Response
    data=io.StringIO(newline=''); writer=csv.writer(data); writer.writerow(['Нысан','Тапсырыс беруші','Бюджет (₸)','Орындалған жұмыстар құны (₸)','Мәртебе'])
    for row in get_db().execute("SELECT o.name,c.name,o.budget,COALESCE(SUM(w.volume*wt.unit_price),0),o.status FROM objects o JOIN customers c ON c.id=o.customer_id LEFT JOIN works w ON w.object_id=o.id LEFT JOIN work_types wt ON wt.id=w.work_type_id GROUP BY o.id ORDER BY o.name"):
        writer.writerow(row)
    return Response('\ufeff'+data.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=qurylys-report.csv'})


if __name__ == '__main__':
    init_db()
    app.run(host='127.0.0.1',port=int(os.environ.get('PORT','5050')),debug=os.environ.get('FLASK_DEBUG') == '1')
