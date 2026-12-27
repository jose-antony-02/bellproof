"""Checks done by plain code, so we never have to take the AI's word for them."""

import re

WORD_NUMBERS = {
    "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
    "thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16",
    "seventeen": "17", "eighteen": "18", "nineteen": "19", "twenty": "20",
    "thirty": "30", "forty": "40", "fifty": "50", "hundred": "100",
    "thousand": "1000",
}

# Capitalised words that are ordinary English, not names to look up.
ORDINARY = set(
    "a an and as at built by each every for from how i i'm i've i'd if in it its "
    "made my no not now of on one or our so that the then there these this those to "
    "today we what when with you your also after before all most monday tuesday "
    "wednesday thursday friday saturday sunday january february march april may "
    "june july august september october november december added wrote".split()
)

# Names that count even as the first word of a sentence or in lower case.
KNOWN_TECH = set(
    "python java kotlin javascript typescript powershell sql sqlite postgres "
    "mysql mongodb redis docker kubernetes aws azure react django flask fastapi "
    "pandas numpy spark kafka airflow streamlit plotly tensorflow pytorch "
    "whisper ollama android windows linux github".split()
)

# A file ending is evidence that the language is used.
LANGUAGE_BY_SUFFIX = {
    ".py": "python", ".kt": "kotlin", ".java": "java", ".js": "javascript",
    ".ts": "typescript", ".ps1": "powershell", ".html": "html", ".css": "css",
    ".sql": "sql", ".ipynb": "python jupyter",
}


LINK = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|dev|app)/\S*", re.I)


def without_links(text):
    """A web address is full of numbers and names that claim nothing."""
    return LINK.sub(" ", text)


def version_end(word):
    """`sqlite3` in the code shows SQLite. Short words are left alone: `c1` does not show C."""
    return r"\d*" if len(word) >= 4 and word[-1].isalpha() else ""


def squash(text):
    """Lower-noise form: one space between words."""
    return " ".join(text.split())


def quote_in(quote, text):
    """True if the quoted words really are in the text."""
    wanted = squash(quote)
    if len(re.sub(r"\W", "", wanted)) < 6:
        return False  # too short to show anything
    return wanted in squash(text)


def numbers(text):
    text = re.sub(r"\d\ufe0f?\u20e3", "", text.lower())  # 1️⃣ is a bullet
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    found = set(re.findall(r"\d+(?:\.\d+)*", text))
    found.update(
        value for word, value in WORD_NUMBERS.items()
        if re.search(rf"\b{word}\b", text)
    )
    return found


def without_dates(text):
    """Commit dates are full of numbers that back nothing."""
    return re.sub(r"\b\d{4}-\d\d-\d\d\b", "", text)


def names(claim):
    """Words in the claim that look like names of things."""
    found = set()
    sentence_start = True
    for match in re.finditer(r"[A-Za-z][\w+#'.-]*", claim):
        word = match.group().rstrip(".'-")
        if word.endswith("'s"):
            word = word[:-2]
        lower = word.lower()
        before = claim[:match.start()].rstrip()
        sentence_start = not before or before[-1] in ".!?:"
        if not word or lower in ORDINARY:
            continue
        looks_like_name = (
            lower in KNOWN_TECH
            or any(c.isupper() for c in word[1:])
            or "_" in word
            or re.search(r"[A-Za-z]\.[A-Za-z]", word)
            or (word[0].isupper() and not sentence_start)
        )
        if looks_like_name:
            found.add(word)
    return found


def languages(paths):
    words = []
    for path in paths:
        for suffix, language in LANGUAGE_BY_SUFFIX.items():
            if path.lower().endswith(suffix):
                words.append(language)
    return " ".join(sorted(set(words)))


def missing_numbers(claim, cited_text):
    return sorted(numbers(without_links(claim)) - numbers(cited_text))


def missing_names(claim, evidence_text):
    haystack = evidence_text.lower()

    def one(name):  # "CSVs" is more than one CSV
        return (name[:-1] if re.fullmatch(r"[A-Z]{2,}s", name) else name).lower()

    return sorted(
        name for name in names(without_links(claim))
        if not re.search(rf"(?<![a-z0-9]){re.escape(one(name))}(?:s|es|{version_end(name)})(?![a-z0-9])", haystack)
    )
