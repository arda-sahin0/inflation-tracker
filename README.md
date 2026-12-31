# Market Basket TR

A daily price index for Turkish supermarkets, built from online shelf prices since 11 September 2026.

**Website:** https://arda-sahin0.github.io/inflation-tracker/

## Data status

| Shop | Status | Products per day |
| --- | --- | --- |
| Migros | active | 7,793 on 31 Dec 2026 |
| ŞOK | active, added 31 Dec 2026 | 1,607 on 31 Dec 2026 |
| A101 | paused, last data 3 Dec 2026 | 5,039 on 3 Dec 2026 |

A101 has refused the tracker since 4 December 2026, now with a Cloudflare bot challenge, and its membership terms
do not allow automated access. The tracker respects that and no longer contacts A101. Its past prices stay
in the data. No prices were saved on 2, 15 and 26 December 2026, and none from Migros on 18 November.

## How it works

1. `main.py` collects the day's prices into `data/raw/tr/<date>.csv`.
2. `index.py` builds the index in `data/index/tr/`.
3. `build_site.py` writes the website to `docs/`.

GitHub Actions runs all three once a day.

The index is a chained Jevons index: each product is compared only with itself, per kilo or litre where the
size is known. Categories are weighted with TurkStat's 2026 CPI division weights.

## Missing data

- **Up to 3 days:** the last price is carried over, and the first day back holds the whole change.
- **Longer, or not back yet:** the shop is left out. Prices are never estimated. If it returns, the index
  continues from its new prices, so the change during the gap is not counted.
- **Comparing shops:** each shop is compared with Migros, only over the days both have data.
- **New shops:** a shop counts from its second day, so joining never moves the index.
- **On the website:** a notice names each out-of-date shop and its last date.

## Alerts

When an active shop returns zero products, the daily run opens one GitHub issue and assigns it to the
repository owner. The issue closes itself when the shop is back. Single broken shelves appear as warnings on
the run. A shop that refuses three requests in a row is left alone for the rest of the day.

To pause a shop, set `paused=True` for it in `tracker/markets.py`.

## Run it locally

```
pip install -r requirements.txt
python main.py
python index.py
python build_site.py
pytest
```

On your own machine, new prices and index files go to `data/local/`, which is not committed. The index is
always built from `data/raw/`.
