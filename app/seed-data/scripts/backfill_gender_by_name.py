# app\seed-data\scripts\backfill_gender_by_name.py
"""
Backfill `graves.gender` ('male' / 'female') from `deceased_name` for rows
where `gender IS NULL`, leaving existing non-null values and ambiguous names
untouched.
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

from sqlmodel import Session, select


def find_project_root(start: Path) -> Path:
    """Walk upwards from `start` until `app/db/connection.py` is found."""
    current = start.resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "app" / "db" / "connection.py").exists():
            return candidate
    raise RuntimeError(f"Could not locate project root from {start}")


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = find_project_root(SCRIPT_DIR)
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.connection import engine  # noqa: E402
from app.models.grave_model import Grave  # noqa: E402

FEMALE_REL_RE = re.compile(
    r"\b(w/o|d/o|wife\s+of|daughter\s+of|bibi|bai|begum|khatoon|khatun|bano|banu|hajiani|mrs|miss|ms)\b",
    re.I,
)
MALE_REL_RE = re.compile(
    r"\b(s/o|slo|son\s+of|haji|maulana|molvi|moulvi|hafiz|qari|mr)\b",
    re.I,
)

FEMALE_SUFFIXES = ("bibi", "bai", "begum", "khatoon", "khatun", "bano", "banu", "nisa", "unnisa")
FEMALE_PREFIXES = ("fatimabai", "fatimabibi", "ayeshabibi", "aishabibi", "aminabai", "hawabibi", "hawabai")
MALE_SUFFIXES = ("mian", "mia", "ji")
SKIP_PREFIX_TOKENS = {"dr", "sh", "syed", "shaikh", "sheikh", "baby", "m", "a", "s", "h", "g", "d", "k", "b"}

FEMALE_NAMES = {
    "aasia", "abida", "afroz", "afshan", "aisha", "alima", "aliya", "ambreen", "amena", "amina",
    "amna", "anisa", "anum", "aqsa", "arifa", "asima", "asiya", "asma", "asmat", "atiya", "ayesha",
    "aysha", "azra", "badrunnisa", "balqis", "bilqis", "bushra", "farah", "farhana", "farida",
    "farzana", "fatema", "fatima", "fatma", "fauzia", "firdous", "fouzia", "fozia", "ghazala",
    "gulshan", "habiba", "hafsa", "hajra", "halima", "hamida", "hanifa", "hawa", "heena", "hina",
    "hoor", "humaira", "hussaina", "iqra", "ishrat", "jainab", "jamila", "jamna", "jannat", "javeria",
    "jenab", "kausar", "khadija", "khairun", "khairunnisa", "khatija", "khurshid", "kulsoom",
    "kulsum", "laila", "lubna", "madina", "mahmooda", "maimoona", "maimuna", "majeeda", "maleeha",
    "mariam", "maryam", "masooma", "mehmooda", "mehrunnisa", "mumina", "mumtaz", "munira", "musarrat",
    "nadia", "nafeesa", "nafisa", "naheed", "naila", "najma", "nasim", "nasima", "nasira", "nasra",
    "nasreen", "nazi", "nazia", "nazneen", "neelam", "nighat", "noorjahan", "noorun", "nurjahan",
    "nuzhat", "parveen", "parvin", "rabia", "rafia", "rahat", "rahima", "raisa", "rasheeda",
    "rashida", "razia", "rehana", "rihana", "rizwana", "robina", "rubina", "rukhsaar", "rukhsana",
    "ruqaiya", "ruqayya", "saadia", "sabiha", "sabira", "sadia", "sadiqa", "saeedah", "safia",
    "safiya", "sahira", "saima", "sajida", "sakina", "salima", "salma", "samina", "sana", "sania",
    "sara", "sarah", "sayeeda", "shabana", "shafeeka", "shafika", "shagufta", "shaheen", "shahida",
    "shahina", "shahnaz", "shaista", "shakila", "shamim", "shamima", "shazia", "shehnaz", "shenaz",
    "shirin", "shumaila", "sidra", "sobia", "sofia", "sughra", "sultana", "sumaira", "sumayya",
    "sumera", "suraiya", "tabassum", "tahera", "tahira", "tanzila", "taslim", "tasneem", "tayyaba",
    "uzma", "waheeda", "yasmeen", "yasmin", "zahida", "zahra", "zainab", "zakia", "zarina", "zarna",
    "zebunnisa", "zeenab", "zeenat", "zenab", "zohra", "zubaida", "zubeda", "zubeida", "zuleikha",
    "zulekha",
}

MALE_NAMES = {
    "1shaq", "aamer", "abbas", "abdul", "abdullah", "abid", "abu", "adam", "adil", "adnan", "afzal",
    "ahmad", "ahmed", "ajaz", "akbar", "akhtar", "akram", "alam", "ali", "altaf", "aman", "amanullah",
    "ameen", "amin", "amir", "amjad", "anas", "anees", "anis", "ansar", "anwar", "aqeel", "arif",
    "arshad", "asad", "asghar", "ashfaq", "ashraf", "asif", "aslam", "ata", "athar", "atiq", "ayaz",
    "ayub", "ayyub", "azam", "azhar", "azim", "aziz", "baboo", "babu", "badar", "badruddin",
    "bahadur", "bakhtiar", "baqar", "barkat", "bashir", "basit", "bilal", "burhan", "danish", "daud",
    "dawood", "ebrahim", "ehsan", "ejaz", "faheem", "fahim", "faisal", "faiz", "faizan", "fakhar",
    "farhan", "farid", "farooq", "farrukh", "fayyaz", "fazal", "feroz", "fida", "firoz", "furqan",
    "ghaffar", "ghafoor", "ghani", "ghaus", "ghazi", "ghias", "ghuiam", "ghulam", "gul", "gulzar",
    "habib", "hadi", "hafeez", "haider", "haji", "hakeem", "hakim", "haleem", "hamid", "hamza",
    "haneef", "hanif", "haq", "haris", "haroon", "harun", "hasan", "hashim", "hassan", "hayat",
    "hidayat", "husain", "hussain", "ibrahim", "idrees", "idris", "iftikhar", "ijaz", "ikram",
    "ilyas", "imdad", "imran", "imtiaz", "inam", "inayat", "iqbal", "irfan", "irshad", "isa",
    "ishaq", "ishaque", "islam", "ismail", "israr", "issac", "izhar", "jabbar", "jafar", "jaffar",
    "jaffer", "jahangir", "jalal", "jalil", "jamal", "jameel", "jamil", "jan", "javed", "jawad",
    "jawed", "junaid", "kabir", "kaleem", "kalim", "kamal", "kamran", "karam", "karim", "kashif",
    "kasim", "kassam", "kassim", "kazim", "khalid", "khalil", "khizer", "khurram", "kifayat",
    "latif", "liaqat", "liaquat", "lbrahim", "lmran", "lsmail", "luqman", "mahmood", "majeed",
    "majid", "malik", "mamoon", "mansoor", "manzoor", "maqbool", "maqsood", "maroof", "masood",
    "matloob", "mazhar", "mehboob", "mehmood", "mian", "mirza", "mobin", "mohamed", "mohammad",
    "mohammed", "mohd", "mohsin", "moin", "moiz", "moosa", "mosa", "mubarak", "mudassar",
    "muhammad", "mujahid", "mukhtar", "muneer", "munir", "murad", "murtaza", "musa", "mushtaq",
    "mustafa", "mustata", "muzaffar", "nadeem", "naeem", "nafees", "najam", "naseem", "naseer",
    "nasir", "nazar", "nazim", "nazir", "niaz", "nisar", "nizam", "noor", "nooruddin", "nouman",
    "numan", "omer", "osman", "owais", "parvez", "pervaiz", "qadir", "qasim", "qayyum", "qureshi",
    "rafi", "rafiq", "rafique", "raheem", "rahim", "rahman", "raja", "ramzan", "rasheed", "rashid",
    "rauf", "raza", "razzaq", "rehan", "rehman", "riaz", "rizwan", "saad", "sabir", "sadiq",
    "saeed", "safdar", "sagheer", "saghir", "sahib", "saif", "sajid", "sajjad", "salahuddin",
    "saleem", "saleh", "salim", "salman", "samad", "sami", "sanaullah", "saqib", "sardar",
    "sarfraz", "sarwar", "sattar", "sayed", "shabbir", "shafi", "shafiq", "shafique", "shah",
    "shahbaz", "shahid", "shahzad", "shaikh", "shakeel", "shakil", "shakir", "shams", "shamsuddin",
    "sharif", "shaukat", "sheikh", "sher", "shoaib", "siddiq", "siddique", "sikandar", "siraj",
    "sohail", "suhail", "sulaiman", "suleman", "sultan", "taha", "tahir", "taimoor", "taj", "talha",
    "tanveer", "tariq", "taufiq", "tayyab", "tufail", "ubaid", "umair", "umar", "umer", "usama",
    "usman", "uzair", "waheed", "wajid", "wali", "waqar", "waqas", "waseem", "wasim", "yahya",
    "yakub", "yaqoob", "yaqub", "yaseen", "yasin", "yasir", "younis", "younus", "yousuf", "yunus",
    "yusuf", "zafar", "zaheer", "zahid", "zahoor", "zaid", "zain", "zakaria", "zakir", "zaman",
    "zia", "ziyad", "zubair", "zulfiqar",
}


def classify_token(token: str) -> str | None:
    if token.endswith(FEMALE_SUFFIXES) or token.startswith(FEMALE_PREFIXES) or token in FEMALE_NAMES:
        return "female"
    if token.endswith(MALE_SUFFIXES) or token in MALE_NAMES:
        return "male"
    return None


def infer_gender_from_name(name: str | None) -> str | None:
    if not name or not name.strip():
        return None
    if FEMALE_REL_RE.search(name):
        return "female"
    if MALE_REL_RE.search(name):
        return "male"

    tokens = re.findall(r"[a-z0-9]+", name.lower())
    for idx, token in enumerate(tokens):
        result = classify_token(token)
        if result:
            return result
        if token in SKIP_PREFIX_TOKENS or len(token) == 1:
            continue
        if idx == 0:
            # Unknown first name; don't guess from father's/surname token
            return None
    return None


def main():
    parser = argparse.ArgumentParser(description="Backfill graves.gender from deceased_name.")
    parser.add_argument("--apply", action="store_true", help="Commit updates to the database.")
    args = parser.parse_args()

    with Session(engine) as session:
        rows = session.exec(select(Grave).where(Grave.gender.is_(None))).all()
        print(f"Rows with NULL gender: {len(rows)}")

        counts: Counter = Counter()
        updated = 0
        for grave in rows:
            inferred = infer_gender_from_name(grave.deceased_name)
            counts[inferred] += 1
            if inferred and args.apply:
                grave.gender = inferred
                updated += 1

        print(f"Classification summary: {dict(counts)}")
        if not args.apply:
            print("DRY RUN: No records updated. Re-run with --apply to commit.")
            return

        session.commit()
        print(f"Done. Updated {updated} grave records.")


if __name__ == "__main__":
    main()
