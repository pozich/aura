def required_text(value, label):
    value = value.strip()
    if not value:
        raise ValueError(f"Заполни поле {label}")
    return value
