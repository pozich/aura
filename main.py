import sqlite3

from db import connection
from db.CRUD.books import BookRepository
from db.CRUD.categories import CategoryRepository


def read_id(prompt):
    while True:
        try:
            value = int(input(prompt))
        except ValueError:
            print("введи целое число")
            continue
        if value > 0:
            return value
        print("ID должен быть больше нуля")


def add_book(books):
    title = input("название книги: ").strip()
    author = input("автор: ").strip()

    try:
        book_id = books.add(title, author)
    except ValueError as error:
        print(error)
        return

    print(f"Книга добавлена. ID: {book_id}")


def update_book(books):
    id = read_id("ID книги: ")
    title = input("новое название: ").strip()
    author = input("новый автор: ").strip()
    changed = books.update(id, title, author)

    if not changed:
        print("книга не изменилась")
        return

    print(f"книга изменена")


def delete_book(books):
    id = read_id("ID книги: ")

    if not books.delete(id):
        print("книга не удалена")
        return

    print(f"книга успешно удалена")


def show_books(books):
    books_list = books.list()
    if not books_list:
        print("библиотека пуста")
        return

    for book in books_list:
        print(f"{book.id}. {book.title} - {book.author}")


def search_book(books):
    query = input("ищем: ").strip()

    library = books.search(query)
    if not library:
        print("ниче не нашли")
    else:
        for book in library:
            print(f"{book.id}. {book.author} - {book.title}, {book.category_title}")


def add_category(categories):
    title = input("название категории: ").strip()

    try:
        category_id = categories.add(title)
    except ValueError as error:
        print(error)
        return
    except sqlite3.IntegrityError:
        print("категория уже существует")
        return

    print(f"Категория {title} добавлена")


def update_category(categories):
    id = read_id("ID категории: ")
    title = input("новое название: ").strip()
    try:
        changed = categories.update(id, title)
    except sqlite3.IntegrityError:
        print("категория уже так называется, дэбил")

    print(f"категория изменена")


def delete_category(categories):
    id = read_id("ID категории: ")

    if not categories.delete(id):
        print("категория не удалена")
        return

    print(f"категория успешно удалена")


def show_categories(categories):
    categories_list = categories.list()
    if not categories_list:
        print("категорий нет")
        return

    for category in categories_list:
        print(f"{category.id}. {category.title}")


def search_category(categories):
    query = input("ищем: ").strip()

    library = categories.search(query)
    if not library:
        print("ниче не нашли")
    else:
        for category in library:
            print(f"{category.id}. {category.title}")


def set_book_category(books, categories):
    book_id = read_id("ID книги: ")
    category_id = read_id("ID категории: ")

    try:
        changed = books.set_category(book_id, category_id)
    except sqlite3.IntegrityError:
        print("книга не найдена")
        return

    print(f"Книга {book_id} добавлена в категорию {category_id}")


def run_menu(books, categories):
    while True:
        choice = input("выбор:").strip()
        match choice:
            case "0":
                return
            case "1":
                add_book(books)
            case "2":
                update_book(books)
            case "3":
                delete_book(books)
            case "4":
                show_books(books)
            case "5":
                search_book(books)
            case "6":
                add_category(categories)
            case "7":
                update_category(categories)
            case "8":
                delete_category(categories)
            case "9":
                show_categories(categories)
            case "10":
                search_category(categories)
            case "11":
                set_book_category(books, categories)


def main():
    db = connection.connect()
    try:
        connection.init_db(db)
        books = BookRepository(db)
        categories = CategoryRepository(db)
        run_menu(books, categories)
    finally:
        db.close()


if __name__ == "__main__":
    main()
