# Live Indian F&O Premium/Discount Analytics Dashboard

A production-grade, high-performance, read-only financial analytics dashboard displaying live Futures Premium and Discount percentages for Indian F&O stocks.

This architecture is optimized for high-concurrency client updates, zero client-side direct broker API exposure, and negligible broker server load by enforcing a single-socket WebSocket pipeline.

---

## Key Features

1. **Broker Isolation**: Only the backend communicates with the broker API. Clients never have access to broker tokens or market subscriptions.
2. **Single Broker Socket**: A singleton `MarketDataManager` maintains exactly **one** WebSocket stream to the broker for all 200+ F&O underlyings (approx. 800 - 1000 contracts).
3. **In-Memory Cache & Throttled Broadcast**: Spot/Futures prices and calculated premiums are stored in memory. Updates are pushed over client WebSockets throttled to **exactly once per second** to protect client DOM performance.
4. **Diff-Based Updates**: The WebSocket server tracks client states and pushes **only** changed symbols and fields instead of sending the entire dataset every second.
5. **Table Row Virtualization**: The frontend implements **TanStack React Virtual** row windowing, rendering only rows currently visible in the viewport. This guarantees smooth, 60fps scrolling and instantaneous client-side sorting and filtering.
6. **Robust Broker Reconnections**: The broker client automatically reconnects using **exponential backoff** and automatically resubscribes to contracts upon connection recovery.

---

## Folder Structure

```
f&o premium and discount/
│
├── backend/
│   ├── app/
│   │   ├── config.py                 # Configuration and environment variables
│   │   ├── database.py               # SQLAlchemy async & sync PostgreSQL engines
│   │   ├── models.py                 # SQLAlchemy schemas (Companies, Lot Sizes)
│   │   ├── schemas.py                # Pydantic validation structures
│   │   ├── main.py                   # FastAPI entry, CORS, lifespan startup/shutdown
│   │   │
│   │   ├── routes/
│   │   │   ├── static.py             # REST endpoints (boostrap F&O metadata)
│   │   │   └── websocket.py          # WebSocket client stream endpoint
│   │   │
│   │   ├── services/
│   │   │   ├── broker/
│   │   │   │   ├── base.py           # BaseBrokerClient abstract class
│   │   │   │   ├── simulated.py      # Simulated broker with random walks and dropouts
│   │   │   │   └── factory.py        # Broker loader factory
│   │   │   └── lot_size_parser.py    # Local CSV/JSON lot size parser
│   │   │
│   │   └── managers/
│   │       ├── cache_manager.py      # Price calculations and caching
│   │       ├── market_data_manager.py# Broker stream & database manager
│   │       └── websocket_manager.py  # Client WS connection & diff generator
│   │
│   ├── data/
│   │   └── lot_sizes.csv             # Reference static F&O lot sizes file
│   │
│   ├── requirements.txt              # Backend dependencies
│   └── run.py                        # Uvicorn startup script
│
├── frontend/
│   ├── app/
│   │   ├── layout.tsx                # Page HTML and SEO wrappers
│   │   ├── page.tsx                  # Main client-side rendering page
│   │   ├── components/
│   │   │   ├── ConnectionStatus.tsx  # Dynamic WS connection indicator
│   │   │   ├── DashboardHeader.tsx   # Styling header with fuzzy search input
│   │   │   └── FoTable.tsx           # Virtualized sortable data table
│   │   └── hooks/
│   │       └── useWebSocket.ts       # Reconnecting client hook with diff-merger
│   │
│   ├── package.json
│   ├── tailwind.config.js
│   └── tsconfig.json
```

---

## Setup & Startup Guide

### Prerequisites
- Python 3.10+
- Node.js 18+
- PostgreSQL database (Local, RDS, or Neon Serverless)

---

### Step 1: Database Setup
Create a PostgreSQL database named `fo_analytics`.

Ensure you have your PostgreSQL connection strings. For example:
- **Async Driver**: `postgresql+asyncpg://<user>:<password>@<host>:<port>/fo_analytics` (used by FastAPI code)
- **Sync Driver**: `postgresql://<user>:<password>@<host>:<port>/fo_analytics` (used by initialization script)

If you are using a cloud database (like Neon), create a `.env` file in `backend/` and specify:
```env
DATABASE_URL=postgresql+asyncpg://alex:my_password@ep-cool-snowflake-12345.us-east-2.aws.neon.tech/fo_analytics?sslmode=require
SYNC_DATABASE_URL=postgresql://alex:my_password@ep-cool-snowflake-12345.us-east-2.aws.neon.tech/fo_analytics?sslmode=require
```

*Note: If no `.env` is provided, the backend falls back to local PostgreSQL (`localhost:5432`).*

---

### Step 2: Run the Backend Server
On Windows Powershell, navigate to the `backend` folder:
```powershell
cd backend
```

Activate the virtual environment:
```powershell
.\venv\Scripts\Activate.ps1
```

Start the FastAPI server:
```powershell
python run.py
```
*On first startup, the server automatically creates the tables in PostgreSQL and seeds them using the metadata in `backend/data/lot_sizes.csv`.*

---

### Step 3: Run the Frontend Next.js Client
In a new terminal window, navigate to the `frontend` folder:
```powershell
cd frontend
```

Start the Next.js development server:
```powershell
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

---

## Custom Broker Integration

To plug in a real Indian broker (e.g., Zerodha Kite, Fyers, Dhan, Angel One):

1. **Subclass `BaseBrokerClient`**:
   Create a new file in `backend/app/services/broker/fyers.py` (or `kite.py`) and subclass `BaseBrokerClient` located in `backend/app/services/broker/base.py`.
   
   ```python
   from app.services.broker.base import BaseBrokerClient
   
   class FyersBrokerClient(BaseBrokerClient):
       async def connect(self):
           # Auth & open websocket connection
           # Implement reconnect loops
           pass
       async def subscribe(self, symbols):
           # Subscribe fyers web socket to contracts
           pass
       # ... implement other methods
   ```

2. **Update the Factory**:
   Open `backend/app/services/broker/factory.py`, import your new subclass, and add it to the matching block.
   
3. **Configure the Environment**:
   Change `BROKER_CLIENT_TYPE` inside `.env` to load your new broker.


