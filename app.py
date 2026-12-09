import os, secrets, sqlite3
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash
app=Flask(__name__)
app.secret_key=os.getenv('SECRET_KEY') or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
DB=os.getenv('DATABASE_PATH',os.path.join(app.instance_path,'shop.db'))
def db():
    if 'db' not in g:
        g.db=sqlite3.connect(DB); g.db.row_factory=sqlite3.Row; g.db.execute('PRAGMA foreign_keys=ON')
    return g.db
@app.teardown_appcontext
def close(e):
    if 'db' in g: g.db.close()
def init():
    os.makedirs(os.path.dirname(os.path.abspath(DB)),exist_ok=True)
    d=db(); d.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,name TEXT,password TEXT,admin INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT,description TEXT,price INTEGER,stock INTEGER,active INTEGER DEFAULT 1); CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users(id),address TEXT,total INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS items(order_id INTEGER REFERENCES orders(id),name TEXT,price INTEGER,qty INTEGER);''')
    if not d.execute('SELECT 1 FROM products').fetchone():
        d.executemany('INSERT INTO products(name,description,price,stock) VALUES(?,?,?,?)',[('Wireless Headphones','Comfortable everyday listening',1499,20),('Backpack','Lightweight laptop backpack',899,30),('Desk Lamp','Adjustable LED desk lamp',699,15),('Mechanical Keyboard','Compact typing keyboard',2499,10),('Water Bottle','Reusable steel bottle',499,25),('USB Hub','Four-port USB hub',799,20)])
    email=os.getenv('ADMIN_EMAIL'); password=os.getenv('ADMIN_PASSWORD')
    if email and password and len(password)>=8 and not d.execute('SELECT 1 FROM users WHERE email=?',(email.lower(),)).fetchone(): d.execute('INSERT INTO users(email,name,password,admin) VALUES(?,?,?,1)',(email.lower(),'Administrator',generate_password_hash(password)))
    d.commit()
with app.app_context(): init()
@app.before_request
def protect():
    if 'csrf' not in session: session['csrf']=secrets.token_hex(24)
    if request.method=='POST' and not secrets.compare_digest(session['csrf'],request.form.get('csrf','')): abort(400)
    g.user=db().execute('SELECT * FROM users WHERE id=?',(session.get('uid'),)).fetchone()
def auth(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        if not g.user: return redirect(url_for('login'))
        return fn(*a,**kw)
    return wrapped
def admin_only(fn):
    @wraps(fn)
    @auth
    def wrapped(*a,**kw):
        if not g.user['admin']: abort(403)
        return fn(*a,**kw)
    return wrapped
@app.route('/')
def home():
    q=request.args.get('q',''); products=db().execute('SELECT * FROM products WHERE active=1 AND name LIKE ? ORDER BY id DESC',('%'+q+'%',)).fetchall(); return render_template('shop.html',page='home',products=products,q=q)
@app.route('/product/<int:id>')
def product(id):
    p=db().execute('SELECT * FROM products WHERE id=? AND active=1',(id,)).fetchone()
    if not p: abort(404)
    return render_template('shop.html',page='product',p=p)
@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='POST':
        name=request.form.get('name','').strip(); email=request.form.get('email','').strip().lower(); pw=request.form.get('password','')
        if not name or '@' not in email or len(pw)<8: flash('Enter valid details and a password of at least 8 characters.')
        else:
            try:
                db().execute('INSERT INTO users(name,email,password) VALUES(?,?,?)',(name,email,generate_password_hash(pw))); db().commit(); return redirect(url_for('login'))
            except sqlite3.IntegrityError: db().rollback(); flash('Email already registered.')
    return render_template('shop.html',page='register')
@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        u=db().execute('SELECT * FROM users WHERE email=?',(request.form.get('email','').strip().lower(),)).fetchone()
        if u and check_password_hash(u['password'],request.form.get('password','')):
            cart=session.get('cart',{}); session.clear(); session.update(uid=u['id'],cart=cart); return redirect(url_for('home'))
        flash('Invalid credentials.')
    return render_template('shop.html',page='login')
@app.post('/logout')
def logout(): session.clear(); return redirect(url_for('home'))
@app.post('/cart/<int:id>')
def update_cart(id):
    p=db().execute('SELECT * FROM products WHERE id=? AND active=1',(id,)).fetchone(); cart=session.get('cart',{}); key=str(id)
    try: qty=int(request.form.get('qty',1))
    except ValueError: abort(400)
    if request.form.get('mode')=='add': qty+=cart.get(key,0)
    if qty<=0: cart.pop(key,None)
    elif p and qty<=p['stock']: cart[key]=qty
    else: flash('Requested quantity unavailable.')
    session['cart']=cart; return redirect(url_for('cart'))
def cart_rows():
    rows=[]
    for key,qty in session.get('cart',{}).items():
        p=db().execute('SELECT * FROM products WHERE id=?',(key,)).fetchone()
        if p: rows.append(dict(p,qty=qty,subtotal=p['price']*qty))
    return rows
@app.route('/cart')
def cart():
    rows=cart_rows(); return render_template('shop.html',page='cart',rows=rows,total=sum(r['subtotal'] for r in rows))
@app.route('/checkout',methods=['GET','POST'])
@auth
def checkout():
    rows=cart_rows(); total=sum(r['subtotal'] for r in rows)
    if not rows: return redirect(url_for('cart'))
    if request.method=='POST':
        address=request.form.get('address','').strip()
        if not address: flash('Address required.'); return redirect(url_for('checkout'))
        d=db()
        try:
            d.execute('BEGIN IMMEDIATE'); rows=cart_rows(); total=sum(r['subtotal'] for r in rows)
            if not rows: raise ValueError()
            for r in rows:
                if d.execute('UPDATE products SET stock=stock-? WHERE id=? AND active=1 AND stock>=?',(r['qty'],r['id'],r['qty'])).rowcount!=1: raise ValueError()
            oid=d.execute('INSERT INTO orders(user_id,address,total) VALUES(?,?,?)',(g.user['id'],address,total)).lastrowid
            d.executemany('INSERT INTO items VALUES(?,?,?,?)',[(oid,r['name'],r['price'],r['qty']) for r in rows]); d.commit(); session.pop('cart',None); flash('Order placed successfully!'); return redirect(url_for('orders'))
        except ValueError: d.rollback(); flash('Stock changed. Update your cart.'); return redirect(url_for('cart'))
    return render_template('shop.html',page='checkout',total=total)
@app.route('/orders')
@auth
def orders():
    rows=db().execute('SELECT * FROM orders WHERE user_id=? ORDER BY id DESC',(g.user['id'],)).fetchall(); return render_template('shop.html',page='orders',orders=[(r,db().execute('SELECT * FROM items WHERE order_id=?',(r['id'],)).fetchall()) for r in rows])
@app.route('/admin',methods=['GET','POST'])
@admin_only
def admin():
    if request.method=='POST':
        try:
            name=request.form['name'].strip(); desc=request.form['description'].strip(); price=int(request.form['price']); stock=int(request.form['stock']); id=int(request.form.get('id',0)); active=int(request.form.get('active',1))
            if not name or price<1 or stock<0 or active not in (0,1): raise ValueError()
            if id: db().execute('UPDATE products SET name=?,description=?,price=?,stock=?,active=? WHERE id=?',(name,desc,price,stock,active,id))
            else: db().execute('INSERT INTO products(name,description,price,stock,active) VALUES(?,?,?,?,?)',(name,desc,price,stock,active))
            db().commit(); flash('Product saved.')
        except (ValueError,KeyError): flash('Invalid product details.')
        return redirect(url_for('admin'))
    return render_template('shop.html',page='admin',products=db().execute('SELECT * FROM products').fetchall(),orders=db().execute('SELECT * FROM orders ORDER BY id DESC').fetchall())
@app.get('/api/products')
def api(): return jsonify([dict(r) for r in db().execute('SELECT * FROM products WHERE active=1')])
if __name__=='__main__': app.run()
