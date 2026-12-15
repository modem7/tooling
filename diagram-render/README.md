# diagram-render

Renders diagrams to SVG and PNG with headless Chromium, so a repo that has diagrams does not need its own Chromium setup. It takes Mermaid (`.mmd`, or ```` ```mermaid ```` blocks in Markdown), HTML and SVG files. Mermaid is bundled in the image, so it works offline. Nothing to install except Docker.

## Quick start

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling-diagram-render:latest docs/flow.mmd
```

`docs/flow.svg` and `docs/flow.png` appear next to the source. If your user id is not 1000, add `--user "$(id -u):$(id -g)"` so the files are yours.

Check syntax only, for CI (nothing is written, so the mount can be read-only):

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-diagram-render:latest --check docs/
```

## Usage

```text
diagram-render [options] INPUT [INPUT ...] [-o OUT]
```

Each input is a file or a folder; a folder means every `.mmd`, `.mermaid`, `.md`, `.html` and `.svg` file directly inside it.

| Option | Meaning |
| --- | --- |
| `-o, --output PATH` | Output folder, or a `.svg` / `.png` path for one input and one format. Default: beside the input |
| `-f, --format LIST` | `svg`, `png` or `svg,png` (default) |
| `--check` | Write nothing; fail on a Mermaid syntax error, SVG that is not well-formed, or HTML that will not load |
| `-s, --scale N` | PNG pixel density, default `2` (a 700 px diagram gives a 1400 px PNG) |
| `-b, --background C` | `white` (default), `transparent`, or a CSS colour such as `#101418` |
| `-t, --theme NAME` | Mermaid theme: `default`, `dark`, `forest`, `neutral`, `base`. Use `dark` with a dark background |
| `--config FILE` | Mermaid config JSON merged over the defaults |
| `--width PX` | Browser width for HTML and SVG, default `1200` |
| `--selector CSS` | HTML only: capture this element as the PNG instead of `<body>` |

Exit status: `0` all inputs fine, `1` any render or syntax failure (other inputs are still rendered; nothing is kept for the failed one), `2` usage error such as a missing file, an unsupported type or a bad option.

## Inputs and outputs

| Input | SVG | PNG |
| --- | --- | --- |
| `.mmd`, `.mermaid` | Rendered by Mermaid | Rendered from that SVG |
| `.md`, `.markdown` | One per ```` ```mermaid ```` or `~~~mermaid` block, named `stem-1`, `stem-2` and so on | Same; `--check` names blocks as `file.md:LINE`. A Markdown file with no Mermaid blocks is skipped with a note |
| `.svg` | Copied unchanged (after a well-formedness check) | Rasterised at `--scale` |
| `.html` | Not possible; asking for it alone is an error | Cropped to the content of `<body>`, or to `--selector` |

Two inputs with the same file name (`a/x.mmd`, `b/x.svg`) would write the same output, so that is a usage error. Run them separately with different `-o` folders.

## Design decisions

- **JavaScript is on for Mermaid only.** [md2pdf](../md2pdf/) turns it off; here Mermaid needs it. The bundled Mermaid runs in its own browser context and is given nothing but the diagram text, at `securityLevel: strict` (a `--config` cannot loosen that). HTML and SVG inputs are opened in a separate context with JavaScript off, so a script inside them never runs. SVG files containing a DTD or entities are refused.
- **Offline.** Mermaid is installed from `package.json` and `package-lock.json` in a build stage and copied in as one file. Chromium also blocks every request that is not `file:`, `data:` or `about:`, so an HTML file that links a CDN stylesheet renders without it rather than fetching it. An HTML or SVG file may load `file:` resources only from its own folder and below, so it cannot read other files in the container or on a wide mount. Treat HTML inputs as your own content all the same: the page can still show anything in that folder. The smoke test runs with `--network none`.
- **Deterministic.** The same input, options and image give a byte-identical SVG and PNG: fixed Mermaid element ids, one installed font stack (Liberation Sans), a fixed viewport and no animation. Different image versions may differ, because Mermaid and Chromium are pinned per release.
- **Portable SVG.** Mermaid labels are written as SVG text rather than HTML in `foreignObject`, so the SVG also displays in viewers that are not browsers (GitHub image tags, Inkscape, rsvg). The SVG is sized by its `viewBox` rather than stretched to fit.
- **Background.** The SVG carries the background colour on its root element; `transparent` leaves it off and gives a transparent PNG.
- **Same Chromium setup as md2pdf.** Playwright pinned in `requirements.txt` (Renovate updates it), `chromium-headless-shell`, `--no-sandbox` because containers rarely grant the kernel features, and a non-root user 1000.

## Writing diagrams that render well

The tool draws what it is given; the content rules live in the `diagram-rules` skill (every edge cites evidence, dashed and labelled "inferred" when the code does not show it; short edge labels; three to six groups). Two things from that guidance are enforced here:

- Output stays self-contained: no `foreignObject`, no external fonts or images fetched at render time. A hand-written SVG that uses `<script>` is only copied or rasterised with JavaScript off, never run.
- Accessibility is up to the source: add `accTitle:` and `accDescr:` to a Mermaid diagram and Mermaid writes them into the SVG as `<title>`, `<desc>` and `aria-*`.

Because this runs in a container, nothing (Chromium, Playwright) is installed on the host, which is what that skill asks for.

## Limits

- One diagram per `.mmd` file (Mermaid has no multi-diagram file); use Markdown blocks for several.
- Fonts are Liberation Sans plus Noto Color Emoji. If `--config` names another first font that is not installed, a warning says so and a fallback is used. Colours and layout are Mermaid's, not editable beyond `--theme` and `--config`.
- Mermaid's plain-SVG labels sit about a pixel low in their boxes compared with its HTML labels; that is Mermaid's own text placement, not something this tool adjusts.
- Output is byte-identical only within one image version: Mermaid and Chromium are pinned per release, and a bump can move pixels. The same image always gives the same bytes.
- Fenced blocks inside a list item that is indented more than three spaces are not found.

## Test

```bash
docker build -t tooling-diagram-render:dev diagram-render && diagram-render/smoke-test.sh tooling-diagram-render:dev
```

The smoke test renders the fictional files in `examples/` with the network off, renders twice to check the output is identical, then proves that `bad.mmd` and `broken.svg` fail with status 1 and keep no output, and that usage errors give 2.
