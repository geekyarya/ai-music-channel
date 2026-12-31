"""Turn narration into text a Hindi voice model reads well: numbers as spoken Hindi words (from Daily Curio)."""
from __future__ import annotations

import re

_U = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
      "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस "
      "सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास "
      "इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ "
      "अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी इक्यासी "
      "बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानबे बानबे तिरानबे चौरानबे पचानबे "
      "छियानबे सत्तानबे अट्ठानबे निन्यानबे").split()
assert len(_U) == 100


def number(n: int) -> str:
    if n < 100:
        return _U[n]
    for size, word in ((10**7, "करोड़"), (10**5, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        if n >= size:
            hi, lo = divmod(n, size)
            return f"{number(hi)} {word}" + (f" {number(lo)}" if lo else "")
    return str(n)


def year(n: int) -> str:
    if 1100 <= n <= 1999 and n % 100:  # 1872 -> अठारह सौ बहत्तर, the way years are said
        return f"{_U[n // 100]} सौ {_U[n % 100]}"
    return number(n)


def spoken(text: str) -> str:
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", lambda m: f"{number(int(m.group(1)))} बजकर {number(int(m.group(2)))} मिनट"
               if int(m.group(2)) else f"{number(int(m.group(1)))} बजे", text)  # 2:17 -> दो बजकर सत्रह मिनट
    t = re.sub(r"मिनट बजे|बजे बजे", lambda m: m.group().split()[0], t)
    t = re.sub(r"(?<=\d),(?=\d)", "", t)
    t = re.sub(r"(\d+)\s*%", lambda m: f"{m.group(1)} प्रतिशत", t)
    t = re.sub(r"(\d+)\.(\d+)", lambda m: f"{number(int(m.group(1)))} दशमलव {' '.join(_U[int(d)] for d in m.group(2))}", t)
    t = re.sub(r"\d+", lambda m: (year(int(m.group())) if len(m.group()) == 4 else number(int(m.group())))
               if len(m.group()) <= 9 else m.group(), t)
    return t
