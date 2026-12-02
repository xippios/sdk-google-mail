- An HTTP 400 in Gmail's documented error shape is an `InvalidRequestError` with Gmail's own
  message, `GET /gmail/v1/users/me/messages answered HTTP 400 badRequest: <message>`, and a
  route answers it with 422, where it was an `UpstreamError` and a 502. A 400 in another
  shape and the token endpoint's refusals are unchanged.
  (https://github.com/xippios/sdk-google-mail/issues/77)
