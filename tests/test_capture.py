import re

import pytest
from .conftest import csrf

PAGES = ['/login', '/register']


def form_html(client, path):
    page = client.get(path).data.decode()
    action = 'action="%s"' % path
    start = page.index(action)
    return page[start:page.index('</form>', start)]


@pytest.mark.parametrize('path', PAGES)
def test_widget_without_demo_mode_hides_file_upload(client, app, path):
    app.config['DEMO_MODE'] = False
    form = form_html(client, path)
    assert 'data-capture' in form and 'data-drop' not in form
    [sample] = re.findall(r'<input type="file" name="sample"[^>]*>', form)
    assert ' hidden' in sample and 'aria-hidden="true"' in sample
    assert 'Or upload a file' not in form
    assert 'Turn on JavaScript to use your camera or microphone.' in form


@pytest.mark.parametrize('path', PAGES)
def test_widget_in_demo_mode_offers_upload(client, app, path):
    form = form_html(client, path)
    [sample] = re.findall(r'<input type="file" name="sample"[^>]*>', form)
    assert ' hidden' not in sample
    assert 'Or upload a file (demo mode only)' in form
    assert '<noscript>' not in form


@pytest.mark.parametrize('path, prefix', [('/login', 'login'), ('/register', 'register')])
def test_widget_markup(client, path, prefix):
    form = form_html(client, path)
    assert re.findall(r'name="method" value="(\w+)"', form) == ['face', 'voice']
    assert f'id="{prefix}-face"' in form and f'id="{prefix}-voice"' in form
    assert re.search(r'id="%s-face"[^>]*checked' % prefix, form)
    for hook in ('data-capture-start', 'data-capture-take', 'data-capture-retake', 'data-capture-video',
                 'data-capture-shot', 'data-capture-clip', 'data-capture-msg'):
        assert hook in form
    assert 'class="capture__stage" data-js hidden' in form   # shown only when the script runs
    assert 'enctype="multipart/form-data"' in client.get(path).data.decode()


def test_register_error_keeps_chosen_method(client, fake_models):
    client.get('/register')
    page = client.post('/register', data={'_csrf': csrf(client), 'name': 'Sam', 'method': 'voice'}).data.decode()
    assert re.search(r'id="register-voice"[^>]*checked', page)
    assert not re.search(r'id="register-face"[^>]*checked', page)


def test_picture_search_keeps_its_drop_zone(client):
    page = client.get('/search/image').data.decode()
    assert 'data-drop' in page and 'name="picture"' in page and 'data-capture' not in page
