from app.services import recommendations


def book(book_id, author, genre, sold=0, stock=5, flag='normal'):
    return {'id': book_id, 'title': book_id, 'author': author, 'genre': genre,
            'sold': sold, 'rating': 0, 'stock': stock, 'order_flag': flag}


def test_recommendations_use_purchase_and_rating_history():
    db = {
        'books': [
            book('purchased', 'Favorite author', 'Mystery'),
            book('same-author', 'Favorite author', 'Historical'),
            book('same-genre', 'Another author', 'Mystery'),
            book('popular', 'Popular author', 'Fantasy', sold=100),
            book('unavailable', 'Favorite author', 'Mystery', stock=0),
            book('restricted', 'Favorite author', 'Mystery', flag='no-order'),
        ],
        'orders': [{'account_id': 'customer', 'status': 'completed',
                    'lines': [{'book_id': 'purchased'}]}],
        'reviews': [{'account_id': 'customer', 'book_id': 'popular', 'stars': 1}],
    }
    assert [b['id'] for b in recommendations(db, 'customer')] == [
        'same-author', 'same-genre', 'popular'
    ]
    assert recommendations(db)[0]['id'] == 'popular'
    assert recommendations(db, 'new-customer') == recommendations(db)


def test_recommendations_consider_ratings_without_purchase_history():
    db = {
        'books': [book('rated', 'Author', 'Mystery'),
                  book('similar', 'Author', 'Fantasy'),
                  book('popular', 'Other', 'Classic', sold=100)],
        'orders': [],
        'reviews': [{'account_id': 'customer', 'book_id': 'rated', 'stars': 5}],
    }
    assert recommendations(db, 'customer')[0]['id'] == 'rated'
    assert recommendations(db, 'customer')[1]['id'] == 'similar'
    assert recommendations(db, 'other')[0]['id'] == 'popular'


def test_recommendations_fill_remaining_slots_with_previously_purchased_books():
    db = {
        'books': [book('purchased', 'Author', 'Mystery'), book('new', 'Author', 'Mystery')],
        'orders': [{'account_id': 'customer', 'status': 'completed',
                    'lines': [{'book_id': 'purchased'}]}],
        'reviews': [],
    }
    assert [b['id'] for b in recommendations(db, 'customer')] == ['new', 'purchased']
