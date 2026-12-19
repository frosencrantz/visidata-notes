# Screenshots for tutorial0102-selection.md
INIT --width 100 --height 16
AWAIT "\$\s*$"
SEND "cd datasets" --enter
SEND "vd prizes.json" --enter
AWAIT "1 rows" --start-line -1

# Setup: the unfurled, expanded sheet from the nested-data chapter.
SEND "z"
ENTER
AWAIT "682 dicts" --start-line -1
SEND "c^category$"
ENTER
SEND "("
AWAIT "category\.en"
SEND "c^laureates$"
ENTER
SEND "zM"
AWAIT "1075 rows" --start-line -1
SEND "c^laureates_value$"
ENTER
SEND "z("
AWAIT "depth"
SEND "2" --enter
AWAIT "laureates_value\.id"
SEND "gh"

# Select the unawarded prizes by expression, then open them as their own sheet.
# Recorded as an animation; the two stills come from the same run.
ANIMATE selection-expr-dup --alt "z| selects rows by Python expression: typing not laureates_value selects the 49 unawarded prizes. zr 91 jumps to the First World War years, where they are marked with a dot. Then \" opens the 49 selected rows as their own sheet."
CAPTION "The unfurled, expanded Nobel sheet: 1075 rows."
HOLD 1.2
CAPTION "z| selects rows by Python expression,\nwith column names as variables."
SEND "z|"
AWAIT "expr"
SEND "not laureates_value" --enter
AWAIT "•49 " --start-line -1
HOLD 1.0
# Scroll to the First World War years, where the selected rows are.
CAPTION "49 rows selected: the unawarded prizes.\nzr jumps to row 91, in the First World War years."
SEND "zr"
SEND "91" --enter
AWAIT "1916"
CAPTURE selection-01-select-expr
HOLD 2.0

# " opens the selected rows as their own sheet.
CAPTION "\" opens the selected rows as their own sheet;\nthe full sheet stays one q away."
SEND "\""
AWAIT "49 rows" --start-line -1
CAPTURE selection-02-dup-selected
HOLD 2.5
END
SEND "q"

# gt flips the selection: every real laureate row.
SEND "gt"
AWAIT "•1026 " --start-line -1
SEND "gu"

# Organizational laureates, found through the hidden parent dictionary.
SEND "z|"
AWAIT "expr"
SEND "laureates_value and laureates_value.get(\"orgName\")" --enter
AWAIT "•31 " --start-line -1
# Open them as their own sheet and look at the organization names.
SEND "\""
AWAIT "31 rows" --start-line -1
SEND "gl"
SEND "c^laureates_value.orgName.en$"
ENTER
# _ widens the column to fit the full names.
SEND "_"
AWAIT "Institute of International Law"
CAPTURE selection-03-select-orgs
SEND "q"
SEND "gu"

# Select by example: , on a Peace cell.
# category.en is the column right after awardYear.
SEND "gh"
SEND "l"
SEND "gg"
SEND "jj"
SEND ","
AWAIT "•162 " --start-line -1
CAPTURE selection-04-select-equal-cell
SEND "gu"

# The frequency sheet as a control panel: select Physics and Chemistry
# (s also moves the cursor down a row), then go back. Recorded as an animation;
# the two stills come from the same run.
ANIMATE selection-freq-control-panel --alt "Shift+F opens a frequency table on category.en. Pressing s on the Physics and Chemistry bins selects their rows on the source sheet, whose tab count climbs to 444; q returns to the source sheet with those 444 rows already selected."
CAPTION "On the unfurled sheet, the cursor is on category.en."
HOLD 1.2
CAPTION "Shift+F opens a frequency table: one row per category."
SEND "F"
AWAIT "6 bins" --start-line -1
HOLD 1.2
CAPTION "s on a bin selects that bin's rows back on the source sheet:\nwatch the count on its tab."
SEND "gg"
SEND "j"
SEND "s"
HOLD 0.8
SEND "s"
AWAIT "•2 " --start-line -1
PAUSE 0.5
CAPTURE selection-05-freq-select --trim
HOLD 1.8
CAPTION "q goes back: the 444 Physics and Chemistry rows\nare already selected."
SEND "q"
AWAIT "•444 " --start-line -1
CAPTURE selection-06-freq-selected-source
POSTER
HOLD 2.5
END

# select-error on the 682-row sheet with the first-winner expression.
SEND "q"
AWAIT "682 dicts" --start-line -1
SEND "gh"
SEND "="
AWAIT "expr"
SEND "laureates[0][\"knownName\"][\"en\"]" --enter
# The new column's header shows truncated ("laureates[0][\"know…"); wait for
# that in the header row, not for the full expression, which only flashes by
# on the prompt line.
AWAIT "laureates\[0\]\[\"know" --start-line 1 --end-line 2
SEND " "
AWAIT "exec"
SEND "select-error" --enter
AWAIT "•74 " --start-line -1
SEND "zr"
SEND "84" --enter
AWAIT "1917"
CAPTURE selection-07-select-error
