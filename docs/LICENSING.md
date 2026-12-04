# M.A.R.S. licensing and permissions

**Owner:** Destiny Growrich  
**Project:** M.A.R.S. — Multifunctional Autonomous Reasoning System  
**Licence:** M.A.R.S. Controlled Personal-Use License, version 1.0  
**Status:** Restricted, proprietary; not open source.

## Default permission

An individual may download, run, evaluate, and privately modify M.A.R.S. only
for personal, non-commercial use, subject to the attribution condition below.
This permission does not extend to an employer, company, client, or other
organisation.

No permission is granted by default to redistribute, publish, sell, sublicense,
white-label, commercially operate, or offer M.A.R.S. as a hosted service.
Modified copies may not be shared. Expanded rights require separate prior
written permission from the owner.

## Mandatory attribution — including private installations

Every running installation must visibly display:

> M.A.R.S. — Created and owned by Destiny Growrich.

This applies even when M.A.R.S. runs only on a private computer, local network,
or offline environment. The credit must remain legible and available during
ordinary use. Source copies and private modifications must retain the
copyright, licence, and provenance notices.

The application UI includes this credit in its persistent interface footer.
Do not remove or hide it.

## Third-party components

The project licence covers only material owned by Destiny Growrich. Dependencies,
frameworks, fonts, icons, APIs, models, datasets, and other third-party materials
remain governed by their own terms. A project-level controlled licence cannot
override those terms.

## Audit status and release gate

The repository's dependency declarations currently use version ranges and do
not include Python or npm lockfiles. CI therefore records the versions resolved
in each run; this is a time-stamped snapshot, not a reproducible dependency
lock. The existing CI pip-audit job checks known vulnerabilities; it is not a
licence-compliance audit.

The CI licence-inventory artifact includes machine-readable Python/npm reports,
a per-package manifest, and copies of available upstream licence/notice text
files found in the installed environments. Any package for which no matching
text file is found is explicitly flagged for manual follow-up. The collector
also includes nested licence files where they are present (important for
bundled native libraries such as libvips). The artifact is an engineering aid,
not a legal compatibility verdict, and is retained for a limited period by
GitHub Actions.

Before commercial distribution or issuing third-party licences, complete and
record:

1. Commit reproducible Python and frontend lockfiles, then regenerate and
   review the inventory against those exact locked versions.
2. Resolve every missing-text flag and verify the collected texts/notices
   against the upstream release corresponding to each installed version.
3. Review licence compatibility and any source, relinking, attribution, or
   notice obligations for every dependency and bundled asset, including
   transitive/native components.
4. Review copied, adapted, generated, or vendored code and record its origin.
5. Obtain legal review of the custom licence and any separate commercial
   agreement.

No conclusion that all dependency licences are compatible is made by this
document. No third-party component is claimed as original M.A.R.S. work.

## Requests for expanded permission

Commercial use, organisational use, redistribution, hosted deployment,
white-label rights, or other expanded permissions require a separate written
agreement signed or expressly approved by Destiny Growrich.

This document is an engineering and project-policy summary. The authoritative
terms are in the repository-root LICENSE file. Obtain qualified legal review
before relying on the custom terms for commercial distribution.
