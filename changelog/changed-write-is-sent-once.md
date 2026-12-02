- A confirmed write is sent once, after an HTTP 429 and a 401 too, where the client repeated
  both. The `AuthError` of a write's 401 says that Gmail did nothing, so the call can be sent
  again, and that the next one refreshes the token first. A read is repeated as before.
  (sdk-core ADR-0011, https://github.com/xippios/sdk-core/issues/480)
