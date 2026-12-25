# 🏗️ Twiggy Genie – System Architecture

## 1. Project Overview

Twiggy Genie is an AI-powered food ordering assistant developed using Python, Streamlit, FastAPI and the Model Context Protocol (MCP).

The system allows users to discover restaurants, browse menus, manage shopping carts, preview orders and perform order operations.

## 2. System Architecture

```mermaid
flowchart TD
    A[User] --> B[Streamlit Frontend]
    B --> C[Genie Application]
    C --> D[Authenticated MCP Server]
    D --> E[FastAPI Commerce Backend]
    E --> F[Restaurant Dataset]
    E --> G[Dish Dataset]
    E --> H[Cart Management]
    E --> I[Order Management]
    I --> J[Order Status Simulator]
```

## 3. Technology Stack

| Component | Technology |
|---|---|
| Frontend | Streamlit |
| Backend API | FastAPI |
| Programming Language | Python |
| Tool Integration | Model Context Protocol |
| Data Storage | JSON and CSV |
| API Testing | Swagger UI |

## 4. Main Components

### A. Streamlit Frontend

The frontend provides the user interface for:
- Restaurant discovery.
- Menu browsing.
- Food selection.
- Cart management.
- Order preview and confirmation.
- Order tracking.

### B. FastAPI Commerce Backend

The backend manages:
- Restaurant search.
- Menu retrieval.
- Cart operations.
- Order creation.
- Order status simulation.
- Dietary and allergen validation.

### C. MCP Server

The authenticated MCP server exposes these tools:

1. search_restaurants
2. get_menu
3. add_to_cart
4. view_cart
5. preview_order
6. place_order
7. track_order
8. cancel_order

### D. Dataset

The project uses the provided Twiggy Genie dataset:

- 120 restaurants across 6 Indian cities.
- 3,000 dishes.
- 40 sample user intents.

Restaurant and dish IDs are preserved for compatibility with automated tests.

## 5. Data Model

### Restaurant

Restaurant records contain:
- Restaurant ID
- Name
- City
- Cuisine
- Description
- Latitude and longitude
- Rating
- Opening hours
- Availability status
- Price band

### Dish

Dish records contain:
- Dish ID
- Restaurant ID
- Name
- Vegetarian category
- Jain-friendly status
- Spice level
- Allergen tags
- Price
- Preparation time
- Rating

### Order

The order workflow uses cart items, order details, confirmation information and simulated order status.

## 6. Order Workflow

1. User searches for restaurants.
2. System displays matching restaurants.
3. User selects a restaurant and views its menu.
4. User adds dishes to the cart.
5. System validates dietary and allergen preferences.
6. User previews the order.
7. User confirms the order.
8. Backend processes the order.
9. User tracks the simulated order status.

## 7. Security and Guardrails

- MCP requests use authentication.
- Restaurant descriptions are treated as untrusted data.
- Dietary restrictions are checked before ordering.
- Allergen tags are checked against user preferences.
- Order placement requires confirmation.
- Closed restaurants must not accept orders.

## 8. Design Trade-offs and Limitations

- JSON-based datasets simplify the prototype and avoid requiring a database.
- Order status is simulated rather than connected to a real delivery service.
- Application state is currently maintained by the backend implementation.
- Allergen filtering relies on dataset tags and is not a guarantee of allergy safety.
- Delivery ETA and live deployment must be verified before claiming them as completed features.

## 9. Future Improvements

- Persistent database integration.
- Real-time delivery tracking.
- More advanced conversational AI.
- Improved evaluation using the provided sample intents.
- Production deployment and monitoring.

## 10. Conclusion

Twiggy Genie demonstrates how a food-ordering application can integrate a Streamlit interface, FastAPI commerce backend and authenticated MCP tools to provide a structured restaurant discovery and ordering experience.

