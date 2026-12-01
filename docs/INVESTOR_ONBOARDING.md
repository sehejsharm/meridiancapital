# Bringing in partners: the process

How a new investor goes from first conversation to a live capital account, what the desk
records at each step, and what must be in place outside the software. Not legal advice:
every step marked **Counsel** needs a lawyer and, for taking outside capital, a
SEBI-registered structure.

## 0. Before the first outside rupee (once)

| Item | Why | Owner |
|---|---|---|
| Vehicle | Pooled outside money for a fee is regulated in India: an AIF Category III (minimum ₹1 crore per investor; accredited investors can go lower), a PMS (minimum ₹50 lakh, managed in the client's own name), or an advisory model. The choice decides the documents, the minimums, the reporting and whether 2/20 can be charged as described. | **Counsel** |
| Registration | SEBI registration of the manager and the vehicle; trustee, custodian and fund administrator where the structure needs them; auditor. | **Counsel** |
| Documents | Private placement memorandum / disclosure document, contribution or subscription agreement, fee schedule (2 % management, 20 % performance over a high-water mark, crystallization period, hurdle if any), risk disclosures, side-letter template, privacy notice. | **Counsel** |
| Banking | A fund account separate from trading accounts; how contributions reach the algorithm accounts and how redemptions leave. Every movement is booked in the desk's capital transactions. | Management |
| Track record | What may be shown to prospects: verified, net of fees, with the required disclaimers, never cherry-picked. Advertising and performance-claim rules apply. | **Counsel** + Management |

## 1. Prospect

- Management adds the investor in **Management → Investors** with status *prospect*, type
  (individual, HUF, company, trust, LLP) and contact details (stored encrypted, never logged).
- Introductory material only: the firm, the process, the risks. No performance figures unless
  counsel has cleared the format.

## 2. Onboarding (status *onboarding*)

The checklist on the investor's page, each item with a date and who checked it:

1. Eligibility and minimum ticket confirmed for the chosen vehicle
2. PAN; identity proof; address proof; photograph
3. Bank account proof (the account redemptions will go to)
4. FATCA / CRS self-certification
5. PEP and sanctions screening (record the source and result)
6. Risk profile questionnaire
7. Nominee
8. Fee schedule acknowledged; offering document acknowledged
9. Subscription / contribution agreement signed (by both sides)
10. Side letter, if any

Documents themselves stay in the firm's document store (or the administrator's); the desk
records their status, not the files.

## 3. Commitment and capital

- Record the **commitment** (amount, fund, date).
- Issue **capital calls** as capital is needed; record each **contribution** on the day the
  money lands. A deposit into an algorithm's Angel account that is not booked as a
  contribution would read as profit: the desk flags any balance move no booking explains.
- Status becomes *active* on the first contribution. The high-water mark starts there.

## 4. Portal access

- Management issues a one-time **invite code** (valid 72 hours, single use) and gives it to the
  investor through a separate channel.
- The investor activates at `/investor/activate`: username, a password of 12+ characters, and an
  authenticator app (mandatory). From then on they sign in at `/investor/login` and see only
  their own accounts.

## 5. Life of the account

- Daily: NAV from the algorithms' recorded balances; P&L allocated; management fee accrued;
  performance fee accrued against the investor's own high-water mark.
- Monthly: statement PDF (opening value, contributions, redemptions, gross P&L, fees, closing
  value, returns, HWM), and a letter in **Updates** when there is something to say.
- Period end: performance fee crystallized; the high-water mark resets.
- Redemption: booked as a transaction; any accrued performance fee on the redeemed part
  crystallizes then.

## 6. Marketing, done properly

- One clear story: systematic, risk-first, intraday index options, capital protection rules.
- Materials reviewed by counsel; performance only in the cleared format, net of fees, with
  periods and disclaimers.
- A data room for serious prospects (documents, audited figures, team, process, risk policy).
- Referrals and introducers under written agreements; no unregistered solicitation.
