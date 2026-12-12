"""Uzum: bir xil mahsulotlarni TF-IDF + cosine similarity orqali guruhlash."""

import re

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

GROUP_THRESHOLD = 0.6

CYR2LAT = str.maketrans("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                        "abvgdeezzijklmnoprstufhccss'y'eua")

STOP_WORDS = {"smartfon", "smartphone", "telefon", "mobil", "naushnik", "qora", "oq", "kulrang",
              "yashil", "kok", "qizil", "global", "versiya", "original", "yangi", "tovar", "uzum"}

MODEL_WORDS = {"pro", "max", "plus", "lite", "ultra", "mini", "fe"}


def normalize(text: str) -> str:
    t = str(text).lower().translate(CYR2LAT)
    t = re.sub(r"['’‘ʻʼ`]", "", t)
    t = re.sub(r"(\d+)\s*(gb|tb|mm|mah|sm|gr|kg)\b", r"\1\2", t)
    t = re.sub(r"(\d+)gb\s*/\s*(\d+)", r"\1/\2", t)
    t = re.sub(r"[^a-z0-9/\. ]", " ", t)
    return " ".join(w for w in t.split() if w not in STOP_WORDS)


def numbers(text: str) -> set:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def _digit_factor(a: set, b: set) -> float:
    if not a or not b or a == b:
        return 1.0
    if a <= b or b <= a:
        return 0.9
    if not (a & b):
        return 0.4
    return 0.5


def group_products(df: pd.DataFrame, threshold: float = GROUP_THRESHOLD):
    df = df.reset_index(drop=True).copy()
    norm = df["title"].map(normalize)
    X = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True).fit_transform(norm)
    sim = cosine_similarity(X)

    nums = [numbers(t) for t in norm]
    mods = [set(t.split()) & MODEL_WORDS for t in norm]
    n = len(df)
    for i in range(n):
        for j in range(i + 1, n):
            sim[i, j] *= _digit_factor(nums[i], nums[j])
            if mods[i] != mods[j]:
                sim[i, j] *= 0.4
            sim[j, i] = sim[i, j]

    labels, leaders = [0] * n, []
    for i in range(n):
        for g, lead in enumerate(leaders):
            if sim[i, lead] >= threshold:
                labels[i] = g
                break
        else:
            leaders.append(i)
            labels[i] = len(leaders) - 1
    df["group_id"] = labels
    return df, sim


def summarize_groups(df: pd.DataFrame, sim: np.ndarray) -> pd.DataFrame:
    rows = []
    for _, part in df.groupby("group_id"):
        if len(part) < 2:
            continue
        idx = part.index.to_list()
        medoid = idx[int(np.argmax(sim[np.ix_(idx, idx)].mean(axis=1)))]
        cheap, dear = part.loc[part["price"].idxmin()], part.loc[part["price"].idxmax()]
        rows.append({
            "mahsulot": df.loc[medoid, "title"],
            "takliflar": len(part),
            "eng_arzon_narx": cheap["price"],
            "eng_qimmat_narx": dear["price"],
            "farq_som": dear["price"] - cheap["price"],
            "farq_foiz": round((dear["price"] - cheap["price"]) / dear["price"] * 100, 1),
            "max_chegirma_%": part["discount_pct"].max(),
            "eng_arzon_url": cheap["url"],
        })
    out = pd.DataFrame(rows)
    return out.sort_values("farq_som", ascending=False).reset_index(drop=True) if len(out) else out