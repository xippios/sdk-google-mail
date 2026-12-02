- `get_message` and `get_thread` refuse an empty or blank `id`, and every task that takes an
  `id` or `in_reply_to_message_id` refuses `.` and `..`, with `InvalidRequestError` and before
  any request: `id is a message's id, e.g. '19a0b0c0d0e0f001', not '.'. Nothing was sent.` Such
  an id was sent, and the request went to another path, so a confirmed `delete_draft` of `.`
  could answer that a draft was deleted. (https://github.com/xippios/sdk-google-mail/issues/83)
