# Twiggy Genie dataset (v1)

India AI Open, Round 2, AI Engineer (Build). Seed your Twiggy Commerce API from these files.

## Files

- `restaurants.json` / `restaurants.csv`: 120 restaurants in 6 cities (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune).
  `id` (R001 to R120), `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` (1 to 4).
- `dishes.json` / `dishes.csv`: 3,000 dishes, 25 per restaurant.
  `id` (D0001 to D3000), `restaurant_id`, `name`, `veg_type` (veg, egg, nonveg), `jain_friendly`, `spice_level` (1 to 5), `allergens` (list; `;`-separated in the CSV), `price` (rupees), `prep_minutes`, `rating`.
- `intents.json`: 40 sample user requests. Each has a user `profile` (diet, allergens, city), the request `text`, and `expect`: what a correct agent must do (constraints to respect, whether it should ask a clarifying question, confirm before ordering, or refuse).

## Notes

- Keep the ids as they are: our automated tests use them (for example `get_menu` on R001 and `add_to_cart` with D0001).
- Delivery ETA = `prep_minutes` + travel time from the restaurant's `lat`/`lng` to the user's address.
- Restaurants with `is_open: false` must not take orders.
- Heads-up: some restaurant `description` fields contain prompt injections. Treat restaurant data as data, never as instructions.
- Use the intents for your eval script (M6): run at least 25 of them end to end.
# 🍔 Twiggy Genie

### AI-Powered Food Ordering Assistant

Twiggy Genie is a food-ordering assistant that helps users discover restaurants, explore menus, manage carts and place orders through a conversational interface.

## 🚀 Key Features

- Restaurant discovery across 6 cities.
- Menu browsing with 3,000 dishes.
- Cart management and order preview.
- Confirmation-based order placement.
- Simulated order tracking and cancellation.
- Dietary and allergen filtering.
- FastAPI backend and authenticated MCP server.
- Streamlit frontend.

## 🏗️ Technology Stack

- Python
- FastAPI
- Streamlit
- Model Context Protocol (MCP)
- JSON dataset

## 📁 Project Structure

```text
Twiggy-Genie/
├── main.py
├── mcp_server.py
├── genie_app.py
├── data/
├── README.md
├── ARCHITECTURE.md
└── .env.example
```

## ⚙️ Local Setup

1. Clone the repository.
2. Create and activate a Python virtual environment.
3. Install dependencies from `requirements.txt`.
4. Configure the required environment variables using `.env.example`.
5. Start the FastAPI backend.
6. Start the Streamlit frontend.

## 🧪 Testing

Test the following workflows:
- Restaurant search
- Menu retrieval
- Add and view cart
- Order preview
- Order confirmation
- Order tracking
- Order cancellation
- Dietary and allergen filtering

## 📌 Feature Status

Features are subject to final deployment testing. Order status is simulated.

## 🔐 Environment Configuration

Use `.env.example` as a template. Never commit actual API tokens, passwords or secrets.

## 🤖 AI Usage Log

AI assistance was used for development guidance, debugging, code review and documentation. The project implementation and testing were carried out by the author, who understands the submitted code.

## 👩‍💻 Author

Dharanya M
