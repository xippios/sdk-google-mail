- `search_messages` shows at most 23 messages a call, where it took a `max_results` of up to
  50: a call sends at most 24 requests, in 96 attempts with the client's retries, and spends
  at most 465 quota units, and its description says so. The default stays 20, and
  `list_messages` still pages through the ids of every match. (sdk-core ADR-0061,
  https://github.com/xippios/sdk-google-mail/issues/77)
