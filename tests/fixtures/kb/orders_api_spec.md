# Orders API Specification

Version 3.2. Base URL: `https://api.example.com/v1`.

## Authentication

All requests must send a bearer token in the `Authorization` header. Access tokens are JWTs that expire after 15 minutes. Refresh tokens are valid for 7 days and are obtained from the `/oauth/token` endpoint using the `refresh_token` grant.

Requests without a valid token receive `401 Unauthorized`.

## Endpoints

### Create an order

`POST /v1/orders` creates a new order. The body must contain `customer_id` and at least one entry in `items`. A successful call returns `201 Created` with the order object.

### Get an order

`GET /v1/orders/{id}` returns a single order. An unknown id returns `404 Not Found`.

### Cancel an order

`DELETE /v1/orders/{id}` cancels an order. Cancellation is only allowed within 30 minutes of creation; later attempts return `409 Conflict`.

## Rate limiting

Each API key may make 100 requests per minute. The `X-RateLimit-Remaining` header reports how many requests are left in the current window. When the limit is exceeded the API returns `429 Too Many Requests` with a `Retry-After` header. Short bursts of up to 20 extra requests are tolerated.

## Pagination

List endpoints use cursor pagination. The `limit` parameter defaults to 25 and has a maximum of 100. Responses include a `next_cursor` field; pass it as the `cursor` parameter to fetch the next page.

## Idempotency

Send an `Idempotency-Key` header on `POST` requests to make retries safe. Keys are remembered for 24 hours; a repeated key returns the original response.

## Webhooks

The service sends `order.created` and `order.cancelled` events to your webhook URL. Each delivery carries an `X-Signature` header containing an HMAC-SHA256 of the raw body using your signing secret. Failed deliveries are retried up to 5 times with exponential backoff starting at 10 seconds.

## Error format

Errors are returned as JSON with the fields `code`, `message` and `request_id`. Validation failures use status `422 Unprocessable Entity`.
