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

The repository's current dependency declarations use version ranges and do not
include Python or npm lockfiles. The existing CI pip-audit job checks known
vulnerabilities; it is not a licence-compliance audit.

Before commercial distribution or issuing third-party licences, complete and
record:

1. A reproducible Python and frontend dependency inventory, including
   transitive dependencies.
2. A licence identification and compatibility review for every dependency
   and bundled asset.
3. A review of any copied, adapted, generated, or vendored code and its origin.
4. A legal review of the custom licence and any separate commercial agreement.

No conclusion that all dependency licences are compatible is made by this
document. No third-party component is claimed as original M.A.R.S. work.

## Requests for expanded permission

Commercial use, organisational use, redistribution, hosted deployment,
white-label rights, or other expanded permissions require a separate written
agreement signed or expressly approved by Destiny Growrich.

This document is an engineering and project-policy summary. The authoritative
terms are in the repository-root LICENSE file. Obtain qualified legal review
before relying on the custom terms for commercial distribution.
