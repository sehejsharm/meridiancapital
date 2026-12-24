# Compliance: open questions for counsel

Questions, not answers. Nothing here is legal advice or a position the firm has taken; it is
the list to take to a securities lawyer (and, where noted, a chartered accountant or a
privacy specialist) before the investor side is offered to anyone outside the founders. No
names, figures or account details: the repository is public.

What the system does today, for context (details in `docs/ARCHITECTURE.md` and
`docs/FUND_ACCOUNTING.md`): an operator-uploaded program trades NIFTY index options on
Angel One accounts, one algorithm per demat account, through Angel's SmartAPI from a VM;
a "fund" pools several such accounts and keeps capital accounts per investor (management
and performance fees with a high-water mark); investors sign in to a portal to see their
capital account, statements (PDF) and letters; the desk keeps a journal of every program
event, an audit log of desk actions, and nightly backups.

## 1. Structure and registration (SEBI)

1. Pooling money from outside investors into one or more trading accounts and charging
   management and performance fees: which regime applies — a Category III Alternative
   Investment Fund (SEBI (AIF) Regulations, 2012), Portfolio Management Services (SEBI
   (PMS) Regulations, 2020), or something else? What triggers each (number of investors,
   ticket size, discretion, pooling vs segregated accounts)?
2. If each investor's money stays in an account in the investor's own name and our
   program trades it, is that discretionary PMS? If accounts are in the firm's or the
   house's name, is that pooling without a licence?
3. Can friends-and-family capital be accepted at all before registration, and if so under
   what limits? Does the "house" (the founders' own money, fee-exempt) change the analysis?
4. Do the minimum-investment thresholds (AIF per-investor minimum, PMS minimum) and
   accredited-investor rules apply to every investor in the current demo model?
5. Would an Investment Adviser registration (SEBI (IA) Regulations, 2013) be needed for
   anything the portal or letters say (market commentary, strategy explanations,
   recommendations)? Where is the line between reporting and advice?
6. Sponsor/manager eligibility: net worth, key-person qualifications (NISM certifications),
   compliance officer, and continuing-interest requirements for the regime that applies.
7. Fee structure: are the management fee (NAV or committed basis), performance fee with
   high-water mark and optional hurdle, crystallisation annual/quarterly and on redemption
   permissible as designed? Any caps, disclosure formats or mandated fee-calculation
   methods (e.g. PMS high-water-mark rules, AIF PPM disclosures)?
8. Taxation of the vehicle and the investors (business income vs capital gains for F&O,
   pass-through status of a Cat III AIF, TDS on distributions) — for the CA. For the account
   holder's own trading: is a tax audit needed, and by which date must the return be filed so
   that an F&O loss can still be carried forward?

## 2. Algorithmic trading approvals (broker and exchange)

1. SEBI's framework for retail algorithmic trading through brokers' APIs (circular of
   February 2025 and the exchanges' implementation standards): does an uploaded program
   running on our own VM count as a "client-developed algo"? Does it need exchange
   registration/an algo ID through Angel One, and above what order-rate threshold?
2. Static IP whitelisting, API key ownership, and two-factor login rules for API trading:
   does our setup (one VM, TOTP-based login inside the program) comply, and who is the
   registered user of each API key?
3. If the firm runs algorithms on accounts belonging to investors, is that permitted
   under the broker's terms and the exchanges' rules, or only for the account holder's own
   algorithms? Does it change if the firm becomes a registered PMS/AIF?
4. Kill switches and risk controls: are the desk's controls (halt new entries, sell now,
   emergency stop, daily kill-switch thresholds inside the program) sufficient for the
   broker's or exchange's expectations, or are specific pre-trade risk checks (order
   value, quantity freeze, price bands) required at our end?
5. Paper trading and backtests: any restriction on showing simulated or backtested
   results to investors (see section 5)?
6. Record of algorithm changes: do the exchanges or broker require us to keep versions of
   every algorithm that traded, approval records, and for how long? (We keep every uploaded
   version and its diff.)
7. **Market orders: ask Angel One, in writing, before anything else in this section.** Angel
   One's notice on SmartAPI access from 1 April 2026 and NSE's FAQ on retail algorithms are
   reported to bar market and IOC orders from algorithms; some other brokers say they turn a
   market order into a limit order near the market price. We found no statement of which one
   Angel does. Is a market order sent through SmartAPI refused, converted or accepted, and is
   the answer the same for a buy, a sale and a stop-loss order? A refused sale is the danger.
   (From search summaries in December 2026; the notices themselves have not been read.)
8. Before a move to monthly contracts, a new broker or a second account: which of the answers
   above change?

## 3. KYC, AML and record keeping

1. Which KYC obligations fall on us versus the broker or a fund administrator/custodian:
   PAN, proof of identity and address, CKYC upload, in-person verification, FATCA/CRS
   self-certification, beneficial-ownership for HUFs, trusts and companies?
2. PMLA obligations: are we a "reporting entity"? Do we need a principal officer, a
   designated director, suspicious-transaction and cash-transaction reporting to FIU-IND,
   and a written AML policy?
3. Risk profiling and suitability: is an investor risk profile mandatory, how often must it
   be refreshed (the portal tracks an expiry date), and what happens if it lapses?
4. Should contributions be blocked until KYC is complete (roadmap Phase 6), and is a
   logged override with a second approver ever acceptable?
5. Record retention periods for KYC documents, transaction records, contribution and
   redemption instructions, statements and letters (PMLA, SEBI intermediary rules, the
   Income-tax Act, the Companies Act): which is the longest that applies, and from which
   date does it run (end of relationship, end of financial year)?
6. Must the source of every contribution be verified (bank account in the investor's own
   name), and must redemptions go only to that account?

## 4. Data retention for the journal, audit log and backups

1. The journal (every program event) is archived to a file and removed from the database
   after a year; the audit log is kept indefinitely; backups roll over. Are these periods
   adequate or excessive for: SEBI record-keeping, exchange/broker audit trails for algo
   trading, tax assessments, and possible disputes with investors?
2. Must the audit log be tamper-evident (hash-chained, write-once) to be relied on? Is
   there a prescribed format or an inspection right for the regulator (roadmap Phase 4)?
3. Do order-level records have to be kept by us in addition to the broker's contract notes,
   and is the broker's copy sufficient evidence?
4. Off-site backups: any requirement that records be stored in India, encrypted, or with a
   specific class of provider? Who may hold the decryption passphrase?
5. On deletion requests (see section 6), which records must we keep regardless, and how do
   we document that?

## 5. Performance reporting and advertising

1. What may be shown to prospective and existing investors: live track record of a
   proprietary account, returns of one algorithm vs the fund, gross vs net of fees,
   inception-to-date vs annualised? Any mandated standard (SEBI performance benchmarking
   for PMS/AIF, APMI/AIF industry benchmarks)?
2. Backtested or paper results: may they be shown at all, and with what disclaimers?
   (The desk compares live with backtest by day; that view is internal today.)
3. Required disclaimers and risk disclosures on the portal, statements and letters.
4. Is the public landing page, or anything on social media, "advertising" or
   "solicitation" under the applicable regime? Is a private, invite-only portal enough to
   avoid public-offer rules?
5. Testimonials, rankings, comparisons with NIFTY or other funds: permitted?
6. Do investor letters need compliance sign-off before publication, and must published
   letters be retained unaltered (roadmap Phase 6: drafts, edit, unpublish)?

## 6. Investor data privacy (Digital Personal Data Protection Act, 2023)

1. Are we a "data fiduciary" for investor data, and could we be notified as a
   "significant data fiduciary"? What follows (DPO, data-protection impact assessment,
   audits)?
2. What notice and consent text is needed at activation, and for which purposes (account
   administration, statements, regulatory reporting, marketing)? Can consent be bundled
   with the investment agreement?
3. Rights of the data principal (access, correction, erasure, grievance redressal,
   nomination): how do they interact with the record-retention duties in sections 3–4?
4. Processors: Vercel (hosting the dashboard), Oracle Cloud (the VM), the off-site backup
   target, Telegram/Web Push (alerts), the broker. Do we need data-processing agreements,
   and does any of them transfer data outside India in a way the DPDP rules restrict?
5. Breach notification: timelines and who must be told (Data Protection Board, affected
   investors, SEBI, CERT-In's six-hour rule for cyber incidents).
6. Operator access to investor data: is role-based access with an audit trail sufficient,
   and must operators sign confidentiality undertakings?
7. Sign-in security records (IP address, device, approximate location for sign-in
   requests, roadmap Phase 4): is collecting them for security proportionate, and how long
   may they be kept?

## 7. Cyber security and operations

1. Does SEBI's Cybersecurity and Cyber Resilience Framework (CSCRF) apply to us in any
   category once registered, and what would it require (VAPT, SOC, audits, incident
   reporting)?
2. Business continuity: is one VM with nightly backups and a monthly restore test
   acceptable, or is a documented RPO/RTO and a secondary site expected?
3. Outsourcing: is running on Vercel and Oracle Always Free "outsourcing" of a core
   activity under SEBI's outsourcing guidelines?

## Who to ask

| Topic | Adviser |
|---|---|
| 1, 2, 5 | Securities lawyer with SEBI AIF/PMS and algo-trading practice |
| 3 | Securities lawyer; PMLA compliance consultant |
| 4, 6 | Privacy/technology lawyer (DPDP); securities lawyer for retention overlaps |
| 1.8, 3.5 | Chartered accountant |
| 7 | Securities lawyer; information-security auditor (CERT-In empanelled) |
