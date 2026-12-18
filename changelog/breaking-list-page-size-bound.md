- `list_messages` and `list_drafts` refuse a `max_results` below 1 or above 500, Gmail's
  bound, before any request, with `Nothing was sent.`, where 0.4.0 sent it to Gmail as given.
  (https://github.com/xippios/sdk-google-mail/issues/128)
