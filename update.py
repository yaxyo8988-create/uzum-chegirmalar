from datetime import datetime, timezone
import os
import uzum_scraper as uz

FILE = "data.csv"

for query in ["telefon", "televizor", "naushnik"]:
    df = uz.scrape_uzum(query, "query", 80, 4, True)
    if df.empty:
        print("Topilmadi:", query)
        continue
    df["manba"] = query
    df["vaqt"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    df.to_csv(FILE, mode="a", header=not os.path.exists(FILE), index=False)
