- A confirmed write is sent once, after an HTTP 429 and a 401 too, where the client repeated
  both, and a read is repeated as before. A write's error after a 5xx or a failure in transit
  now ends with "The request was sent once and its outcome is unknown.", and, where the
  connection failed, with "Nothing was sent." The `AuthError` of a write's 401 says that Gmail
  did nothing, so the call can be sent again, and that the next one refreshes the token first.
  (sdk-core ADR-0011, https://github.com/xippios/sdk-core/issues/480)
