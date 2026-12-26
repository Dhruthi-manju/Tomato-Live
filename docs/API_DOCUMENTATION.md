# Tomato Live - API Documentation

## 1. Introduction

This document describes the HTTP APIs exposed by Tomato Live.

The backend is developed using FastAPI and uses JWT authentication, PostgreSQL, Redis and asynchronous background processing.

## 2. Base URLs

### Local Development

```text
http://localhost:8000
```

### Production

```text
https://tomato-live-pied.vercel.app
```

### Interactive Swagger Documentation

Local:

```text
http://localhost:8000/docs
```

Production:

https://tomato-live-pied.vercel.app/docs

## 3. Authentication

Protected endpoints require a valid JWT access token.

### Authorization Header

```http
Authorization: Bearer YOUR_ACCESS_TOKEN
```

In Swagger:

1. Open `/docs`.
2. Execute the registration or login endpoint.
3. Copy the returned access token.
4. Select Authorize.
5. Enter the token in the Bearer authentication field.
6. Execute protected endpoints.

The backend validates the token and retrieves the authenticated user from PostgreSQL.

The user's current database role is used for authorization.

### Authentication Error Responses

| Status | Meaning |
|---|---|
| 401 | Missing, invalid or expired token |
| 403 | Authenticated user does not have permission |

## 4. Authentication APIs

### 4.1 Register Customer

**Endpoint**

```http
POST /auth/register
```

**Access:** Public

**Request Body**

```json
{
  "email": "customer@example.com",
  "password": "password123",
  "name": "Customer One",
  "role": "customer"
}
```

The role is restricted to `customer`. Public registration cannot create restaurant, rider or admin accounts.

**Successful Response: 201 Created**

```json
{
  "access_token": "YOUR_ACCESS_TOKEN",
  "token_type": "bearer"
}
```

**Possible Errors**

- 400: Email already registered.
- 422: Invalid request data.

### 4.2 Login

**Endpoint**

```http
POST /auth/login
```

**Access:** Public

**Request Body**

```json
{
  "email": "customer@example.com",
  "password": "password123"
}
```

**Successful Response: 200 OK**

```json
{
  "access_token": "YOUR_ACCESS_TOKEN",
  "token_type": "bearer"
}
```

**Possible Errors**

- 401: Invalid email or password.
- 422: Invalid request data.

### 4.3 Get Current User

**Endpoint**

```http
GET /auth/me
```

**Access:** Authenticated users.

**Successful Response: 200 OK**

```json
{
  "id": "USER_ID",
  "email": "customer@example.com",
  "name": "Customer One",
  "role": "customer"
}
```

## 5. Order APIs

All order endpoints use the `/api/orders` prefix.

### 5.1 Create Order

**Endpoint**

```http
POST /api/orders
```

**Access:** Customer only.

**Required Header**

```http
Idempotency-Key: unique-order-request-001
```

**Request Body**

```json
{
  "restaurant_id": "RESTAURANT_USER_ID",
  "items": [
    {
      "name": "Veg Burger",
      "quantity": 2,
      "unit_price": "120.00"
    },
    {
      "name": "French Fries",
      "quantity": 1,
      "unit_price": "80.00"
    }
  ],
  "customer_lat": 12.9716,
  "customer_lng": 77.5946,
  "customer_address": "Bengaluru, Karnataka",
  "delivery_fee": "30.00"
}
```

**Validation Rules**

- Restaurant ID is required.
- At least one item is required.
- Maximum 50 items per order.
- Item quantity must be between 1 and 100.
- Item name cannot be empty.
- Coordinates must be within valid latitude and longitude ranges.
- Prices and delivery fee cannot be negative.
- Unknown request fields are rejected.

**Successful Response: 201 Created**

The response follows the `OrderResponse` schema.

Important fields include:

- `id`
- `customer_id`
- `restaurant_id`
- `rider_id`
- `items`
- `total`
- `status`
- `delivery_lat`
- `delivery_lng`
- `delivery_address`
- `restaurant_lat`
- `restaurant_lng`
- `created_at`
- `updated_at`

The `total` field is stored in paise, not rupees.

**Idempotent Retry: 200 OK**

When the same customer sends the same request with the same idempotency key, the existing order is returned.

Reusing the key with different order data results in a conflict.

**Possible Errors**

- 400: Empty idempotency key.
- 401: Authentication required.
- 403: User is not a customer.
- 404: Restaurant or restaurant profile not found.
- 409: Idempotency key reused with different request data.
- 422: Request validation failure.

### 5.2 Get Customer Orders

**Endpoint**

```http
GET /api/orders/me
```

**Access:** Customer only.

Returns orders belonging to the authenticated customer, ordered by creation time.

**Successful Response: 200 OK**

Returns an array of order response objects.

### 5.3 Get Individual Order

**Endpoint**

```http
GET /api/orders/{order_id}
```

**Access:** Authorized order participants.

Access rules:

- Customer: Own orders only.
- Restaurant: Own restaurant orders only.
- Rider: Orders assigned to that rider only.
- Admin: Authorized to access orders.

**Successful Response: 200 OK**

Returns the order response object.

**Possible Errors**

- 401: Authentication required.
- 403: User cannot access the requested order.
- 404: Order not found.

### 5.4 Update Order Status

**Endpoint**

```http
POST /api/orders/{order_id}/status
```

**Access:** Authenticated users, subject to role and ownership checks.

**Request Body**

```json
{
  "status": "READY"
}
```

Supported status values:

```text
PLACED
ACCEPTED
READY
PICKED_UP
DELIVERED
CANCELLED
```

**Permitted Role Actions**

| Role | Permitted actions |
|---|---|
| Customer | Cancel eligible orders |
| Restaurant | Accept, mark ready, cancel eligible orders |
| Rider | Mark picked up and delivered |
| Admin | All permitted state transitions |

The service validates the state transition and the actor's ownership and role.

When an order changes to `READY`, the API queues an asynchronous dispatch job.

The order update is also published through Redis for live tracking.

**Successful Response: 200 OK**

Returns the updated order response object.

**Possible Errors**

- 401: Authentication required.
- 403: Role or ownership restriction.
- 404: Order not found.
- 409: Invalid order state transition.
- 422: Invalid request data.

### 5.5 Track Order

**Endpoint**

```http
GET /api/orders/{order_id}/track
```

**Access:** Authorized order participants.

**Response Type**

```http
Content-Type: text/event-stream
```

This endpoint uses Server-Sent Events (SSE).

The stream initially sends a tracking snapshot containing:

- Order ID.
- Order status.
- Assigned rider ID.
- Rider location, when available.
- ETA field.

The current implementation returns `eta_minutes` as `null`.

Subsequent events can contain order status and rider location updates.

**Example SSE Event**

```text
event: tracking
data: {"order_id":"ORDER_ID","status":"READY","rider_id":"RIDER_ID"}
```

The server sends keep-alive messages when no updates are available.

The connection closes when the client disconnects.

**Possible Errors**

- 401: Authentication required.
- 403: User cannot track this order.
- 404: Order not found.

## 6. Rider APIs

All rider endpoints use the `/api/riders` prefix.

### 6.1 Update Rider Location

**Endpoint**

```http
POST /api/riders/{rider_id}/location
```

**Access:** Rider only, own rider ID.

**Request Body**

```json
{
  "latitude": 12.9716,
  "longitude": 77.5946
}
```

**Validation**

- Latitude must be between -90 and 90.
- Longitude must be between -180 and 180.
- Unknown fields are rejected.

**Successful Response: 200 OK**

```json
{
  "message": "Rider location updated successfully",
  "rider_id": "RIDER_ID",
  "latitude": 12.9716,
  "longitude": 77.5946,
  "status": "online"
}
```

The service:

1. Updates the rider's Redis GEO position.
2. Refreshes the heartbeat expiry.
3. Publishes a rider location event.

The default heartbeat expiry is 60 seconds.

**Possible Errors**

- 401: Authentication required.
- 403: Rider cannot update another rider's location.
- 422: Invalid coordinates.

### 6.2 Get Rider Offers

**Endpoint**

```http
GET /api/riders/{rider_id}/offers
```

**Access:** Rider only, own rider ID.

Returns offers belonging to the authenticated rider, ordered by offer time.

**Successful Response: 200 OK**

```json
[
  {
    "id": "OFFER_ID",
    "order_id": "ORDER_ID",
    "rider_id": "RIDER_ID",
    "status": "PENDING",
    "offered_at": "2026-12-26T12:00:00",
    "expires_at": "2026-12-26T12:00:30",
    "responded_at": null,
    "rejection_reason": null
  }
]
```

### 6.3 Accept Rider Offer

**Endpoint**

```http
POST /api/riders/{rider_id}/offers/{offer_id}/accept
```

**Access:** Rider only, own rider ID.

**Successful Response: 200 OK**

```json
{
  "message": "Rider offer accepted successfully.",
  "order_id": "ORDER_ID",
  "rider_id": "RIDER_ID",
  "order_status": "READY"
}
```

The service validates:

- Offer ownership.
- Offer status.
- Offer expiration.
- Order status.
- Existing rider assignment.
- Rider capacity.

Database locks and transaction checks protect the assignment from concurrent acceptance.

**Possible Errors**

- 401: Authentication required.
- 403: Rider cannot accept another rider's offer.
- 404: Offer or order not found.
- 409: Offer or order is no longer eligible.
- 410: Offer has expired.

## 7. Payment Webhook API

### 7.1 Receive Payment Webhook

**Endpoint**

```http
POST /api/payments/webhook
```

**Access:** Requests must pass webhook signature verification.

**Required Headers**

```http
X-Timestamp: UNIX_TIMESTAMP
X-Signature: HMAC_SHA256_SIGNATURE
Content-Type: application/json
```

**Request Body**

```json
{
  "event_id": "EVENT_001",
  "event_type": "payment.success",
  "payment_id": "PAYMENT_001",
  "order_id": "ORDER_001",
  "amount": 30000,
  "status": "PAID"
}
```

The amount is represented as an integer.

**Signature Verification**

The service:

1. Reads the timestamp and request body.
2. Rejects timestamps outside a five-minute window.
3. Constructs the signed payload using timestamp, a period and the original request body.
4. Generates an HMAC-SHA256 signature using `WEBHOOK_SECRET`.
5. Compares the expected and supplied signatures securely.

The request must contain a valid signature.

**Successful Response**

First processing:

```json
{
  "message": "Payment processed successfully.",
  "duplicate": false,
  "payment_id": "PAYMENT_001",
  "order_id": "ORDER_001",
  "status": "PAID"
}
```

Duplicate webhook event:

```json
{
  "message": "Webhook already processed.",
  "duplicate": true
}
```

**Validation Rules**

- Event type must be `payment.success`.
- Payment status must be `PAID`.
- Payment amount must be positive.
- Payment and order references must match existing records.
- Duplicate event IDs are handled idempotently.

**Possible Errors**

- 400: Invalid JSON, missing fields or unsupported event.
- 401: Missing or invalid signature or timestamp.
- 404: Payment or order record not found.
- 409: Payment/order mismatch, amount mismatch or conflicting payment state.

## 8. Customer Support API

### 8.1 Ask Customer Support

**Endpoint**

```http
POST /api/support/ask
```

**Access:** Authenticated customers only.

**Request Body**

```json
{
  "order_id": "ORDER_001",
  "question": "Where is my delivery right now?"
}
```

**Validation**

- Order ID is required.
- Question must contain at least 3 characters.
- Question cannot exceed 1000 characters.
- Unknown request fields are rejected.

**Successful Response: 200 OK**

```json
{
  "order_id": "ORDER_001",
  "answer": "Example response based on available order information.",
  "order_status": "READY",
  "rider_assigned": true,
  "rider_online": true,
  "rider_location": {
    "latitude": 12.9716,
    "longitude": 77.5946
  },
  "delay_reason": null
}
```

Optional fields can be null depending on available order and rider information.

The service retrieves verified order context before constructing the response.

**Possible Errors**

- 401: Authentication required.
- 403: Only customers can use this endpoint or the customer does not own the order.
- 404: Order not found.
- 422: Invalid request data.

## 9. Evaluation API

### 9.1 Create Evaluation Actor

**Endpoint**

```http
POST /api/eval/actors
```

**Access:** Available only when `ENABLE_EVAL_ENDPOINTS=true`.

This endpoint is intended for creating test actors, including role-specific rider and restaurant profiles.

It is disabled in the production deployment.

**Production Response**

The endpoint returns:

```json
{
  "detail": "Evaluation endpoints are disabled"
}
```

The endpoint returns HTTP 404 when disabled.

The request schema is defined in `app/schemas/eval.py`. Refer to that schema or Swagger when evaluation mode is enabled for the exact request fields.

## 10. Common HTTP Status Codes

| Status | Meaning |
|---|---|
| 200 | Successful request |
| 201 | Resource created |
| 400 | Invalid request or business input |
| 401 | Authentication or signature failure |
| 403 | Insufficient permissions |
| 404 | Resource not found or endpoint disabled |
| 409 | Conflict or invalid state |
| 410 | Expired rider offer |
| 422 | Request validation error |

## 11. Recommended API Testing Sequence

For a basic customer workflow:

1. Register a customer.
2. Log in and obtain a JWT token.
3. Authorize Swagger with the token.
4. Retrieve the current user.
5. Create an order using an existing restaurant ID.
6. Retrieve the order.
7. Retrieve the customer's orders.
8. Connect to the order tracking endpoint.

For the rider dispatch workflow:

1. Create or configure a restaurant and rider account using an appropriate administrative or evaluation setup.
2. Authenticate as the rider.
3. Submit rider location updates.
4. Have the restaurant mark an order READY.
5. Confirm the dispatch worker processes the job.
6. Retrieve rider offers.
7. Accept a valid offer.
8. Observe order tracking events.

The full rider workflow requires the API and ARQ worker to be running, along with configured PostgreSQL and Redis services.

## 12. Important Notes

- Use a valid Bearer token for protected endpoints.
- Never expose production JWT tokens or webhook secrets.
- Use a unique idempotency key for each new logical order.
- Reuse the same idempotency key when retrying the same order request.
- Keep the ARQ worker running for asynchronous dispatch.
- Rider location updates are required for Redis GEO-based discovery.
- Production evaluation endpoints are disabled.
- The SSE endpoint requires authenticated access. Browser clients must use an SSE client capable of supplying the required Authorization header.

---

**Project:** Tomato Live
**API Framework:** FastAPI
**Documentation Format:** OpenAPI / Swagger
**Authentication:** JWT Bearer
**Real-Time Tracking:** Server-Sent Events
