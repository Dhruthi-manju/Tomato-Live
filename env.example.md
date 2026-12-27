# Tomato Live - Environment Configuration

This file documents the environment variables required to run Tomato Live.

Never commit your actual `.env`, `.env.production` or other files containing
real credentials to GitHub.

## 1. Application Configuration

APP_NAME=Tomato Live
APP_ENV=development
DEBUG=true

## 2. Application Security

# Generate separate, strong random values for both secrets.
SECRET_KEY=replace_with_a_secure_random_secret
JWT_SECRET=replace_with_another_secure_random_secret

JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=10080

## 3. Database Configuration

# Replace with your local PostgreSQL or hosted PostgreSQL connection URL.
DATABASE_URL=postgresql+asyncpg://username:password@localhost:5432/tomato_live

## 4. Redis Configuration

# Local Redis example. Replace when using a hosted Redis service.
REDIS_URL=redis://localhost:6379/0

## 5. Payment Webhook Configuration

# Use a private webhook signing secret. Never publish the real value.
WEBHOOK_SECRET=replace_with_a_private_webhook_secret

## 6. Evaluation Configuration

# Enable only when the evaluation environment requires it.
ENABLE_EVAL_ENDPOINTS=true

## 7. Rider Dispatch Configuration

DISPATCH_RADIUS_KM=5.0
OFFER_TIMEOUT_SECONDS=30
RIDER_OFFLINE_SECONDS=60
DEFAULT_RIDER_CAPACITY=2

## Generating secure secrets

Generate a random secret using Python:

python -c "import secrets; print(secrets.token_urlsafe(48))"

Run the command separately for SECRET_KEY, JWT_SECRET and WEBHOOK_SECRET.

## Local setup

1. Create a local `.env` file.
2. Copy the configuration values above into it.
3. Replace all placeholder credentials with your own values.
4. Configure PostgreSQL and Redis.
5. Never commit the real `.env` file.

## Production setup

Configure production environment variables through your deployment
provider's secure environment-variable settings.

Use production database and Redis URLs, strong unique secrets,
and DEBUG=false.

Do not expose database credentials, JWT secrets or webhook signing
secrets in source code, documentation, logs or public repositories.
