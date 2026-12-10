"""Typography and page coordinates shared by the charts and static overview."""

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from .verify import FONTS


PAPER = "#F6F8F9"
WHITE = "#FFFFFF"
INK = "#22343B"
MUTED = "#53676D"
TEAL = "#145661"
PRIOR = "#617B81"
PALE = "#A8BCC0"
RULE = "#DDE5E7"
TINT = "#EBF2F3"
CAUTION = "#A45C45"

TYPE = {
    "regular": FONTS / "SourceSans3-Regular.ttf",
    "strong": FONTS / "SourceSans3-Semibold.ttf",
    "heading": FONTS / "SourceSerif4-Regular.ttf",
}
YEAR_STYLE = (
    {"color": PRIOR, "linestyle": "--", "marker": "o", "markerfacecolor": WHITE},
    {"color": TEAL, "linestyle": "-", "marker": "D", "markerfacecolor": TEAL},
)


class Sheet:
    """Place text and plots in design pixels measured from the upper-left corner."""

    def __init__(self, width: int, height: int, background: str = WHITE) -> None:
        self.width, self.height = width, height
        self.figure = Figure(figsize=(width / 96, height / 96), dpi=96, facecolor=background)
        FigureCanvasAgg(self.figure)

    def label(self, x, y, text, size=15, *, face="regular", color=INK, align="left"):
        return self.figure.text(
            x / self.width, 1 - y / self.height, text,
            fontproperties=FontProperties(fname=TYPE[face], size=size * .75),
            color=color, ha=align, va="center",
        )

    def line(self, x1, y1, x2, y2, color=RULE, width=.85):
        self.figure.add_artist(Line2D(
            [x1 / self.width, x2 / self.width], [1 - y1 / self.height, 1 - y2 / self.height],
            transform=self.figure.transFigure, color=color, linewidth=width, zorder=.5,
        ))

    def fill(self, x, y, width, height, color=TINT, *, edge="none", hatch=None):
        self.figure.add_artist(Rectangle(
            (x / self.width, 1 - (y + height) / self.height), width / self.width, height / self.height,
            transform=self.figure.transFigure, facecolor=color, edgecolor=edge, hatch=hatch, zorder=.1,
        ))

    def axis(self, x, y, width, height):
        axis = self.figure.add_axes(
            (x / self.width, 1 - (y + height) / self.height, width / self.width, height / self.height),
            facecolor="none",
        )
        axis.set_zorder(1)
        for spine in axis.spines.values():
            spine.set_visible(False)
        axis.tick_params(axis="both", length=0, pad=7, colors=MUTED)
        axis.set_axisbelow(True)
        return axis

    def marker(self, x, y, style):
        self.figure.add_artist(Line2D(
            [x / self.width], [1 - y / self.height],
            transform=self.figure.transFigure, markersize=5, markeredgewidth=.9, zorder=2,
            **{**style, "linestyle": "None"},
        ))

    def legend(self, x, y, years):
        for index, (year, style) in enumerate(zip(years, YEAR_STYLE)):
            left = x + 78 * index
            self.figure.add_artist(Line2D(
                [(left + off) / self.width for off in (0, 13, 26)],
                [1 - y / self.height] * 3, transform=self.figure.transFigure, markevery=[1],
                linewidth=1.45, markersize=4.5, markeredgewidth=.9, zorder=2, **style,
            ))
            self.label(left + 33, y, str(year), 14, face="strong")


def style_ticks(axis, size=13):
    for label in [*axis.get_xticklabels(), *axis.get_yticklabels()]:
        label.set_fontproperties(FontProperties(fname=TYPE["regular"], size=size * .75))
