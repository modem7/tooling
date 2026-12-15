# Sample docs

A fictional tree for testing docs-lint. Every address and name here is made up.

- [Setup guide](guides/setup.md)
- [Jump to the checklist](guides/setup.md#checklist)
- [Notes on this page](#notes)

## Notes

The router answers on 192.0.2.1 and the backup host on 198.51.100.20. Private
ranges such as 10.0.0.5 and 192.168.1.10 are fine too, as is the mask 255.255.255.0.

An external link is not checked: [example](https://example.com/page#frag).
A link inside code is ignored: `[nope](missing.md)`.

```text
[also ignored](missing-in-fence.md)
```
