import os
import secrets
from functools import wraps
from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from .config import Config
from .services import record_view
from .repository import Repository
from .seed import seed
from .services import decade_of
from .services import (BusinessError,add_funds,admin_action,catalog,purchase,recommendations,submit_review,valid_stars)
from .ai import answer
from .biometrics import recognize,BiometricUnavailable
from .image_search import save_cover,search_by_image

def create_app(test_config=None):
    app=Flask(__name__)
    app.config.from_object(Config)
    if test_config:app.config.update(test_config)
    if not app.config['TESTING'] and app.config['SECRET_KEY']=='dev-only-change-this-secret':
        app.logger.warning('Set SECRET_KEY environment variable before sharing access.')
    repo=Repository(app.config['DATA_PATH'])
    seed(repo)
    app.extensions['sbs_repo']=repo

    @app.before_request
    def load_user():
        g.db=repo.read()
        user_id=session.get('account_id')
        g.user=next((a for a in g.db['accounts'] if a['id']==user_id),None)
        if g.user and g.user['balance_cents'] < 0:
            session.pop('account_id', None)
            g.user = None
            flash('Your account has a negative balance. Contact store staff to reopen it.', 'error')
        if not session.get('csrf'):session['csrf']=secrets.token_hex(24)
        if request.method in ('POST','PUT','PATCH','DELETE'):
            token=request.form.get('_csrf') or request.headers.get('X-CSRF-Token')
            if not secrets.compare_digest(str(token or ''),session['csrf']):abort(400,'Invalid CSRF token')

    @app.context_processor
    def template_globals():return {'current_user':g.get('user'),'csrf_token':lambda:session['csrf']}

    @app.template_filter('money')
    def money(cents):return f'${cents/100:,.2f}'

    def required(*roles):
        def decorate(fn):
            @wraps(fn)
            def wrapped(*args,**kwargs):
                if not g.user:return redirect(url_for('login'))
                if g.user['status']!='active' or g.user['role'] not in roles:abort(403)
                return fn(*args,**kwargs)
            return wrapped
        return decorate

    @app.errorhandler(BusinessError)
    def handle_business_error(exc):
        flash(str(exc),'error')
        return redirect(request.referrer or url_for('index'))

    @app.errorhandler(403)
    def forbidden(exc):return render_template('message.html',title='Forbidden',message='You do not have permission for this action.'),403

    @app.route('/')
    def index():
        q=request.args.get('q','')[:120];genre=request.args.get('genre','')[:80]
        author=request.args.get('author','')[:150];decade=decade_arg()
        books=catalog(g.db,q,genre,author,decade)
        genres=sorted(set(b['genre'] for b in g.db['books']))
        authors=sorted(set(b['author'] for b in g.db['books']),key=lambda name:name.split()[-1].casefold())
        decades=sorted(set(decade_of(b.get('published_year')) for b in g.db['books'])-{None})
        current={'q':q,'genre':genre,'author':author,'decade':decade}
        def filter_url(**changes):
            # Link to the catalog with one filter changed and the others kept.
            args={k:v for k,v in dict(current,**changes).items() if v not in ('',None)}
            return url_for('index',**args)+'#shop'
        return render_template('catalog.html',books=books,q=q,genre=genre,genres=genres,author=author,authors=authors,
                               decade=decade,decades=decades,filter_url=filter_url,
                               suggested=recommendations(g.db,g.user['id'] if g.user else None))

    def decade_arg():
        try:return decade_of(int(request.args.get('decade','')))
        except ValueError:return None

    @app.route('/book/<book_id>')
    def book_details(book_id):
        book=next((b for b in g.db['books'] if b['id']==book_id),None)
        if not book:abort(404)
        seen=session.get('viewed',[])
        if book_id not in seen:
            # Count each book once per visit so refreshing a page does not inflate it.
            record_view(repo,g.user['id'] if g.user else None,book_id)
            session['viewed']=(seen+[book_id])[-200:]
        submissions = [r for r in g.db['reviews'] if r['book_id'] == book_id]
        reviews = [r for r in submissions if not r['blocked']]
        rated = [r for r in submissions if valid_stars(r.get('stars'))]
        return render_template('book.html', book=book, reviews=reviews, rated=rated)

    @app.route('/login',methods=['GET','POST'])
    def login():
        if request.method=='POST':
            method=request.form.get('method')
            if method=='demo':
                if not app.config['DEMO_MODE'] or request.remote_addr not in ('127.0.0.1','::1'):
                    abort(403)
                account_id=request.form.get('account_id')
                matched=next((a for a in g.db['accounts'] if a['id']==account_id),None)
            elif method in ('face','voice'):
                f=request.files.get('sample')
                if not f or not f.filename:
                    flash('Provide biometric sample.','error');return redirect(url_for('login'))
                try:matched_id=recognize(method,f.read(),g.db['accounts'])
                except (BiometricUnavailable,FileNotFoundError,TimeoutError,OSError) as exc:
                    flash('Biometric model unavailable: '+str(exc),'error');return redirect(url_for('login'))
                matched=next((a for a in g.db['accounts'] if a['id']==matched_id),None)
            else:matched=None
            if matched:
                if matched['balance_cents'] < 0:
                    flash('Sign-in denied because your balance is negative. Contact store staff to reopen your account.', 'error')
                    return redirect(url_for('login'))
                session.clear();session['account_id']=matched['id'];session['csrf']=secrets.token_hex(24)
                flash('Signed in as '+matched['name']+'.','success')
                return redirect(url_for('index'))
            flash('Login denied. No matching enrolled account.','error')
            return redirect(url_for('login'))
        return render_template('login.html',accounts=g.db['accounts'],demo=app.config['DEMO_MODE'])

    @app.post('/logout')
    def logout():
        session.clear();flash('Signed out.','success');return redirect(url_for('index'))

    @app.route('/cart')
    def cart():
        cart=session.get('cart',{})
        books={b['id']:b for b in g.db['books']}
        lines=[{'book':books[k],'quantity':v,'line_total':v*books[k]['price_cents']} for k,v in cart.items() if k in books]
        subtotal=sum(line['line_total'] for line in lines)
        total=(subtotal*90+50)//100 if g.user and g.user['role']=='VC' else subtotal
        return render_template('cart.html',lines=lines,subtotal=subtotal,total=total)

    @app.post('/cart/add/<book_id>')
    def add_cart(book_id):
        book=next((b for b in g.db['books'] if b['id']==book_id),None)
        if not book or book['order_flag']=='no-order' or book['stock']<1:abort(404)
        try:qty=int(request.form.get('quantity','1'))
        except ValueError:raise BusinessError('Invalid quantity.')
        cart=session.get('cart',{}).copy()
        if qty<1 or qty+cart.get(book_id,0)>50:raise BusinessError('Invalid cart quantity.')
        cart[book_id]=qty+cart.get(book_id,0)
        session['cart']=cart
        flash('Added to cart.','success');return redirect(url_for('cart'))

    @app.post('/cart/remove/<book_id>')
    def remove_cart(book_id):
        cart=session.get('cart',{}).copy();cart.pop(book_id,None);session['cart']=cart
        return redirect(url_for('cart'))

    @app.post('/checkout')
    @required('RC','VC')
    def checkout():
        receipt=purchase(repo,g.user['id'],session.get('cart',{}))
        session['cart']={}
        flash('Purchase completed. Order '+receipt['id'],'success')
        if receipt['fine_cents']:
            session.pop('account_id', None)
            flash('A $1.00 fine was charged and your account was suspended. Contact store staff to reopen it.', 'error')
            return redirect(url_for('index'))
        return redirect(url_for('account'))

    @app.post('/account/add-funds')
    @required('RC','VC')
    def deposit():
        try:
            cents = add_funds(repo, g.user['id'], request.form.get('amount', ''))
        except BusinessError as exc:
            flash(str(exc), 'error')
        else:
            flash(f'Added {money(cents)} to your simulated balance.', 'success')
        return redirect(url_for('account'))

    @app.route('/account')
    @required('RC','VC','SU')
    def account():
        orders=[o for o in g.db['orders'] if o['account_id']==g.user['id']]
        books={b['id']:b for b in g.db['books']}
        history=sorted((v for v in g.db['views'] if v['account_id']==g.user['id'] and v['book_id'] in books),
                       key=lambda v:v['last_viewed_at'],reverse=True)
        return render_template('account.html',orders=orders,viewed=[books[v['book_id']] for v in history][:4])

    @app.post('/book/<book_id>/review')
    def review(book_id):
        if g.user and g.user['status'] != 'active':
            abort(403)
        account_id = g.user['id'] if g.user else None
        result = submit_review(repo, account_id, book_id, request.form.get('stars'), request.form.get('comment'))
        entry = result['review']
        if entry['blocked']:
            flash('Your comment was blocked. You received one moderation warning.', 'error')
            if entry['stars'] is not None:
                flash('Your rating was recorded.', 'success')
        elif entry['taboo_count']:
            flash('Review submitted with taboo words censored.', 'success')
        else:
            flash('Review submitted.', 'success')

        if result['status'] == 'suspended':
            flash('Your account was suspended. Store staff can reinstate it.', 'error')
        if result['demoted']:
            flash('Your VIP status was removed. Your account is now a registered customer account.', 'error')
        return redirect(url_for('book_details', book_id=book_id))

    @app.route('/assistant',methods=['GET','POST'])
    def assistant():
        response=None;question=''
        if request.method=='POST':
            question=request.form.get('question','')[:1000]
            response=answer(g.db,g.user,question)
        return render_template('assistant.html',response=response,question=question)

    @app.route('/admin',methods=['GET','POST'])
    @required('SU')
    def admin():
        if request.method=='POST':
            action=request.form.get('action','')
            data=request.form.to_dict()
            admin_action(repo,g.user['id'],action,data)
            flash('Administrative change saved and audited.','success')
            return redirect(url_for('admin'))
        held = [account for account in g.db['accounts']
                if account['role'] != 'SU' and (account['status'] == 'suspended' or account['balance_cents'] < 0)]
        return render_template('admin.html',books=g.db['books'],held=held,
                               taboo_words=g.db['taboo_words'],audit=list(reversed(g.db['audit']))[:20])

    @app.route('/search/image',methods=['GET','POST'])
    def image_search():
        results=None
        if request.method=='POST':
            f=request.files.get('picture')
            results=search_by_image(g.db,f.read() if f else b'')
        return render_template('image_search.html',results=results)

    @app.post('/admin/book/<book_id>/cover')
    @required('SU')
    def upload_cover(book_id):
        if not any(b['id']==book_id for b in g.db['books']):abort(404)
        f=request.files.get('cover')
        if not f or not f.filename:raise BusinessError('Choose a cover image.')
        url=save_cover(f.read(),book_id)
        admin_action(repo,g.user['id'],'set_cover',{'book_id':book_id,'cover_url':url})
        flash('Cover updated. It can now be found with picture search.','success')
        return redirect(url_for('book_details',book_id=book_id))

    @app.get('/covers/<path:name>')
    def cover_image(name):return send_from_directory(app.config['COVER_PATH'],name)

    @app.route('/voice')
    def voice():return render_template('voice.html')

    @app.get('/api/books')
    def api_books():return jsonify(catalog(g.db,request.args.get('q',''),request.args.get('genre',''),
                                           request.args.get('author',''),decade_arg()))

    return app
