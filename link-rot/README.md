# link-rot

Finds dead and moved **external** links (`http` and `https`) in Markdown files. A small read-only container, Python standard library only, no browser.

Image: `ghcr.io/modem7/tooling-link-rot`

## Run

Mount the repo at `/work`. Read-only is enough.

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-link-rot
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-link-rot docs/ README.md
# keep a cache between runs so CI does not hammer the same sites
docker run --rm -v "$PWD:/work:ro" -v link-rot-cache:/cache ghcr.io/modem7/tooling-link-rot --cache /cache/link-rot.json
```

```text
link-rot [options] [PATH ...]
```

`PATH` is a file or directory (default `/work`). Dot-directories and `node_modules` are skipped, and symlinks pointing outside the walked directory are ignored. Only `*.md` files are read. Paths in the report are relative to `/work`.

Output is one line per finding on stdout, `file:line: url: level: status`; a summary goes to stderr. `--json` prints a report instead (`ok`, `summary`, `findings`).

```text
guide.md:12: https://example.org/gone: error: 404 Not Found
guide.md:30: https://example.org/old: warning: permanent redirect to https://example.org/new
guide.md:41: https://example.org/login: warning: 403 Forbidden (cannot verify)
```

Exit status: `0` no dead links (warnings allowed), `1` at least one error, `2` usage error.

## What counts as what

| Result | Level | Meaning |
| --- | --- | --- |
| 2xx | ok | Not printed. |
| 301 or 308 somewhere in the redirect chain, then 2xx | warning | Update the link to the final URL. `--fail-on-redirect` makes it an error. |
| 302, 303, 307 then 2xx | ok | Temporary redirects are followed silently. |
| 401, 403, 429 | warning | "Cannot verify": a login, a bot block or a rate limit says nothing about whether the page exists. `--fail-on-unverifiable` makes it an error. |
| Other 4xx, 5xx, DNS failure, refused or reset connection, TLS error, timeout, too many redirects | error | 5xx, 429 and network errors are retried first. |
| Redirect to a private or loopback address | error | Refused, never contacted (see SSRF guard). |
| A link whose host is itself non-public (and not ignored) | warning | Not checked. |

## What is extracted

Every `http://` or `https://` URL in the text, which covers inline links and images (`[a](url "title")`), reference definitions, autolinks (`<url>`), bare URLs and HTML `href`/`src`. Trailing punctuation is trimmed, and a closing `)` is kept only when it balances one in the URL. Fragments (`#top`) are dropped before checking and the reported line shows the URL as written. Each unique URL is requested once, but every line that uses it is reported.

Skipped: fenced code blocks (backticks or tildes) and inline code spans, unless `--include-code`; a line containing `link-rot: ignore` (an HTML comment is fine); URLs containing placeholder characters (`{`, `}`, `$`, `\`, `|`, `^`). Not handled: indented code blocks, and code spans that run over several lines. `--list` prints what was found, and whether each URL is ignored, without touching the network.

## Ignoring links

Patterns come from `--ignore PATTERN` (repeatable) and from `.link-rot-ignore` in the current directory (`--ignore-file FILE` to change; a missing default file is fine, a missing explicit one is a usage error). One pattern per line; `#` starts a comment.

```text
# a pattern containing :// is a glob over the whole URL
https://github.com/some-org/private-repo/*
# anything else is a glob over the host name (no port)
intranet.corp.example
*.vendor-portal.example
# an IP network ignores literal-IP URLs inside it
203.0.113.0/24
```

Ignored without any configuration (use `--no-default-ignore` to check them anyway): `localhost`, `example.com`, `example.net`, `example.org` and their subdomains, hosts ending `.localhost`, `.local`, `.internal`, `.lan`, `.home.arpa`, `.test`, `.invalid`, `.example`, and any literal IP that is not globally routable (private, loopback, link-local, CGNAT, documentation ranges).

## Being polite, and safe

- **Requests**: `HEAD` first, then `GET` if `HEAD` answers 4xx or 5xx or the connection breaks (the body of a `GET` is never read). Redirects are followed by hand, up to `--max-redirects` (10).
- **Timeouts and retries**: `--timeout` (10 s) applies to each connect and read. Network errors, 429 and 5xx are retried `--retries` (2) times with a doubling pause from `--retry-delay` (1 s); a numeric `Retry-After` up to 10 s is respected.
- **Rate limit**: at least `--host-delay` (1 s) between request starts to one host, and at most `--workers` (8) hosts at a time. URLs of one host are checked one after another.
- **Cache**: `--cache FILE` keeps results as JSON between runs and reuses them for `--cache-ttl` hours (24); failed results are rechecked after an hour at most. The default is no cache at all, so nothing is written inside a mounted repo. Mount a volume at `/cache` (owned by the image user) or any writable path. An unwritable or corrupt cache is a warning, not a failure.
- **SSRF guard**: before every request, including every redirect hop, the host name is resolved and the request is refused if any address is not globally routable (RFC 1918, loopback, link-local such as the `169.254.169.254` metadata address, CGNAT, reserved, multicast; IPv4-mapped IPv6 is unwrapped). The connection goes to the address that was checked, so a second DNS answer cannot swap it. A redirect to such an address is an error. Not covered: NAT64 and 6to4 prefixes that embed a private IPv4 address.
- **Plain client**: User-Agent `link-rot/0.1 (+https://github.com/modem7/tooling)` (`--user-agent` to change), no cookies, no credentials, no proxy variables read. TLS certificates are always verified.
- **Read-only**: nothing is written except the optional cache file.

## Relationship to docs-lint

[docs-lint](../docs-lint/) checks relative links and `#anchors` inside the repo and never touches the network. link-rot is the other half: external URLs only, and it needs the network. They do not overlap.

Could this be a docs-lint check? Technically yes, but I kept them apart on purpose. docs-lint is deterministic, offline and fast, so it can run on every commit and fail reliably. link-rot depends on other people's servers, so it is slow, flaky by nature (hence warnings, retries and a cache) and should run on a schedule or as a non-blocking job. Folding it in would give docs-lint a network dependency, a state file and an SSRF surface that every user of the offline checks would carry. Keep it a separate tool; if the two ever want shared Markdown parsing, share a module rather than merging the tools.

## Test

```bash
docker build -t tooling-link-rot:dev link-rot
link-rot/smoke-test.sh tooling-link-rot:dev
```

The smoke test needs no external network. It starts `tests/server.py`, a fictional HTTP server, in a container and runs the checks in containers that share its loopback. It serves 200, 404, 410, 500, 403, 429, 301 and 308 to 200, 302, a slow response, a `HEAD`-hostile page, a page that fails once, redirect loops, and redirects to `10.0.0.1`, `169.254.169.254` and `[::1]`. Clean input must pass, and every kind of bad input must fail or warn with the expected message and exit code. It also covers the `Host` header (the port is sent only when it is not the scheme's default), extraction, ignores, the cache (second run with `--network none`), the per-host delay, usage errors and the read-only mount.

`--test-allow-addr ADDR` exists only for that test: it exempts one address from the SSRF guard and from the default ignore of literal IPs, so the test server on `127.0.0.1` can be reached while the private addresses it redirects to are still refused. Never use it outside tests.

## Limits

- Judged by status code only: a "soft 404" that returns 200 passes, and a site that blocks bots with a 200 challenge page passes.
- Some sites answer automated clients with 403, 429 or an odd status such as 999; those show up as warnings or errors to ignore by pattern.
- Anchors on external pages are not checked.
- Proxy variables are not read, so it will not work from behind a mandatory HTTP proxy.
- The timeout applies to each socket operation, not to the whole request.
