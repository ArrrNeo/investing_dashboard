# Portfolio Tracker Application - Requirements Document

**Version:** 1.0  
**Date:** 2026-05-18  
**Current Implementation:** Robinhood Portfolio Tracker (Flask + React)  
**Target for Refactor:** Multi-Broker Support (Robinhood, Charles Schwab, Fidelity, TD Ameritrade, Interactive Brokers, etc. via SnapTrade API)

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [Core Functional Requirements](#core-functional-requirements)
3. [Data Models & Entities](#data-models--entities)
4. [System Architecture](#system-architecture)
5. [API Endpoints](#api-endpoints)
6. [Frontend Components & Features](#frontend-components--features)
7. [Data Integration & Sources](#data-integration--sources)
8. [Caching & Performance Strategy](#caching--performance-strategy)
9. [Configuration & Settings](#configuration--settings)
10. [Non-Functional Requirements](#non-functional-requirements)
11. [Future Enhancements](#future-enhancements)

---

## Project Overview

### Vision
An advanced portfolio management application that extends beyond standard broker platforms to provide comprehensive portfolio analytics, position tracking, grouping, and historical metrics across multiple brokers and asset types.

### Scope
- **Multi-Account Support:** Manage multiple accounts within a single broker and across multiple brokers
- **Portfolio Dashboard:** Real-time position tracking with calculated metrics
- **Advanced Analytics:** Historical charts, RSI analysis, price/sales metrics, earnings tracking
- **Portfolio Organization:** Custom groups/categories with color coding
- **Order History:** Track all past orders and calculate earned premium from options trading
- **User Annotations:** Add notes and comments to positions for investment tracking

### Key Principles
- **Minimizing API Calls:** Multi-layer caching to respect broker rate limits or API aggregator cost optimization
- **Market-Hours Aware:** Different refresh rates during market hours vs. after-hours
- **Data Enrichment:** Combine broker data with public market data
- **User Privacy:** Store credentials securely, never expose in responses
- **Extensibility:** Design for multiple broker integrations (direct integrations + SnapTrade API for broker aggregation)

---

## Core Functional Requirements

### 1. Authentication & Account Management

#### 1.1 Broker Authentication
- **Support multiple authentication methods:**
  - Username/password with 2FA for brokers that require it
  - OAuth2 flow for modern brokers
  - API key authentication for aggregation services (e.g., SnapTrade connecting to multiple brokers)
- **Session Management:**
  - Maintain persistent session across requests
  - Auto-refresh tokens where applicable
  - Handle 2FA code entry/verification
- **Multi-Broker Support:**
  - Map broker account identifiers to user-friendly names
  - Store credentials securely (encrypted)
  - Support multiple accounts per broker
  - Support multiple brokers in single application instance

#### 1.2 Account Types & Structures
- Support different account types:
  - Individual/Cash accounts
  - Margin accounts
  - Retirement accounts (IRA, Roth IRA, etc.)
  - Cryptocurrency accounts (where supported by broker)
  - Joint accounts
- Map between broker-specific account identifiers and user display names

### 2. Portfolio Management

#### 2.1 Position Tracking
**For each position, track:**
- Ticker symbol
- Position type (stock, option, crypto)
- Quantity held
- Average cost basis
- Current market value
- Realized (might be tricky, limited history parsing) / Unrealized P&L
- Percentage return
- Account association
- Entry date (when position was opened)
- Avg buy price, Avg sell price for recent orders for this ticker.

**For stock positions, additional fields:**
- 52-week high/low
- Current position within 52-week range (as percentage)
- Price changes over multiple periods (1W, 1M, 3M, 1Y)
- P/E ratio (current and 12-month range)
- Price-to-Sales (P/S) ratio (current and 12-month range)
- RSI (Relative Strength Index)
- Sector and Industry classification
- Yearly revenue growth

**For option positions, additional fields:**
- Option type (call/call, put/put, etc.)
- Strike price
- Expiration date
- Option chain status (open/closed)
- Days to expiration

**For cryptocurrency positions:**
- Current price in USD and other fiat currencies
- Market cap data
- Volume data

#### 2.2 Portfolio Aggregation
- **Single Account View:** Display all positions in a selected account
- **Total View:** Aggregate and display positions across all user accounts
  - Consolidate duplicate positions (same ticker held in multiple accounts)
  - Calculate account-weighted metrics
  - Show account breakdown per position
- **Weighted Metrics Calculation:**
  - Portfolio-weighted P/E ratio
  - Portfolio-weighted dividend yield
  - Overall portfolio return percentage
  - Total portfolio value breakdown by sector

#### 2.3 Position Grouping & Organization
- **Create custom groups:** Users can create named groups with color assignments
- **Assign positions to groups:** Drag-and-drop or dropdown assignment
- **Group metrics:** Calculate aggregated metrics for each group
  - Total value of group
  - Weighted P/E, P/S, RSI
  - Total P&L, percentage return
- **Group operations:**
  - Create, edit, delete groups
  - Rename groups
  - Change group colors
  - Bulk assignment/unassignment
- **Group persistence:** Save group assignments across sessions

### 3. Annotations & User Data

#### 3.1 Notes System
- **Global notes:** Notes can be added at position level (apply across all accounts)
- **Auto-saved:** Notes are persisted immediately when changed
- **Rich text support:** Basic markdown or plain text formatting
- **Searchable:** Ability to filter positions by note content

#### 3.2 Comments/Thesis
- **Position-level comments:** User can add investment rationale or tracking notes
- **Separate from notes:** Allow both notes and comments
- **Editable inline:** Edit directly in table without modal

### 4. Order History & Trade Tracking

#### 4.1 Order Display
- Show all historical orders for each account
- Support multiple order types:
  - Stock buys and sells
  - Option opens and closes (STO/STC/BTO/BTC)
  - Dividend reinvestments
  - Crypto transactions
- Display order details:
  - Ticker/Instrument
  - Side (buy/sell)
  - Quantity
  - Price per unit
  - Total value
  - Execution date/time
  - Order status (filled, cancelled, pending, etc.)
  - Commission/fees

#### 4.2 Earned Premium Calculation (Options-Specific)
- **Identify premium strategies:**
  - Covered call closes: STO (Sell to Open) followed by BTC (Buy to Close)
  - Cash-secured put closes: STO PUT followed by BTC PUT
  - Other theta strategies
- **Calculate earned premium:**
  - Track STO price vs. BTC price
  - Account for transaction costs
  - Handle partial closes and assignments
  - Accumulate per ticker
- **Display earned premium by position** in portfolio table

#### 4.3 Historical Trade Analysis
- Export order history
- Analyze trade outcomes by ticker
- Track average holding periods
- Calculate win/loss statistics by strategy

### 5. Historical Data & Charts

#### 5.1 Metric History Tracking
- Store historical snapshots of key metrics:
  - Price (intraday, daily, weekly)
  - RSI
  - P/E ratio
  - P/S ratio
  - Position market value
- Configurable snapshot frequency (default: daily at market close)
- Retention policy (store last 1+ year of data)

#### 5.2 Chart Visualization
- **Chart types to support:**
  - Price chart (candlestick or line)
  - RSI chart
  - P/E ratio trend
  - P/S ratio trend
  - Revenue growth chart
  - P&L trend chart
- **Chart features:**
  - Interactive zoom and pan
  - Multiple timeframe views (1W, 1M, 3M, 1Y, All)
  - Overlay multiple metrics
  - Date range selection
  - Export chart as image

#### 5.3 Historical Data Collection
- **Manual fetch:** "Fetch All Historical Data" button to backfill missing data
- **Auto-collection:** System automatically collects daily metrics during market hours
- **Data sources:** 
  - Ticker prices from broker
  - Fundamentals from public data (Yahoo Finance, etc.)

### 6. Performance Monitoring

#### 6.1 Time Period Performance
- Calculate price changes for fixed periods:
  - 1-week change (%)
  - 1-month change (%)
  - 3-month change (%)
  - 1-year change (%)
  - All-time change (%)
  - Intraday change (%)
- Calculate relative to 52-week range:
  - Distance from 52-week low
  - Distance from 52-week high
  - Position as percentage of range

#### 6.2 Metrics & Indicators
- **Price/Earnings:** Current and historical P/E ratios with 12-month range
- **Price/Sales:** Current and historical P/S ratios with 12-month range
- **RSI (Relative Strength Index):** 14-day RSI with threshold zones
  - User-configurable thresholds (default: 35 oversold, 65 neutral, 75 overbought)
  - Color-code positions based on RSI zones
- **Revenue Growth:** Year-over-year revenue changes
- **Dividend Tracking:** Current dividend yield, ex-dividend dates

### 7. Real-Time & Scheduled Operations

#### 7.1 Auto-Refresh Mechanisms
- **Portfolio refresh:** Periodic refresh of position data
  - Market hours: 5-minute refresh interval
  - After-hours: 60-minute refresh interval (configurable)
- **Ticker data refresh:** Separate cadence for price and fundamentals
  - Price data: configurable (default 5 minutes during market hours)
  - Fundamentals: configurable (default 1 hour)
- **Manual refresh:** Force refresh button to bypass cache
- **Batch operations:** "Fetch All Historical Data" button to refresh all metrics

#### 7.2 Scheduled Tasks
- Daily market close: Snapshot all portfolio metrics for historical tracking
- Weekly: Full cache invalidation/refresh
- Configurable cleanup: Archive old historical data if needed

### 8. User Preferences & Customization

#### 8.1 Column Visibility & Ordering
- Each user can customize visible columns in portfolio table
- Drag-and-drop reordering of columns
- Persistence of preferences across sessions
- Pre-configured column sets (Minimal, Standard, Detailed)
- Default column order provided by system

#### 8.2 Theme & Display Settings
- Dark/light theme toggle
- Font size adjustments
- Table row height
- Decimal precision for displayed values

#### 8.3 Alert Thresholds
- RSI threshold configuration (oversold/overbought zones)
- Price change thresholds
- Notification preferences (email, in-app, etc.) - future feature

---

## Data Models & Entities

### Position Entity
```
{
  "id": "unique_identifier",
  "broker": "robinhood|snaptrade|fidelity",
  "account_id": "account_identifier",
  "account_name": "user_friendly_name",
  "ticker": "AAPL",
  "instrument_type": "stock|option|crypto",
  "quantity": 100.0,
  "average_cost": 150.25,
  "current_price": 175.50,
  "market_value": 17550.00,
  "unrealized_pnl": 2525.00,
  "return_pct": 16.8,
  "side": "long|short",
  
  // Option-specific
  "option_type": "call|put",
  "strike": 170.0,
  "expiry": "2026-06-15",
  "days_to_expiry": 28,
  
  // Stock-specific
  "pe_ratio": 28.5,
  "ps_ratio": 8.2,
  "high_52w": 199.62,
  "low_52w": 124.50,
  "position_52w_pct": 63.4,
  "rsi": 72.3,
  "sector": "Technology",
  "industry": "Consumer Electronics",
  
  // Calculated metrics
  "price_1w_change": 2.3,
  "price_1m_change": 5.1,
  "price_3m_change": 12.4,
  "price_1y_change": 28.7,
  "intraday_change": 1.2,
  "revenue_yoy_growth": 3.4,
  
  // User data
  "notes": "Core holding, long-term",
  "comment": "Watch for earnings",
  "group_id": "tech_holdings",
  "group_name": "Tech Holdings",
  
  // Metadata
  "entry_date": "2025-01-15",
  "last_updated": "2026-05-18T14:30:00Z",
  "earned_premium": 450.00
}
```

### Account Entity
```
{
  "id": "unique_identifier",
  "broker": "robinhood|snaptrade|fidelity",
  "broker_account_id": "account_number_from_broker",
  "display_name": "INDIVIDUAL",
  "account_type": "individual|ira|margin|crypto",
  "total_value": 250000.00,
  "buying_power": 50000.00,
  "cash": 15000.00,
  "cryptocurrency_value": 0.00,
  "settled_funds": 14500.00,
  "unresolved_deposits": 500.00,
  
  // Calculated fields
  "portfolio_value": 235000.00,
  "total_pnl": 25000.00,
  "total_pnl_pct": 11.9,
  "weighted_pe_ratio": 24.3,
  "weighted_ps_ratio": 7.1,
  
  // Metadata
  "created": "2025-01-01T00:00:00Z",
  "last_synced": "2026-05-18T14:30:00Z",
  "is_active": true
}
```

### Group Entity
```
{
  "id": "unique_identifier",
  "account_id": "account_identifier",
  "name": "Tech Holdings",
  "color": "#3b82f6",
  "description": "Large cap technology stocks",
  
  // Calculated metrics
  "positions_count": 15,
  "total_value": 125000.00,
  "total_pnl": 12500.00,
  "total_pnl_pct": 11.1,
  "weighted_pe_ratio": 28.5,
  "weighted_ps_ratio": 8.2,
  
  // Metadata
  "created": "2025-06-15T00:00:00Z",
  "modified": "2026-05-18T00:00:00Z"
}
```

### Order Entity
```
{
  "id": "unique_identifier",
  "broker": "robinhood|snaptrade|fidelity",
  "account_id": "account_identifier",
  "ticker": "AAPL",
  "instrument_type": "stock|option",
  "side": "buy|sell",
  "quantity": 100.0,
  "price": 150.25,
  "total_value": 15025.00,
  "fees": 2.50,
  "executed_date": "2025-06-15T14:30:00Z",
  "order_status": "filled|cancelled|pending",
  
  // Option-specific
  "option_type": "call|put",
  "strike": 170.0,
  "expiry": "2026-06-15",
  "order_code": "STO|STC|BTO|BTC",
  
  // Metadata
  "created": "2025-06-15T00:00:00Z",
  "broker_order_id": "broker_specific_id"
}
```

### Historical Metric Snapshot
```
{
  "id": "unique_identifier",
  "broker": "robinhood|snaptrade|fidelity",
  "account_id": "account_identifier",
  "ticker": "AAPL",
  "snapshot_date": "2026-05-18",
  "snapshot_time": "2026-05-18T16:00:00Z",
  
  // Price data
  "open_price": 175.00,
  "close_price": 175.50,
  "high_price": 176.25,
  "low_price": 174.75,
  "volume": 52000000,
  
  // Metrics
  "pe_ratio": 28.5,
  "ps_ratio": 8.2,
  "rsi": 72.3,
  "high_52w": 199.62,
  "low_52w": 124.50,
  
  // Fundamentals
  "revenue_yoy_growth": 3.4,
  "dividend_yield": 0.45,
  
  // Position-specific
  "position_market_value": 17550.00,
  "position_quantity": 100.0,
  
  // Metadata
  "data_source": "broker|yfinance|polygon",
  "created": "2026-05-18T16:00:00Z"
}
```

### User Note Entity
```
{
  "id": "unique_identifier",
  "ticker": "AAPL",
  "note": "Core long-term holding",
  "comment": "Watch for earnings",
  "account_id": "account_identifier|global",
  "created": "2025-06-15T00:00:00Z",
  "modified": "2026-05-18T00:00:00Z"
}
```

---

## System Architecture

### High-Level Architecture

```
┌────────────────────────────────────────────────────────────────┐
│                         Frontend (React)                       │
│  ┌────────────────────────────────────────────────────────────┐│
│  │ • Portfolio Dashboard (Positions Table)                    ││
│  │ • All Accounts View (Aggregated)                           ││
│  │ • Orders Page                                              ││
│  │ • Charts & Historical Data                                 ││
│  │ • Group Manager                                            ││
│  │ • Settings & Column Configuration                          ││
│  └────────────────────────────────────────────────────────────┘│
│                            ↕ HTTP/REST                         │
├────────────────────────────────────────────────────────────────┤
│                     Backend API (Flask/Python)                 │
│  ┌──────────────────────┐  ┌─────────────────────────────────┐ │
│  │  API Layer           │  │  Business Logic                 │ │
│  │ • Routes             │  │  • Position enrichment          │ │
│  │ • Auth endpoints     │  │  • Premium calculation          │ │
│  │ • Portfolio endpoint │  │  • Aggregation                  │ │
│  │ • Orders endpoint    │  │  • Metrics calculation          │ │
│  │ • Notes endpoint     │  │  • Historical snapshots         │ │
│  │ • Groups endpoint    │  │                                 │ │
│  └──────────────────────┘  └─────────────────────────────────┘ │
│                            ↕                                   │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │            Multi-Layer Caching System                     │ │
│  │  ┌────────────────┐  ┌──────────────┐  ┌──────────────┐   │ │
│  │  │ API Response   │  │  Ticker Data │  │ In-Memory    │   │ │
│  │  │ Cache          │  │  Cache       │  │ Ticker Cache │   │ │
│  │  │ (Robinhood)    │  │ (yfinance)   │  │ (objects)    │   │ │
│  │  └────────────────┘  └──────────────┘  └──────────────┘   │ │
│  │                                                           │ │
│  │    Market-Hours Aware (5m / 60m refresh)                  │ │
│  └───────────────────────────────────────────────────────────┘ │
│                            ↕                                   │
├────────────────────────────────────────────────────────────────┤
│                    External Data Sources                       │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Broker APIs (Direct: Robinhood, Fidelity, etc.)        │   │
│  │  Aggregation: SnapTrade (connects to 20+ brokers)       │   │
│  │  • Account data, positions, orders                      │   │
│  │  • Real-time prices                                     │   │
│  │  • Crypto holdings (where supported)                    │   │
│  └─────────────────────────────────────────────────────────┘   │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Public Market Data (Yahoo Finance, Polygon, etc.)      │   │
│  │  • Stock fundamentals (P/E, P/S, etc.)                  │   │
│  │  • Historical prices                                    │   │
│  │  • Company info (sector, industry)                      │   │
│  │  • Technical indicators                                 │   │
│  └─────────────────────────────────────────────────────────┘   │
├────────────────────────────────────────────────────────────────┤
│                    Persistent Storage                          │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  • Cache files (JSON, hierarchical structure)           │   │
│  │  • Historical metric snapshots                          │   │
│  │  • User notes & groups (per account)                    │   │
│  │  • Configuration files                                  │   │
│  └─────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────┘
```

### Backend Component Structure

#### 1. Authentication Module
- Credential storage & encryption
- Session management
- Broker-specific auth flows
- 2FA handling
- Token refresh

#### 2. Broker Integration Layer
- Abstract broker interface
- Robinhood connector (robin_stocks library)
- SnapTrade connector (API aggregation for Charles Schwab, TD Ameritrade, Interactive Brokers, Questrade, Wealthsimple, etc.)
- Future: Fidelity, Webull, etc.
- Rate limiting & throttling

#### 3. Data Enrichment Pipeline
- Position fetching from broker
- Ticker data enrichment (yfinance)
- Fundamental data fetching
- P/E, P/S ratio calculations
- RSI calculations
- Sector/industry assignment
- Historical data fetching

#### 4. Caching Layer
- API response cache decorator
- Ticker-specific data cache
- Market-hours-aware refresh logic
- Cache invalidation strategies
- File-based persistence

#### 5. Analytics Engine
- Earned premium calculation
- Portfolio aggregation
- Group metrics calculation
- Time-period performance calculation
- Weighted metric calculations

#### 6. Data Storage
- JSON-based file storage (can be migrated to database)
- Directory structure: `cache/api_responses/`, `cache/ticker_data/<ticker>/`, `cache/groups/`, `cache/global_notes.json`
- Historical snapshots storage
- User settings storage

### Frontend Component Structure

#### 1. App.js
- Main portfolio view
- Account selection
- Tab navigation (Positions, Groups, All)
- Position table with sorting/filtering
- Drag-and-drop column reordering
- Inline editing for notes/comments
- Status pill (loading/error/timestamp)

#### 2. AllAccounts.js
- Consolidated view across all accounts
- Merged position display (aggregates same ticker)
- Account breakdown per position
- "Fetch All Historical Data" button
- Weighted metrics display

#### 3. Orders.js
- Historical orders table
- Filtering by ticker, account, date range
- Order details display
- Premium calculation details

#### 4. GroupManager.js
- Group creation/editing modals
- Group assignment dropdown
- Group row display with metrics
- Color selection

#### 5. Charts.js
- Interactive price charts
- Technical indicator charts (RSI)
- Fundamental charts (P/E, P/S trends)
- Revenue growth charts
- Date range selection
- Export functionality

#### 6. Configuration
- `config.json`: API endpoints, cache settings, CORS
- `table-columns.json`: Column definitions, visibility, formatting
- `market-config.json`: Market hours windows

#### 7. LocalStorage Persistence
- `portfolio-columns`: Selected visible columns
- `portfolio-column-order`: User's column ordering
- `selectedAccount`: Currently selected account
- `currentPage`: Current view/tab
- `portfolio-data-<account>`: Cached portfolio data per account
- `rsi-thresholds`: User-configured RSI zones

---

## API Endpoints

### Authentication Endpoints

#### POST /api/auth/login
**Request:**
```json
{
  "broker": "robinhood|snaptrade|fidelity",
  "username": "user@example.com",
  "password": "password",
  "mfa_code": "optional_2fa_code",
  "api_key": "optional_api_key_for_snaptrade"
}
```

**Response:**
```json
{
  "status": "success|error",
  "message": "Logged in successfully",
  "requires_mfa": false
}
```

#### GET /api/auth/status
**Response:**
```json
{
  "authenticated": true,
  "broker": "robinhood",
  "user_email": "user@example.com",
  "accounts": [
    { "id": "account_1", "display_name": "INDIVIDUAL", "type": "individual" },
    { "id": "account_2", "display_name": "IRA", "type": "ira" }
  ]
}
```

### Account Endpoints

#### GET /api/accounts
**Response:**
```json
{
  "accounts": [
    {
      "id": "account_1",
      "display_name": "INDIVIDUAL",
      "broker": "robinhood",
      "type": "individual",
      "total_value": 250000.00,
      "cash": 15000.00,
      "buying_power": 50000.00,
      "portfolio_value": 235000.00
    }
  ]
}
```

### Portfolio Endpoints

#### GET /api/portfolio/<account_name>?force=true
**Query Parameters:**
- `force=true`: Bypass cache and fetch fresh data

**Response:**
```json
{
  "account": {
    "id": "account_1",
    "display_name": "INDIVIDUAL",
    "total_value": 250000.00,
    "portfolio_value": 235000.00,
    "cash": 15000.00,
    "total_pnl": 25000.00,
    "total_pnl_pct": 11.9
  },
  "positions": [
    {
      "id": "pos_1",
      "ticker": "AAPL",
      "quantity": 100.0,
      "market_value": 17550.00,
      "unrealized_pnl": 2525.00,
      "return_pct": 16.8,
      "latest_price": 175.50,
      "avg_cost": 150.25,
      "pe_ratio": 28.5,
      "ps_ratio": 8.2,
      "rsi": 72.3,
      "high_52_weeks": 199.62,
      "low_52_weeks": 124.50,
      "position_52_week": 63.4,
      "notes": "Core holding",
      "group": "tech_holdings"
    }
  ],
  "timestamp": "2026-05-18T14:30:00Z"
}
```

#### GET /api/portfolio/ALL
**Response:** Similar to single account but aggregates all accounts
```json
{
  "total_accounts": 2,
  "total_portfolio_value": 500000.00,
  "total_cash": 30000.00,
  "total_pnl": 50000.00,
  "positions": [
    {
      "ticker": "AAPL",
      "total_quantity": 200.0,
      "total_market_value": 35100.00,
      "holdings_by_account": [
        { "account": "INDIVIDUAL", "quantity": 100.0, "market_value": 17550.00 },
        { "account": "IRA", "quantity": 100.0, "market_value": 17550.00 }
      ]
    }
  ],
  "timestamp": "2026-05-18T14:30:00Z"
}
```

### Orders Endpoints

#### GET /api/orders/<account_name>
**Query Parameters:**
- `start_date`: Filter orders after this date (ISO 8601)
- `end_date`: Filter orders before this date
- `ticker`: Filter by specific ticker
- `type`: Filter by order type (stock|option)

**Response:**
```json
{
  "orders": [
    {
      "id": "order_1",
      "ticker": "AAPL",
      "side": "buy",
      "quantity": 100.0,
      "price": 150.25,
      "total_value": 15025.00,
      "executed_date": "2025-06-15T14:30:00Z",
      "type": "stock"
    },
    {
      "id": "order_2",
      "ticker": "SPY",
      "side": "sell",
      "quantity": 1,
      "price": 420.50,
      "strike": 420.0,
      "expiry": "2025-06-20",
      "type": "option",
      "order_code": "STO",
      "executed_date": "2025-06-10T09:30:00Z"
    }
  ],
  "total_orders": 2
}
```

### Notes Endpoints

#### GET /api/notes
**Response:**
```json
{
  "notes": [
    {
      "ticker": "AAPL",
      "note": "Core long-term holding",
      "comment": "Watch for earnings",
      "account": "global"
    }
  ]
}
```

#### POST /api/notes
**Request:**
```json
{
  "ticker": "AAPL",
  "note": "Core long-term holding",
  "comment": "Watch for earnings"
}
```

#### GET /api/notes/<account_name>
**Response:** Account-specific notes

#### POST /api/notes/<account_name>
**Request:** Same as global notes

### Group Endpoints

#### GET /api/groups/<account_name>
**Response:**
```json
{
  "groups": [
    {
      "id": "group_1",
      "name": "Tech Holdings",
      "color": "#3b82f6",
      "positions_count": 5,
      "total_value": 125000.00,
      "total_pnl": 12500.00,
      "total_pnl_pct": 11.1
    }
  ]
}
```

#### POST /api/groups/<account_name>
**Request:**
```json
{
  "name": "Tech Holdings",
  "color": "#3b82f6",
  "description": "Large cap technology stocks"
}
```

#### PUT /api/groups/<account_name>/<group_id>
**Request:**
```json
{
  "name": "Tech & Growth",
  "color": "#ef4444"
}
```

#### DELETE /api/groups/<account_name>/<group_id>
**Response:** Success confirmation

#### POST /api/groups/<account_name>/assign
**Request:**
```json
{
  "position_id": "pos_1",
  "group_id": "group_1"
}
```

#### GET /api/groups/<account_name>/metrics
**Response:** Aggregated metrics for all groups

### Historical Data Endpoints

#### POST /api/fetch-all-historical/<account_name>
**Description:** Fetch and store historical metric snapshots for all positions

**Response:**
```json
{
  "status": "success",
  "positions_updated": 150,
  "data_points": 450,
  "timestamp": "2026-05-18T14:30:00Z"
}
```

#### GET /api/historical/<ticker>?days=365
**Query Parameters:**
- `days`: Number of days of historical data (default: 365)

**Response:**
```json
{
  "ticker": "AAPL",
  "snapshots": [
    {
      "date": "2025-05-18",
      "close_price": 175.50,
      "pe_ratio": 28.5,
      "rsi": 72.3,
      "ps_ratio": 8.2
    }
  ]
}
```

#### GET /api/metrics/<ticker>
**Response:** Current metrics for a ticker
```json
{
  "ticker": "AAPL",
  "price": 175.50,
  "pe_ratio": 28.5,
  "ps_ratio": 8.2,
  "rsi": 72.3,
  "high_52w": 199.62,
  "low_52w": 124.50
}
```

### Utility Endpoints

#### POST /api/cleanup-cache
**Description:** Clear all cache files (for debugging)

**Response:**
```json
{
  "status": "success",
  "cache_cleared": true
}
```

#### POST /api/cache/invalidate/<account_name>
**Description:** Invalidate cache for specific account

**Response:**
```json
{
  "status": "success",
  "account": "INDIVIDUAL",
  "cache_invalidated": true
}
```

---

## Frontend Components & Features

### 1. Portfolio Dashboard (App.js)

#### Main Features
- **Account Selection Dropdown:** Switch between accounts
- **Tab Navigation:** Positions, Groups, All Accounts tabs
- **Position Table:**
  - Customizable columns with drag-and-drop reordering
  - Sorting by any column
  - Filtering by ticker, group, sector
  - Inline editing for notes and comments
  - Color-coded rows based on RSI zones

#### Table Columns (Configurable)
- **Position Identifiers:** Ticker, Name, Account
- **Valuation:** Market Value, Quantity, Average Cost, Current Price
- **Performance:** P/L (dollar), % Return, Intraday %
- **Metrics:** P/E Ratio, P/S Ratio, RSI, 52-Week Range Position
- **Technical:** 1W %, 1M %, 3M %, 1Y % Change
- **Fundamentals:** Sector, Industry, Revenue YoY Growth
- **User Data:** Notes, Comment, Group Assignment
- **Actions:** Fetch Charts, View Charts

#### User Interactions
- **Drag-and-drop column reordering:** Users can rearrange columns
- **Column visibility toggle:** Show/hide columns via settings
- **Inline editing:** Click to edit notes/comments
- **Refresh button:** Force refresh portfolio data
- **Settings button:** Open column configuration panel
- **RSI threshold controls:** User-configurable color-coded zones

#### Status Indicators
- **Status pill:** Shows loading, error, or last update time
- **Row highlighting:** Color-coded based on RSI zones
- **Performance color:** Green for gains, red for losses

### 2. All Accounts View (AllAccounts.js)

#### Main Features
- **Consolidated position display:** Aggregates same ticker across accounts
- **Account breakdown:** Shows holding per account for each ticker
- **Aggregated metrics:** Weighted portfolio P/E, P/S, RSI
- **Bulk operations:** "Fetch All Historical Data" button
- **Same table features:** Sorting, filtering, column reordering

#### Data Aggregation
- Consolidates duplicate positions
- Calculates account-weighted metrics
- Shows total quantity and market value per ticker
- Displays account breakdown per position

### 3. Orders Page (Orders.js)

#### Features
- **Order table display:** Historical orders with all details
- **Filtering:** By ticker, account, date range, type
- **Sorting:** By any column
- **Premium calculation display:** Shows calculated earned premium for options
- **Order details:** Quantity, price, execution date, status
- **Export:** Download order history as CSV

#### Order Types Supported
- Stock buys and sells
- Option opens and closes
- Dividend reinvestments
- Crypto transactions

### 4. Groups Manager (GroupManager.js)

#### Features
- **Create Group Modal:** Input name, select color, add description
- **Edit Group Modal:** Modify existing group details
- **Group Assignment Dropdown:** Per position in table
- **Group Row Display:** Shows group metrics
- **Group Operations:**
  - Create, edit, delete groups
  - Rename and recolor
  - Bulk assign/unassign positions
  - View group metrics

#### Group Metrics
- Total value
- Total P&L and percentage
- Position count
- Weighted P/E, P/S, RSI

### 5. Charts Component (Charts.js)

#### Chart Types
1. **Price Chart:** Historical price movement
2. **RSI Chart:** RSI trend over time
3. **P/E Chart:** P/E ratio trend
4. **P/S Chart:** P/S ratio trend
5. **Revenue Chart:** YoY revenue growth
6. **P&L Chart:** Position value trend

#### Chart Features
- **Interactive:** Zoom, pan, hover for details
- **Timeframes:** 1W, 1M, 3M, 1Y, All
- **Date Range Picker:** Custom date range selection
- **Overlay:** Multiple metrics on same chart
- **Export:** Download chart as PNG/SVG
- **Responsive:** Mobile-friendly design

#### Data Display
- Candlestick charts for price
- Line charts for metrics
- Area charts for P&L
- Tooltips with detailed values
- Legends with series toggle

### 6. Settings & Preferences

#### Column Configuration Panel
- Visual list of all available columns
- Toggle visibility with checkbox
- Drag-and-drop reordering
- Save preferences button
- Reset to default option
- Column width adjustment

#### Display Settings
- Theme toggle (dark/light)
- Font size adjustment
- Table row height
- Decimal precision selection
- Number formatting (comma separation, thousands)

#### Threshold Configuration
- RSI oversold threshold (default: 35)
- RSI neutral zone upper bound (default: 65)
- RSI overbought threshold (default: 75)
- Color customization for zones
- Apply/Cancel buttons

---

## Data Integration & Sources

### Broker APIs

#### Robinhood (Current Implementation)
- **Library:** robin_stocks (Python wrapper around Robinhood API)
- **Data Endpoints:**
  - Accounts: `r.account.get_accounts()`
  - Positions: `r.account.get_open_stock_positions()`
  - Options: `r.options.get_open_option_positions()`
  - Orders: `r.orders.get_all_stock_orders()`, `r.orders.get_all_option_orders()`
  - Crypto: `r.account.load_phoenix_account()` (returns crypto data)
  - Profile: `r.account.load_account_profile()`
- **Authentication:** Username, password, 2FA code
- **Rate Limiting:** Respect broker rate limits via caching

#### SnapTrade API (Aggregation Layer - Future Support)
**Note:** SnapTrade is an API aggregation service, not a broker itself. It provides unified access to 20+ brokers.

- **What it is:** API abstraction layer that normalizes access across multiple brokers
- **API Type:** REST API with API key authentication
- **Authentication:** User registers broker account with SnapTrade, then uses SnapTrade API key
- **Connected Brokers:** Charles Schwab, TD Ameritrade, Interactive Brokers, Questrade, Wealthsimple, Alpaca, Coinbase, etc.
- **Data Endpoints:**
  - Accounts: `/accounts`
  - Holdings/Positions: `/accounts/{account_id}/holdings`
  - Orders: `/accounts/{account_id}/orders`
  - Balances: `/accounts/{account_id}/balances`
  - Transactions: `/accounts/{account_id}/transactions`
- **Advantage:** Single integration point for 20+ brokers instead of 20+ separate integrations
- **Normalization:** SnapTrade normalizes responses across all brokers to consistent format

#### Direct Broker Integrations (Future)
For brokers not yet supported by SnapTrade or for premium features:
- **Charles Schwab API:** Modern REST API for trading and account data
- **Fidelity API:** Institutional-grade API
- **Interactive Brokers API:** Comprehensive data including bonds, options, forex
- **Webull API:** Simple REST API for stocks and options
- **E-Trade API:** Established API with legacy support

### Public Market Data Sources

#### Yahoo Finance (yfinance)
- **Data Points:**
  - Current price
  - Historical prices
  - 52-week high/low
  - P/E ratio
  - Price-to-Sales ratio
  - Sector and Industry
  - Dividend yield
  - Company info
- **Update Frequency:** Real-time for prices, daily for fundamentals
- **Cost:** Free

#### Technical Indicators
- **RSI (Relative Strength Index):** Calculated from historical prices
- **Moving Averages:** Calculated from historical prices
- **Volume:** From Yahoo Finance

#### Alternative Data Sources (Future)
- **Polygon.io:** Higher resolution market data
- **Alpha Vantage:** Technical indicators
- **IEX Cloud:** Company fundamentals
- **Finnhub:** News and sentiment data

### Data Refresh Cadence

#### During Market Hours (9:30 AM - 4:00 PM ET)
- **Portfolio positions:** 5-minute refresh
- **Current prices:** 5-minute refresh
- **Company fundamentals:** Hourly refresh
- **RSI/Technical indicators:** 5-minute refresh

#### After Market Hours (4:00 PM - 9:30 AM ET)
- **Portfolio positions:** 60-minute refresh
- **Current prices:** 60-minute refresh
- **Company fundamentals:** Daily refresh
- **Historical snapshots:** Daily at market close

#### Manual Triggers
- Force refresh button: Immediate data fetch
- Fetch all historical data: Full backfill of historical metrics

---

## Caching & Performance Strategy

### Multi-Layer Caching Architecture

#### Layer 1: API Response Cache
- **Purpose:** Cache raw responses from broker APIs
- **Implementation:** `@cache_robinhood_response` decorator in backend
- **Storage:** `cache/api_responses/<broker>/<endpoint>.json`
- **TTL:** Market hours: 5 minutes, After hours: 60 minutes
- **Invalidation:** Manual via `?force=true` or automatic on TTL expiry
- **Functions Cached:**
  - `get_all_option_orders()`
  - `load_portfolio_profile()`
  - `load_account_profile()`
  - `get_open_stock_positions()`
  - `get_open_option_positions()`

#### Layer 2: Ticker Data Cache
- **Purpose:** Cache ticker-specific data from public sources
- **Implementation:** `TickerDataCache` class in backend
- **Storage:** `cache/ticker_data/<ticker>/<data_type>.json`
- **Data Types and TTLs:**
  - Fundamentals (P/E, revenue): Configurable (default: 1 hour)
  - Prices (current, 52-week): Configurable (default: 5 minutes)
  - Names: Configurable (default: 24 hours)
  - Technical indicators (RSI): Configurable (default: 5 minutes)
- **Configuration:** `backend/ticker_cache.json`
- **Methods:**
  - `get_fundamentals_cached(ticker)`
  - `get_latest_price_cached(ticker)`
  - `get_name_by_symbol_cached(ticker)`
  - `get_previous_close_cached(ticker)`

#### Layer 3: In-Memory Ticker Cache
- **Purpose:** Avoid recreating yfinance Ticker objects within a single request
- **Implementation:** Global `yfinance_ticker_cache` dict
- **Storage:** Memory (RAM)
- **TTL:** Request-scoped (cleared between requests)
- **Benefit:** Significant performance improvement for complex enrichment pipelines

#### Layer 4: Frontend LocalStorage Cache
- **Purpose:** Improve UI responsiveness by caching recent API responses
- **Storage:** Browser localStorage
- **Keys:**
  - `portfolio-data-<account>`: Position table data
  - `portfolio-columns`: Column configuration
  - `portfolio-column-order`: Column ordering
- **TTL:** Until manual refresh or page reload
- **Benefit:** Instant display of cached data while backend fetches fresh data

### Cache Invalidation Strategies

#### Automatic Invalidation
- TTL expiry: Automatically refresh stale cache
- Market hours boundary: Switch between 5-min and 60-min refresh
- Scheduled: Daily at market close for snapshots

#### Manual Invalidation
- `?force=true` query parameter: Bypass cache for single request
- `/api/cleanup-cache` endpoint: Clear all cache files
- `/api/cache/invalidate/<account>` endpoint: Clear account-specific cache
- "Fetch All Historical Data" button: Force refresh all metrics

### Performance Optimization Techniques

#### Request Optimization
- **Batch API calls:** Fetch all accounts data in single call
- **Selective data fetching:** Only fetch positions, not full account data
- **Pagination:** Limit historical data points returned
- **Compression:** GZIP compress API responses

#### Data Processing
- **Parallel processing:** Fetch ticker data for multiple positions concurrently
- **Lazy loading:** Load historical charts on-demand
- **Incremental updates:** Update only changed positions

#### Database Considerations (Future)
- **Current:** File-based JSON storage (suitable for <1000 positions)
- **Future:** Migrate to database (PostgreSQL, MongoDB) for:
  - Faster historical data retrieval
  - Efficient time-range queries
  - Concurrent user support
  - Backup/disaster recovery

### Caching Configuration (backend/ticker_cache.json)
```json
{
  "ticker_cache_ttls": {
    "fundamentals_hours": 1,
    "prices_minutes": 5,
    "names_hours": 24,
    "technical_indicators_minutes": 5
  }
}
```

---

## Configuration & Settings

### Backend Configuration (config.json)
```json
{
  "server": {
    "host": "0.0.0.0",
    "port": 5001,
    "debug": true
  },
  "cors": {
    "origins": ["http://localhost:3000"]
  },
  "cache": {
    "market_hours_duration_seconds": 300,
    "after_hours_duration_seconds": 3600,
    "yfinance_refresh_interval_minutes": 5,
    "cache_directory": "../cache"
  },
  "paths": {
    "instrument_cache_file": "../cache/api_responses/instrument_url_to_ticker_map.json",
    "notes_file": "../cache/global_notes.json"
  }
}
```

### Frontend Configuration (config.json)
```json
{
  "api_base_url": "http://localhost:5001",
  "endpoints": {
    "auth_status": "/api/auth/status",
    "auth_login": "/api/auth/login",
    "accounts": "/api/accounts",
    "portfolio": "/api/portfolio",
    "orders": "/api/orders",
    "notes": "/api/notes",
    "groups": "/api/groups"
  }
}
```

### Table Column Configuration (table-columns.json)
```json
{
  "default_columns": {
    "ticker": { "label": "Ticker", "visible": true, "width": 80 },
    "marketValue": { "label": "Market Value", "visible": true, "width": 120 }
  },
  "default_order": ["ticker", "marketValue"]
}
```

### Market Hours Configuration (market-config.json)
```json
{
  "market_hours": {
    "US_STOCK": {
      "timezone": "America/New_York",
      "open": "09:30",
      "close": "16:00"
    }
  }
}
```

### Secrets Configuration (robinhood_secrets.json - not in repo)
```json
{
  "USER": "email@example.com",
  "PASSWORD": "password",
  "MY_2FA_APP_HERE": "current_2fa_code",
  "ACCOUNTS": {
    "INDIVIDUAL": "account_number",
    "IRA": "account_number"
  }
}
```

---

## Non-Functional Requirements

### 1. Performance Requirements

| Metric | Requirement | Target |
|--------|-------------|--------|
| Portfolio load time | Time to display cached positions | < 500ms |
| Fresh data load | Time to fetch fresh portfolio data | < 3 seconds |
| Chart rendering | Time to render interactive chart | < 1 second |
| Search/Filter | Time to filter 500 positions | < 200ms |
| API response time | Average API endpoint response | < 1 second |
| Cache hit rate | Percentage of cache hits | > 80% during market hours |

### 2. Scalability Requirements

| Aspect | Requirement |
|--------|-------------|
| Max positions per account | 1000+ positions |
| Max accounts per user | 20+ accounts |
| Max concurrent users | Support scaling to 100+ concurrent users |
| Historical data retention | Store 1+ year of daily snapshots |
| Order history | Store 5+ years of order history |

### 3. Reliability & Availability

| Requirement | Target |
|-------------|--------|
| Uptime | 99.5% availability |
| Data backup | Daily automatic backups |
| Cache resilience | Graceful degradation if cache unavailable |
| Error recovery | Automatic retry on transient failures |
| Data consistency | Eventual consistency for multi-account aggregations |

### 4. Security Requirements

- **Authentication:**
  - Secure storage of broker credentials (encrypted at rest)
  - Session timeout after 1 hour of inactivity
  - 2FA support for brokers requiring it
  - Secure token storage and refresh

- **Data Privacy:**
  - No personal data in API responses
  - HTTPS for all communications
  - Credentials never exposed in URLs or logs
  - Local data storage only (no cloud sync)

- **Input Validation:**
  - Sanitize all user inputs
  - Validate API responses
  - Rate limiting on authentication endpoints

- **Access Control:**
  - User-specific data filtering
  - No cross-account data leakage
  - Secure file permissions for cache files

### 5. Maintainability

- **Code Organization:**
  - Clear separation of concerns (layers)
  - Well-documented API contracts
  - Configuration externalized from code
  - Logging for debugging

- **Testing:**
  - Unit tests for core logic
  - Integration tests for API endpoints
  - End-to-end tests for critical flows

- **Monitoring:**
  - Application error logging
  - Performance metrics collection
  - Cache hit/miss rates tracking
  - API call rate tracking

### 6. Compatibility

- **Browser Support:** Modern browsers (Chrome, Firefox, Safari, Edge)
- **Mobile Support:** Responsive design for tablets (if needed)
- **Python Version:** Python 3.8+
- **Node Version:** Node 16+

---

## Future Enhancements

### Phase 2 Features

1. **Multiple Broker Support**
   - SnapTrade integration as primary abstraction layer (supports 20+ brokers)
   - Direct integrations for major brokers: Charles Schwab, Fidelity, Interactive Brokers, Webull
   - Broker-agnostic data model (normalized position/order/account structure)
   - Cross-broker consolidation (aggregate accounts from multiple brokers)

2. **Advanced Analytics**
   - Portfolio correlation analysis
   - Risk metrics (VaR, Sharpe ratio)
   - Tax-loss harvesting opportunities
   - Sector rotation analysis

3. **Notifications & Alerts**
   - Price threshold alerts
   - RSI zone alerts
   - Rebalancing recommendations
   - Email/SMS notifications

4. **Collaboration Features**
   - Share portfolios with read-only access
   - Portfolio comparison
   - Benchmark against indices

5. **Mobile Application**
   - Native iOS/Android apps
   - Push notifications
   - Biometric authentication

### Phase 3 Features

1. **Advanced Charting**
   - Candlestick patterns detection
   - Moving average crossovers
   - Support/resistance levels
   - Volume profile analysis

2. **Portfolio Optimization**
   - Efficient frontier visualization
   - Mean-variance optimization
   - Asset allocation recommendations
   - Rebalancing tools

3. **Tax Reporting**
   - Capital gains/losses calculation
   - Tax lot accounting
   - 1099-B preparation
   - Tax strategy recommendations

4. **Machine Learning**
   - Price prediction models
   - Anomaly detection
   - Sentiment analysis
   - Trading signal generation

5. **Social Features**
   - Share trade ideas
   - Discussion forums
   - Performance leaderboards
   - Copy trading (if applicable)

### Technology Improvements

1. **Backend Refactoring**
   - Migrate to database (PostgreSQL/MongoDB)
   - Implement microservices architecture
   - Add message queue for async processing
   - GraphQL API as alternative to REST

2. **Frontend Improvements**
   - Migrate to Next.js for SSR
   - State management (Redux/Zustand)
   - Advanced form handling (React Hook Form)
   - Performance monitoring

3. **DevOps**
   - Docker containerization
   - CI/CD pipeline (GitHub Actions)
   - Infrastructure as Code (Terraform)
   - Monitoring and alerting (Prometheus, Grafana)

4. **Testing**
   - Increase test coverage to 80%+
   - Performance testing benchmarks
   - Load testing for scalability
   - Security scanning (SAST/DAST)

---

## Appendix: Technology Stack

### Current Implementation

**Backend:**
- Framework: Flask (Python)
- Broker Library: robin_stocks (Robinhood)
- Market Data: yfinance
- Authentication: pyotp (2FA)
- Server: Flask development server (production-ready with gunicorn)
- Caching: File-based JSON (in-memory for session)
- Storage: Local filesystem

**Frontend:**
- Framework: React 19
- Styling: Tailwind CSS 3.4
- Drag-and-Drop: @dnd-kit
- Testing: Jest, React Testing Library
- Build: Create React App (Webpack)

**Deployment:**
- Backend: Python on local machine or server
- Frontend: Node.js/npm on local machine
- Database: None (file-based)

### Recommended for Multi-Broker Rebuild

**Backend (Option A - Python):**
- Framework: FastAPI (modern, async, better performance)
- Broker Abstraction: Custom adapter pattern + SnapTrade SDK for aggregated brokers
- Direct Broker SDKs: robin_stocks (Robinhood), schwab-py (Charles Schwab), fidelity SDK, etc.
- Market Data: yfinance + Polygon.io
- Database: PostgreSQL for structured data
- Caching: Redis for distributed caching
- Queue: Celery for async tasks
- Authentication: JWT tokens
- Deployment: Docker + Kubernetes

**Backend (Option B - Node.js):**
- Framework: Express or Fastify
- Broker Adapters: SnapTrade SDK (for 20+ brokers) + custom adapters for major brokers
- Direct Broker SDKs: Official SDKs from brokers, or HTTP wrappers
- Market Data: yfinance wrapper or API services
- Database: MongoDB or PostgreSQL
- Caching: Redis
- Queue: Bull or RabbitMQ
- Authentication: JWT or OAuth2

**Frontend (Modern Stack):**
- Framework: Next.js 14+ (SSR + API routes)
- Styling: Tailwind CSS or styled-components
- State Management: TanStack Query for server state, Zustand for client state
- UI Components: Headless UI or shadcn/ui
- Charts: Recharts or Chart.js
- Drag-and-Drop: React Beautiful DnD or @dnd-kit
- Forms: React Hook Form
- Testing: Vitest + React Testing Library
- Build: Next.js built-in (Turbopack)

**Infrastructure:**
- Containerization: Docker
- Orchestration: Docker Compose (dev) or Kubernetes (production)
- Database: PostgreSQL with TimescaleDB for time-series data
- Cache: Redis
- Message Queue: RabbitMQ or AWS SQS
- Monitoring: Prometheus + Grafana
- Logging: ELK Stack or DataDog
- CI/CD: GitHub Actions or GitLab CI

---

## Document History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-05-18 | Claude | Initial requirements document created from existing Robinhood app |

---

**Note:** This document serves as a blueprint for recreating or extending the Portfolio Tracker application. It is technology-agnostic in its functional requirements while providing guidance on modern technology choices. All feature descriptions are based on the current implementation and can be adapted or extended based on project priorities.
