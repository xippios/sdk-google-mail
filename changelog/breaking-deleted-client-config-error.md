- The token endpoint's `deleted_client` is a `ConfigError` that names `GOOGLE_CLIENT_ID` and
  `GOOGLE_CLIENT_SECRET` and says that the client can be restored within 30 days of its
  deletion, where 0.4.0 raised `AuthError` with `401 from POST /token: Unauthorized` alone. An
  `except AuthError` no longer catches it.
  (https://github.com/xippios/sdk-google-mail/issues/130,
  https://github.com/xippios/sdk-core/issues/658)
