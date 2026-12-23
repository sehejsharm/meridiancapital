# Documentation

| Document | What it covers |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the dashboard, the control plane and the trading program fit together |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Setting up the VM, the hostname, the dashboard on Vercel, updating and moving |
| [RUNBOOK.md](RUNBOOK.md) | Day-to-day operation and what to do when something goes wrong |
| [FUND_ACCOUNTING.md](FUND_ACCOUNTING.md) | Funds, investors, capital, NAV, 2/20 fees, the management center and the investor portal |
| [INVESTOR_ONBOARDING.md](INVESTOR_ONBOARDING.md) | Bringing in partners: structure, onboarding checklist, capital, portal access, marketing |
| [PROGRAM_CHANGELOG.md](PROGRAM_CHANGELOG.md) | Every version of the uploaded trading program and the evidence behind it |
| [RISK_REGISTER.md](RISK_REGISTER.md) | What can go wrong with the live strategy, what was fixed, and the options that are the owner's to choose |
| [VALIDATION.md](VALIDATION.md) | The institutional checklist run on v23.2: what passed, what failed, what could not be run |
| [PROGRAM_FORMAT.md](PROGRAM_FORMAT.md) | The format a new trading algorithm must follow, with a ready template in [templates/](templates/meridian_program_template.py) |
| [../SECURITY.md](../SECURITY.md) | Sign-in, devices, roles, encryption and what to rotate |

## Branches

`main` is production; `test` is where changes land first. Nothing else lives on GitHub.
