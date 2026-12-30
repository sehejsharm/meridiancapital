"use client";

import { useState } from "react";

import { PageHead } from "@/components/management/Frame";
import { BooksMissing, Blank, ErrorLine, Light, Loading, Panel } from "@/components/management/kit";
import { AlertsRail, AlgoTiles, FeesPanel, FundCard, Hero, NavCurve, SystemStrip } from "@/components/management/overview";
import { PartnersPanel } from "@/components/management/partners";
import { fundPaths, paperOnly, readOverview } from "@/lib/fund";
import { istClockAt, useFundData } from "@/lib/management";

/**
 * Mission control: the firm at a glance. AUM and its periods, who has what in each fund, capital and fees, the NAV
 * curve, each fund and each algorithm, the alerts the books raise and the systems underneath. Real money only: an
 * algorithm on paper is listed on its own, and is in no figure.
 * The overview polls every 30 s while the page is visible.
 */
export default function ManagementOverviewPage() {
  const ov = useFundData(fundPaths.overview, readOverview, 30_000);
  const [navSpark, setNavSpark] = useState<(number | null)[]>([]);
  const [fundSparks, setFundSparks] = useState<Record<string, (number | null)[]>>({});
  const data = ov.data;

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead
        kicker="Mission control"
        title="The firm"
        sub={
          <span className="inline-flex items-center gap-2">
            <Light tone={ov.missing ? "warning" : data ? "good" : "muted"} live={Boolean(data)} />
            {ov.missing
              ? "Fund books not on this server"
              : ov.updatedAt
                ? `Live · refreshed ${istClockAt(ov.updatedAt)} IST`
                : "Connecting…"}
          </span>
        }
      />

      <SystemStrip overview={data} booksMissing={ov.missing} />

      {ov.missing ? (
        <>
          <BooksMissing />
          <AlgoTiles summaries={[]} funds={[]} index={3} books={false} />
        </>
      ) : !data ? (
        ov.error ? (
          <ErrorLine>{ov.error}</ErrorLine>
        ) : (
          <Panel index={1}>
            <Loading rows={5} />
          </Panel>
        )
      ) : (
        <>
          {ov.error && <ErrorLine>Showing the last good figures: {ov.error}</ErrorLine>}
          <Hero overview={data} navSpark={navSpark} />

          {data.funds.map((f) =>
            f.partners && f.partners.rows.length ? <PartnersPanel key={f.id} partners={f.partners} title={`Partners in ${f.name}`} index={2} /> : null,
          )}

          <div className="grid grid-cols-1 gap-4 sm:gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
            <NavCurve funds={data.funds.filter((f) => !paperOnly(f))} index={2} onSpark={setNavSpark} onFundSparks={setFundSparks} />
            <AlertsRail alerts={data.alerts} index={3} />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <FeesPanel overview={data} index={4} />
            <Panel title="Funds" kicker="Each vehicle, its terms and today" index={5} bodyClass="p-3 sm:p-4">
              {data.funds.length ? (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {data.funds.map((f, i) => (
                    <FundCard key={f.id} fund={f} i={i} spark={fundSparks[f.id]} />
                  ))}
                </div>
              ) : (
                <Blank>No funds yet. The owner creates one under Funds.</Blank>
              )}
            </Panel>
          </div>

          <AlgoTiles summaries={data.algos} funds={data.funds} index={6} />
        </>
      )}
    </div>
  );
}
