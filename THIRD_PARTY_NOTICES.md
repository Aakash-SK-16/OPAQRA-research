# Third-party dependency inventory — draft, not legal clearance

Scope: source-only archive; no vendored node_modules, wheels, container images, model weights or compiled frontend assets were found in this 227-file snapshot. Original OPAQRA software is licensed under Apache-2.0; external dependencies retain their own terms. Dependency declarations below do not grant a new license to third-party works. Exact installed package license texts and notices must be reviewed; audit copied code and assets independently.

## Python direct requirements

The versions below are exact source declarations. License names are preliminary upstream project-level evidence from PyPI, not an inspection of each wheel or bundled native dependency. The MCP SDK is separate from host requirements.

| Package | Source constraint | Preliminary upstream license | Reference |
|---|---|---|---|
| fastapi | `0.165.0` | MIT | [PyPI](https://pypi.org/project/fastapi/) |
| uvicorn | `0.55.0` | BSD (verify exact text) | [PyPI](https://pypi.org/project/uvicorn/) |
| cryptography | `50.0.2` | Apache-2.0 OR BSD-3-Clause | [PyPI](https://pypi.org/project/cryptography/) |
| requests | `2.34.2` | Apache-2.0 | [PyPI](https://pypi.org/project/requests/) |
| ollama | `0.6.3` | MIT | [PyPI](https://pypi.org/project/ollama/) |
| pydantic | `2.14.4` | MIT | [PyPI](https://pypi.org/project/pydantic/) |
| httpx | `0.29.0` | BSD (verify exact text) | [PyPI](https://pypi.org/project/httpx/) |
| mcp | `>=1.29,<2` (MCP Dockerfile) | MIT (verify selected 1.x distribution) | [PyPI](https://pypi.org/project/mcp/) |

## Frontend lockfile

61 entries including platform-specific and optional dependencies; declarations copied directly from `frontend/package-lock.json`. This does not assert that all are installed or distributed. No missing license declaration in this lockfile.

| Lockfile path | Version | Declared license | Scope | Optional flag |
|---|---|---|---|---|
| `node_modules/@emnapi/runtime` | 1.11.3 | MIT | transitive / platform optional | true |
| `node_modules/@fontsource/montserrat` | 5.3.0 | OFL-1.1 | direct | false |
| `node_modules/@img/colour` | 1.1.0 | MIT | transitive / platform optional | true |
| `node_modules/@img/sharp-darwin-arm64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-darwin-x64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-freebsd-wasm32` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-darwin-arm64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-darwin-x64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linux-arm` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linux-arm64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linux-ppc64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linux-riscv64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linux-s390x` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linux-x64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linuxmusl-arm64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-libvips-linuxmusl-x64` | 1.3.5 | LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-linux-arm` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-linux-arm64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-linux-ppc64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-linux-riscv64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-linux-s390x` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-linux-x64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-linuxmusl-arm64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-linuxmusl-x64` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-wasm32` | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later AND MIT | transitive / platform optional | true |
| `node_modules/@img/sharp-webcontainers-wasm32` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/@img/sharp-win32-arm64` | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-win32-ia32` | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@img/sharp-win32-x64` | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later | transitive / platform optional | true |
| `node_modules/@next/env` | 16.4.6 | MIT | transitive / platform optional | false |
| `node_modules/@next/swc-darwin-arm64` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@next/swc-darwin-x64` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@next/swc-linux-arm64-gnu` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@next/swc-linux-arm64-musl` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@next/swc-linux-x64-gnu` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@next/swc-linux-x64-musl` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@next/swc-win32-arm64-msvc` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@next/swc-win32-x64-msvc` | 16.4.6 | MIT | transitive / platform optional | true |
| `node_modules/@swc/helpers` | 0.5.23 | Apache-2.0 | transitive / platform optional | false |
| `node_modules/@types/node` | 22.20.7 | MIT | development direct | false |
| `node_modules/@types/react` | 19.3.3 | MIT | development direct | false |
| `node_modules/@types/react-dom` | 19.3.0 | MIT | development direct | false |
| `node_modules/baseline-browser-mapping` | 2.11.41 | Apache-2.0 | transitive / platform optional | false |
| `node_modules/caniuse-lite` | 1.0.30001829 | CC-BY-4.0 | transitive / platform optional | false |
| `node_modules/client-only` | 0.0.1 | MIT | transitive / platform optional | false |
| `node_modules/csstype` | 3.2.4 | MIT | transitive / platform optional | false |
| `node_modules/detect-libc` | 2.1.2 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/nanoid` | 3.3.20 | MIT | transitive / platform optional | false |
| `node_modules/next` | 16.4.6 | MIT | direct | false |
| `node_modules/picocolors` | 1.1.1 | ISC | transitive / platform optional | false |
| `node_modules/postcss` | 8.5.23 | MIT | transitive / platform optional | false |
| `node_modules/react` | 19.3.1 | MIT | direct | false |
| `node_modules/react-dom` | 19.3.1 | MIT | direct | false |
| `node_modules/scheduler` | 0.28.0 | MIT | transitive / platform optional | false |
| `node_modules/semver` | 7.8.6 | ISC | transitive / platform optional | true |
| `node_modules/sharp` | 0.35.6 | Apache-2.0 | transitive / platform optional | true |
| `node_modules/source-map-js` | 1.3.0 | BSD-3-Clause | transitive / platform optional | false |
| `node_modules/styled-jsx` | 5.1.6 | MIT | transitive / platform optional | false |
| `node_modules/tslib` | 2.9.1 | 0BSD | transitive / platform optional | false |
| `node_modules/typescript` | 5.9.3 | Apache-2.0 | development direct | false |
| `node_modules/undici-types` | 6.21.0 | MIT | transitive / platform optional | false |

## Special distribution checks
- **LGPL:** fourteen lockfile entries include LGPL-3.0-or-later (libvips/native sharp variants). Review each actual platform binary and its bundled components, corresponding source and relinking/replacement obligations if redistributing built packages. Do not bundle these binaries now. See [sharp-libvips notices](https://github.com/lovell/sharp-libvips/blob/main/THIRD-PARTY-NOTICES.md).
- **Font:** Montserrat (OFL-1.1). Retain upstream font license and attribution if distributing fonts or assets containing them. See [Fontsource license](https://fontsource.org/fonts/montserrat/about). Do not relicense the font under Apache-2.0.
- **Data:** caniuse-lite (CC-BY-4.0). Preserve required attribution and license if distributing its data. See [npm project](https://www.npmjs.com/package/caniuse-lite).
- **Permissive dependencies:** retain applicable copyright, license texts and notices for any redistributed code. For Apache-licensed derivative works preserve applicable NOTICE material; see [Apache license](https://www.apache.org/licenses/LICENSE-2.0.html).
- **Container images:** eight Dockerfiles, using `python:3.12-slim` or locally built derived images. Base image digest and resolved package versions are not locked everywhere. Image OS libraries and packages (including bundled native libraries) need a separate exact-image inventory before any registry distribution.
- **Model and tools:** Ollama runtime, Python, Node/npm, Docker and Qwen3 model weights are external dependencies, not included here. Review the selected model tag and tool terms separately; do not redistribute model weights or runtime installers as part of the source release.

## Pending verification
Run an installed package inventory in a clean target environment. Record exact versions, metadata and presence of license/NOTICE files, obtain missing texts from version-specific upstream artifacts, and preserve required attribution. A source-only release avoids redistribution of most downloaded dependencies but does not remove obligations for any third-party material included in source or subsequently distributed. Do not present this draft as an SBOM or a definitive compliance opinion.
