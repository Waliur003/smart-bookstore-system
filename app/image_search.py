"""Search the catalog with a picture of a book cover.

Runs fully locally with Pillow. Each cover is reduced to two small fingerprints:
  * a difference hash (dHash) of the grayscale image, which captures the layout
    of light and dark areas (title block, artwork shapes), and
  * a coarse color histogram, which captures the cover's palette.
An uploaded picture gets the same fingerprints, and books are ranked by how
close they are. This tolerates resizing, recompression, small crops and
lighting changes, which is what a phone photo of a cover usually adds.
"""
import io
import re
import time
from pathlib import Path

from flask import current_app, url_for
from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError

from .services import BusinessError

HASH_SIZE = 8
BINS = 4
MIN_SCORE = 0.60   # below this a book is not a match at all
MAX_RESULTS = 5
CLOSE_TO_BEST = 0.12  # other books shown only if within this much of the best score

_cache = {}


def slug(title):
    return re.sub(r'[^a-z0-9]+', '-', title.casefold()).strip('-')


def bundled_cover_file(book):
    path = Path(current_app.static_folder) / 'img' / 'covers' / 'search' / (slug(book['title']) + '.jpg')
    return path if path.is_file() else None


def bundled_cover_url(book):
    path = bundled_cover_file(book)
    if path is not None:
        return url_for('static', filename='img/covers/search/' + path.name)
    return ''


def cover_file(book):
    """Path of the raster cover used for matching, or None when the book has none."""
    url = book.get('cover_url') or ''
    if url.startswith('/covers/'):
        path = Path(current_app.config['COVER_PATH']) / url.rsplit('/', 1)[-1]
    else:
        return bundled_cover_file(book)
    return path if path.is_file() else None


def open_image(data):
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise BusinessError('That file is not an image we can read. Try a JPG or PNG.')
    image = ImageOps.exif_transpose(image)
    return image.convert('RGB')


def trim(image):
    """Cut away a plain background around the cover, such as a table or a wall."""
    corner = image.getpixel((0, 0))
    background = Image.new('RGB', image.size, corner)
    diff = ImageChops.difference(image, background).convert('L').point(lambda v: 255 if v > 40 else 0)
    box = diff.getbbox()
    if box and (box[2] - box[0]) * (box[3] - box[1]) > 0.25 * image.width * image.height:
        return image.crop(box)
    return image


def stretch(image, cutoff=0.01, min_range=64):
    """Stretch each color channel to the full 0-255 range, ignoring the darkest and
    brightest 1% of pixels. A channel that is nearly flat is left alone, so plain
    areas are not turned into amplified noise."""
    bands = []
    for band in image.split():
        hist = band.histogram()
        skip = sum(hist) * cutoff
        low, seen = 0, 0
        while low < 255 and seen + hist[low] <= skip:
            seen += hist[low]; low += 1
        high, seen = 255, 0
        while high > 0 and seen + hist[high] <= skip:
            seen += hist[high]; high -= 1
        if high - low < min_range:
            bands.append(band)
        else:
            scale = 255 / (high - low)
            bands.append(band.point(lambda v: max(0, min(255, round((v - low) * scale)))))
    return Image.merge('RGB', bands)


def fingerprint(image):
    # Stretch each color channel to its full range, so a darker, brighter or
    # slightly tinted photo looks like the original cover again.
    image = stretch(image)
    gray = image.convert('L').resize((HASH_SIZE + 1, HASH_SIZE), Image.LANCZOS)
    px = list(gray.tobytes())
    bits = []
    for row in range(HASH_SIZE):
        for col in range(HASH_SIZE):
            left = px[row * (HASH_SIZE + 1) + col]
            right = px[row * (HASH_SIZE + 1) + col + 1]
            bits.append(left > right)
    small = image.resize((48, 72), Image.LANCZOS)
    hist = [0.0] * (BINS ** 3)
    raw = small.tobytes()
    for i in range(0, len(raw), 3):
        pixel = raw[i:i + 3]
        # Soft binning: each channel value is shared between its two nearest bins,
        # so a color sitting on a bin edge does not jump from one bin to the next.
        parts = []
        for value in pixel:
            x = value / 255 * (BINS - 1)
            low = min(int(x), BINS - 2)
            weight = x - low
            parts.append(((low, 1 - weight), (low + 1, weight)))
        for r, wr in parts[0]:
            for g, wg in parts[1]:
                for b, wb in parts[2]:
                    hist[r * BINS * BINS + g * BINS + b] += wr * wg * wb
    total = sum(hist)
    return bits, [h / total for h in hist]


def similarity(a, b):
    bits_a, hist_a = a
    bits_b, hist_b = b
    hash_score = 1 - sum(x != y for x, y in zip(bits_a, bits_b)) / len(bits_a)
    color_score = sum(min(x, y) for x, y in zip(hist_a, hist_b))
    return 0.5 * hash_score + 0.5 * color_score


def book_fingerprint(book):
    path = cover_file(book)
    if not path:
        return None
    key = (str(path), path.stat().st_mtime)
    if key not in _cache:
        with Image.open(path) as image:
            _cache[key] = fingerprint(ImageOps.exif_transpose(image).convert('RGB'))
    return _cache[key]


def search_by_image(db, data):
    """Return [(book, score)] for the books whose cover looks like the picture, best first."""
    if not data:
        raise BusinessError('Choose a picture of a book cover.')
    picture = open_image(data)
    # Try the picture as it is and with any plain background cut away, and keep the better score.
    probes = [fingerprint(picture), fingerprint(trim(picture))]
    results = []
    for book in db['books']:
        known = book_fingerprint(book)
        if known is None:
            continue
        score = max(similarity(probe, known) for probe in probes)
        if score >= MIN_SCORE:
            results.append((book, round(score, 3)))
    results.sort(key=lambda pair: pair[1], reverse=True)
    if results:
        # Keep only books that are nearly as close as the best one.
        best = results[0][1]
        results = [pair for pair in results if pair[1] >= best - CLOSE_TO_BEST]
    return results[:MAX_RESULTS]


def save_cover(data, book_id):
    """Store a staff-uploaded cover as a JPEG and return its public URL."""
    image = open_image(data)
    image.thumbnail((800, 1200))
    folder = Path(current_app.config['COVER_PATH'])
    folder.mkdir(parents=True, exist_ok=True)
    # A new name on every upload, so browsers never show an older cached cover.
    name = re.sub(r'[^A-Za-z0-9_-]', '', book_id) + '-' + str(int(time.time())) + '.jpg'
    image.save(folder / name, 'JPEG', quality=88)
    return '/covers/' + name
