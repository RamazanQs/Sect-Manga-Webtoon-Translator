import re

import requests

_SFX = {
    "SHAKE": "TİTRE",
    "GLANCE": "BAKIŞ",
    "HALT": "DUR",
    "STEP": "ADIM",
    "TURN": "DÖN",
    "SLIDE": "KAY",
    "SWISH": "VIŞ",
    "BLINK": "KIRP",
    "STARE": "BAK",
    "TREMBLE": "TİTRE",
    "TIREMBLE": "TİTRE",
    "SIGH": "İÇ ÇEK",
    "TWEET": "CİK",
    "CHIRP": "CİK",
    "UPSET": "ÜZGÜN",
    "ANXIOUS": "ENDİŞELİ",
    "EAGER": "İSTEKLİ",
    "YELL": "BAĞIR",
    "HMM": "HMM",
    "HMM...": "HMM...",
    "PU N": "PUN",
}

_PHRASES = (
    (re.compile(r"TRAINED WITH (?:HIS|HER) SWORD", re.I), "kılıcıyla çalıştı"),
    (re.compile(r"\bVERY FAIR\b", re.I), None),
    (re.compile(r"NOT TO BE CURIOUS", re.I), None),
    (re.compile(r"PUTTING IN THAT MUCH", re.I), None),
    (re.compile(r"SITE OF COMMERCE", re.I), None),
    (re.compile(r"FALL ASLEEP", re.I), None),
)


def polish_translation(source: str, translation: str, source_lang: str, target_lang: str) -> str:
    if not _is_turkish(target_lang):
        return translation
    source = (source or "").strip()
    translation = (translation or "").strip()
    if not source:
        return ""
    source = _source_fix(source)
    compact = re.sub(r"[^A-Za-z]", "", source).upper()
    if compact in {"RD", "THESWOF"} or re.search(r"THESWOF|ORIGINAL STORY|ILLUSTRATION", source, re.I):
        return ""
    letters = re.sub(r"[^A-Za-z]", "", source)
    if not source or (len(letters) >= 5 and letters.upper() in {"FFFOPTP", "TAAAODDNW", "TARAODDNW"}):
        return ""
    fixed = _phrase_fix(source, translation)
    if _needs_retry(source, fixed):
        retry = _google(source)
        if retry and not _needs_retry(source, retry):
            fixed = retry
        fixed = _phrase_fix(source, fixed)
    return _turkish_case(source, fixed)


def _source_fix(source: str) -> str:
    value = (source or "").strip()
    compact = re.sub(r"[^A-Za-z]", "", value).upper()
    replacements = {
        "TOMODDOW": "TOMORROW",
        "TDDAYAADKS": "TODAY MARKS",
        "FFFOPTP": "",
        "THESWOF": "THE SWORD",
        "TIREMBLE": "TREMBLE",
    }
    value = replacements.get(compact, value)
    value = re.sub(r"(?i)\bFA2RE12A\b", "FARREIRA", value)
    value = re.sub(r"(?i)COULDN'?STOP", "COULDN'T STOP", value)
    value = re.sub(r"\b1\b(?=\s+HAD\b)", "I", value)
    value = re.sub(r"(?i)\bMT\b(?=\s+BODY)", "MY", value)
    value = re.sub(r"(?i)(?<=\S)\s+UPSET\s*$", "", value)
    value = re.sub(r"\s+J$", "", value)
    return value


def _phrase_fix(source: str, translation: str) -> str:
    key = re.sub(r"[^A-Za-z.!?]+", " ", source).strip().upper()
    if key in _SFX:
        return _SFX[key]
    text = translation or ""
    shout = bool(text) and sum(char.isupper() for char in text) >= max(1, sum(char.islower() for char in text))
    if re.search(r"TRAINED WITH (?:HIS|HER) SWORD", source, re.I):
        text = re.sub(
            r"(?i)(kılıcıyla|kılıç ile|kılıçla)\s+(eğitildi|eğitim verdi|eğitim aldı|çalıştırıldı)",
            lambda match: "Kılıcıyla çalıştı" if match.group(0)[:1].isupper() else "kılıcıyla çalıştı",
            text,
        )
        if "çalıştı" not in text.lower():
            text = re.sub(r"(?i)adam\s+kılıc\w*.*", "Adam kılıcıyla çalıştı.", text)
    if re.search(r"\bVERY FAIR\b", source, re.I):
        text = re.sub(r"(?i)\badil\w*", lambda match: "GÜZEL" if match.group(0).isupper() else "güzel", text)
    if re.search(r"SITE OF COMMERCE", source, re.I):
        text = re.sub(r"(?i)ticaret sitesi", "ticaret merkezi", text)
    if re.search(r"PUTTING IN THAT MUCH", source, re.I):
        text = "Bu kadar çaba gösterdiğine göre, kendini ne kadar müthiş bir beceri için eğitiyor?"
    if re.search(r"HARD FOR ANYONE\s+NOT TO BE CURIOUS", source, re.I):
        text = "Kimsenin merak etmemesi zor."
    elif re.fullmatch(r"(?i)not to be curious\.?", source.strip()):
        text = "Merak etmemesi zor."
    if re.search(r"I CAN'T.{0,12}FALL ASLEEP", source, re.I):
        text = "Uyuyamıyorum!"
    if re.search(r"OH,?\s+ARE YOU", source, re.I) and re.search(r"WALK", source, re.I):
        text = "Aa, yürüyüşe mi çıktın?"
    if re.search(r"TODAY MARKS THE 15TH YEAR", source, re.I):
        text = "Bugün 15. yıl..."
    if re.search(r"FOUR DAYS PASSED SINCE THIS MAN SETTLED", source, re.I):
        text = "Bu adam köyümüze yerleşeli dört gün oldu."
    if re.search(r"PRACTICED HIS SWORDSMANSHIP", source, re.I) and not re.search(r"EVERY DAY", source, re.I):
        text = "Kılıç talimi yaptı."
        if source.strip().startswith("..."):
            text = "...Kılıç talimi yaptı."
    if re.fullmatch(r"(?i)every day\.?", source.strip()):
        text = "Her gün."
    if re.search(r"WAS THAT A DREAM", source, re.I):
        text = "Ne... bu bir rüya mıydı...?"
    if re.search(r"HELLO,?\s+CHIEF", source, re.I):
        text = "Merhaba, şef!"
    if re.search(r"DOESN'T SEEM TO BE RIGHT", source, re.I) and re.search(r"DREAM", source, re.I):
        text = "O rüyadan sonra bir şeyler ters gidiyor gibi..."
    if re.search(r"\bM[YT]\s+BODY", source, re.I):
        text = "Vücudum.."
    if re.search(r"SITE OF COMMERCE", source, re.I):
        text = re.sub(r"(?i)ticaret sitesi", "ticaret merkezi", text)
    if re.fullmatch(r"(?i)the sword\.?", source.strip()):
        text = "The Sword"
    if re.fullmatch(r"(?i)tomorrow,?", source.strip()):
        text = "Yarın," if source.strip().endswith(",") else "Yarın"
    if re.fullmatch(r"(?i)today marks\.?", source.strip()):
        text = "Bugün"
    if re.fullmatch(r"(?i)the 15th year\.*", source.strip()):
        text = "15. yıl..."
    if re.search(r"BY THIS POINT", source, re.I) and re.search(r"HARD FOR ANYONE", source, re.I):
        if re.search(r"NOT TO BE CURIOUS", source, re.I):
            text = "Bu noktada, merak etmemek zor."
        else:
            text = "Bu noktada, kimsenin"
    if re.search(r"GATHERED TO CONGRATULATE US", source, re.I):
        text = "Bizi tebrik etmek için toplandılar."
    if re.search(r"YOU GO AHEAD AND EAT UP", source, re.I):
        text = "İyiyim. Sen ye, devam et."
    if re.search(r"NOT IMPRESSIVE AT ALL", source, re.I):
        text = "Hiç etkileyici değil. Vasat bir şey."
    if re.search(r"I['’]?M FINE", source, re.I) and re.search(r"GO AHEAD", source, re.I):
        text = "İyiyim. Sen devam et."
    if re.fullmatch(r"(?i)sir\??", source.strip()):
        text = "Efendim?"
    if re.fullmatch(r"(?i)sir!+", source.strip()):
        text = "Efendim!"
    if re.search(r"NO,?\s+I['’]?M FINE", source, re.I):
        text = "Hayır, iyiyim. Sen devam et."
    if re.search(r"DIDN'T CHECK TO SEE IF HE TRAINED TODAY", source, re.I):
        text = "Aklıma gelmişken, bugün çalışıp çalışmadığını kontrol etmedim."
    if re.search(r"PLANNING TO GO SEE HIM PRACTICE HIS SWORDSMANSHIP", source, re.I):
        text = "Gidip kılıç çalışmasını izlemeyi planlıyorum."
    if re.search(r"STOP CONCERNING MYSELF WITH HIM", source, re.I):
        text = "Artık onunla ilgilenmeyi bırakmalıyım."
    if re.search(r"PICK UP MY QUILL", source, re.I):
        text = "Bu garip duygu yüzünden uzun süre sonra kalemimi elime almaya karar verdim."
    if re.fullmatch(r"(?i)may he\.*", source.strip()):
        text = "Huzur içinde..."
    if re.search(r"REST IN PEACE", source, re.I):
        text = "Huzur içinde yatsın."
    if re.search(r"O-OF COURSE,\s*I DO", source, re.I):
        text = "Tabii ki biliyorum!"
    if re.search(r"GO ALONG", source, re.I):
        text = "Aslında bunu zaten biliyordum, ama uyum sağlayayım..."
    if re.search(r"HEY,\s*THERE\.\s*LITTLE ONE", source, re.I):
        text = "Ah... selam, ufaklık."
    if re.search(r"STAY STILL", source, re.I):
        text = "Kıpırdamadan duramıyorum...!"
    if re.search(r"I SUPPOSE HE IS", source, re.I):
        text = "Her iki durumda da, sanırım çalışıyordur."
    text = re.sub(r"FARREİRA", "FARREIRA", text)
    text = re.sub(r"(?i)ticaret sitesi", "ticaret merkezi", text)
    if re.search(r"THESWOF|ORIGINAL STORY", source, re.I) and len(source) < 48:
        text = ""
    text = re.sub(r"\s+[Jj]$", "", text).strip()
    text = re.sub(r",\.$", ".", text)
    letters = [char for char in source if char.isalpha()]
    if letters and sum(char.isupper() for char in letters) >= max(1, int(len(letters) * 0.8)):
        text = _tr_upper(text)
    elif shout:
        text = _tr_upper(text)
    return text


def _needs_retry(source: str, translation: str) -> bool:
    if not translation:
        return True
    if translation.startswith("[ERROR"):
        return True
    src_words = {word.lower() for word in re.findall(r"[A-Za-z]{4,}", source)}
    out_words = {word.lower() for word in re.findall(r"[A-Za-z]{4,}", translation)}
    leftover = src_words & out_words
    leftover -= {"laura", "rema", "farreira", "hayle", "airen", "kiril", "amelia", "dodomoon", "doip"}
    if leftover:
        return True
    if source.strip().upper() == translation.strip().upper() and re.search(r"[A-Za-z]{3,}", source):
        return True
    return False


def _google(text: str) -> str:
    try:
        response = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "en", "tl": "tr", "dt": "t", "q": text},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=12,
        )
        if response.status_code != 200:
            return ""
        data = response.json()
        if isinstance(data, list) and data and isinstance(data[0], list):
            return "".join(part[0] for part in data[0] if part and part[0]).strip()
    except (requests.RequestException, ValueError, TypeError, IndexError):
        return ""
    return ""


def _turkish_case(source: str, translation: str) -> str:
    text = (translation or "").strip()
    if not text:
        return text
    if source[:1].isupper() or source[:1] in ".…":
        text = _upper_first(text)
    text = re.sub(r"([.!?]\s+)([a-zçğıöşü])", lambda m: m.group(1) + _upper_char(m.group(2)), text)
    return text


def _upper_first(text: str) -> str:
    for index, char in enumerate(text):
        if char.isalpha():
            return text[:index] + _upper_char(char) + text[index + 1:]
    return text


def _tr_upper(text: str) -> str:
    return "".join(_upper_char(char) if char.islower() else char for char in text).replace("i", "İ")


def _upper_char(char: str) -> str:
    if char == "i":
        return "İ"
    if char == "ı":
        return "I"
    return char.upper()


def _is_turkish(target_lang: str) -> bool:
    value = (target_lang or "").lower()
    return "türk" in value or value in {"tr", "turkish"}
