from .conftest import csrf, login


def test_voice_page_offers_commands_and_visual_fallback(client):
    response = client.get('/voice')
    assert response.status_code == 200
    for content in (b'voice-command-form', b'voice-repeat', b'Confirm purchase', b'Browse visually'):
        assert content in response.data


def test_voice_commands_can_use_existing_cart_and_checkout(client):
    login(client, 'rc1')
    books = client.get('/api/books?q=Frankenstein').json
    book_id = books[0]['id']
    added = client.post(f'/cart/add/{book_id}', data={'_csrf': csrf(client), 'quantity': '1'}, follow_redirects=True)
    assert b'Frankenstein' in added.data
    assert b'Place order' in added.data
    receipt = client.post('/checkout', data={'_csrf': csrf(client)}, follow_redirects=True)
    assert b'Purchase completed' in receipt.data
