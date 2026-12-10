"""Render English SVG and PNG figures from verified monthly analysis."""

import argparse
from calendar import month_abbr
from dataclasses import dataclass
from datetime import datetime
import json
from math import ceil, floor, nan
from pathlib import Path
from xml.sax.saxutils import escape

from matplotlib import rc_context
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from .diagnose import table
from .io_utils import write_json, write_text
from .monthly_scope import read_monthly_scope
from .verify import checked_results, figure_manifest
from .visual_style import (
    CAUTION, INK, MUTED, PALE, PAPER, PRIOR, RULE, TEAL, TYPE, WHITE,
    YEAR_STYLE, Sheet, style_ticks,
)


INTAKE = "All scoped categories"
MISSED = "Missed Collection"
SOURCE = "Source · City of New York / NYC Open Data, NYC 311 (erm2-nwe9)"
WINDOWS = (7, 14, 30)


@dataclass(frozen=True)
class Evidence:
    years: tuple[int, int]
    months: list[int]
    names: list[str]
    intake: dict
    annual: dict
    pairs: dict
    decision: dict
    vintage: str

    def annual_pair(self, label, days):
        return [self.annual[year, label, days] for year in self.years]

    def annual_intakes(self, label):
        return [row["intake"] for row in self.annual_pair(label, 14)]


def load_evidence(results: Path, scope: dict, manifest: Path) -> Evidence:
    decision, derived = checked_results(results, scope, manifest)
    vintage = datetime.fromisoformat(json.loads(manifest.read_bytes())["completed_utc"]).date().isoformat()
    return Evidence(
        tuple(decision["comparison_years"]),
        decision["paired_months"],
        sorted(scope["categories"]),
        {(int(r["year"]), int(r["month"]), r["complaint_type"]): int(r["recorded_intake"])
         for r in table(results / "intake_months.csv")},
        {(r["year"], r["complaint_type"], r["window_days"]): r for r in derived["annual_summary.csv"]},
        {(r["complaint_type"], r["month"], r["window_days"]): r for r in derived["window_pairs.csv"]},
        decision,
        vintage,
    )


def rate_text(row):
    return f'{float(row["rate_pct"]):.2f}%' if row["rate_pct"] else "—"


def count_scale(axis, largest, bins=4):
    axis.set_ylim(0, max(1, largest) * 1.12)
    axis.yaxis.set_major_locator(MaxNLocator(nbins=bins, integer=True))
    axis.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    axis.yaxis.grid(color=RULE, linewidth=.65)
    axis.spines["bottom"].set_visible(True)
    axis.spines["bottom"].set_color(PALE)


def header(sheet, title, subtitle):
    sheet.label(48, 44, title, 30, face="heading")
    sheet.label(48, 83, subtitle, 15, color=MUTED)
    sheet.line(48, 109, sheet.width - 48, 109)


def footer(sheet, evidence, note):
    y = sheet.height - 64
    sheet.line(48, y, sheet.width - 48, y)
    sheet.label(48, y + 22, note, 14, color=MUTED)
    sheet.label(48, y + 44, f"{SOURCE}  ·  Extract {evidence.vintage}", 13, color=MUTED)


def draw_intake(sheet, evidence, x, y, width, height):
    largest = max(evidence.intake.values())
    width_panel = (width - 52) / 2
    sheet.legend(x + width - 151, y + 5, evidence.years)
    for i, category in enumerate(evidence.names):
        left = x + i * (width_panel + 52)
        count0, count1 = evidence.annual_intakes(category)
        sheet.label(left, y + 8, category, 18, face="strong")
        sheet.label(left, y + 32, f"{count0:,} → {count1:,} registered requests", 14, color=MUTED)
        axis = sheet.axis(left + 34, y + 58, width_panel - 44, height - 86)
        count_scale(axis, largest)
        for year, style in zip(evidence.years, YEAR_STYLE):
            axis.plot(evidence.months, [evidence.intake[year, month, category] for month in evidence.months],
                      linewidth=1.65, markersize=4.1, markeredgewidth=.95, **style)
        axis.set_xlim(.68, 12.32)
        axis.set_xticks(evidence.months, [month_abbr[i] for i in evidence.months])
        style_ticks(axis)


def closure_scale(evidence):
    observed = [float(row["rate_pct"]) for (_, label, days), row in evidence.annual.items()
                if label in evidence.names and days in WINDOWS and row["rate_pct"]]
    start = min(95, floor(min(observed, default=95)))
    step = 1 if start >= 94 else 5 if start >= 75 else 10 if start >= 50 else 20
    return start, list(range(ceil(start / step) * step, 101, step))


def draw_closure(sheet, evidence, x, y, width):
    panel_width = (width - 58) / 2
    start, ticks = closure_scale(evidence)
    for i, category in enumerate(evidence.names):
        left = x + i * (panel_width + 58)
        col_0, col_1 = left + panel_width - 81, left + panel_width - 5
        sheet.label(left, y + 13, category, 18, face="strong")
        sheet.label(col_0, y + 48, str(evidence.years[0]), 14, color=MUTED, face="strong", align="right")
        sheet.label(col_1, y + 48, str(evidence.years[1]), 14, color=TEAL, face="strong", align="right")
        for column, style in zip((col_0, col_1), YEAR_STYLE):
            sheet.marker(column - 37, y + 48, style)

        top = y + 65
        row_height = 44
        sheet.fill(left, top + row_height, panel_width, row_height)
        axis = sheet.axis(left + 57, top, panel_width - 222, 3 * row_height)
        axis.set(xlim=(start - .08, 100.18), ylim=(2.5, -.5), yticks=[])
        axis.set_xticks(ticks, [f"{tick:d}%" for tick in ticks])
        axis.xaxis.grid(color=RULE, linewidth=.65)
        for row_index, days in enumerate(WINDOWS):
            cells = evidence.annual_pair(category, days)
            ypos = top + (row_index + .5) * row_height
            sheet.label(left + 5, ypos, f"Day {days}", 14, face="strong" if days == 14 else "regular")
            sheet.label(col_0, ypos, rate_text(cells[0]), 15, color=INK, align="right")
            sheet.label(col_1, ypos, rate_text(cells[1]), 15, face="strong", align="right")
            points = [float(cell["rate_pct"]) if cell["rate_pct"] else nan for cell in cells]
            lanes = [row_index - .105, row_index + .105]
            axis.plot(points, lanes, color=PALE, linewidth=.9, zorder=2)
            for point, lane, style in zip(points, lanes, YEAR_STYLE):
                axis.plot(point, lane, markersize=5.5, markeredgewidth=1, zorder=3,
                          **{**style, "linestyle": "None"})
        style_ticks(axis, 12)
        known0, known1 = evidence.annual_pair(category, 14)
        sheet.label(left, y + 236,
                    f'Known n  {known0["known"]:,} → {known1["known"]:,}    ·    Unknown  {known0["unknown"]:,} → {known1["unknown"]:,}',
                    14, color=MUTED)


def draw_late(sheet, evidence, x, y, width, height):
    before, after = evidence.annual_pair(MISSED, 7)
    sides = ("prior", "current")
    pairs = [evidence.pairs[MISSED, month, 7] for month in evidence.months]
    annual = [r["known_not_timely"] if r["known"] else None for r in (before, after)]
    old_fill = {"facecolor": WHITE, "edgecolor": PRIOR, "hatch": "///", "linewidth": 1.05}
    new_fill = {"color": TEAL}
    fills = (old_fill, new_fill)
    left_width = width * .27
    right = x + left_width + 65

    sheet.label(x, y + 10, "Annual count", 18, face="strong")
    sheet.label(right, y + 10, "Count by intake month", 18, face="strong")
    key_x = x + width - 146
    sheet.fill(key_x, y + 5, 22, 10, WHITE, edge=PRIOR, hatch="///")
    sheet.fill(key_x + 76, y + 5, 22, 10, TEAL)
    for index, year in enumerate(evidence.years):
        sheet.label(key_x + 30 + 76 * index, y + 10, str(year), 14, face="strong")
    annual_axis = sheet.axis(x + 34, y + 41, left_width - 50, height - 68)
    count_scale(annual_axis, max((n or 0 for n in annual), default=0))
    for index, (value, fill) in enumerate(zip(annual, fills)):
        if value is not None:
            annual_axis.bar(index, value, width=.58, zorder=3, **fill)
        annual_axis.annotate(f"{value:,}" if value is not None else "—", (index, value or 0), xytext=(0, 5),
                             textcoords="offset points", ha="center", va="bottom", color=INK,
                             fontproperties=FontProperties(fname=TYPE["strong"], size=12.75))
    annual_axis.set_xlim(-.65, 1.65)
    annual_axis.set_xticks([0, 1], evidence.years)
    style_ticks(annual_axis)

    monthly_axis = sheet.axis(right + 28, y + 41, x + width - right - 35, height - 68)
    largest = max(r[f"{side}_known_not_timely"] for side in sides for r in pairs)
    count_scale(monthly_axis, largest)
    for side, shift, fill in zip(sides, (-.19, .19), fills):
        positions, values = [], []
        for month, row in zip(evidence.months, pairs):
            if row[f"{side}_known"]:
                positions.append(month + shift)
                values.append(row[f"{side}_known_not_timely"])
        monthly_axis.bar(positions, values, width=.35, zorder=3, **fill)
    monthly_axis.set_xlim(.48, 12.52)
    monthly_axis.set_xticks(evidence.months, [month_abbr[i] for i in evidence.months])
    style_ticks(monthly_axis)


def intake_figure(evidence):
    sheet = Sheet(1120, 483)
    title = "Registered requests by month"
    header(sheet, title, "Staten Island · DSNY · Recorded intake in two service-request categories")
    draw_intake(sheet, evidence, 48, 135, 1024, 271)
    footer(sheet, evidence, "Both panels use the same count scale. The supporting table also reports intake per calendar day.")
    a, b = evidence.annual_intakes(INTAKE)
    description = f"Two aligned panels show monthly Illegal Dumping and Missed Collection counts. Total intake was {a:,} and {b:,}."
    return sheet, title, description


def closure_figure(evidence):
    sheet = Sheet(1120, 474)
    title = "Recorded closure by follow-up window"
    start, _ = closure_scale(evidence)
    header(sheet, title, f"Share among known mature requests · Shared detail scale, {start}–100% shown")
    draw_closure(sheet, evidence, 48, 126, 1024)
    footer(sheet, evidence, "Day 14 drives the review rule. Unknown states are reported separately. A dash indicates no known denominator.")
    prior, current = evidence.annual_pair(MISSED, 7)
    description = (f"Both years are shown for each category at days 7, 14 and 30. Missed Collection reached "
                   f"{rate_text(prior)} and {rate_text(current)} at day 7. Axes show the detail range {start} to 100 percent.")
    return sheet, title, description


def early_figure(evidence):
    sheet = Sheet(1120, 472)
    title = "Missed Collection without a day-7 closure record"
    header(sheet, title, "Count of known requests without a recorded closure by calendar day 7")
    draw_late(sheet, evidence, 48, 136, 1024, 246)
    footer(sheet, evidence, "Annual and monthly panels use count scales starting at zero. Unknown states are tracked separately.")
    old, current = evidence.annual_pair(MISSED, 7)
    description = (f"Annual counts of known requests without a closure by day 7 are {old['known_not_timely']:,} "
                   f"and {current['known_not_timely']:,}. The second panel compares the counts by intake month.")
    return sheet, title, description


def overview(evidence):
    sheet = Sheet(1440, 1504, PAPER)
    x, width = 72, 1296
    y0, y1 = evidence.years
    intake_a, intake_b = evidence.annual_intakes(INTAKE)
    old, new = evidence.annual_pair(MISSED, 7)
    primary = [pair for (_, _, days), pair in evidence.pairs.items() if days == evidence.decision["primary_days"]]
    flags = sum(r["screen_state"] == "supported_review_signal" for r in primary)
    early = [r for (name, _, days), r in evidence.pairs.items() if name == MISSED and days == 7 and r["change_pp"] != ""]
    months_lower = sum(float(r["change_pp"]) < 0 for r in early)
    start, _ = closure_scale(evidence)

    sheet.label(x, 43, f"Staten Island  /  Department of Sanitation  /  {y0}–{y1}", 16, face="strong", color=TEAL)
    title = "NYC 311 — Service Request Closure Analytics"
    sheet.label(x, 98, title, 41, face="heading")
    if intake_a and intake_a != intake_b:
        verb = "fell" if intake_b < intake_a else "rose"
        lead = f"Registered intake {verb} {abs((intake_b / intake_a - 1) * 100):.2f}%. "
    else:
        lead = "Registered intake is compared across matched months. "
    lead += (f"Known Missed Collection requests without a day-7 closure record went from "
             f"{old['known_not_timely']:,} to {new['known_not_timely']:,}.")
    sheet.label(x, 144, lead, 18, color=MUTED)

    sheet.line(x, 178, x + width, 178)
    labels = ("Registered requests", "Missed Collection without a day-7 record", "Pairs meeting the 14-day review threshold")
    values = (f"{intake_a:,} → {intake_b:,}", f"{old['known_not_timely']:,} → {new['known_not_timely']:,}",
              f"{flags} of {len(primary)}")
    for index, (label, value) in enumerate(zip(labels, values)):
        left = x + index * width / 3
        if index:
            sheet.line(left - 18, 194, left - 18, 252)
        sheet.label(left, 204, label, 16, face="strong", color=MUTED)
        sheet.label(left, 236, value, 31, face="strong", color=TEAL if index == 0 else INK)
    sheet.line(x, 271, x + width, 271)

    sheet.label(x, 309, "01  Registered intake", 26, face="heading")
    sheet.label(x, 339, "Monthly request counts, compared at the same scale", 15, color=MUTED)
    draw_intake(sheet, evidence, x, 366, width, 232)
    sheet.line(x, 610, x + width, 610)

    sheet.label(x, 649, "02  Closure records across time windows", 26, face="heading")
    sheet.label(x, 678, f"Annual share among known mature requests · Shared detail scale, {start}–100% shown", 15, color=MUTED)
    draw_closure(sheet, evidence, x, 695, width)
    sheet.line(x, 961, x + width, 961)

    sheet.label(x, 999, "03  Early closure records for Missed Collection", 26, face="heading")
    sheet.label(x, 1028, f"The day-7 closure share was lower in {months_lower} of {len(early)} comparable months.",
                15, color=CAUTION if months_lower else MUTED)
    draw_late(sheet, evidence, x, 1050, width, 224)

    sheet.fill(x, 1302, width, 119)
    if evidence.decision["action"] == "continue_monitoring":
        action = "Continue 14-day monitoring"
        detail = ("Review how early Missed Collection closures are entered. Request status history and process records."
                  if new["known_not_timely"] > old["known_not_timely"]
                  else "Review matched-month results as additional comparable records become available.")
    else:
        action = "Review the 14-day decision and data quality"
        detail = "Check the supporting month-level decision states before changing the monitoring schedule."
    sheet.label(x + 24, 1333, action, 26, face="heading")
    sheet.label(x + 24, 1368, detail, 17)
    sheet.label(x + 24, 1396, "A closure record reflects an administrative status. Service completion requires operational evidence.",
                15, color=MUTED)
    sheet.label(x, 1450, f"{SOURCE}  ·  Extract {evidence.vintage}", 14, color=MUTED)
    sheet.label(x, 1476, "Calendar-day windows · Matched intake months · Illustrative review rule · Independent portfolio case", 14, color=MUTED)
    return sheet, title, lead


def export(sheet, title, description, out, stem, svg=True):
    sheet.figure.savefig(out / f"{stem}.png", dpi=192, metadata={"Title": title, "Description": description})
    if svg:
        path = out / f"{stem}.svg"
        sheet.figure.savefig(path, format="svg", metadata={"Title": title, "Description": description, "Date": None})
        markup = path.read_text(encoding="utf-8")
        markup = markup.replace("<svg ", '<svg role="img" aria-labelledby="figure-title figure-description" ', 1)
        position = markup.index(">", markup.index("<svg")) + 1
        label = f'\n <title id="figure-title">{escape(title)}</title>\n'
        label += f' <desc id="figure-description">{escape(description)}</desc>'
        write_text(path, markup[:position] + label + markup[position:])


def generate(results: Path, scope: dict, manifest: Path, out: Path) -> None:
    evidence = load_evidence(results, scope, manifest)
    out.mkdir(parents=True, exist_ok=True)
    with rc_context({"svg.hashsalt": "nyc311-closure", "svg.fonttype": "path", "axes.unicode_minus": False}):
        for stem, render in (("request-intake", intake_figure), ("closure-performance", closure_figure),
                             ("early-closure-delays", early_figure), ("overview", overview)):
            sheet, title, description = render(evidence)
            export(sheet, title, description, out, stem, stem != "overview")
    write_json(out / "manifest.json", figure_manifest(results, out, evidence.decision))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, default=Path("config/analysis.json"))
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--manifest", type=Path, default=Path("data/source_manifest.json"))
    parser.add_argument("--out", type=Path, default=Path("build/figures"))
    options = parser.parse_args()
    try:
        generate(options.results, read_monthly_scope(options.scope), options.manifest, options.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Figure generation stopped: {error}\n")
    print("Rendered three SVG/PNG figure pairs and the static overview.")


if __name__ == "__main__":
    main()
