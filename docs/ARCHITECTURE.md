# Tomato Live - System Architecture

## 1. Introduction

Tomato Live is an asynchronous food-ordering and intelligent rider-dispatch backend developed using FastAPI, PostgreSQL, Redis and ARQ.

The main objective is to manage food orders and automatically assign the nearest eligible delivery rider when an order is ready for pickup.

The application separates HTTP request handling from background dispatch processing. This allows the API to respond without waiting for rider discovery, offer expiration or retry operations.

## 2. Architectural Overview

The system consists of the following major components:

1. FastAPI application - receives and processes HTTP requests.
2. PostgreSQL - stores persistent application data.
3. Redis - provides geospatial rider discovery, heartbeat tracking and Pub/Sub.
4. ARQ worker - processes asynchronous dispatch jobs.
5. Server-Sent Events - streams order and rider updates to clients.

### Architecture Diagram

```text
                      CLIENT APPLICATIONS
                              |
                              v
                       FASTAPI APPLICATION
                              |
          +-------------------+-------------------+
          |                   |                   |
          v                   v                   v
    AUTHENTICATION        ORDER API            RIDER API
          |                   |                   |
          |                   v                   v
          |              PostgreSQL          Redis GEO
          |                   |                   |
          |                   v                   |
          |              Order READY              |
          |                   |                   |
          |                   v                   |
          |              ARQ QUEUE <--------------+
          |                   |
          |                   v
          |             DISPATCH WORKER
          |                   |
          |                   v
          |          FIND ELIGIBLE RIDERS
          |                   |
          |                   v
          |              RIDER OFFER
          |                   |
          |             +-----+-----+
          |             |           |
          |          Accepted    Expired
          |             |           |
          |             v           v
          |          ASSIGN       RETRY
          |             |
          +-------------+----------------+
                        |
                        v
                   REDIS PUB/SUB
                        |
                        v
                   SSE TRACKING
                        |
                        v
                      CLIENT
```

## 3. Application Layer

The FastAPI application is the entry point for client requests.

Main file:

`app/main.py`

Responsibilities:

- Create the FastAPI application.
- Register API routers.
- Initialize Redis during application startup.
- Close Redis and database resources during shutdown.
- Configure application logging.
- Provide the health-check endpoint.
- Redirect the root URL to Swagger documentation.

The API routes are organized by responsibility.

| Module | Responsibility |
|---|---|
| auth.py | Registration, login and current user |
| orders.py | Order creation, retrieval, status and tracking |
| riders.py | Rider location and offer management |
| payments.py | Payment webhook |
| support.py | Customer support |
| eval.py | Evaluation endpoints |

## 4. Database Layer - PostgreSQL

PostgreSQL stores persistent application information.

Main database-related files:

- `app/core/database.py`
- `app/models/`
- `migrations/`
- `alembic.ini`

SQLAlchemy is used as the ORM, with asynchronous database operations.

Alembic manages database schema changes.

The application includes models for:

- Users
- Orders
- Rider offers
- Payments
- Payment webhook events
- Restaurant profiles
- Rider profiles

### Why PostgreSQL?

- Persistent storage.
- Relational data management.
- Transaction support.
- Foreign-key relationships.
- Row-level locking for concurrency-sensitive operations.
- Reliable storage of orders and rider assignments.

Redis is used for fast and temporary operational data, while PostgreSQL remains the persistent source for core business records.

## 5. Authentication and Authorization

Authentication is implemented using JWT.

Relevant files:

- `app/api/auth.py`
- `app/api/deps.py`
- `app/core/security.py`

### Registration Workflow

1. The client submits an email, password and name.
2. The API validates the request.
3. Public registration permits customer accounts only.
4. The password is hashed.
5. The user is stored in PostgreSQL.
6. An access token is generated.

### Login Workflow

1. The user submits email and password.
2. The application retrieves the user.
3. The password is verified against the stored hash.
4. A JWT access token is generated.

The token contains the authenticated user's identity and role.

Protected endpoints use authentication dependencies to identify the current user.

Role and ownership checks prevent users from accessing resources that do not belong to them.

## 6. Order Management

Relevant files:

- `app/api/orders.py`
- `app/services/order.py`
- `app/schemas/order.py`
- `app/models/order.py`

### Order Creation Workflow

1. The customer sends an order request.
2. JWT authentication identifies the customer.
3. The API checks that the user has the customer role.
4. The `Idempotency-Key` header is validated.
5. The service validates the restaurant and order information.
6. The order is created in PostgreSQL.
7. The API returns the order.

### Idempotency

Idempotency prevents duplicate orders when a client retries the same request.

For example, a client may send an order request but fail to receive the response because of a network interruption.

The client retries using the same idempotency key.

The service checks the existing order using the customer and idempotency key.

- Same key and same request: return the existing order.
- Same key with different request data: return a conflict.
- New key: create a new order.

This protects the application from accidental duplicate order creation.

### Order State Machine

The supported order transitions are:

```text
PLACED
   |
   +------> CANCELLED
   |
   v
ACCEPTED
   |
   +------> CANCELLED
   |
   v
READY
   |
   +------> CANCELLED
   |
   v
PICKED_UP
   |
   v
DELIVERED
```

DELIVERED and CANCELLED are terminal states.

The service validates the current state, requested state, user role and resource ownership before updating an order.

The order update uses a database row lock to protect concurrent modifications.

## 7. Redis and Rider Location Management

Relevant files:

- `app/core/redis.py`
- `app/services/rider.py`
- `app/api/riders.py`

Redis is used for rider location and availability tracking.

### Redis GEO

Redis GEO stores rider coordinates and supports nearby rider searches.

The application uses the key:

`tomato:riders:geo`

Rider coordinates are stored using longitude and latitude.

The system can search for nearby rider IDs using Redis geospatial operations.

### Rider Heartbeat

A rider sends location updates periodically.

Every successful location update:

1. Updates the rider's Redis GEO position.
2. Refreshes the rider heartbeat.
3. Publishes a location event for live tracking.

Heartbeat keys use the prefix:

`tomato:rider:heartbeat:`

The heartbeat has an expiry configured through `RIDER_OFFLINE_SECONDS`.

The default configured timeout is 60 seconds.

When the heartbeat expires, the rider is considered offline.

Stale riders can be removed from the GEO index during nearby-rider lookup.

### Why Redis?

Redis provides fast access to frequently changing location data.

Using PostgreSQL for every location lookup would add unnecessary database workload.

Redis GEO is therefore used for proximity discovery, while PostgreSQL is queried to validate rider profiles and delivery capacity.

## 8. Background Processing with ARQ

Relevant files:

- `app/services/dispatch.py`
- `app/workers/dispatch_worker.py`

ARQ is used to process background jobs using Redis.

The dispatch process is not executed entirely inside the HTTP request.

### Dispatch Trigger

When a restaurant changes an order status to READY:

1. The order status is updated.
2. The API publishes an order update.
3. The API queues a dispatch job.
4. The ARQ worker processes the job independently.

The queueing function is:

`enqueue_order_dispatch()`

The worker entry point is:

`dispatch_order()`

### Why Background Workers?

Dispatch can involve:

- Redis GEO searches.
- Database queries.
- Rider capacity checks.
- Offer creation.
- Waiting for offer expiration.
- Retry processing.

Running all these operations inside an HTTP request would make the request slower and couple dispatch availability to API response time.

A background worker separates these responsibilities.

## 9. Eligible Rider Selection

The dispatch service finds riders who satisfy the eligibility conditions.

The process includes:

1. Search for nearby rider IDs using Redis GEO.
2. Filter riders whose heartbeat has expired.
3. Retrieve corresponding rider profiles from PostgreSQL.
4. Check rider role and profile availability.
5. Count active orders.
6. Verify the configured delivery capacity.
7. Exclude riders who have already received an offer for the same order.

The remaining candidates are considered in nearest-first order.

The dispatch radius is configurable through:

`DISPATCH_RADIUS_KM`

The default configured radius is 5 km.

## 10. Rider Offer and Retry Mechanism

A rider offer represents a time-limited opportunity to accept a delivery.

### Offer Creation

When an eligible rider is found:

1. The worker creates an offer.
2. The offer is stored in PostgreSQL.
3. The offer receives an expiration timestamp.
4. The worker schedules an expiration and retry job.

The default offer timeout is 30 seconds.

### Offer Acceptance

When a rider accepts an offer:

1. The API verifies the authenticated rider.
2. The dispatch service retrieves the offer.
3. The order is locked first.
4. The offer is locked.
5. Ownership and offer status are checked.
6. Expiration and order status are checked.
7. Rider capacity is checked.
8. The rider is assigned to the order.
9. The accepted offer is updated.
10. Other pending offers for the order are cancelled.

These changes are committed as a database transaction.

### Offer Expiration

If the rider does not accept the offer before expiration:

1. The expiration worker checks the order and offer.
2. It verifies that the offer is still pending.
3. The offer is marked EXPIRED.
4. A new dispatch job is queued.
5. The next eligible rider can receive an offer.

Previous offers are considered when excluding riders who have already been offered the same order.

This prevents repeatedly offering the same delivery to the same rider during the dispatch process.

## 11. Concurrency-Safe Assignment

Concurrency occurs when multiple requests or workers attempt to modify the same order.

For example, two riders may attempt to accept offers for the same order.

Without concurrency protection, both requests might attempt to assign themselves.

The dispatch service uses database row-level locks through SQLAlchemy's `with_for_update()`.

The order is locked before the offer and rider profile.

The transaction validates:

- The order is still READY.
- No rider has already been assigned.
- The offer belongs to the authenticated rider.
- The offer is pending and has not expired.
- The rider has remaining capacity.

Only a valid transaction can commit the assignment.

This prevents two concurrent acceptances from successfully assigning different riders to the same order.

## 12. Real-Time Tracking with SSE

Relevant file:

`app/api/orders.py`

Server-Sent Events are used to stream updates from the server to connected clients.

The tracking endpoint is:

`GET /api/orders/{order_id}/track`

### Tracking Workflow

1. The client connects to the tracking endpoint.
2. The API authenticates the user.
3. Order ownership and access permissions are checked.
4. Redis Pub/Sub subscriptions are created.
5. An initial order and rider snapshot is sent.
6. Order status updates are published to Redis.
7. Rider location updates are published to Redis.
8. New events are streamed to the connected client.
9. Keep-alive messages are sent when no event is available.
10. Subscriptions are closed when the client disconnects.

### Redis Pub/Sub Channels

Order tracking uses:

`tomato:order:{order_id}:tracking`

Rider location tracking uses:

`tomato:rider:{rider_id}:location`

### Why SSE?

SSE provides one-way communication from the backend to the client.

This is suitable for continuously delivering order status and rider location updates without requiring the client to repeatedly poll the API.

## 13. Payment Processing

Relevant files:

- `app/api/payments.py`
- `app/services/payment.py`
- `app/models/payment.py`

The payment webhook endpoint receives payment provider events.

The endpoint:

1. Reads the incoming request body.
2. Retrieves the webhook timestamp and signature.
3. Verifies the webhook signature.
4. Validates the JSON payload.
5. Passes the event to the payment service.
6. Processes and persists the payment event.

Webhook signature verification helps prevent untrusted requests from being treated as genuine payment events.

## 14. Customer Support

Relevant files:

- `app/api/support.py`
- `app/services/support.py`

The support endpoint accepts authenticated customer questions.

It retrieves verified order information and builds a response using the available order context.

The service can use information such as:

- Order status.
- Rider assignment.
- Rider availability.
- Rider location.
- Delivery delay information.

The customer must be authorized to access the requested order.

## 15. Application Configuration

Relevant file:

`app/core/config.py`

Pydantic Settings loads configuration from environment variables.

Important configuration settings include:

| Variable | Default / Purpose |
|---|---|
| APP_NAME | Application name |
| APP_ENV | Application environment |
| DEBUG | Debug configuration |
| SECRET_KEY | Application secret |
| JWT_SECRET | JWT signing secret |
| JWT_ALGORITHM | JWT algorithm |
| JWT_EXPIRE_MINUTES | Token expiry |
| DATABASE_URL | PostgreSQL connection |
| REDIS_URL | Redis connection |
| WEBHOOK_SECRET | Webhook verification secret |
| ENABLE_EVAL_ENDPOINTS | Evaluation endpoint feature flag |
| DISPATCH_RADIUS_KM | Rider search radius |
| OFFER_TIMEOUT_SECONDS | Rider offer timeout |
| RIDER_OFFLINE_SECONDS | Rider heartbeat timeout |
| DEFAULT_RIDER_CAPACITY | Default rider capacity |

Sensitive values must be provided through environment variables and must not be committed to source control.

## 16. Application Startup and Shutdown

The FastAPI lifespan handler manages application resources.

### Startup

1. Configure application logging.
2. Initialize Redis.
3. Start accepting application requests.

### Shutdown

1. Close Redis resources.
2. Dispose of the SQLAlchemy database engine.
3. Complete application shutdown.

The API and ARQ worker are separate processes and should both be running for asynchronous dispatch to operate.

## 17. End-to-End Order Workflow

The complete intended workflow is:

```text
CUSTOMER
   |
   | Places order
   v
FASTAPI ORDER API
   |
   | Validate JWT, request and idempotency key
   v
POSTGRESQL
   |
   | Order created
   v
RESTAURANT
   |
   | Accepts and prepares order
   v
ORDER STATUS = READY
   |
   | Queue background job
   v
ARQ WORKER
   |
   | Search Redis GEO
   v
ELIGIBLE RIDERS
   |
   | Create time-limited offer
   v
RIDER
   |
   +----------------------+
   |                      |
 Accept                 Timeout
   |                      |
   v                      v
ASSIGN RIDER          EXPIRE OFFER
   |                      |
   v                      v
UPDATE ORDER          RETRY DISPATCH
   |
   v
REDIS PUB/SUB
   |
   v
SSE TRACKING
   |
   v
CUSTOMER RECEIVES UPDATES
```

## 18. Important Design Principles

The architecture follows these principles:

- Separation of API, service, model and schema responsibilities.
- Asynchronous database and Redis operations.
- Background processing for dispatch.
- Persistent business data in PostgreSQL.
- Fast location lookup using Redis GEO.
- Temporary availability tracking using Redis heartbeat expiration.
- Transactional rider assignment.
- Idempotent order creation.
- Role-based access and resource ownership checks.
- Event-driven live tracking.

## 19. Verification and Remaining Work

The application has undergone production checks for health, authentication and authorization.

The following areas still require comprehensive end-to-end verification:

- Full customer-to-restaurant-to-rider order workflow.
- Concurrent rider offer acceptance.
- Automatic offer expiration and retry with multiple riders.
- Live tracking with connected clients and real location updates.
- Payment webhook integration with a real or sandbox payment provider.
- Automated integration and load testing.

These tests are important before treating the complete delivery workflow as production-ready.

---

**Project:** Tomato Live  
**Backend:** FastAPI  
**Database:** PostgreSQL  
**Geospatial and Messaging:** Redis  
**Background Processing:** ARQ  
**Real-Time Tracking:** Server-Sent Events
