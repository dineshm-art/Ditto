import json
import os
from config import kite

WATCHLIST_FILE = "Multi_watchlist.json"
INSTRUMENTS_FILE = "instruments.json"
INSTRUMENTS = []

def load_watchlist():
    if os.path.exists(WATCHLIST_FILE):
        try:
            with open(WATCHLIST_FILE, "r") as f:
                return json.load(f)
        except: pass
    return {}

def save_watchlist(data):
    with open(WATCHLIST_FILE, "w") as f:
        json.dump(data, f, indent=4)

# -------------------------------
# INSTRUMENTS HANDLING
# -------------------------------
def load_instruments():
    global INSTRUMENTS

    # Load from cache if exists
    if os.path.exists(INSTRUMENTS_FILE):
        try:
            with open(INSTRUMENTS_FILE, "r") as f:
                INSTRUMENTS = json.load(f)
                return
        except:
            pass

    # Fetch from Kite
    try:
        data = kite.instruments()
        INSTRUMENTS = data

        with open(INSTRUMENTS_FILE, "w") as f:
            json.dump(data, f)

    except Exception as e:
        print("Error loading instruments:", e)