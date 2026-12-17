# Saathi Delivery & Dispatch Network Platform

Welcome to **Saathi Delivery & Dispatch Network** (`saathi.sadahaq.org`), the autonomous gig economy and hyperlocal delivery ecosystem developed by SadaHaq Trust.

---

## 1. Overview & Architecture

Saathi empowers independent delivery riders, local couriers, and logistics partners to accept, manage, and deliver orders broadcasted from:
- **SadaHaq Restaurant Marketplace** (`https://restaurant.sadahaq.org`)
- **Dedicated Storefronts** (e.g., `https://pizzawings.sadahaq.org`)
- **Citizen Hyperlocal Delivery & Errands**

### Production URLs
- **Partner Portal**: [https://saathi.sadahaq.org](https://saathi.sadahaq.org)
- **Direct Dispatch Gateway**: Port 81 (`saathi-direct.conf`)
- **CyberScape Backend API**: Port 8096 (`saathicyberscape.service`)

```
+-------------------------------------------------------------------------+
|                       Saathi Partner Web Portal                         |
|                       https://saathi.sadahaq.org                        |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                           Nginx Reverse Proxy                           |
|               (/etc/nginx/sites-available/saathi.sadahaq.org)           |
+------------------------------------+------------------------------------+
                                     |
                   +-----------------+-----------------+
                   |                                   |
                   v                                   v
+------------------------------------+   +--------------------------------+
| Saathi CyberScape Backend (Port 8096)| | PostgreSQL (saathi-sadahaq)   |
| FastAPI / Uvicorn Python Engine    |   | Leads, Riders, Payouts         |
+------------------+-----------------+   +----------------+---------------+
                   |                                      |
                   v                                      v
+-------------------------------------------------------------------------+
|                  Redis Pub/Sub Dispatch Channels (Port 6379)            |
|                  channel: saathi:broadcast                              |
|                  channel: broadcast:zone:rohtak                         |
+-------------------------------------------------------------------------+
```

---

## 2. Directory Structure

```
.
├── index.html         # Saathi Partner Portal frontend (registration, flow, portal)
├── backend/           # Saathi CyberScape backend services
│   ├── database.py    # PostgreSQL connection pool manager
│   ├── main.py        # FastAPI routes, dispatch endpoints, lead matching
│   ├── scanner.py     # Document & QR verification engine
│   └── generate_festive_reels.py # Delivery promotional reels engine
├── .gitignore         # Build and cache ignore patterns
└── README.md          # Architecture and operational runbook
```

---

## 3. Microservice Specifications

### Saathi CyberScape Backend Engine
- **Service Unit**: `saathicyberscape.service`
- **Working Directory**: `/opt/saathicyberscape-backend`
- **Execution**: `/usr/local/bin/uvicorn main:app --host 127.0.0.1 --port 8096 --workers 2`
- **Restart Policy**: `always`

### PostgreSQL Databases
1. `saathi-sadahaq` (Port 5433):
   - `leads`: Broadcast dispatch leads from restaurant orders.
   - `saathi_leads`: Rider assignments and acceptance status.
   - `lead_offers`: Direct offers and earnings.
2. `saathi_db` (Port 5432):
   - Rider KYC, vehicle documentation, bank account records.

### Redis Broadcast Channels (Port 6379)
- `saathi:broadcast`: Global notification bus for new delivery leads.
- `broadcast:zone:<zone>`: Geofenced rider dispatch alerts.

---

## 4. End-to-End Delivery Flow

1. **Order Broadcast**:
   - Customer completes checkout on a restaurant storefront.
   - REST API generates an order reference (`ORD-...`) and pushes a 
     lead record into the `leads` table.
   - Redis broadcasts the lead event across `saathi:broadcast`.

2. **Rider Claim & Assignment**:
   - Active delivery partners connected to `saathi.sadahaq.org` view 
     the new open lead in their live radar.
   - A rider accepts the assignment, updating status to `claimed`.

3. **Merchant Pickup & Delivery**:
   - Rider arrives at the merchant location to collect the parcel.
   - Delivery verification is completed at the customer doorstep via 
     OTP confirmation.
   - Financial ledger records delivery fee reward in rider balance.

---

## 5. Development & Deployment

### Check Service Status
```bash
systemctl status saathicyberscape.service --no-pager
```

### View Live Backend Logs
```bash
journalctl -u saathicyberscape.service -n 50 --no-pager -f
```

### Reload Nginx Configuration
```bash
nginx -t && systemctl reload nginx
```
