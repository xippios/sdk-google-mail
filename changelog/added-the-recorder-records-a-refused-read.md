- The fixture recorder writes a read that Gmail refuses with a 400 or a 404 as the task's
  fixture, so a replay holds the refusal's class, and a 5xx still writes nothing. A caller of
  the package sees no change. (https://github.com/xippios/sdk-google-mail/issues/33)
