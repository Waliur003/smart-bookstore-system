"""Curated extra demo books for the Smart Bookstore.

Metadata is descriptive sample data, not live inventory or historical retail prices.
Run ``python scripts/expand_catalog.py`` once to import; the operation is idempotent.
"""
import re

# (title, author, genre, publication year, price in cents, initial stock, original short blurb)
EXTRA_BOOKS = [
    ('Dracula', 'Bram Stoker', 'Horror', 1897, 1699, 14, 'Letters and journals recount the struggle against Count Dracula.'),
    ('The Picture of Dorian Gray', 'Oscar Wilde', 'Classic', 1890, 1599, 10, 'A portrait reflects the consequences of an unusual bargain.'),
    ('Moby-Dick', 'Herman Melville', 'Adventure', 1851, 1899, 11, 'A sea captain pursues a legendary white whale.'),
    ('Little Women', 'Louisa May Alcott', 'Classic', 1868, 1799, 12, 'Four sisters navigate family, work and growing up.'),
    ('A Tale of Two Cities', 'Charles Dickens', 'Historical Fiction', 1859, 1699, 10, 'Lives intertwine across London and revolutionary Paris.'),
    ('Great Expectations', 'Charles Dickens', 'Classic', 1861, 1599, 9, 'A young man discovers the complications of wealth and ambition.'),
    ('Oliver Twist', 'Charles Dickens', 'Classic', 1838, 1499, 13, 'An orphan searches for safety in nineteenth-century London.'),
    ('Wuthering Heights', 'Emily Brontë', 'Gothic', 1847, 1599, 10, 'A turbulent story of two families on the Yorkshire moors.'),
    ('The Count of Monte Cristo', 'Alexandre Dumas', 'Adventure', 1844, 1999, 7, 'An imprisoned sailor plans a far-reaching return.'),
    ('The Three Musketeers', 'Alexandre Dumas', 'Adventure', 1844, 1699, 10, 'Friendship and intrigue test a young swordsman in France.'),
    ('Treasure Island', 'Robert Louis Stevenson', 'Adventure', 1883, 1299, 15, 'A treasure map draws a boy into a dangerous voyage.'),
    ('Strange Case of Dr Jekyll and Mr Hyde', 'Robert Louis Stevenson', 'Horror', 1886, 1399, 12, 'A London mystery explores a divided personality.'),
    ('The War of the Worlds', 'H. G. Wells', 'Science Fiction', 1898, 1499, 13, 'An invasion upends ordinary life in southern England.'),
    ('The Invisible Man', 'H. G. Wells', 'Science Fiction', 1897, 1399, 14, 'A scientist struggles with the consequences of invisibility.'),
    ('Twenty Thousand Leagues Under the Seas', 'Jules Verne', 'Science Fiction', 1870, 1899, 9, 'Explorers travel beneath the sea aboard a remarkable vessel.'),
    ('Around the World in Eighty Days', 'Jules Verne', 'Adventure', 1872, 1499, 11, 'A wager launches an ambitious journey across the world.'),
    ('Journey to the Center of the Earth', 'Jules Verne', 'Science Fiction', 1864, 1499, 12, 'An expedition follows a mysterious route beneath the earth.'),
    ('The Secret Garden', 'Frances Hodgson Burnett', 'Children', 1911, 1299, 13, 'A neglected garden becomes a place of friendship and change.'),
    ('A Little Princess', 'Frances Hodgson Burnett', 'Children', 1905, 1299, 12, 'A girl faces dramatic changes in her life at boarding school.'),
    ('Anne of Green Gables', 'L. M. Montgomery', 'Children', 1908, 1599, 15, 'An imaginative orphan finds a new home and community.'),
    ('The Call of the Wild', 'Jack London', 'Adventure', 1903, 1299, 14, 'A dog adapts to life during the Klondike gold rush.'),
    ('White Fang', 'Jack London', 'Adventure', 1906, 1399, 11, 'An animal navigates the boundary between wilderness and people.'),
    ('The Scarlet Letter', 'Nathaniel Hawthorne', 'Historical Fiction', 1850, 1499, 9, 'A woman confronts judgment in colonial New England.'),
    ('The Adventures of Tom Sawyer', 'Mark Twain', 'Children', 1876, 1399, 15, 'A resourceful boy finds adventure on the Mississippi River.'),
    ('Adventures of Huckleberry Finn', 'Mark Twain', 'Adventure', 1884, 1599, 13, 'A boy travels the Mississippi with an escaped enslaved man.'),
    ('The Wonderful Adventures of Nils', 'Selma Lagerlöf', 'Fantasy', 1906, 1499, 8, 'A boy travels across Sweden with a flock of geese.'),
    ('The Hound of the Baskervilles', 'Arthur Conan Doyle', 'Mystery', 1902, 1599, 14, 'Sherlock Holmes investigates a strange case on the moors.'),
    ('The Moonstone', 'Wilkie Collins', 'Mystery', 1868, 1699, 10, 'A missing diamond sets a complicated mystery in motion.'),
    ('The Woman in White', 'Wilkie Collins', 'Mystery', 1859, 1699, 10, 'A chance meeting draws a teacher into a dangerous conspiracy.'),
    ('The Legend of Sleepy Hollow', 'Washington Irving', 'Horror', 1820, 1199, 16, 'A schoolteacher encounters unsettling local folklore.'),
]


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.casefold()).strip('-')


def expand_catalog(repo):
    """Add missing demo titles; preserve user edits and avoid duplicate imports."""
    def txn(db):
        known_titles = {b['title'].casefold() for b in db['books']}
        known_ids = {b['id'] for b in db['books']}
        added = 0
        for title, author, genre, year, price, stock, description in EXTRA_BOOKS:
            if title.casefold() in known_titles:
                continue
            new_id = 'extra-' + slug(title)
            if new_id in known_ids:
                raise ValueError(f'ID collision: {new_id}')
            db['books'].append({
                'id': new_id, 'title': title, 'author': author, 'genre': genre,
                'published_year': year, 'price_cents': price, 'stock': stock,
                'description': description, 'cover_url': '', 'rating': 0,
                'order_flag': 'normal', 'sold': 0,
            })
            known_titles.add(title.casefold())
            known_ids.add(new_id)
            added += 1
        return added
    return repo.commit(txn)
