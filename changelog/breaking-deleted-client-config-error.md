- The token endpoint's `deleted_client`, at any 4xx, is a `ConfigError` that names
  `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, says that the client can be restored within
  30 days of its deletion and names each account's consent with `--scopes write` or
  `--scopes read`. Google gives the code no status, and 0.4.0 raised core's error for the
  status with nothing but the status and its reason phrase, such as `AuthError` at a 401 or 403
  and `UpstreamError` at a 400. An `except` of 0.4.0's class no longer catches it.
  (https://github.com/xippios/sdk-google-mail/issues/130,
  https://github.com/xippios/sdk-core/issues/658)
