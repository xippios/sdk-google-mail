- A text part that declares Latin-1 or Windows-1252 while its bytes are UTF-8 reads as
  written in `text` and `html`, where each letter outside ASCII read as two wrong
  characters. A part that declares its charset rightly reads as before. (ADR-0002,
  https://github.com/xippios/sdk-google-mail/issues/122)
