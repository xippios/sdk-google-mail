- `get_thread` refuses a `start` at or past the number of the thread's messages with
  `InvalidRequestError`, naming that number and saying that the thread was read, where it
  answered an empty list, so a caller tells a wrong `start` from a thread read to its end.
  (https://github.com/xippios/sdk-google-mail/issues/31)
