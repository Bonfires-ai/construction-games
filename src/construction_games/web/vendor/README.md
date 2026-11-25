# Vendored libraries

Three small libraries, copied in as their packages ship them and never edited (and one licence for frames copied
into the page's own script: see "cli-spinners" below). The server puts a file inline in a page
where the page holds its marker (`/*@vendor/NAME.js*/` inside a `<script>` element), so no page asks another site for
anything and the page's policy allows the script by the hash of its text (`server.py`: `_filled`, `csp_for`). A page
works in full without them: a library that is absent leaves its global undefined.

| File | Package | Version | File in the package | Licence | sha256 of the file |
|---|---|---|---|---|---|
| `rough-notation.js` | `rough-notation` (npm) | 0.5.1 | `lib/rough-notation.iife.js` | MIT, `LICENSE-rough-notation` | `f90aa0090e361ff48694b74e0319e109856decb3e757c280dfe25e3607f35fac` |
| `auto-animate.js` | `@formkit/auto-animate` (npm) | 0.11.0 | `index.min.js` | MIT, `LICENSE-auto-animate` | `ea59d856a637d1ac13c88752007f81eb5c690f8e57ede4baaf01abd4a4d8506e` |
| `glitched-writer.js` | `glitched-writer` (npm) | 2.0.29 | `lib/index.min.js` | MIT, `LICENSE-glitched-writer` | `15765757c2df630bc1d8feaeb4a17cd5814ecadd02c66f1b20291cc0b9011c59` |

The licence files are the packages' own. Each tarball's integrity was checked against the npm registry when it was
fetched (Rough Notation and AutoAnimate 2026-11-24; Glitched Writer and cli-spinners 2026-11-25).

## How each is exposed

**Rough Notation** is a plain script with no `import` or `export`: it defines the global `RoughNotation`, so a page
calls `RoughNotation.annotate(node, config)`. It goes in a classic `<script>` element:

    <script>
    /*@vendor/rough-notation.js*/
    </script>

At its first annotation it adds one `<style>` element to the head whose text is exactly
`@keyframes rough-notation-dash { to { stroke-dashoffset: 0; } }`. Every page's `style-src` allows that text by its
hash (`VENDOR_STYLE_HASHES` in `server.py`; a test holds the hash to the text as this file gives it). Everything else
it styles, it styles through the element's `style` property, which the policy does not block.

**AutoAnimate** is an ES module with no imports that exports its function (`export{G as autoAnimate,…}`) and defines
no global. It goes in a module script:

    <script type="module">
    /*@vendor/auto-animate.js*/
    </script>

The server puts `auto-animate.global.js` after the file's text in the same script, so the file stays untouched. That
line names the local binding the file exports as `autoAnimate` (`G` in 0.11.0); a test reads the file's export
statement and fails when the two disagree, so an update that renames the binding is caught before a browser sees it.
A module script runs deferred, after the page's classic scripts: `window.autoAnimate` is undefined until then, and
the page's code tolerates it.

**Glitched Writer** is a plain script (a UMD bundle with no `import` or `export`): in a classic `<script>` element it
defines the global `GlitchedWriter` (`GlitchedWriter.create(node, options)`, `GlitchedWriter.glitchWrite(...)`,
`GlitchedWriter.presets`). It inserts no style of its own and uses no `eval`. It can write text as markup
(`innerHTML`) when its `html` option is on or when `letterize` is on: a page uses it with both OFF, and only on an
element that holds plain text and no child element, so what it writes goes in as text. A page test holds that.

    <script>
    /*@vendor/glitched-writer.js*/
    </script>

**cli-spinners** (npm, 3.4.0, MIT, `LICENSE-cli-spinners`) is data: `spinners.json`, 90 terminal spinners, each an
interval and its frames. No file of it is vendored. The frames and the interval of the one spinner a page shows are
copied into `page.js` as a constant, beside a comment naming the package, the version and the spinner.

## Updating one

Replace the file with the package's file of the new version, untouched; update its row (version, sha256) and its
licence file; run the web tests (the README, hash, style and global-line tests name what changed). If the new version
inserts a style of its own or renames its exported binding, the tests fail until `VENDOR_STYLE_HASHES` or the global
line follows it.
