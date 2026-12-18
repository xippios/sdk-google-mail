- `update_draft` without `in_reply_to_message_id` keeps the draft's conversation, its
  `threadId`, In-Reply-To and References, where the draft answers a message, and an empty
  `subject` keeps the draft's subject, where in 0.4.0 the new message left the conversation.
  Its confirmed call reads the draft's headers first, one request and 20 quota units more.
  Another subject than the draft's puts the conversation at risk, which the preview warns of.
  (https://github.com/xippios/sdk-google-mail/issues/131)
