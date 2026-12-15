# Good links

Inline [ok](http://127.0.0.1:8080/ok) and [with title](http://127.0.0.1:8080/ok "a title") and an autolink <http://127.0.0.1:8080/ok#frag>.

A bare URL http://127.0.0.1:8080/temp. In brackets (http://127.0.0.1:8080/ok) and at a sentence end http://127.0.0.1:8080/ok.

[ref link][r1] and [another][r2].

[r1]: http://127.0.0.1:8080/ok
[r2]: <http://127.0.0.1:8080/no-head>

A flaky one that recovers on retry: http://127.0.0.1:8080/flaky and one that needs a GET: http://127.0.0.1:8080/no-head

Plain headers only: http://127.0.0.1:8080/plain

Code is not checked:

```sh
curl http://127.0.0.1:8080/missing
```

An inline `http://127.0.0.1:8080/missing` span is skipped too, and so is this line: http://127.0.0.1:8080/gone <!-- link-rot: ignore -->

Ignored by default: http://localhost:9/x http://10.1.2.3/ https://example.com/nothing http://host.test/ http://thing.invalid/ http://nas.local/
