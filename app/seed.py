from collections import Counter
from .repository import BIOMETRIC_KINDS
from .services import weighted_rating

BALANCE_POLICY = (
    'An overspending order completes with a $1 fine. A negative balance blocks sign-in '
    'until store staff record a deposit that leaves a positive balance and reopen the account.'
)

# Built-in demo accounts. Only these can use demo login, which skips the face and voice check.
SEED_IDS = ('rc1', 'vip1', 'su1')

# First publication years of the seeded titles.
PUBLISHED = {
    'Pride and Prejudice': 1813,
    'Frankenstein': 1818,
    'The Time Machine': 1895,
    'The Adventures of Sherlock Holmes': 1892,
    'Jane Eyre': 1847,
    'The Wonderful Wizard of Oz': 1900,
}
# Placeholder years that earlier versions of the seed data stored.
OLD_PLACEHOLDER_YEARS = (1813, 1895, 1900)

FUNDS_POLICY = {
    'id': 'funds', 'title': 'Adding funds',
    'text': 'New customer accounts start with a $0.00 balance. Customers add simulated funds on their '
            'account page, and store staff can also add funds to a customer account.',
}

def seed(repo):
    def apply(db):
        if db['accounts'] or db['books']:
            if not db.get('review_warning_counts_migrated'):
                warnings = Counter(review['account_id'] for review in db['reviews'] if review['blocked'])
                for account in db['accounts']:
                    account['offense_count'] = warnings[account['id']]
                db['review_warning_counts_migrated'] = True
            for account in db['accounts']:
                enrolled = account.setdefault('enrolled', {})
                if isinstance(enrolled, dict):
                    for kind in BIOMETRIC_KINDS:
                        enrolled.setdefault(kind, False)
            for book in db['books']:
                book['rating'], book['order_flag'] = weighted_rating(db, book['id'])
                if book['title'] in PUBLISHED and book.get('published_year') in OLD_PLACEHOLDER_YEARS:
                    book['published_year'] = PUBLISHED[book['title']]
            for policy in db['policies']:
                if (policy['id'] == 'balance' and
                        policy['text'] == 'An overspending order completes with a $1 fine, then a negative balance suspends purchasing.'):
                    policy['text'] = BALANCE_POLICY
            if not any(policy['id'] == FUNDS_POLICY['id'] for policy in db['policies']):
                db['policies'].append(dict(FUNDS_POLICY))
            return
        db['accounts'] = [
            {'id':'rc1','name':'Alex Customer','role':'RC','status':'active','balance_cents':25000,'offense_count':0,'enrolled':{'face':False,'voice':False}},
            {'id':'vip1','name':'Taylor VIP','role':'VC','status':'active','balance_cents':40000,'offense_count':0,'enrolled':{'face':False,'voice':False}},
            {'id':'su1','name':'Jordan Staff','role':'SU','status':'active','balance_cents':0,'offense_count':0,'enrolled':{'face':False,'voice':False}},
        ]
        db['review_warning_counts_migrated'] = True
        titles = [
            ('Pride and Prejudice','Jane Austen','Classic',1599,8,'A novel of manners and relationships.'),
            ('Frankenstein','Mary Shelley','Science Fiction',1399,12,'A foundational science fiction story.'),
            ('The Time Machine','H. G. Wells','Science Fiction',1299,10,'Time travel and a distant future.'),
            ('The Adventures of Sherlock Holmes','Arthur Conan Doyle','Mystery',1699,9,'Detective stories featuring Sherlock Holmes.'),
            ('Jane Eyre','Charlotte Brontë','Classic',1799,7,'A coming-of-age novel.'),
            ('The Wonderful Wizard of Oz','L. Frank Baum','Fantasy',1499,11,'A fantasy adventure in Oz.'),
        ]
        db['books'] = [dict(id=f'b{i}', title=t, author=a, genre=g, price_cents=p, stock=s, description=d,
                            published_year=PUBLISHED[t], cover_url='', rating=0, order_flag='normal', sold=0)
                       for i,(t,a,g,p,s,d) in enumerate(titles,1)]
        db['taboo_words'] = ['spamword','badword','rudephrase']
        db['policies'] = [
            {'id':'shipping','title':'Ordering','text':'This is a local academic demo. Purchases are simulated and no shipment is sent.'},
            {'id':'vip','title':'VIP','text':'VIP status starts after more than three completed purchases or more than $200 total spend. Future purchases get 10% off.'},
            {'id':'balance','title':'Balance','text':BALANCE_POLICY},
            dict(FUNDS_POLICY),
        ]
    repo.commit(apply)
