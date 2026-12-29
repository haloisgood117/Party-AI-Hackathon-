"""Member B. Checks that a value really comes from the patient's words. No AI here."""
import re

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
                "seventeen", "eighteen", "nineteen"]
# Longer number words with one letter missing or two swapped, such as "sevn" or "eihgt".
MISSPELLED = {}
for _n, _word in enumerate(NUMBER_WORDS):
    if len(_word) >= 5:
        for _i in range(len(_word)):
            MISSPELLED[_word[:_i] + _word[_i + 1:]] = _n
            MISSPELLED[_word[:_i] + _word[_i + 1:_i + 2] + _word[_i] + _word[_i + 2:]] = _n
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90}

# Ways to say zero without a number. "It doesn't hurt much" is not one of them.
ZERO = re.compile(
    r"\bno pain\b|\bpain[- ]free\b|\bnone\b|\bnot in (any )?pain\b|\bnot hurting\b|\bnothing hurts\b"
    r"|\b(doesn't|does not|isn't|not) hurt(ing)?\b(?! (much|a lot|as|that|too|like|so))"
    r"|^nothing\b(?! (helps|works|new|has|changed|much|like))"
    r"|\bno sleep\b|\bnot a wink\b|\b(didn't|did not|couldn't|haven't) (sleep|slept)( at all)?\W*$|\bnot at all\b")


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
    # A minus sign counts only at the start of a number, so "3-4" is 3 and 4.
    numbers = {float(n) for n in re.findall(r"(?:(?<!\w)-)?\d+(?:\.\d+)?", text)}
    for n, word in enumerate(NUMBER_WORDS):
        if re.search(rf"\b{word}\b", text):
            numbers.add(n)
    for word, ten in TENS.items():
        if re.search(rf"\b{word}\b", text):
            numbers.add(ten)
        numbers |= {ten + n for n in range(1, 10) if re.search(rf"\b{word}[- ]{NUMBER_WORDS[n]}\b", text)}
    numbers |= {MISSPELLED[word] for word in re.findall(r"[a-z]+", text) if word in MISSPELLED}
    if ZERO.search(text.strip()):
        numbers.add(0)
    if re.search(r"\ban hour\b", text):
        numbers.add(1)
    if re.search(r"\b(midnight|noon)\b", text):
        numbers.add(12)
    return numbers


def hours_were_said(hours, text):
    """Did the patient say this length of sleep, in hours or in minutes?"""
    said, plain = numbers_in(text), _plain(text)
    if re.search(r"\bmin(ute)?s?\b", plain) and any(abs(n / 60 - hours) < 0.01 for n in said):
        return True  # "90 minutes" is 1.5
    if hours < 1 and re.search(r"\b(half an|quarter)", plain):
        return hours in (0.25, 0.5, 0.75)
    return int(hours) in said and (hours >= 1 or hours == 0)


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
