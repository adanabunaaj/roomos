"""One look for every RoomOS chart, so the slides read as one set."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

INSIDE = "#7F77DD"   # purple: phones inside the room
OUTSIDE = "#D4537E"  # pink: phones outside the room
REAL = "#7F77DD"     # measured on real devices
SIM = "#B4B2A9"      # simulator
INK = "#444441"
GRID = "#E5E3DC"

plt.rcParams.update({
    "font.size": 11,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.labelcolor": INK,
    "axes.edgecolor": INK,
    "xtick.color": INK,
    "ytick.color": INK,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.grid.axis": "y",
    "grid.color": GRID,
    "axes.axisbelow": True,
    "legend.frameon": False,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
})


def title(ax, main, sub=None):
    """Bold title, with a short grey line under it that says how to read the chart."""
    ax.set_title(main, pad=22 if sub else 8)
    if sub:
        ax.text(0, 1.015, sub, transform=ax.transAxes, fontsize=9.5, color="#888780", va="bottom")
