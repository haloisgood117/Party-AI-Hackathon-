"""Member B. Checks that a value really comes from the patient's words. No AI here.

The AI's quote has to support its value by itself. "It was 8 yesterday, today it's 5"
contains an 8, but the 8 is not today's pain. When a check fails the value is dropped
and the chat asks again, which is always safer than saving a guess.
"""
import re

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
                "seventeen", "eighteen", "nineteen"]
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90}

# Every word that means a number, with longer ones also misspelled: one letter missing
# or two swapped, such as "sevn" or "eihgt".
WORDS = {}
for _n, _word in enumerate(NUMBER_WORDS):
    if len(_word) >= 5:
        for _i in range(len(_word)):
            WORDS[_word[:_i] + _word[_i + 1:]] = _n
            WORDS[_word[:_i] + _word[_i + 1:_i + 2] + _word[_i] + _word[_i + 2:]] = _n
WORDS |= {word: n for n, word in enumerate(NUMBER_WORDS)}

# Ways to say zero without a number. "It doesn't hurt much" is not one of them.
ZERO = re.compile(
    r"\bno pain\b|\bpain[- ]free\b|\bnone\b|\bnot in (any )?pain\b|\bnot hurting\b|\bnothing hurts\b"
    r"|\b(doesn't|does not|isn't|not) hurt(ing)?\b(?! (much|a lot|as|that|too|like|so))"
    r"|^nothing\b(?! (helps|works|new|has|changed|much|like))"
    r"|\bno sleep\b|\bnot a wink\b|\b(didn't|did not|couldn't|haven't) (sleep|slept)( at all)?\W*$|\bnot at all\b")

NUMBER = r"\d+(?:\.\d+)?"
HOURS = r"(?:h|hrs?|hours?)"
MINUTES = r"(?:m|mins?|minutes?)"


# ---------- Quotes ----------

def find_quote(text, quote):
    """Return the patient's own words if the quote is really in the reply, or None."""
    quote, plain = quote.strip(), _plain(text)
    if not quote:
        return None
    # Whole words only, so "head" is not a quote from "headache".
    before = r"(?<!\w)" if quote[0].isalnum() else ""
    after = r"(?!\w)" if quote[-1].isalnum() else ""
    match = re.search(before + re.escape(_plain(quote)) + after, plain)
    return text[match.start():match.end()] if match else None


def symptom_is_theirs(text, quote):
    """False for "no fever", or for a symptom that belongs to someone else."""
    before = _plain(text)[:_plain(text).find(_plain(quote))]
    clause = re.split(r"[.;!?,]|\b(?:but|and)\b", before)[-1]
    denied = re.search(r"\b(no|not|without|never|don't have|haven't got|haven't had)( an?| any| more)?\s*$", clause)
    someone_else = re.search(r"\b(my|his|her|their) (son|daughter|kids?|child|children|baby|husband|wife|partner|mum|mom|dad|mother"
                             r"|father|brother|sister|friend|neighbou?r|dog|cat)('s)?\b", clause)
    return not denied and not someone_else


# ---------- Mood ----------

def mood_fits(value, quote):
    """If they used a word from the scale, the AI may be one step away from it, but no more."""
    words = _plain(quote)
    if re.search(r"\b(not|n't|never|but|than)\b|n't\b", words):
        return True  # "not good" needs the AI's reading
    labels = re.findall(r"\b(very low|very good|low|okay|ok|good)\b", words)
    scale = {"very low": 1, "low": 2, "okay": 3, "ok": 3, "good": 4, "very good": 5}
    return len(set(labels)) != 1 or abs(scale[labels[0]] - value) <= 1


# ---------- Pain ----------

def pain_was_said(value, quote, text):
    """Is this the score the patient gives for now?"""
    quote, text = _new_value_only(_numbers_as_digits(quote)), _new_value_only(_numbers_as_digits(text))
    # Check the full reply even if the model clipped "not 3" down to "3".
    scores_text = _without_lengths(text)
    if any(value in _scores(words) for words in _ruled_out(scores_text)):
        return False
    if value == 0 and ZERO.search(quote.strip()):
        return True
    # A short quote like "6" can hide the unit in "6 hours".
    if value not in _scores(quote) or value not in _scores(scores_text):
        return False
    if _is_a_choice(value, text) or _was_corrected(value, text):
        return False
    # "Started at 7, it's a 4 now": only the 4 is said about now.
    today = [_scores(part) for part in re.split(r"[.;,](?!\d)|\bbut\b", text) if re.search(r"\b(now|today)\b", part)]
    if any(today) and not any(value in scores for scores in today):
        return False
    past = re.search(r"\b(yesterday|last (night|week|time|month)|earlier|before|was|used to)\b", quote)
    now = re.search(r"\b(now|today|currently|still|it's|is)\b", quote)
    return not past or bool(now)


def _scores(text):
    """Numbers that could be a score. "5 mg", "7:30" and "6 hours" are something else."""
    # The scale in "3/10" or "3 out of ten" is not a second score.
    text = re.sub(r"(?<=\d)\s*(?:/|out of)\s*10\b", " ", text)
    unit = rf"(?!\s*(?:mg|ml|g|pills?|tablets?|times|days?|weeks?|am|pm|{HOURS}|{MINUTES})\b)(?!\d|[:.]\d)"
    return {float(n) for n in re.findall(rf"(?<![\d:.])((?:(?<!\w)-)?{NUMBER}){unit}", text)}


# ---------- Sleep ----------

def hours_were_said(hours, quote, text):
    """Did the patient say exactly this length of sleep? "5 and a half" is not 5."""
    quote, text = _new_value_only(_numbers_as_digits(quote)), _new_value_only(_numbers_as_digits(text))
    if hours == 0 and ZERO.search(quote.strip()):
        return True
    if _is_a_choice(hours, text) or _was_corrected(hours, text):
        return False
    if any(hours in _lengths(words) for words in _ruled_out(text)):
        return False
    # "Five" alone must not shorten "five and a half hours".
    return _matches_duration(hours, quote) and _matches_duration(hours, text)


def _matches_duration(hours, words):
    # When durations are explicit, other numbers may belong to another field.
    lengths = _lengths(words)
    if not lengths:
        if re.search(r"\bpain\b", words) and not re.search(r"\bsle\w+\b", words):
            return False
        lengths = _scores(words)
    # Same precision as supported_value, including 20 minutes -> 0.33 hours.
    return any(round(length, 2) == round(hours, 2) for length in lengths)


def hours_between(start, end, awake_minutes, text):
    """Work out sleep from times such as "23:00" and "06:30", or return None if they weren't said."""
    text = _numbers_as_digits(text)
    begin, finish, said = _clock(start), _clock(end), _times(text)
    if begin is None or finish is None:
        return None
    if not all((int(t) % 12, round(t % 1 * 60)) in said for t in (begin, finish)):
        return None
    awake = awake_minutes or 0
    if awake not in _minutes_awake(text):
        return None
    return (finish - begin) % 24 - awake / 60


def _lengths(text):
    """Lengths of time in hours: "7 hours 20 minutes", "5 and a half", "90 minutes", "half an hour"."""
    return [hours for _, hours in _find_lengths(text)]


def _without_lengths(text):
    for words, _ in _find_lengths(text):
        text = text.replace(words, " ", 1)
    return text


def _find_lengths(text):
    found = []

    def take(pattern, work_out):
        nonlocal text
        for match in re.finditer(pattern, text):
            found.append((match[0], work_out(match)))
        text = re.sub(pattern, " ", text)

    take(rf"\b({NUMBER})\s*{HOURS}\s*(?:and\s*)?(\d+)\s*{MINUTES}?\b(?!\s*{HOURS}\b)", lambda m: float(m[1]) + int(m[2]) / 60)
    take(rf"\b({NUMBER})\s*(?:{HOURS}\s*)?(?:and a half|½)(?:\s*{HOURS})?", lambda m: float(m[1]) + 0.5)
    take(r"\ban hour and a half\b", lambda m: 1.5)
    take(r"\b3 quarters of an hour\b", lambda m: 0.75)
    take(r"\bhalf an? hour\b", lambda m: 0.5)
    take(r"\b(?:a )?quarter of an hour\b", lambda m: 0.25)
    take(r"\ban hour\b", lambda m: 1)
    take(rf"\b({NUMBER})\s*{MINUTES}\b", lambda m: float(m[1]) / 60)
    take(rf"\b({NUMBER})\s*{HOURS}\b", lambda m: float(m[1]))
    return found


def _times(text):
    """Clock times the patient said, as (hour on a 12-hour clock, minutes)."""
    found = set()

    def take(pattern, work_out):
        nonlocal text
        found.update(work_out(match) for match in re.finditer(pattern, text))
        text = re.sub(pattern, " ", text)

    text = _without_lengths(text)
    take(r"\b(\d{1,2})[:.](\d{2})", lambda m: (int(m[1]) % 12, int(m[2])))
    take(r"\b(\d{2})(\d{2})\b", lambda m: (int(m[1]) % 12, int(m[2])))
    take(r"\bquarter past (\d{1,2})\b", lambda m: (int(m[1]) % 12, 15))
    take(r"\bquarter to (\d{1,2})\b", lambda m: ((int(m[1]) - 1) % 12, 45))
    take(r"\bhalf (?:past )?(\d{1,2})\b", lambda m: (int(m[1]) % 12, 30))
    take(r"\b(\d{1,2}) past (midnight|noon|\d{1,2})\b", lambda m: (0 if m[2] in ("midnight", "noon") else int(m[2]) % 12, int(m[1])))
    take(r"\b(\d{1,2}) ([1-5][05])\b", lambda m: (int(m[1]) % 12, int(m[2])))
    take(r"\b(?:midnight|noon)\b", lambda m: (0, 0))
    take(r"(?<!\d)(\d{1,2})(?!\d)", lambda m: (int(m[1]) % 12, 0))
    return found


def _minutes_awake(text):
    """How long awake in the night the patient's words allow. {0} if they gave no length."""
    lengths = [round(hours * 60) for hours in _lengths(text)]
    if not lengths:
        return {0}
    often = re.search(r"\b(twice|(\d+) times)\b", text)
    times = 1 if not often else 2 if often[1] == "twice" else int(often[2])
    return {length * times for length in lengths} | {sum(lengths)}


# ---------- Shared ----------

def _plain(text):
    # Swaps one character for one, so positions still match the original text.
    text = re.sub(r"[’‘`´]", "'", text)
    text = re.sub(r"[“”]", '"', text)
    text = re.sub(r"\s", " ", text)
    return re.sub(r"[A-Z]", lambda letter: letter.group().lower(), text)


def _numbers_as_digits(text):
    """ "Forty-five minutes" -> "45 minutes" """
    text = _plain(text)
    units = "|".join(NUMBER_WORDS[1:10])
    for word, ten in TENS.items():
        text = re.sub(rf"\b{word}[- ]({units})\b", lambda m: str(ten + NUMBER_WORDS.index(m[1])), text)
        text = re.sub(rf"\b{word}\b", str(ten), text)
    return re.sub(r"[a-z]+", lambda m: str(WORDS.get(m[0], m[0])), text)


def _ruled_out(text):
    """What the patient said it is not: "not 3", "isn't a 3", "instead of 7 hours"."""
    return re.findall(rf"\b(?:not|isn't|wasn't|instead of|rather than)\s+(?:an?\s+)?({NUMBER}(?:\s*{HOURS})?)\b(?![:.]\d)", text)


def _new_value_only(text):
    """ "Change my pain from 3 to 5" -> "change my pain 5". It is a correction, not a range."""
    a = r"(?:an? |the )?"
    return re.sub(rf"\b(chang\w*|switch|correct|update|went|gone)\b([^.;,\d]*?)(?:from )?{a}{NUMBER}(?:\s*{HOURS})? to {a}(?={NUMBER})",
                  r"\1\2", text)


def _is_a_choice(value, text):
    """They gave two numbers without picking one, such as "3 or 4" or "between 4 and 7"."""
    pairs = re.findall(rf"({NUMBER})\s*(?:{HOURS}\s*)?(?:or|to|-|–|/(?!\s*10\b))\s*(?:maybe |even )?({NUMBER})", text)
    pairs += re.findall(rf"between ({NUMBER}) and ({NUMBER})", text)
    return any(value in (float(a), float(b)) for a, b in pairs)


def _was_corrected(value, text):
    """They changed their mind, and this is the number they took back."""
    parts = re.split(r"\b(?:no wait|wait|actually|i mean|make it|make that|sorry|rather(?!\s+than\b)|more like)\b", text)
    last = _scores(parts[-1]) | set(_lengths(parts[-1]))
    return len(parts) > 1 and bool(last) and value not in last


def _clock(time):
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", time or "")
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        return None
    return int(match[1]) + int(match[2]) / 60
