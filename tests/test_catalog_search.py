def test_catalog_search_by_year(client):
    response = client.get('/', query_string={'q': '1813'})
    assert response.status_code == 200
    assert 'Results for “1813”' in response.get_data(as_text=True)
    assert '>1 book</p>' in response.get_data(as_text=True)

    response = client.get('/api/books', query_string={'q': ' 1813 ', 'genre': 'Classic'})
    assert [book['title'] for book in response.json] == ['Pride and Prejudice']
    assert client.get('/api/books?q=1813&genre=Fantasy').json == []
    assert client.get('/api/books?q=181').json == []


def test_catalog_search_by_category(client):
    response = client.get('/api/books', query_string={'q': ' SCIENCE FICTION '})
    assert [book['title'] for book in response.json] == ['Frankenstein', 'The Time Machine']
