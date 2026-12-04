- A reply to a message whose Subject, Message-ID or References holds a line break, any
  character that `str.splitlines` splits on, takes each as a space, where the call raised the
  standard library's `ValueError` after it read the original.
  (https://github.com/xippios/sdk-google-mail/issues/105)
