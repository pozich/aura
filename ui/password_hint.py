def password_hint(password):
    if not password:
        return ""
    if len(password) < 12 or len(set(password.casefold())) < 6 or password.isdigit():
        return "Совет: используйте длинную фразу из нескольких разных слов."
    return ""
