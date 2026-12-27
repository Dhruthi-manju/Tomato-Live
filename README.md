# Tomato Live

### Real-Time Food Ordering and Intelligent Rider Dispatch System

Tomato Live is a backend application built with FastAPI that manages food ordering, order lifecycle, rider availability, automated delivery assignment and real-time order tracking.

The system is designed around asynchronous processing, location-based rider discovery and concurrency-safe order assignment.

---

## Project Overview

In a food delivery platform, assigning the nearest available delivery rider to a restaurant is an important operational challenge.

Tomato Live addresses this by combining Redis geospatial indexing, asynchronous background workers and PostgreSQL transactions.

When a restaurant marks an order as READY:

1. The order status is updated.
2. A dispatch job is added to the background queue.
3. The worker searches for nearby online riders.
4. Eligible riders are considered based on distance and delivery capacity.
5. A time-limited offer is created for a rider.
6. If the offer expires, the system retries dispatch with another eligible rider.
7. When a rider accepts, the assignment is committed safely.
8. Order and rider location updates are published for live tracking.

The dispatch process runs independently of the HTTP request.

---

## Key Features

### Authentication and Authorization
- User registration and login.
- JWT-based authentication.
- Role-based access control.
- Customer, restaurant, rider and admin roles.
- Ownership validation for protected resources.
- Public registration restricted to customer accounts.

### Order Management
- Create and retrieve food orders.
- Idempotent order creation using the `Idempotency-Key` header.
- Order status management.
- Validation of permitted order state transitions.
- Role and ownership checks.
- Transaction-safe order updates.

### Intelligent Rider Dispatch
- Redis GEO-based nearby rider discovery.
- Rider location updates.
- Rider online/offline heartbeat tracking.
- Automatic offline detection after the configured timeout.
- Nearest eligible rider selection.
- Rider delivery-capacity enforcement.
- Time-limited rider offers.
- Automatic retry after offer expiration.
- Concurrency-safe rider assignment.

### Background Processing
- ARQ-based asynchronous job processing.
- Dispatch jobs executed by a separate worker.
- Offer expiration and retry jobs.
- Dispatch processing kept outside the order HTTP request.

### Real-Time Tracking
- Server-Sent Events (SSE).
- Redis Pub/Sub for order and rider location events.
- Initial tracking snapshot.
- Live order status and rider location updates.
- Keep-alive messages and disconnect handling.

### Additional Features
- Payment webhook signature verification.
- Payment event processing and database persistence.
- Customer support endpoint using verified order information.
- Application logging.
- Health-check endpoint.
- API documentation through Swagger UI.

---

## Technology Stack

| Category | Technologies |
|---|---|
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy Async |
| Database Migrations | Alembic |
| Cache and Geospatial Search | Redis |
| Background Jobs | ARQ |
| Authentication | JWT |
| Validation | Pydantic v2 |
| Real-Time Communication | Server-Sent Events, Redis Pub/Sub |
| API Documentation | Swagger / OpenAPI |
| Containerization | Docker, Docker Compose |
| Testing Tools | HTTPX |
| Deployment | Vercel, Neon PostgreSQL |

---

## System Architecture

```text
                  CLIENT APPLICATIONS
                          |
                          v
                   FASTAPI APPLICATION
                          |
             +------------+------------+
             |            |            |
             v            v            v
        Authentication  Order API   Rider API
             |            |            |
             |            v            v
             |        PostgreSQL     Redis GEO
             |            |            |
             |            v            |
             |       Order READY       |
             |            |            |
             |            v            |
             |       ARQ Job Queue <---+
             |            |
             |            v
             |      DISPATCH WORKER
             |            |
             |            v
             |    Find Eligible Riders
             |            |
             |            v
             |       Rider Offer
             |            |
             |      +-----+-----+
             |      |           |
             |   Accepted    Expired
             |      |           |
             |      v           v
             |   Assign      Retry Dispatch
             |      |
             +------+----------------+
                    |
                    v
             REDIS PUB/SUB
                    |
                    v
              SSE TRACKING
                    |
                    v
                CLIENT

## Environment Configuration

For the list of required environment variables, their descriptions and
local setup instructions, see [env.example.md](env.example.md).

Create a private `.env` file for local development using the documented
configuration. Never commit real credentials or production secrets.
