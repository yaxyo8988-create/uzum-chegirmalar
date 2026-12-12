"""
Uzum Market chegirmalari - veb-ilova

O'rnatish:
    pip install -r requirements.txt
    playwright install chromium

Ishga tushirish (uzum_scraper.py va price_compare.py bilan bir papkada):
    streamlit run app.py
"""

import os
import sqlite3
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import price_compare as pc
import uzum_scraper as uz

DB = "uzum_chegirmalar.db"
CSV = "data.csv"          # update.py avtomatik yig'adigan ma'lumot

st.set_page_config(page_title="Uzum chegirmalari", page_icon="🏷️", layout="wide")


# ---------------------------- yordamchi funksiyalar ----------------------------
def save_snapshot(df: pd.DataFrame, label: str):
    out = df.copy()
    out.insert(0, "vaqt", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    out.insert(1, "manba", label)
    with sqlite3.connect(DB) as con:
        out.to_sql("narxlar", con, if_exists="append", index=False)


def load_csv_data() -> pd.DataFrame:
    if not os.path.exists(CSV):
        return pd.DataFrame()
    return pd.read_csv(CSV)


def load_history() -> pd.DataFrame:
    """data.csv va mahalliy bazadagi yozuvlarni birlashtiradi."""
    parts = [load_csv_data()]
    try:
        with sqlite3.connect(DB) as con:
            parts.append(pd.read_sql("SELECT * FROM narxlar", con))
    except Exception:
        pass                      # baza hali yaratilmagan
    parts = [p for p in parts if not p.empty]
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True).sort_values("vaqt", ascending=False)


def fetch(target: str, mode: str, limit: int, scrolls: int, headless: bool) -> pd.DataFrame:
    """Natija 10 daqiqa keshlanadi, lekin faqat bo'sh bo'lmasa."""
    cache = st.session_state.setdefault("cache", {})
    key = (target.lower(), mode, limit, scrolls)
    if key in cache and time.time() - cache[key][0] < 600:
        return cache[key][1]
    df = uz.scrape_uzum(target, mode=mode, limit=limit, scrolls=scrolls, headless=headless)
    if not df.empty:
        cache[key] = (time.time(), df)
        save_snapshot(df, target)       # faqat yangi olingan natija saqlanadi
    return df


# ---------------------------- yon panel ----------------------------
st.title("🏷️ Uzum Market: chegirmalar")

with st.sidebar:
    st.header("Sozlamalar")
    source = st.radio("Ma'lumot manbai", ["Demo", "Qidiruv so'zi", "Sahifa havolasi"])
    limit = st.slider("Mahsulotlar soni (maks.)", 20, 200, 80, 10)
    scrolls = st.slider("Sahifani pastga aylantirish", 1, 12, 4,
                        help="Ko'proq aylantirsangiz, ko'proq mahsulot yuklanadi (lekin sekinroq).")
    show_browser = st.checkbox("Brauzer oynasini ko'rsatish", value=True,
                               help="Captcha chiqsa, oynada uni qo'lda yechish mumkin.")

target = ""
if source == "Qidiruv so'zi":
    target = st.text_input("Nimani qidiramiz?", placeholder="masalan: telefon, televizor, krossovka")
elif source == "Sahifa havolasi":
    target = st.text_input("Uzum sahifasi havolasi",
                           placeholder="https://uzum.uz/uz/... (kategoriya yoki aksiya sahifasi)",
                           help="uzum.uz dagi istalgan sahifani brauzerdan nusxalab qo'ying.")

run = st.button("Chegirmalarni topish", type="primary")

# ---------------------------- ma'lumot olish ----------------------------
if run:
    try:
        if source == "Demo":
            df, label = uz.demo_data(), "demo"
        else:
            if not target.strip():
                st.warning("Qidiruv so'zi yoki havolani kiriting.")
                st.stop()
            mode = "query" if source == "Qidiruv so'zi" else "url"
            with st.spinner("Uzum sahifasi ochilmoqda va mahsulotlar yig'ilmoqda..."):
                df = fetch(target.strip(), mode, limit, scrolls, headless=not show_browser)
            label = target.strip()

        if df.empty:
            st.error("Mahsulot topilmadi (captcha yoki sahifa tuzilishi o'zgargan bo'lishi mumkin). "
                     "Papkada debug_uzum.html va debug_uzum.png fayllari saqlangan bo'lsa, ularni ko'rib chiqing.")
            st.stop()

        st.session_state["df"] = df
        st.session_state["label"] = label
    except ValueError as e:
        st.error(str(e))
        st.stop()
    except Exception as e:
        st.error(f"Xatolik: {e}")
        st.stop()

# ---------------------- sayt ochilganda oxirgi ma'lumot ----------------------
if "df" not in st.session_state:
    data = load_csv_data()
    if not data.empty:
        last = data.groupby("manba")["vaqt"].transform("max")
        latest = data[data["vaqt"] == last].drop_duplicates(subset=["url", "title"])
        st.session_state["df"] = latest.reset_index(drop=True)
        st.session_state["label"] = f"avtomatik yig'ilgan, {data['vaqt'].max()} (UTC)"

# ---------------------------- natija ----------------------------
tab1, tab2, tab3 = st.tabs(["🏷️ Chegirmalar", "🕑 Narx tarixi", "🔗 Bir xil mahsulotlar"])

with tab1:
    df = st.session_state.get("df")
    if df is None:
        st.info("Manbani tanlang va «Chegirmalarni topish» tugmasini bosing.")
    else:
        st.caption(f"Manba: {st.session_state.get('label')}")

        # --- filtrlar ---
        f1, f2, f3, f4 = st.columns([1.2, 1.5, 1.5, 1.2])
        only_disc = f1.checkbox("Faqat chegirmalilar", value=True)
        min_disc = f1.slider("Min. chegirma, %", 0, 90, 0, 5)
        lo, hi = int(df["price"].min()), int(df["price"].max())
        if lo < hi:
            price_range = f2.slider("Narx oralig'i (so'm)", lo, hi, (lo, hi),
                                    step=max(1000, (hi - lo) // 100))
        else:
            price_range = (lo, hi)
        word = f3.text_input("Nom bo'yicha qidirish", placeholder="masalan: samsung")
        sort_by = f4.selectbox("Saralash", ["Chegirma % (katta → kichik)", "Tejamkorlik (so'm)",
                                            "Narx (arzon → qimmat)", "Narx (qimmat → arzon)"])

        view = df[(df["price"] >= price_range[0]) & (df["price"] <= price_range[1])]
        if only_disc:
            view = view[view["discount_pct"] > 0]
        view = view[view["discount_pct"] >= min_disc]
        if word.strip():
            view = view[view["title"].str.contains(word.strip(), case=False, na=False, regex=False)]

        sorters = {
            "Chegirma % (katta → kichik)": ("discount_pct", False),
            "Tejamkorlik (so'm)": ("discount_som", False),
            "Narx (arzon → qimmat)": ("price", True),
            "Narx (qimmat → arzon)": ("price", False),
        }
        col, asc = sorters[sort_by]
        view = view.sort_values(col, ascending=asc, na_position="last")

        # --- ko'rsatkichlar ---
        disc = df[df["discount_pct"] > 0]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Jami mahsulot", len(df))
        m2.metric("Chegirmali", f"{len(disc)} ta")
        m3.metric("O'rtacha chegirma", f"{disc['discount_pct'].mean():.1f}%" if len(disc) else "-")
        m4.metric("Eng katta chegirma", f"{disc['discount_pct'].max():.0f}%" if len(disc) else "-")

        if view.empty:
            st.warning("Filtrlarga mos mahsulot yo'q. Filtrlarni yumshatib ko'ring.")
        else:
            top = view.nlargest(15, "discount_pct")
            if top["discount_pct"].max() > 0:
                chart = pd.Series(top["discount_pct"].values,
                                  index=[f"{i + 1}. {t[:28]}" for i, t in enumerate(top["title"])])
                st.caption("Eng katta chegirmalar, %")
                st.bar_chart(chart)

            st.dataframe(
                view[uz.COLS],
                width="stretch", hide_index=True,
                column_config={
                    "title": st.column_config.TextColumn("Mahsulot", width="large"),
                    "price": st.column_config.NumberColumn("Narx (so'm)", format="%d"),
                    "old_price": st.column_config.NumberColumn("Eski narx", format="%d"),
                    "discount_pct": st.column_config.ProgressColumn(
                        "Chegirma", min_value=0, max_value=100, format="%.0f%%"),
                    "discount_som": st.column_config.NumberColumn("Tejamkorlik (so'm)", format="%d"),
                    "url": st.column_config.LinkColumn("Havola", display_text="Ochish"),
                },
            )
            st.download_button("Natijani CSV qilib yuklab olish",
                               view[uz.COLS].to_csv(index=False).encode("utf-8-sig"),
                               "uzum_chegirmalar.csv", "text/csv")
            st.caption("Narxlar sahifadan avtomatik o'qiladi. Muhim xarid oldidan Uzum sahifasida tekshirib oling.")

with tab2:
    hist = load_history()
    if hist.empty:
        st.info("Hozircha tarix yo'q. Har bir qidiruv natijasi shu yerda saqlanadi, "
                "shu orqali narxlarning vaqt bo'yicha o'zgarishini kuzatasiz.")
    else:
        titles = sorted(hist["title"].dropna().unique())
        pick = st.selectbox("Mahsulotni tanlang", titles)
        one = hist[hist["title"] == pick].sort_values("vaqt")
        if len(one) > 1:
            st.caption("Narx o'zgarishi (so'm)")
            st.line_chart(one.set_index("vaqt")[["price", "old_price"]]
                          .rename(columns={"price": "Narx", "old_price": "Eski narx"}))
        else:
            st.info("Bu mahsulot bo'yicha hozircha bitta yozuv bor. Keyingi yangilanishdan keyin "
                    "grafik paydo bo'ladi.")
        st.dataframe(hist, width="stretch", hide_index=True)
        st.download_button("Tarixni CSV qilib yuklab olish",
                           hist.to_csv(index=False).encode("utf-8-sig"),
                           "uzum_tarix.csv", "text/csv")

with tab3:
    df = st.session_state.get("df")
    if df is None:
        st.info("Avval mahsulotlarni yuklang.")
    else:
        th = st.slider("O'xshashlik chegarasi", 0.4, 0.9, 0.6, 0.05)
        grouped, sim = pc.group_products(df, th)
        groups = pc.summarize_groups(grouped, sim)
        if groups.empty:
            st.warning("Takrorlanuvchi mahsulot topilmadi.")
        else:
            st.dataframe(groups, width="stretch", hide_index=True, column_config={
                "eng_arzon_url": st.column_config.LinkColumn("Eng arzoni", display_text="Ochish")})
