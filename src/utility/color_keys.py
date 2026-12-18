"""Which swatch a legend row stands for.

The Colors panel shows three kinds of colour, and they cannot share one key
space. States are numbered from 0, ants are numbered from 0 -- so a bare ``int``
pick key would make "state 0" and "the first ant head" the same row, and a legend
row that recolours the wrong thing is worse than one that cannot be recoloured.
This type names the kind as well as the number.

It is deliberately a value and not behaviour: it decides nothing about what the
colour means, it only keeps a press attached to the row that was pressed. The
model is never handed one -- the controller unpacks it into the model call for
that kind (``set_cell_color`` / ``set_blank_color`` / ``set_ant_color``), which
keeps the model's colour API in the model's own vocabulary.

Qt-free and in ``utility`` for the same reason ``hsv_wheel`` is: the mapping from
a row to a key is worth testing without a display, and a view that grew its own
copy of it could not be.
"""

from __future__ import annotations

from typing import NamedTuple

#: The three things a legend row can stand for.
STATE = "state"
BLANK = "blank"
ANT = "ant"


class ColorKey(NamedTuple):
    """``(kind, index)`` for one colour slot.

    * ``STATE`` -- a cell state, ``index`` is the state number the ruleset uses.
      State 0 is *not* here; a blank cell is painted with the canvas, which is
      its own kind.
    * ``BLANK`` -- the colour of an unpainted cell, i.e. the canvas itself.
      ``index`` is unused and always 0.
    * ``ANT`` -- an ant head's marker colour, ``index`` being its position in the
      model's ant roster. Positional, because that is what the derived colour is
      keyed by too (``utility.palette.ant_color(index)``): the colour belongs to
      the slot, so it is waiting there for the next ant placed in it rather than
      travelling with an ant that has been cleared away.
    """

    kind: str
    index: int = 0

    # -- constructors --------------------------------------------------------
    @staticmethod
    def state(index: int) -> ColorKey:
        return ColorKey(STATE, index)

    @staticmethod
    def blank() -> ColorKey:
        return ColorKey(BLANK, 0)

    @staticmethod
    def ant(index: int) -> ColorKey:
        return ColorKey(ANT, index)

    # -- questions -----------------------------------------------------------
    @property
    def is_state(self) -> bool:
        return self.kind == STATE

    @property
    def is_blank(self) -> bool:
        return self.kind == BLANK

    @property
    def is_ant(self) -> bool:
        return self.kind == ANT

    def describe(self) -> str:
        """The name a status line or a popup title should use for this slot.

        One home for the wording, so the picker's title, its tooltip and the
        status bar cannot describe the same row three different ways.
        """
        if self.kind == STATE:
            return f"state {self.index}"
        if self.kind == BLANK:
            return "blank cells (the canvas)"
        if self.kind == ANT:
            return f"ant head {self.index}"
        return f"unknown colour slot {self.kind!r} {self.index}"


__all__ = ["ANT", "BLANK", "STATE", "ColorKey"]
