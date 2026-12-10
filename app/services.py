import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from .biometrics import best_match, delete_enrollment, embed, save_enrollment
from .repository import BIOMETRIC_KINDS

class BusinessError(Exception):
    pass

def uid():
    return uuid.uuid4().hex[:14]

def now():
    return datetime.now(timezone.utc).isoformat()

def require_account(db, account_id, allowed=('RC','VC'), active=True):
    account = next((a for a in db['accounts'] if a['id']==account_id), None)
    if not account or account['role'] not in allowed:
        raise BusinessError('Not authorized for this action.')
    if active and account['balance_cents'] < 0:
        raise BusinessError('Account suspended due to a negative balance. Contact store staff.')
    if active and account['status'] != 'active':
        raise BusinessError('Account suspended. Browsing only.')
    return account

def add_funds(repo, account_id, amount):
    amount = str(amount).strip()
    if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,2})?", amount):
        raise BusinessError('Enter a positive dollar amount with up to two decimal places.')
    cents = int(Decimal(amount) * 100)
    if cents < 1 or cents > 1000000:
        raise BusinessError('Enter an amount between $0.01 and $10,000.00.')

    def txn(db):
        account = require_account(db, account_id)
        account['balance_cents'] += cents
        return cents

    return repo.commit(txn)


def discount(role, subtotal):
    if subtotal < 0:
        raise BusinessError('Invalid subtotal.')
    return int((Decimal(subtotal) * (Decimal('0.90') if role == 'VC' else Decimal('1')))
               .quantize(Decimal('1'), rounding=ROUND_HALF_UP))

def decade_of(year):
    return year - year % 10 if isinstance(year, int) else None

def parse_year(value):
    """Optional publication year: blank means unknown; otherwise a whole year up to this one."""
    if value in ('', None):
        return None
    try:
        year = int(value)
    except (TypeError, ValueError):
        raise BusinessError('Year must be a whole number, like 1847.')
    if not 1000 <= year <= datetime.now(timezone.utc).year:
        raise BusinessError('Year must be between 1000 and this year.')
    return year

def catalog(db, keyword='', genre='', author='', decade=None):
    keyword, genre, author = keyword.strip().casefold(), genre.strip().casefold(), author.strip().casefold()
    matches = []
    for book in db['books']:
        category = book['genre'].casefold()
        if genre and category != genre:
            continue
        if author and book['author'].casefold() != author:
            continue
        year = book.get('published_year')
        if decade is not None and decade_of(year) != decade:
            continue

        search_text = ' '.join(book[field] for field in ('title', 'author', 'description')).casefold()
        matches_year = year is not None and keyword == str(year)
        if keyword in search_text or keyword in category or matches_year:
            matches.append(book)

    return sorted(matches, key=lambda book: book['title'].casefold())

def purchase(repo, account_id, cart):
    if not isinstance(cart, dict) or not cart:
        raise BusinessError('Cart is empty.')
    def txn(db):
        acc = require_account(db, account_id)
        lookup = {b['id']: b for b in db['books']}
        subtotal, lines = 0, []
        for book_id, raw_qty in cart.items():
            if isinstance(raw_qty, bool) or not isinstance(raw_qty,int) or not 1 <= raw_qty <= 50:
                raise BusinessError('Quantity must be between 1 and 50.')
            b = lookup.get(book_id)
            if not b or b['stock'] < raw_qty or b['order_flag']=='no-order':
                raise BusinessError(f'Book unavailable or stock insufficient: {book_id}')
            subtotal += b['price_cents']*raw_qty
            lines.append({'book_id':book_id, 'quantity':raw_qty, 'unit_price_cents':b['price_cents']})
        total = discount(acc['role'], subtotal)
        fine = 100 if acc['balance_cents'] < total else 0
        for line in lines:
            lookup[line['book_id']]['stock'] -= line['quantity']
            lookup[line['book_id']]['sold'] += line['quantity']
        acc['balance_cents'] -= total+fine
        if acc['balance_cents'] < 0:
            acc['status'] = 'suspended'
        order = {'id':uid(),'account_id':account_id,'lines':lines,'subtotal_cents':subtotal,
                 'total_cents':total,'fine_cents':fine,'created_at':now(),'status':'completed'}
        db['orders'].append(order)
        for line in lines:
            book = lookup[line['book_id']]
            book['rating'], book['order_flag'] = weighted_rating(db, book['id'])
        orders = [o for o in db['orders'] if o['account_id']==account_id and o['status']=='completed']
        if acc['role']=='RC' and (len(orders)>3 or sum(o['total_cents'] for o in orders)>20000):
            acc['role']='VC'
            order['promoted_to_vip']=True
        return order
    return repo.commit(txn)

def valid_stars(stars):
    return type(stars) is int and 1 <= stars <= 5


def weighted_rating(db, book_id):
    reviews = [r for r in db['reviews'] if r['book_id']==book_id and valid_stars(r.get('stars'))]
    if not reviews:
        return 0, 'normal'
    orders = {(o['account_id'],line['book_id']) for o in db['orders'] if o['status']=='completed' for line in o['lines']}
    weights = [2 if (r['account_id'],book_id) in orders else 1 for r in reviews]
    avg=sum(r['stars']*w for r,w in zip(reviews, weights))/sum(weights)
    flag = 'normal'
    if len(reviews) > 3:
        if avg < 2:
            flag = 'no-order'
        elif avg > 4:
            flag = 'to-order'
    return round(avg, 2), flag

def submit_review(repo, account_id, book_id, stars, comment):
    if stars in ('',None):
        stars=None
    else:
        if isinstance(stars, str):
            try:
                stars = int(stars)
            except ValueError:
                raise BusinessError('Stars must be 1–5.')
        if not valid_stars(stars):
            raise BusinessError('Stars must be 1–5.')
    comment = str(comment or '').strip()
    if len(comment)>1500:
        raise BusinessError('Comment is too long.')
    if stars is None and not comment:
        raise BusinessError('Provide stars or a comment.')
    def txn(db):
        acc = require_account(db, account_id, ('RC', 'VC', 'SU')) if account_id is not None else None
        book = next((b for b in db['books'] if b['id']==book_id),None)
        if not book:
            raise BusinessError('Book not found.')
        taboo_words = sorted((word for word in db['taboo_words'] if word.strip()), key=len, reverse=True)
        censored, matches = comment, 0
        if taboo_words:
            alternatives = '|'.join(re.escape(word) for word in taboo_words)
            pattern = re.compile(r'(?<!\w)(?:' + alternatives + r')(?!\w)', re.IGNORECASE)
            censored, matches = pattern.subn(lambda match: '*' * len(match.group()), comment)
        blocked = matches > 3
        demoted = False
        if blocked and acc is not None:
            acc['offense_count'] += 1
            if acc['offense_count'] > 2:
                if acc['role'] == 'RC':
                    acc['status'] = 'suspended'
                elif acc['role'] == 'VC':
                    acc['role'] = 'RC'
                    demoted = True
        entry={'id':uid(),'account_id':account_id,'book_id':book_id,'stars':stars,
               'comment':'' if blocked else censored, 'staff_preview':censored if blocked else '', 'blocked':blocked,'taboo_count':matches,'created_at':now()}
        db['reviews'].append(entry)
        book['rating'],book['order_flag']=weighted_rating(db,book_id)
        return {
            'review': entry,
            'offense_count': acc['offense_count'] if acc is not None else None,
            'status': acc['status'] if acc is not None else None,
            'demoted': demoted,
        }
    return repo.commit(txn)

def record_view(repo, account_id, book_id):
    """Count one view of a book. Signed-in customers also get it in their browsing history."""
    def txn(db):
        book = next((b for b in db['books'] if b['id']==book_id), None)
        if not book:
            return None
        book['views'] = book.get('views', 0) + 1
        acc = next((a for a in db['accounts'] if a['id']==account_id), None)
        if acc and acc['role'] in ('RC','VC'):
            entry = next((v for v in db['views'] if v['account_id']==account_id and v['book_id']==book_id), None)
            if entry:
                entry['count'] += 1
                entry['last_viewed_at'] = now()
            else:
                db['views'].append({'account_id':account_id, 'book_id':book_id, 'count':1, 'last_viewed_at':now()})
        return book['views']
    return repo.commit(txn)

def popularity(book):
    """Store-wide score: how often a book was bought plus how often it was viewed."""
    return book['sold'] + book.get('views', 0)

def recommendations(db, account_id=None):
    eligible = [book for book in db['books']
                if book['stock'] > 0 and book['order_flag'] != 'no-order']
    account = next((a for a in db.get('accounts', []) if a['id'] == account_id), None)
    if account is not None and account['role'] == 'SU':
        # Super-users see the same store-wide top 3 as visitors.
        account_id = None
    books_by_id = {book['id']: book for book in db['books']}
    purchased = set()
    genre_scores = {}
    author_scores = {}

    def add_preference(book_id, weight):
        book = books_by_id.get(book_id)
        if book is not None:
            genre = book['genre'].casefold()
            author = book['author'].casefold()
            genre_scores[genre] = genre_scores.get(genre, 0) + weight
            author_scores[author] = author_scores.get(author, 0) + weight

    if account_id is not None:
        for order in db['orders']:
            if order['account_id'] != account_id or order['status'] != 'completed':
                continue
            for line in order['lines']:
                purchased.add(line['book_id'])
                add_preference(line['book_id'], 2)

        # Use the latest rating per title so repeated reviews do not amplify a preference.
        latest_ratings = {}
        for review in db['reviews']:
            if review['account_id'] == account_id and valid_stars(review.get('stars')):
                latest_ratings[review['book_id']] = review['stars']
        for book_id, stars in latest_ratings.items():
            add_preference(book_id, stars - 3)

        # Books the customer opened count too, but less than a purchase; repeat visits are capped.
        for view in db.get('views', []):
            if view['account_id'] == account_id:
                add_preference(view['book_id'], min(view['count'], 3) * 0.5)

    def rank(book):
        preference = (genre_scores.get(book['genre'].casefold(), 0)
                      + 2 * author_scores.get(book['author'].casefold(), 0))
        return (-preference, -popularity(book), -book['sold'], -book['rating'], book['title'].casefold())

    eligible.sort(key=rank)
    unpurchased = [book for book in eligible if book['id'] not in purchased]
    purchased_books = [book for book in eligible if book['id'] in purchased]
    return (unpurchased + purchased_books)[:3]

MAX_DEPOSIT_CENTS = 1_000_000  # $10,000.00 per deposit, to catch typing mistakes.

def deposit_cents(value, invalid):
    """Return a deposit as whole cents from an int or a digits-only string, else raise BusinessError(invalid)."""
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is not int or not 1 <= value <= MAX_DEPOSIT_CENTS:
        raise BusinessError(invalid)
    return value

def dollar_amount_cents(value):
    """Convert a decimal dollar form value to exact integer cents."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", value.strip()):
        raise BusinessError('Enter a dollar amount with up to two decimal places.')
    return int(Decimal(value.strip()) * 100)


def admin_action(repo, staff_id, action, data):
    data = dict(data)
    money_fields = {
        'add_book': ('price_dollars', 'price_cents'),
        'edit_book': ('price_dollars', 'price_cents'),
        'reinstate': ('deposit_dollars', 'deposit_cents'),
        'add_funds': ('amount_dollars', 'amount_cents'),
    }
    if action in money_fields:
        dollars_field, cents_field = money_fields[action]
        if dollars_field in data:
            cents = dollar_amount_cents(data[dollars_field])
            if action in ('reinstate', 'add_funds') and not 1 <= cents <= MAX_DEPOSIT_CENTS:
                raise BusinessError('Enter an amount between $0.01 and $10,000.00.')
            data[cents_field] = cents
    def txn(db):
        require_account(db,staff_id,('SU',))
        amount = warnings_removed = None
        if action=='add_book':
            title=str(data.get('title','')).strip()[:150]
            author=str(data.get('author','')).strip()[:150]
            genre=str(data.get('genre','')).strip()[:80]
            try: price=int(data.get('price_cents')); stock=int(data.get('stock'))
            except (TypeError,ValueError): raise BusinessError('Price and stock must be integers.')
            year=parse_year(data.get('published_year'))
            if not all((title,author,genre)) or price<=0 or stock<0: raise BusinessError('Invalid book fields.')
            b={'id':uid(),'title':title,'author':author,'genre':genre,'price_cents':price,'stock':stock,
               'description':str(data.get('description',''))[:1000],'published_year':year,'cover_url':'',
               'rating':0,'order_flag':'normal','sold':0}
            db['books'].append(b)
            target=b['id']
        elif action=='edit_book':
            b=next((x for x in db['books'] if x['id']==data.get('book_id')),None)
            if not b: raise BusinessError('Book not found.')
            for fld in ('title','author','genre','description'):
                if fld in data:
                    val=str(data[fld]).strip()
                    if not val and fld!='description': raise BusinessError('Required field empty.')
                    b[fld]=val[:1000 if fld=='description' else 150]
            for fld in ('stock','price_cents'):
                if fld in data and data[fld] not in ('',None):
                    try:val=int(data[fld])
                    except (ValueError,TypeError):raise BusinessError('Invalid numeric field.')
                    if val<0:raise BusinessError('Negative value not allowed.')
                    b[fld]=val
            if 'published_year' in data:
                b['published_year']=parse_year(data['published_year'])
            target=b['id']
        elif action in ('add_taboo','remove_taboo'):
            word=str(data.get('word','')).strip().casefold()
            if not word or len(word)>60: raise BusinessError('Invalid taboo word.')
            if action=='add_taboo' and word not in db['taboo_words']: db['taboo_words'].append(word)
            if action=='remove_taboo' and word in db['taboo_words']: db['taboo_words'].remove(word)
            target=word
        elif action=='reinstate':
            a=next((x for x in db['accounts'] if x['id']==data.get('account_id')),None)
            if not a or a['role']=='SU': raise BusinessError('Customer not found.')
            if a['status']=='active' and a['balance_cents']>=0:
                raise BusinessError('This account is not suspended.')
            if a['offense_count']>0:
                choice = data.get('warnings_removed')
                if type(choice) is str:
                    choice = {'1': 1, '2': 2}.get(choice)
                if type(choice) is not int or choice not in (1, 2):
                    raise BusinessError('Choose whether to remove 1 or 2 warnings.')
                warnings_removed = min(choice, a['offense_count'])
                a['offense_count'] -= warnings_removed
            if a['balance_cents']<0:
                amount = deposit_cents(data.get('deposit_cents'),
                                       'Enter a deposit in whole cents, up to $10,000.00.')
                if amount <= -a['balance_cents']:
                    raise BusinessError('The deposit must leave a positive balance.')
                a['balance_cents'] += amount
            a['status']='active'
            target=a['id']
        elif action=='set_cover':
            b=next((x for x in db['books'] if x['id']==data.get('book_id')),None)
            if not b: raise BusinessError('Book not found.')
            url=str(data.get('cover_url',''))
            if not url.startswith('/covers/'): raise BusinessError('Invalid cover image.')
            b['cover_url']=url
            target=b['id']
        elif action=='add_funds':
            a=next((x for x in db['accounts'] if x['id']==data.get('account_id')),None)
            if not a or a['role']=='SU': raise BusinessError('Customer not found.')
            if a['balance_cents']<0:
                raise BusinessError('This account has a negative balance. Use Reinstate to record a deposit and reopen it.')
            amount = deposit_cents(data.get('amount_cents'), 'Enter an amount in whole cents, from 1 to 1,000,000 ($10,000.00).')
            a['balance_cents'] += amount
            target=a['id']
        else: raise BusinessError('Unknown admin action.')
        entry={'id':uid(),'staff_id':staff_id,'action':action,'target':target,'created_at':now()}
        if amount is not None: entry['amount_cents']=amount
        if warnings_removed is not None: entry['warnings_removed']=warnings_removed
        db['audit'].append(entry)
        return target
    return repo.commit(txn)

UNUSABLE_SAMPLE = {
    'face': 'We could not use that photo. Use a clear photo with exactly one face in it.',
    'voice': 'We could not use that clip. Record at least two seconds of speech.',
}

ALREADY_REGISTERED = 'This face or voice is already registered.'
ALREADY_ENROLLED = 'Your account already has a face or voice for signing in. It cannot be changed.'

def _new_sample_vector(kind, sample_bytes, accounts):
    """Check a new enrollment sample and return its embedding.

    Refuses an unusable sample, and a face or voice that already matches one of `accounts`.
    """
    if kind not in BIOMETRIC_KINDS:
        raise BusinessError('Choose face or voice.')
    if not sample_bytes:
        raise BusinessError('Provide a face photo or voice clip.')
    vector = embed(kind, sample_bytes)
    if vector is None:
        raise BusinessError(UNUSABLE_SAMPLE[kind])
    if best_match(kind, vector, accounts):
        raise BusinessError(ALREADY_REGISTERED)
    return vector

def _save_sample(account_id, kind, sample_bytes, vector):
    try:
        save_enrollment(account_id, kind, sample_bytes, vector)
    except ValueError:
        raise BusinessError(UNUSABLE_SAMPLE[kind])

def create_enrolled_account(repo, name, role, kind, sample_bytes, created_by=None):
    """Create an active account enrolled with one face or voice sample; return the account.

    The sample is saved before the account is committed, and removed again if the commit
    fails. The duplicate check runs again inside the commit, so two sign-ups with the same
    face or voice cannot both succeed.
    """
    name = ' '.join(str(name or '').split())
    if not 1 <= len(name) <= 80:
        raise BusinessError('Enter a name of 1 to 80 characters.')
    if role not in ('RC', 'SU'):
        raise BusinessError('New accounts must be customers or store staff.')
    vector = _new_sample_vector(kind, sample_bytes, repo.read('accounts'))
    account_id = uid()
    _save_sample(account_id, kind, sample_bytes, vector)

    def txn(db):
        if created_by is not None:
            require_account(db, created_by, ('SU',))
        if best_match(kind, vector, db['accounts']):
            raise BusinessError(ALREADY_REGISTERED)
        account = {'id': account_id, 'name': name, 'role': role, 'status': 'active', 'balance_cents': 0,
                   'offense_count': 0, 'enrolled': {k: k == kind for k in BIOMETRIC_KINDS}}
        db['accounts'].append(account)
        db['audit'].append({'id': uid(), 'staff_id': created_by,
                            'action': 'register' if created_by is None else 'create_staff',
                            'target': account_id, 'created_at': now()})
        return account

    try:
        return repo.commit(txn)
    except BaseException:
        delete_enrollment(account_id, kind)
        raise

def register_visitor(repo, name, kind, sample_bytes):
    """Sign a visitor up as a registered customer with a $0 balance."""
    return create_enrolled_account(repo, name, 'RC', kind, sample_bytes)

def create_staff(repo, staff_id, name, kind, sample_bytes):
    """A signed-in SU creates another SU, enrolled with the new staff member's own face or voice.

    The staff check runs before any sample is processed, and again inside the commit.
    """
    require_account(repo.read(), staff_id, ('SU',))
    return create_enrolled_account(repo, name, 'SU', kind, sample_bytes, created_by=staff_id)

def enroll_account(repo, account_id, kind, sample_bytes):
    """Enroll one face or voice for a signed-in account that has none, such as a built-in demo account.

    Accounts made through sign-up or by staff are enrolled already, and an enrollment is never
    replaced. The account is checked before the sample is processed, and again inside the
    commit. The sample is saved first and removed again if the commit fails.
    """
    account = require_account(repo.read(), account_id, ('RC', 'VC', 'SU'))
    if any(account['enrolled'].values()):
        raise BusinessError(ALREADY_ENROLLED)
    others = lambda accounts: [a for a in accounts if a['id'] != account_id]
    vector = _new_sample_vector(kind, sample_bytes, others(repo.read('accounts')))
    try:
        _save_sample(account_id, kind, sample_bytes, vector)
    except FileExistsError:
        raise BusinessError(ALREADY_ENROLLED)

    def txn(db):
        account = require_account(db, account_id, ('RC', 'VC', 'SU'))
        if any(account['enrolled'].values()):
            raise BusinessError(ALREADY_ENROLLED)
        if best_match(kind, vector, others(db['accounts'])):
            raise BusinessError(ALREADY_REGISTERED)
        account['enrolled'][kind] = True
        db['audit'].append({'id': uid(), 'staff_id': None, 'action': 'enroll',
                            'target': account_id, 'created_at': now()})
        return account

    try:
        return repo.commit(txn)
    except BaseException:
        delete_enrollment(account_id, kind)
        raise
