- The fixture recorder writes `REDACTED` in the place of the `raw` that a recorded write
  sent, where it dropped the key, so that a replay is compared with its recording key by key.
  An answer's `raw` is still never kept, and a caller of the package sees no change.
  (https://github.com/xippios/sdk-core/issues/439,
  https://github.com/xippios/sdk-google-mail/issues/77)
