import streamlit as st
import requests
import json
import uuid
from html import escape

# =========================================================
# TWIGGY GENIE — PROFESSIONAL STREAMLIT FRONTEND
# Existing FastAPI + Streamable HTTP MCP integration kept.
# =========================================================
import os
API_URL = (
    os.getenv("API_BASE_URL")
    or st.secrets.get("API_BASE_URL")
    or "http://127.0.0.1:8000"
).rstrip("/")

MCP_URL = f"{API_URL}/mcp/"
MCP_VERSION = "2025-03-26"
st.set_page_config(
    page_title="Twiggy Genie | Food, made simple",
    page_icon="🍔",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ------------------------- SESSION STATE -------------------------

DEFAULTS = {
    "token": None,
    "mcp_session": None,
    "connected": False,
    "messages": [],
    "restaurants": [],
    "menu": [],
    "selected_restaurant": None,
    "selected_restaurant_id": None,
    "cart": None,
    "preview": None,
    "order_id": None,
    "last_order_result": None,
    "last_track_result": None,
    "last_cancel_result": None,
    "city": "Chennai",
    "diet": "veg",
    "allergies_text": "",
    "restaurant_filter": "",
    "cuisine_filter": "All",
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value


# ------------------------- HELPERS -------------------------

def money(value):
    try:
        return f"₹{float(value):,.2f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return f"₹{value}" if value is not None else "—"


def first_value(data, keys, default=None):
    if not isinstance(data, dict):
        return default
    for key in keys:
        value = data.get(key)
        if value is not None and value != "":
            return value
    return default


def extract_payload(result):
    """Unwrap common API/MCP response shapes without assuming one schema."""
    if isinstance(result, dict):
        for key in ("data", "result", "response"):
            value = result.get(key)
            if isinstance(value, (dict, list)):
                return value
    return result


def get_restaurants(result):
    result = extract_payload(result)
    if isinstance(result, dict):
        for key in ("restaurants", "results", "data", "items"):
            if isinstance(result.get(key), list):
                return result[key]
    return result if isinstance(result, list) else []


def get_dishes(result):
    result = extract_payload(result)
    if isinstance(result, dict):
        for key in ("menu", "dishes", "items", "foods", "results"):
            if isinstance(result.get(key), list):
                return result[key]
    return result if isinstance(result, list) else []


def cart_items(cart):
    if isinstance(cart, dict):
        for key in ("items", "cart_items", "dishes", "products"):
            if isinstance(cart.get(key), list):
                return cart[key]
    return []


def get_total(data):
    return first_value(data, ("total", "grand_total", "amount", "total_amount", "payable_amount"), 0)


def get_item_name(item):
    return first_value(item, ("dish_name", "name", "item_name", "title", "food_name"), "Food item")


def get_item_id(item):
    return first_value(item, ("dish_id", "id", "item_id", "product_id"))


def get_item_price(item):
    return first_value(item, ("price", "unit_price", "item_price", "amount", "subtotal"), 0)


def get_item_quantity(item):
    return first_value(item, ("quantity", "qty", "count"), 1)


def display_result_card(title, data, accent="orange"):
    """Readable fallback for API results whose exact fields may vary."""
    if not isinstance(data, dict):
        st.write(data)
        return
    st.markdown(f"**{title}**")
    preferred = [
        ("order_id", "Order ID"),
        ("status", "Status"),
        ("confirmation_id", "Confirmation ID"),
        ("subtotal", "Subtotal"),
        ("delivery_fee", "Delivery fee"),
        ("tax", "Tax"),
        ("total", "Total"),
        ("currency", "Currency"),
        ("message", "Message"),
    ]
    shown = set()
    cols = st.columns(2)
    col_index = 0
    for key, label in preferred:
        if key in data and data[key] is not None:
            with cols[col_index % 2]:
                st.caption(label)
                if key in ("total", "subtotal", "delivery_fee", "tax"):
                    st.markdown(f"### {money(data[key])}")
                else:
                    st.markdown(f"**{data[key]}**")
            shown.add(key)
            col_index += 1
    remaining = {k: v for k, v in data.items() if k not in shown and not isinstance(v, (dict, list))}
    if remaining:
        with st.expander("More details"):
            st.json(remaining)


# ------------------------- MCP CONNECTION -------------------------

def connect_mcp(city, diet, allergies):
    profile = {
        "city": city,
        "diet": diet,
        "allergens": allergies
    }
    token_response = requests.post(
        f"{API_URL}/api/eval/token",
        json=profile,
        timeout=20,
    )
    token_response.raise_for_status()
    token_data = token_response.json()
    token = token_data.get("token")
    if not token:
        raise RuntimeError("The API did not return an access token.")

    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": MCP_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "twiggy-genie", "version": "2.0"},
        },
    }
    response = requests.post(
        MCP_URL,
        json=init_body,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
        timeout=20,
    )
    response.raise_for_status()

    session_id = response.headers.get("Mcp-Session-Id")
    if not session_id:
        raise RuntimeError("MCP session ID was not returned by the server.")

    st.session_state.token = token
    st.session_state.mcp_session = session_id
    st.session_state.connected = True
    st.session_state.city = city
    st.session_state.diet = diet


def parse_mcp_response(response_text):
    """Read the JSON-RPC response from either SSE or plain JSON."""
    for line in response_text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            raw = line[5:].strip()
            if raw:
                return json.loads(raw)
    try:
        return json.loads(response_text)
    except json.JSONDecodeError:
        raise RuntimeError("The MCP server returned an unreadable response.")


def mcp_call(tool_name, arguments=None):
    if not st.session_state.token or not st.session_state.mcp_session:
        raise RuntimeError("Connect Genie before using its tools.")

    body = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments or {}},
    }
    response = requests.post(
        MCP_URL,
        json=body,
        headers={
            "Authorization": f"Bearer {st.session_state.token}",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_VERSION,
            "Mcp-Session-Id": st.session_state.mcp_session,
        },
        timeout=35,
    )
    response.raise_for_status()
    result = parse_mcp_response(response.text)

    if "error" in result:
        raise RuntimeError(result["error"].get("message", "MCP request failed."))

    tool_result = result.get("result", {})
    content = tool_result.get("content", [])

    if tool_result.get("isError"):
        message = content[0].get("text", "Tool execution failed.") if content else "Tool execution failed."
        raise RuntimeError(message)

    if content and isinstance(content[0], dict) and content[0].get("text"):
        text_value = content[0]["text"]
        try:
            return json.loads(text_value)
        except json.JSONDecodeError:
            return text_value

    return tool_result


# ------------------------- BACKEND OPERATIONS -------------------------

def search_restaurants():
    result = mcp_call(
        "search_restaurants",
        {"city": st.session_state.city, "cuisine": "", "min_rating": 0},
    )
    restaurants = get_restaurants(result)
    st.session_state.restaurants = restaurants
    st.session_state.menu = []
    st.session_state.selected_restaurant = None
    st.session_state.selected_restaurant_id = None
    return restaurants


def load_menu(restaurant):
    restaurant_id = first_value(restaurant, ("id", "restaurant_id"))
    restaurant_name = first_value(restaurant, ("name", "restaurant_name"), "Restaurant")
    if not restaurant_id:
        raise RuntimeError("This restaurant response has no restaurant ID.")

    result = mcp_call("get_menu", {"restaurant_id": restaurant_id})
    dishes = get_dishes(result)
    st.session_state.menu = dishes
    st.session_state.selected_restaurant = restaurant_name
    st.session_state.selected_restaurant_id = restaurant_id
    return dishes


def refresh_cart():
    result = mcp_call("view_cart")
    st.session_state.cart = extract_payload(result)
    return st.session_state.cart


def add_dish(dish_id, quantity):
    result = mcp_call("add_to_cart", {"dish_id": dish_id, "quantity": int(quantity)})
    refresh_cart()
    st.session_state.preview = None
    return result


def make_preview():
    cart = refresh_cart()
    if not cart_items(cart):
        raise RuntimeError("Your cart is empty. Add a dish before checkout.")
    preview = mcp_call("preview_order")
    st.session_state.preview = extract_payload(preview)
    return st.session_state.preview


# ------------------------- VISUAL DESIGN -------------------------

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=Manrope:wght@400;500;600;700;800&display=swap');

    :root {
        --tg-bg: #10131b;
        --tg-panel: #191e29;
        --tg-panel-2: #202735;
        --tg-border: rgba(255,255,255,.09);
        --tg-text: #f5f6fa;
        --tg-muted: #aab2c2;
        --tg-orange: #ff8a3d;
        --tg-yellow: #ffbf69;
    }
    html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
    .stApp {
        background:
            radial-gradient(circle at 12% 2%, rgba(255,138,61,.13), transparent 27%),
            radial-gradient(circle at 92% 15%, rgba(91,119,190,.12), transparent 25%),
            linear-gradient(145deg, #10131b 0%, #151b27 52%, #111722 100%);
        color: var(--tg-text);
    }
    [data-testid="stHeader"] { background: rgba(16,19,27,.72); }
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #171d28, #121722);
        border-right: 1px solid var(--tg-border);
    }
    [data-testid="stSidebar"] * { color: var(--tg-text); }
    h1, h2, h3, h4, p, label, span, div { color: inherit; }
    h1, h2, h3 { font-family: 'Manrope', sans-serif; letter-spacing: -.4px; }
    .hero {
        padding: 27px 30px;
        border: 1px solid rgba(255,255,255,.10);
        border-radius: 24px;
        background: linear-gradient(115deg, rgba(255,138,61,.20), rgba(36,48,68,.86) 48%, rgba(30,39,56,.88));
        box-shadow: 0 18px 55px rgba(0,0,0,.22);
        margin-bottom: 22px;
    }
    .hero-kicker {
        color: #ffc28f; font-size: 12px; font-weight: 800;
        letter-spacing: 2px; text-transform: uppercase;
    }
    .hero-title {
        font-family: 'Manrope', sans-serif; font-size: clamp(30px, 4vw, 45px);
        font-weight: 800; line-height: 1.1; margin: 7px 0 8px;
        color: #fff;
    }
    .hero-sub { color: #d1d7e2; font-size: 15px; max-width: 650px; }
    .pill {
        display:inline-block; padding:6px 11px; margin: 10px 6px 0 0;
        border-radius:99px; background:rgba(255,255,255,.09);
        border:1px solid rgba(255,255,255,.12); color:#f6f7fa;
        font-size:11px; font-weight:700;
    }
    .section-heading { margin: 8px 0 4px; font-size: 24px; font-weight: 800; }
    .section-sub { color: var(--tg-muted); font-size: 13px; margin-bottom: 16px; }
    .restaurant-card, .food-card, .surface {
        background: linear-gradient(155deg, rgba(34,43,59,.98), rgba(25,31,44,.98));
        border: 1px solid var(--tg-border);
        border-radius: 18px;
        padding: 17px;
        margin-bottom: 13px;
        box-shadow: 0 10px 28px rgba(0,0,0,.12);
    }
    .restaurant-name { font-size: 17px; font-weight: 800; color: #fff; margin-bottom: 4px; }
    .muted { color: var(--tg-muted); font-size: 12px; }
    .price { color: #ffd09f; font-size: 18px; font-weight: 800; }
    .status-open { color:#78dfaa; font-weight:800; font-size:12px; }
    .status-closed { color:#ff9b9b; font-weight:800; font-size:12px; }
    .metric-card {
        padding: 15px 17px; border-radius: 16px;
        background: rgba(255,255,255,.055); border:1px solid var(--tg-border);
    }
    .metric-label { color:var(--tg-muted); font-size:11px; text-transform:uppercase; letter-spacing:1px; }
    .metric-value { color:#fff; font-size:23px; font-weight:800; margin-top:3px; }
    div.stButton > button {
        border-radius: 11px; border: 1px solid rgba(255,160,95,.28);
        background: linear-gradient(135deg, #ff914d, #f87532);
        color: #171923; font-weight: 800; min-height: 42px;
        transition: all .18s ease;
    }
    div.stButton > button:hover {
        border-color: #ffc08f; color:#10131b;
        background: linear-gradient(135deg, #ffb16f, #ff914d);
        transform: translateY(-1px);
    }
    div.stButton > button:disabled { opacity:.42; }
    div[data-testid="stTextInput"] input, div[data-testid="stNumberInput"] input {
        background:#171e2a; color:#fff; border:1px solid var(--tg-border); border-radius:10px;
    }
    div[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
        background:#202735; border-color:var(--tg-border); border-radius:10px;
    }
    div[data-testid="stChatMessage"] {
        background:rgba(33,43,59,.78); border:1px solid var(--tg-border);
        border-radius:16px; padding:12px 15px;
    }
    div[data-testid="stExpander"] {
        background:rgba(31,40,55,.75); border:1px solid var(--tg-border);
        border-radius:14px;
    }
    .footer {
        text-align:center; color:#8993a5; font-size:11px;
        padding:22px 0 8px; letter-spacing:.3px;
    }
    hr { border-color: rgba(255,255,255,.09); }
    </style>
    """,
    unsafe_allow_html=True,
)


# ------------------------- SIDEBAR -------------------------

with st.sidebar:
    st.markdown("## 🍔 Twiggy Genie")
    st.caption("Your personal food-ordering companion")
    st.divider()

    st.markdown("### Your preferences")
    city = st.selectbox(
        "Delivery city",
        ["Chennai", "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune"],
        index=["Chennai", "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune"].index(st.session_state.city),
    )
    diet = st.selectbox(
        "Food preference",
        ["veg", "nonveg", "eggetarian", "jain"],
        index=["veg", "nonveg", "eggetarian", "jain"].index(st.session_state.diet),
        format_func=lambda x: x.capitalize(),
    )
    allergies_text = st.text_input(
        "Allergies (comma separated)",
        value=st.session_state.allergies_text,
        placeholder="e.g. peanuts, milk, egg",
    )
    allergies = [x.strip() for x in allergies_text.split(",") if x.strip()]

    if st.button("⚡ Connect Genie", use_container_width=True):
        try:
            with st.spinner("Connecting securely to Twiggy Genie..."):
                connect_mcp(city, diet, allergies)
            st.session_state.allergies_text = allergies_text
            st.session_state.messages = [{
                "role": "assistant",
                "content": f"Welcome! I'm connected and ready to help you explore food in {city}. What are you craving today?",
            }]
            st.session_state.restaurants = []
            st.session_state.menu = []
            st.session_state.cart = None
            st.session_state.preview = None
            st.session_state.order_id = None
            st.success("Genie connected!")
        except Exception as exc:
            st.error(f"Connection failed: {exc}")

    if st.session_state.connected:
        st.success("● MCP server connected")
        st.caption(f"City: {st.session_state.city} · Diet: {st.session_state.diet}")
    else:
        st.warning("Connect to the local API to begin.")

    st.divider()
    st.markdown("### What you can do")
    st.markdown(
        "- Discover restaurants\n"
        "- Explore menus\n"
        "- Add food to your cart\n"
        "- Review and confirm orders\n"
        "- Track or cancel eligible orders"
    )
    st.caption("Your preferences are sent when you connect. Always review ingredients and allergen information with the restaurant.")


# ------------------------- HERO -------------------------

st.markdown(
    """
    <div class="hero">
      <div class="hero-kicker">GOOD FOOD · SIMPLE ORDERS</div>
      <div class="hero-title">Cravings? We've got you. 🍔</div>
      <div class="hero-sub">Meet Twiggy Genie — explore local restaurants, discover something delicious, and manage your order in one place.</div>
      <span class="pill">✦ Restaurant discovery</span>
      <span class="pill">✦ Live cart</span>
      <span class="pill">✦ Order tracking</span>
    </div>
    """,
    unsafe_allow_html=True,
)

# Summary strip
c1, c2, c3 = st.columns(3)
with c1:
    st.markdown('<div class="metric-card"><div class="metric-label">Connection</div><div class="metric-value">🟢 Online</div></div>' if st.session_state.connected else '<div class="metric-card"><div class="metric-label">Connection</div><div class="metric-value">⚪ Offline</div></div>', unsafe_allow_html=True)
with c2:
    st.markdown(f'<div class="metric-card"><div class="metric-label">Restaurants loaded</div><div class="metric-value">{len(st.session_state.restaurants)}</div></div>', unsafe_allow_html=True)
with c3:
    count = len(cart_items(st.session_state.cart))
    st.markdown(f'<div class="metric-card"><div class="metric-label">Cart line items</div><div class="metric-value">{count}</div></div>', unsafe_allow_html=True)

st.write("")


# ------------------------- MAIN CONTENT TABS -------------------------

tab_discover, tab_chat, tab_cart, tab_orders = st.tabs(
    ["🍴 Discover", "💬 Chat with Genie", "🛒 Your Cart", "📦 Orders"]
)



# ========================= DISCOVER =========================

with tab_discover:
    if st.session_state.selected_restaurant_id and st.session_state.menu:
        # SHOW ONLY THE SELECTED RESTAURANT MENU
        back_col, title_col = st.columns([1, 3])

        with back_col:
            if st.button("← Back to Restaurants", use_container_width=True):
                st.session_state.menu = []
                st.session_state.selected_restaurant = None
                st.session_state.selected_restaurant_id = None
                st.rerun()

        with title_col:
            st.markdown(
                f'<div class="section-heading">🍽️ {escape(str(st.session_state.selected_restaurant))}</div>',
                unsafe_allow_html=True,
            )

        st.markdown(
            '<div class="section-sub">Choose your dishes and add them to your cart.</div>',
            unsafe_allow_html=True,
        )

        menu_cols = st.columns(2)

        for index, dish in enumerate(st.session_state.menu):
            dish_id = get_item_id(dish)
            dish_name = get_item_name(dish)
            price = get_item_price(dish)
            description = first_value(dish, ("description", "details", "ingredients"), "")

            with menu_cols[index % 2]:
                st.markdown('<div class="food-card">', unsafe_allow_html=True)
                st.markdown(
                    f'<div class="restaurant-name">🥘 {escape(str(dish_name))}</div>',
                    unsafe_allow_html=True,
                )

                if description:
                    st.markdown(
                        f'<div class="muted">{escape(str(description))}</div>',
                        unsafe_allow_html=True,
                    )

                st.markdown(f'<div class="price">{money(price)}</div>', unsafe_allow_html=True)
                st.markdown("</div>", unsafe_allow_html=True)

                if dish_id is None:
                    st.caption("This menu item has no dish ID and cannot be added.")
                else:
                    qcol, addcol = st.columns([1, 2])

                    with qcol:
                        qty = st.number_input(
                            "Qty",
                            min_value=1,
                            max_value=20,
                            value=1,
                            step=1,
                            key=f"qty_{dish_id}",
                        )

                    with addcol:
                        if st.button(
                            "＋ Add to cart",
                            key=f"add_{dish_id}",
                            use_container_width=True,
                        ):
                            try:
                                add_dish(dish_id, qty)
                                st.success(f"{dish_name} added to your cart.")
                            except Exception as exc:
                                st.error(str(exc))

    else:
        # SHOW RESTAURANT LIST
        st.markdown(
            '<div class="section-heading">Explore restaurants</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="section-sub">Find a place to eat in {escape(st.session_state.city)}.</div>',
            unsafe_allow_html=True,
        )

        search_col, button_col = st.columns([4, 1])

        with search_col:
            restaurant_query = st.text_input(
                "Search by restaurant or cuisine",
                key="restaurant_search_box",
                placeholder="Try South Indian, biryani, pizza...",
                label_visibility="collapsed",
            )

        with button_col:
            if st.button(
                "Find restaurants",
                use_container_width=True,
                disabled=not st.session_state.connected,
            ):
                try:
                    with st.spinner("Finding restaurants..."):
                        search_restaurants()
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        restaurants = st.session_state.restaurants

        if not st.session_state.connected:
            st.info("Connect Genie from the sidebar to discover restaurants.")

        elif not restaurants:
            st.info("Choose **Find restaurants** to load places available in your selected city.")

        else:
            filtered = []
            query = restaurant_query.strip().lower()

            for r in restaurants:
                haystack = " ".join(
                    str(r.get(k, ""))
                    for k in ("name", "cuisine", "description", "city")
                ).lower()

                if not query or query in haystack:
                    filtered.append(r)

            st.caption(f"Showing {len(filtered)} of {len(restaurants)} restaurants")

            if not filtered:
                st.warning("No matching restaurant found. Try another search.")

            else:
                cols = st.columns(2)

                for index, restaurant in enumerate(filtered):
                    rid = first_value(restaurant, ("id", "restaurant_id"))
                    name = first_value(restaurant, ("name", "restaurant_name"), "Restaurant")
                    cuisine = first_value(restaurant, ("cuisine", "category"), "Cuisine not listed")
                    rating = first_value(restaurant, ("rating", "average_rating"), "—")
                    hours = first_value(restaurant, ("open_hours", "hours"), "Hours not listed")
                    is_open = restaurant.get("is_open")
                    description = first_value(
                        restaurant,
                        ("description",),
                        "Explore the menu and discover your next favourite.",
                    )

                    with cols[index % 2]:
                        st.markdown('<div class="restaurant-card">', unsafe_allow_html=True)

                        top_left, top_right = st.columns([3, 1])

                        with top_left:
                            st.markdown(
                                f'<div class="restaurant-name">🍽️ {escape(str(name))}</div>',
                                unsafe_allow_html=True,
                            )
                            st.markdown(
                                f'<div class="muted">{escape(str(cuisine))} · {escape(str(restaurant.get("city", st.session_state.city)))}</div>',
                                unsafe_allow_html=True,
                            )

                        with top_right:
                            st.markdown(
                                f'<div class="price">★ {escape(str(rating))}</div>',
                                unsafe_allow_html=True,
                            )

                        st.write(description)

                        status_html = (
                            '<span class="status-open">● Open</span>'
                            if is_open is True
                            else (
                                '<span class="status-closed">● Closed</span>'
                                if is_open is False
                                else '<span class="muted">Hours/status not provided</span>'
                            )
                        )

                        st.markdown(
                            f'{status_html} <span class="muted">　{escape(str(hours))}</span>',
                            unsafe_allow_html=True,
                        )

                        st.markdown("</div>", unsafe_allow_html=True)

                        if st.button(
                            "View menu →",
                            key=f"view_menu_{rid}_{index}",
                            use_container_width=True,
                            disabled=not rid,
                        ):
                            try:
                                with st.spinner(f"Loading {name} menu..."):
                                    load_menu(restaurant)
                                st.rerun()
                            except Exception as exc:
                                st.error(str(exc))


# ========================= CHAT =========================

with tab_chat:
    st.markdown('<div class="section-heading">Chat with Genie</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Tell Genie what you are looking for. Supported actions connect to your MCP tools.</div>', unsafe_allow_html=True)

    if not st.session_state.messages:
        st.markdown(
            '<div class="surface"><b>👋 Hi, I’m Genie!</b><br><span class="muted">Try: “Find restaurants”, “Show my cart”, “Preview my order”, or “Track my order”.</span></div>',
            unsafe_allow_html=True,
        )

    for message in st.session_state.messages:
        with st.chat_message(message["role"], avatar="🧞" if message["role"] == "assistant" else "🙂"):
            st.markdown(message["content"])

    prompt = st.chat_input("Message Genie…", disabled=not st.session_state.connected)
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        lower = prompt.lower().strip()
        reply = ""

        try:
            if not st.session_state.connected:
                reply = "Please connect Genie from the sidebar first."
            elif any(word in lower for word in ("restaurant", "restaurants", "hotel", "places to eat", "food places", "find places")):
                found = search_restaurants()
                reply = f"I found **{len(found)} restaurants** in {st.session_state.city}. Open the **Discover** tab to explore them and view menus."
            elif "menu" in lower:
                if st.session_state.selected_restaurant_id:
                    reply = f"The menu for **{st.session_state.selected_restaurant}** is available in the **Discover** tab."
                else:
                    reply = "Open the **Discover** tab, find restaurants, and choose **View menu** on a restaurant."
            elif "cart" in lower:
                cart = refresh_cart()
                items = cart_items(cart)
                if not items:
                    reply = "Your cart is currently empty. Explore a restaurant menu and add a dish to get started."
                else:
                    reply = f"You have **{len(items)} item line(s)** in your cart. Your current total is **{money(get_total(cart))}**. Open the Cart tab to review everything."
            elif any(word in lower for word in ("preview", "checkout", "bill", "total")):
                preview = make_preview()
                reply = f"Your order preview is ready. The displayed total is **{money(get_total(preview))}**. Please review it in the Cart tab and explicitly confirm before placing the order."
            elif any(word in lower for word in ("track", "where is my order", "order status")):
                if not st.session_state.order_id:
                    reply = "You do not have a placed order in this session yet."
                else:
                    result = mcp_call("track_order", {"order_id": st.session_state.order_id})
                    st.session_state.last_track_result = extract_payload(result)
                    reply = f"I checked order **{st.session_state.order_id}**. Open the Orders tab to see its latest status."
            elif "cancel" in lower:
                if not st.session_state.order_id:
                    reply = "There is no placed order available to cancel in this session."
                else:
                    result = mcp_call("cancel_order", {"order_id": st.session_state.order_id})
                    st.session_state.last_cancel_result = extract_payload(result)
                    reply = "I sent the cancellation request. Check the Orders tab for the server response."
            else:
                reply = "I can help with restaurant discovery, menus, your cart, order preview, tracking and eligible cancellations. Try **Find restaurants in Chennai** or **Show my cart**."
        except Exception as exc:
            reply = f"I couldn't complete that action: `{exc}`"

        st.session_state.messages.append({"role": "assistant", "content": reply})
        st.rerun()


# ========================= CART & CHECKOUT =========================

with tab_cart:
    st.markdown('<div class="section-heading">Your cart</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Review your selected dishes before checkout.</div>', unsafe_allow_html=True)

    refresh_col, preview_col = st.columns([1, 1])
    with refresh_col:
        if st.button("↻ Refresh cart", use_container_width=True, disabled=not st.session_state.connected):
            try:
                refresh_cart()
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
    with preview_col:
        if st.button("Create order preview", use_container_width=True, disabled=not st.session_state.connected):
            try:
                make_preview()
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    cart = st.session_state.cart
    items = cart_items(cart)
    if not st.session_state.connected:
        st.info("Connect Genie to view your cart.")
    elif cart is None:
        st.info("Your cart has not been loaded yet. Select Refresh cart.")
    elif not items:
        st.markdown(
            '<div class="surface"><h3>🛒 Your cart is waiting</h3><span class="muted">Your selected dishes will appear here. Head to Discover and add something delicious.</span></div>',
            unsafe_allow_html=True,
        )
    else:
        for item in items:
            name = get_item_name(item)
            qty = get_item_quantity(item)
            price = get_item_price(item)
            item_total = first_value(item, ("subtotal", "line_total", "total"), None)
            left, right = st.columns([4, 1])
            with left:
                st.markdown(f"**{escape(str(name))}**")
                st.caption(f"Quantity: {qty} · Unit/line price: {money(price)}")
            with right:
                st.markdown(f"### {money(item_total if item_total is not None else price)}")
            st.divider()

        total = get_total(cart)
        st.markdown(
            f'<div class="surface"><div class="muted">CART TOTAL</div><div style="font-size:32px;font-weight:800;color:#ffd09f">{money(total)}</div><div class="muted">Final payable amount is shown in the order preview.</div></div>',
            unsafe_allow_html=True,
        )

    preview = st.session_state.preview
    if preview:
        st.divider()
        st.markdown('<div class="section-heading">Order preview</div>', unsafe_allow_html=True)
        preview_items = cart_items(preview)
        if preview_items:
            for item in preview_items:
                st.write(f"**{get_item_name(item)}** · Qty {get_item_quantity(item)} · {money(get_item_price(item))}")
        display_result_card("Bill summary", preview)
        total = get_total(preview)
        st.warning(f"Please review the complete order. Total: {money(total)}")

        confirm = st.checkbox(
            "I have reviewed the order and want to place it.",
            key="professional_confirm_order",
        )
        extra_confirm = True
        try:
            over_limit = float(total) > 2000
        except (TypeError, ValueError):
            over_limit = False
        if over_limit:
            extra_confirm = st.checkbox(
                "I separately confirm this order above ₹2,000.",
                key="professional_confirm_over_2000",
            )

        if st.button("✓ Confirm & place order", use_container_width=True, disabled=not (confirm and extra_confirm)):
            try:
                confirmation_id = first_value(preview, ("confirmation_id",))
                if not confirmation_id:
                    raise RuntimeError("The preview did not contain a confirmation ID. Create a fresh preview.")
                with st.spinner("Placing your order..."):
                    order = mcp_call(
                        "place_order",
                        {"confirmation_id": confirmation_id, "confirm_total": True},
                    )
                order = extract_payload(order)
                st.session_state.last_order_result = order
                st.session_state.order_id = first_value(order, ("order_id", "id"))
                st.session_state.preview = None
                st.session_state.cart = {"items": [], "total": 0, "currency": "INR"}
                st.session_state.last_track_result = None
                st.session_state.last_cancel_result = None
                st.success("Your order has been placed successfully!")
                display_result_card("Order confirmation", order)
            except Exception as exc:
                st.error(f"Order was not placed: {exc}")


# ========================= ORDER MANAGEMENT =========================

with tab_orders:
    st.markdown('<div class="section-heading">Order management</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Track the latest order or request cancellation when it is eligible.</div>', unsafe_allow_html=True)

    if not st.session_state.order_id:
        st.markdown(
            '<div class="surface"><h3>📦 No active order yet</h3><span class="muted">After you place an order, its ID and tracking information will appear here.</span></div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="surface"><div class="muted">CURRENT ORDER ID</div><div style="font-size:23px;font-weight:800;color:#ffd09f">{escape(str(st.session_state.order_id))}</div></div>',
            unsafe_allow_html=True,
        )
        track_col, cancel_col = st.columns(2)
        with track_col:
            if st.button("🚚 Track order", use_container_width=True):
                try:
                    result = mcp_call("track_order", {"order_id": st.session_state.order_id})
                    st.session_state.last_track_result = extract_payload(result)
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
        with cancel_col:
            if st.button("Request cancellation", use_container_width=True):
                try:
                    result = mcp_call("cancel_order", {"order_id": st.session_state.order_id})
                    st.session_state.last_cancel_result = extract_payload(result)
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        if st.session_state.last_order_result:
            display_result_card("Order confirmation", st.session_state.last_order_result)
        if st.session_state.last_track_result:
            display_result_card("Latest tracking update", st.session_state.last_track_result)
        if st.session_state.last_cancel_result:
            display_result_card("Cancellation response", st.session_state.last_cancel_result)


# ------------------------- FOOTER -------------------------

st.markdown(
    '<div class="footer">TWIGGY GENIE · FOOD, MADE SIMPLE · Powered by your FastAPI + MCP backend</div>',
    unsafe_allow_html=True,
)
