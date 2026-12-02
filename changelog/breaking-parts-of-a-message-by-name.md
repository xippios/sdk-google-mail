- `create_draft` and `send_message` take `to`, `subject` and `body` by name alone, after the
  account: `send_message("work", to=["alice@example.com"], subject="Lunch on Friday",
  body="See you!")`, where a call could give the three by position. The tools' arguments are
  unchanged. (sdk-core ADR-0061, https://github.com/xippios/sdk-usda-esr/issues/60)
