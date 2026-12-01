from fastapi import FastAPI, HTTPException
from config import kite, API_SECRET
from Service import load_watchlist, save_watchlist, load_instruments


app = FastAPI(title="Ditto Trading APP")

# Shared state
access_token = None
INSTRUMENTS = []

@app.get("/login")
def login():
    return {"login_url": kite.login_url()}


@app.get("/callback")
def callback(request_token: str):
    global access_token

    try:
        data = kite.generate_session(request_token, api_secret=API_SECRET)
        access_token = data["access_token"]

        kite.set_access_token(access_token)

        # Load instruments after login
        load_instruments()

        return {
            "message": "Login successful",
            "access_token": access_token
        }

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# -------------------------------
# SEARCH STOCKS
# -------------------------------
@app.get("/search")
def search_stocks(query: str):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    if not INSTRUMENTS:
        raise HTTPException(status_code=500, detail="Instruments not loaded")

    query = query.lower()
    results = []

    for inst in INSTRUMENTS:

        name = inst.get("name", "") or ""
        symbol = inst.get("tradingsymbol", "") or ""
        exchange = inst.get("exchange")

        # Only NSE & BSE
        if exchange not in ["NSE", "BSE"]:
            continue

        # Allow EQ + ETF + others (important for GOLD search)
        if inst["instrument_type"] not in ["EQ", "ETF"]:
            continue

        # Match
        if query in name.lower() or query in symbol.lower():

            results.append({
                "symbol": symbol,
                "name": name,
                "exchange": exchange,
                "tradingsymbol": f"{exchange}:{symbol}"
            })

        # Limit results
        if len(results) >= 30:
            break

    return results

# -------------------------------
# BASIC USER DATA
# -------------------------------
@app.get("/profile")
def get_profile():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)
    return kite.profile()

@app.get("/funds")
def get_funds():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)
    return kite.margins(segment="equity")

# -------------------------------
# WATCHLIST APIs (MULTI)
# -------------------------------
@app.post("/watchlist/create")
def create_watchlist(name: str):
    data = load_watchlist()

    if name in data:
        raise HTTPException(status_code=400, detail="Already exists")

    data[name] = []
    save_watchlist(data)

    return {"message": f"{name} created"}



@app.delete("/watchlist/{name}")
def delete_watchlist(name: str):
    data = load_watchlist()

    if name not in data:
        raise HTTPException(status_code=404, detail="Not found")

    del data[name]
    save_watchlist(data)

    return {"message": "Deleted"}

@app.post("/watchlist/{name}/add")
def add_stock(name: str, symbol: str):
    data = load_watchlist()

    if name not in data:
        raise HTTPException(status_code=404, detail="Not found")

    if symbol not in data[name]:
        data[name].append(symbol)

    save_watchlist(data)
    return {"watchlist": data[name]}

@app.delete("/watchlist/{name}/remove")
def remove_stock(name: str, symbol: str):
    data = load_watchlist()

    if name not in data:
        raise HTTPException(status_code=404, detail="Not found")

    if symbol in data[name]:
        data[name].remove(symbol)

    save_watchlist(data)
    return {"watchlist": data[name]}

@app.get("/watchlist/{name}")
def get_watchlist(name: str):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    data = load_watchlist()

    if name not in data:
        raise HTTPException(status_code=404, detail="Not found")

    symbols = data[name]

    if not symbols:
        return {"watchlist": []}

    kite.set_access_token(access_token)
    ltp_data = kite.ltp(symbols)

    return {
        "watchlist": [
            {"symbol": s, "price": ltp_data[s]["last_price"]}
            for s in symbols
        ]
    }

@app.get("/watchlists")
def get_all_watchlists():
    return load_watchlist()
# -------------------------------
# GET ALL WATCHLIST WITH PRICE
# -------------------------------
@app.get("/watchlists/prices")
def get_all_watchlists_with_prices():

    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    data = load_watchlist()
    result = {}

    kite.set_access_token(access_token)

    for name, watchlist in data.items():
        if watchlist:
            try:
                ltp_data = kite.ltp(watchlist)
                result[name] = []
                for stock in watchlist:
                    result[name].append({
                        "symbol": stock,
                        "price": f"{ltp_data[stock]['last_price']:,.2f}"
                    })
            except Exception as e:
                result[name] = {"error": str(e)}
        else:
            result[name] = []

    return {"watchlists": result}   


# -------------------------------
# LTP Last Traded Price
# -------------------------------

# Single stock LTP :
@app.get("/ltp")
def get_ltp(symbol: str):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)
    data = kite.ltp(symbol)

    return {"symbol": symbol, "price": data[symbol]["last_price"]}


# -------------------------------
# QUOTE 
# -------------------------------
@app.get("/quote")
def get_quote(symbol: str):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)
    data = kite.quote(symbol)

    return data[symbol]

@app.get("/order/place_buy_sell")
def place_order_at_ltp(symbol: str, quantity: int, transaction_type: str, exchange: str = "NSE"):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    # Standardize exchange input to uppercase (NSE or BSE)
    exchange = exchange.upper()
    
    try:
        # 1. Fetch current Last Traded Price (LTP)
        # Construct instrument based on user choice, e.g., "NSE:INFY" or "BSE:INFY"
        instrument = f"{exchange}:{symbol}"
        ltp_data = kite.ltp(instrument)
        
        if not ltp_data or instrument not in ltp_data:
            raise Exception(f"Invalid symbol or exchange provided: {instrument}")

        current_price = ltp_data[instrument]['last_price']

        # 2. Place a LIMIT order at that exact price
        order_id = kite.place_order(
            tradingsymbol=symbol,
            exchange=exchange,  # Pass the dynamic exchange here
            transaction_type=transaction_type.upper(),
            quantity=quantity,
            order_type=kite.ORDER_TYPE_LIMIT,
            price=current_price,
            product=kite.PRODUCT_CNC,
            variety=kite.VARIETY_REGULAR,
            validity=kite.VALIDITY_DAY
        )

        return {
            "symbol": symbol,
            "exchange": exchange,
            "executed_at_price": current_price,
            "order_id": order_id
        }

    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed: {str(e)}")
    
    
@app.put("/order/modify")
def modify_order(order_id: str, quantity: int):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        kite.modify_order(
            variety=kite.VARIETY_REGULAR,
            order_id=order_id,
            quantity=quantity
        )
        return {"message": "Modified"}

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/order/cancel")
def cancel_order(order_id: str):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        kite.cancel_order(
            variety=kite.VARIETY_REGULAR,
            order_id=order_id
        )
        return {"message": "Cancelled"}

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# -------------------------------
# FETCH ALL ORDERS
# -------------------------------
@app.get("/orders/status")
def get_orders():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        return kite.orders()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# -------------------------------
# BUY ORDERS ONLY
# -------------------------------
@app.get("/orders/buy/status")
def get_buy_orders():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        orders = kite.orders()
        buy_orders = [
            order for order in orders
            if order.get("transaction_type") == "BUY"
        ]
        return buy_orders

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# -------------------------------
# SELL ORDERS ONLY
# -------------------------------
@app.get("/orders/sell/status")
def get_sell_orders():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        orders = kite.orders()
        sell_orders = [
            order for order in orders
            if order.get("transaction_type") == "SELL"
        ]
        return sell_orders

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# -------------------------------
# ORDER HISTORY
# -------------------------------
@app.get("/order/history")
def order_history(order_id: str):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        return kite.order_history(order_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# -------------------------------
# OPTIONAL: FILTER API (BEST PRACTICE)
# -------------------------------
@app.get("/orders/filter")
def filter_orders(transaction_type: str = None, status: str = None):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        orders = kite.orders()

        if transaction_type:
            orders = [
                o for o in orders
                if o.get("transaction_type") == transaction_type.upper()
            ]

        if status:
            orders = [
                o for o in orders
                if o.get("status") == status.upper()
            ]

        return orders

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/trades")
def get_trades():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)
    return kite.trades()

@app.get("/order/trades")
def order_trades(order_id: str):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)
    return kite.order_trades(order_id)



# -------------------------------
# PORTFOLIO HOLDINGS
# -------------------------------
@app.get("/Portfolio/holdings") # Get current holdings
def get_holdings():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    try:
        kite.set_access_token(access_token)

        holdings = kite.holdings()

        if not holdings:
            return {"holdings": []}

        result = []

        for stock in holdings:
            result.append({
                "symbol": stock["tradingsymbol"],
                "exchange": stock["exchange"],
                "quantity": stock["quantity"],
                "avg_price": f"{stock['average_price']:,.2f}",
                "ltp": f"{stock['last_price']:,.2f}",
                "pnl": f"{stock['pnl']:,.2f}"
            })

        return {"holdings": result}

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    
# -------------------------------
# PORTFOLIO POSITIONS
# -------------------------------

@app.get("/portfolio/positions")
def get_positions():
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)
    return kite.positions()

@app.post("/portfolio/positions/convert")
def convert_position(symbol: str, quantity: int):
    if not access_token:
        raise HTTPException(status_code=401, detail="Login required")

    kite.set_access_token(access_token)

    try:
        kite.convert_position(
            tradingsymbol=symbol,
            exchange=kite.EXCHANGE_NSE,
            transaction_type=kite.TRANSACTION_TYPE_BUY,
            position_type=kite.POSITION_TYPE_DAY,
            quantity=quantity,
            old_product=kite.PRODUCT_MIS,
            new_product=kite.PRODUCT_CNC
        )

        return {"message": "Converted"}

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))