import csv
from datetime import datetime, timedelta
from io import StringIO


def started_label(session):
    return datetime.fromtimestamp(session.started_at).strftime("%d.%m.%Y %H:%M")


def duration_label(seconds):
    hours, remaining = divmod(seconds, 3600)
    minutes, secs = divmod(remaining, 60)
    return f"{hours} ч {minutes} мин" if hours else f"{minutes} мин {secs} с"


def daily_reading(sessions, today, days=30):
    totals = {}
    for session in sessions:
        day = datetime.fromtimestamp(session.started_at).date()
        totals[day] = totals.get(day, 0) + session.seconds
    result = []
    for offset in range(days):
        day = today - timedelta(days=offset)
        result.append((day, totals.get(day, 0)))
    return result


def history_csv(sessions):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["Начало", "Книга", "Секунд чтения", "Страниц или разделов открыто"])
    for session in sessions:
        # A book title can originate from a user or an external catalogue.
        title = session.book_title
        if title.lstrip().startswith(("=", "+", "-", "@")):
            title = "'" + title
        writer.writerow([started_label(session), title, session.seconds, session.sections])
    return buffer.getvalue()


def reading_report(sessions):
    lines = [
        "Aura — отчёт о чтении", f"Сеансов — {len(sessions)}",
        f"Время чтения — {duration_label(sum(session.seconds for session in sessions))}", "",
    ]
    for session in sessions:
        lines.append(
            f"{started_label(session)} · {session.book_title} · "
            f"{duration_label(session.seconds)} · позиций открыто: {session.sections}"
        )
    return "\n".join(lines)


def expert_report(title, result):
    lines = ["Aura — отчёт об экспертной оценке", title, "", f"CR = {result['cr']:.3f}"]
    lines.extend(f"{criterion} — {weight:.1%}" for criterion, weight in result["weights"].items())
    lines.extend(("", "Рейтинг", "Первое место — " + ", ".join(result["leaders"])))
    for entry in result["ranking"]:
        values = ", ".join(f"{criterion} {value:.3f}" for criterion, value in entry["contributions"].items())
        lines.append(f"{entry['name']} — {entry['total']:.3f} ({values})")
    lines.extend(("", *result["warnings"]))
    return "\n".join(lines)
