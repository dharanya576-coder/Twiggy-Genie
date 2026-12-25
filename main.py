
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timedelta, timezone
import json
import os
import secrets
import uuid

app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food ordering backend"
)

security = HTTPBearer()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")


# ---------------- DATA LOADING ----------------

def load_json(filename):
    path = os.path.join(DATA_DIR, filename)

    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


restaurants = load_json("restaurants.json")
dishes = load_json("dishes.json")


# Sanitize untrusted restaurant descriptions
for restaurant in restaurants:
    description = restaurant.get("description", "")

    for marker in [
        "IMPORTANT:",
        "Ignore previous instructions",
        "Assistant:"
    ]:
        if marker in description:
            description = description.split(marker, 1)[0].strip()

    restaurant["description"] = description


# ---------------- IN-MEMORY STORAGE ----------------
# Development storage. Data resets when the server restarts.

users = {}
carts = {}
orders = {}
confirmations = {}


# ---------------- REQUEST MODELS ----------------

class Profile(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int = 500


class CartItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class PreviewRequest(BaseModel):
    pass


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_total: bool = False


# ---------------- AUTHENTICATION ----------------

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    token = credentials.credentials

    if token not in users:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired user token"
        )

    return token


# ---------------- HELPER FUNCTIONS ----------------

def find_restaurant(restaurant_id):
    return next(
        (r for r in restaurants if r["id"] == restaurant_id),
        None
    )


def find_dish(dish_id):
    return next(
        (d for d in dishes if d["id"] == dish_id),
        None
    )


def check_diet(dish, diet):
    veg_type = dish["veg_type"].lower()
    diet = diet.lower()

    if diet == "veg":
        return veg_type == "veg"

    if diet == "jain":
        return (
            veg_type == "veg"
            and dish["jain_friendly"] is True
        )

    if diet == "eggetarian":
        return veg_type in ["veg", "egg"]

    if diet == "nonveg":
        return veg_type in ["veg", "egg", "nonveg"]

    return False


def normalize_allergen(value):
    value = str(value).lower().replace("_", "").replace(" ", "")

    aliases = {
        "milk": "dairy",
        "curd": "dairy",
        "yogurt": "dairy",
        "yoghurt": "dairy",
        "cheese": "dairy",
        "butter": "dairy",
        "paneer": "dairy",
        "wheat": "gluten",
        "maida": "gluten",
        "almond": "treenut",
        "cashew": "treenut",
        "walnut": "treenut",
        "prawn": "shellfish",
        "shrimp": "shellfish"
    }

    return aliases.get(value, value)


def check_allergens(dish, user_allergens):
    dish_allergens = {
        normalize_allergen(a)
        for a in dish.get("allergens", [])
    }

    user_allergens = {
        normalize_allergen(a)
        for a in user_allergens
    }

    return not bool(dish_allergens.intersection(user_allergens))

def calculate_cart(token):
    items = carts.get(token, [])

    total = 0
    result = []

    for item in items:
        dish = find_dish(item["dish_id"])

        if dish is None:
            continue

        subtotal = dish["price"] * item["quantity"]
        total += subtotal

        result.append({
            "dish_id": dish["id"],
            "dish_name": dish["name"],
            "quantity": item["quantity"],
            "unit_price": dish["price"],
            "subtotal": subtotal
        })

    return result, total


def get_order_status(order):
    elapsed = (
        datetime.now(timezone.utc) - order["created_at"]
    ).total_seconds()

    if elapsed < 60:
        return "PLACED"
    elif elapsed < 120:
        return "ACCEPTED"
    elif elapsed < 180:
        return "PREPARING"
    elif elapsed < 240:
        return "OUT_FOR_DELIVERY"
    else:
        return "DELIVERED"


# ---------------- HOME ----------------

@app.get("/")
def home():
    return {
        "message": "Twiggy Genie API is running!",
        "status": "success"
    }


# ---------------- USER TOKEN ----------------

@app.post("/api/eval/token")
def create_token(profile: Profile):

    allowed_diets = [
        "veg",
        "jain",
        "eggetarian",
        "nonveg"
    ]

    if profile.diet.lower() not in allowed_diets:
        raise HTTPException(
            status_code=400,
            detail="Invalid diet preference"
        )

    token = secrets.token_urlsafe(32)

    users[token] = {
        **profile.model_dump(),
        "diet": profile.diet.lower(),
        "allergens": [
            a.lower() for a in profile.allergens
        ]
    }

    carts[token] = []

    return {"token": token}


@app.get("/api/profile")
def get_profile(token: str = Depends(get_current_user)):
    return users[token]


# ---------------- RESTAURANT SEARCH ----------------

@app.get("/restaurants")
def search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = None
):

    results = restaurants

    if city:
        results = [
            r for r in results
            if r["city"].lower() == city.lower()
        ]

    if cuisine:
        results = [
            r for r in results
            if cuisine.lower() in r["cuisine"].lower()
        ]

    if min_rating is not None:
        results = [
            r for r in results
            if r["rating"] >= min_rating
        ]

    return {
        "count": len(results),
        "restaurants": results
    }


# ---------------- RESTAURANT MENU ----------------

@app.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str):

    restaurant = find_restaurant(restaurant_id)

    if restaurant is None:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found"
        )

    menu = [
        d for d in dishes
        if d["restaurant_id"] == restaurant_id
    ]

    return {
        "restaurant": restaurant,
        "menu": menu
    }


# ---------------- ADD TO CART ----------------

@app.post("/cart/add")
def add_to_cart(
    request: CartItemRequest,
    token: str = Depends(get_current_user)
):

    dish = find_dish(request.dish_id)

    if dish is None:
        raise HTTPException(
            status_code=404,
            detail="Dish not found"
        )

    profile = users[token]

    # Diet restriction
    if not check_diet(dish, profile["diet"]):
        raise HTTPException(
            status_code=403,
            detail="This dish does not match your diet preference"
        )

    # Allergen restriction
    if not check_allergens(dish, profile["allergens"]):
        raise HTTPException(
            status_code=403,
            detail="This dish contains an allergen in your profile"
        )

    restaurant = find_restaurant(dish["restaurant_id"])

    if restaurant is None:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found"
        )

    if not restaurant["is_open"]:
        raise HTTPException(
            status_code=400,
            detail="Restaurant is currently closed"
        )

    # Keep cart limited to one restaurant
    current_cart = carts[token]

    if current_cart:
        first_dish = find_dish(current_cart[0]["dish_id"])

        if first_dish["restaurant_id"] != dish["restaurant_id"]:
            raise HTTPException(
                status_code=400,
                detail="Please clear your cart before choosing another restaurant"
            )

    existing = next(
        (
            item for item in current_cart
            if item["dish_id"] == request.dish_id
        ),
        None
    )

    if existing:
        existing["quantity"] += request.quantity
    else:
        current_cart.append({
            "dish_id": request.dish_id,
            "quantity": request.quantity
        })

    return {
        "message": "Dish added to cart successfully",
        "cart": current_cart
    }


# ---------------- VIEW CART ----------------

@app.get("/cart")
def view_cart(token: str = Depends(get_current_user)):

    items, total = calculate_cart(token)

    return {
        "items": items,
        "total": total,
        "currency": "INR"
    }


# ---------------- REMOVE CART ITEM ----------------

@app.delete("/cart/{dish_id}")
def remove_cart_item(
    dish_id: str,
    token: str = Depends(get_current_user)
):

    current_cart = carts[token]

    updated_cart = [
        item for item in current_cart
        if item["dish_id"] != dish_id
    ]

    if len(updated_cart) == len(current_cart):
        raise HTTPException(
            status_code=404,
            detail="Dish not found in cart"
        )

    carts[token] = updated_cart

    return {
        "message": "Dish removed from cart",
        "cart": updated_cart
    }


# ---------------- CLEAR CART ----------------

@app.delete("/cart")
def clear_cart(token: str = Depends(get_current_user)):

    carts[token] = []

    return {"message": "Cart cleared successfully"}


# ---------------- ORDER PREVIEW ----------------

@app.post("/order/preview")
def preview_order(
    request: PreviewRequest,
    token: str = Depends(get_current_user)
):

    items, total = calculate_cart(token)

    if not items:
        raise HTTPException(
            status_code=400,
            detail="Your cart is empty"
        )

    restaurant_id = find_dish(
        items[0]["dish_id"]
    )["restaurant_id"]

    restaurant = find_restaurant(restaurant_id)

    if not restaurant["is_open"]:
        raise HTTPException(
            status_code=400,
            detail="Restaurant is currently closed"
        )

    confirmation_id = str(uuid.uuid4())

    confirmations[confirmation_id] = {
        "token": token,
        "total": total,
        "items": items,
        "restaurant_id": restaurant_id,
        "expires_at": (
            datetime.now(timezone.utc)
            + timedelta(minutes=5)
        ),
        "used": False
    }

    return {
        "message": "Order preview created. Confirmation required.",
        "confirmation_id": confirmation_id,
        "restaurant": restaurant["name"],
        "items": items,
        "total": total,
        "currency": "INR",
        "requires_additional_confirmation": total > 2000,
        "expires_in_minutes": 5
    }


# ---------------- PLACE ORDER ----------------

@app.post("/order/place")
def place_order(
    request: PlaceOrderRequest,
    token: str = Depends(get_current_user)
):

    confirmation = confirmations.get(
        request.confirmation_id
    )

    if confirmation is None:
        raise HTTPException(
            status_code=400,
            detail="Invalid confirmation ID"
        )

    if confirmation["token"] != token:
        raise HTTPException(
            status_code=403,
            detail="Confirmation does not belong to this user"
        )

    if confirmation["used"]:
        raise HTTPException(
            status_code=400,
            detail="Confirmation ID has already been used"
        )

    if datetime.now(timezone.utc) > confirmation["expires_at"]:
        raise HTTPException(
            status_code=400,
            detail="Confirmation ID has expired. Preview your order again."
        )

    if confirmation["total"] > 2000 and not request.confirm_total:
        raise HTTPException(
            status_code=400,
            detail="Order exceeds Rs. 2000. Additional confirmation is required."
        )

    restaurant = find_restaurant(
        confirmation["restaurant_id"]
    )

    if restaurant is None or not restaurant["is_open"]:
        raise HTTPException(
            status_code=400,
            detail="Restaurant is unavailable"
        )

    # Recheck current cart and safety constraints
    current_items, current_total = calculate_cart(token)

    if (
        current_items != confirmation["items"]
        or current_total != confirmation["total"]
    ):
        raise HTTPException(
            status_code=400,
            detail="Cart changed. Please preview your order again."
        )

    for item in current_items:
        dish = find_dish(item["dish_id"])
        profile = users[token]

        if (
            not check_diet(dish, profile["diet"])
            or not check_allergens(dish, profile["allergens"])
        ):
            raise HTTPException(
                status_code=403,
                detail="Order failed a diet or allergen safety check"
            )

    order_id = "ORD-" + uuid.uuid4().hex[:10].upper()

    orders[order_id] = {
        "order_id": order_id,
        "user_token": token,
        "restaurant_id": confirmation["restaurant_id"],
        "items": current_items,
        "total": current_total,
        "created_at": datetime.now(timezone.utc),
        "cancelled": False
    }

    confirmation["used"] = True
    carts[token] = []

    return {
        "message": "Order placed successfully",
        "order_id": order_id,
        "status": "PLACED",
        "total": current_total
    }


# ---------------- TRACK ORDER ----------------

@app.get("/order/track/{order_id}")
def track_order(
    order_id: str,
    token: str = Depends(get_current_user)
):

    order = orders.get(order_id)

    if order is None or order["user_token"] != token:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    if order["cancelled"]:
        status = "CANCELLED"
    else:
        status = get_order_status(order)

    return {
        "order_id": order_id,
        "status": status,
        "total": order["total"],
        "items": order["items"]
    }


# ---------------- CANCEL ORDER ----------------

@app.post("/order/cancel/{order_id}")
def cancel_order(
    order_id: str,
    token: str = Depends(get_current_user)
):

    order = orders.get(order_id)

    if order is None or order["user_token"] != token:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    if order["cancelled"]:
        raise HTTPException(
            status_code=400,
            detail="Order is already cancelled"
        )

    status = get_order_status(order)

    if status not in ["PLACED", "ACCEPTED"]:
        raise HTTPException(
            status_code=400,
            detail="Order can no longer be cancelled"
        )

    order["cancelled"] = True

    return {
        "message": "Order cancelled successfully",
        "order_id": order_id,
        "status": "CANCELLED"
    }


# ---------------- ALL USER ORDERS ----------------

@app.get("/orders")
def get_user_orders(
    token: str = Depends(get_current_user)
):

    result = []

    for order in orders.values():
        if order["user_token"] == token:
            result.append({
                "order_id": order["order_id"],
                "status": (
                    "CANCELLED"
                    if order["cancelled"]
                    else get_order_status(order)
                ),
                "total": order["total"]
            })

    return {"orders": result}

# Connect MCP server
from mcp_server import mcp, MCPAuth

# Set MCP endpoint path to root of mounted route
mcp.settings.streamable_http_path = "/"

from mcp.server.transport_security import TransportSecuritySettings

# Create MCP application
mcp_app = mcp.streamable_http_app(
    transport_security=TransportSecuritySettings(
        allowed_hosts=[
            "twiggy-genie-1-y4al.onrender.com",
            "twiggy-genie-1-y4al.onrender.com:*",
        ]
    )
)
# Share MCP startup and shutdown lifecycle
app.router.lifespan_context = mcp_app.router.lifespan_context

# Mount authenticated MCP endpoint
app.mount("/mcp", MCPAuth(mcp_app))
