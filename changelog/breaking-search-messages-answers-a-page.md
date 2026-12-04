- `search_messages` answers a `SearchPage`, its rows in `messages` beside `next_page_token`
  and `result_size_estimate`, where it answered a list of rows, and takes `page_token` and
  `include_spam_trash`, so a search reads its next page as `list_messages` does. Each row
  shows the message's labels, time, size, To and Cc as well, and `meta.notes` no longer says
  that more messages match, since the token on the data says it.
  (https://github.com/xippios/sdk-google-mail/issues/26)
