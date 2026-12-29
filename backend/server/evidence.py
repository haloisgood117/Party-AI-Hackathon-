"""Member B. Checks that a value really comes from the patient's words. No AI here."""
import re

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six",
                "seven", "eight", "nine", "ten", "eleven", "twelve"]


def _plain(text):
    # Swaps one character for one, so positions still match the original text.
    text = re.sub(r"[’‘`´]", "'", text)
    text = re.sub(r"[“”]", '"', text)
    text = re.sub(r"\s", " ", text)
    return re.sub(r"[A-Z]", lambda letter: letter.group().lower(), text)


def find_quote(text, quote):
    """Return the patient's own words if the quote is really in the reply, or None."""
    quote = quote.strip()
    position = _plain(text).find(_plain(quote))
    if not quote or position < 0:
        return None
    return text[position:position + len(quote)]


def numbers_in(text):
    """Every number the patient said, in digits or in words."""
    text = _plain(text)
    numbers = {float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)}
    numbers |= {n for n, word in enumerate(NUMBER_WORDS) if re.search(rf"\b{word}\b", text)}
    if re.search(r"\b(no pain|none|no sleep|not at all|didn't sleep)\b", text):
        numbers.add(0)
    if re.search(r"\ban hour\b", text):
        numbers.add(1)
    if re.search(r"\b(midnight|noon)\b", text):
        numbers.add(12)
    return numbers


def hours_between(start, end, awake_minutes, text):
    """Work out sleep from times such as "23:00" and "06:30", or return None."""
    start, end, said = _clock(start), _clock(end), numbers_in(text)
    if start is None or end is None:
        return None
    if not all(int(h) in said or (int(h) % 12 or 12) in said for h in (start, end)):
        return None  # the patient never said these times
    return (end - start) % 24 - (awake_minutes or 0) / 60


def _clock(time):
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", time or "")
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        return None
    return int(match[1]) + int(match[2]) / 60
