- An account keeps one client until `TENANTS.reset()`, so a refresh token from a renewed consent
  reaches a running server at its next start, where a changed variable built a new client.
  (https://github.com/xippios/sdk-core/issues/475)
