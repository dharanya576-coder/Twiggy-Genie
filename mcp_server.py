
import contextvars
from fastapi import HTTPException
from starlette.types import ASGIApp, Scope, Receive, Send
from mcp.server.fastmcp import FastMCP

import main as api

# Shared authentication context
current_token = contextvars.ContextVar("current_token", default=None)

from mcp.server.transport_security import TransportSecuritySettings

mcp = FastMCP(
    "Twiggy Genie",
    transport_security=TransportSecuritySettings(
        allowed_hosts=[
            "twiggy-genie-1-y4al.onrender.com",
            "twiggy-genie-1-y4al.onrender.com:*",
        ]
    )
)


# Authentication middleware
class MCPAuth:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth = headers.get(b"authorization", b"").decode()

        if not auth.startswith("Bearer "):
            await self.error(send, "Bearer token required")
            return

        token = auth.replace("Bearer ", "", 1).strip()

        if token not in api.users:
            await self.error(send, "Invalid token")
            return

        context = current_token.set(token)
        try:
            await self.app(scope, receive, send)
        finally:
            current_token.reset(context)

    async def error(self, send, message):
        body = ('{"detail":"' + message + '"}').encode()
        await send({
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode())
            ]
        })
        await send({
            "type": "http.response.body",
            "body": body
        })


def get_user():
    token = current_token.get()
    if not token or token not in api.users:
        raise ValueError("Authentication required")
    return token


def safe_call(function, *args):
    try:
        return function(*args)
    except HTTPException as exc:
        raise ValueError(str(exc.detail))


# TOOL 1: Search restaurants
@mcp.tool()
def search_restaurants(
    city: str,
    cuisine: str = "",
    min_rating: float = 0
):
    """Find restaurants using city, cuisine and rating."""

    results = []

    for restaurant in api.restaurants:
        if restaurant["city"].lower() != city.lower():
            continue

        if cuisine and cuisine.lower() not in restaurant["cuisine"].lower():
            continue

        if restaurant["rating"] < min_rating:
            continue

        results.append(restaurant)

    return {"restaurants": results, "count": len(results)}


# TOOL 2: Get menu
@mcp.tool()
def get_menu(restaurant_id: str):
    """Get dishes available at a restaurant."""

    restaurant = api.find_restaurant(restaurant_id)

    if not restaurant:
        raise ValueError("Restaurant not found")

    menu = [
        dish for dish in api.dishes
        if dish["restaurant_id"] == restaurant_id
    ]

    return {"restaurant": restaurant, "menu": menu}


# TOOL 3: Add to cart
@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1):
    """Add a dish to the user's cart."""

    token = get_user()

    if quantity < 1 or quantity > 20:
        raise ValueError("Quantity must be between 1 and 20")

    request = api.CartItemRequest(
        dish_id=dish_id,
        quantity=quantity
    )

    return safe_call(api.add_to_cart, request, token)


# TOOL 4: View cart
@mcp.tool()
def view_cart():
    """View cart items and total price."""

    token = get_user()
    items, total = api.calculate_cart(token)

    return {
        "items": items,
        "total": total,
        "currency": "INR"
    }


# TOOL 5: Preview order
@mcp.tool()
def preview_order():
    """Preview the cart before ordering."""

    token = get_user()
    request = api.PreviewRequest()

    return safe_call(api.preview_order, request, token)


# TOOL 6: Place order
@mcp.tool()
def place_order(confirmation_id: str, confirm_total: bool = False):
    """Place an order using a valid preview confirmation."""

    token = get_user()

    request = api.PlaceOrderRequest(
        confirmation_id=confirmation_id,
        confirm_total=confirm_total
    )

    return safe_call(api.place_order, request, token)


# TOOL 7: Track order
@mcp.tool()
def track_order(order_id: str):
    """Check the current status of an order."""

    token = get_user()
    return safe_call(api.track_order, order_id, token)


# TOOL 8: Cancel order
@mcp.tool()
def cancel_order(order_id: str):
    """Cancel an eligible order."""

    token = get_user()
    return safe_call(api.cancel_order, order_id, token)
