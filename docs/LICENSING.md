# M.A.R.S. licensing

**Project:** M.A.R.S. — Multifunctional Autonomous Reasoning System  
**Copyright holder:** Destiny Growrich  
**Project licence:** MIT License  
**Licence file:** [LICENSE](../LICENSE)

## Project code

Original M.A.R.S. code and documentation authored for this repository are
distributed under the MIT License. The licence permits use, modification,
distribution, sublicensing, and commercial use, provided the copyright and
permission notice is retained in copies or substantial portions.

The project attribution shown in the application identifies its creator:
"M.A.R.S. — Created and owned by Destiny Growrich." It is a provenance credit,
not a restriction on the permissions granted by the MIT License.

## Scope and third-party components

The root MIT licence applies only to material owned by the project copyright
holder. It does not replace or override licences for third-party packages,
fonts, icons, code, models, datasets, or other assets. Those components retain
their own terms and notices.

The dependency inventory workflow records resolved package versions and
licence metadata and collects available upstream licence/notice files. It is
an evidence-gathering aid, not a legal compatibility verdict. Missing notice
files and components with additional bundled libraries require manual review.

## Findings from the current dependency snapshot

The CI inventory generated on 7 December 2026 identified items that need
attention before distributing bundled application builds:

- `@img/sharp-libvips-linux-x64` is labelled `LGPL-3.0-or-later`. Its
  bundled README also identifies LGPLv3-covered native libraries, alongside
  components under other licences. Review the exact binary bundle, source and
  relinking obligations before redistributing it.
- `caniuse-lite` is labelled `CC-BY-4.0`; preserve the required attribution
  for its browser-compatibility data.
- Python `certifi` is labelled `MPL-2.0`; retain and review its notice.
- The collector could not copy a licence text for Python `primp` 2.0.2 or
  npm `client-only` 0.0.1. Their package metadata reports MIT, but the missing
  text files remain manual follow-up items.

These are findings from the dependency versions resolved by that CI run, not
a permanent statement about every future install. Re-run the inventory when
dependencies change and review the attached CI artifact before a release.

## Dependency audit and release gate

The repository's dependency declarations currently use version ranges and do
not include complete Python and frontend lockfiles. CI records the resolved
versions for each run, but the inventory is not yet a reproducible release
bill of materials.

Before distributing a packaged build, review:

1. The exact dependency versions included in that build.
2. Each dependency's licence and required notices.
3. Nested or bundled native libraries and their source/relinking obligations.
4. Attribution obligations for data such as browser-compatibility datasets.
5. Any copied, adapted, generated, or vendored code and its origin.

In particular, review LGPL-covered native components and attribution-bearing
datasets in the frontend dependency tree before redistributing bundled builds.
The project MIT licence does not grant rights to those components.

This document is an engineering summary, not legal advice. Obtain qualified
legal review for a commercial distribution plan or any uncertain third-party
licence obligation.
