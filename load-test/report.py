"""Checks each bot reply against the customer's real bank data and writes the reports.

report.html  expected vs returned, with the phone number that was logged in
junit.xml    the same results as test cases, so Jenkins can show them and mark the build unstable
"""
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from html import escape

LANGUAGES = {"en": "English", "hi": "Hindi", "ta": "Tamil", "kn": "Kannada", "te": "Telugu",
             "ml": "Malayalam", "bn": "Bengali", "mr": "Marathi", "gu": "Gujarati"}
# What each kind of question means, and the word its English translation must contain.
MEANING = {"savings": "What is my savings account balance?", "current": "What is my current account balance?",
           "transactions": "Show me my last five transactions.", "loans": "What are my loan details?"}
KEYWORD = {"savings": "saving", "current": "current", "transactions": "transaction", "loans": "loan"}
LOAN_WORDS = ("loan", "लोन", "कर्ज", "ऋण", "கடன்", "லோன்", "ಸಾಲ", "ಲೋನ್", "లోన్", "రుణ", "ലോൺ", "വായ്പ",
              "লোন", "ঋণ", "લોન")

CORRECT, MISUNDERSTOOD, WRONG, NO_REPLY, MANUAL, UNCHECKED = (
    "Correct", "Misunderstood", "Wrong answer", "No reply", "Check by hand", "Not checked")
PROBLEMS = (MISUNDERSTOOD, WRONG, NO_REPLY)


def split_heard(heard, language):
    """The bot writes 'original (English translation)' for non-English speech."""
    match = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", heard, re.S) if language != "en" else None
    return (match[1], match[2]) if match else (heard, "")


def amounts(text):
    """Every number in the text, whatever digits or thousands separators it uses."""
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c
                   for c in text)
    return {round(float(n.replace(",", "")), 2) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def expected_answer(kind, bank):
    if kind == "loans":
        return "A list of the customer's loans, or that there are none"
    if kind not in MEANING or bank is None:
        return ""
    if kind == "transactions":
        return "; ".join(f"{a['type'].title()} account: " + ", ".join(f"{x:.2f}" for x in a["transactions"])
                         for a in bank) or "Say that there are no accounts"
    mine = [a for a in bank if a["type"] == kind.upper()]
    if mine:
        return f"{kind.title()} account balance: " + " or ".join(f"{a['balance']:.2f}" for a in mine)
    return f"Say that the customer has no {kind} account"


def judge(turn, kind, bank):
    """(result, why) for one question."""
    if turn["error"]:
        return NO_REPLY, f"No usable reply ({turn['error']})"
    if kind not in MEANING:
        return UNCHECKED, "The question has no kind in questions.txt"
    reply, found = turn["reply"], amounts(turn["reply"])
    english = turn["heard_in_english"]
    misheard = bool(english) and KEYWORD[kind] not in english.lower()

    def wrong(why):
        return (MISUNDERSTOOD, f'Translated as "{english}"') if misheard else (WRONG, why)

    if kind == "loans":
        listed = any(w in reply.lower() for w in LOAN_WORDS) and (1 in found or "EMI" in reply)
        if listed and misheard:
            return MANUAL, f'Translated as "{english}", but the reply is about loans'
        return (CORRECT, "") if listed else wrong("Did not list any loans, or say that there are none")
    if bank is None:
        return wrong("") if misheard else (UNCHECKED, "The customer's bank data could not be read")
    if kind == "transactions":
        real = {round(x, 2) for a in bank for x in a["transactions"]}
        if len(found & real) >= min(2, len(real)) and real:
            return CORRECT, ""
        if not misheard and len(bank) > 1 and not found and reply.rstrip().endswith("?"):
            return MANUAL, "The bot asked a question back"
        return wrong("Did not list the customer's transactions")
    balances = {a["type"]: round(a["balance"], 2) for a in bank}
    if kind.upper() in balances:
        return (CORRECT, "") if balances[kind.upper()] in found else wrong(f"Did not give the {kind} balance")
    for other, balance in balances.items():
        if balance in found:
            return wrong(f"Gave the {other.lower()} balance, though the customer has no {kind} account")
    if misheard:
        return wrong("")
    return MANUAL, f"The customer has no {kind} account: check that the bot said so"


def check_all(turns, accounts):
    """Adds the English translation, expected answer, result and reason to every question."""
    banks = {a["phone"]: a["truth"] for a in accounts}
    for t in turns:
        t["heard"], t["heard_in_english"] = split_heard(t["heard"], t["language"])
        t["expected"] = expected_answer(t["kind"], banks[t["phone"]])
        t["result"], t["problem"] = judge(t, t["kind"], banks[t["phone"]])


def tally(turns):
    count = Counter(t["result"] for t in turns)
    return ", ".join(f"{k}: {count[k]}" for k in
                     (CORRECT, MISUNDERSTOOD, WRONG, NO_REPLY, MANUAL, UNCHECKED) if count[k]) or "none"


def table(headings, rows):
    head = "".join(f"<th>{escape(h)}</th>" for h in headings)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table border="1" cellpadding="6"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def question_rows(turns):
    def seconds(v):
        return "" if v is None else f"{v:.1f}s"

    for t in turns:
        heard = escape(t["heard"]) + (f"<br><i>{escape(t['heard_in_english'])}</i>" if t["heard_in_english"] else "")
        yield [f"<b>{escape(t['result'])}</b><br>{escape(t['problem'])}", escape(t["phone"]),
               escape(LANGUAGES.get(t["language"], t["language"])),
               f"{escape(t['question'])}<br><i>{escape(MEANING.get(t['kind'], ''))}</i>", heard or "Nothing",
               escape(t["expected"]), escape(t["reply"][:500]) or "Nothing", seconds(t["answer_s"]), escape(t["at"][11:])]


def write_html(path, title, summary, sessions, turns):
    columns = ["Result", "Logged in as", "Language", "Asked", "Bot heard", "Expected", "Returned", "Answer after", "Time"]
    bad = [t for t in turns if t["result"] in PROBLEMS]
    manual = [t for t in turns if t["result"] == MANUAL]
    lost = [s for s in sessions if s["error"]]
    by_language = []
    for x in dict.fromkeys(s["language"] for s in sessions):
        mine = [t for t in turns if t["language"] == x]
        count = Counter(t["result"] for t in mine)
        by_language.append([escape(LANGUAGES.get(x, x)), len(mine)] +
                           [count[k] for k in (CORRECT, MISUNDERSTOOD, WRONG, NO_REPLY, MANUAL)])
    parts = [f"<h1>{escape(title)}</h1>", f"<p><b>{len(bad)} of {len(turns)} questions had a problem.</b></p>",
             "<h2>By language</h2>",
             table(["Language", "Asked", CORRECT, MISUNDERSTOOD, WRONG, NO_REPLY, MANUAL], by_language),
             "<h2>Questions with a problem</h2>",
             table(columns, question_rows(bad)) if bad else "<p>None.</p>"]
    if manual:
        parts += ["<h2>Check by hand</h2>", table(columns, question_rows(manual))]
    if lost:
        parts += ["<h2>Sessions that failed</h2>",
                  table(["Logged in as", "Language", "Started", "Error"],
                        [[escape(s["phone"]), escape(LANGUAGES.get(s["language"], s["language"])),
                          escape(s["started"][11:]), escape(s["error"])] for s in lost])]
    parts += ["<h2>Speed and stability</h2>", f"<pre>{escape(summary.strip())}</pre>",
              "<h2>How replies are checked</h2><p>Balances and transactions are compared with the customer's real bank data. "
              "Loans cannot be looked up, so those replies are only checked for a list of loans. In the Asked and Bot heard "
              "columns, the second line is English.</p>",
              f"<details><summary>All {len(turns)} questions</summary>{table(columns, question_rows(turns))}</details>"]
    path.write_text(
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"<title>{escape(title)}</title><style>body{{font:15px/1.5 system-ui,sans-serif;margin:24px;color:#101418;background:#fff}}"
        "table{border-collapse:collapse}td,th{border:1px solid #ccd2d8;padding:8px;text-align:left;vertical-align:top;min-width:70px;max-width:340px}"
        "th{background:#eef1f4}.scroll{overflow-x:auto}pre{background:#eef1f4;padding:12px;overflow-x:auto}"
        "summary{cursor:pointer;font-weight:600;padding:12px 0}</style></head><body>" + "".join(parts) + "</body></html>",
        encoding="utf-8")


def write_junit(path, sessions, turns):
    suite = ET.Element("testsuite", name="Voice load test")
    failures = skipped = 0
    for t in turns:
        case = ET.SubElement(suite, "testcase", classname=f"VoiceLoad.{LANGUAGES.get(t['language'], t['language'])}",
                             name=f"{t['kind'] or 'question'} - {t['phone']} - {t['at'][11:]}", time=f"{t['answer_s'] or 0:.3f}")
        if t["result"] in PROBLEMS:
            failures += 1
            ET.SubElement(case, "failure", message=f"{t['result']}: {t['problem']}").text = (
                f"Logged in as: {t['phone']}\nAsked:        {t['question']}\nMeaning:      {MEANING.get(t['kind'], '')}\n"
                f"Bot heard:    {t['heard']}\nIn English:   {t['heard_in_english']}\n"
                f"Expected:     {t['expected']}\nReturned:     {t['reply']}")
        elif t["result"] != CORRECT:
            skipped += 1
            ET.SubElement(case, "skipped", message=f"{t['result']}: {t['problem']}")
    for s in sessions:
        # A session that failed on a question is already reported by that question.
        if s["error"] and not any(t["error"] and t["session"] == s["session"] for t in turns):
            failures += 1
            case = ET.SubElement(suite, "testcase", classname="VoiceLoad.Sessions",
                                 name=f"{s['language']} - {s['phone']} - {s['started'][11:]}")
            ET.SubElement(case, "failure", message=f"Session failed: {s['error']}")
    suite.set("tests", str(len(suite)))
    suite.set("failures", str(failures))
    suite.set("skipped", str(skipped))
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)
